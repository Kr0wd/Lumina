"""Region isolation: LEDs outside an effect's active regions stay at exactly zero.

Reproduces the leak first reported on the lantern effect (au_anderson_localization): after a beat the
lit lantern is surrounded by a faint glow over the whole strip, from the 0.12 brightness floor, a
constant +0.04 level and the long sqrt() tail of the localized wave. Event/region effects now declare
`floor = 0` and an `isolate` gate (see fx_ambient.isolate).
"""
import dataclasses

import numpy as np
import pytest
from scipy.ndimage import distance_transform_edt

import engine.renderer as R
from engine import fx_ambient
from engine.config import NUM_LEDS
from engine.dsp import AudioFeatures
from engine.effects import EFFECTS, Scene
from engine.palettes import CINEMA_PALETTES

# Effects that opted in, each with a gate measured against its own output (see isolate_gate). The gate
# is per effect on purpose: effects with soft washes or dim particles as part of their look stay ungated.
ISOLATED = ("au_anderson_localization", "au_quantum_zeno", "au_confetti_drop", "au_axon_spikes",
            "au_beat_comets", "au_gravity_well")
INTERNAL = ("au_acoustic_levitation",)        # isolates its pearl term itself (PEARL_GATE); the shimmer stays
ORIGINAL = {"au_anderson_localization": {"isolate": None, "floor": 0.12}}   # the settings before isolation
# bollywood_spotlight: its constant stage haze (0.1 + noise) is the far glow, 5x the beam tails, so it is the
# look. lorentz_cyclotron: 24 sparks leave only 7% of the strip outside any spark, nothing to isolate.
NOT_ISOLATED = ("au_bollywood_spotlight", "au_lorentz_cyclotron", "au_piezo_fracture",
                "au_onset_sparks", "au_josephson_slips", "au_sonoluminescence", "au_ferrofluid_spikes")
DT = 1 / 40
PAL = R._loop_gradient(CINEMA_PALETTES["tokyo_midnight"].hex_stops)
FAR = 12               # LEDs farther than this from every active LED are inactive
BEAT_EVERY = 1.5


def _feats(beat_n, energy, since):
    k = np.exp(-since / 0.25)
    return dataclasses.replace(
        AudioFeatures.SILENT, is_silent=False, low=energy * (0.15 + 0.85 * k), mid=energy * 0.3,
        high=energy * 0.2, energy=energy * (0.25 + 0.6 * k), beat_count=beat_n,
        beat_strength=energy * k, bpm=100.0, flux=0.1 * k, centroid=0.4, crest=0.5)


def render(key, energy, seconds=10, beat_every=BEAT_EVERY, **attrs):
    eff = EFFECTS[key]()
    for a, v in attrs.items():
        setattr(eff, a, v)
    n, last, out = 0, -9.0, []
    for i in range(int(seconds / DT)):
        t = i * DT
        if t - last >= beat_every and t >= 1.0:
            n, last = n + 1, t
        out.append(eff.render(Scene(dt=DT, t=t, features=_feats(n, energy, t - last), palette=PAL)))
    return np.array(out)[int(3 / DT):]


def _far_masks(v, core):
    """Per frame: LEDs more than FAR from any LED emitting at least `core` (None if none does)."""
    masks = []
    for fr in v:
        act = fr >= core
        masks.append(distance_transform_edt(~act) > FAR if act.any() else None)
    return masks


# (core, allowed): beyond FAR LEDs from any LED lit at >= core, output may not exceed `allowed`.
# 0.01/0 is exact darkness around any glow at all; 0.10/0.04 is the visible bound around a real
# lantern (its own halo fades out naturally; V 0.04 is under 1/255 duty at gamma 2.4).
@pytest.mark.parametrize("core,allowed", [(0.01, 0.0), (0.10, 0.04)])
@pytest.mark.parametrize("beat_every", [0.5, BEAT_EVERY])
@pytest.mark.parametrize("energy", [0.3, 0.6, 1.0])
@pytest.mark.parametrize("key", ISOLATED)
def test_inactive_regions_stay_dark_in_every_frame(key, energy, beat_every, core, allowed):
    if allowed and key != ISOLATED[0]:
        pytest.skip("visible-halo tier is for the lantern, whose halo fades to a floor of 0")
    if key == "au_axon_spikes":
        pytest.skip("its refractory wake is intentional and long; test_axon_pulse_and_refractory_wake... audits it")
    v = render(key, energy, beat_every=beat_every).max(-1)
    checked = 0
    for fr, far in zip(v, _far_masks(v, core)):
        if far is None or not far.any():
            continue
        checked += 1
        assert fr[far].max() <= allowed, (key, energy, float(fr[far].max()))
    assert checked > 20                                              # the animation really had active regions


@pytest.mark.parametrize("energy", [0.3, 0.6, 1.0])
@pytest.mark.parametrize("key", ISOLATED)
def test_active_regions_keep_their_look_and_beat_response(key, energy):
    iso = render(key, energy).max(-1)
    base = render(key, energy, **ORIGINAL.get(key, {"isolate": None})).max(-1)   # same effect before isolation
    lantern = key == ISOLATED[0]                                      # its floor is removed on purpose
    lit = base >= (0.6 if lantern else 0.3)
    assert lit.any()
    assert np.abs(iso - base)[lit].max() <= 0.10                     # lit LEDs: same colour and level
    if not lantern:
        assert (iso >= 0.25).mean() >= 0.9 * (base >= 0.25).mean()   # no lit area lost
    assert np.percentile(iso, 99.5) >= 0.95 * np.percentile(base, 99.5)    # peak responsiveness kept
    assert iso.max(1).std() >= 0.9 * base.max(1).std()               # beat-to-beat dynamics kept


# --- the gate itself --------------------------------------------------------------------------

def _lobe(centre, width, amp):
    return amp * np.exp(-((np.arange(NUM_LEDS) - centre) / width) ** 2)


def test_gate_zeroes_everything_outside_the_reach_of_an_active_lobe():
    lv = _lobe(40, 3.0, 1.0) + 0.04 + 0.05 * np.exp(-((np.arange(NUM_LEDS) - 120) / 2.0) ** 2)
    out = fx_ambient.isolate(lv, 0.12, 0.30, 6)
    idx = np.arange(NUM_LEDS)
    seeds = idx[lv >= 0.30]                                          # LEDs that make the region
    dist = np.min(np.abs(idx[:, None] - seeds[None, :]), axis=1)
    assert (out[dist > 6 + fx_ambient._ISOLATE_SOFT] == 0.0).all()   # nothing survives past the soft edge
    assert out[120] == 0.0                                           # an isolated faint blob is not a region
    assert np.allclose(out[np.abs(idx - 40) <= 4], lv[np.abs(idx - 40) <= 4])   # the lit lobe is untouched


def test_gate_fade_is_continuous_and_monotone_with_no_pop():
    amps = np.linspace(1.0, 0.0, 400)
    centre = np.array([_lobe(60, 3.0, a)[60] for a in amps])        # peak LED of the fading lobe
    outs = np.array([fx_ambient.isolate(_lobe(60, 3.0, a), 0.12, 0.30, 6)[60] for a in amps])
    assert (np.diff(outs) <= 1e-12).all()                           # fades monotonically
    assert np.abs(np.diff(outs)).max() <= 0.02                      # no step larger than the fade itself
    assert outs[-1] == 0.0 and np.allclose(outs[centre >= 0.30], centre[centre >= 0.30])


def test_gate_does_not_bridge_two_lobes_into_the_dark_gap_between_them():
    lv = _lobe(30, 2.5, 1.0) + _lobe(110, 2.5, 1.0)
    out = fx_ambient.isolate(lv, 0.12, 0.30, 6)
    assert (out[45:95] == 0.0).all()


def test_gate_is_identity_when_off_and_ignores_nan():
    lv = np.linspace(0, 1, NUM_LEDS)
    assert np.array_equal(fx_ambient.isolate(lv, 0.0, 0.0, 0), lv)
    bad = np.full(NUM_LEDS, np.nan)
    assert (fx_ambient.isolate(bad, 0.12, 0.30, 6) == 0.0).all()


def test_only_declared_effects_use_the_gate():
    gated = {k for k, c in EFFECTS.items() if getattr(c, "isolate", None)}
    assert gated == set(ISOLATED)
    assert EFFECTS["au_acoustic_levitation"].PEARL_GATE and not EFFECTS["au_acoustic_levitation"].isolate
    assert not gated & set(NOT_ISOLATED)
    assert EFFECTS["au_anderson_localization"].floor == 0.0          # lantern: true darkness, no floor at all


@pytest.mark.parametrize("key", ISOLATED[1:])
def test_floor_is_kept_inside_active_regions_and_gone_outside(key):
    """The gate multiplies the floored level: lit regions keep the floor lift, dark ones get exactly 0."""
    eff = EFFECTS[key]()
    eff.palette = PAL
    lv = np.zeros(NUM_LEDS)
    lv[60:70] = 0.6
    out = eff.shade(np.zeros(NUM_LEDS), lv).max(-1)
    assert eff.floor > 0 and out[65] > 0.0 and out[0] == 0.0 and out[147] == 0.0


# --- particle effects: the gate must follow the whole intentional tail, not only the bright core ---------

WHITE = R._loop_gradient(["#FFFFFF", "#FFFFFF", "#FFFFFF"])       # V == level, so no palette dependence


def _levels(key, energy, beat_every, **attrs):
    global PAL
    keep, PAL = PAL, WHITE
    try:
        return render(key, energy, beat_every=beat_every, **attrs).max(-1)
    finally:
        PAL = keep


@pytest.mark.parametrize("beat_every", [0.5, BEAT_EVERY])
@pytest.mark.parametrize("energy", [0.3, 1.0])
@pytest.mark.parametrize("key", ["au_beat_comets", "au_gravity_well"])
def test_particle_tails_and_fades_are_kept(key, energy, beat_every):
    iso, base = _levels(key, energy, beat_every), _levels(key, energy, beat_every, isolate=None)
    shown = base > 0.12                                              # everything above the bare floor
    assert np.abs(iso - base)[shown].max() <= 0.02                   # tail brightness unchanged
    assert (iso > 0.12).sum() >= 0.98 * shown.sum()                  # no tail cut short
    assert iso.sum() >= 0.30 * base.sum()                            # only the dark floor between particles goes
    assert (iso == 0).mean() >= 0.25 and not (base == 0).any()      # ... and it does go (base is never dark)


@pytest.mark.parametrize("key", ISOLATED)
def test_isolated_effects_keep_their_description(key):
    assert EFFECTS[key].__doc__ and EFFECTS[key].__doc__.strip()


# --- axon_spikes / acoustic_levitation: isolate one component, audited against the effect's own level -----

from engine.fx_ambient import fv                                                                # noqa: E402

CONST = {"au_axon_spikes": 0.03, "au_acoustic_levitation": 0.03}


def _audited(key, energy, beat_every, **attrs):
    """White palette frames plus the level the effect hands to shade() (its own ground truth)."""
    eff = EFFECTS[key]()
    for a, v in attrs.items():
        setattr(eff, a, v)
    seen, shade = [], eff.shade
    eff.shade = lambda pos, level: (seen.append(np.broadcast_to(level, (NUM_LEDS,)).astype(float)), shade(pos, level))[1]
    n, last, frames, extra = 0, -9.0, [], []
    for i in range(400):
        t = i * DT
        if t - last >= beat_every and t >= 1.0:
            n, last = n + 1, t
        f = _feats(n, energy, t - last)
        frames.append(eff.render(Scene(dt=DT, t=t, features=f, palette=WHITE)).max(-1))
        extra.append((getattr(eff, "p", None) is not None and eff.p.copy(), getattr(eff, "k", 0.0), float(fv(f.energy))))
    return np.array(frames)[120:], np.array(seen)[120:], extra[120:]


@pytest.mark.parametrize("beat_every", [0.5, BEAT_EVERY])
@pytest.mark.parametrize("energy", [0.3, 0.6, 1.0])
def test_axon_pulse_and_refractory_wake_survive_and_the_rest_is_dark(energy, beat_every):
    key = "au_axon_spikes"
    base, lv0, _ = _audited(key, energy, beat_every, isolate=None)
    iso, lv1, _ = _audited(key, energy, beat_every)
    struct = np.maximum(lv0 - CONST[key], 0)                         # 0.9 u + 0.25 v: the pulse and its wake
    intended, dead = struct >= 0.02, struct < 0.005
    assert intended.any() and dead.mean() > 0.5
    assert iso[dead].max() == 0.0                                    # nothing unrelated to pulse or wake
    assert iso[intended].sum() >= 0.97 * base[intended].sum()        # pulse and wake energy kept
    ratio = iso[intended] / base[intended]
    assert (ratio < 0.9).mean() <= 0.02 and ratio.min() >= 0.5       # no wake dimmed
    assert (iso > 0.15).sum() >= 0.97 * (base > 0.15).sum()          # active area (V 0.12 is the bare floor lift)
    assert np.percentile(iso, 99.5) >= 0.97 * np.percentile(base, 99.5)
    drive_i, drive_b = (iso * intended).sum(1), (base * intended).sum(1)   # per-frame pulse + wake light
    assert np.corrcoef(drive_i, drive_b)[0, 1] >= 0.995              # same animation timing (the dark floor goes)


@pytest.mark.parametrize("beat_every", [0.5, BEAT_EVERY])
@pytest.mark.parametrize("energy", [0.3, 0.6, 1.0])
def test_levitation_shimmer_stays_everywhere_and_only_pearl_tails_go(energy, beat_every):
    key = "au_acoustic_levitation"
    base, lv0, ex = _audited(key, energy, beat_every, PEARL_GATE=None)
    iso, lv1, _ = _audited(key, energy, beat_every)
    near = np.array([np.abs(X_[None, :] - np.atleast_1d(p)[:, None]).min(0) < 8 for p, _, _ in ex])
    assert (~near).any()
    assert np.allclose(iso[~near], base[~near], atol=1e-6)           # away from pearls nothing changed
    assert iso[~near].min() > 0.0                                    # the shimmer (and its base glow) stays lit
    if energy >= 0.6:
        assert iso[~near].std() > 0.003                              # ... and it still varies like cos(kx)
    d = lv0 - lv1                                                    # what the pearl gate removed
    assert d.min() >= -1e-12 and d.max() <= 0.02                     # only pearl tails below 0.02
    assert d[~near].max() <= 1e-9                                    # (gaussian dust far from a pearl)
    assert iso.sum() >= 0.99 * base.sum()                            # shimmer + pearl energy kept
    assert (iso > 0.12).sum() >= 0.99 * (base > 0.12).sum()          # active area
    assert np.percentile(iso, 99.5) >= 0.99 * np.percentile(base, 99.5)
    assert 0.95 <= iso.mean(1).std() / base.mean(1).std() <= 1.05


X_ = np.arange(NUM_LEDS, dtype=float)
