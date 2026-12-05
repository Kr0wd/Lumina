import numpy as np

from engine.color import (
    EMERALD,
    GAMMA_LUT,
    GradientPalette,
    oklab_to_oklch,
    oklab_to_srgb,
    srgb_to_oklab,
)


def test_gamma_lut_goldens():
    assert GAMMA_LUT.dtype == np.uint8 and GAMMA_LUT.shape == (256,)
    assert (GAMMA_LUT[0], GAMMA_LUT[1], GAMMA_LUT[128], GAMMA_LUT[255]) == (0, 0, 49, 255)
    assert np.all(np.diff(GAMMA_LUT.astype(int)) >= 0)


def test_oklab_reference_red_and_round_trip():
    assert np.allclose(srgb_to_oklab(np.array([1., 0., 0.])), [0.62796, 0.22486, 0.12585], atol=1e-3)
    rgb = np.random.default_rng(0).random((500, 3))
    assert np.allclose(oklab_to_srgb(srgb_to_oklab(rgb)), rgb, atol=1e-3)


def test_red_to_blue_takes_short_path_without_gray():
    p = GradientPalette([(0, (255, 0, 0)), (1, (0, 0, 255))], cyclic=False)
    r, g, b = p.sample(np.array([0.5]))[0]
    assert r > g and b > g                       # through magenta, not green
    assert oklab_to_oklch(srgb_to_oklab(np.array([r, g, b])))[1] >= 0.8 * 0.2577


def test_fade_to_black_keeps_hue():
    p = GradientPalette([(0, (0, 220, 90)), (1, (0, 0, 0))], cyclic=False)
    r, g, b = p.sample(np.array([0.5]))[0]
    assert g > 2 * r and g > 2 * b


def test_cyclic_palette_has_no_seam():
    s = EMERALD.sample(np.array([0.0, 0.9999]))
    assert np.abs(s[0] - s[1]).max() < 0.02


def test_kelvin_to_rgb_red_saturates_at_6600():
    from engine.color import kelvin_to_rgb
    assert kelvin_to_rgb(6600)[0] == 255


def test_kelvin_to_rgb_blue_rises_from_2000_to_6500():
    from engine.color import kelvin_to_rgb
    blues = [kelvin_to_rgb(k)[2] for k in range(2000, 6501, 100)]
    assert all(b2 >= b1 for b1, b2 in zip(blues, blues[1:])) and blues[-1] > blues[0] + 200


def test_kelvin_to_rgb_candle_is_warm_and_input_is_clamped():
    from engine.color import kelvin_to_rgb
    assert kelvin_to_rgb(2400)[2] < 80
    assert kelvin_to_rgb(1) == kelvin_to_rgb(1000) and kelvin_to_rgb(1e9) == kelvin_to_rgb(40000)
