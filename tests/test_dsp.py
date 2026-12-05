import numpy as np
import pytest

from engine.dsp import AudioFeatures, DspEngine

HOP = 1024
_FIELDS = ("low", "mid", "high", "energy", "centroid", "flux", "crest",
           "beat_strength", "beat_count", "bpm", "vocal")


class Run:
    """Per-hop feature arrays; `.low[-1]` etc. work as in the brief."""

    def __init__(self, frames):
        self.frames = frames
        for name in _FIELDS:
            setattr(self, name, np.array([getattr(f, name) for f in frames]))


def tone(freq, dbfs):
    amp = 10 ** (dbfs / 20)

    def gen(seconds, sr):
        t = np.arange(int(seconds * sr)) / sr
        return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)
    return gen


def kicks(rate_hz, dbfs):
    """60 Hz bursts with a 40 ms exponential decay, one every 1/rate_hz seconds."""
    amp = 10 ** (dbfs / 20)

    def gen(seconds, sr):
        n = int(seconds * sr)
        out = np.zeros(n, dtype=np.float64)
        klen = int(0.25 * sr)
        tk = np.arange(klen) / sr
        burst = amp * np.sin(2 * np.pi * 60 * tk) * np.exp(-tk / 0.04)
        period = int(sr / rate_hz)
        for start in range(int(0.1 * sr), n, period):
            seg = out[start:start + klen]
            seg += burst[:len(seg)]
        return out.astype(np.float32)
    return gen


def _feed(eng, sig):
    frames = []
    for i in range(0, len(sig) - HOP + 1, HOP):
        frames.append(eng.process(sig[i:i + HOP]))
    return frames


def run(sig, seconds, sr=44100, sensitivity=1.0):
    eng = DspEngine(sample_rate=sr)
    eng.sensitivity = sensitivity
    return Run(_feed(eng, sig(seconds, sr)))


def run_then_silence(sig, seconds, silence, sr=44100, sensitivity=1.0):
    eng = DspEngine(sample_rate=sr)
    eng.sensitivity = sensitivity
    _feed(eng, sig(seconds, sr))
    frames = _feed(eng, np.zeros(int(silence * sr), dtype=np.float32))
    return frames[-1]


def max_of(result, name):
    return float(getattr(result, name).max())


def test_kicks_keep_contrast_at_full_scale():
    lows = run(kicks(rate_hz=2, dbfs=0), seconds=10).low[-200:]
    assert lows.mean() < 0.75 and lows.min() < 0.35 and lows.max() > 0.8


def test_quiet_and_loud_music_look_the_same():
    q = run(kicks(2, -40), 10).low[-200:]
    l = run(kicks(2, 0), 10).low[-200:]
    assert abs(q.mean() - l.mean()) < 0.10 and q.max() > 0.8


def test_sustained_drone_neither_whites_out_nor_dies():
    assert 0.35 < run(tone(80, -30), 60).low[-1] < 0.65


def test_silence_decays_and_flags():
    f = run_then_silence(kicks(2, 0), 5, silence=1.0)
    assert max(f.low, f.mid, f.high) < 0.02 and f.is_silent


def test_below_gate_reads_as_silence():
    assert run(tone(80, -75), 5).low[-1] < 0.02


def test_band_routing():
    assert run(tone(80, -20), 2).low[-1] > 3 * max_of(run(tone(80, -20), 2), "high")
    assert run(tone(6000, -20), 2).high[-1] > 3 * max_of(run(tone(6000, -20), 2), "low")


def test_centroid_maps_log():
    assert run(tone(200, -20), 1).centroid[-1] < 0.2
    assert run(tone(6000, -20), 1).centroid[-1] > 0.8


def test_beats_counted_at_any_level():
    for db in (0, -40):
        assert 18 <= run(kicks(2, db), 10).beat_count[-1] <= 22


def test_beat_count_never_decreases():
    counts = run(kicks(3, -10), 6).beat_count
    assert np.all(np.diff(counts) >= 0)


def test_sensitivity_monotonic_and_keeps_silence():
    means = [run(kicks(2, 0), 10, sensitivity=s).low[-200:].mean() for s in (0.6, 1.0, 2.2)]
    assert means[0] < means[1] < means[2]
    f = run_then_silence(kicks(2, 0), 5, silence=1.0, sensitivity=2.2)
    assert max(f.low, f.mid, f.high) < 0.02
    quiet = run(lambda s, sr: np.zeros(int(s * sr), dtype=np.float32), 2, sensitivity=2.2)
    assert max(quiet.low.max(), quiet.mid.max(), quiet.high.max()) < 0.02


@pytest.mark.parametrize("sr", [44100, 48000])
def test_bands_follow_sample_rate(sr):
    r = run(tone(80, -20), 2, sr=sr)
    assert r.low[-1] > 0.3
    assert r.low[-1] > 3 * max(r.mid[-1], r.high[-1])


def test_hops_of_any_length_are_accepted():
    eng = DspEngine()
    for n in (1, 100, 513, 2048, 5000):
        f = eng.process(np.zeros(n, dtype=np.float32))
        assert isinstance(f, AudioFeatures)
    assert eng.latest is f
    assert AudioFeatures.SILENT.is_silent


# --- feed_silence / thread safety ---------------------------------------------------

def test_feed_silence_before_capture_does_not_use_up_warm_up():
    rng = np.random.default_rng(1)
    blocks = [(0.3 * rng.standard_normal(1024)).astype(np.float32) for _ in range(6)]
    a, b = DspEngine(), DspEngine()
    assert a.feed_silence(4) is None                 # no real audio yet: ignored
    for blk in blocks:
        ra, rb = a.process(blk), b.process(blk)
    assert ra == rb


def test_feed_silence_defers_to_a_newer_real_block():
    d = DspEngine()
    rng = np.random.default_rng(2)
    for _ in range(4):
        d.process((0.3 * rng.standard_normal(1024)).astype(np.float32))
    seen = d.latest
    d.process((0.3 * rng.standard_normal(1024)).astype(np.float32))
    assert d.feed_silence(1, if_latest=seen) is None  # a real block arrived after `seen`
    assert d.feed_silence(1, if_latest=d.latest) is not None


def test_process_and_feed_silence_can_run_concurrently():
    import threading
    d = DspEngine()
    rng = np.random.default_rng(3)
    loud = [(0.3 * rng.standard_normal(1024)).astype(np.float32) for _ in range(8)]
    for blk in loud[:4]:
        d.process(blk)
    errors, counts, stop = [], [], threading.Event()

    def audio():
        try:
            for i in range(300):
                d.process(loud[i % 8])
        except Exception as exc:
            errors.append(exc)
        stop.set()

    def render():
        try:
            while not stop.is_set():
                d.feed_silence(1)
                counts.append(d.latest.beat_count)
        except Exception as exc:
            errors.append(exc)

    ts = [threading.Thread(target=audio), threading.Thread(target=render)]
    [t.start() for t in ts]
    [t.join(30) for t in ts]
    assert not errors
    assert counts == sorted(counts)                  # beat_count never goes backwards
    f = d.latest
    assert all(np.isfinite(v) for v in (f.low, f.mid, f.high, f.energy))


# --- tempo and vocal envelope ---------------------------------------------------------

def test_bpm_locks_to_a_steady_kick_train():
    assert run(kicks(rate_hz=2, dbfs=-10), 8).bpm[-1] == pytest.approx(120, abs=3)


def test_bpm_folds_into_range():
    assert 60 <= run(kicks(rate_hz=4, dbfs=-10), 8).bpm[-1] <= 200


def test_bpm_is_zero_before_four_beats_and_in_silence():
    assert DspEngine().latest.bpm == 0.0 and AudioFeatures.SILENT.bpm == 0.0


def test_vocal_follows_a_mid_tone_not_a_kick():
    a = run(tone(800, -20), 2).vocal[-1]
    b = run(tone(50, -20), 2).vocal[-1]
    assert a > 0.5 and b < 0.15
