import time

import numpy as np
import pytest

from engine.color import GAMMA_LUT
from engine.config import GAMMA, POWER_BUDGET_MA
from engine.pipeline import FrameFinisher

DT = 1 / 40


def _flash_count(lums, threshold=0.10):
    """Flashes as WCAG 2.3.1 counts them: pairs of opposing swings of more than `threshold`
    between turning points (rise then fall, or fall then rise)."""
    ext, direction, swings = lums[0], 0, 0
    for v in lums[1:]:
        d = v - ext
        sign = 1 if d > 0 else -1
        if abs(d) > threshold and sign != direction:
            direction, ext, swings = sign, v, swings + 1
        elif d * direction > 0:
            ext = v
    return swings // 2


def test_black_stays_exact_black():
    f = np.zeros((148, 3), np.float32); f[:10] = 0.8
    out = FrameFinisher().finish(f, 0.025, hour=12)
    assert (out[10:] == 0).all()


def test_black_stays_black_every_frame_with_dither():
    fin = FrameFinisher()
    f = np.zeros((148, 3), np.float32); f[:50] = 0.37
    for _ in range(100):
        out = fin.finish(f, DT, hour=12)
        assert (out[50:] == 0).all()
    # a pixel that switches off after being lit does not carry error into the dark
    assert (fin.finish(np.zeros_like(f), DT, hour=12) == 0).all()


def test_gamma_matches_lut_without_dither():
    f = np.full((148, 3), 128/255, np.float32)
    assert (FrameFinisher(dither=False).finish(f, 0.025, hour=12) == 49).all()
    assert GAMMA_LUT[128] == 49


def test_dither_averages_to_target_and_leaves_darks_alone():
    target = 48.5
    v = (target / 255.0) ** (1 / GAMMA)
    f = np.full((148, 3), v, np.float32)
    fin = FrameFinisher(circadian=False)
    outs = np.stack([fin.finish(f, DT) for _ in range(64)]).astype(np.float64)
    assert (np.abs(outs.mean(axis=0) - target) < 0.5).all()
    assert set(np.unique(outs)) <= {48.0, 49.0}
    assert len(np.unique(outs)) == 2  # it really toggles

    dark_v = (1.4 / 255.0) ** (1 / GAMMA)  # duty 1.4 < 2.0
    fd = np.full((148, 3), dark_v, np.float32)
    fin = FrameFinisher(circadian=False)
    outs = np.stack([fin.finish(fd, DT) for _ in range(64)])
    assert (outs == outs[0]).all()


def test_power_budget_scales_white_and_keeps_contrast():
    f = np.ones((148, 3), np.float32); f[::2] = 0
    out = FrameFinisher(dither=False).finish(f, 0.025, hour=12)
    assert FrameFinisher.estimate_ma(out) <= POWER_BUDGET_MA
    assert (out[::2] == 0).all()
    assert (out[1::2] > 0).all()
    full = np.ones((148, 3), np.float32)
    assert FrameFinisher.estimate_ma(FrameFinisher(dither=False).finish(full, 0.025, hour=12)) <= POWER_BUDGET_MA


def test_power_budget_never_lifts_zero_pixels_with_dither():
    f = np.ones((148, 3), np.float32); f[:, 1] = 0
    fin = FrameFinisher()
    for _ in range(20):
        out = fin.finish(f, DT, hour=12)
        assert (out[:, 1] == 0).all()
        assert FrameFinisher.estimate_ma(out) <= POWER_BUDGET_MA


def test_small_frames_are_not_scaled():
    f = np.zeros((148, 3), np.float32); f[:5] = 1.0
    out = FrameFinisher(dither=False).finish(f, 0.025, hour=12)
    assert FrameFinisher.estimate_ma(out) < POWER_BUDGET_MA
    assert (out[:5] == 255).all()
    mid = np.full((148, 3), 0.5, np.float32)
    out = FrameFinisher(dither=False).finish(mid, 0.025, hour=12)
    assert (out == GAMMA_LUT[128]).all()


def test_estimate_ma_formula():
    assert FrameFinisher.estimate_ma(np.zeros((148, 3), np.uint8)) == 148
    assert FrameFinisher.estimate_ma(np.full((148, 3), 255, np.uint8)) == pytest.approx(148 * 55 + 148)


def test_flash_limiter_caps_full_strip_strobe():
    # Counted on the finisher's OUTPUT, as post-gamma mean luminance (mean of the uint8 duty / 255).
    fin = FrameFinisher(dither=False)
    on = np.ones((148, 3), np.float32)
    off = np.zeros((148, 3), np.float32)
    lums, active = [], []
    for i in range(120):  # 3 s at 40 FPS; 8 Hz = 5-frame period
        out = fin.finish(on if (i % 5) < 2.5 else off, DT, hour=12)
        lums.append(out.mean() / 255.0)
        active.append(fin.anti_strobe_active)
    lums = np.array(lums)
    assert all(active[40:])
    unlimited = np.array([1.0 if (i % 5) < 2.5 else 0.0 for i in range(40)])
    assert _flash_count(unlimited) >= 7                      # sanity: the raw input flashes 8/s
    assert any(active[:40]) and not active[0]                # it engages within the first second
    for start in (40, 60, 80):
        assert _flash_count(lums[start:start + 40]) <= 3
    assert _flash_count(lums[40:]) <= 3 * 2
    assert lums[40:].max() - lums[40:].min() < 0.10


def _weighted_lum(out):
    return float((out.astype(np.float64) / 255.0 @ np.array([0.2126, 0.7152, 0.0722])).mean())


@pytest.mark.parametrize("encoded", [False, True])
def test_flash_limiter_caps_strobe_for_both_encodings(encoded):
    fin = FrameFinisher(dither=False)
    on, off = np.ones((148, 3), np.float32), np.zeros((148, 3), np.float32)
    lums = []
    for i in range(120):
        out = fin.finish(on if (i % 5) < 2.5 else off, DT, hour=12, encoded=encoded)
        lums.append(out.mean() / 255.0)
    lums = np.array(lums)
    assert fin.anti_strobe_active
    assert lums[40:].max() - lums[40:].min() < 0.10
    assert lums[40:].max() <= 0.10
    for start in (40, 60, 80):
        assert _flash_count(lums[start:start + 40]) <= 3


def test_flash_limiter_catches_colour_swap_strobe():
    fin = FrameFinisher(dither=False)
    red = np.zeros((148, 3), np.float32); red[:, 0] = 1.0
    green = np.zeros((148, 3), np.float32); green[:, 1] = 1.0
    lums = []
    for i in range(120):
        out = fin.finish(red if (i % 5) < 2.5 else green, DT, hour=12)
        assert (out[:, 2] == 0).all()
        lums.append(_weighted_lum(out))
    lums = np.array(lums)
    assert fin.anti_strobe_active
    assert lums[40:].max() - lums[40:].min() < 0.10
    for start in (40, 60, 80):
        assert _flash_count(lums[start:start + 40]) <= 3


def test_flash_limiter_catches_saturated_red_flash_at_constant_luminance():
    fin = FrameFinisher(dither=False)
    red = np.zeros((148, 3), np.float32); red[:, 0] = 0.8
    grey = np.full((148, 3), 0.42, np.float32)  # same weighted luminance as the red (0.125), no red term
    for i in range(80):
        fin.finish(red if (i % 5) < 2.5 else grey, DT, hour=12)
    assert fin.anti_strobe_active


def test_flash_limiter_ignores_moving_comets_and_keeps_black():
    fin = FrameFinisher(dither=False)
    base = np.zeros((148, 3), np.float32)
    base[:15] = np.linspace(1.0, 0.2, 15, dtype=np.float32)[:, None]
    step = round(148 * 8 / 40)  # 8 laps per second
    for i in range(120):
        frame = np.roll(base, step * i, axis=0)
        out = fin.finish(frame, DT, hour=12)
        assert not fin.anti_strobe_active
        assert (out[frame.max(axis=1) == 0] == 0).all()
        assert out.any()

    # half the strip strobing: limiter engages, the other half stays exactly 0
    fin = FrameFinisher(dither=False)
    on = np.zeros((148, 3), np.float32); on[:74] = 1.0
    off = np.zeros((148, 3), np.float32)
    for i in range(120):
        out = fin.finish(on if (i % 5) < 2.5 else off, DT, hour=12)
        assert (out[74:] == 0).all()
    assert fin.anti_strobe_active


def test_circadian_shifts_at_night_only():
    f = np.full((148, 3), 0.5, np.float32)
    day = FrameFinisher(dither=False, circadian=True)
    ref = day.finish(f, DT, hour=12)
    assert not day.circadian_active and day.melanopic_attenuation == 1.0
    assert (ref == GAMMA_LUT[128]).all()

    night = FrameFinisher(dither=False)
    out = night.finish(f, DT, hour=22)
    assert night.circadian_active and night.melanopic_attenuation == pytest.approx(0.65)
    expected = GAMMA_LUT[np.rint(f * np.array([1.08, 0.92, 0.65], np.float32) * 255).astype(int)]
    assert (out == expected).all()
    assert out[0, 2] < out[0, 1] < out[0, 0]

    for hour, active in ((20, True), (5, True), (6, False), (19, False), (0, True)):
        fin = FrameFinisher(dither=False)
        fin.finish(f, DT, hour=hour)
        assert fin.circadian_active is active, hour

    off = FrameFinisher(dither=False, circadian=False)
    assert (off.finish(f, DT, hour=22) == ref).all() and not off.circadian_active


def test_fade_in_rises_smoothly_from_black():
    from engine.motion import ease_in_out_cubic
    fin = FrameFinisher(dither=False)
    f = np.ones((148, 3), np.float32) * 0.5
    assert fin.fade_gain == 1.0
    fin.start_fade_in(0.5)
    assert fin.fade_gain == 0.0
    gains, outs = [], []
    for _ in range(20):
        outs.append(fin.finish(f, DT, hour=12).mean())
        gains.append(fin.fade_gain)
    assert all(b > a for a, b in zip(gains, gains[1:]))
    assert gains[-1] == pytest.approx(1.0)
    assert gains == pytest.approx([ease_in_out_cubic((i + 1) / 20) for i in range(20)])
    assert all(b >= a for a, b in zip(outs, outs[1:])) and outs[0] < outs[-1]
    assert (fin.finish(f, DT, hour=12) == GAMMA_LUT[128]).all()


def test_encoded_frames_skip_gamma():
    f = np.full((148, 3), 0.2, np.float32)  # under the power budget, so only gamma could change it
    out = FrameFinisher().finish(f, DT, hour=12, encoded=True)
    assert (out == round(0.2 * 255)).all()
    # circadian still applies
    night = FrameFinisher().finish(f, DT, hour=22, encoded=True)
    assert night[0, 2] == round(0.2 * 0.65 * 255) and night[0, 0] > round(0.2 * 255)
    # power budget still applies
    full = FrameFinisher().finish(np.ones((148, 3), np.float32), DT, hour=12, encoded=True)
    assert FrameFinisher.estimate_ma(full) <= POWER_BUDGET_MA


@pytest.mark.perf
def test_full_pipeline_under_3ms():
    import json
    from pathlib import Path

    from engine.color import EMERALD
    from engine.dsp import AudioFeatures
    from engine.effects import EFFECTS, Scene
    from engine.patterns import PatternRenderer

    renderer = PatternRenderer.default()
    data = json.loads((Path(__file__).resolve().parent.parent / "static" / "patterns_data.json")
                      .read_text(encoding="utf-8"))
    by_cat = {}
    for p in data:
        by_cat.setdefault(p["category"], []).append(int(p["id"]))
    pids = [ids[0] for ids in by_cat.values()] + [ids[-1] for ids in by_cat.values()]

    feats = AudioFeatures.SILENT
    jobs = []
    for name, factory in EFFECTS.items():
        eff = factory()
        jobs.append((name, lambda t, e=eff: (
            e.render(Scene(dt=DT, t=t, features=feats, palette=EMERALD)), e.encoded)))
    for pid in pids:
        jobs.append((f"pattern {pid}", lambda t, pid=pid: (renderer.render(pid, DT, 50, 1.0), False)))

    for label, job in jobs:
        fin = FrameFinisher()
        times = []
        for i in range(400):
            t0 = time.perf_counter()
            frame, enc = job((i + 1) * DT)
            fin.finish(frame, DT, hour=12, encoded=enc)
            times.append(time.perf_counter() - t0)
        p99 = float(np.percentile(times, 99)) * 1000
        print(f"{label}: p99 {p99:.3f} ms")
        assert p99 < 3.0, f"{label} p99 {p99:.2f} ms"


# -- beat effects through the real finisher (WCAG 2.3.1, linear light) -------------------
_LUMA = np.array([0.2126, 0.7152, 0.0722])


def _beat_features(effect, bps):
    from tests.fxkit import feat
    sq = lambda t: float(int(t * bps * 2) % 2 == 0)       # bps on/off cycles per second
    if effect == "strobe":
        return lambda t: feat(beat_count=int(t * bps) + 1, beat_strength=1.0, energy=1.0)
    return lambda t: feat(beat_count=int(t * bps) + 1, beat_strength=1.0, energy=sq(t),
                          flux=0.02, centroid=sq(t))


@pytest.mark.parametrize("bps", [2, 3, 8])
@pytest.mark.parametrize("effect", ["strobe", "drop_storm"])
def test_beat_effects_through_the_finisher_stay_within_three_flashes_and_keep_their_peak(effect, bps):
    from engine.effects import EFFECTS, Scene
    from tests.test_fx_beat import _app_palettes, _flash_pairs, _worst_window
    full = FrameFinisher(dither=True, circadian=False).finish(np.ones((148, 3), np.float32), DT)
    peak_ref = float(full.astype(np.float64).mean())             # white at the power budget
    fn = _beat_features(effect, bps)
    for name, pal in _app_palettes().items():
        e, fin = EFFECTS[effect](), FrameFinisher(dither=True, circadian=False)
        t, times, lums, flash_means = 0.0, [], [], []
        for _ in range(6 * 40):
            t += DT
            frame = e.render(Scene(dt=DT, t=t, features=fn(t), palette=pal))
            out = fin.finish(frame, DT, encoded=e.encoded)
            times.append(t)
            lums.append(float((out.astype(np.float64) / 255.0 @ _LUMA).mean()))   # emitted light
            if t > 1.0 and frame.min() >= 0.99:
                flash_means.append(float(out.astype(np.float64).mean()))
        assert _worst_window(_flash_pairs(times, lums)) <= 3, (effect, bps, name)
        if effect == "strobe":
            assert flash_means, (bps, name)
            assert min(flash_means) >= 0.9 * peak_ref, (bps, name, min(flash_means), peak_ref)


def test_two_flashes_per_second_do_not_engage_the_backstop():
    # Two real flashes a second are four opposing swings: WCAG counts them as two flashes.
    fin = FrameFinisher(dither=False)
    on, off = np.ones((148, 3), np.float32), np.zeros((148, 3), np.float32)
    for i in range(40 * 4):
        fin.finish(on if (i % 20) < 2 else off, DT, hour=12)
        assert not fin.anti_strobe_active, i


# --- Task 23 phase 2: brightness, colour, beat response, clipping, double gamma -----------

def _pulse_gain(bpm, seconds=8.0):
    fin = FrameFinisher(dither=False, circadian=False)
    period, gains = 60.0 / bpm, []
    for i in range(int(seconds / 0.025)):
        ph = ((i * 0.025) % period) / period
        fin.finish(np.full((148, 3), 0.15 + 0.75 * np.exp(-ph * 8), np.float32), 0.025, hour=12)
        gains.append(fin._limit_gain)
    return np.array(gains[80:])


@pytest.mark.parametrize("bpm", [100, 120, 160])
def test_kicks_up_to_160_bpm_are_not_limited(bpm):
    assert (_pulse_gain(bpm) >= 0.999).all()


@pytest.mark.parametrize("bpm", [190, 200, 240])
def test_kicks_above_three_per_second_stay_limited(bpm):
    g = _pulse_gain(bpm)
    assert (g < 0.999).mean() > 0.9 and g.min() <= 0.2


def test_night_keeps_saturated_blue_visible_but_still_cuts_it():
    blue = np.tile(np.array([[0, 0, 0.8]], np.float32), (148, 1))
    day = FrameFinisher(dither=False).finish(blue, DT, hour=12)[0, 2]
    night = FrameFinisher(dither=False).finish(blue, DT, hour=22)[0, 2]
    assert 0.25 * day <= night <= 0.6 * day            # was 0.15x with the 0.45 gain


def test_gamma_is_applied_exactly_once():
    f = np.full((148, 3), 0.4, np.float32)
    once = int(round(255 * 0.4 ** 2.4))
    assert abs(int(FrameFinisher(dither=False, circadian=False).finish(f, DT, hour=12)[0, 0]) - once) <= 1
    assert (FrameFinisher(circadian=False).finish(np.full((148, 3), once / 255, np.float32), DT, hour=12,
                                                  encoded=True) == once).all()


def test_bright_saturated_frame_does_not_clip_hue():
    f = np.tile(np.array([[1.0, 0.5, 0.0]], np.float32), (20, 1))
    f = np.vstack([f, np.zeros((128, 3), np.float32)])
    out = FrameFinisher(dither=False, circadian=False).finish(f, DT, hour=12)
    assert out[0, 0] == 255 and 0 < out[0, 1] < 255 and out[0, 2] == 0 and (out[20:] == 0).all()
