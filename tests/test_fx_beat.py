"""Kinetic beat effects (Task 7): one test per pinned property."""
import colorsys
import time

import numpy as np
import pytest

from engine.color import EMERALD
from engine.config import NUM_LEDS
from engine.effects import Scene
from engine.fx_beat import (
    EFFECTS, AcousticFountain, BeatComets, Chase, DualPingPong, Heartbeat, HorseRace,
)
from tests.fxkit import feat, lin_lum, lum, run

DT = 1 / 40
MODES = ("beat_comets", "horse_race", "acoustic_fountain", "dual_pingpong", "chase", "heartbeat",
         "pulse", "vocal", "flow", "earthquake", "spectrum", "lofi",
         "vibe_match", "emerald_wave", "dual_split", "drop_storm", "strobe", "autopilot")


def _scene(f, dt=DT, **kw):
    return Scene(dt=dt, t=0.0, features=f, palette=EMERALD, **kw)


def _beats(at, strength=1.0, **kw):
    """features callable: one beat at each frame index in `at` (baseline count 0)."""
    def f(i):
        return feat(beat_count=sum(1 for a in at if i >= a), beat_strength=strength, **kw)
    return f


def _hue_deg(rgb):
    return colorsys.rgb_to_hsv(*[float(c) for c in rgb])[0] * 360.0


def test_registry_has_all_modes():
    from engine.effects import EFFECTS as ALL
    for m in MODES:
        assert m in EFFECTS and m in ALL


# --- beat_comets ----------------------------------------------------------------------

def test_beat_comets_keep_black_gaps_under_constant_beats():
    e = BeatComets(seed=0)
    for f in run(e, 100, features=lambda i: feat(beat_count=i + 1, beat_strength=1.0, energy=1.0)):
        assert (f.max(axis=1) == 0).mean() >= 0.30


def test_beat_comets_tail_and_gaps_exactly_zero():
    e = BeatComets(seed=1)
    frames = run(e, 40 * 12, features=_beats([1], 0.5))
    assert frames[-1].max() == 0 and e.comets == []


def test_beat_comets_slow_down_under_drag():
    e = BeatComets(seed=1)
    run(e, 2, features=_beats([1], 1.0))            # launched on frame 1 (that frame is step 1)
    assert len(e.comets) == 1
    c = e.comets[0]
    v0 = c.launch_speed
    assert v0 == 180.0                              # (60 + 120 * 1) at scene speed 1.0
    run(e, 19, features=feat(beat_count=1, beat_strength=1.0))   # 20 frames = 0.5 s since launch
    assert c.speed < 0.70 * v0


def test_beat_comet_head_is_brightest_and_unsmeared():
    e = BeatComets(seed=3)
    f = run(e, 20, features=_beats([1], 0.5))[-1]
    assert len(e.comets) == 1
    c = e.comets[0]
    level = f.max(axis=1)
    head = int(np.argmax(level))
    assert abs(head - c.pos) <= 1.0
    behind = -int(c.direction)
    i, prev, lit = head + behind, level[head], 0
    while 0 <= i < NUM_LEDS and level[i] > 0:
        assert level[i] <= prev + 1e-7
        prev = level[i]
        lit += 1
        i += behind
    assert lit >= 5
    head_hue = _hue_deg(f[head])
    for j in np.flatnonzero(level > 0):
        d = abs(_hue_deg(f[j]) - head_hue)
        assert min(d, 360 - d) < 10.0


def test_beat_comets_created_mid_song_do_not_burst():
    e = BeatComets(seed=0)
    e.render(_scene(feat(beat_count=500, beat_strength=1.0)))
    assert e.comets == []
    e.render(_scene(feat(beat_count=501, beat_strength=1.0)))
    assert len(e.comets) == 1


# --- horse_race -----------------------------------------------------------------------

def _runs(mask):
    """(start, length, value) runs of a boolean array."""
    out, s = [], 0
    for i in range(1, len(mask) + 1):
        if i == len(mask) or mask[i] != mask[s]:
            out.append((s, i - s, bool(mask[s])))
            s = i
    return out


def test_horse_race_runner_geometry_at_integer_phase():
    for phase in (0.0, 7.0, 13.0, 20.0, 21.0 * 5 + 3.0):
        e = HorseRace()
        e.phase = phase
        runs = _runs(e.draw().max(axis=1) > 0)
        inner = runs[1:-1]
        assert inner, phase
        for _s, n, lit in inner:
            assert n == (5 if lit else 16), (phase, runs)


def test_horse_race_lead_led_is_white():
    e = HorseRace()
    e.phase = 7.0                       # lead LEDs at 7, 28, 49, ...
    f = e.draw()
    for lead in (7, 28, 49, 70, 91, 112, 133):
        assert f[lead].min() >= 0.9, (lead, f[lead])
    assert f[6].min() < 0.9 and f[6].max() > 0


def test_horse_race_phase_advances_with_tempo():
    e = HorseRace()
    run(e, 1, features=feat(bpm=120.0))
    p0 = e.phase
    run(e, 40, features=feat(bpm=120.0))
    assert abs((e.phase - p0) - 42.0) <= 1.0


def test_horse_race_idle_speed_is_18_leds_per_s():
    e = HorseRace()
    run(e, 1)
    p0 = e.phase
    run(e, 40)
    assert abs((e.phase - p0) - 18.0) <= 0.5


def test_horse_race_pattern_repeats_every_stride():
    a, b = HorseRace(), HorseRace()
    a.phase, b.phase = 10.5, 10.5 + 21.0
    assert np.array_equal(a.draw().max(axis=1) > 0, b.draw().max(axis=1) > 0)


# --- acoustic_fountain ----------------------------------------------------------------

def _extent(frame):
    lit = np.flatnonzero(frame.max(axis=1) > 0)
    return int(74 - lit.min()), int(lit.max() - 74)


def test_acoustic_fountain_dark_with_no_bass():
    frames = run(AcousticFountain(), 60, features=feat(low=0.0, high=1.0))
    assert frames[40].max() == 0 and frames[-1].max() == 0


def test_acoustic_fountain_reaches_and_is_symmetric():
    for seed in (0, 1, 2):
        frames = run(AcousticFountain(seed=seed), 120, features=feat(low=1.0))
        for f in frames[60:]:
            left, right = _extent(f)
            assert left >= 30 and right >= 30
            assert abs(left - right) <= 3, (left, right)


def test_acoustic_fountain_splashes_spray_on_landing():
    e = AcousticFountain(seed=0)
    run(e, 60, features=feat(low=1.0))
    assert e.spray.any()


def test_acoustic_fountain_jets_fall_back_after_bass_stops():
    e = AcousticFountain(seed=0)
    run(e, 40, features=feat(low=1.0))
    frames = run(e, 80, features=feat(low=0.0))
    assert frames[-1].max() == 0


# --- dual_pingpong --------------------------------------------------------------------

def _centroid(f):
    w = f.max(axis=1).astype(np.float64)
    return float((w * np.arange(NUM_LEDS)).sum() / w.sum())


def test_dual_pingpong_alternates_halves_on_beats():
    frames = run(DualPingPong(), 80, features=_beats([5, 30], 1.0))
    c1 = _centroid(frames[28])
    c2 = _centroid(frames[55])
    assert (c1 - 73.5) * (c2 - 73.5) < 0
    assert abs(c1 - 73.5) > 10 and abs(c2 - 73.5) > 10


def test_dual_pingpong_stays_on_the_strip_after_bounces():
    e = DualPingPong()
    run(e, 200, features=_beats([5, 40, 80], 1.0))
    assert 0.0 <= e.body.pos[0] <= NUM_LEDS - 1


def test_dual_pingpong_stronger_beat_is_faster():
    a, b = DualPingPong(), DualPingPong()
    run(a, 10, features=_beats([2], 0.0))
    run(b, 10, features=_beats([2], 1.0))
    assert b.body.pos[0] > a.body.pos[0]


# --- chase ----------------------------------------------------------------------------

def test_chase_drafting_closes_the_gap():
    e = Chase()
    e.pos1, e.pos2 = 50.0, 40.0           # 10 behind
    run(e, 40)
    assert e.gap < 9.0


def test_chase_far_apart_keeps_the_gap():
    e = Chase()
    e.pos1, e.pos2 = 80.0, 40.0           # 40 behind
    run(e, 40)
    assert abs(e.gap - 40.0) <= 1.0


def test_chase_wraps_on_the_ring():
    e = Chase()
    e.pos1, e.pos2 = 5.0, 143.0           # comet 1 just past the seam, 10 ahead of comet 2
    f = run(e, 1)[0]
    assert abs(e.gap - 10.0) < 2.0 and f.max() > 0
    run(e, 40)
    assert 0 <= e.pos1 < NUM_LEDS and 0 <= e.pos2 < NUM_LEDS


# --- heartbeat ------------------------------------------------------------------------

def _peaks(series):
    peak0 = max(series)
    return [i for i in range(1, len(series) - 1)
            if series[i] > series[i - 1] and series[i] >= series[i + 1] and series[i] > 0.1 * peak0]


def test_heartbeat_has_lub_and_a_softer_dub():
    frames = run(Heartbeat(), 40, features=_beats([3], 1.0))
    series = [lum(f) for f in frames[2:3 + 16]]               # silence, then 400 ms from the beat
    pk = _peaks(series)
    assert len(pk) == 2, (pk, [round(s, 4) for s in series])
    assert 0.45 <= series[pk[1]] / series[pk[0]] <= 0.75
    assert 4 <= pk[1] - pk[0] <= 8


def test_heartbeat_is_deep_red_only():
    frames = run(Heartbeat(), 30, features=_beats([2], 1.0))
    for f in frames:
        assert f[:, 0].max() >= f[:, 1:].max()
        assert f[:, 1].max() < 0.15
    assert max(f.max() for f in frames) > 0.5


def test_heartbeat_idle_is_black():
    assert run(Heartbeat(), 5)[-1].max() == 0


# --- Beat Reactive II: envelopes and fields ---------------------------------------------

def test_pulse_flashes_bright_on_the_first_frame_after_a_beat():
    frames = run(EFFECTS["pulse"](), 6, features=_beats([3], 1.0))
    assert lum(frames[2]) == 0
    assert lum(frames[3]) >= 0.55


def test_pulse_decays_with_190_ms_time_constant():
    frames = run(EFFECTS["pulse"](), 60, features=_beats([3], 1.0))
    series = [lum(f) for f in frames]
    peak = max(series)
    assert series[3] == peak
    ratio = series[3 + 8] / peak          # 200 ms after the peak: e^-(0.2/0.19) = 0.349
    assert abs(ratio - np.exp(-1)) <= 0.15 * np.exp(-1)
    assert series[3 + 40] < 0.02          # 1 s after the beat


def test_vocal_bell_is_symmetric():
    f = run(EFFECTS["vocal"](), 1, features=feat(vocal=0.7))[0]
    assert np.abs(f - f[::-1]).max() < 1e-6 and f.max() > 0.3


def test_vocal_width_grows_with_vocal():
    def width(v):
        f = run(EFFECTS["vocal"](), 1, features=feat(vocal=v))[0]
        level = f.max(axis=1)
        return float((level > 0.5 * level.max()).sum())
    assert width(0.2) < width(0.6) < width(1.0)


def test_vocal_is_dark_at_zero_vocal():
    assert not run(EFFECTS["vocal"](), 3, features=feat(vocal=0.0))[-1].any()


def _crest(frame):
    """Position of the brightest LED within the first wavelength window [0, 37)."""
    level = np.asarray(frame, dtype=np.float64).max(axis=1)
    return int(np.argmax(level[:37]))


def test_flow_wavelength_is_148_over_round_bpm_30():
    f = run(EFFECTS["flow"](), 3, features=feat(bpm=120.0, energy=0.6))[-1]
    level = f.astype(np.float64).max(axis=1)
    level = level - level.mean()
    spec = np.abs(np.fft.rfft(level))
    k = int(np.argmax(spec[1:])) + 1
    assert k == 4                                   # 148 / 4 = 37 LEDs per wavelength
    assert f.min() == 0 or f.max(axis=1).min() < 0.1 * f.max()      # dark troughs


def test_flow_crest_moves_one_wavelength_per_beat():
    frames = run(EFFECTS["flow"](), 41, features=feat(bpm=120.0, energy=0.6))
    # phase of the 4-cycles-per-strip fundamental, unwrapped: the crest moves +x by L * dphase / 2pi
    ang = np.unwrap([np.angle(np.fft.rfft(f.max(axis=1).astype(np.float64))[4]) for f in frames])
    moved = (ang[0] - ang[-1]) / (2 * np.pi) * 37.0       # 1 s of travel at 2 beats/s
    assert abs(moved - 74) <= 4


def test_earthquake_dark_at_zero_low():
    assert not run(EFFECTS["earthquake"](), 10, features=feat(low=0.0))[-1].any()


def test_earthquake_wave_travels_toward_positive_x():
    frames = run(EFFECTS["earthquake"](), 30, features=feat(low=1.0))
    lags = []
    for a, b in zip(frames[5:], frames[6:]):
        la, lb = a.max(axis=1).astype(np.float64), b.max(axis=1).astype(np.float64)
        la, lb = la - la.mean(), lb - lb.mean()
        xc = [float(np.dot(np.roll(la, s), lb)) for s in range(-6, 7)]
        lags.append(range(-6, 7)[int(np.argmax(xc))])
    assert np.mean(lags) > 0 and all(l > 0 for l in lags)


def test_spectrum_low_only_has_no_green_or_blue():
    f = run(EFFECTS["spectrum"](), 3, features=feat(low=0.8))[-1]
    assert f[:, 0].max() > 0.3
    assert (f[:, 1] == 0).all() and (f[:, 2] == 0).all()


def test_spectrum_mid_only_has_no_red_or_blue():
    f = run(EFFECTS["spectrum"](), 3, features=feat(mid=0.8))[-1]
    assert f[:, 1].max() > 0.3
    assert (f[:, 0] == 0).all() and (f[:, 2] == 0).all()


def test_lofi_brightness_never_jitters():
    rng = np.random.default_rng(0)
    noise = rng.uniform(0.0, 1.0, 400)
    frames = run(EFFECTS["lofi"](), 400, features=lambda i: feat(energy=float(noise[i])))
    series = np.array([lum(f) for f in frames])
    assert np.abs(np.diff(series)).max() <= 0.01


def test_lofi_averages_out_zero_mean_noise():
    rng = np.random.default_rng(1)
    noise = 0.5 + rng.uniform(-0.25, 0.25, 600)
    frames = run(EFFECTS["lofi"](), 600, features=lambda i: feat(energy=float(noise[i])))
    tail = np.array([lum(f) for f in frames[120:]])      # after 3 s
    assert tail.var() < 1e-4


# --- contract-ish checks ---------------------------------------------------------------

@pytest.mark.parametrize("mode", MODES)
def test_silent_and_stall_are_finite(mode):
    e = EFFECTS[mode]()
    f = run(e, 1)[0]
    assert f.shape == (148, 3) and f.dtype == np.float32 and np.isfinite(f).all()
    g = run(e, 2, dt=1.0, features=feat(low=1.0, energy=1.0, bpm=140.0,
                                       beat_count=5, beat_strength=1.0))[-1]
    assert np.isfinite(g).all() and g.min() >= 0 and g.max() <= 1


@pytest.mark.parametrize("mode", [m for m in MODES if m not in (
    "horse_race", "acoustic_fountain", "vocal", "flow", "earthquake", "spectrum", "lofi",
    "vibe_match", "emerald_wave", "dual_split", "drop_storm", "autopilot")])
def test_reactivation_does_not_burst(mode):
    e = EFFECTS[mode]()
    run(e, 5, features=feat(beat_count=1))
    e.on_activate()
    run(e, 1, features=feat(beat_count=100))
    assert e._last_beat == 100
    if mode == "beat_comets":
        assert e.comets == []
    if mode == "heartbeat":
        assert e.waves == []


@pytest.mark.parametrize("mode", MODES)
def test_render_speed(mode):
    e = EFFECTS[mode]()

    def fn(i):
        return feat(low=0.8, energy=0.8, bpm=128.0, beat_count=i // 20 + 1, beat_strength=0.9)
    run(e, 20, features=fn)
    t0 = time.perf_counter()
    run(e, 200, features=fn)
    ms = (time.perf_counter() - t0) / 200 * 1000
    print(f"SPEED {mode}: {ms:.3f} ms/frame")
    assert ms <= 1.5


# --- Task 9: affective, split, drops, strobe, autopilot -------------------------------------

def _flashes(lums, dt=DT):
    """Flash times: a rise in mean luminance >= 0.1 followed by a fall >= 0.1."""
    out, trough, peak, rising, t_rise = [], lums[0], lums[0], False, 0.0
    for i, v in enumerate(lums):
        if rising:
            if v > peak:
                peak = v
            elif peak - v >= 0.1:
                out.append(t_rise)
                rising, trough = False, v
        else:
            if v < trough:
                trough = v
            elif v - trough >= 0.1:
                rising, peak, t_rise = True, v, i * dt
    return out


def _max_in_window(times, width=1.0):
    return max((sum(1 for u in times if t <= u <= t + width) for t in times), default=0)


def _mean_hue(frame):
    from engine.color import oklab_to_oklch, srgb_to_oklab
    m = np.asarray(frame, dtype=np.float64).mean(axis=0)
    return float(np.degrees(oklab_to_oklch(srgb_to_oklab(m[None, :]))[0, 2])) % 360.0


def test_vibe_match_hue_follows_the_circumplex():
    from engine.fx_beat import VibeMatch
    hi = run(VibeMatch(), 200, valence=1.0, arousal=1.0)[-1]
    lo = run(VibeMatch(), 200, valence=-1.0, arousal=-1.0)[-1]
    d = abs(_mean_hue(hi) - _mean_hue(lo)) % 360.0
    assert min(d, 360.0 - d) >= 90.0


def test_vibe_match_changes_more_at_high_arousal():
    from engine.fx_beat import VibeMatch

    def mean_change(a):
        fr = run(VibeMatch(), 200, valence=0.3, arousal=a)[40:]
        return float(np.mean([np.abs(y - x).mean() for x, y in zip(fr, fr[1:])]))
    assert mean_change(1.0) > mean_change(-1.0)


def test_vibe_match_chaos_scales_the_noise_amplitude():
    from engine.fx_beat import AffectiveField, VibeMatch

    def spread(effect, a):
        fr = run(effect, 120, valence=0.3, arousal=a)[40:]
        return float(np.mean([np.asarray(f, np.float64).std(axis=0).sum() for f in fr]))
    assert spread(VibeMatch(), 1.0) >= 1.8 * spread(AffectiveField(), 1.0)
    assert abs(spread(VibeMatch(), -1.0) / spread(AffectiveField(), -1.0) - 1.0) < 0.1


def test_vibe_match_inertia_is_slower_when_calm():
    from engine.fx_beat import VibeMatch

    def hue_after(a):
        e = VibeMatch()
        run(e, 5, valence=1.0, arousal=a)
        fr = run(e, 20, valence=-1.0, arousal=a)[-1]       # 0.5 s after the mood flip
        return _mean_hue(fr)
    start = _mean_hue(run(VibeMatch(), 1, valence=1.0, arousal=-1.0)[0])
    target = _mean_hue(run(VibeMatch(), 60, valence=-1.0, arousal=-1.0)[-1])
    moved = abs((hue_after(-1.0) - start + 180) % 360 - 180)
    full = abs((target - start + 180) % 360 - 180)
    assert moved < 0.6 * full


def test_emerald_wave_speed_rises_with_centroid():
    from engine.fx_beat import EmeraldWave
    from tests.test_effects import mean_lag
    assert mean_lag(EmeraldWave(), centroid=0.9) > mean_lag(EmeraldWave(), centroid=0.2)


def test_dual_split_bass_only_lights_the_low_half():
    from engine.fx_beat import BASS_WEIGHT, DualSplit
    for f in run(DualSplit(seed=1), 30, features=feat(low=1.0, high=0.0, vocal=0.0)):
        assert (f[82:] == 0).all()
    assert f[:66].max() > 0.5
    assert BASS_WEIGHT[66] == 1.0 and BASS_WEIGHT[81] == 0.0


def test_dual_split_sparkle_only_lights_the_high_half():
    from engine.fx_beat import DualSplit
    frames = run(DualSplit(seed=1), 60, features=feat(low=0.0, high=1.0, vocal=0.0))
    assert all((f[:66] == 0).all() for f in frames)
    assert max(f[82:].max() for f in frames) > 0.5


def test_dual_split_sparkle_density_follows_high_and_vocal():
    from engine.fx_beat import DualSplit
    lit = lambda **kw: np.mean([(f[100:].max(axis=1) > 0).mean()
                                for f in run(DualSplit(seed=2), 80, features=feat(**kw))])
    assert lit(high=0.0, vocal=0.0) == 0.0
    assert lit(high=1.0) > lit(high=0.2)
    assert lit(vocal=1.0) > 0.1


def _build_then_drop(i):
    """4 s slow energy ramp 0.1 -> 0.9 with flat flux, a 0.125 s dip, then a jump to 1.0."""
    if i < 160:
        return feat(energy=0.1 + 0.8 * i / 159, flux=0.02)
    if i < 165:
        return feat(energy=0.45, flux=0.02)           # the breakdown just before the drop
    return feat(energy=1.0, flux=0.9)


def test_drop_storm_builds_dark_then_flashes_after_the_drop():
    from engine.fx_beat import DropStorm
    frames = run(DropStorm(), 160 + 80, features=_build_then_drop)
    lums = [lum(f) for f in frames]
    assert max(lums[:160]) <= 0.35
    # the tension dimming itself: same energy ramp but with busy flux (no build) is much brighter
    busy = [lum(f) for f in run(DropStorm(), 160, features=lambda i: feat(
        energy=0.1 + 0.8 * i / 159, flux=0.6))]
    assert lums[159] < 0.6 * busy[159]
    times = _flashes([lin_lum(f) for f in frames])     # emitted light
    assert len([t for t in times if t * 40 >= 160]) >= 1
    assert _max_in_window(times) <= 3


def test_drop_storm_never_exceeds_three_flashes_per_second_even_with_repeated_drops():
    from engine.fx_beat import DropStorm

    def fn(i):
        return _build_then_drop(i % 240)       # 6 s cycle: 4 s build then a drop, repeated
    lums = [lin_lum(f) for f in run(DropStorm(), 240 * 3, features=fn)]
    assert _max_in_window(_flashes(lums)) <= 3


def test_strobe_is_limited_to_three_white_flashes_per_second():
    from engine.fx_beat import Strobe
    frames = run(Strobe(), 80, features=lambda i: feat(beat_count=i // 5 + 1, beat_strength=1.0))
    lums = [lin_lum(f) for f in frames]
    assert _max_in_window(_flashes(lums)) <= 3
    assert len(_flashes(lums)) >= 3
    for f in frames:
        if f.max() > 0:
            assert (f == f[0, 0]).all() and f[0, 0] >= 0.9
        else:
            assert (f == 0).all()


def test_strobe_ignores_weak_beats():
    from engine.fx_beat import Strobe
    frames = run(Strobe(), 40, features=lambda i: feat(beat_count=i // 5 + 1, beat_strength=0.2))
    assert all(f.max() == 0 for f in frames)


def _ap_features(i, calm_frames):
    if i < calm_frames:
        return feat(flux=0.02, crest=0.1, energy=0.2)
    return feat(flux=0.9, crest=0.9, energy=0.9, beat_count=i // 10, beat_strength=0.9)


def test_autopilot_switches_once_after_the_dwell_with_a_linear_crossfade():
    from engine.fx_beat import AutoPilot
    e = AutoPilot()
    seen, checked = [], 0
    for i in range(40 * 14):
        scene = Scene(dt=DT, t=i * DT, features=_ap_features(i, 40 * 3), palette=EMERALD)
        f = e.render(scene)
        seen.append(e.current)
        if e.child_frames is not None and 0.0 < e.blend < 1.0:
            a, b = e.child_frames
            want = (1 - e.blend) * a.astype(np.float64) + e.blend * b.astype(np.float64)
            assert np.abs(f.astype(np.float64) - want).max() < 1e-6
            checked += 1
    changes = [i for i in range(1, len(seen)) if seen[i] != seen[i - 1]]
    assert len(changes) == 1 and (changes[0] + 1) * DT >= 8.0
    assert seen[0] == "lofi" and seen[-1] == "beat_comets"
    assert checked >= 30


def test_autopilot_holds_the_dwell_even_when_the_music_changes_early():
    from engine.fx_beat import AutoPilot
    e = AutoPilot()
    run(e, 40 * 6, features=lambda i: _ap_features(i, 0))
    assert e.current == "lofi"


def _jitter_run(effect, seconds, feature_fn, seed, palette=EMERALD):
    """Full-output luminance of `effect` with dt jittering 2-80 ms; returns (times, lums).
    feature_fn(t, rng) -> AudioFeatures."""
    rng = np.random.default_rng(seed)
    t, times, lums = 0.0, [], []
    while t < seconds:
        dt = float(rng.uniform(0.002, 0.08))
        t += dt
        f = effect.render(Scene(dt=dt, t=t, features=feature_fn(t, rng), palette=palette))
        times.append(t)
        lums.append(lin_lum(f))
    return np.array(times), np.array(lums)


def _flash_pairs(times, lums):
    """(rise time, fall time) of every flash: rise >= 0.1 then fall >= 0.1 in mean luminance."""
    out, trough, peak, rising, t_rise = [], lums[0], lums[0], False, 0.0
    for t, v in zip(times, lums):
        if rising:
            if v > peak:
                peak = v
            elif peak - v >= 0.1:
                out.append((t_rise, t))
                rising, trough = False, v
        elif v < trough:
            trough = v
        elif v - trough >= 0.1:
            rising, peak, t_rise = True, v, t
    return out


def _worst_window(pairs):
    """Max flashes in any closed 1 s window, timed at the rise and timed at the fall."""
    return max(_max_in_window([p[0] for p in pairs]), _max_in_window([p[1] for p in pairs]))


def _app_palettes():
    import app
    from engine.color import GradientPalette
    pals = {k: GradientPalette.from_legacy(v) for k, v in app.PALETTES.items()}
    pals["blue_yellow"] = GradientPalette(
        [(0.0, (0, 0, 255)), (0.5, (0, 0, 255)), (0.8, (255, 255, 0)), (0.9, (255, 255, 0))],
        cyclic=False)
    return pals


def _sq(t, hz):
    return float(int(t * hz * 2) % 2 == 0)


@pytest.mark.parametrize("hz", [4, 6, 8, 10])
@pytest.mark.parametrize("seed", [0, 1])
def test_drop_storm_square_wave_energy_stays_within_three_flashes_per_second(hz, seed):
    from engine.fx_beat import DropStorm
    times, lums = _jitter_run(DropStorm(), 12.0,
                              lambda t, r: feat(energy=_sq(t, hz), flux=0.02), seed)
    assert _worst_window(_flash_pairs(times, lums)) <= 3


@pytest.mark.parametrize("cycles", [False, True])
@pytest.mark.parametrize("seed", [0, 1, 2])
def test_drop_storm_noisy_energy_stays_within_three_flashes_per_second(cycles, seed):
    from engine.fx_beat import DropStorm
    rng = np.random.default_rng(100 + seed)
    noise = rng.normal(0.0, 0.15, 4000)

    def fn(t, r):
        k = t % 6.0
        base = (0.1 + 0.8 * k / 4.0 if k < 4.0 else 0.95) if cycles else 0.5
        flux = (0.02 if k < 4.0 else 0.9) if cycles else 0.3
        return feat(energy=float(np.clip(base + noise[int(t * 40) % 4000], 0, 1)), flux=flux)
    times, lums = _jitter_run(DropStorm(), 24.0, fn, seed)
    assert _worst_window(_flash_pairs(times, lums)) <= 3


def test_drop_storm_flash_limit_holds_for_every_app_palette_and_centroid_pattern():
    """Colour changes (centroid moves the palette position) are luminance changes too."""
    from engine.fx_beat import DropStorm
    cases = [("sq", hz) for hz in (2, 3, 4, 5, 8, 12, 20)] + [("rand", 0)]
    for name, pal in _app_palettes().items():
        for kind, hz in cases:
            if kind == "sq":
                fn = lambda t, r, hz=hz: feat(energy=1.0, flux=0.6, centroid=_sq(t, hz))
            else:
                fn = lambda t, r: feat(energy=float(np.clip(0.8 + r.normal(0, 0.15), 0, 1)),
                                       flux=0.6, centroid=float(r.uniform()))
            for seed in (0, 1):
                times, lums = _jitter_run(DropStorm(), 8.0, fn, seed, pal)
                assert _worst_window(_flash_pairs(times, lums)) <= 3, (name, kind, hz, seed)


def test_strobe_flash_limit_holds_with_jittered_frames_timed_at_rise_and_fall():
    from engine.fx_beat import Strobe
    for seed in range(4):
        count = [0]

        def fn(t, r):
            if r.random() < 0.8:
                count[0] += 1                      # roughly a beat on most frames
            return feat(beat_count=count[0], beat_strength=1.0)
        times, lums = _jitter_run(Strobe(), 20.0, fn, seed)
        assert _worst_window(_flash_pairs(times, lums)) <= 3


def test_strobe_flash_shows_on_the_allowed_frame_even_with_long_frames():
    from engine.fx_beat import Strobe
    frames = run(Strobe(), 4, dt=0.1, features=lambda i: feat(beat_count=i, beat_strength=1.0))
    assert frames[1].min() == 1.0 and frames[0].max() == 0.0


def test_flash_governor_limits_any_frame_stream_timed_at_rise_and_fall():
    from engine.fx_beat import _FlashGovernor
    rng = np.random.default_rng(5)
    for hz in (3, 6, 12, 25):
        gov, t, times, lums = _FlashGovernor(3), 0.0, [], []
        while t < 10.0:
            t += float(rng.uniform(0.002, 0.08))
            raw = np.full((NUM_LEDS, 3), _sq(t, hz) * 0.9 + 0.05)
            times.append(t)
            lums.append(lin_lum(gov.apply(raw, t)))
        assert _worst_window(_flash_pairs(times, lums)) <= 3, hz
        assert max(lums) > 0.5          # not simply muted


def test_strobe_stall_after_a_fire_keeps_rise_and_fall_counts_within_three():
    """dt = 1.0 right after a fire used to give 4 falls in 0.18 s."""
    from engine.fx_beat import Strobe
    e, t, bc, times, lums = Strobe(), 0.0, 0, [], []
    dts = [0.025, 0.025, 1.0] + [0.03] * 12
    for i, dt in enumerate(dts):
        t += dt
        bc += i in {1, 3, 5, 7, 9, 11}
        f = e.render(Scene(dt=dt, t=t, features=feat(beat_count=bc, beat_strength=1.0),
                           palette=EMERALD))
        times.append(t)
        lums.append(lin_lum(f))
    assert _worst_window(_flash_pairs(times, lums)) <= 3
    assert max(lums) == 1.0                    # still flashes


def test_strobe_is_not_left_dark_after_a_blocked_burst():
    from engine.fx_beat import Strobe
    frames = run(Strobe(), 120, features=lambda i: feat(beat_count=i // 3 + 1, beat_strength=1.0))
    assert any(f.max() == 1.0 for f in frames[60:])


def test_drop_storm_ignores_non_finite_inputs():
    from engine.fx_beat import DropStorm
    e = DropStorm()
    run(e, 5, features=feat(energy=float("nan"), centroid=float("nan"), flux=float("inf")))
    out = run(e, 40, features=feat(energy=0.8, centroid=0.3, flux=0.02))
    assert all(np.isfinite(f).all() for f in out) and max(f.max() for f in out) > 0.05
