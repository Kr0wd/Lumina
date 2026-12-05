"""Ambient effects.

CUSTOM_EFFECTS: 65 slow-breathing, non-distracting illuminations for Custom Effects >
Ambient. Each computes a slow field and samples `self.palette.sample(pos)`; none reacts
to audio.

LEGACY_EFFECTS (solid, candle, ...) stay registered: the Colors tab drives `solid`, and
saved settings and track profiles may still name the others.
"""
from __future__ import annotations

import math
from typing import Callable

import numpy as np

from engine.color import (GradientPalette, fit_gamut, kelvin_to_rgb, oklab_to_srgb, oklch_to_srgb, srgb_to_oklab)
from engine.config import NUM_LEDS
from engine.effects import Effect, Scene, _out, _smoothstep, merge_effects
from engine.fx_physics import tail_profile
from engine.motion import noise1d

_X = np.arange(NUM_LEDS, dtype=np.float64)
_WRAP = 256.0


def _dt(scene: Scene) -> float:
    return min(max(float(scene.dt), 0.0), 1.0)


def _hex(h: str) -> np.ndarray:
    return np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], dtype=np.float64) / 255.0


def _n1(x: float, seed: int) -> float:
    return float(noise1d(np.array([x % _WRAP]), seed)[0])


class _Clock:
    """Effect-local time that integrates dt * speed (nothing assumes 1/40 s)."""

    def __init__(self):
        self.t = 0.0

    def advance(self, scene: Scene, wrap: float = 1.0e5) -> float:
        self.t = (self.t + _dt(scene) * float(np.clip(scene.speed, 0.0, 10.0))) % wrap
        return self.t


# --- Solid -------------------------------------------------------------------------

SOLID_GAMMA = 1.7      # the legacy solid curve: duty = (colour / 255) ** 1.7 (app.py output stage)


class Solid(Effect):
    """The saved colour on every LED, byte-for-byte what the legacy solid path sent.

    Output is encoded (duty) values, (c) ** 1.7, so the finisher neither re-gammas nor dithers it.
    """

    name = "solid"
    encoded = True

    def render(self, scene: Scene) -> np.ndarray:
        rgb = np.clip(np.nan_to_num(np.asarray(scene.solid_rgb, dtype=np.float64).reshape(3)), 0.0, 1.0)
        return _out(np.broadcast_to(rgb ** SOLID_GAMMA, (NUM_LEDS, 3)))


# --- Candle ------------------------------------------------------------------------

_CANDLE_POS = np.array([15.0, 44.0, 74.0, 103.0, 132.0])
_CANDLE_SIGMA = 20.0
_CANDLE_FALLOFF = np.exp(-(((_X[:, None] - _CANDLE_POS[None, :]) / _CANDLE_SIGMA) ** 2))
_CANDLE_W = _CANDLE_FALLOFF / _CANDLE_FALLOFF.sum(axis=1, keepdims=True)
_CANDLE_SPACE = 0.25 + 0.75 * _CANDLE_FALLOFF.max(axis=1)      # spatial falloff, never below 0.25


class Candle(Effect):
    """Five flame emitters with 1/f flicker (three noise octaves) and 2200-2700 K colour."""

    name = "candle"

    def __init__(self, min_k: float = 2200.0, max_k: float = 2700.0):
        self._clock = _Clock()
        self.min_k = min_k
        self.max_k = max_k

    def render(self, scene: Scene) -> np.ndarray:
        t = self._clock.advance(scene)
        inten = np.empty(5)
        col = np.empty((5, 3))
        for k in range(5):
            n = (_n1(0.8 * t, 31 + 3 * k) + 0.5 * _n1(2.1 * t, 32 + 3 * k)
                 + 0.25 * _n1(5.3 * t, 33 + 3 * k))
            level = float(np.clip(0.775 + 0.25 * n, 0.55, 1.0))
            inten[k] = level
            kelvin = self.min_k + (self.max_k - self.min_k) * (level - 0.55) / 0.45
            col[k] = np.array(kelvin_to_rgb(kelvin), dtype=np.float64) / 255.0
        mixed = _CANDLE_W @ (col * inten[:, None])
        return _out(mixed * _CANDLE_SPACE[:, None])


class WarmHearth(Candle):
    def __init__(self):
        super().__init__(min_k=1800.0, max_k=2200.0)


# --- Breathe (Deep Sleep 4-7-8) ----------------------------------------------------

_DEEP_RED = 0.55


class Breathe(Effect):
    """Deep red only (G and B stay exactly zero), 10 s breath by default."""

    name = "breathe"

    def __init__(self, period: float = 10.0):
        self._clock = _Clock()
        self.period = period

    def render(self, scene: Scene) -> np.ndarray:
        t = self._clock.advance(scene, self.period)
        if self.period == 10.0:
            b = 0.35 + 0.65 * (0.5 - 0.5 * math.cos(2.0 * math.pi * 0.1 * t))
        else:
            p = t % self.period
            if p < 4.0:
                b = 0.15 + 0.85 * (0.5 - 0.5 * math.cos(math.pi * p / 4.0))
            elif p < 11.0:
                b = 1.0
            else:
                b = 0.15 + 0.85 * (0.5 + 0.5 * math.cos(math.pi * (p - 11.0) / 8.0))

        out = np.zeros((NUM_LEDS, 3), dtype=np.float32)
        out[:, 0] = np.float32(_DEEP_RED * b)
        return out


class DeepSleep478(Breathe):
    def __init__(self):
        super().__init__(period=19.0)


# --- Sunset ------------------------------------------------------------------------

_SUNSET_LAB = np.stack([srgb_to_oklab(_hex(h)) for h in ("#FF5A1F", "#5B2A86", "#E8628C")])


class Sunset(Effect):
    """60 s cycle around ember, plum and rose, interpolated in Oklab, half a loop of spatial gradient."""

    name = "sunset"

    def __init__(self):
        self._clock = _Clock()

    def render(self, scene: Scene) -> np.ndarray:
        t = self._clock.advance(scene, 60.0)
        u = ((t / 60.0 + 0.5 * _X / NUM_LEDS) % 1.0) * 3.0
        i0 = np.floor(u).astype(np.intp) % 3
        f = (u - np.floor(u))[:, None]
        f = f * f * (3.0 - 2.0 * f)
        lab = _SUNSET_LAB[i0] * (1.0 - f) + _SUNSET_LAB[(i0 + 1) % 3] * f
        return _out(oklab_to_srgb(lab))


# --- Aurora ------------------------------------------------------------------------

_JADE_LAB = srgb_to_oklab(_hex("#00A86B"))
_VIOLET_LAB = srgb_to_oklab(_hex("#8F00FF"))


class Aurora(Effect):
    """Vertical curtains: three drifting noise layers, thresholded so 35 % of LEDs are dark."""

    name = "aurora"

    def __init__(self):
        self._clock = _Clock()

    def render(self, scene: Scene) -> np.ndarray:
        t = self._clock.advance(scene)
        n = (noise1d(_X / 14.0 + 0.11 * t, 51) + 0.7 * noise1d(_X / 6.0 - 0.23 * t, 52)
             + 0.45 * noise1d(_X / 25.0 + 0.05 * t, 53))
        thr = float(np.partition(n, int(NUM_LEDS * 0.35))[int(NUM_LEDS * 0.35)])
        curtain = _smoothstep(thr, thr + 0.5, n)
        s = np.clip(0.5 + 0.5 * noise1d(_X / 30.0 - 0.07 * t, 54) / 0.5, 0.0, 1.0)
        s = s * 0.8 + 0.2 * curtain
        lab = _JADE_LAB[None, :] * (1.0 - s[:, None]) + _VIOLET_LAB[None, :] * s[:, None]
        rgb = oklab_to_srgb(lab * (0.15 + 0.85 * curtain)[:, None])
        rgb = np.where((curtain > 0.0)[:, None], rgb, 0.0)
        return _out(rgb)


# --- Rainbow drift -----------------------------------------------------------------

class RainbowDrift(Effect):
    """OKLCh hue = x/148 * 360 + 6 deg/s * t at L 0.7, C 0.14."""

    name = "rainbow_drift"

    def __init__(self):
        self._clock = _Clock()

    def render(self, scene: Scene) -> np.ndarray:
        t = self._clock.advance(scene, 360.0 / 6.0)
        hue = (_X / NUM_LEDS * 360.0 + 6.0 * t) % 360.0
        lch = fit_gamut(np.stack([np.full(NUM_LEDS, 0.7), np.full(NUM_LEDS, 0.14),
                                  np.radians(hue)], axis=-1))
        return _out(oklch_to_srgb(lch[:, 0], lch[:, 1], lch[:, 2]))


# --- Ocean -------------------------------------------------------------------------

_OCEAN = GradientPalette([(0.0, tuple(_hex("#000080") * 255)),
                          (0.5, tuple(_hex("#0047AB") * 255)),
                          (1.0, tuple(_hex("#00B3B3") * 255))], cyclic=False)


class Ocean(Effect):
    """Abyssal swell at 0.05 Hz through navy, cobalt and marine."""

    name = "ocean"

    def __init__(self):
        self._clock = _Clock()

    def render(self, scene: Scene) -> np.ndarray:
        t = self._clock.advance(scene, 20.0)
        s = 0.5 + 0.5 * np.sin(2.0 * math.pi * (0.05 * t - _X / 70.0))
        s2 = 0.5 + 0.5 * np.sin(2.0 * math.pi * (0.083 * t * 0.6 + _X / 41.0) + 1.3)
        u = np.clip(0.75 * s + 0.25 * s2, 0.0, 1.0)
        rgb = _OCEAN.sample(u).astype(np.float64) * (0.7 + 0.3 * s)[:, None]
        rgb[:, 0] = np.minimum(rgb[:, 0], rgb[:, 2])
        return _out(np.minimum(rgb, 0.75))


# --- Cyberpunk ---------------------------------------------------------------------

_PINK_LAB = srgb_to_oklab(_hex("#FF1493"))
_CYAN_LAB = srgb_to_oklab(_hex("#00FFFF"))
_ZETA = 0.2
_W0 = 2.0 * math.pi * 0.25
_KICK_S = 8.0


class Cyberpunk(Effect):
    """Pink-cyan mix driven by a damped oscillator (zeta 0.2, 0.25 Hz) kicked every 8 s.

    `mix` (0-1, 0.5 at rest) is exposed for tests. The oscillator is advanced with the exact
    underdamped solution, so a long frame cannot destabilise it.
    """

    name = "cyberpunk"

    def __init__(self):
        self._clock = _Clock()
        self._x = 0.0
        self._v = 0.0
        self._next_kick = 0.0
        self.mix = 0.5

    def on_activate(self) -> None:
        self._next_kick = self._clock.t

    def render(self, scene: Scene) -> np.ndarray:
        dt = _dt(scene) * float(np.clip(scene.speed, 0.0, 10.0))
        t = self._clock.t + dt
        self._clock.t = t
        sigma = _ZETA * _W0
        wd = _W0 * math.sqrt(1.0 - _ZETA * _ZETA)
        a = self._x
        b = (self._v + sigma * self._x) / wd
        e = math.exp(-sigma * dt)
        c, s = math.cos(wd * dt), math.sin(wd * dt)
        x = e * (a * c + b * s)
        self._v = -sigma * x + e * wd * (b * c - a * s)
        self._x = x
        if t >= self._next_kick:
            self._v += _W0                               # impulse: peak displacement ~ 1
            self._next_kick = t + _KICK_S
        self.mix = float(np.clip(0.5 + 0.5 * self._x, 0.0, 1.0))
        m = np.clip(self.mix + 0.3 * (_X / (NUM_LEDS - 1) - 0.5), 0.0, 1.0)[:, None]
        lab = _PINK_LAB[None, :] * (1.0 - m) + _CYAN_LAB[None, :] * m
        return _out(oklab_to_srgb(lab))


# --- Party rainbow -----------------------------------------------------------------

_PARTY_STEP = 2.4          # degrees of hue per LED (limit 2.5)


class PartyRainbow(Effect):
    """A running spectrum, 12 LEDs/s, never steeper than 2.4 degrees of hue per LED."""

    name = "party_rainbow"

    def __init__(self):
        self._clock = _Clock()

    def render(self, scene: Scene) -> np.ndarray:
        t = self._clock.advance(scene, 3000.0)
        hue = ((_X - 12.0 * t) * _PARTY_STEP) % 360.0
        lch = fit_gamut(np.stack([np.full(NUM_LEDS, 0.75), np.full(NUM_LEDS, 0.15),
                                  np.radians(hue)], axis=-1))
        return _out(oklch_to_srgb(lch[:, 0], lch[:, 1], lch[:, 2]))


# --- Meteor rain -------------------------------------------------------------------

_METEOR_TAIL = 12.0
_METEOR_MAX = 16


class MeteorRain(Effect):
    """Meteors fall toward LED 0 at random 20-90 LEDs/s, 0.3-1.5 s apart, with 12-LED tails."""

    name = "meteor_rain"

    def __init__(self, seed: int = 17):
        self._rng = np.random.default_rng(seed)
        self._meteors: list[list] = []          # [head position, speed, colour]
        self._wait = 0.0
        self.spawned_speeds: list[float] = []

    def on_activate(self) -> None:
        self._meteors.clear()
        self._wait = 0.0

    def render(self, scene: Scene) -> np.ndarray:
        dt = _dt(scene)
        sp = float(np.clip(scene.speed, 0.0, 10.0))
        self._wait -= dt * sp
        if self._wait <= 0.0:
            speed = float(self._rng.uniform(20.0, 90.0))
            col = scene.palette.sample(np.array([self._rng.uniform(0.25, 0.9)]))[0].astype(np.float64)
            col /= max(float(col.max()), 1e-6)
            if len(self._meteors) >= _METEOR_MAX:
                self._meteors.pop(0)
            self._meteors.append([NUM_LEDS - 1.0, speed, col])
            self.spawned_speeds.append(speed)
            if len(self.spawned_speeds) > 1000:
                del self.spawned_speeds[:500]
            self._wait = float(self._rng.uniform(0.3, 1.5))
        out = np.zeros((NUM_LEDS, 3))
        keep = []
        for m in self._meteors:
            m[0] -= m[1] * sp * dt
            if m[0] + _METEOR_TAIL > 0.0:       # until the tail has left the strip
                keep.append(m)
                prof = tail_profile(_X - m[0], _METEOR_TAIL)
                out = np.maximum(out, prof[:, None] * m[2])
        self._meteors = keep
        return _out(out)


LEGACY_EFFECTS: dict[str, Callable[[], Effect]] = {
    "solid": Solid,
    "candle": Candle,
    "breathe": Breathe,
    "sunset": Sunset,
    "aurora": Aurora,
    "rainbow_drift": RainbowDrift,
    "ocean": Ocean,
    "cyberpunk": Cyberpunk,
    "party_rainbow": PartyRainbow,
    "meteor_rain": MeteorRain,
}


# === Custom Effects > Ambient: 25 palette-sampled atmospheres ==========================

# --- Shared palette-effect base (also used by fx_audio and fx_motion) ---------------


N = NUM_LEDS
X = np.arange(N, dtype=np.float64)
POS = X / (N - 1)                       # normalised LED index: full gradient across the strip
MID = (N - 1) / 2.0
_WRAP = 256.0


def fv(x) -> float:
    """Finite float in [0, 1]: a NaN feature counts as silence."""
    x = float(x)
    return min(max(x, 0.0), 1.0) if math.isfinite(x) else 0.0


def blob(centre, width) -> np.ndarray:
    """Gaussian bumps (one per centre) summed over the strip."""
    return weighted_blobs(np.atleast_1d(centre), width, 1.0)


def weighted_blobs(centre, width, weight) -> np.ndarray:
    c = np.asarray(centre, dtype=np.float64)
    if c.size == 0:
        return np.zeros(N)
    w = np.maximum(np.broadcast_to(np.asarray(width, dtype=np.float64), c.shape), 0.3)
    k = np.broadcast_to(np.asarray(weight, dtype=np.float64), c.shape)
    return (np.exp(-(((X[:, None] - c[None, :]) / w[None, :]) ** 2)) * k[None, :]).sum(axis=1)


def noise(x, seed: int) -> np.ndarray:
    return noise1d(np.mod(np.asarray(x, dtype=np.float64), _WRAP), seed)


_KNEE = 0.9


def tone(level, ceiling: float = 1.0, curve: float = 1.0):
    """Per-effect level calibration: `ceiling` is the level that should read as full strength and
    `curve` < 1 lifts the mid-tones. A soft shoulder above 0.9 replaces any hard clip, so highlight
    detail survives and the mapping stays strictly increasing. (1.0, 1.0) returns the level as is."""
    x = np.asarray(level, dtype=np.float64)
    if ceiling == 1.0 and curve == 1.0:
        return x
    x = np.maximum(x, 0.0) / ceiling
    if curve != 1.0:
        x = x ** curve
    return np.where(x <= _KNEE, x, _KNEE + (1.0 - _KNEE) * np.tanh((x - _KNEE) / (1.0 - _KNEE)))


_ISOLATE_MIN = 0.05        # gate strengths below this are 0: no invisible stragglers around a region
_ISOLATE_SOFT = 4          # LEDs over which a region's edge fades out beyond its reach


def isolate_gate(level, lo: float, hi: float, reach: int, soft: int = _ISOLATE_SOFT):
    """Region gate in [0, 1] per LED: 1 within `reach` LEDs of an active region, fading to 0 beyond it.

    A region is any LED whose level reaches `hi`. The gate follows the strongest nearby level through
    smoothstep(lo, hi) and is 0 below _ISOLATE_MIN, so a decaying region fades continuously to exactly
    0 (no pop) and faint isolated levels (tails, halos far from any region) get exactly 0.
    `soft` is the fade width beyond the reach (0 with reach 0 gates each LED on its own level).
    hi <= 0 turns the gate off (all ones)."""
    x = np.maximum(np.nan_to_num(np.asarray(level, dtype=np.float64)), 0.0)
    if hi <= 0.0:
        return np.ones_like(x)
    near = x.copy()
    for d in range(1, reach + soft + 1):
        w = 1.0 if d <= reach else 1.0 - (d - reach) / (soft + 1)
        near[d:] = np.maximum(near[d:], w * x[:-d])
        near[:-d] = np.maximum(near[:-d], w * x[d:])
    t = np.clip((near - lo) / (hi - lo), 0.0, 1.0)
    gate = t * t * (3.0 - 2.0 * t)
    return np.where(gate < _ISOLATE_MIN, 0.0, gate)     # the last wisps of a fade end at exactly 0


def isolate(level, lo: float, hi: float, reach: int):
    """`level` kept only where an active region is near (see isolate_gate), exactly 0 elsewhere."""
    x = np.nan_to_num(np.asarray(level, dtype=np.float64))
    return x if hi <= 0.0 else np.maximum(x, 0.0) * isolate_gate(x, lo, hi, reach)


class PaletteFx(Effect):
    """Base: integrates time, tracks beats, and maps (pos, level) through self.palette."""

    name = "palette_fx"
    seed = 1
    # Ambient baseline: every LED keeps this share of its own colour between events, so a real
    # strip never reads as dead. Sparse effects raise it.
    floor = 0.08
    # Output smoothing time constant in seconds (0 = off): calm effects glide between frames.
    smooth = 0.0
    # Calibration (see tone()): level that reads as full strength, and mid-tone curve.
    ceiling = 1.0
    curve = 1.0
    # Region isolation (see isolate()): (lo, hi, reach) for effects whose lit regions must sit in
    # exact darkness; such effects also set floor = 0, since a floor would re-light the dark.
    isolate = None

    def __init__(self):
        self.t = 0.0
        self.dt = 0.0
        self.palette = None
        self.rng = np.random.default_rng(self.seed)
        self._bc: int | None = None
        self.setup()

    def setup(self) -> None:
        """Per-effect state."""

    def on_activate(self) -> None:
        self._bc = None             # beats heard while inactive are history, not a burst

    def new_beats(self, f) -> int:
        bc = int(f.beat_count)
        if self._bc is None or bc < self._bc:
            self._bc = bc
            return 0
        n, self._bc = min(bc - self._bc, 2), bc
        return n

    def sample(self, pos) -> np.ndarray:
        return self.palette.sample(np.mod(pos, 1.0)).astype(np.float64)

    def shade(self, pos, level) -> np.ndarray:
        lv = np.clip(np.nan_to_num(np.broadcast_to(level, (N,))), 0.0, 1.0)
        lv = tone(lv, self.ceiling, self.curve)
        gate = isolate_gate(lv, *self.isolate) if self.isolate else 1.0     # from the level before the floor
        lv = (self.floor + (1.0 - self.floor) * lv) * gate
        return self.sample(np.broadcast_to(pos, (N,))) * lv[:, None]

    def render(self, scene: Scene) -> np.ndarray:
        self.palette = scene.palette
        raw = float(scene.dt) if math.isfinite(float(scene.dt)) else 0.0
        self.dt = min(max(raw, 0.0), 0.25) * float(np.clip(scene.speed, 0.0, 10.0))
        self.t = (self.t + self.dt) % 1.0e5
        self.advance(scene.features)
        frame = np.nan_to_num(self.step(scene.features))
        if self.smooth > 0.0:
            prev = getattr(self, "_shown", None)
            if prev is not None and prev.shape == frame.shape:
                frame = prev + (frame - prev) * (1.0 - math.exp(-raw / self.smooth))
            self._shown = frame
        return _out(frame)

    def advance(self, f) -> None:
        """Hook run before step, after dt is known."""

    def step(self, f) -> np.ndarray:
        raise NotImplementedError


class Swarm:
    """Fixed-capacity 1-D particles: position, velocity, age, lifetime and palette offset."""

    def __init__(self, cap: int):
        self.p = np.zeros(cap)
        self.v = np.zeros(cap)
        self.age = np.zeros(cap)
        self.life = np.zeros(cap)       # 0 = free slot
        self.hue = np.zeros(cap)

    def spawn(self, p, v, life, hue) -> None:
        free = np.flatnonzero(self.life <= 0.0)
        if free.size == 0:
            free = np.array([int(np.argmax(self.age / np.maximum(self.life, 1e-6)))])
        i = free[0]
        self.p[i], self.v[i], self.age[i], self.life[i], self.hue[i] = p, v, 0.0, life, hue

    def step(self, dt: float, gravity: float = 0.0, drag: float = 0.0, bounce: float | None = None):
        live = self.life > 0.0
        self.v[live] += gravity * dt
        self.v[live] *= math.exp(-drag * dt)
        self.p[live] += self.v[live] * dt
        self.age[live] += dt
        if bounce is not None:
            low = live & (self.p < 0.0)
            self.p[low] = -self.p[low]
            self.v[low] = -self.v[low] * bounce
        dead = live & ((self.age >= self.life) | (self.p < -4.0) | (self.p > N + 4.0))
        self.life[dead] = 0.0

    def alive(self):
        m = self.life > 0.0
        return m, 1.0 - self.age[m] / self.life[m]


# --- shared helpers for the field simulations (PDEs on the 148-cell strip, dx = 1 LED) ---------

def substeps(dt: float, h: float, cap: int = 12) -> tuple[int, float]:
    """Split dt into n steps no longer than h (the scheme's stability limit). A stalled frame
    (dt > cap * h) runs in slow motion instead of taking an unstable step."""
    if not dt > 0.0:
        return 0, 0.0
    n = min(max(1, math.ceil(dt / h)), cap)
    return n, min(dt / n, h)


def lap_p(u: np.ndarray) -> np.ndarray:
    """Periodic 1-D Laplacian."""
    return np.roll(u, 1) + np.roll(u, -1) - 2.0 * u


def lap_n(u: np.ndarray) -> np.ndarray:
    """1-D Laplacian with zero-flux (reflecting) ends."""
    out = np.empty_like(u)
    out[1:-1] = u[:-2] + u[2:] - 2.0 * u[1:-1]
    out[0] = u[1] - u[0]
    out[-1] = u[-2] - u[-1]
    return out


def fhn_step(u: np.ndarray, v: np.ndarray, h: float, a: float, eps: float, gamma: float) -> None:
    """One Euler step, in place, of the FitzHugh-Nagumo excitable medium
    u_t = u_xx + u (1 - u)(u - a) - v,  v_t = eps (u - gamma v)."""
    du = lap_n(u) + u * (1.0 - u) * (u - a) - v
    v += h * eps * (u - gamma * v)
    u += h * du
    np.clip(u, -0.5, 1.5, out=u)



_XA = X


def _breath(t: float, period: float, lo: float = 0.55) -> float:
    """Smooth raised-cosine breath between lo and 1."""
    return lo + (1.0 - lo) * (0.5 - 0.5 * math.cos(2.0 * math.pi * t / period))


class CircadianEmbers(PaletteFx):
    """Embers glowing at the warm end of the palette, flaring on 40 s cycles."""
    name = "am_circadian_embers"

    def step(self, f):
        u = noise(_XA / 9.0 + 0.05 * self.t, 21) + 0.5 * noise(_XA / 4.0 - 0.08 * self.t, 22)
        heat = np.clip(0.45 + 0.9 * u, 0, 1) * _breath(self.t, 40.0, 0.7)
        return self.shade(0.05 + 0.35 * heat, 0.1 + 0.6 * heat)


class AuroraVeil(PaletteFx):
    """Slow curtains: noise folds drifting at under a LED per second."""
    name = "am_aurora_veil"

    def step(self, f):
        a = noise(_XA / 28.0 + 0.03 * self.t, 23)
        b = noise(_XA / 11.0 - 0.05 * self.t + 30, 24)
        lv = np.clip(0.4 + 0.8 * a + 0.4 * b, 0.05, 0.85)
        return self.shade(POS * 0.6 + 0.4 * a + 0.2, lv)


class DeepSea(PaletteFx):
    """Abyssal gradient with slow pressure swells moving upward."""
    name = "am_deep_sea"

    def step(self, f):
        swell = 0.5 + 0.5 * np.sin(2 * np.pi * (POS * 1.5 - self.t / 20.0))
        return self.shade(0.1 + 0.4 * POS + 0.1 * swell, 0.15 + 0.35 * swell * (1 - 0.5 * POS))


class TungstenGlow(PaletteFx):
    """A filament glow: steady gradient with a barely-there thermal shimmer."""
    name = "am_tungsten_glow"

    def step(self, f):
        sh = 0.04 * noise(_XA / 30.0 + 0.2 * self.t, 25)
        return self.shade(0.15 + 0.3 * POS, 0.55 + sh)


class Candlelight(PaletteFx):
    """Three soft flames at fixed spots with gentle multi-octave flicker."""
    name = "am_candlelight"

    def step(self, f):
        k = 0.8 + 0.12 * noise(0.7 * self.t + 11.0 * np.arange(3), 26)
        lv = weighted_blobs(np.array([0.2, 0.5, 0.8]) * N, 18.0, k) * 0.7
        return self.shade(0.1 + 0.25 * lv, np.clip(lv, 0.05, 0.8))


class MoonlitTide(PaletteFx):
    """Long shallow waves washing in, moonlight catching their crests."""
    name = "am_moonlit_tide"

    def step(self, f):
        w = 0.5 + 0.5 * np.sin(2 * np.pi * (_XA / 70.0 - self.t / 14.0))
        return self.shade(0.55 + 0.3 * w, 0.12 + 0.45 * w ** 2)


class SlowBreath(PaletteFx):
    """The whole gradient breathing at six breaths a minute."""
    name = "am_slow_breath"

    def step(self, f):
        return self.shade(POS, 0.15 + 0.5 * _breath(self.t, 10.0, 0.0))


class NebulaHaze(PaletteFx):
    """Gas clouds: three noise octaves, the colour drifting through the palette."""
    name = "am_nebula_haze"

    def step(self, f):
        u = (noise(_XA / 40.0 + 0.02 * self.t, 27) + 0.5 * noise(_XA / 15.0 - 0.03 * self.t, 28)
             + 0.25 * noise(_XA / 6.0 + 0.04 * self.t, 29))
        return self.shade(POS + 0.5 * u + self.t / 300.0, np.clip(0.35 + 0.6 * u, 0.06, 0.75))


class DawnHorizon(PaletteFx):
    """A horizon brightening and fading on a two-minute cycle, light rising from one end."""
    name = "am_dawn_horizon"

    def step(self, f):
        sun = _breath(self.t, 120.0, 0.2)
        return self.shade(POS * 0.7 + 0.3 * (1 - sun), np.clip(sun * (1.2 - POS), 0.05, 0.8))


class FogBank(PaletteFx):
    """Low-contrast rolling fog over the gradient."""
    name = "am_fog_bank"

    def step(self, f):
        u = noise(_XA / 35.0 - 0.04 * self.t, 30)
        return self.shade(POS + 0.1 * u, 0.3 + 0.15 * u)


class Starfield(PaletteFx):
    """Dim sky with stars fading in and out over seconds."""
    name = "am_starfield"

    def setup(self):
        self.ph = self.rng.uniform(0, 2 * np.pi, N)
        self.rate = self.rng.uniform(0.15, 0.5, N)
        self.star = self.rng.random(N) < 0.18

    def step(self, f):
        tw = np.where(self.star, np.clip(np.sin(self.ph + self.rate * self.t), 0, 1) ** 3, 0.0)
        return self.shade(POS, 0.05 + 0.6 * tw)


class LagoonCaustics(PaletteFx):
    """Caustic light: two slow waves whose product focuses into bright seams."""
    name = "am_lagoon_caustics"

    def step(self, f):
        a = np.sin(2 * np.pi * (_XA / 23.0 + self.t / 13.0))
        b = np.sin(2 * np.pi * (_XA / 31.0 - self.t / 17.0))
        c = (0.5 + 0.5 * a * b) ** 4
        return self.shade(0.45 + 0.3 * POS, 0.15 + 0.5 * c)


class HearthCoals(PaletteFx):
    """A bed of coals: slowly pulsing heat cells that never flicker fast."""
    name = "am_hearth_coals"

    def step(self, f):
        u = noise(_XA / 5.0 + 0.1 * self.t, 31) + 0.6 * noise(_XA / 13.0 - 0.05 * self.t, 32)
        heat = np.clip(0.4 + u, 0, 1)
        return self.shade(0.05 + 0.25 * heat, 0.08 + 0.55 * heat ** 2)


class ForestCanopy(PaletteFx):
    """Dappled light through leaves swaying in a light breeze."""
    name = "am_forest_canopy"

    def step(self, f):
        sway = 3.0 * math.sin(self.t / 4.0)
        u = noise((_XA + sway) / 7.0, 33)
        return self.shade(0.3 + 0.4 * POS, np.clip(0.2 + 0.9 * u, 0.06, 0.7))


class GlacierDrift(PaletteFx):
    """Ice gradient creeping a LED every few seconds."""
    name = "am_glacier_drift"

    def step(self, f):
        return self.shade(POS + self.t / 600.0, 0.35 + 0.1 * noise(_XA / 20.0 + 0.03 * self.t, 34))


class TwilightFade(PaletteFx):
    """The palette slides from one end to the other over a long dusk and back."""
    name = "am_twilight_fade"

    def step(self, f):
        s = _breath(self.t, 180.0, 0.0)
        return self.shade(POS * 0.5 + 0.5 * s, 0.25 + 0.25 * (1 - s))


class CloudShadows(PaletteFx):
    """Cloud shadows sliding over a lit gradient."""
    name = "am_cloud_shadows"

    def step(self, f):
        u = np.clip(noise(_XA / 25.0 - 0.15 * self.t, 35) * 2.0 + 0.5, 0, 1)
        return self.shade(POS, 0.55 - 0.4 * u)


class LanternRow(PaletteFx):
    """Pools of light at fixed lanterns, each breathing on its own period."""
    name = "am_lantern_row"

    def step(self, f):
        c = np.linspace(8, N - 8, 6)
        k = 0.5 + 0.3 * np.sin(self.t / np.array([5.1, 6.3, 7.7, 5.9, 6.8, 7.2]) * 2 * np.pi)
        return self.shade(POS, np.clip(weighted_blobs(c, 7.0, k), 0.05, 0.8))


class RainWindow(PaletteFx):
    """Slow drips sliding down glass, leaving faint trails."""
    name = "am_rain_window"

    def setup(self):
        self.trail = np.zeros(N)
        self.p = self.rng.uniform(0, N, 4)
        self.v = self.rng.uniform(1.0, 4.0, 4)

    def step(self, f):
        self.p -= self.v * self.dt
        self.p[self.p < -3] = N + 3.0
        self.trail = np.maximum(self.trail * math.exp(-0.4 * self.dt), weighted_blobs(self.p, 1.5, 0.6))
        return self.shade(POS, 0.12 + self.trail)


class SilkGradient(PaletteFx):
    """The palette laid end to end, drifting almost imperceptibly."""
    name = "am_silk_gradient"

    def step(self, f):
        return self.shade(POS + 0.05 * math.sin(self.t / 30.0), 0.5)


class Bioluminescence(PaletteFx):
    """Dark water with organisms glowing up slowly and fading."""
    name = "am_bioluminescence"

    def setup(self):
        self.g = np.zeros(N)

    def step(self, f):
        if self.rng.random() < 1.0 - math.exp(-0.8 * self.dt):
            self.g += 0.7 * blob(self.rng.uniform(0, N), 4.0)
        self.g = np.clip(self.g * math.exp(-0.5 * self.dt), 0, 0.8)
        return self.shade(0.4 + 0.3 * POS + 0.2 * self.g, 0.06 + self.g)


class DesertHeat(PaletteFx):
    """Heat haze: the gradient shimmering with a slow refractive wobble."""
    name = "am_desert_heat"

    def step(self, f):
        wob = 0.03 * noise(_XA / 6.0 + 0.3 * self.t, 36)
        return self.shade(POS + wob, 0.45 + 2.0 * wob)


class TempleIncense(PaletteFx):
    """Smoke wisps rising and dispersing."""
    name = "am_temple_incense"

    def step(self, f):
        rise = _XA / 12.0 - 0.12 * self.t
        u = np.clip(noise(rise, 37) * 2.0 + 0.3 * noise(rise * 2.3, 38), 0, 1) * (1.0 - 0.6 * POS)
        return self.shade(0.6 + 0.3 * u, 0.08 + 0.55 * u)


class OceanFloor(PaletteFx):
    """Light filtering down to the sea floor: deep base with swaying light shafts."""
    name = "am_ocean_floor"

    def step(self, f):
        c = np.array([30.0, 74.0, 118.0]) + 6.0 * np.sin(self.t / np.array([6.0, 7.5, 9.0]))
        return self.shade(0.3 + 0.3 * POS, np.clip(0.12 + weighted_blobs(c, 5.0, 0.35), 0, 0.7))


class StillPool(PaletteFx):
    """A still pool: the gradient with a ring spreading every so often."""
    name = "am_still_pool"

    def setup(self):
        self.c = MID
        self.r = 0.0

    def step(self, f):
        self.r += 6.0 * self.dt
        if self.r > 70.0:
            self.r, self.c = 0.0, float(self.rng.uniform(30, N - 30))
        ring = np.exp(-((np.abs(_XA - self.c) - self.r) / 3.0) ** 2) * (1 - self.r / 70.0) * 0.25
        return self.shade(POS + 0.05 * ring, 0.35 + ring)


# --- 26-35 natural and astrophysical field simulations ------------------------------------------

class FhnReef(PaletteFx):
    """Bioluminescent reef as a FitzHugh-Nagumo excitable medium: sparse spontaneous firings and
    two slow pacemakers send glowing pulses that annihilate where they meet; the recovery
    variable leaves a cooler afterglow behind each pulse."""
    name = "am_fhn_reef"
    RATE = 14.0         # model time units per second

    def setup(self):
        self.u, self.v = np.zeros(N), np.zeros(N)
        self.site = np.array([28.0, N - 40.0])
        self.period = np.array([7.0, 9.5])
        self.due = np.array([1.0, 4.0])

    def step(self, f):
        if self.rng.random() < 0.35 * self.dt:
            c = int(self.rng.integers(4, N - 4))
            self.u[c - 2:c + 3] = 1.0
        self.due -= self.dt
        for i in np.flatnonzero(self.due <= 0.0):
            c = int(self.site[i])
            self.u[c - 2:c + 3] = 1.0
            self.due[i] = self.period[i] * self.rng.uniform(0.8, 1.2)
        n, h = substeps(self.dt * self.RATE, 0.4, 12)
        for _ in range(n):
            fhn_step(self.u, self.v, h, 0.12, 0.008, 0.5)
        u, v = np.clip(self.u, 0, 1), np.clip(self.v, 0, 1)
        drift = 0.08 * noise(X / 30.0 + 0.02 * self.t, 61)
        return self.shade(0.55 + 0.3 * u - 0.25 * v + drift, 0.05 + 0.75 * u + 0.3 * v)


class RayleighBenard(PaletteFx):
    """Rayleigh-Benard convection through the Swift-Hohenberg equation
    u_t = r u - (1 + d_xx / q0^2)^2 u - u^3 (semi-implicit spectral): rolls half a wavelength wide,
    hot rising plumes and cold sinking ones. r, the reduced Rayleigh number, drifts, so cells merge,
    split and re-order, and a weak mean wind advects the pattern."""
    name = "am_rayleigh_benard"
    RATE = 3.0

    def setup(self):
        self.k = 2.0 * np.pi * np.fft.fftfreq(N)
        q0 = 2.0 * np.pi / 16.0
        self.lin = (1.0 - (self.k / q0) ** 2) ** 2
        self.u = 0.1 * self.rng.standard_normal(N)

    def step(self, f):
        t = self.t
        r = 0.25 + 0.2 * math.sin(2 * math.pi * t / 70.0) + 0.1 * math.sin(2 * math.pi * t / 23.0)
        wind = 0.8 * math.sin(2 * math.pi * t / 90.0)            # LEDs per second
        n, h = substeps(self.dt * self.RATE, 0.5, 8)
        if n:
            shift = np.exp(-1j * self.k * wind * self.dt / n)
            for _ in range(n):
                nl = np.fft.fft(-self.u ** 3 + 0.02 * self.rng.standard_normal(N))
                uh = (np.fft.fft(self.u) + h * nl) / (1.0 + h * (self.lin - r))
                self.u = np.fft.ifft(uh * shift).real
        u = self.u
        return self.shade(0.5 + 0.42 * np.tanh(1.5 * u), 0.12 + 0.75 * np.clip(np.abs(u) / 0.8, 0, 1) ** 0.8)


class LensingCaustics(PaletteFx):
    """Gravitational lensing caustics: 1200 rays from a uniform background are bent by three
    drifting lenses (softened deflection theta_E^2 / b) and a field of fast microlenses. Where the
    ray map folds, ray density spikes into bright caustics. Colour is the source position each ray
    left from, so the palette folds over itself at every caustic."""
    name = "am_lensing_caustics"
    R = 1200

    def setup(self):
        self.s = np.linspace(-0.25 * N, 1.25 * N, self.R)
        rng = self.rng
        self.lx = np.concatenate((rng.uniform(0, N, 3), rng.uniform(0, N, 10)))
        self.te2 = np.concatenate((rng.uniform(5, 9, 3) ** 2, rng.uniform(0.6, 1.5, 10) ** 2))
        self.lv = np.concatenate((rng.uniform(-1.2, 1.2, 3), rng.uniform(-3.0, 3.0, 10)))
        self.core2 = np.concatenate((np.full(3, 2.0), np.full(10, 0.3)))
        self.ker = np.array([1.0, 2.0, 3.0, 2.0, 1.0]) / 9.0

    def step(self, f):
        lo, span = -0.2 * N, 1.4 * N
        self.lx = lo + np.mod(self.lx + self.lv * self.dt - lo, span)
        b = self.s[:, None] - self.lx[None, :]
        y = self.s - (self.te2 * b / (b * b + self.core2)).sum(1)
        idx = np.rint(y).astype(np.int64)
        ok = (idx >= 0) & (idx < N)
        cnt = np.convolve(np.bincount(idx[ok], minlength=N).astype(np.float64), self.ker, "same")
        src = np.convolve(np.bincount(idx[ok], weights=self.s[ok] / N, minlength=N), self.ker, "same")
        d = cnt / (self.R / (1.5 * N))
        pos = np.where(cnt > 1e-9, src / np.maximum(cnt, 1e-9), POS)
        return self.shade(pos, 0.05 + 0.85 * (1.0 - np.exp(-0.35 * d * d)))


class ReconnectionAurora(PaletteFx):
    """Auroral substorm on a tearing current sheet: magnetic islands (plasmoids) nucleate, are
    pulled together and coalesce, conserving flux area (w = sqrt(w1^2 + w2^2)); every merger is a
    reconnection burst. X-points between islands glow with their closing speed, and big islands
    are ejected along the sheet."""
    name = "am_reconnection_aurora"
    CAP = 10

    def setup(self):
        self.x = self.rng.uniform(15, N - 15, 4)
        self.w = self.rng.uniform(1.2, 2.5, 4)
        self.v = np.zeros(4)
        self.fx, self.fa = np.zeros(0), np.zeros(0)

    def step(self, f):
        dt = self.dt
        if self.x.size < self.CAP and self.rng.random() < 0.6 * dt:
            self.x = np.append(self.x, self.rng.uniform(10, N - 10))
            self.w = np.append(self.w, 1.2)
            self.v = np.append(self.v, 0.0)
        o = np.argsort(self.x)
        self.x, self.w, self.v = self.x[o], self.w[o], self.v[o]
        acc = np.zeros(self.x.size)
        if self.x.size >= 2:
            pull = 120.0 * self.w[:-1] * self.w[1:] / (np.diff(self.x) + 4.0) ** 2
            acc[:-1] += pull
            acc[1:] -= pull
        acc = acc / self.w ** 2 + 0.6 * np.sign(self.x - MID) * np.clip(self.w - 3.5, 0, None)
        self.v = (self.v + acc * dt) * math.exp(-0.8 * dt) + self.rng.normal(0, 1.0, self.x.size) * math.sqrt(dt)
        self.x = self.x + self.v * dt
        i = 0
        while i < self.x.size - 1:      # coalescence of touching islands (at most CAP of them)
            if self.x[i + 1] - self.x[i] < 0.5 * (self.w[i] + self.w[i + 1]):
                m1, m2 = self.w[i] ** 2, self.w[i + 1] ** 2
                xm = (self.x[i] * m1 + self.x[i + 1] * m2) / (m1 + m2)
                self.fx = np.append(self.fx, xm)[-8:]
                self.fa = np.append(self.fa, min(0.9, 0.35 * min(self.w[i], self.w[i + 1])))[-8:]
                self.x[i], self.w[i] = xm, math.sqrt(m1 + m2)
                self.v[i] = (self.v[i] * m1 + self.v[i + 1] * m2) / (m1 + m2)
                self.x, self.w, self.v = (np.delete(a, i + 1) for a in (self.x, self.w, self.v))
            else:
                i += 1
        keep = (self.x > -8) & (self.x < N + 8)
        self.x, self.w, self.v = self.x[keep], self.w[keep], self.v[keep]
        self.fa = self.fa * math.exp(-dt / 0.5)
        sheet = 0.06 + 0.05 * noise(X / 9.0 + 0.1 * self.t, 51)
        ring = np.clip(weighted_blobs(self.x, self.w, 0.35) - weighted_blobs(self.x, 0.45 * self.w, 0.2), 0, None)
        if self.x.size >= 2:
            closing = np.clip(self.v[:-1] - self.v[1:], 0, None)
            xp = weighted_blobs(0.5 * (self.x[:-1] + self.x[1:]), 1.2, np.clip(0.12 + 0.08 * closing, 0, 0.8))
        else:
            xp = np.zeros(N)
        fl = weighted_blobs(self.fx, 2.0, self.fa)
        tot = sheet + ring + xp + fl
        pos = (0.55 * sheet + 0.35 * ring + 0.75 * xp + 0.92 * fl) / tot
        return self.shade(pos, tot)


class CahnHilliard(PaletteFx):
    """Spinodal decomposition by the Cahn-Hilliard equation c_t = d_xx(c^3 - T c - kappa c_xx)
    (stabilised semi-implicit spectral, mass conserved): a mixed fluid demixes into domains that
    coarsen, then the temperature T swings back and dissolves them, on an 80 s cycle."""
    name = "am_cahn_hilliard"
    RATE = 3.0
    KAPPA = 1.8
    S = 2.0             # linear stabiliser for the explicit cubic term

    def setup(self):
        self.k2 = (2.0 * np.pi * np.fft.fftfreq(N)) ** 2
        self.c = 0.05 * self.rng.standard_normal(N)

    def step(self, f):
        T = 0.35 + 0.8 * math.sin(2 * math.pi * self.t / 80.0)
        n, h = substeps(self.dt * self.RATE, 0.2, 8)
        for _ in range(n):
            ch = np.fft.fft(self.c)
            rhs = (1.0 + h * self.S * self.k2) * ch - h * self.k2 * np.fft.fft(self.c ** 3 - (T + self.S) * self.c)
            self.c = np.fft.ifft(rhs / (1.0 + h * self.S * self.k2 + h * self.KAPPA * self.k2 ** 2)).real
            jitter = 0.01 * math.sqrt(h) * self.rng.standard_normal(N)
            self.c += jitter - jitter.mean()            # thermal noise that conserves mass
        np.clip(self.c, -1.5, 1.5, out=self.c)
        c = self.c
        edge = np.exp(-(c / 0.25) ** 2) * min(max(T, 0.0), 1.0)
        return self.shade(0.5 + 0.42 * np.tanh(1.3 * c), 0.15 + 0.5 * np.clip(np.abs(c), 0, 1) + 0.35 * edge)


class LorenzLattice(PaletteFx):
    """148 Lorenz convection cells (sigma 10, rho 28, beta 8/3), one per LED, coupled to their
    neighbours through x. The coupling drifts: strong, and the strip sweeps the butterfly in
    sync; weak, and sensitive dependence shatters it into independent wing-flipping domains."""
    name = "am_lorenz_lattice"
    RATE = 0.45

    def setup(self):
        self.s = np.stack((1.0 + 1e-3 * X, np.ones(N), np.full(N, 20.0)))

    @staticmethod
    def _deriv(s, d):
        x, y, z = s
        return np.stack((10.0 * (y - x) + d * lap_n(x), x * (28.0 - z) - y, x * y - (8.0 / 3.0) * z))

    def step(self, f):
        d = 2.0 + 1.9 * math.sin(2 * math.pi * self.t / 100.0)
        n, h = substeps(self.dt * self.RATE, 0.01, 10)
        for _ in range(n):              # Heun (RK2)
            k1 = self._deriv(self.s, d)
            k2 = self._deriv(self.s + h * k1, d)
            self.s += 0.5 * h * (k1 + k2)
        self.s[0] += 1e-6 * self.rng.standard_normal(N)
        x, _, z = self.s
        return self.shade(0.5 + 0.022 * x, 0.08 + 0.7 * np.clip((z - 5.0) / 40.0, 0, 1))


def _airy(x: np.ndarray) -> np.ndarray:
    """Airy Ai(x): Maclaurin series on (-6, 3), asymptotic forms outside."""
    x = np.asarray(x, dtype=np.float64)
    out = np.empty_like(x)
    mid = (x > -6.0) & (x < 3.0)
    xm = x[mid]
    x3 = xm ** 3
    f, g = np.ones_like(xm), xm.copy()
    tf, tg = np.ones_like(xm), xm.copy()
    for k in range(60):
        tf = tf * x3 / ((3 * k + 2) * (3 * k + 3))
        tg = tg * x3 / ((3 * k + 3) * (3 * k + 4))
        f += tf
        g += tg
    out[mid] = 0.355028053887817 * f - 0.258819403792807 * g
    lo = x <= -6.0
    z = -x[lo]
    out[lo] = z ** -0.25 / math.sqrt(math.pi) * np.sin(2.0 / 3.0 * z ** 1.5 + math.pi / 4.0)
    hi = x >= 3.0
    out[hi] = np.exp(-2.0 / 3.0 * x[hi] ** 1.5) / (2.0 * math.sqrt(math.pi) * x[hi] ** 0.25)
    return out


_AIRY_Z = np.linspace(-8.0, 40.0, 4000)          # tabulates Ai^2(-z)
_AIRY_I = _airy(-_AIRY_Z) ** 2


class SupernumeraryRainbow(PaletteFx):
    """Airy theory of the rainbow: intensity Ai^2(-z), z = (theta_r - theta) / theta_s with
    theta_s ~ (lambda / d)^(2/3). Three palette 'wavelengths' bend at slightly different angles,
    so the bow is dispersed and fringed by supernumerary bows inside it, Alexander's dark band
    lies outside, and a dimmer reversed secondary bow sits beyond. Droplet size and sun height
    drift, so the fringes breathe."""
    name = "am_supernumerary_rainbow"
    BANDS = ((0.85, 0.85), (1.0, 0.5), (1.15, 0.15))     # (relative wavelength, palette position)

    def step(self, f):
        t = self.t
        d = 1.0 + 0.45 * math.sin(2 * math.pi * t / 75.0) + 0.2 * math.sin(2 * math.pi * t / 31.0)
        bow = 92.0 + 10.0 * math.sin(2 * math.pi * t / 120.0)
        out = np.zeros((N, 3))
        for lam, p in self.BANDS:
            ts = 4.0 * (lam / d) ** (2.0 / 3.0)
            col = self.sample(np.array([p]))[0]
            br = bow + 6.0 * (lam - 1.0)
            i1 = np.interp((br - X) / ts, _AIRY_Z, _AIRY_I)
            i2 = np.interp((X - (br + 34.0 - 9.0 * (lam - 1.0))) / (1.3 * ts), _AIRY_Z, _AIRY_I)
            out += col[None, :] * (2.2 * i1 + 0.9 * i2)[:, None]
        sky = 0.05 + 0.07 * np.clip((bow - X) / 40.0, 0, 1)
        return out + self.sample(POS * 0.3 + 0.35) * sky[:, None]


class OceanSpectrum(PaletteFx):
    """A wind sea drawn from the Pierson-Moskowitz spectrum S(w) ~ w^-5 exp(-1.25 (wp/w)^4): 24
    deep-water components with w = sqrt(g k) and random phases, so the surface never repeats. The
    peak frequency follows a slowly changing wind, and crests steeper than the breaking limit foam."""
    name = "am_ocean_spectrum"
    M = 24
    G = 10.0

    def setup(self):
        self.k = np.geomspace(2 * np.pi / 110.0, 2 * np.pi / 5.0, self.M)
        self.w = np.sqrt(self.G * self.k)
        self.dw = np.gradient(self.w)
        self.ph = self.rng.uniform(0, 2 * np.pi, self.M)
        self.sgn = np.where(self.rng.random(self.M) < 0.8, 1.0, -1.0)
        self.foam = np.zeros(N)

    def step(self, f):
        wp = 1.1 + 0.35 * math.sin(2 * math.pi * self.t / 140.0)
        s = self.w ** -5 * np.exp(-1.25 * (wp / self.w) ** 4)
        a = np.sqrt(2.0 * s * self.dw)
        a /= math.sqrt(float((a * a).sum()) / 2.0)          # unit rms elevation
        self.ph = (self.ph + self.w * self.dt) % (2 * np.pi)
        arg = np.outer(X, self.sgn * self.k) - self.ph
        eta = np.cos(arg) @ a
        slope = np.sin(arg) @ (-a * self.k * self.sgn)
        srms = math.sqrt(float(((a * self.k) ** 2).sum()) / 2.0)
        brk = np.clip((np.abs(slope) - 2.2 * srms) / srms, 0, 1)
        self.foam = np.maximum(self.foam * math.exp(-self.dt / 1.2), brk)
        e = np.clip(0.5 + 0.25 * eta, 0, 1)
        return self.shade(0.15 + 0.45 * e + 0.35 * self.foam, 0.08 + 0.55 * e ** 1.6 + 0.4 * self.foam)


class IsingDomains(PaletteFx):
    """A 1-D Ising chain under Glauber (heat-bath) dynamics on a checkerboard. The temperature
    drifts: cold, and domains grow and coarsen as their walls random-walk and annihilate; warm,
    and they dissolve into flicker. A faint drifting field favours one phase at a time."""
    name = "am_ising_domains"
    SWEEPS = 12.0       # Monte Carlo sweeps per second

    def setup(self):
        self.s = self.rng.choice([-1.0, 1.0], N)
        self.m, self.wall = np.zeros(N), np.zeros(N)
        self.acc = 0.0
        self.sub = (np.arange(0, N, 2), np.arange(1, N, 2))

    def step(self, f):
        temp = 0.9 + 0.7 * math.sin(2 * math.pi * self.t / 90.0)
        field = 0.15 * math.sin(2 * math.pi * self.t / 53.0)
        self.acc += self.dt * self.SWEEPS
        sweeps = int(self.acc)
        self.acc -= sweeps
        s = self.s
        for _ in range(min(sweeps, 6)):
            for idx in self.sub:
                hl = s[idx - 1] + s[(idx + 1) % N] + field
                up = self.rng.random(idx.size) < 1.0 / (1.0 + np.exp(-2.0 * hl / temp))
                s[idx] = np.where(up, 1.0, -1.0)
        a = 1.0 - math.exp(-self.dt / 0.35)
        self.m += (s - self.m) * a
        self.wall += ((s != np.roll(s, -1)).astype(np.float64) - self.wall) * a
        return self.shade(0.5 + 0.4 * self.m, 0.12 + 0.45 * np.abs(self.m) + 0.4 * self.wall)


class GrayScottPulses(PaletteFx):
    """Gray-Scott reaction-diffusion (u + 2v -> 3v, feed F, kill k; Du = 0.5, Dv = 0.05): in 1-D
    the v pulses self-replicate, splitting until they fill the strip. The kill rate drifts up so
    the colony thins out and dies back, then down so it splits again; a dead strip is reseeded."""
    name = "am_gray_scott_pulses"
    RATE = 200.0
    F = 0.02

    def setup(self):
        self.u, self.v = np.ones(N), np.zeros(N)
        self._seed()

    def _seed(self):
        c = int(self.rng.integers(20, N - 20))
        self.v[c - 3:c + 3] = 0.6
        self.u[c - 3:c + 3] = 0.3

    def step(self, f):
        k = 0.06 + 0.008 * math.sin(2 * math.pi * self.t / 90.0)
        n, h = substeps(self.dt * self.RATE, 0.5, 16)
        u, v = self.u, self.v
        for _ in range(n):
            uvv = u * v * v
            u += h * (0.5 * lap_p(u) - uvv + self.F * (1.0 - u))
            v += h * (0.05 * lap_p(v) + uvv - (self.F + k) * v)
        if v.max() < 0.12:
            self._seed()
        lv = np.clip(v / 0.5, 0, 1)
        return self.shade(0.25 + 0.6 * lv + 0.15 * (1.0 - u), 0.06 + 0.8 * lv + 0.1 * (1.0 - u))


# --- 36-55 cosmology, biophysics and statistical mechanics, at contemplative pace ---------

def _sig(x):
    return 0.5 * (1.0 + np.tanh(0.5 * x))


def _wrap_n(d):
    """Signed shortest distance on the periodic strip."""
    return (d + N / 2.0) % N - N / 2.0


class CmbAnisotropy(PaletteFx):
    """Cosmic Glow: a soft mottled glow drifting by like the afterglow of the early universe.

    Under the hood: A slow pan across the cosmic microwave background: a Gaussian random field
    whose power spectrum carries the acoustic peaks (cos^2 k r_s) under Silk damping, drifting
    past at a third of an LED per second.
    """
    name = "am_cmb_anisotropy"
    seed = 77

    def setup(self):
        k = np.linspace(0.04, 1.2, 64)
        power = (1.0 + 2.5 * np.cos(k * 14.0) ** 2) * np.exp(-(k / 0.6) ** 2) / (k + 0.1)
        amp = np.sqrt(power) * self.rng.rayleigh(1.0, 64)
        self.k = k
        self.amp = amp / math.sqrt((amp ** 2).sum() / 2.0)
        self.ph = self.rng.uniform(0, 2 * np.pi, 64)
        self.drift = 0.02 * np.sqrt(k)                    # each mode evolves at its own rate

    def step(self, f):
        arg = np.outer(X + 0.35 * self.t, self.k) + self.ph + self.drift * self.t
        field = np.cos(arg) @ self.amp
        return self.shade(0.5 + 0.35 * np.tanh(field), 0.32 + 0.22 * np.tanh(field))


class DysonSwarm(PaletteFx):
    """Eclipse Transits: a bright star dims as tiny orbiting shapes pass in front of it.

    Under the hood: A star seen edge-on through a Dyson swarm: collectors on Keplerian orbits (w
    ~ r^-3/2) dim the stellar disc as they transit it and glow faintly with re-radiated waste
    heat elsewhere.
    """
    name = "am_dyson_swarm"
    seed = 78
    COUNT = 40
    DISC = np.exp(-((X - MID) / 8.0) ** 2)

    def setup(self):
        self.r = self.rng.uniform(14.0, 70.0, self.COUNT)
        self.ph = self.rng.uniform(0, 2 * np.pi, self.COUNT)
        self.w = 0.3 * (14.0 / self.r) ** 1.5

    def step(self, f):
        self.ph += self.w * self.dt
        x = MID + self.r * np.cos(self.ph)
        front = np.sin(self.ph) > 0.0
        on_disc = np.abs(x - MID) < 9.0
        occ = weighted_blobs(x[front & on_disc], 0.9, 0.9)
        seen = front | ~on_disc                            # behind the star: hidden
        heat = weighted_blobs(x[seen], 0.8, 0.16)
        star = self.DISC * (1.0 - 0.8 * np.clip(occ, 0, 1))
        return self.shade(0.15 + 0.6 * self.DISC, np.clip(0.03 + 0.85 * star + heat, 0, 1))


class HawkingRadiation(PaletteFx):
    """Starlight Horizon: sparks drift out from a dark core that slowly shrinks and flares away.

    Under the hood: Pairs pop out of the vacuum at a black hole's horizon: one partner falls in,
    reddening and fading as sqrt(1 - rs/r), the other escapes; the hole evaporates (T ~ 1/M), so
    pairs come faster until it vanishes in a soft flare and a new one gathers.
    """
    name = "am_hawking_radiation"
    seed = 79
    floor = 0.12

    def setup(self):
        self.mass = 1.0
        self.s = Swarm(60)
        self.acc = 0.0
        self.flare = 0.0

    def step(self, f):
        self.mass -= self.dt * 0.004 / self.mass ** 2      # dM/dt ~ -1/M^2
        if self.mass < 0.18:
            self.mass, self.flare = 1.0, 0.6
        self.flare *= math.exp(-1.2 * self.dt)
        rs = 6.0 + 10.0 * self.mass
        temp = 1.0 / self.mass
        self.acc += self.dt * 1.2 * temp
        while self.acc >= 1.0:
            self.acc -= 1.0
            side = 1.0 if self.rng.random() < 0.5 else -1.0
            r0 = rs + 1.5
            self.s.spawn(MID + side * r0, side * (6.0 + 6.0 * temp * self.rng.random()), 9.0, 0.65)
            self.s.spawn(MID + side * r0, -side * 4.0, 1.5, 0.1)
        self.s.step(self.dt)
        r = np.abs(self.s.p - MID)
        self.s.life[(self.s.life > 0) & (r < rs)] = 0.0    # swallowed at the horizon
        m, k = self.s.alive()
        red = np.sqrt(np.clip(1.0 - rs / np.maximum(r[m], 1e-6), 0, 1))
        lv = weighted_blobs(self.s.p[m], 2.2, 0.75 * k * red)
        lv = lv + 0.22 * blob([MID - rs, MID + rs], 2.5) + self.flare * blob(MID, 8.0)
        hue = 0.15 + 0.5 * np.clip((np.abs(X - MID) - rs) / 40.0, 0, 1)
        return self.shade(hue, np.clip(0.02 + lv, 0, 1))


class PenroseQuasicrystal(PaletteFx):
    """Kaleidoscope Shimmer: patterns that shift and rearrange forever without repeating.

    Under the hood: A 1-D cut through a Penrose quasicrystal: the fivefold density sum_j cos(q_j
    . r) sampled along a line whose offset drifts, so local motifs flip (phasons) and the
    pattern never repeats.
    """
    name = "am_penrose_quasicrystal"
    seed = 80
    ANG = 2.0 * np.pi * np.arange(5) / 5.0
    Q = 2.0 * np.pi / 9.0

    def step(self, f):
        a = 0.1 * math.sin(0.01 * self.t)
        xs = X - MID
        px, py = xs * math.cos(a), xs * math.sin(a) + 0.4 * self.t
        rho = np.cos(self.Q * (np.outer(px, np.cos(self.ANG)) + np.outer(py, np.sin(self.ANG)))).sum(1)
        return self.shade(0.5 + 0.1 * rho, 0.06 + 0.75 * np.clip((rho + 1.0) / 5.5, 0, 1) ** 1.6)


class AutomatonRelax(PaletteFx):
    """Woven Tapestry: threads of light weave intricate patterns that slowly unfold.

    Under the hood: Wolfram's rule 110 (the Turing-complete elementary automaton) advancing one
    generation every 0.7 s, each cell easing toward its new state so gliders and their
    collisions flow instead of flickering; a rare thermal bit-flip keeps it from settling.
    """
    name = "am_elementary_automaton"
    seed = 81
    RULE = 110

    def setup(self):
        self.s = self.rng.random(N) < 0.5
        self.disp = self.s.astype(np.float64)
        self.acc = 0.0

    def step(self, f):
        self.acc += self.dt
        if self.acc >= 0.7:
            self.acc = min(self.acc - 0.7, 0.7)
            idx = (4 * np.roll(self.s, 1).astype(np.int64) + 2 * self.s.astype(np.int64)
                   + np.roll(self.s, -1).astype(np.int64))
            self.s = ((self.RULE >> idx) & 1).astype(bool) ^ (self.rng.random(N) < 0.004)
        self.disp += (self.s - self.disp) * min(1.0, self.dt * 2.2)
        return self.shade(0.2 + 0.5 * self.disp + 0.2 * POS, 0.05 + 0.6 * self.disp)


class BrownianRatchet(PaletteFx):
    """Candlelight Drift: gentle specks of light jiggle and creep slowly along the strip.

    Under the hood: A flashing ratchet: overdamped Brownian particles in an asymmetric sawtooth
    potential that switches on and off; diffusion while it is off and sliding to the nearest
    well while it is on rectify thermal noise into a slow net drift, though no force ever points
    that way.
    """
    name = "am_brownian_ratchet"
    seed = 82
    P, L, ASYM, V0, D = 40, N / 8.0, 0.2, 40.0, 3.0

    def setup(self):
        self.x = self.rng.uniform(0, N, self.P)
        self.clock = 0.0

    def step(self, f):
        self.clock = (self.clock + self.dt) % 2.8
        on = self.clock < 1.6
        n, h = substeps(self.dt, 0.02)
        for _ in range(n):
            u = (self.x % self.L) / self.L
            force = np.where(u < self.ASYM, -self.V0 / (self.ASYM * self.L), self.V0 / ((1 - self.ASYM) * self.L))
            self.x = np.mod(self.x + h * force * on + math.sqrt(2 * self.D * h) * self.rng.standard_normal(self.P), N)
        u = (X % self.L) / self.L
        pot = np.where(u < self.ASYM, u / self.ASYM, (1.0 - u) / (1.0 - self.ASYM))
        self.glow = getattr(self, "glow", 0.0)
        self.glow += ((1.0 if on else 0.0) - self.glow) * min(1.0, self.dt * 4.0)   # potential fades
        lv = weighted_blobs(self.x, 0.9, 0.7) + 0.08 * pot * self.glow
        return self.shade(0.3 + 0.4 * pot, np.clip(0.03 + lv, 0, 1))


class MycelialTransport(PaletteFx):
    """Forest Roots: soft pulses of light flow back and forth through a living root.

    Under the hood: Nutrient shuttling through a fungal hypha: peristaltic contraction waves
    (the shuttle streaming of slime moulds) pump cytoplasm back and forth, food patches release
    nutrient and growing tips draw it in, so glowing pulses ride the tube and slosh as the
    streaming reverses.
    """
    name = "am_mycelial_transport"
    seed = 83

    def setup(self):
        self.c = np.zeros(N)
        self.src = self.rng.uniform(15, N - 15, 3)
        self.move = 0.0

    def step(self, f):
        self.move += self.dt
        if self.move > 60.0:
            self.move = 0.0
            self.src[int(self.rng.integers(3))] = self.rng.uniform(15, N - 15)
        wave = np.sin(2.0 * np.pi * (X / 30.0 - self.t / 6.0))
        u = 8.0 * math.sin(2.0 * np.pi * self.t / 80.0) * (0.6 + 0.4 * wave)
        uf = 0.5 * (u[:-1] + u[1:])
        feed = 0.6 * blob(self.src, 3.0)
        n, h = substeps(self.dt, 0.05)
        for _ in range(n):
            j = np.zeros(N + 1)
            j[1:-1] = np.maximum(uf, 0) * self.c[:-1] + np.minimum(uf, 0) * self.c[1:]
            self.c += h * (-(j[1:] - j[:-1]) + 1.5 * lap_n(self.c) + feed - 0.05 * self.c)
            self.c[:3] *= math.exp(-2.0 * h)
            self.c[-3:] *= math.exp(-2.0 * h)
        nut = np.clip(self.c / 1.5, 0, 1)
        return self.shade(0.25 + 0.5 * nut + 0.1 * wave,
                          np.clip(0.05 + 0.2 * (0.75 + 0.25 * wave) + 0.7 * nut, 0, 1))


class MagnetarQuake(PaletteFx):
    """Supernova Afterglow: a distant burst of light that lingers and fades with a slow shimmer.

    Under the hood: A magnetar's crust under slowly winding magnetic stress: when a patch fails,
    a starquake flares and its afterglow fades as a power law t^-1.2 while torsional-mode
    oscillations (QPOs) shimmer through the tail, then the stress rebuilds.
    """
    name = "am_magnetar_quake"
    seed = 84

    def setup(self):
        self.stress = self.rng.uniform(0.0, 0.85, N)
        self.tq = 99.0
        self.loc = MID
        self.peak = 0.0

    def step(self, f):
        load = 0.7 + 0.6 * noise(X / 20.0 + 0.01 * self.t, 85)
        self.stress += self.dt * 0.012 * np.clip(load, 0.2, 1.5)
        self.tq += self.dt
        if self.stress.max() > 1.0 and self.tq > 6.0:
            i = int(np.argmax(self.stress))
            self.loc, self.tq, self.peak = float(i), 0.0, 0.55 + 0.3 * float(self.rng.random())
            self.stress = np.maximum(self.stress - 0.8 * np.exp(-((X - i) / 18.0) ** 2), 0.0)
        glow = self.peak * (1.0 + self.tq / 0.6) ** -1.2 * min(1.0, self.tq / 0.4)
        qpo = 1.0 + 0.15 * math.sin(2.0 * np.pi * 1.3 * self.tq) * math.exp(-self.tq / 8.0)
        spread = 6.0 + 4.0 * math.sqrt(self.tq)
        burst = glow * qpo * np.exp(-((X - self.loc) / spread) ** 2)
        return self.shade(0.15 + 0.3 * self.stress + 0.5 * np.clip(burst, 0, 1),
                          np.clip(0.05 + 0.12 * self.stress + burst, 0, 1))


class Nucleosynthesis(PaletteFx):
    """Genesis Dawn: bands of color shift and settle as a newborn world cools.

    Under the hood: Big Bang nucleosynthesis replayed slowly: the neutron-proton ratio freezes
    out near 0.8 MeV and decays, deuterium waits out its bottleneck until ~0.07 MeV, then nearly
    every neutron locks into helium-4 (Y ~ 0.25); the strip shows the mass fractions as bands of
    the palette.
    """
    name = "am_nucleosynthesis"
    seed = 86
    CYCLE = 120.0
    HUES = np.array([0.1, 0.35, 0.6, 0.85])        # p, n, D, He-4

    def step(self, f):
        ph = (self.t % self.CYCLE) / self.CYCLE
        temp = 3.0 / (1.0 + 60.0 * ph)                     # MeV
        secs = 1.0 / temp ** 2
        xn_f = 1.0 / (1.0 + math.exp(1.293 / 0.8))
        xn = 1.0 / (1.0 + math.exp(1.293 / temp)) if temp > 0.8 else xn_f * math.exp(-(secs - 1.56) / 880.0)
        lock = float(np.clip((0.09 - temp) / 0.03, 0, 1))
        lock = lock * lock * (3.0 - 2.0 * lock)
        deut = 0.02 * math.exp(-((temp - 0.08) / 0.02) ** 2)
        frac = np.array([0.0, xn * (1.0 - lock), deut, 2.0 * xn * lock])
        frac[0] = max(1.0 - frac[1:].sum(), 0.0)
        w = np.sqrt(frac)
        edges = np.concatenate(([0.0], np.cumsum(w / w.sum()))) * N
        band = _sig((X[:, None] - edges[None, :-1]) / 1.5) - _sig((X[:, None] - edges[None, 1:]) / 1.5)
        pos = band @ self.HUES / np.maximum(band.sum(1), 1e-6)
        fade = min(1.0, ph / 0.04, (1.0 - ph) / 0.04)
        return self.shade(pos, (0.25 + 0.45 * min(temp / 3.0, 1.0) ** 0.3) * (0.3 + 0.7 * fade))


class LangevinBath(PaletteFx):
    """Warm Hearth: warmth glows in from both ends and flickers softly through the middle.

    Under the hood: A chain of coupled oscillators touching two heat baths (Langevin noise and
    friction on the end sites, hot at one and cold at the other, swapping slowly): phonons carry
    the heat across and the strip glows with each site's local energy.
    """
    name = "am_langevin_bath"
    seed = 87
    GAM = np.where((X < 10) | (X > N - 11), 0.8, 0.01)

    def setup(self):
        self.u = np.zeros(N)
        self.v = np.zeros(N)

    def step(self, f):
        hot = 0.5 + 0.45 * math.sin(2.0 * np.pi * self.t / 90.0)
        temp = np.where(X < 10, 0.1 + 1.6 * hot, np.where(X > N - 11, 0.1 + 1.6 * (1.0 - hot), 0.0))
        n, h = substeps(self.dt * 6.0, 0.05, cap=12)
        for _ in range(n):
            kick = np.sqrt(2.0 * self.GAM * temp / h) * self.rng.standard_normal(N)
            self.v += h * (lap_n(self.u) - self.GAM * self.v + kick)
            self.u += h * self.v
        e = 0.5 * self.v ** 2 + 0.25 * np.gradient(self.u) ** 2
        es = np.convolve(e, np.ones(5) / 5.0, mode="same")
        return self.shade(0.5 + 0.4 * np.tanh(self.u), 0.05 + 0.85 * np.clip(es / 1.2, 0, 1))


class TopologicalEdge(PaletteFx):
    """Twilight Bookends: light gathers at both ends of the strip, then melts into the middle.

    Under the hood: An SSH chain whose hopping ratio v/w slowly crosses 1: in the topological
    phase two zero-energy states hug the ends on one sublattice with |psi|^2 ~ (v/w)^2n, they
    spread into the bulk at the transition and vanish in the trivial phase, while the gapped
    bulk only shimmers.
    """
    name = "am_topological_edge"
    seed = 88
    floor = 0.12
    CELL = X / 2.0
    PAR = (np.arange(N) % 2).astype(np.float64)

    def setup(self):
        self.kb = self.rng.uniform(0.2, 2.8, 8)
        self.ph = self.rng.uniform(0, 2 * np.pi, 8)

    def step(self, f):
        ratio = 1.0 - 0.6 * math.sin(2.0 * np.pi * self.t / 70.0)   # starts topological
        amp = float(np.clip((1.0 - ratio) * 4.0, 0, 1))
        if ratio < 1.0:
            left = ratio ** (2.0 * self.CELL) * (0.35 + 0.65 * (1.0 - self.PAR))
        else:
            left = np.zeros(N)
        edge = amp * np.maximum(left, left[::-1])
        omega = np.sqrt(1.0 + ratio ** 2 + 2.0 * ratio * np.cos(self.kb))
        bulk = 0.1 + 0.18 * np.sin(np.outer(X, self.kb) + self.ph + 0.3 * omega * self.t).mean(1)
        return self.shade(0.3 + 0.5 * edge + 0.1 * self.PAR, np.clip(bulk + 0.85 * edge, 0, 1))


class Biophotons(PaletteFx):
    """Deep Sea Bioluminescence: tiny sparks drift up from glowing clusters in the dark.

    Under the hood: Ultra-weak photon emission from living cells: single photons arrive as a
    sparse Poisson rain whose rate follows each cell's slow metabolic rhythm, and after rare
    excitations the delayed luminescence decays hyperbolically, 1/(1 + t/tau).
    """
    name = "am_biophotons"
    seed = 89
    floor = 0.12
    CELLS = 7

    def setup(self):
        self.s = Swarm(64)
        self.cc = np.linspace(10, N - 10, self.CELLS) + self.rng.uniform(-4, 4, self.CELLS)
        self.cph = self.rng.uniform(0, 2 * np.pi, self.CELLS)
        self.texc = 99.0
        self.exc = 0

    def step(self, f):
        rate = 0.4 * (1.0 + 0.8 * np.sin(2.0 * np.pi * self.t / 37.0 + self.cph))
        self.texc += self.dt
        if self.rng.random() < self.dt / 45.0:
            self.texc, self.exc = 0.0, int(self.rng.integers(self.CELLS))
        rate[self.exc] += 6.0 / (1.0 + self.texc / 2.0)
        for c, k in enumerate(self.rng.poisson(rate * self.dt)):
            for _ in range(min(int(k), 4)):
                self.s.spawn(self.cc[c] + 5.0 * self.rng.standard_normal(), 0.0, 0.5, 0.2 + 0.08 * c)
        self.s.step(self.dt)
        m, k = self.s.alive()
        lv = weighted_blobs(self.s.p[m], 2.0, 0.7 * k ** 1.5) + 0.12 * weighted_blobs(self.cc, 9.0, rate / 2.0)
        return self.shade(0.2 + 0.6 * POS, np.clip(0.02 + lv, 0, 1))


class OortCloud(PaletteFx):
    """Comet Dust: comets drift in from the edges, flare with long tails and glide back out.

    Under the hood: Comets idle in the far Oort cloud at both ends until a passing star nudges
    one onto a plunging orbit: it falls sunward on Kepler's law (r'' = -GM/r^2 + L^2/r^3),
    sprouts a tail as sublimation (~1/r^2) switches on near perihelion, swings round and climbs
    back out.
    """
    name = "am_oort_cloud"
    seed = 90
    C, GM = 16, 6600.0

    def setup(self):
        self.side = np.where(np.arange(self.C) % 2 == 0, 1.0, -1.0)
        self.r = self.rng.uniform(64.0, 72.0, self.C)
        self.vr = np.zeros(self.C)
        self.l2 = np.zeros(self.C)
        self.falling = np.zeros(self.C, dtype=bool)
        self.next = 3.0

    def step(self, f):
        self.next -= self.dt
        idle = np.flatnonzero(~self.falling)
        if self.next <= 0.0 and idle.size:
            i = int(self.rng.choice(idle))
            self.falling[i] = True
            self.l2[i] = 2.0 * self.GM * self.rng.uniform(4.0, 9.0)       # perihelion q ~ L^2 / 2GM
            self.next = float(self.rng.uniform(7.0, 14.0))
        n, h = substeps(self.dt, 0.005, cap=12)
        fall = self.falling
        for _ in range(n):
            rr = np.maximum(self.r[fall], 2.0)
            self.vr[fall] += h * (-self.GM / rr ** 2 + self.l2[fall] / rr ** 3)
            self.r[fall] += h * self.vr[fall]
        done = fall & (self.r > 72.0) & (self.vr > 0)
        self.falling[done], self.vr[done], self.r[done] = False, 0.0, 70.0
        head = MID + self.side * self.r
        act = np.clip(400.0 / np.maximum(self.r, 1.0) ** 2, 0, 1) * self.falling
        d = (X[:, None] - head[None, :]) * self.side[None, :]
        tail = np.where(d > 0, np.exp(-np.maximum(d, 0) / (2.0 + 14.0 * act[None, :])), 0.0) * act[None, :]
        heads = np.exp(-d ** 2) * np.where(self.falling, 0.8, 0.15)[None, :]
        lv = (tail * 0.6 + heads).sum(1) + 0.5 * blob(MID, 2.5)
        return self.shade(0.2 + 0.6 * np.abs(X - MID) / MID, np.clip(0.02 + lv, 0, 1))


class SecondSound(PaletteFx):
    """Thermal Waves: slow warm waves roll from one end with faint quick ripples alongside.

    Under the hood: Superfluid helium's two-fluid waves: a heater pulse at one end launches a
    slow temperature wave (second sound) and a fast faint pressure wave (first sound); as the
    bath warms toward the lambda point the second-sound speed sinks toward zero and its waves
    fade.
    """
    name = "am_second_sound"
    seed = 91
    RATE = 40.0

    def setup(self):
        self.temp, self.temp_t = np.zeros(N), np.zeros(N)
        self.pres, self.pres_t = np.zeros(N), np.zeros(N)
        self.next = 0.0

    def step(self, f):
        warm = 0.5 + 0.5 * math.sin(2.0 * np.pi * self.t / 90.0)          # T / T_lambda ~ 0.3..0.98
        c2 = 0.18 * math.sqrt(max(1.0 - (0.3 + 0.68 * warm) ** 2, 0.0)) + 0.02
        self.next -= self.dt
        if self.next <= 0.0:
            self.temp += 0.9 * blob(0.0, 3.0)
            self.pres += 0.4 * blob(0.0, 2.0)
            self.next = 6.0
        n, h = substeps(self.dt * self.RATE, 0.5, cap=12)
        damp = 0.004 + 0.03 * warm
        for _ in range(n):
            self.temp_t += h * (c2 ** 2 * lap_n(self.temp) - damp * self.temp_t)
            self.temp += h * self.temp_t
            self.pres_t += h * (0.8 * lap_n(self.pres) - 0.01 * self.pres_t)
            self.pres += h * self.pres_t
        lv = 0.05 + 0.75 * np.clip(np.abs(self.temp), 0, 1) + 0.15 * np.clip(np.abs(self.pres), 0, 1)
        return self.shade(0.25 + 0.5 * np.clip(self.temp, 0, 1) + 0.2 * warm, np.clip(lv, 0, 1))


class ChiralNematic(PaletteFx):
    """Iridescent Silk: shimmering bands of color slide and shift like silk catching the light.

    Under the hood: A cholesteric liquid crystal under crossed polarisers: the director twists
    with a pitch set by a slowly wandering temperature field, so selective Bragg reflection
    (lambda = n p) shifts the colour while twist bands brighten as sin^2(2 theta) between the
    polarisers.
    """
    name = "am_chiral_nematic"
    seed = 92

    def step(self, f):
        temp = np.clip(0.5 + 0.6 * noise(X / 40.0 + 0.01 * self.t, 93), 0, 1)
        pitch = 10.0 + 14.0 * temp
        theta = np.cumsum(2.0 * np.pi / pitch) + 0.15 * self.t
        return self.shade(0.15 + 0.7 * (pitch - 10.0) / 14.0, 0.08 + 0.6 * np.sin(2.0 * theta) ** 2)


class SpinGlass(PaletteFx):
    """Stained Glass: patches of color settle into place, with bright seams where they clash.

    Under the hood: A frustrated spin glass: Ising spins with random-sign nearest and
    next-nearest couplings, so many triangles cannot satisfy all three bonds; slow heat-bath
    dynamics near freezing leave glassy domains that rarely rearrange, with unsatisfied bonds
    glowing.
    """
    name = "am_spin_glass"
    seed = 94

    def setup(self):
        self.j1 = self.rng.choice([-1.0, 1.0], N - 1)
        self.j2 = 0.7 * self.rng.choice([-1.0, 1.0], N - 2)
        self.s = self.rng.choice([-1.0, 1.0], N)
        self.mag = self.s.copy()
        self.fr = np.zeros(N)
        self.acc = 0.0

    def _field(self):
        h = np.zeros(N)
        h[:-1] += self.j1 * self.s[1:]
        h[1:] += self.j1 * self.s[:-1]
        h[:-2] += self.j2 * self.s[2:]
        h[2:] += self.j2 * self.s[:-2]
        return h

    def step(self, f):
        temp = 0.55 + 0.35 * math.sin(2.0 * np.pi * self.t / 120.0)
        self.acc += self.dt * 4.0
        sweeps = min(int(self.acc), 3)
        self.acc -= sweeps
        for _ in range(sweeps):
            for c in range(3):                      # sites three apart share no bond (open chain)
                idx = np.arange(c, N, 3)
                p_up = 1.0 / (1.0 + np.exp(-2.0 * self._field()[idx] / temp))
                self.s[idx] = np.where(self.rng.random(idx.size) < p_up, 1.0, -1.0)
        bad = np.zeros(N)
        b1 = (self.j1 * self.s[:-1] * self.s[1:] < 0).astype(np.float64)
        bad[:-1] += b1
        bad[1:] += b1
        self.mag += (self.s - self.mag) * min(1.0, self.dt * 0.8)
        self.fr += (np.clip(bad / 2.0, 0, 1) - self.fr) * min(1.0, self.dt * 0.8)
        return self.shade(0.5 + 0.4 * self.mag, 0.06 + 0.45 * (self.mag + 1.0) / 2.0 + 0.35 * self.fr)


class EntropyFluctuation(PaletteFx):
    """Breathing Mist: a calm mist that now and then gathers into a pattern and lets it go.

    Under the hood: Thermal equilibrium under the fluctuation theorem: a gas density jitters
    around uniform, and very rarely (odds ~ exp(-dS)) the noise conspires into an ordered
    structure that then dissolves back by diffusion as entropy climbs again.
    """
    name = "am_entropy_fluctuation"
    seed = 95

    def setup(self):
        self.rho = 1.0 + 0.05 * self.rng.standard_normal(N)
        self.wait = float(self.rng.exponential(25.0))
        self.form = 0.0
        self.motif = np.ones(N)

    def step(self, f):
        self.wait -= self.dt
        if self.wait <= 0.0 and self.form <= 0.0:
            c, w = self.rng.uniform(30, N - 30), self.rng.uniform(14, 26)
            env = np.exp(-((X - c) / w) ** 2)
            self.motif = 1.0 + 0.9 * env * (np.cos(2 * np.pi * (X - c) / 9.0) + 0.5 * np.cos(2 * np.pi * (X - c) / 4.5))
            self.form, self.wait = 5.0, float(self.rng.exponential(40.0))
        if self.form > 0.0:
            self.form -= self.dt
            self.rho += (self.motif - self.rho) * min(1.0, self.dt * 0.6)
        n, h = substeps(self.dt, 0.1)
        for _ in range(n):
            self.rho += h * (0.8 * lap_p(self.rho) + 0.05 * (1.0 - self.rho)) \
                + math.sqrt(h) * 0.03 * self.rng.standard_normal(N)
        return self.shade(0.5 + 0.4 * np.tanh(self.rho - 1.0),
                          0.06 + 0.7 * np.clip((self.rho - 0.6) / 1.2, 0, 1))


class DissipativeStructure(PaletteFx):
    """Zebra Dunes: stripes slowly rise out of a smooth glow and fade back again.

    Under the hood: Prigogine's Brusselator, u' = A - (B+1)u + u^2 v + Du u'', v' = B u - u^2 v
    + Dv v'': the driving B slowly climbs past the Turing threshold (1 + A sqrt(Du/Dv))^2, so
    ordered chemical patterns emerge far from equilibrium and melt away again as it falls back.
    """
    name = "am_dissipative_structure"
    seed = 96
    A, DU, DV = 2.0, 1.0, 8.0

    def setup(self):
        self.u = self.A + 0.05 * self.rng.standard_normal(N)
        self.v = 1.4 + 0.05 * self.rng.standard_normal(N)

    def step(self, f):
        b = 2.4 + 1.2 * (0.5 - 0.5 * math.cos(2.0 * np.pi * self.t / 150.0))
        n, h = substeps(self.dt * 4.0, 0.05, cap=12)
        for _ in range(n):
            u, v = self.u, self.v
            uuv = u * u * v
            self.u = np.clip(u + h * (self.A - (b + 1.0) * u + uuv + self.DU * lap_p(u))
                             + 0.01 * math.sqrt(h) * self.rng.standard_normal(N), 0.0, 10.0)
            self.v = np.clip(v + h * (b * u - uuv + self.DV * lap_p(v)), 0.0, 10.0)
        lv = np.clip((self.u - 0.8) / 3.2, 0, 1)
        return self.shade(0.2 + 0.6 * lv, 0.05 + 0.85 * lv)


class PulsarGlitch(PaletteFx):
    """Lighthouse Beacon: a steady beacon pulses gently, drifting and jolting now and then.

    Under the hood: A pulsar folded at its rotation period: the narrow main pulse and fainter
    interpulse sit at their rotation phases on the strip, timing noise and spin-down drift them,
    and a rare glitch (a sudden spin-up as superfluid vortices unpin) jolts them before relaxing
    back.
    """
    name = "am_pulsar_glitch"
    seed = 97
    floor = 0.12

    def setup(self):
        self.phase = 0.3
        self.glitch = 0.0
        self.rot = 0.0

    def step(self, f):
        if self.rng.random() < self.dt / 70.0:
            self.glitch = 0.05
        self.glitch *= math.exp(-self.dt / 6.0)
        nu = 0.012 * math.sin(2.0 * np.pi * self.t / 160.0) - 0.004
        self.phase = (self.phase + (nu + self.glitch) * self.dt) % 1.0
        self.rot += self.dt * 0.8
        beat = 0.7 + 0.3 * (0.5 + 0.5 * math.cos(2.0 * np.pi * self.rot))
        main = np.exp(-(_wrap_n(X - self.phase * N) / 4.5) ** 2)
        inter = np.exp(-(_wrap_n(X - (self.phase + 0.5) * N) / 6.5) ** 2)
        glow = 4.0 * self.glitch
        return self.shade(0.3 + 0.4 * main + 0.2 * glow,
                          np.clip(0.04 + 0.85 * beat * (main + 0.35 * inter) + glow, 0, 1))


class IonizationFront(PaletteFx):
    """Nebula Bloom: a glowing bubble swells around a new star and fades when it dies.

    Under the hood: An HII region around a newborn star: the ionization front races out to the
    Stromgren radius as R_S (1 - exp(-t/t_rec))^(1/3), then the hot gas pushes it slowly on as
    (1 + 7 c_s t / 4 R_S)^(4/7); when the star dies the nebula recombines and fades.
    """
    name = "am_ionization_front"
    seed = 98
    LIFE, FADE = 70.0, 12.0

    def setup(self):
        self.age = 0.0
        self.c = MID
        self.rs = 30.0

    def step(self, f):
        self.age += self.dt
        if self.age > self.LIFE + self.FADE:
            self.age, self.c, self.rs = 0.0, float(self.rng.uniform(35, N - 35)), float(self.rng.uniform(22, 38))
        t = min(self.age, self.LIFE)
        r = (self.rs * (1.0 - math.exp(-t / 4.0)) ** (1.0 / 3.0)
             * (1.0 + 7.0 * 0.6 * max(t - 8.0, 0.0) / (4.0 * self.rs)) ** (4.0 / 7.0))
        d = np.abs(X - self.c)
        ion = _sig(-(d - r) / 0.6)
        front = np.exp(-((d - r) / 1.4) ** 2)
        dust = 0.5 + 0.5 * noise(X / 7.0 + 0.02 * self.t, 99)
        dim = 1.0 if self.age < self.LIFE else math.exp(-(self.age - self.LIFE) / 4.0)
        star = blob(self.c, 1.2) * (1.0 if self.age < self.LIFE else 0.0)
        lv = 0.04 + dim * (0.45 * ion * (0.7 + 0.3 * dust) + 0.35 * front) + 0.6 * star + 0.05 * (1.0 - ion) * dust
        return self.shade(0.15 + 0.5 * ion + 0.25 * front, np.clip(lv, 0, 1))


# --- 56-65 artist's set -----------------------------------------------------------------

def _pulse(t: float) -> float:
    """Soft flash: 0.3 s rise, 1.2 s fall (never a strobe)."""
    if t < 0.0:
        return 0.0
    return min(t / 0.3, 1.0) * math.exp(-max(t - 0.3, 0.0) / 1.2)


class LilyPond(PaletteFx):
    """Lily Pond: moonlight shimmers on still water between dark lily pads, and now and then a koi
    touches the surface, sending soft rings drifting outward.

    Under the hood: slowly drifting pads darken a noise-lit water layer; expanding damped rings
    start at random points every 5 to 10 s."""
    name = "am_lily_pond"
    seed = 145

    def setup(self):
        self.pads = self.rng.uniform(8, N - 8, 6)
        self.pw = self.rng.uniform(3, 6, 6)
        self.pph = self.rng.uniform(0, 2 * np.pi, 6)
        self.rc = np.zeros(0)
        self.ra = np.zeros(0)
        self.next = 2.0

    def step(self, f):
        self.next -= self.dt
        if self.next <= 0.0:
            self.rc = np.append(self.rc, self.rng.uniform(10, N - 10))[-4:]
            self.ra = np.append(self.ra, 0.0)[-4:]
            self.next = float(self.rng.uniform(5, 10))
        self.ra += self.dt
        keep = self.ra < 8.0
        self.rc, self.ra = self.rc[keep], self.ra[keep]
        d = np.abs(X[:, None] - self.rc[None, :])
        ring = (np.exp(-((d - 9.0 * self.ra[None, :]) / 2.0) ** 2) * np.exp(-self.ra / 3.0)[None, :]).sum(1)
        glint = np.clip(noise(X / 2.0 + 0.6 * self.t, 146) - 0.4, 0, 1) * 1.5 * (0.5 + 0.5 * np.sin(0.2 * self.t + X / 20.0))
        water = 0.22 + 0.06 * noise(X / 25.0 + 0.05 * self.t, 147)
        pads = np.clip(weighted_blobs(self.pads + 1.5 * np.sin(0.1 * self.t + self.pph), self.pw, 1.0), 0, 1)
        lv = (water + 0.4 * ring + 0.35 * glint) * (1.0 - 0.6 * pads) + 0.12 * pads
        return self.shade(0.55 + 0.1 * np.clip(ring, 0, 1) - 0.3 * pads, np.clip(lv, 0, 1))


class RangoliBloom(PaletteFx):
    """Rangoli Bloom: a symmetric rangoli of coloured powder is drawn out from the centre, holds
    in quiet glory, then gently blows away to make room for the next design.

    Under the hood: a mirrored sum of three cosine motifs revealed by an expanding drawing
    front over 18 s, held, then faded with scattered noise; a new design every 40 s."""
    name = "am_rangoli_bloom"
    seed = 148
    CYCLE = 40.0
    S = np.abs(X - MID) / MID

    def setup(self):
        self.cyc = -1
        self._design()

    def _design(self):
        self.k = self.rng.integers(3, 7, 3).astype(np.float64)
        self.ph = self.rng.uniform(0, 2 * np.pi, 3)
        self.hue0 = float(self.rng.random())

    def step(self, f):
        cyc = int(self.t // self.CYCLE)
        if cyc != self.cyc:
            self.cyc = cyc
            self._design()
        c = self.t % self.CYCLE
        motif = np.cos(2 * np.pi * np.outer(self.S, self.k) * 3.0 + self.ph) @ np.array([0.5, 0.3, 0.2])
        pattern = np.clip(0.5 + 0.8 * motif, 0, 1) ** 1.5
        draw = min(c / 18.0, 1.0) * 1.02
        reveal = _sig((draw - self.S) / 0.02)
        front = np.exp(-((self.S - draw) / 0.03) ** 2) * (c < 18.0)
        if c < 30.0:
            fade = np.ones(N)
        else:
            fade = np.clip(1.0 - (c - 30.0) / 10.0 + 0.3 * noise(X / 3.0 + self.t, 149), 0, 1)
        lv = 0.1 + 0.75 * pattern * reveal * fade + 0.4 * front
        return self.shade(self.hue0 + 0.5 * self.S + 0.2 * pattern, np.clip(lv, 0, 1))


class FrostFerns(PaletteFx):
    """Frost Ferns: feathery frost creeps across the strip from a few seed points, branching and
    glinting as it grows, then slowly thaws away.

    Under the hood: growth fronts advancing as sqrt(t) from random nuclei over a fern-like noise
    texture, a glint that shimmers slowly, and a thaw after 50 s; a new freeze every 70 s."""
    name = "am_frost_ferns"
    seed = 150
    CYCLE = 70.0

    def setup(self):
        self._freeze()

    def _freeze(self):
        self.c = self.rng.uniform(10, N - 10, 3)
        self.age = 0.0
        off = float(self.rng.uniform(0, 200))
        self.tex = np.clip(noise(X / 1.7 + off, 151) + 0.6 * noise(X / 0.8 + off, 152) - 0.1, 0, 1)

    def step(self, f):
        self.age += self.dt
        if self.age > self.CYCLE:
            self._freeze()
        r = 6.0 * math.sqrt(min(self.age, 45.0))
        d = np.abs(X[:, None] - self.c[None, :]).min(1)
        covered = _sig((r - d) / 1.5)
        thaw = min(max((self.age - 50.0) / 20.0, 0.0), 1.0)
        glint = 0.6 + 0.4 * np.sin(0.7 * self.t + X * 1.3)
        front = np.exp(-((d - r) / 2.0) ** 2) * (self.age < 45.0)
        lv = 0.06 + (covered * (0.25 + 0.55 * self.tex * glint) + 0.3 * front) * (1.0 - thaw)
        return self.shade(0.55 + 0.25 * self.tex * covered, np.clip(lv, 0, 1))


class SunbeamPrism(PaletteFx):
    """Sunbeam Prism: a beam of sunlight split into a soft spectrum drifts across the strip,
    widening and narrowing as the prism turns, with dust motes twinkling inside it.

    Under the hood: a moving, breathing band that spans the whole palette across its width, plus
    Brownian dust motes lit only inside the beam."""
    name = "am_sunbeam_prism"
    seed = 152
    P = 30
    IDX = np.arange(30, dtype=np.float64)

    def setup(self):
        self.dx = self.rng.uniform(0, N, self.P)

    def step(self, f):
        c = MID + 45.0 * math.sin(2 * np.pi * self.t / 90.0)
        w = 18.0 + 10.0 * math.sin(2 * np.pi * self.t / 55.0 + 1.0)
        u = (X - (c - w)) / (2.0 * w)
        band = np.sin(np.pi * np.clip(u, 0, 1)) ** 0.8
        self.dx = np.mod(self.dx + self.rng.normal(0.0, 3.0, self.P) * math.sqrt(max(self.dt, 0.0)) + 0.6 * self.dt, N)
        motes = weighted_blobs(self.dx, 0.7, 0.5 * (0.5 + 0.5 * np.sin(3.0 * self.t + self.IDX)))
        return self.shade(0.05 + 0.9 * np.clip(u, 0, 1), np.clip(0.05 + 0.75 * band + motes * (0.2 + band), 0, 1))


class WatercolorBleed(PaletteFx):
    """Watercolor Bleed: drops of colour land on wet paper and bleed outward with soft feathered
    edges and brighter rims, mingling where they meet as the paper slowly dries.

    Under the hood: two pigment fields spread by the porous-medium equation u_t = (u^2)_xx
    (finite-speed fronts), drying slowly, with a rim highlight from the gradient."""
    name = "am_watercolor_bleed"
    seed = 154

    def setup(self):
        self.a = np.zeros(N)
        self.b = np.zeros(N)
        self.ha = float(self.rng.random())
        self.hb = self.ha + 0.35
        self.next = 0.0
        self.which = 0

    def step(self, f):
        self.next -= self.dt
        if self.next <= 0.0:
            drop = np.exp(-((X - self.rng.uniform(10, N - 10)) / 2.5) ** 2)
            if self.which == 0:
                self.a = np.minimum(self.a + drop, 1.5)
                self.ha = (self.ha + 0.1) % 1.0
            else:
                self.b = np.minimum(self.b + drop, 1.5)
                self.hb = (self.hb + 0.1) % 1.0
            self.which ^= 1
            self.next = float(self.rng.uniform(6, 11))
        n, h = substeps(self.dt, 0.1)
        for _ in range(n):
            self.a = self.a + h * 0.8 * lap_n(self.a ** 2)
            self.b = self.b + h * 0.8 * lap_n(self.b ** 2)
        dry = math.exp(-0.025 * self.dt)
        self.a *= dry
        self.b *= dry
        tot = self.a + self.b
        rim = np.clip(np.abs(np.gradient(tot)) * 3.0, 0, 1)
        pos = np.where(tot > 0.01, (self.a * self.ha + self.b * self.hb) / np.maximum(tot, 1e-6), 0.5)
        return self.shade(pos, np.clip(0.08 + 0.55 * np.clip(tot, 0, 1) ** 0.7 + 0.25 * rim, 0, 1))


class CherryBlossomFall(PaletteFx):
    """Cherry Blossom Fall: pale petals tumble slowly down the strip, fluttering and gliding, and
    settle into a soft drift of blossom at the bottom.

    Under the hood: petals with fluttering fall speed and a tumbling brightness; landed petals
    add to a slowly fading blossom bed at LED 0."""
    name = "am_cherry_blossom"
    seed = 156
    P = 26
    BED = np.exp(-X / 14.0)

    def setup(self):
        self.x = self.rng.uniform(0, N, self.P)
        self.ph = self.rng.uniform(0, 2 * np.pi, self.P)
        self.sp = self.rng.uniform(3, 6, self.P)
        self.bed = 0.0

    def step(self, f):
        self.x -= self.sp * (1.0 + 0.7 * np.sin(1.6 * self.t + self.ph)) * self.dt
        landed = self.x < 2.0
        if landed.any():
            self.bed = min(self.bed + 0.05 * int(landed.sum()), 0.8)
            self.x[landed] = N + self.rng.uniform(0, 20, int(landed.sum()))
        self.bed *= math.exp(-self.dt / 40.0)
        tumble = 0.55 + 0.45 * np.abs(np.cos(1.1 * self.t + 2.0 * self.ph))
        petals = weighted_blobs(self.x, 1.1, 0.6 * tumble)
        return self.shade(0.8 + 0.15 * np.clip(petals, 0, 1), np.clip(0.06 + petals + self.bed * self.BED, 0, 1))


class MoonPhases(PaletteFx):
    """Moon Phases: a whole lunar month glides by in three minutes as the moon waxes from a thin
    crescent to full and wanes again, with faint earthshine on its dark side.

    Under the hood: a limb-darkened disc whose lit side is bounded by a terminator at cos(phase),
    plus a halo that grows with the illuminated fraction."""
    name = "am_moon_phases"
    seed = 158
    R, MONTH = 24.0, 180.0
    U = (X - MID) / 24.0

    def step(self, f):
        ph = 2.0 * np.pi * (self.t % self.MONTH) / self.MONTH
        u = self.U
        inside = _sig((1.0 - np.abs(u)) * self.R)
        term = math.cos(ph)
        lit = _sig(((u - term) if ph < np.pi else (-term - u)) * self.R / 1.5)
        limb = np.clip(1.0 - u ** 2, 0, 1) ** 0.35
        frac = (1.0 - term) / 2.0
        halo = 0.15 * frac * np.exp(-np.maximum(np.abs(u) - 1.0, 0.0) * self.R / 12.0) * (1.0 - inside)
        lv = inside * (0.05 + 0.8 * lit * limb) + halo + 0.04
        return self.shade(0.6 + 0.2 * lit * inside, np.clip(lv, 0, 1))


class SingingBowl(PaletteFx):
    """Singing Bowl: a struck bowl hums with slow-beating tones, its glowing nodes turning gently
    around the strip as the sound swells and fades.

    Under the hood: two nearly degenerate n = 4 rim modes; their frequency split makes the nodal
    pattern rotate and the tone beat, under a strike-and-ring envelope every 14 s."""
    name = "am_singing_bowl"
    seed = 160
    STRIKE = 14.0
    TH = 2.0 * np.pi * X / N
    DELTA = 2.0 * np.pi / 9.0

    def setup(self):
        self.ts = 0.0

    def step(self, f):
        self.ts += self.dt
        if self.ts > self.STRIKE:
            self.ts = 0.0
        env = (1.0 - math.exp(-self.ts / 0.4)) * math.exp(-self.ts / 7.0)
        pattern = 0.5 + 0.5 * np.cos(8.0 * (self.TH - self.DELTA * self.t / 8.0))
        beat = 0.75 + 0.25 * math.cos(self.DELTA * self.t)
        lv = 0.1 + 0.8 * env * beat * pattern + 0.06 * env
        return self.shade(0.4 + 0.3 * pattern * env + 0.1 * math.sin(0.02 * self.t), np.clip(lv, 0, 1))


class MonsoonClouds(PaletteFx):
    """Monsoon Clouds: heavy clouds roll slowly overhead in layered banks, lit now and then by a
    soft glow of distant lightning deep inside them.

    Under the hood: two noise layers at different speeds for the cloud banks; rare in-cloud
    glows with a 0.3 s rise and 1.2 s fall, sometimes doubled."""
    name = "am_monsoon_clouds"
    seed = 162

    def setup(self):
        self.tf = 99.0
        self.fx = MID
        self.second = False

    def step(self, f):
        cloud = np.clip(0.5 + 0.5 * noise(X / 30.0 + 0.04 * self.t, 163) + 0.3 * noise(X / 12.0 - 0.09 * self.t, 164), 0, 1)
        self.tf += self.dt
        if self.tf > 2.5 and self.rng.random() < self.dt / 9.0:
            self.tf = 0.0
            self.fx = float(self.rng.uniform(15, N - 15))
            self.second = bool(self.rng.random() < 0.5)
        g = 0.35 * _pulse(self.tf) + (0.25 * _pulse(self.tf - 0.9) if self.second else 0.0)
        glow = g * np.exp(-((X - self.fx) / 14.0) ** 2) * cloud
        return self.shade(0.6 - 0.25 * cloud + 0.3 * glow, np.clip(0.1 + 0.35 * cloud + glow, 0, 1))


class OpalFire(PaletteFx):
    """Opal Fire: flecks of colour flash and fade inside a milky stone as it slowly turns, each
    fleck catching the light at its own angle.

    Under the hood: sixteen domains with their own lattice orientation; each lights when the
    slowly turning view angle meets its Bragg condition, its colour shifting with the angle."""
    name = "am_opal_fire"
    seed = 166
    C = 16
    K5 = np.ones(5) / 5.0

    def setup(self):
        edges = np.sort(self.rng.uniform(0, N, self.C - 1))
        self.cell = np.searchsorted(edges, X)
        self.orient = self.rng.uniform(0, np.pi, self.C)
        self.hue = self.rng.random(self.C)

    def step(self, f):
        view = 0.25 * self.t + 0.4 * math.sin(0.05 * self.t)
        d = (view - self.orient + np.pi / 2.0) % np.pi - np.pi / 2.0
        bright = np.exp(-(d / 0.35) ** 2)
        lv = np.convolve(bright[self.cell], self.K5, mode="same")
        pos = (self.hue + 0.3 * d / np.pi)[self.cell]
        return self.shade(pos, np.clip(0.15 + 0.7 * lv, 0, 1))


CUSTOM_EFFECTS: dict[str, Callable[[], Effect]] = {cls.name: cls for cls in (
    CircadianEmbers, AuroraVeil, DeepSea, TungstenGlow, Candlelight,
    MoonlitTide, SlowBreath, NebulaHaze, DawnHorizon, FogBank,
    Starfield, LagoonCaustics, HearthCoals, ForestCanopy, GlacierDrift,
    TwilightFade, CloudShadows, LanternRow, RainWindow, SilkGradient,
    Bioluminescence, DesertHeat, TempleIncense, OceanFloor, StillPool,
    FhnReef, RayleighBenard, LensingCaustics, ReconnectionAurora, CahnHilliard,
    LorenzLattice, SupernumeraryRainbow, OceanSpectrum, IsingDomains, GrayScottPulses,
    CmbAnisotropy, DysonSwarm, HawkingRadiation, PenroseQuasicrystal, AutomatonRelax,
    BrownianRatchet, MycelialTransport, MagnetarQuake, Nucleosynthesis, LangevinBath,
    TopologicalEdge, Biophotons, OortCloud, SecondSound, ChiralNematic,
    SpinGlass, EntropyFluctuation, DissipativeStructure, PulsarGlitch, IonizationFront,
    LilyPond, RangoliBloom, FrostFerns, SunbeamPrism, WatercolorBleed,
    CherryBlossomFall, MoonPhases, SingingBowl, MonsoonClouds, OpalFire,
)}

# Phase 4 brightness calibration: key -> (ceiling, curve), fitted per effect against the standard in
# tests/test_ambient_brightness.py. Effects not listed already meet it and keep (1.0, 1.0).
_CALIBRATION: dict[str, tuple[float, float]] = {
    'am_bioluminescence': (0.42, 1.0),
    'am_biophotons': (0.14, 1.0),
    'am_candlelight': (0.9, 1.0),
    'am_circadian_embers': (0.9, 1.0),
    'am_cloud_shadows': (0.8, 1.0),
    'am_cmb_anisotropy': (0.8, 1.0),
    'am_dawn_horizon': (0.5, 1.0),
    'am_deep_sea': (0.7, 1.0),
    'am_desert_heat': (0.7, 1.0),
    'am_dissipative_structure': (0.85, 1.0),
    'am_entropy_fluctuation': (0.7, 1.0),
    'am_fhn_reef': (1.0, 0.6),
    'am_fog_bank': (0.5, 1.0),
    'am_forest_canopy': (0.9, 1.0),
    'am_frost_ferns': (0.7, 1.0),
    'am_glacier_drift': (0.6, 1.0),
    'am_hawking_radiation': (0.6, 1.0),
    'am_hearth_coals': (0.6, 1.0),
    'am_ionization_front': (0.9, 1.0),
    'am_lagoon_caustics': (0.9, 1.0),
    'am_langevin_bath': (0.42, 1.0),
    'am_lantern_row': (0.9, 1.0),
    'am_lensing_caustics': (0.7, 1.0),
    'am_lily_pond': (0.42, 1.25),
    'am_magnetar_quake': (0.25, 1.0),
    'am_monsoon_clouds': (0.5, 1.5),
    'am_moon_phases': (0.3, 1.0),
    'am_moonlit_tide': (0.9, 1.0),
    'am_nebula_haze': (0.8, 1.0),
    'am_nucleosynthesis': (0.8, 1.0),
    'am_ocean_floor': (0.7, 1.0),
    'am_ocean_spectrum': (0.9, 1.0),
    'am_oort_cloud': (0.6, 1.0),
    'am_opal_fire': (0.9, 1.0),
    'am_penrose_quasicrystal': (0.8, 1.0),
    'am_reconnection_aurora': (0.42, 1.0),
    'am_second_sound': (0.3, 1.0),
    'am_silk_gradient': (0.8, 1.0),
    'am_singing_bowl': (0.8, 0.85),
    'am_slow_breath': (0.9, 0.85),
    'am_starfield': (0.35, 1.0),
    'am_still_pool': (0.7, 1.0),
    'am_temple_incense': (0.6, 1.0),
    'am_topological_edge': (0.42, 1.0),
    'am_tungsten_glow': (1.0, 1.25),
    'am_twilight_fade': (0.7, 1.25),
    'am_watercolor_bleed': (0.5, 1.0),
}

for _key, (_ceil, _curve) in _CALIBRATION.items():
    CUSTOM_EFFECTS[_key].ceiling, CUSTOM_EFFECTS[_key].curve = _ceil, _curve

# Ambient pieces glide: a 0.12 s output lag removes frame-level shimmer, invisible at their pace.
for _cls in CUSTOM_EFFECTS.values():
    _cls.smooth = 0.12

EFFECTS: dict[str, Callable[[], Effect]] = {**LEGACY_EFFECTS, **CUSTOM_EFFECTS}

merge_effects(EFFECTS)      # idempotent; keeps registration right whichever module is imported first
