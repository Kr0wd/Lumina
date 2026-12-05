"""Colour science: gamma LUT, Oklab/OKLCh conversions and gradient palettes.

"Perceptual" means sRGB-encoded float in [0, 1]. Effects output perceptual
values; GAMMA_LUT then converts them to LED duty cycle. Never apply the LUT to
values in linear light.
"""
from __future__ import annotations

import math

import numpy as np

from engine.config import GAMMA

# --- gamma ----------------------------------------------------------------

GAMMA_LUT: np.ndarray = np.round(
    (np.arange(256, dtype=np.float64) / 255.0) ** GAMMA * 255.0
).astype(np.uint8)


def apply_gamma(rgb_u8: np.ndarray) -> np.ndarray:
    """Map perceptual uint8 RGB to LED duty-cycle uint8 RGB via the LUT."""
    return GAMMA_LUT[np.asarray(rgb_u8, dtype=np.uint8)]


# --- sRGB <-> Oklab (Bjorn Ottosson's published matrices) -------------------

_M1 = np.array([
    [0.4122214708, 0.5363325363, 0.0514459929],
    [0.2119034982, 0.6806995451, 0.1073969566],
    [0.0883024619, 0.2817188376, 0.6299787005],
])
_M2 = np.array([
    [0.2104542553, 0.7936177850, -0.0040720468],
    [1.9779984951, -2.4285922050, 0.4505937099],
    [0.0259040371, 0.7827717662, -0.8086757660],
])
_M1_INV = np.linalg.inv(_M1)
_M2_INV = np.linalg.inv(_M2)


def _srgb_to_linear(c: np.ndarray) -> np.ndarray:
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.04045, c / 12.92, ((np.maximum(c, 0.0) + 0.055) / 1.055) ** 2.4)


def _linear_to_srgb(c: np.ndarray) -> np.ndarray:
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055)


def srgb_to_oklab(rgb: np.ndarray) -> np.ndarray:
    lin = _srgb_to_linear(rgb)
    lms = np.cbrt(lin @ _M1.T)
    return lms @ _M2.T


def _oklab_to_linear(lab: np.ndarray) -> np.ndarray:
    lms = (np.asarray(lab, dtype=np.float64) @ _M2_INV.T) ** 3
    return lms @ _M1_INV.T


def oklab_to_srgb(lab: np.ndarray) -> np.ndarray:
    return _linear_to_srgb(_oklab_to_linear(lab))


def oklab_to_oklch(lab: np.ndarray) -> np.ndarray:
    lab = np.asarray(lab, dtype=np.float64)
    L, a, b = lab[..., 0], lab[..., 1], lab[..., 2]
    return np.stack([L, np.hypot(a, b), np.arctan2(b, a)], axis=-1)


def oklch_to_oklab(lch: np.ndarray) -> np.ndarray:
    lch = np.asarray(lch, dtype=np.float64)
    L, C, h = lch[..., 0], lch[..., 1], lch[..., 2]
    return np.stack([L, C * np.cos(h), C * np.sin(h)], axis=-1)


def oklch_to_srgb(L, C, h_rad) -> np.ndarray:
    L, C, h = np.broadcast_arrays(
        np.asarray(L, dtype=np.float64),
        np.asarray(C, dtype=np.float64),
        np.asarray(h_rad, dtype=np.float64),
    )
    return oklab_to_srgb(oklch_to_oklab(np.stack([L, C, h], axis=-1)))


def hsv_to_rgb(h, s, v) -> np.ndarray:
    """Vectorized HSV (all in [0, 1]) to RGB floats in [0, 1], shape (..., 3)."""
    h, s, v = np.broadcast_arrays(*(np.asarray(x, dtype=np.float64) for x in (h, s, v)))
    h6 = (h % 1.0) * 6.0
    i = np.floor(h6).astype(int) % 6
    f = h6 - np.floor(h6)
    p = v * (1.0 - s)
    q = v * (1.0 - s * f)
    t = v * (1.0 - s * (1.0 - f))
    r = np.choose(i, [v, q, p, p, t, v])
    g = np.choose(i, [t, v, v, q, p, p])
    b = np.choose(i, [p, p, t, v, v, q])
    return np.stack([r, g, b], axis=-1)


# --- gradient palettes ------------------------------------------------------

_LOW_CHROMA = 0.01
_GAMUT_EPS = 1e-6


def _in_gamut(lch: np.ndarray) -> np.ndarray:
    lin = _oklab_to_linear(oklch_to_oklab(lch))
    return np.all((lin >= -_GAMUT_EPS) & (lin <= 1 + _GAMUT_EPS), axis=-1)


def fit_gamut(lch: np.ndarray) -> np.ndarray:
    """Reduce chroma (8 bisection steps) until every colour is in sRGB gamut."""
    lch = lch.copy()
    lch[:, 0] = np.clip(lch[:, 0], 0.0, 1.0)
    bad = ~_in_gamut(lch)
    if bad.any():
        lo = np.zeros(int(bad.sum()))
        hi = lch[bad, 1].copy()
        probe = lch[bad].copy()
        for _ in range(8):
            mid = (lo + hi) / 2
            probe[:, 1] = mid
            ok = _in_gamut(probe)
            lo = np.where(ok, mid, lo)
            hi = np.where(ok, hi, mid)
        lch[bad, 1] = lo
    return lch


_fit_gamut = fit_gamut      # backwards-compatible alias


def _stop_hues(lch: np.ndarray) -> np.ndarray:
    """Hues per stop; near-grey stops borrow the nearest chromatic stop's hue."""
    hue = lch[:, 2].copy()
    chromatic = np.flatnonzero(lch[:, 1] >= _LOW_CHROMA)
    if chromatic.size == 0:
        return np.zeros_like(hue)
    for i in np.flatnonzero(lch[:, 1] < _LOW_CHROMA):
        hue[i] = hue[chromatic[np.argmin(np.abs(chromatic - i))]]
    return hue


class GradientPalette:
    """Colour ramp interpolated in OKLCh along the shorter hue arc.

    Stops are (position, (r, g, b)) with r, g, b in 0-255 and positions in
    [0, 1]. A cyclic palette closes the loop back to its first stop at t = 1.
    The lookup table is built once here; sample() is a vectorized lookup.
    """

    def __init__(self, stops, cyclic: bool = True, size: int = 512):
        stops = sorted(((float(p), tuple(c)) for p, c in stops), key=lambda s: s[0])
        if len(stops) < 2:
            raise ValueError("GradientPalette needs at least two stops")
        if cyclic and stops[-1][0] < 1.0:
            stops.append((1.0, stops[0][1]))
        self.cyclic = cyclic
        self.size = size

        pos = np.array([p for p, _ in stops])
        rgb = np.array([c for _, c in stops], dtype=np.float64) / 255.0
        lch = oklab_to_oklch(srgb_to_oklab(rgb))
        hue = _stop_hues(lch)
        # walk the shorter arc between consecutive stops
        for i in range(1, len(hue)):
            d = (hue[i] - hue[i - 1] + np.pi) % (2 * np.pi) - np.pi
            hue[i] = hue[i - 1] + d

        if cyclic:
            t = np.arange(size, dtype=np.float64) / size
        else:
            t = np.linspace(0.0, 1.0, size)
        ramp = np.stack(
            [np.interp(t, pos, lch[:, 0]), np.interp(t, pos, lch[:, 1]), np.interp(t, pos, hue)],
            axis=-1,
        )
        ramp = fit_gamut(ramp)
        srgb = oklch_to_srgb(ramp[:, 0], ramp[:, 1], ramp[:, 2])
        self._table = np.clip(srgb, 0.0, 1.0).astype(np.float32)

    def sample(self, t: np.ndarray) -> np.ndarray:
        t = np.asarray(t, dtype=np.float64).ravel()
        tab = self._table
        n = self.size
        if self.cyclic:
            x = (t % 1.0) * n
            i0 = np.floor(x).astype(np.intp) % n
            i1 = (i0 + 1) % n
            f = (x - np.floor(x)).astype(np.float32)[:, None]
        else:
            x = np.clip(t, 0.0, 1.0) * (n - 1)
            i0 = np.minimum(np.floor(x).astype(np.intp), n - 2)
            i1 = i0 + 1
            f = (x - i0).astype(np.float32)[:, None]
        return tab[i0] * (1.0 - f) + tab[i1] * f

    @classmethod
    def from_legacy(cls, palette: dict) -> "GradientPalette":
        keys = ("dark", "body", "beat", "peak", "beat", "body")
        stops = [
            (i / len(keys), tuple(float(v) for v in np.asarray(palette[k]).ravel()[:3]))
            for i, k in enumerate(keys)
        ]
        return cls(stops, cyclic=True)


EMERALD = GradientPalette(
    [
        (0.00, (0, 18, 8)),
        (0.25, (0, 110, 45)),
        (0.50, (0, 220, 90)),
        (0.75, (90, 255, 170)),
    ],
    cyclic=True,
)


def kelvin_to_rgb(kelvin: float) -> tuple[int, int, int]:
    """Black-body colour of a lamp (Tanner Helland fit), input clamped to 1000-40000 K."""
    t = min(max(float(kelvin), 1000.0), 40000.0) / 100.0
    if t <= 66.0:
        r = 255.0
        g = 99.4708025861 * math.log(t) - 161.1195681661
    else:
        r = 329.698727446 * (t - 60.0) ** -0.1332047592
        g = 288.1221695283 * (t - 60.0) ** -0.0755148492
    if t >= 66.0:
        b = 255.0
    elif t <= 19.0:
        b = 0.0
    else:
        b = 138.5177312231 * math.log(t - 10.0) - 305.0447927307
    return tuple(int(round(min(max(c, 0.0), 255.0))) for c in (r, g, b))
