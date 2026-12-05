"""Ambient effects (Task 10): one test per pinned property."""
import time
from types import SimpleNamespace

import numpy as np
import pytest

from engine.color import EMERALD, kelvin_to_rgb, oklab_to_oklch, srgb_to_oklab
from engine.config import NUM_LEDS
from engine.dsp import AudioFeatures
from engine.effects import Scene
from engine.fx_ambient import EFFECTS
from engine.renderer import resolve_preset
from tests.fxkit import feat, lum, run

NEW = ("solid", "candle", "breathe", "sunset", "aurora", "rainbow_drift", "ocean", "cyberpunk",
       "party_rainbow", "meteor_rain")
DT = 1 / 40


def _lch(rgb):
    lch = oklab_to_oklch(srgb_to_oklab(np.asarray(rgb, dtype=np.float64)))
    lch[:, 2] = np.degrees(lch[:, 2]) % 360.0
    return lch


def _hue_diff(a, b):
    return (a - b + 180.0) % 360.0 - 180.0


def test_all_ten_are_registered():
    for mode in NEW:
        assert mode in EFFECTS


def test_solid_frames_are_identical_and_equal_solid_rgb():
    rgb = (0.2, 0.6, 0.9)
    e = EFFECTS["solid"]()
    assert e.encoded                         # duty values: the finisher must not gamma them again
    frames = run(e, 100, solid_rgb=rgb)
    expect = (np.array(rgb) ** 1.7).astype(np.float32)      # the legacy 1.7 curve
    for f in frames:
        assert np.allclose(f, expect, atol=1e-7)
        assert np.array_equal(f, frames[0])


@pytest.mark.parametrize("colour", [(255, 30, 80), (128, 128, 128), (0, 0, 255), (10, 200, 30)])
def test_solid_through_the_renderer_matches_the_legacy_zone_path(colour):
    from tests.test_renderer import make, run as rrun
    c = np.array(colour, dtype=float)
    duty = np.power(c / 255.0, 1.7) * 255.0           # what the old path put in zone1/zone2
    old, _, dsp_o, _ = make(mode="zone_test", zone1_rgb=duty, zone2_rgb=duty)
    new, _, dsp_n, _ = make(mode="solid", custom_color=c)
    want = rrun(old, dsp_o, 1.0)[-1]
    frames = rrun(new, dsp_n, 1.0)
    assert np.array_equal(frames[-1], want)
    assert all(np.array_equal(f, frames[-1]) for f in frames[-40:])
    more = [new.tick(0.025) for _ in range(100)]
    assert all(np.array_equal(f, more[0]) for f in more)


def test_breathe_through_the_renderer_keeps_green_and_blue_at_zero():
    from tests.test_renderer import make, run as rrun
    r, _, dsp, _ = make(mode="breathe")
    for f in rrun(r, dsp, 3.0):
        assert f[:, 1].max() == 0 and f[:, 2].max() == 0


def test_unknown_panel_id_renders_via_the_zone_bridge_fallback():
    from tests.test_renderer import make
    assert resolve_preset("not_a_real_mode") == "zone_bridge"
    r, *_ = make(mode="not_a_real_mode")
    f = r.tick(DT)
    assert f.shape == (NUM_LEDS, 3) and f.dtype == np.uint8


def _ratios(rgb):
    r, g, b = rgb
    return g / r, b / r


def test_candle_lit_leds_are_warm_ordered_r_ge_g_gt_b():
    for f in run(EFFECTS["candle"](), 400):
        lit = f[f.max(axis=1) > 0.02]
        assert len(lit) == NUM_LEDS
        assert np.all(lit[:, 0] >= lit[:, 1]) and np.all(lit[:, 1] > lit[:, 2])


def test_candle_luminance_changes_at_most_0_08_per_frame():
    frames = run(EFFECTS["candle"](), 800)
    mean = np.array([lum(f) for f in frames])
    assert np.abs(np.diff(mean)).max() <= 0.08
    w = np.array([0.2126, 0.7152, 0.0722])
    per_led = np.stack([f.astype(np.float64) @ w for f in frames])
    assert np.abs(np.diff(per_led, axis=0)).max() <= 0.08


def test_candle_colour_stays_between_2200k_and_2700k():
    """Measure: G/R and B/R chromaticity ratios of every lit LED lie between those of
    kelvin_to_rgb(2200) and kelvin_to_rgb(2700), with 0.02 slack."""
    lo = _ratios(kelvin_to_rgb(2200))
    hi = _ratios(kelvin_to_rgb(2700))
    for f in run(EFFECTS["candle"](), 800):
        lit = f[f.max(axis=1) > 0.02].astype(np.float64)
        g = lit[:, 1] / lit[:, 0]
        b = lit[:, 2] / lit[:, 0]
        assert g.min() >= min(lo[0], hi[0]) - 0.02 and g.max() <= max(lo[0], hi[0]) + 0.02
        assert b.min() >= min(lo[1], hi[1]) - 0.02 and b.max() <= max(lo[1], hi[1]) + 0.02


def test_breathe_green_and_blue_are_exactly_zero():
    for speed in (0.5, 1.0, 2.5):
        for f in run(EFFECTS["breathe"](), 500, speed=speed):
            assert np.all(f[:, 1] == 0.0) and np.all(f[:, 2] == 0.0)
            assert f[:, 0].max() > 0.0


def test_breathe_luminance_period_is_10_s():
    frames = run(EFFECTS["breathe"](), 40 * 35)
    series = np.array([lum(f) for f in frames])
    minima = [i for i in range(1, len(series) - 1)
              if series[i] < series[i - 1] and series[i] <= series[i + 1]]
    assert len(minima) >= 3
    assert all(abs((b - a) * DT - 10.0) <= 0.2 for a, b in zip(minima, minima[1:]))


def test_sunset_adjacent_leds_differ_by_at_most_0_03_delta_e():
    for f in run(EFFECTS["sunset"](), 240, dt=0.5)[::6]:
        lab = srgb_to_oklab(f.astype(np.float64))
        assert np.linalg.norm(np.diff(lab, axis=0), axis=1).max() <= 0.03


def test_sunset_frame_at_30_s_differs_from_t0():
    frames = run(EFFECTS["sunset"](), 1201)
    assert np.abs(frames[1200] - frames[0]).max() > 0.1


def test_aurora_has_at_least_25_percent_exact_negative_space():
    for f in run(EFFECTS["aurora"](), 400, features=feat(energy=0.5)):
        assert (f.max(axis=1) == 0.0).mean() >= 0.25


def test_aurora_lit_hues_stay_between_jade_and_violet():
    jade = _lch(np.array([[0.0, 168.0, 107.0]]) / 255.0)[0, 2]
    violet = _lch(np.array([[143.0, 0.0, 255.0]]) / 255.0)[0, 2]
    for f in run(EFFECTS["aurora"](), 400, features=feat(energy=0.5))[::10]:
        lit = f[f.max(axis=1) > 0.05]
        assert len(lit)
        hue = _lch(lit)[:, 2]
        assert hue.min() >= jade - 6.0 and hue.max() <= violet + 6.0


def test_rainbow_drift_chroma_is_even():
    f = run(EFFECTS["rainbow_drift"](), 5)[-1]
    assert _lch(f)[:, 1].var() < 0.002


def test_rainbow_drift_hue_advances_60_degrees_in_10_s():
    frames = run(EFFECTS["rainbow_drift"](), 401)
    d = _hue_diff(_lch(frames[400])[:, 2], _lch(frames[0])[:, 2])
    assert np.all(np.abs(d - 60.0) <= 2.0)


def test_ocean_max_channel_at_most_0_75_and_blue_at_least_red():
    for f in run(EFFECTS["ocean"](), 1200, dt=0.1, features=feat(energy=0.9)):
        assert f.max() <= 0.75 and np.all(f[:, 2] >= f[:, 0])


def test_cyberpunk_oscillation_decays_between_kicks():
    e = EFFECTS["cyberpunk"]()
    t, series = 0.0, []
    for _ in range(int(16.0 / DT)):
        e.render(Scene(dt=DT, t=t, features=AudioFeatures.SILENT, palette=EMERALD))
        series.append(e.mix)
        t += DT
    m = np.array(series[:int(8.0 / DT) - 2]) - 0.5       # between the kicks at 0 s and 8 s
    peaks = [m[i] for i in range(1, len(m) - 1)
             if m[i] > m[i - 1] and m[i] >= m[i + 1] and m[i] > 0]
    assert len(peaks) >= 2 and peaks[1] < peaks[0]


def test_party_rainbow_adjacent_hue_step_at_most_2_5_degrees():
    for f in run(EFFECTS["party_rainbow"](), 120)[::10]:
        h = _lch(f)[:, 2]
        assert np.abs(_hue_diff(h[1:], h[:-1])).max() <= 2.5


def test_meteor_rain_speeds_span_50_leds_per_s():
    e = EFFECTS["meteor_rain"]()
    run(e, 40 * 120)
    sp = e.spawned_speeds[:50]
    assert len(sp) == 50 and max(sp) - min(sp) >= 50.0
    assert all(20.0 <= s <= 90.0 for s in e.spawned_speeds)


def test_meteor_rain_gaps_between_meteors_are_exactly_zero():
    frames = run(EFFECTS["meteor_rain"](), 800)
    lit_any = [bool((f > 0).any()) for f in frames]
    assert any(lit_any)
    for f in frames:
        dark = f.max(axis=1) == 0.0
        assert dark.any()                                   # never fully covered
        assert np.all(f[dark] == 0.0)
    assert any(((f.max(axis=1) > 0).sum() < 40) for f in frames)   # real gaps between tails


# --- contract-ish checks -----------------------------------------------------------------

@pytest.mark.parametrize("mode", NEW)
def test_silent_and_stall_are_finite(mode):
    e = EFFECTS[mode]()
    f = run(e, 1)[0]
    assert f.shape == (148, 3) and f.dtype == np.float32 and np.isfinite(f).all()
    g = run(e, 2, dt=1.0, features=feat(low=1.0, energy=1.0, bpm=140.0,
                                       beat_count=5, beat_strength=1.0))[-1]
    assert np.isfinite(g).all() and g.min() >= 0 and g.max() <= 1


@pytest.mark.parametrize("speed", [0.5, 1.0, 2.5])
@pytest.mark.parametrize("mode", NEW)
def test_speeds_are_finite_and_bounded(mode, speed):
    for f in run(EFFECTS[mode](), 200, speed=speed, features=feat(energy=0.6)):
        assert np.isfinite(f).all() and f.min() >= 0.0 and f.max() <= 1.0


@pytest.mark.parametrize("mode", NEW)
def test_render_speed(mode):
    e = EFFECTS[mode]()
    run(e, 20)
    t0 = time.perf_counter()
    run(e, 200)
    ms = (time.perf_counter() - t0) / 200 * 1000
    print(f"SPEED {mode}: {ms:.3f} ms/frame")
    assert ms <= 1.5


def test_ambient_ids_render_the_engine_effects_not_native_patterns():
    import app
    from tests.test_renderer import make
    for mode in NEW:
        stub = SimpleNamespace(mode="", wled_native_fx=None, wled_native_fx_name=None,
                               hardware_pattern_idx=7, hardware_pattern_name="x",
                               _end_color_test=lambda: None)
        app.MusicEngine.set_mode(stub, mode)
        assert stub.hardware_pattern_idx is None and stub.wled_native_fx is None
        r, view, dsp, _ = make(mode=stub.mode, hardware_pattern_idx=stub.hardware_pattern_idx)
        assert resolve_preset(view.get_effective_mode()) == mode
        assert type(r._effect(mode)).__module__ == "engine.fx_ambient"
