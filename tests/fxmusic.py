"""Task 23 phase 5: brightness and beat measurements for audio (au_) and motion (mo_) effects.

Every effect is rendered through the real effect code with features from the real DSP engine, fed a
synthetic 120 BPM kick/snare/hat track (same generator as the Task 23 audit). Brightness is the HSV value
of the output relative to the palette colour the effect sampled (the effect's own level, independent of
how dark the palette is at that point), exactly as in tests/test_ambient_brightness.py.
"""
import functools

import numpy as np

import engine.renderer as R
from engine.config import GAMMA, LED_MA_FULL, NUM_LEDS
from engine.dsp import DspEngine
from engine.effects import EFFECTS, Scene
from engine.palettes import CINEMA_PALETTES

SR, BLK = 44100, 1024
DT = BLK / SR
SECONDS, WARM = 12.0, 3.0
BPM = 120


def _music(seconds, bpm=BPM, gain=1.0, seed=7):
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    t = np.arange(n) / SR
    x = np.zeros(n)
    beat = 60.0 / bpm
    for k in range(int(seconds / beat) + 1):
        s = int(k * beat * SR)
        m = min(n - s, int(0.35 * SR))
        tt = np.arange(m) / SR
        x[s:s + m] += 0.8 * np.sin(2 * np.pi * (45 + 90 * np.exp(-tt * 35)) * tt) * np.exp(-tt * 14)     # kick
        if k % 2 == 1:                                                                                    # snare
            mm = min(n - s, int(0.2 * SR))
            x[s:s + mm] += 0.35 * rng.standard_normal(mm) * np.exp(-np.arange(mm) / SR * 22)
        for h in (0.0, 0.5):                                                                              # 8th hats
            s2 = int((k + h) * beat * SR)
            mm = min(max(n - s2, 0), int(0.05 * SR))
            if mm > 0:
                x[s2:s2 + mm] += 0.12 * rng.standard_normal(mm) * np.exp(-np.arange(mm) / SR * 70)
    x += 0.10 * np.sin(2 * np.pi * 82 * t) + 0.06 * np.sin(2 * np.pi * 220 * t) + 0.05 * np.sin(2 * np.pi * 330 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.5 * t))
    return (x / max(np.abs(x).max(), 1e-9) * 0.9 * gain).astype(np.float32), [k * beat for k in range(int(seconds / beat) + 1)]


@functools.cache
def track(gain=1.0):
    audio, beats = _music(SECONDS, gain=gain)
    dsp = DspEngine()
    feats = []
    for i in range(len(audio) // BLK):
        dsp.process(audio[i * BLK:(i + 1) * BLK])
        feats.append(dsp.latest)
    return tuple(feats), tuple(beats)


def _sat(f):
    v = f.max(-1)
    return np.where(v > 1e-6, (v - f.min(-1)) / np.maximum(v, 1e-6), 0.0)


def render(key, palette_id, ceiling=None, curve=None, gain=1.0):
    """Frames (after warm-up), the palette colour sampled for each LED, and the beat times."""
    pal = R._loop_gradient(CINEMA_PALETTES[palette_id].hex_stops)
    eff = EFFECTS[key]()
    if ceiling is not None:
        eff.ceiling, eff.curve = ceiling, curve
    taken, real = [], eff.sample

    def spy(pos):
        c = real(pos)
        taken.append(c)
        return c
    eff.sample = spy
    feats, beats = track(gain)
    frames, refs, cols = [], [], []
    for i, f in enumerate(feats):
        taken.clear()
        frames.append(eff.render(Scene(dt=DT, t=i * DT, features=f, palette=pal)))
        last = taken[-1] if taken else None
        ok = last is not None and np.shape(last) == (NUM_LEDS, 3)
        refs.append(last.max(-1) if ok else np.ones(NUM_LEDS))
        cols.append(last if ok else None)
    w = int(WARM / DT)
    return np.array(frames)[w:], np.array(refs)[w:], [b - WARM for b in beats if b > WARM + 0.4], cols[w:]


def measure(key, palette_id, ceiling=None, curve=None, gain=1.0):
    frames, vref, beats, cols = render(key, palette_id, ceiling, curve, gain)
    v = frames.max(-1)
    ok = vref >= 0.2                                             # palette colour not near black
    ok = ok | ~ok.any(1, keepdims=True)
    lv = np.where(ok, v / np.maximum(vref, 1e-6), np.nan)
    lit = (v > 0.25) & ok
    top1 = np.nanmax(np.where(ok, lv, 0.0), axis=1)              # brightest LED of each frame, vs its palette colour
    ratios = []                                                  # output saturation over the sampled colour's own
    for fr, c in zip(frames, cols):
        if c is None:
            continue
        cs, so = _sat(c), _sat(fr)
        use = (cs > 0.2) & (fr.max(-1) > 0.25)
        if use.any():
            ratios.append(float((so[use] / cs[use]).mean()))
    duty = np.rint(255 * np.clip(frames, 0, 1) ** GAMMA)
    ma = duty.reshape(len(duty), -1).sum(1) / 255 * LED_MA_FULL / 3 + NUM_LEDS
    frame_l = v.mean(1)
    flux = np.abs(np.diff(v, axis=0)).mean(1)
    hi_f, lo_f, hi_m, hi_p, hi_pk = [], [], [], [], []
    for b in beats:
        i = int(b / DT)
        if i + 14 >= len(v):
            continue
        hi_f.append(flux[i:i + 4].mean())
        lo_f.append(flux[i + 6:i + 13].mean())
        hi_m.append(frame_l[i:i + 4].max())
        hi_p.append(np.percentile(v[i:i + 4], 99))
        hi_pk.append(frame_l[max(i - 5, 0):max(i - 1, 1)].mean())
    return {"peak_lv": float(np.nanmax(lv)), "top1_med": float(np.median(top1)), "top1_p25": float(np.percentile(top1, 25)),
            "lit_lv": float(np.nanmean(lv[lit])) if lit.any() else 0.0,
            "sat_ratio": float(np.mean(ratios)) if ratios else 1.0,
            "ma_max": float(ma.max()), "ma_mean": float(ma.mean()), "white": float((v >= 0.99).mean(1).max()),
            "peak": float(v.max()), "p99": float(np.percentile(v, 99)), "lit_share": float(lit.mean()),
            "flux_ratio": float(np.mean(hi_f) / max(np.mean(lo_f), 1e-9)) if hi_f else 0.0,
            "mean_rise": float(np.mean(hi_m) / max(np.median(frame_l), 1e-9)) if hi_m else 0.0,
            "p99_rise": float(np.mean(hi_p) / max(np.median(np.percentile(v, 99, axis=1)), 1e-9)) if hi_p else 0.0,
            "series": frame_l,
            "beat_contrast": float(np.mean(hi_m) / max(np.mean(hi_pk), 1e-4)) if hi_m else 0.0}


# --- the audio standard (Task 23 phase 5) -------------------------------------------------------
# Relative to the palette colour the effect samples (the audit's "p99 >= 0.7, peak >= 0.9" reads the same
# way once dark palette stops are factored out), measured over the loud track above on three palettes.
STANDARD = {"peak_lv": 0.90,       # the effect reaches its palette's full colour at least once
            "top1_med": 0.75,      # brightest LED of a typical frame: at least this share of its palette colour
            "lit_lv": 0.45,        # lit LEDs on average: at least this share of their palette colour
            "sat_ratio": 0.80}     # lit pixels keep this share of the sampled colour's saturation
WHITE_MAX = 0.5                    # share of LEDs at V >= 0.99 in the busiest frame
MA_MAX = 2300.0                    # the power budget
# Effects whose identity is sparse events (a bolt now and then): a typical frame is dark by design.
RELAXED = {"au_crest_lightning": {"top1_med": 0.35},
           "mo_ginzburg_landau": {},                       # over budget (4.6 A raw): fails only on power, uncalibrated
           "mo_gradient_scroll": {},                       # over budget (2.5 A raw): fails only on power, uncalibrated
           "mo_dam_break": {"top1_med": 0.55},            # a front sweeping an otherwise quiet strip; 0.8/0.9 keeps hot palettes at 2051 mA, (0.6,0.8) would hit 2927
           "mo_chromatic_wavefront": {"peak_lv": 0.85},   # whole-strip wash: 4.9 A raw on hot palettes at baseline, power-limited, uncalibrated
           "au_fput_recurrence": {"top1_med": 0.20},   # sparse chain of masses; lifting a typical frame to 0.75 needs > 2.6 A on tokyo_midnight
           "au_kondo_cloud": {"top1_med": 0.70, "lit_lv": 0.40},   # faint cloud by design; every lift costs identity or > 0.85 A for 0.05 of lit level
           "au_raga_ribbon": {"top1_med": 0.70},          # 0.9/0.9: hottest palette stays 2074 mA; (0.85,0.85) would exceed 2300
           "au_resonant_strings": {"top1_med": 0.55},     # already 3.2 A raw on hot palettes at baseline: power-limited, uncalibrated
           "au_soft_flash": {"peak_lv": 0.75, "top1_med": 0.25},        # a flash by design (beat contrast 3.9); 3.5 A raw on hot palettes at baseline: power-limited
           "au_stochastic_resonance": {"peak_lv": 0.85},                # 2.5 A raw on hot palettes at baseline: power-limited
           "au_vacuum_rabi": {"peak_lv": 0.80, "top1_med": 0.45},       # 2.5 A raw on hot palettes at baseline: power-limited
           "au_quantum_zeno": {"peak_lv": 0.85},          # isolated: gate and brightness are frozen (never calibrated)
           "au_meissner_expulsion": {"peak_lv": 0.70, "top1_med": 0.65},   # over-budget wash: fails only on power
           "au_bz_clock": {"top1_med": 0.60}}      # a wash of travelling waves: its dips are the effect; 0.9/0.85 keeps all 36 palettes under 2.3 A


def limits(key):
    return {**STANDARD, **RELAXED.get(key, {})}


def why(m, key):
    lim = limits(key)
    bad = [n for n, t in lim.items() if m[n] < t]
    return bad + (["power"] if m["ma_max"] > MA_MAX else []) + (["white"] if m["white"] > WHITE_MAX else [])


def standard_ok(m, key=None):
    return not why(m, key)


# --- beat-contrast ("B") effects ---------------------------------------------------------------
# An audio effect has no visible beat on a palette when, averaged over the beats of the 120 BPM track,
#   flux_ratio < 1.3 (frame-to-frame change 0-93 ms after the beat vs 140-300 ms after)  and
#   mean_rise < 1.1 (mean frame V in the first 93 ms vs the median frame)               and
#   p99_rise < 1.1 (99th-percentile V in the first 93 ms vs the median frame's).
# BEAT_TARGETS are the effects for which that holds on all three palettes (approved Phase 5 list).
def no_visible_beat(m):
    return m["flux_ratio"] < 1.3 and m["mean_rise"] < 1.1 and m["p99_rise"] < 1.1


BEAT_TARGETS = ("au_doppler_wave", "au_faraday_ripples", "au_golden_lotus", "au_kick_fountain", "au_landau_zener",
                "au_mach_cone", "au_mathieu_tongues", "au_overtone_shimmer", "au_pressure_wave", "au_quantum_zeno",
                "au_resonant_strings", "au_ripple_tank", "au_spectrum_scroll", "au_string_section",
                "au_synchrotron_beaming", "au_tempo_pendulum", "au_treble_glitter")
