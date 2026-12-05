"""Fluid-field river effects (Task 5): one test per pinned property."""
import time
from types import SimpleNamespace

import numpy as np
import pytest

from engine.color import oklab_to_oklch, srgb_to_oklab
from engine.config import NUM_LEDS
from engine.dsp import AudioFeatures
from engine.fx_rivers import EFFECTS
from engine.renderer import resolve_preset
from engine.fx_physics import tail_profile
from tests.fxkit import feat, run

NEW = ("liquid_flow", "ocean_swell", "aurora_river", "lava_flow", "cyber_stream", "prism_river")
NEW2 = ("vocal_stream", "hardware_river", "hardware_meteor", "ambient_silk", "ambient_nebula",
        "ambient_waterfall")


def _lch(rgb):
    """sRGB (n, 3) -> OKLCh (n, 3) with hue in degrees."""
    lch = oklab_to_oklch(srgb_to_oklab(np.asarray(rgb, dtype=np.float64)))
    lch[:, 2] = np.degrees(lch[:, 2]) % 360.0
    return lch


def _lag(a, b):
    """Circular shift s (LEDs) such that b ~= roll(a, s); sign gives direction of motion."""
    a = a - a.mean()
    b = b - b.mean()
    score = [float(np.dot(np.roll(a, s), b)) for s in range(-40, 41)]
    return range(-40, 41)[int(np.argmax(score))]


def test_all_six_are_registered():
    for mode in NEW:
        assert mode in EFFECTS


def test_liquid_flow_has_near_white_chrome_highlight():
    frames = run(EFFECTS["liquid_flow"](), 120, features=feat(energy=0.7))
    for f in frames[60:]:
        top = f[int(np.argmax(f.sum(axis=1)))]
        assert top.max() - top.min() <= 0.25


def test_ocean_swell_foam_follows_flux_spikes_only():
    def spike(i):
        return feat(energy=0.5, flux=0.9 if i == 10 else 0.0)
    frames = run(EFFECTS["ocean_swell"](), 30, features=spike)
    foam = [bool((f.min(axis=1) >= 0.8).any()) for f in frames]
    assert not any(foam[:10])
    assert any(foam[10:15])
    calm = run(EFFECTS["ocean_swell"](), 60, features=feat(energy=0.5, flux=0.0))
    assert not any((f.min(axis=1) >= 0.8).any() for f in calm)


def test_aurora_river_moves_and_stays_in_green_to_violet():
    frames = run(EFFECTS["aurora_river"](), 80, features=feat(energy=0.5))
    a, b = frames[0].ravel(), frames[40].ravel()
    assert np.corrcoef(a, b)[0, 1] < 0.9
    for f in frames:
        lit = f[f.max(axis=1) > 0.05]
        assert len(lit)
        hue = _lch(lit)[:, 2]
        assert hue.min() >= 140.0 and hue.max() <= 320.0


def test_lava_flow_has_dark_crust_and_hot_cracks():
    frames = run(EFFECTS["lava_flow"](), 80, features=feat(energy=0.5, low=0.6))
    for f in frames[20:]:
        assert (f.max(axis=1) <= 0.04).mean() >= 0.30
    hot = frames[-1][frames[-1].max(axis=1) > 0.2]
    assert len(hot) and np.all(hot[:, 0] >= hot[:, 1]) and np.all(hot[:, 1] >= hot[:, 2])


def test_lava_flow_is_continuous_across_the_phase_wrap():
    quiet = feat(energy=0.0, low=0.0)       # envelopes stay at zero, so only the phase moves
    cls = EFFECTS["lava_flow"]
    ref = run(cls(), 3, features=quiet)
    # Mean abs difference: the crust edge is a hard step, so a per-LED max is dominated by it.
    ordinary = max(np.abs(ref[i + 1] - ref[i]).mean() for i in range(2))
    eff = cls()
    step = 1.5 / 40                         # phase advance per frame at zero energy
    # Frame 0 leaves each phase half a step short of its wrap; frame 1 crosses it.
    eff._p1 = cls._P1_WRAP - 1.5 * step
    eff._p2 = cls._P2_WRAP - 1.5 * 0.8 * step
    frames = run(eff, 2, features=quiet)
    assert eff._p1 < step and eff._p2 < step    # both layers wrapped between the two frames
    jump = np.abs(frames[1] - frames[0]).mean()
    assert jump <= 3.0 * ordinary + 0.002


def test_cyber_stream_magenta_goes_left_and_cyan_right():
    """Mass = R channel for magenta (cyan has no red) and G for cyan (magenta has no green).
    Direction is the circular cross-correlation lag between frames 0 and 20, which is
    robust on the wrapped strip where a centroid is not."""
    frames = run(EFFECTS["cyber_stream"](), 21, features=feat(energy=0.5))
    mag = _lag(frames[0][:, 0].astype(np.float64), frames[20][:, 0].astype(np.float64))
    cyan = _lag(frames[0][:, 1].astype(np.float64), frames[20][:, 1].astype(np.float64))
    assert mag < 0 < cyan


def test_prism_river_hue_is_smooth_and_chroma_even():
    for energy in (0.0, 0.8):
        frames = run(EFFECTS["prism_river"](), 40, features=feat(energy=energy))
        for f in (frames[0], frames[-1]):
            lch = _lch(f)
            step = np.abs((np.diff(lch[:, 2]) + 180.0) % 360.0 - 180.0)
            assert step.max() <= 4.0
            assert lch[:, 1].var() < 0.002


@pytest.mark.parametrize("mode", NEW + NEW2)
def test_new_effects_are_finite_and_bounded_in_silence_and_after_a_stall(mode):
    for kw in ({"features": AudioFeatures.SILENT}, {"features": feat(energy=1.0, flux=1.0)}):
        for dt in (1 / 40, 1.0):
            for f in run(EFFECTS[mode](), 5, dt=dt, **kw):
                assert f.shape == (NUM_LEDS, 3) and f.dtype == np.float32
                assert np.isfinite(f).all() and f.min() >= 0.0 and f.max() <= 1.0


@pytest.mark.parametrize("mode", NEW + NEW2)
def test_new_effects_render_fast(mode):
    eff = EFFECTS[mode]()
    feats = feat(energy=0.6, low=0.5, flux=0.6)
    run(eff, 20, features=feats)
    t0 = time.perf_counter()
    run(eff, 200, features=feats)
    ms = (time.perf_counter() - t0) / 200 * 1000
    print(f"{mode}: {ms:.3f} ms/frame")
    assert ms < 1.5


# --- Task 6: particles and drifts ------------------------------------------------------

def test_all_task6_effects_are_registered():
    for mode in NEW2:
        assert mode in EFFECTS


def test_vocal_stream_is_dark_without_vocal():
    eff = EFFECTS["vocal_stream"]()
    driven = run(eff, 40, features=feat(vocal=1.0))
    assert driven[-1].max() > 0.3
    frames = run(eff, 80, features=feat(vocal=0.0))          # 2 s of silence after driving
    assert float(frames[-1].max()) <= 0.05


def test_vocal_stream_ribbon_reaches_across_the_strip_and_undulates():
    """Held vocal: peak brightness over 2 s by distance from the centre, and visible waves."""
    frames = run(EFFECTS["vocal_stream"](), 80, features=feat(vocal=1.0))
    lo, hi = NUM_LEDS // 2 - 1, NUM_LEDS // 2

    def peak(d):
        return max(max(f[lo - d].max(), f[hi + d].max()) for f in frames)
    assert peak(30) >= 0.1 and peak(50) >= 0.05
    # a local minimum (down then up by >= 0.02) in the profile between centre and d=40
    waves = 0
    for f in frames:
        p = f[hi:hi + 41].max(axis=1)
        before = np.maximum.accumulate(p)
        after = np.maximum.accumulate(p[::-1])[::-1]
        if ((before - p >= 0.02) & (after - p >= 0.02)).any():
            waves += 1
    assert waves >= 3


def test_vocal_stream_bulge_propagates_outward_from_the_centre():
    """First frame where brightness at centre +-d exceeds 0.01 after a vocal step at frame 5."""
    frames = run(EFFECTS["vocal_stream"](), 60, features=lambda i: feat(vocal=1.0 if i >= 5 else 0.0))
    lo, hi = NUM_LEDS // 2 - 1, NUM_LEDS // 2

    def first(d):
        for i, f in enumerate(frames):
            if max(f[lo - d].max(), f[hi + d].max()) > 0.02:
                return i
        return None
    near, far = first(5), first(30)
    assert near is not None and far is not None
    assert far > near


def test_hardware_river_sparkles_follow_high():
    """Sparkle count = sum over frames of the effect's live-sparkle attribute."""
    def total(high):
        eff = EFFECTS["hardware_river"]()
        n = 0
        for _ in range(40):
            run(eff, 1, features=feat(high=high, energy=0.5))
            n += eff.sparkle_count
        return n
    lo, hi = total(0.0), total(1.0)
    assert hi >= 5 * max(lo, 1)


def test_hardware_meteor_tail_follows_power_law_and_nothing_lies_ahead():
    eff = EFFECTS["hardware_meteor"]()
    frames = run(eff, 10, features=lambda i: feat(energy=0.5, beat_strength=0.8,
                                                   beat_count=0 if i < 2 else 1))
    assert int(eff.parts.alive.sum()) == 1
    head = float(eff.parts.pos[eff.parts.alive][0])
    f = frames[-1].max(axis=1).astype(np.float64)
    x = np.arange(NUM_LEDS, dtype=np.float64)
    assert f[x < head].max() == 0.0
    behind = x >= head
    assert np.abs(f[behind] - tail_profile(x[behind] - head, 18.0)).max() <= 0.02
    assert f[behind].max() > 0.5


def test_ambient_silk_adjacent_leds_differ_by_at_most_0_03_oklab():
    for flux in (0.0, 1.0):
        for f in run(EFFECTS["ambient_silk"](), 40, features=feat(flux=flux, energy=0.5)):
            lab = srgb_to_oklab(f.astype(np.float64))
            assert np.linalg.norm(np.diff(lab, axis=0), axis=1).max() <= 0.03


def test_ambient_nebula_is_dim_without_beats():
    frames = run(EFFECTS["ambient_nebula"](), 120, features=feat(energy=0.5))
    assert max(float(f.max()) for f in frames) <= 0.55


def test_ambient_nebula_beat_ignites_one_star_for_three_to_eight_frames():
    frames = run(EFFECTS["ambient_nebula"](), 40,
                 features=lambda i: feat(energy=0.5, beat_count=0 if i < 5 else 1))
    bright = np.array([f.max(axis=1) > 0.8 for f in frames])
    per_led = bright.sum(axis=0)
    assert int((per_led > 0).sum()) == 1
    assert 3 <= int(per_led.max()) <= 8


def test_ambient_waterfall_falls_and_splashes_into_spray_near_led_0():
    """A drop needs ~0.8 s to fall 147 LEDs, so there is no spray in the first 0.5 s; once the
    first impact has happened (first spray seen) spray sits in LEDs 0-12 within 1 s."""
    eff = EFFECTS["ambient_waterfall"]()
    vels, first_hit, near = [], None, False
    for i in range(100):
        run(eff, 1, features=feat(energy=0.5))
        if i >= 10:
            vels.extend(eff.drops.vel[eff.drops.alive].tolist())
        live = eff.spray.alive
        if i < 20:
            assert not live.any(), "spray before any drop could land"
        if live.any() and first_hit is None:
            first_hit = i
        if first_hit is not None and i - first_hit <= 40 and (eff.spray.pos[live] <= 12.0).any():
            near = True
    assert vels and float(np.mean(vels)) < 0.0
    assert first_hit is not None and near


def test_hardware_ids_render_the_engine_effects_not_native_patterns():
    import app
    from tests.test_renderer import make
    for mode in ("hardware_river", "hardware_meteor"):
        stub = SimpleNamespace(mode="", wled_native_fx=None, wled_native_fx_name=None,
                               hardware_pattern_idx=None, hardware_pattern_name="",
                               _end_color_test=lambda: None)
        app.MusicEngine.set_mode(stub, mode)
        assert stub.hardware_pattern_idx is None
        r, view, dsp, _ = make(mode=stub.mode, hardware_pattern_idx=stub.hardware_pattern_idx)
        assert resolve_preset(view.get_effective_mode()) == mode
        assert type(r._effect(mode)).__name__ in ("HardwareRiver", "HardwareMeteor")


def test_vibe_match_and_autopilot_render_the_engine_effects_not_native_patterns():
    import app
    from tests.test_renderer import make
    for mode in ("vibe_match", "autopilot"):
        engine = app.MusicEngine(SimpleNamespace(get_profile=lambda *a: None))
        engine.hardware_pattern_idx = 7
        engine.set_mode(mode)
        assert engine.hardware_pattern_idx is None
        cur = engine.vibe_curator
        norm = {"sub_bass": 0.9, "kick": 0.8, "vocal_formant": 0.1}
        freqs = np.linspace(0.0, 8000.0, 256)
        fft = np.abs(np.sin(freqs / 500.0)) + 0.1
        for _ in range(900):                  # 30 s: well past the curator's dwell
            cur.update(norm=norm, rms=0.3, freqs=freqs, fft_data=fft, dt=1 / 30)
        engine.on_track_change("Ocean Waves", "Deep Blue", "")      # semantic match path
        engine.on_track_change("Unknown", "Nobody", "")             # acoustic fallback path
        assert engine.hardware_pattern_idx is None
        r, view, dsp, _ = make(mode=engine.mode, hardware_pattern_idx=engine.hardware_pattern_idx)
        assert resolve_preset(view.get_effective_mode()) == mode
        assert type(r._effect(mode)).__name__ in ("VibeMatch", "AutoPilot")
        assert r.tick(1 / 40) is not None
