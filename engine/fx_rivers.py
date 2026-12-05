"""Panel mode effects: rivers. Each is registered under its panel mode id."""
from __future__ import annotations

import math
from typing import Callable

import numpy as np

from engine.color import GradientPalette, fit_gamut, oklab_to_srgb, oklch_to_srgb, srgb_to_oklab
from engine.config import NUM_LEDS
from engine.effects import Effect, Scene, _out, _smoothstep, merge_effects
from engine.fx_physics import ExpEnvelope, Particles, advect, tail_profile
from engine.motion import noise1d

_X = np.arange(NUM_LEDS, dtype=np.float64)
_WHITE = np.ones(3, dtype=np.float64)
_WRAP = 256.0       # noise1d period; phases are wrapped on multiples of period * scale


def _dt(scene: Scene) -> float:
    return min(max(float(scene.dt), 0.0), 1.0)


def _energy(env: ExpEnvelope, scene: Scene) -> float:
    target = float(np.clip(scene.features.energy, 0.0, 1.0))
    return float(np.clip(env.update(target, _dt(scene)), 0.0, 1.0))


def _blur3(h: np.ndarray, w: float = 0.15) -> np.ndarray:
    """Viscous 3-tap smoothing on the ring: centre 1-2w, neighbours w each."""
    return (1.0 - 2.0 * w) * h + w * (np.roll(h, 1) + np.roll(h, -1))


# --- Liquid mercury --------------------------------------------------------------

class LiquidFlow(Effect):
    """Height field advected at 8 + 30*energy LEDs/s with viscous smoothing.

    Chrome is the palette colour mixed toward white by the surface slope. Each frame the
    field is advected, blurred (the viscosity) and relaxed toward a drifting noise target,
    the wind that keeps raising ripples the viscosity would otherwise flatten.
    """

    name = "liquid_flow"

    def __init__(self):
        self._env = ExpEnvelope(0.12, 0.6)
        self._h = noise1d(_X / 10.0, 21) + 0.5 * noise1d(_X / 4.0, 22)
        self._pos = 0.0

    def render(self, scene: Scene) -> np.ndarray:
        dt = _dt(scene)
        e = _energy(self._env, scene)
        vel = (8.0 + 30.0 * e) * scene.speed
        self._pos = (self._pos + vel * dt) % (_WRAP * 40.0)
        p = self._pos
        target = noise1d((_X - p) / 10.0, 21) + 0.5 * noise1d((_X - p * 1.1) / 4.0, 22)
        h = _blur3(advect(self._h, vel, dt))
        h += (target - h) * min(1.0, 5.0 * dt)
        self._h = h
        slope = np.abs(np.roll(h, -1) - np.roll(h, 1)) * 0.5
        mix = np.clip(slope * (7.0 + 8.0 * e), 0.0, 1.0) ** 1.4
        level = _smoothstep(-0.6, 0.7, h)
        base = scene.palette.sample(0.25 + 0.5 * level).astype(np.float64)
        body = base * (0.30 + 0.70 * level)[:, None]
        chrome = _WHITE * (0.55 + 0.45 * mix)[:, None]
        m = mix[:, None]
        return _out(body * (1.0 - m) + chrome * m)


# --- Tidal ocean -----------------------------------------------------------------

_OCEAN = GradientPalette([(0.0, (10, 26, 92)), (1.0, (0, 229, 255))], cyclic=False)


class OceanSwell(Effect):
    """Two travelling sines between cobalt and cyan in OKLCh; foam flashes on crests."""

    name = "ocean_swell"

    def __init__(self):
        self._env = ExpEnvelope(0.2, 0.8)
        self._p1 = 0.0
        self._p2 = 0.0
        self._foam = np.zeros(NUM_LEDS)
        self._cool = 0.0

    def on_activate(self) -> None:
        self._foam[:] = 0.0

    def render(self, scene: Scene) -> np.ndarray:
        dt = _dt(scene)
        e = _energy(self._env, scene)
        sp = scene.speed
        self._p1 = (self._p1 + (0.10 + 0.12 * e) * sp * dt) % 1.0
        self._p2 = (self._p2 + (0.07 + 0.08 * e) * sp * dt) % 1.0
        a = np.sin(2.0 * math.pi * (_X / 41.0 - self._p1))
        b = np.sin(2.0 * math.pi * (_X / 27.0 + self._p2))
        s = 0.5 + 0.25 * (a + b)
        rgb = _OCEAN.sample(np.clip(0.15 + 0.85 * s, 0.0, 1.0)).astype(np.float64)
        rgb *= 0.7 + 0.3 * e                       # a calm sea sits dimmer than a loud one
        self._cool -= dt
        flux = float(scene.features.flux)
        if flux >= 0.5 and self._cool <= 0.0:
            self._cool = 0.12
            crest = np.clip((s - 0.72) / 0.13, 0.0, 1.0)
            self._foam = np.maximum(self._foam, crest * min(1.0, 0.6 + flux))
        self._foam *= math.exp(-dt / 0.30)
        self._foam[self._foam < 1e-3] = 0.0
        f = self._foam[:, None]
        return _out(rgb * (1.0 - f) + _WHITE * f)


# --- Aurora ----------------------------------------------------------------------

class AuroraRiver(Effect):
    """Two noise layers sheared against each other: emerald (160), teal (185), violet (300)."""

    name = "aurora_river"

    def __init__(self):
        self._env = ExpEnvelope(0.3, 1.0)
        self._pa = 0.0
        self._pb = 0.0

    def render(self, scene: Scene) -> np.ndarray:
        dt = _dt(scene)
        e = _energy(self._env, scene)
        sp = scene.speed
        self._pa = (self._pa + (6.0 + 8.0 * e) * sp * dt) % (_WRAP * 14.0)
        self._pb = (self._pb + (9.0 + 8.0 * e) * sp * dt) % (_WRAP * 8.0)
        a = noise1d((_X - self._pa) / 14.0, 3)      # drifts +x
        b = noise1d((_X + self._pb) / 8.0, 7)       # drifts -x
        hue = 160.0 + 25.0 * _smoothstep(-0.3, 0.3, a)
        hue = hue + (300.0 - hue) * _smoothstep(0.05, 0.5, b)
        v = _smoothstep(-0.25, 0.5, a + 0.7 * b)
        v = v * (0.6 + 0.4 * e)
        L = 0.18 + 0.52 * v
        C = 0.13 * np.minimum(1.0, L / 0.35)
        rgb = oklch_to_srgb(L, C, np.radians(hue))
        rgb = rgb * _smoothstep(0.0, 0.12, v)[:, None]
        return _out(rgb)


# --- Lava ------------------------------------------------------------------------

_CRIMSON = np.array([0.86, 0.04, 0.02])
_GOLD = np.array([1.0, 0.74, 0.08])


class LavaFlow(Effect):
    """Obsidian crust (noise > 0.15 stays black) over crimson-to-gold cracks, creeping <= 6 LEDs/s."""

    name = "lava_flow"
    _CRUST = 0.15
    _P1_WRAP = _WRAP * 12.0     # coarse layer: noise period x scale 12
    _P2_WRAP = _WRAP * 5.0      # fine layer: noise period x scale 5

    def __init__(self):
        self._env = ExpEnvelope(0.2, 1.0)
        self._low = ExpEnvelope(0.08, 0.5)
        self._p1 = 0.0      # one phase per noise layer, each wrapped at its own period
        self._p2 = 0.0

    def render(self, scene: Scene) -> np.ndarray:
        dt = _dt(scene)
        e = _energy(self._env, scene)
        low = float(np.clip(self._low.update(float(np.clip(scene.features.low, 0.0, 1.0)), dt),
                            0.0, 1.0))
        step = min(6.0, 1.5 + 3.0 * e) * scene.speed * dt
        self._p1 = (self._p1 + step) % self._P1_WRAP
        self._p2 = (self._p2 + 0.8 * step) % self._P2_WRAP
        n = (noise1d((_X - self._p1) / 12.0, 31) + 0.35 * noise1d((_X - self._p2) / 5.0, 32)
             + 0.13)
        heat = np.where(n > self._CRUST, 0.0, np.clip((self._CRUST - n) / 0.55, 0.0, 1.0))
        heat = np.clip(heat * (0.85 + 0.35 * low), 0.0, 1.0)
        col = _CRIMSON + (_GOLD - _CRIMSON) * (heat ** 1.5)[:, None]
        rgb = col * (0.25 + 0.75 * heat)[:, None] * (heat > 0.0)[:, None]
        return _out(rgb)


# --- Cyberpunk -------------------------------------------------------------------

_MAGENTA = np.array([1.0, 0.0, 0.8])
_CYAN = np.array([0.0, 0.9, 1.0])


class CyberStream(Effect):
    """Magenta flows -x, cyan flows +x; turbulence (noise amplitude x2) where both exceed 0.3."""

    name = "cyber_stream"

    def __init__(self):
        self._env = ExpEnvelope(0.12, 0.6)
        self._pm = 0.0
        self._pt = 0.0

    def render(self, scene: Scene) -> np.ndarray:
        dt = _dt(scene)
        e = _energy(self._env, scene)
        self._pm = (self._pm + (12.0 + 18.0 * e) * scene.speed * dt) % (_WRAP * 10.0)
        self._pt = (self._pt + 25.0 * scene.speed * dt) % (_WRAP * 3.0)
        m = 0.5 + 1.1 * noise1d((_X + self._pm) / 10.0, 41)       # moves toward -x
        c = 0.5 + 1.1 * noise1d((_X - self._pm) / 10.0, 42)       # moves toward +x
        both = _smoothstep(0.3, 0.45, np.minimum(m, c))
        amp = 0.12 * (1.0 + both)                                  # x2 where they meet
        m = np.clip(m + amp * noise1d(_X / 3.0 + self._pt, 43), 0.0, 1.0)
        c = np.clip(c + amp * noise1d(_X / 3.0 - self._pt + 90.0, 44), 0.0, 1.0)
        rgb = (m[:, None] * _MAGENTA + c[:, None] * _CYAN) * (0.65 + 0.35 * e)
        return _out(rgb)


# --- Prismatic -------------------------------------------------------------------

_LUT_N = 1440
_h = np.arange(_LUT_N + 1, dtype=np.float64) * (2.0 * math.pi / _LUT_N)
_lch = fit_gamut(np.stack([np.full_like(_h, 0.72), np.full_like(_h, 0.15), _h], axis=-1))
_PRISM_LUT = np.clip(oklch_to_srgb(_lch[:, 0], _lch[:, 1], _lch[:, 2]), 0.0, 1.0)
del _h, _lch


class PrismRiver(Effect):
    """Hue = integrated phase + x/148*360 at LED centres, OKLCh L 0.72 C 0.15 (gamut-fitted)."""

    name = "prism_river"

    def __init__(self):
        self._env = ExpEnvelope(0.2, 0.8)
        self._phase = 0.0     # turns

    def render(self, scene: Scene) -> np.ndarray:
        dt = _dt(scene)
        e = _energy(self._env, scene)
        self._phase = (self._phase + (20.0 + 70.0 * e) / 360.0 * scene.speed * dt) % 1.0
        turns = (self._phase + (_X + 0.5) / NUM_LEDS) % 1.0
        x = turns * _LUT_N
        i0 = np.floor(x).astype(np.intp)
        f = (x - i0)[:, None]
        rgb = _PRISM_LUT[i0] * (1.0 - f) + _PRISM_LUT[i0 + 1] * f
        return _out(rgb)


# --- Vocal stream ----------------------------------------------------------------

class VocalStream(Effect):
    """An elastic ribbon: 148 coupled masses on springs, driven at the centre by the voice.

    The centre is shaken at 3 Hz with an amplitude set by `features.vocal` (plus a steady
    push), so a held voice launches damped waves that travel outward along the strip.
    The spring is soft (k = 6) and the damping is 6, so the waves are visible across the
    strip and die within about a second of the voice stopping. Brightness is |displacement|.
    """

    name = "vocal_stream"
    _K, _DAMP, _C2 = 6.0, 6.0, 14400.0      # coupling c = 120 LEDs/s
    _DRIVE, _OMEGA, _GAIN, _H = 150.0, 2.0 * math.pi * 3.0, 4.0, 1.0 / 800.0

    def __init__(self):
        self._x = np.zeros(NUM_LEDS)
        self._v = np.zeros(NUM_LEDS)
        self._phase = 0.0

    def render(self, scene: Scene) -> np.ndarray:
        dt = min(_dt(scene) * scene.speed, 0.1)
        vocal = float(np.clip(scene.features.vocal, 0.0, 1.0))
        n = max(1, math.ceil(dt / self._H))
        h = dt / n
        x, v = self._x, self._v
        c0 = NUM_LEDS // 2
        lap = np.zeros_like(x)
        for _ in range(n):
            self._phase = (self._phase + self._OMEGA * h) % (2.0 * math.pi)
            lap[1:-1] = x[2:] + x[:-2] - 2.0 * x[1:-1]
            lap[0] = x[1] - x[0]
            lap[-1] = x[-2] - x[-1]
            acc = -self._K * x - self._DAMP * v + self._C2 * lap
            acc[c0 - 1:c0 + 1] += self._DRIVE * vocal * (0.35 + math.sin(self._phase))
            v += acc * h
            x += v * h
        np.clip(x, -2.0, 2.0, out=x)
        np.clip(v, -200.0, 200.0, out=v)
        b = np.tanh(np.abs(x) * self._GAIN)
        b[b < 1e-4] = 0.0
        col = scene.palette.sample(0.3 + 0.5 * b).astype(np.float64)
        return _out(col * b[:, None])


# --- Hardware river --------------------------------------------------------------

_SPARKLE_LIFE = 0.08
_SPARKLE_CAP = 32


class HardwareRiver(Effect):
    """Three noise octaves advected at 20/33/51 LEDs/s plus short caustic sparkles.

    `sparkle_count` is the number of sparkles alive in the last rendered frame.
    """

    name = "hardware_river"
    _RATES = (20.0, 33.0, 51.0)

    def __init__(self, seed: int = 7):
        self._rng = np.random.default_rng(seed)
        self._pos = [0.0, 0.0, 0.0]
        self._sp_pos = np.zeros(_SPARKLE_CAP)
        self._sp_age = np.full(_SPARKLE_CAP, np.inf)
        self.sparkle_count = 0

    def render(self, scene: Scene) -> np.ndarray:
        dt = _dt(scene)
        sp = scene.speed
        layers = []
        for k, (rate, period) in enumerate(zip(self._RATES, (24.0, 11.0, 5.0))):
            self._pos[k] = (self._pos[k] + rate * sp * dt) % (_WRAP * period)
            layers.append(noise1d((_X - self._pos[k]) / period, 60 + k))
        n = 0.62 * layers[0] + 0.30 * layers[1] + 0.18 * layers[2]
        level = np.clip(0.5 + 0.9 * n, 0.0, 1.0)
        rgb = scene.palette.sample(0.25 + 0.5 * level).astype(np.float64)
        rgb *= (0.25 + 0.55 * level)[:, None]
        high = float(np.clip(scene.features.high, 0.0, 1.0))
        self._sp_age += dt
        born = min(int(self._rng.poisson(40.0 * high * dt)), 8)
        for _ in range(born):
            slot = int(np.argmax(self._sp_age))
            self._sp_age[slot] = 0.0
            self._sp_pos[slot] = self._rng.integers(0, NUM_LEDS)
        live = self._sp_age < _SPARKLE_LIFE
        self.sparkle_count = int(live.sum())
        for i in np.flatnonzero(live):
            k = 1.0 - self._sp_age[i] / _SPARKLE_LIFE
            j = int(self._sp_pos[i])
            rgb[j] = np.maximum(rgb[j], _WHITE * k)
        return _out(rgb)


# --- Hardware meteor -------------------------------------------------------------

class HardwareMeteor(Effect):
    """Up to 8 particles falling toward LED 0; tail (1 - d/18)^2.4 trails to higher indices."""

    name = "hardware_meteor"
    _TAIL = 18.0

    def __init__(self, seed: int = 11):
        self._rng = np.random.default_rng(seed)
        self.parts = Particles(8)
        self._last_beat: int | None = None
        self._idle = 1.5

    def on_activate(self) -> None:
        self._last_beat = None
        self.parts.alive[:] = False
        self._idle = 1.5

    def _spawn(self, scene: Scene, strength: float) -> None:
        col = scene.palette.sample(np.array([self._rng.uniform(0.3, 0.85)]))[0].astype(np.float64)
        col /= max(float(col.max()), 1e-6)
        self.parts.spawn(NUM_LEDS - 1, -(40.0 + 60.0 * strength) * scene.speed, colour=col)
        self._idle = 1.2

    def render(self, scene: Scene) -> np.ndarray:
        dt = _dt(scene)
        f = scene.features
        if self._last_beat is None:
            self._last_beat = f.beat_count
        new = max(f.beat_count - self._last_beat, 0)
        self._last_beat = f.beat_count
        strength = float(np.clip(f.beat_strength, 0.0, 1.0))
        for _ in range(min(new, 3)):
            self._spawn(scene, strength)
        self._idle -= dt
        if self._idle <= 0.0 and not self.parts.alive.any() and not f.is_silent:
            self._spawn(scene, 0.5)
        self.parts.step(dt, gravity=-100.0 * scene.speed, drag=0.002, bounds="kill")
        out = np.zeros((NUM_LEDS, 3))
        for i in np.flatnonzero(self.parts.alive):
            prof = tail_profile(_X - self.parts.pos[i], self._TAIL)
            out = np.maximum(out, prof[:, None] * self.parts.colour[i])
        return _out(out)


# --- Ambient silk ----------------------------------------------------------------

class AmbientSilk(Effect):
    """Oklab interpolation around a ring of 4 palette stops drifting at 3 LEDs/s."""

    name = "ambient_silk"

    def __init__(self):
        self._pos = 0.0
        self._rp = 0.0

    def render(self, scene: Scene) -> np.ndarray:
        dt = _dt(scene)
        self._pos = (self._pos + 3.0 * scene.speed * dt) % NUM_LEDS
        self._rp = (self._rp + 0.35 * scene.speed * dt) % 1.0
        stops = scene.palette.sample(np.array([0.0, 0.25, 0.5, 0.75])).astype(np.float64) * 0.8
        lab = srgb_to_oklab(stops)
        u = (((_X - self._pos) / NUM_LEDS) % 1.0) * 4.0
        i0 = np.floor(u).astype(np.intp) % 4
        f = (u - np.floor(u))[:, None]
        out = lab[i0] * (1.0 - f) + lab[(i0 + 1) % 4] * f
        flux = float(np.clip(scene.features.flux, 0.0, 1.0))
        out[:, 0] += 0.06 * flux * np.sin(2.0 * math.pi * (_X / 40.0 - self._rp))
        return _out(oklab_to_srgb(out))


# --- Ambient nebula --------------------------------------------------------------

_STAR = np.array([0.85, 0.92, 1.0])
_STAR_LIFE = 0.15


class AmbientNebula(Effect):
    """Indigo/violet noise at OKLCh L <= 0.45 drifting at 1.5 LEDs/s; stars ignite on beats."""

    name = "ambient_nebula"

    def __init__(self, seed: int = 13):
        self._rng = np.random.default_rng(seed)
        self._pos = 0.0
        self._stars: list[list[float]] = []      # [led, age]
        self._last_beat: int | None = None

    def on_activate(self) -> None:
        self._last_beat = None
        self._stars.clear()

    def render(self, scene: Scene) -> np.ndarray:
        dt = _dt(scene)
        self._pos = (self._pos + 1.5 * scene.speed * dt) % (_WRAP * 12.0)
        a = noise1d((_X - self._pos) / 12.0, 71)
        b = noise1d((_X + 0.6 * self._pos) / 7.0, 72)
        lum = np.clip(0.5 + 0.7 * a, 0.0, 1.0)
        hue = math.radians(285.0) + 0.35 * b
        lch = fit_gamut(np.stack([0.10 + 0.35 * lum, 0.05 + 0.10 * lum, hue], axis=-1))
        rgb = np.clip(oklch_to_srgb(lch[:, 0], lch[:, 1], lch[:, 2]), 0.0, 1.0)
        f = scene.features
        if self._last_beat is None:
            self._last_beat = f.beat_count
        new = max(f.beat_count - self._last_beat, 0)
        self._last_beat = f.beat_count
        for _ in range(min(new, 4)):
            self._stars.append([float(self._rng.integers(0, NUM_LEDS)), 0.0])
        keep = []
        for star in self._stars:
            if star[1] < _STAR_LIFE:
                k = 1.0 - (star[1] / _STAR_LIFE) ** 3
                j = int(star[0])
                rgb[j] = np.maximum(rgb[j], _STAR * k)
                star[1] += dt
                keep.append(star)
        self._stars = keep
        return _out(rgb)


# --- Ambient waterfall -----------------------------------------------------------

_PINE = np.array([0x01, 0x79, 0x6F]) / 255.0
_EMERALD_C = np.array([0x2E, 0xCC, 0x71]) / 255.0
_SPEARMINT = np.array([0x98, 0xFF, 0x98]) / 255.0

_t = np.linspace(0.0, 1.0, 64)[:, None]
_DROP_LUT = np.where(_t < 0.5, _SPEARMINT + (_EMERALD_C - _SPEARMINT) * (_t / 0.5),
                     _EMERALD_C + (_PINE - _EMERALD_C) * ((_t - 0.5) / 0.5))
del _t


class AmbientWaterfall(Effect):
    """Drops spawned at LED 147 fall under gravity -220 LEDs/s^2 and splash into spray at 0."""

    name = "ambient_waterfall"
    _TAIL = 12.0

    def __init__(self, seed: int = 17):
        self._rng = np.random.default_rng(seed)
        self.drops = Particles(24)
        self.spray = Particles(32)

    def on_activate(self) -> None:
        self.drops.alive[:] = False
        self.spray.alive[:] = False

    def render(self, scene: Scene) -> np.ndarray:
        dt = _dt(scene)
        sp = scene.speed
        e = float(np.clip(scene.features.energy, 0.0, 1.0))
        for _ in range(min(int(self._rng.poisson((5.0 + 8.0 * e) * dt * sp)), 6)):
            self.drops.spawn(NUM_LEDS - 1, -100.0 * sp)
        hit = self.drops.step(dt, gravity=-220.0 * sp * sp, bounds="kill")
        for _ in hit:
            for _ in range(int(self._rng.integers(3, 6))):
                self.spray.spawn(self._rng.uniform(0.0, 2.0), self._rng.uniform(8.0, 30.0),
                                 life=self._rng.uniform(0.5, 1.0))
        self.spray.step(dt, gravity=-60.0, bounds="bounce", restitution=0.3)
        out = np.zeros((NUM_LEDS, 3))
        a = np.flatnonzero(self.drops.alive)
        if a.size:
            rel = _X[None, :] - self.drops.pos[a, None]
            prof = tail_profile(rel, self._TAIL)
            lut = _DROP_LUT[(np.clip(rel / self._TAIL, 0.0, 1.0) * 63.0).astype(np.intp)]
            out = (prof[:, :, None] * lut).max(axis=0)
        a = np.flatnonzero(self.spray.alive)
        if a.size:
            k = np.clip(self.spray.life[a] / 0.5, 0.0, 1.0) * 0.8
            pos = self.spray.pos[a]
            i0 = np.clip(np.floor(pos).astype(np.intp), 0, NUM_LEDS - 1)
            fr = pos - i0
            i1 = np.minimum(i0 + 1, NUM_LEDS - 1)
            np.maximum.at(out, i0, ((1.0 - fr) * k)[:, None] * _SPEARMINT)
            np.maximum.at(out, i1, (fr * k)[:, None] * _SPEARMINT)
        return _out(out)


MoltenMagma = LavaFlow
ContraFlow = CyberStream

EFFECTS: dict[str, Callable[[], Effect]] = {
    "liquid_flow": LiquidFlow,
    "ocean_swell": OceanSwell,
    "aurora_river": AuroraRiver,
    "lava_flow": LavaFlow,
    "cyber_stream": CyberStream,
    "prism_river": PrismRiver,
    "vocal_stream": VocalStream,
    "hardware_river": HardwareRiver,
    "hardware_meteor": HardwareMeteor,
    "ambient_silk": AmbientSilk,
    "ambient_nebula": AmbientNebula,
    "ambient_waterfall": AmbientWaterfall,
}

merge_effects(EFFECTS)      # idempotent; keeps registration right whichever module is imported first
