"""Task 23 phase 4: every ambient (am_) effect keeps vibrant colour on every frame, not just at peaks.

Measured per effect through the real effect code with a steady ambient scene (ambient effects
ignore the audio) on three palettes. V is the HSV value (max channel) of the perceptual frame,
so the check is palette-independent: a pixel at V=1 is the palette's own full-strength colour.
"""

import numpy as np
import pytest

import engine.renderer as R
from engine.config import GAMMA, LED_MA_FULL, NUM_LEDS, POWER_BUDGET_MA
from engine.effects import EFFECTS, Scene
from engine.palettes import CINEMA_PALETTES
from tests.fxkit import feat

AMBIENT = sorted(k for k in EFFECTS if k.startswith("am_"))
PALETTES = ("tokyo_midnight", "acid_rain", "emerald_terminal")
DT, SECONDS, WARM = 1 / 40, 18, 4

# Per-frame brightness standard for an ambient effect (HSV value):
TOP_MEDIAN = 0.65     # typical frame: its 98th-percentile LED is at least this share of its palette colour
TOP_P10 = 0.45        # worst 10% of frames: still at least this strong (no dull stretches)
MEAN_MEDIAN = 0.18    # typical frame: lit LEDs average at least this share of their palette colour
SAT_KEEP = 0.80       # lit pixels keep at least this share of the saturation of the palette colour they sample
# Pieces whose identity is a uniform wash, a breathing envelope or waves at rest: a full-strip level of
# 0.65 would draw ~3 A (the power budget is 2.3 A), and their dips are the effect. Relaxed, never dropped.
RELAXED = {   # key -> (TOP_MEDIAN, TOP_P10)
    "am_dissipative_structure": (0.48, 0.38), "am_entropy_fluctuation": (0.50, 0.38),
    "am_lorenz_lattice": (0.50, 0.38), "am_tungsten_glow": (0.50, 0.38),
    "am_slow_breath": (0.50, 0.30), "am_singing_bowl": (0.50, 0.28), "am_fhn_reef": (0.60, 0.25),
}
MEAN_MAX = 0.50       # an ambient piece stays calm: typical frame mean V never above this
WHITE_MAX = 0.12      # share of LEDs at V >= 0.99 in the busiest frame: no blown-out frames
MA_CAP = 0.65 * POWER_BUDGET_MA   # ambient never needs more than this share of the power budget


def _scene(palette, t):
    return Scene(dt=DT, t=t, features=feat(energy=0.3, is_silent=True), palette=palette)


def _sat(f):
    v = f.max(-1)
    return np.where(v > 1e-6, (v - f.min(-1)) / np.maximum(v, 1e-6), 0.0)


def measure(key, palette_id, ceiling=None, curve=None):
    """Brightness of the effect itself, independent of how dark the palette is at the positions it
    samples: `lv` is each lit LED's output value over the palette colour it sampled (its level)."""
    pal = R._loop_gradient(CINEMA_PALETTES[palette_id].hex_stops)
    eff = EFFECTS[key]()
    if ceiling is not None:
        eff.ceiling, eff.curve = ceiling, curve
    taken = []
    real = eff.sample

    def spy(pos):
        c = real(pos)
        taken.append(c)
        return c
    eff.sample = spy
    frames, refs, ratios = [], [], []
    for i in range(SECONDS * 40):
        taken.clear()
        frames.append(eff.render(_scene(pal, i * DT)))
        if i >= WARM * 40 and taken and np.shape(taken[-1]) == (NUM_LEDS, 3):
            cs, so = _sat(taken[-1]), _sat(frames[-1])
            use = (cs > 0.2) & (frames[-1].max(-1) > 0.25)
            if use.any():
                ratios.append(float((so[use] / cs[use]).mean()))
        last = taken[-1] if taken else None
        refs.append(last.max(-1) if last is not None and np.shape(last) == (NUM_LEDS, 3) else np.ones(NUM_LEDS))
    frames = np.array(frames)[WARM * 40:]
    vref = np.array(refs)[WARM * 40:]
    v = frames.max(-1)                                          # (frames, LEDs)
    ok = vref >= 0.2                                            # LEDs whose palette colour is not near black
    ok = ok | ~ok.any(1, keepdims=True)                          # a frame sampling only dark colours: judge as is
    lv = np.where(ok, v / np.maximum(vref, 1e-6), np.nan)
    top = np.nanpercentile(lv, 98, axis=1)
    mean_lv = np.nanmean(lv, axis=1)
    lit = v > 0.25
    sat_out = _sat(frames)
    sat = float(sat_out[lit].mean()) if lit.any() else 0.0
    ref = pal.sample(np.linspace(0, 1, NUM_LEDS, endpoint=False)).astype(np.float64)
    ref_sat = float(_sat(ref)[ref.max(-1) > 0.25].mean())
    duty = np.rint(255 * np.clip(frames, 0, 1) ** GAMMA)
    ma = duty.reshape(len(duty), -1).sum(1) / 255 * LED_MA_FULL / 3 + NUM_LEDS
    return {"top_med": float(np.median(top)), "top_p10": float(np.percentile(top, 10)),
            "mean_med": float(np.median(v.mean(1))), "lv_mean": float(np.median(mean_lv)),
            "sat": sat, "sat_ratio": float(np.mean(ratios)) if ratios else sat / max(ref_sat, 1e-6), "ma_max": float(ma.max()),
            "peak": float(v.max()), "white": float((v >= 0.99).mean(1).max())}


def test_there_are_65_ambient_effects():
    assert len(AMBIENT) == 65


@pytest.mark.parametrize("palette_id", PALETTES)
@pytest.mark.parametrize("key", AMBIENT)
def test_ambient_effect_is_vibrant_on_every_frame(key, palette_id):
    m = measure(key, palette_id)
    assert standard_ok(m, key), (_why(m, key), m)


def _limits(key):
    return RELAXED.get(key, (TOP_MEDIAN, TOP_P10))


def standard_ok(m, key=None):
    top, p10 = _limits(key)
    return (m["top_med"] >= top and m["top_p10"] >= p10 and m["lv_mean"] >= MEAN_MEDIAN
            and m["sat_ratio"] >= SAT_KEEP and m["mean_med"] <= MEAN_MAX and m["white"] <= WHITE_MAX
            and m["ma_max"] <= MA_CAP and m["peak"] <= 1.0)


def _why(m, key):
    top, p10 = _limits(key)
    bad = [n for n, ok in (("top_med", m["top_med"] >= top), ("top_p10", m["top_p10"] >= p10),
                           ("lv_mean", m["lv_mean"] >= MEAN_MEDIAN), ("sat_ratio", m["sat_ratio"] >= SAT_KEEP),
                           ("mean_max", m["mean_med"] <= MEAN_MAX), ("white", m["white"] <= WHITE_MAX),
                           ("power", m["ma_max"] <= MA_CAP)) if not ok]
    return bad


# --- the per-effect tone curve ---------------------------------------------------------------

from engine import fx_ambient  # noqa: E402


def test_tone_defaults_leave_the_level_untouched():
    x = np.linspace(0, 1, 101)
    assert np.array_equal(fx_ambient.tone(x, 1.0, 1.0), x)


def test_tone_lifts_without_clipping():
    x = np.linspace(0, 1.5, 301)
    y = fx_ambient.tone(x, 0.5, 0.8)
    assert y[0] == 0.0 and y.max() <= 1.0
    assert (np.diff(y) > 0).all()                               # still strictly increasing: no flat clip
    assert fx_ambient.tone(np.array([0.5]), 0.5, 1.0)[0] > 0.5   # a lower ceiling brightens
    lo = x[(x > 0) & (x <= 0.8)]
    assert (fx_ambient.tone(lo, 1.0, 0.7) > lo).all()           # curve < 1 lifts mids


def test_calibration_table_covers_exactly_the_failing_effects():
    assert set(fx_ambient._CALIBRATION) <= set(AMBIENT)
    for ceiling, curve in fx_ambient._CALIBRATION.values():
        assert 0.1 <= ceiling <= 1.0 and 0.5 <= curve <= 2.0     # bounded, never an arbitrary boost
