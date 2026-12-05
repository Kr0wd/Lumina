"""Phase 3 palette optimisation: dim palettes are lifted without losing hue, saturation or safety."""
import colorsys

import numpy as np
import pytest

import engine.renderer as R
from engine.color import GAMMA_LUT
from engine.config import LED_MA_FULL, NUM_LEDS
from engine.palettes import CINEMA_PALETTES, hex_to_rgb255
from engine.pipeline import FrameFinisher

# palette id -> (stops before Phase 3, minimum mean HSV value afterwards)
LIFTED = {
    "nordic_spruce": (["#011F14", "#008F5A", "#73FFC2"], 0.58),
    "bioluminescent_deep": (["#000B14", "#005F73", "#00FFC5"], 0.55),
    "ember_rose": (["#1F1616", "#9E0031", "#FF6B8B"], 0.58),
    "emerald_terminal": (["#000000", "#002B0F", "#00FF41"], 0.48),
    "deep_lagoon": (["#001219", "#005F73", "#0A9396", "#94D2BD", "#E9D8A6"], 0.58),
    "eucalyptus_mist": (["#0E1F1A", "#2D5A4A", "#6FA58C", "#B7D7C6", "#EEF5EF"], 0.58),
    "tokyo_neo_noir": (["#05050A", "#1A1A2E", "#0F3460", "#E94560", "#00E1FF"], 0.58),
    "vampire_sunset": (["#0A0004", "#3D0010", "#8B0025", "#E8432E", "#FF9E6D"], 0.58),
}
POS = np.linspace(0, 1, NUM_LEDS, endpoint=False)


def _hsv(hexstr):
    return colorsys.rgb_to_hsv(*(c / 255 for c in hex_to_rgb255(hexstr)))


def _sample(stops):
    return R._loop_gradient(stops).sample(POS).astype(np.float64)


def _mean_v(g):
    return float(g.max(1).mean())


def _sat(g):
    v = g.max(1)
    return float(np.where(v > 1e-6, (v - g.min(1)) / np.maximum(v, 1e-6), 0).mean())


def _ma(g):
    duty = np.rint(255 * g ** 2.4)
    return duty.sum() / 255 * LED_MA_FULL / 3 + NUM_LEDS


@pytest.mark.parametrize("pid", LIFTED)
def test_lifted_palette_is_brighter_but_keeps_hue_and_saturation(pid):
    old, floor = LIFTED[pid]
    new = CINEMA_PALETTES[pid].hex_stops
    assert len(new) == len(old)
    before, after = _sample(old), _sample(new)
    assert _mean_v(after) >= floor and _mean_v(after) > _mean_v(before)
    assert _sat(after) >= _sat(before) - 0.02                    # no washing out
    for o, n in zip(old, new):
        (ho, so, vo), (hn, sn, vn) = _hsv(o), _hsv(n)
        assert vn >= vo - 0.01                                  # never darker
        if so > 0.3:                                            # coloured stops keep hue and saturation
            assert abs(((hn - ho + 0.5) % 1.0) - 0.5) * 360 < 3.0 and abs(sn - so) < 0.03
        else:
            assert n == o                                       # neutrals and anchors untouched


@pytest.mark.parametrize("pid", LIFTED)
def test_anchor_stops_and_endpoints_are_unchanged(pid):
    old = LIFTED[pid][0]
    new = CINEMA_PALETTES[pid].hex_stops
    assert new[0] == old[0] and new[-1] == old[-1]


@pytest.mark.parametrize("pid", LIFTED)
def test_lift_adds_bounded_power_and_no_white_out(pid):
    old = LIFTED[pid][0]
    before, after = _sample(old), _sample(CINEMA_PALETTES[pid].hex_stops)
    assert _ma(after) <= _ma(before) * 1.6 + 1                  # modest rise at full level
    assert _ma(after) <= max(2300, _ma(before) * 1.25)          # no new budget breach (pastel palettes already exceed it)
    assert float((after.min(1) > 0.97).mean()) <= float((before.min(1) > 0.97).mean()) + 0.01


@pytest.mark.parametrize("pid", list(CINEMA_PALETTES))
def test_every_palette_samples_inside_gamut(pid):
    g = _sample(CINEMA_PALETTES[pid].hex_stops)
    assert np.isfinite(g).all() and g.min() >= 0.0 and g.max() <= 1.0


@pytest.mark.parametrize("pid", ["emerald_terminal", "vampire_sunset", "tokyo_neo_noir"])
def test_gamma_is_applied_once_and_hue_survives_the_finisher(pid):
    g = _sample(CINEMA_PALETTES[pid].hex_stops).astype(np.float32)
    out = FrameFinisher(dither=False, circadian=False).finish(g, 0.025, hour=12)
    if _ma(g.astype(np.float64)) <= 2300:                       # power cap would rescale otherwise
        assert (out == GAMMA_LUT[np.rint(g * 255).astype(int)]).all()
    lit = (g.max(1) > 0.5) & ((g.max(1) - g.min(1)) / np.maximum(g.max(1), 1e-6) > 0.5)
    for gi, oi in zip(g[lit], out[lit]):
        ho = colorsys.rgb_to_hsv(*(oi / 255.0))[0]
        hg = colorsys.rgb_to_hsv(*(gi.astype(np.float64) ** 2.4))[0]    # the single gamma, nothing else
        assert abs(((ho - hg + 0.5) % 1.0) - 0.5) * 360 < 4
