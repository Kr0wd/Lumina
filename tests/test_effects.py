import dataclasses

import numpy as np
import pytest

from engine.color import EMERALD
from engine.config import NUM_LEDS
from engine.dsp import AudioFeatures
from engine import fx_ambient, fx_audio, fx_motion
from engine.effects import EFFECTS, Scene
from engine.fx_beat import AffectiveField, EmeraldWave

DT = 1 / 40
_SCENE_KEYS = {"valence", "arousal", "speed"}


def _scene(t, dt, kw):
    scene_kw = {k: v for k, v in kw.items() if k in _SCENE_KEYS}
    feat_kw = {k: v for k, v in kw.items() if k not in _SCENE_KEYS}
    feats = dataclasses.replace(AudioFeatures.SILENT, **feat_kw)
    return Scene(dt=dt, t=t, features=feats, palette=EMERALD, **scene_kw)


def frames(effect, n=1, dt=DT, **kw):
    """Render n consecutive frames with constant features; kwargs are feature or scene fields."""
    out = []
    for i in range(n):
        out.append(effect.render(_scene((i + 1) * dt, dt, kw)))
    return out


def frame(effect, **kw):
    return frames(effect, n=1, **kw)[0]


def render_at(effect, seconds, fps, **kw):
    n = round(seconds * fps)
    return frames(effect, n=n, dt=1.0 / fps, **kw)[-1]


def mean_lag(effect, n=160, **kw):
    """Flow in LEDs per 0.1 s, positive toward increasing LED index.

    Cross-correlates brightness between frames 0.1 s (4 frames) apart, summing the
    correlation over many frame pairs and refining the peak by parabolic interpolation.
    """
    fr = frames(effect, n=n, **kw)[40:]
    bright = [f.max(axis=1).astype(np.float64) for f in fr]
    shifts = list(range(-8, 9))
    acc = np.zeros(len(shifts))
    for a, b in zip(bright[:-4], bright[4:]):
        for j, s in enumerate(shifts):
            x = a[max(0, -s): NUM_LEDS - max(0, s)]
            y = b[max(0, s): NUM_LEDS - max(0, -s)]
            x, y = x - x.mean(), y - y.mean()
            den = np.sqrt((x * x).sum() * (y * y).sum())
            if den > 0:
                acc[j] += (x * y).sum() / den
    k = int(np.argmax(acc))
    lag = float(shifts[k])
    if 0 < k < len(shifts) - 1:
        c0, c1, c2 = acc[k - 1], acc[k], acc[k + 1]
        d = c0 - 2 * c1 + c2
        if d < 0:
            lag += 0.5 * (c0 - c2) / d
    return lag


# --- Emerald wave -----------------------------------------------------------

def test_emerald_looks_green():
    f = frames(EmeraldWave(), centroid=0.5, energy=0.7, n=80)[-1]
    r, g, b = f.mean(axis=0)
    assert g >= 2 * max(r, b)


def test_emerald_has_true_dark_and_bright_regions():
    f = frames(EmeraldWave(), centroid=0.5, energy=1.0, n=120)[-1].max(axis=1)
    assert (f == 0).any() and f.max() > 0.7


def test_emerald_flows_with_speed_tied_to_centroid():
    slow = mean_lag(EmeraldWave(), centroid=0.2)
    fast = mean_lag(EmeraldWave(), centroid=0.9)
    assert slow > 0 and fast >= 1.5 * slow


def test_emerald_motion_is_frame_rate_independent():
    a = render_at(EmeraldWave(), seconds=2, fps=40, centroid=0.5, energy=0.5)
    b = render_at(EmeraldWave(), seconds=2, fps=20, centroid=0.5, energy=0.5)
    assert np.abs(a - b).max() < 0.02


# --- Affective field --------------------------------------------------------

def test_affective_hue_is_continuous_across_valence_zero():
    a = frame(AffectiveField(), valence=-0.01, arousal=0.5)
    b = frame(AffectiveField(), valence=+0.01, arousal=0.5)
    assert np.abs(a - b).max() < 0.05


def test_affective_quadrants_read_warm_and_cool():
    warm = frame(AffectiveField(), valence=0.8, arousal=0.8).mean(axis=0)
    cool = frame(AffectiveField(), valence=-0.8, arousal=-0.8).mean(axis=0)
    assert warm[0] > warm[2] and cool[2] > cool[0]


@pytest.mark.parametrize("name", sorted(EFFECTS))
def test_effect_contract(name):
    f = frame(EFFECTS[name]())
    assert f.shape == (148, 3) and f.dtype == np.float32
    assert np.isfinite(f).all() and f.min() >= 0 and f.max() <= 1


def test_registry_keys():
    assert sorted(EFFECTS) == sorted([
        "emerald_wave", "flowing_river", "beat_comets", "dual_pingpong", "chase", "heartbeat",
        "horse_race", "acoustic_fountain", "affective_field", "vibe_match",
        "dual_split", "drop_storm", "strobe", "autopilot",
        "liquid_flow", "ocean_swell", "aurora_river", "lava_flow", "cyber_stream",
        "prism_river", "vocal_stream", "hardware_river", "hardware_meteor", "ambient_silk",
        "ambient_nebula", "ambient_waterfall",
        "pulse", "vocal", "flow", "earthquake", "spectrum", "lofi",
        "solid", "candle", "breathe", "sunset", "aurora", "rainbow_drift", "ocean",
        "cyberpunk", "party_rainbow", "meteor_rain",
        *fx_audio.EFFECTS, *fx_motion.EFFECTS, *fx_ambient.CUSTOM_EFFECTS])
    assert len(fx_audio.EFFECTS) == len(fx_motion.EFFECTS) == len(fx_ambient.CUSTOM_EFFECTS) == 65
