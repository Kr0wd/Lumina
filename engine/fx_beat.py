"""Panel mode effects: beat. Each is registered under its panel mode id."""
from __future__ import annotations

import math
from collections import deque
from typing import Callable

import numpy as np

from engine.color import EMERALD, GradientPalette, oklch_to_srgb
from engine.config import GAMMA, NUM_LEDS
from engine.effects import Effect, Scene, _NoiseRiver, _out, merge_effects
from engine.fx_physics import ExpEnvelope, FlashLimiter, Particles, tail_profile
from engine.motion import PhaseAccumulator, noise1d

_X = np.arange(NUM_LEDS, dtype=np.float64)
_LAST = NUM_LEDS - 1
_WHITE = np.ones(3, dtype=np.float64)


def _dt(scene: Scene) -> float:
    return min(max(float(scene.dt), 0.0), 1.0)


def _unit(rgb) -> np.ndarray:
    """Palette colour scaled to full value (max channel 1)."""
    c = np.asarray(rgb, dtype=np.float64)
    return c / max(float(c.max()), 1e-6)


def _sample(palette, t: float) -> np.ndarray:
    return _unit(palette.sample(np.array([t]))[0])


class _BeatEffect(Effect):
    """Shared beat_count baselining: beats heard while inactive are history, not a burst."""

    def __init__(self):
        self._last_beat: int | None = None

    def on_activate(self) -> None:
        self._last_beat = None

    def _new_beats(self, features) -> int:
        if self._last_beat is None:
            self._last_beat = features.beat_count
        new = features.beat_count - self._last_beat
        self._last_beat = features.beat_count
        return max(int(new), 0)


# --- Beat comets ------------------------------------------------------------------

_MAX_COMETS = 6
_TAIL_LEN = 15.0
_TAIL_SCALE = 5.0
_TAIL_CUT = 1.0 / 64.0
_COMET_DRAG = 0.008          # quadratic: dv/dt = -k v|v|
_COMET_MIN_SPEED = 3.0


class _Comet:
    __slots__ = ("pos", "direction", "speed", "colour", "gain", "launch_speed")

    def __init__(self, pos, direction, speed, colour, gain):
        self.pos = pos
        self.direction = direction
        self.speed = speed
        self.launch_speed = speed
        self.colour = colour
        self.gain = gain


class BeatComets(_BeatEffect):
    name = "beat_comets"

    def __init__(self, seed: int | None = 0):
        super().__init__()
        self._rng = np.random.default_rng(seed)
        self.comets: list[_Comet] = []

    def _spawn(self, scene: Scene) -> None:
        f = scene.features
        for _ in range(min(self._new_beats(f), _MAX_COMETS)):
            from_start = bool(self._rng.integers(2))
            colour = scene.palette.sample(np.array([self._rng.uniform(0.3, 0.85)]))[0]
            strength = float(np.clip(f.beat_strength, 0.0, 1.0))
            comet = _Comet(
                pos=0.0 if from_start else float(NUM_LEDS - 1),
                direction=1.0 if from_start else -1.0,
                speed=(60.0 + 120.0 * strength) * scene.speed,
                colour=colour.astype(np.float64),
                gain=0.55 + 0.45 * strength,
            )
            if len(self.comets) >= _MAX_COMETS:
                self.comets.pop(0)
            self.comets.append(comet)

    def render(self, scene: Scene) -> np.ndarray:
        self._spawn(scene)
        dt = _dt(scene)
        out = np.zeros((NUM_LEDS, 3), dtype=np.float64)
        alive = []
        for c in self.comets:
            # exact solution of quadratic drag: no tunnelling on a long frame
            k = _COMET_DRAG
            c.pos += c.direction * math.log1p(k * c.speed * dt) / k
            c.speed = c.speed / (1.0 + k * c.speed * dt)
            travelled = c.pos if c.direction > 0 else (NUM_LEDS - 1) - c.pos
            if travelled > NUM_LEDS + _TAIL_LEN or c.speed < _COMET_MIN_SPEED:
                continue  # off the strip, or drag has stopped it
            alive.append(c)
            s = (c.pos - _X) * c.direction          # > 0 behind the head, < 0 ahead of it
            tail = np.exp(-np.maximum(s, 0.0) / _TAIL_SCALE)
            tail = np.where((tail < _TAIL_CUT) | (s > _TAIL_LEN), 0.0, tail)
            level = np.where(s >= 0.0, tail, np.clip(1.0 + s, 0.0, 1.0)) * c.gain
            np.maximum(out, level[:, None] * c.colour, out=out)
        self.comets = alive
        return _out(out)


# --- Horse race ---------------------------------------------------------------------

_RUNNER_LEN = 5.0
_STRIDE = 21.0
_RUNNER_COUNT = 8                       # lead positions s + 21k, k = 0..7 span the strip
_IDLE_STRIDES_PER_S = 18.0 / _STRIDE    # 18 LEDs/s while no tempo is locked
_PHASE_WRAP = _STRIDE * 7.0 * 500.0     # multiple of 21 and of 7 runner colours
_RUNNER_K = np.arange(_RUNNER_COUNT, dtype=np.int64)


class HorseRace(Effect):
    name = "horse_race"

    def __init__(self):
        self.phase = 0.0        # LEDs travelled by the pattern; the lead LED of runner k is phase + 21k
        self._palette = EMERALD

    def draw(self) -> np.ndarray:
        n_cycles = math.floor(self.phase / _STRIDE)
        lead = (self.phase % _STRIDE) + _STRIDE * _RUNNER_K             # (R,) lead LED of each runner
        lo = lead - (_RUNNER_LEN - 1.0)                                  # runner spans [lo, lead + 1)
        top = np.minimum(_X[None, :] + 1.0, lead[:, None] + 1.0)
        cover = np.clip(top - np.maximum(_X[None, :], lo[:, None]), 0.0, 1.0)      # (R, N)
        head = np.clip(top - np.maximum(_X[None, :], lead[:, None]), 0.0, 1.0)     # white-hot lead
        ids = (n_cycles - _RUNNER_K) % 7
        colours = np.array([_unit(c) for c in self._palette.sample(ids / 7.0)])
        rgb = colours[:, None, :] * (1.0 - head[:, :, None]) + _WHITE * head[:, :, None]
        return _out((cover[:, :, None] * rgb).max(axis=0))

    def render(self, scene: Scene) -> np.ndarray:
        bpm = float(scene.features.bpm)
        rate = _IDLE_STRIDES_PER_S if bpm <= 0.0 else bpm / 60.0
        self._palette = scene.palette
        self.phase = (self.phase + rate * _STRIDE * scene.speed * _dt(scene)) % _PHASE_WRAP
        return self.draw()


# --- Acoustic fountain ----------------------------------------------------------------

_CENTRE = 74.0
_GRAVITY = 300.0
_JET_CAP = 48                 # live particles per side (jet + spray)
_JET_RATE = 12.0              # particles per second per side at low = 1
_MAX_SUBSTEP = 0.02
_SPRAY_FRACTION = 0.18


class AcousticFountain(Effect):
    name = "acoustic_fountain"

    def __init__(self, seed: int | None = 0):
        self._rng = np.random.default_rng(seed)
        self.h = np.zeros((2, _JET_CAP))        # height above the centre, LEDs
        self.v = np.zeros((2, _JET_CAP))
        self.alive = np.zeros((2, _JET_CAP), dtype=bool)
        self.spray = np.zeros((2, _JET_CAP), dtype=bool)
        self._acc = np.zeros(2)

    def _spawn(self, side: int, h: float, v: float, spray: bool) -> None:
        free = np.flatnonzero(~self.alive[side])
        if free.size == 0:
            return
        i = free[0]
        self.h[side, i], self.v[side, i] = h, v
        self.alive[side, i], self.spray[side, i] = True, spray

    def _step(self, sdt: float) -> None:
        if sdt <= 0.0 or not self.alive.any():
            return
        n_sub = max(math.ceil(sdt / _MAX_SUBSTEP), 1)
        hs = sdt / n_sub
        for _ in range(n_sub):
            a = self.alive
            self.v[a] -= _GRAVITY * hs
            self.h[a] += self.v[a] * hs
            landed = a & (self.h <= 0.0) & (self.v < 0.0)
            for side, i in zip(*np.nonzero(landed)):
                vl = abs(self.v[side, i])
                self.alive[side, i] = False
                if not self.spray[side, i]:
                    for _s in range(2):                       # splash: two spray particles
                        self._spawn(int(side), 0.0,
                                    _SPRAY_FRACTION * vl * self._rng.uniform(0.6, 1.4), True)

    def render(self, scene: Scene) -> np.ndarray:
        low = float(np.clip(scene.features.low, 0.0, 1.0))
        sdt = _dt(scene) * scene.speed
        if low > 0.03:
            self._acc += _JET_RATE * low * sdt
            for side in (0, 1):
                n = min(int(self._acc[side]), 6)
                self._acc[side] -= int(self._acc[side])
                for _ in range(n):
                    v = (60.0 + 140.0 * low) * (1.0 + 0.015 * self._rng.uniform(-1.0, 1.0))
                    self._spawn(side, 0.0, v, False)
        else:
            self._acc[:] = 0.0
        self._step(sdt)

        out = np.zeros((NUM_LEDS, 3), dtype=np.float64)
        water = _sample(scene.palette, 0.3)
        foam = 0.5 * (water + _WHITE)
        for side, sign in ((0, -1.0), (1, 1.0)):
            m = self.alive[side]
            if not m.any():
                continue
            pos = np.clip(_CENTRE + sign * self.h[side, m], 0.0, _LAST)
            speed_k = np.clip(np.abs(self.v[side, m]) / 200.0, 0.0, 1.0)
            is_spray = self.spray[side, m]
            bright = np.where(is_spray, 0.45, 0.6 + 0.4 * speed_k)
            col = np.where(is_spray[:, None], foam, water) * bright[:, None]
            i0 = np.floor(pos).astype(np.int64)
            fr = pos - i0
            np.maximum.at(out, i0, col * (1.0 - fr)[:, None])
            np.maximum.at(out, np.minimum(i0 + 1, _LAST), col * fr[:, None])
        if low > 0.03:                                          # source glow at the nozzle
            j = [int(_CENTRE) - 1, int(_CENTRE)]
            out[j] = np.maximum(out[j], water * 0.6 * low)
        return _out(out)


# --- Dual ping-pong -----------------------------------------------------------------

_PP_DRAG = 0.003
_PP_LINEAR = 0.5                 # 1/s extra damping so a packet eventually rests
_PP_SIGMA = 2.2


class DualPingPong(_BeatEffect):
    name = "dual_pingpong"

    def __init__(self):
        super().__init__()
        self.body = Particles(1)
        self.body.spawn(NUM_LEDS / 2.0 - 0.5, 0.0)
        self._dir = -1.0          # flipped before each launch: the first beat goes toward the high end
        self._flash = 0.0

    def render(self, scene: Scene) -> np.ndarray:
        f = scene.features
        dt = _dt(scene)
        sdt = dt * scene.speed
        strength = float(np.clip(f.beat_strength, 0.0, 1.0))
        for _ in range(min(self._new_beats(f), 4)):
            self._dir = -self._dir
            self.body.vel[0] = self._dir * (150.0 + 150.0 * strength)
            self._flash = 1.0
        self.body.step(sdt, drag=_PP_DRAG, bounds="bounce", restitution=0.6)
        self.body.vel[0] *= math.exp(-_PP_LINEAR * sdt)
        self._flash *= math.exp(-dt / 0.3)

        p, v = float(self.body.pos[0]), float(self.body.vel[0])
        trail = min(abs(v) * 0.05, 14.0)
        behind = (p - _X) * (1.0 if v >= 0 else -1.0)          # > 0 trailing the packet
        core = np.where(np.abs(_X - p) < 3.0 * _PP_SIGMA,
                        np.exp(-0.5 * ((_X - p) / _PP_SIGMA) ** 2), 0.0)
        tail = np.where((behind > 0) & (behind < trail),
                        1.0 - behind / max(trail, 1e-6), 0.0) * 0.6
        level = np.maximum(core, tail) * (0.55 + 0.45 * self._flash)
        col = _sample(scene.palette, 0.25 + 0.5 * (p / _LAST))
        return _out(level[:, None] * col)


# --- Comet chase ---------------------------------------------------------------------

_CHASE_TAIL = 14.0
_DRAFT_RANGE = 12.0
_DRAFT_GAIN = 0.4
_DRAFT_TAU = 0.4
_DRAFT_MIN_GAP = 2.0


class Chase(_BeatEffect):
    name = "chase"

    def __init__(self):
        super().__init__()
        self.pos1 = 40.0
        self.pos2 = 0.0
        self._boost = 0.0
        self._flash = 0.0

    @property
    def gap(self) -> float:
        """Ring distance from comet 2's head up to comet 1's head."""
        return (self.pos1 - self.pos2) % NUM_LEDS

    def render(self, scene: Scene) -> np.ndarray:
        f = scene.features
        dt = _dt(scene)
        if self._new_beats(f):
            self._flash = 1.0
        self._flash *= math.exp(-dt / 0.25)
        base = (40.0 + 60.0 * float(np.clip(f.energy, 0.0, 1.0))) * scene.speed
        gap = self.gap
        drafting = _DRAFT_MIN_GAP < gap <= _DRAFT_RANGE
        target = _DRAFT_GAIN if drafting else 0.0
        self._boost += (target - self._boost) * (1.0 - math.exp(-dt / _DRAFT_TAU))
        step2 = base * (1.0 + self._boost) * dt
        if drafting:                       # the follower tucks in behind the leader, never through it
            step2 = min(step2, max(gap + base * dt - _DRAFT_MIN_GAP, 0.0))
        self.pos1 = (self.pos1 + base * dt) % NUM_LEDS
        self.pos2 = (self.pos2 + step2) % NUM_LEDS

        out = np.zeros((NUM_LEDS, 3), dtype=np.float64)
        gain = 0.7 + 0.3 * self._flash
        for head, t in ((self.pos1, 0.25), (self.pos2, 0.75)):
            d = (head - _X) % NUM_LEDS
            level = tail_profile(d, _CHASE_TAIL)
            lead = np.clip(1.0 - (NUM_LEDS - d), 0.0, 1.0)         # anti-aliased pixel ahead of the head
            level = np.maximum(level, lead) * gain
            np.maximum(out, level[:, None] * _sample(scene.palette, t), out=out)
        return _out(out)


# --- Heartbeat -----------------------------------------------------------------------

_HB_DELAY = 0.18
_HB_DUB = 0.6
_HB_TAU = 0.25
_HB_ATTACK = 0.02
_HB_FRONT_SPEED = 120.0      # LEDs/s, outward from the centre
_HB_SIGMA = 5.0
_HB_MAX_WAVES = 12
_HB_CENTRE = (NUM_LEDS - 1) / 2.0
_HB_DIST = np.abs(_X - _HB_CENTRE)
_HB_RED = np.array([1.0, 0.03, 0.05])


class Heartbeat(_BeatEffect):
    name = "heartbeat"

    def __init__(self):
        super().__init__()
        self.waves: list[list[float]] = []      # [age_s (negative = waiting), amplitude]

    def render(self, scene: Scene) -> np.ndarray:
        f = scene.features
        sdt = _dt(scene) * scene.speed
        strength = float(np.clip(f.beat_strength, 0.0, 1.0))
        for _ in range(min(self._new_beats(f), 2)):
            amp = 0.6 + 0.4 * strength
            self.waves.append([0.0, amp])                        # lub
            self.waves.append([-_HB_DELAY, amp * _HB_DUB])       # dub
        self.waves = self.waves[-_HB_MAX_WAVES:]
        out = np.zeros(NUM_LEDS, dtype=np.float64)
        keep = []
        for w in self.waves:
            w[0] += sdt
            age, amp = w
            if age > 6.0 * _HB_TAU:
                continue
            keep.append(w)
            if age < 0.0:
                continue
            a = amp * math.exp(-age / _HB_TAU) * min(age / _HB_ATTACK, 1.0)
            z = (_HB_DIST - _HB_FRONT_SPEED * age) / _HB_SIGMA
            g = np.where(np.abs(z) < 3.0, np.exp(-0.5 * z * z), 0.0)
            # intensity = amplitude squared (wave energy): the 0.6x dub amplitude reads as roughly
            # 0.45-0.75x in luminance, even with the lub's tail still adding underneath it
            np.maximum(out, a * a * g, out=out)
        self.waves = keep
        return _out(out[:, None] * _HB_RED)


# --- Kinetic Shockwave (Pulse) ---------------------------------------------------------

_SHOCKWAVE_WIDTH = 4.5
_SHOCKWAVE_CENTRE = (NUM_LEDS - 1) / 2.0  # 73.5


class _ShockwaveRing:
    __slots__ = ("radius", "vel", "strength", "colour", "age", "max_age")

    def __init__(self, strength: float, colour: np.ndarray):
        self.radius = 0.0
        self.vel = 110.0 + 150.0 * strength
        self.strength = strength
        self.colour = colour
        self.age = 0.0
        self.max_age = 0.75 + 0.25 * strength

    def step(self, dt: float) -> bool:
        self.age += dt
        if self.age >= self.max_age or self.radius > (NUM_LEDS / 2.0 + 4.0):
            return False
        # Spring-mass-damping outward wave expansion:
        # m=1.0, damping c=3.2, spring k=0.75
        acc = -3.2 * self.vel - 0.75 * self.radius
        self.vel += acc * dt
        self.radius += max(0.0, self.vel * dt)
        return True


class KineticShockwave(_BeatEffect):
    """Bass impacts trigger sub-pixel anti-aliased shockwaves expanding outward with spring damping."""

    name = "kinetic_shockwave"

    def __init__(self):
        super().__init__()
        self.rings: list[_ShockwaveRing] = []

    def on_activate(self) -> None:
        super().on_activate()
        self.rings.clear()

    def render(self, scene: Scene) -> np.ndarray:
        dt = _dt(scene)
        f = scene.features
        if self._new_beats(f):
            strength = float(np.clip(f.beat_strength, 0.2, 1.0))
            col = scene.palette.sample(np.array([0.7]))[0].astype(np.float64)
            if len(self.rings) >= 5:
                self.rings.pop(0)
            self.rings.append(_ShockwaveRing(strength, col))

        alive = []
        out = np.zeros((NUM_LEDS, 3), dtype=np.float64)
        for r in self.rings:
            if not r.step(dt):
                continue
            alive.append(r)
            decay = max(0.0, 1.0 - r.age / r.max_age) ** 2.4
            dL = np.abs(_X - (_SHOCKWAVE_CENTRE - r.radius))
            dR = np.abs(_X - (_SHOCKWAVE_CENTRE + r.radius))
            dist = np.minimum(dL, dR)
            profile = np.where(dist < _SHOCKWAVE_WIDTH,
                               0.5 * (1.0 + np.cos(math.pi * dist / _SHOCKWAVE_WIDTH)), 0.0)
            front_rgb = r.colour * (profile * decay * r.strength)[:, None]
            np.maximum(out, front_rgb, out=out)
        self.rings = alive
        return _out(out)


class Pulse(_BeatEffect):
    name = "pulse"

    def __init__(self):
        super().__init__()
        self.env = ExpEnvelope(0.008, 0.190)

    def render(self, scene: Scene) -> np.ndarray:
        f = scene.features
        target = 0.0
        if self._new_beats(f):
            target = float(np.clip(f.beat_strength, 0.0, 1.0))
        level = self.env.update(target, _dt(scene))
        return _out(level * _sample(scene.palette, 0.5)[None, :] * np.ones((NUM_LEDS, 1)))


# --- Vocal aura ------------------------------------------------------------------------

class Vocal(Effect):
    name = "vocal"

    def render(self, scene: Scene) -> np.ndarray:
        v = float(np.clip(scene.features.vocal, 0.0, 1.0))
        sigma = 10.0 + 40.0 * v
        bell = np.exp(-0.5 * ((_X - _CENTRE_F) / sigma) ** 2)
        return _out((v * bell)[:, None] * _sample(scene.palette, 0.55))


_CENTRE_F = (NUM_LEDS - 1) / 2.0        # 73.5


# --- Tempo flow ------------------------------------------------------------------------

class Flow(Effect):
    name = "flow"

    def __init__(self):
        self.phase = 0.0        # in wavelengths; the pattern shifts one wavelength per beat

    def render(self, scene: Scene) -> np.ndarray:
        bpm = float(scene.features.bpm)
        if not 30.0 <= bpm <= 300.0:
            bpm = 120.0
        wavelength = NUM_LEDS / max(1, round(bpm / 30.0))
        self.phase = (self.phase + bpm / 60.0 * scene.speed * _dt(scene)) % 1.0
        wave = 0.5 + 0.5 * np.sin(2.0 * math.pi * (_X / wavelength - self.phase) + 0.5 * math.pi)
        level = wave * wave                                   # dark troughs, narrow crests
        cols = np.asarray(scene.palette.sample(0.25 + 0.5 * level), dtype=np.float64)
        cols = cols / np.maximum(cols.max(axis=1, keepdims=True), 1e-6)
        return _out(level[:, None] * cols)


# --- 808 earthquake --------------------------------------------------------------------

_EQ_SPEED = 90.0        # LEDs/s
_EQ_WAVELENGTH = 30.0


class Earthquake(Effect):
    name = "earthquake"

    def __init__(self):
        self.phase = 0.0

    def render(self, scene: Scene) -> np.ndarray:
        low = float(np.clip(scene.features.low, 0.0, 1.0))
        self.phase = (self.phase + _EQ_SPEED / _EQ_WAVELENGTH * scene.speed * _dt(scene)) % 1.0
        rho = 1.0 + low * np.sin(2.0 * math.pi * (_X / _EQ_WAVELENGTH - self.phase))
        level = low * rho / 2.0
        return _out(level[:, None] * _sample(scene.palette, 0.2))


# --- Spectrum morph --------------------------------------------------------------------

_SPEC_PERIOD = 20.0


class Spectrum(Effect):
    name = "spectrum"

    def __init__(self):
        self.phase = 0.0

    def render(self, scene: Scene) -> np.ndarray:
        f = scene.features
        self.phase = (self.phase + 0.5 * scene.speed * _dt(scene)) % 1.0
        ripple = 0.8 + 0.2 * np.sin(2.0 * math.pi * (_X / _SPEC_PERIOD - self.phase))
        bands = np.clip(np.array([f.low, f.mid, f.high], dtype=np.float64), 0.0, 1.0)
        return _out(ripple[:, None] * bands[None, :])


# --- Lofi ambient ----------------------------------------------------------------------

_LOFI_TAU = 0.6
_LOFI_AMBER_A = np.array([1.0, 0.66, 0.34])        # about 2700 K
_LOFI_AMBER_B = np.array([1.0, 0.61, 0.28])        # slightly deeper amber at the drift's other end


class Lofi(Effect):
    name = "lofi"

    def __init__(self):
        self.s1 = 0.0
        self.s2 = 0.0
        self.drift = 0.0

    def render(self, scene: Scene) -> np.ndarray:
        dt = _dt(scene)
        sdt = dt * scene.speed
        a = 1.0 - math.exp(-sdt / _LOFI_TAU)
        e = float(np.clip(scene.features.energy, 0.0, 1.0))
        self.s1 += (e - self.s1) * a
        self.s2 += (self.s1 - self.s2) * a
        self.drift = (self.drift + 0.2 * sdt) % 1.0
        m = 0.5 + 0.5 * math.sin(2.0 * math.pi * self.drift)
        col = _LOFI_AMBER_A * (1.0 - m) + _LOFI_AMBER_B * m
        return _out(np.full((NUM_LEDS, 1), 0.8 * self.s2) * col[None, :])   # 0.8: soft ceiling


def _finite(x) -> float:
    """Non-finite feature values count as 0 so they can never latch into a slew."""
    x = float(x)
    return x if math.isfinite(x) else 0.0


def _allow(limiter: FlashLimiter, now: float, stretch: float = 1.0001) -> bool:
    """FlashLimiter whose window is stretched by 0.01%: flashes exactly 1.0 s apart still
    share a window."""
    return limiter.allow(now / stretch)


# --- Emerald wave (moved from engine/effects.py, unchanged) --------------------------

class EmeraldWave(_NoiseRiver):
    name = "emerald_wave"
    seed = 0

    def _palette(self, scene: Scene) -> GradientPalette:
        return EMERALD


# --- Affective field and vibe match ----------------------------------------------------

# circumplex angle (deg) -> OKLCh hue (deg), unwrapped along the shorter arcs so that the
# interpolation is continuous and closes after 360 degrees.
_ANCHOR_ANGLES = np.array([45.0, 135.0, 225.0, 315.0, 405.0])
_ANCHOR_HUES = np.array([80.0, 330.0 - 360.0, 260.0 - 360.0, 170.0 - 360.0, 80.0 - 360.0])
_AURORA_PERIOD = 256


class AffectiveField(Effect):
    name = "affective_field"

    def __init__(self):
        self._phase = PhaseAccumulator(period=_AURORA_PERIOD)

    # hooks for VibeMatch: inertia on the targets and extra noise amplitude
    def _follow(self, hue: float, base_l: float, a: float, dt: float) -> tuple[float, float]:
        return hue, base_l

    def _chaos(self, a: float) -> float:
        return 1.0

    def render(self, scene: Scene) -> np.ndarray:
        v = float(np.clip(scene.valence, -1.0, 1.0))
        a = float(np.clip(scene.arousal, -1.0, 1.0))
        angle = math.degrees(math.atan2(a, v)) % 360.0
        if angle < _ANCHOR_ANGLES[0]:
            angle += 360.0
        hue = float(np.interp(angle, _ANCHOR_ANGLES, _ANCHOR_HUES))
        magnitude = min(1.0, math.hypot(v, a))
        chroma = 0.06 + 0.11 * magnitude
        hue, base_l = self._follow(hue, 0.62 + 0.08 * a, a, _dt(scene))
        k = self._chaos(a)

        phi = self._phase.advance((0.12 + 0.25 * (0.5 + 0.5 * a)) * scene.speed, scene.dt)
        drift = noise1d(_X / 24.0 - phi, 11, _AURORA_PERIOD)          # about +-0.65
        ripple = noise1d(_X / 10.0 - 1.5 * phi + 7.0, 12, _AURORA_PERIOD)
        h = np.radians(hue + 22.0 * k * drift)
        L = np.clip(base_l + 0.22 * k * ripple, 0.3, 0.9)
        C = chroma * (1.0 + 0.25 * k * drift)
        return _out(oklch_to_srgb(L, C, h))


class VibeMatch(AffectiveField):
    """Affective field plus inertia and chaos, both driven by arousal.

    Colour read-out: the hue of the effect is the OKLCh hue of the frame's mean colour
    (tests measure it that way). Hue and base lightness chase their targets with
    tau = 1.5 - 1.0 * (a + 1) / 2 seconds (calm drifts slowly, excited snaps); the noise
    amplitude is scaled by 1 + 1.5 * max(a, 0).
    """
    name = "vibe_match"

    def __init__(self):
        super().__init__()
        self._hue: float | None = None
        self._lightness = 0.62

    def on_activate(self) -> None:
        self._hue = None            # snap to the current mood instead of sweeping from the old one

    def _follow(self, hue: float, base_l: float, a: float, dt: float) -> tuple[float, float]:
        if self._hue is None:
            self._hue, self._lightness = hue, base_l
            return hue, base_l
        tau = 1.5 - 1.0 * (a + 1.0) / 2.0
        k = 1.0 - math.exp(-dt / tau)
        delta = (hue - self._hue + 180.0) % 360.0 - 180.0        # shortest arc
        self._hue = (self._hue + delta * k) % 360.0
        self._lightness += (base_l - self._lightness) * k
        return self._hue, self._lightness

    def _chaos(self, a: float) -> float:
        return 1.0 + 1.5 * max(a, 0.0)


# --- Dual split ---------------------------------------------------------------------------

_SPLIT_START = NUM_LEDS // 2 - 8          # 66
_SPLIT_END = NUM_LEDS // 2 + 7            # 81
_SPLIT_T = np.clip((_X - _SPLIT_START) / (_SPLIT_END - _SPLIT_START), 0.0, 1.0)
# weight of the bass half: exactly 1 at LED 66, exactly 0 at LED 81 (16-LED cosine bridge)
BASS_WEIGHT = np.where(_X >= _SPLIT_END, 0.0, 0.5 * (1.0 + np.cos(math.pi * _SPLIT_T)))
BASS_WEIGHT = np.where(_X <= _SPLIT_START, 1.0, BASS_WEIGHT)
_SPARKLE_TAU = 0.07


class DualSplit(Effect):
    name = "dual_split"

    def __init__(self, seed: int | None = None):
        self._rng = np.random.default_rng(seed)
        self._env = ExpEnvelope(0.02, 0.22)
        self._spark = np.zeros(NUM_LEDS)

    def render(self, scene: Scene) -> np.ndarray:
        f = scene.features
        dt = _dt(scene)
        env = self._env.update(float(np.clip(f.low, 0.0, 1.0)), dt)
        # 0.3 * level per frame at 40 FPS, kept as a per-second rate so dt does not change it
        p = 1.0 - (1.0 - 0.3 * float(np.clip(max(f.vocal, f.high), 0.0, 1.0))) ** (dt * 40.0)
        self._spark *= math.exp(-dt / _SPARKLE_TAU)
        self._spark[self._spark < 1e-3] = 0.0
        self._spark[self._rng.random(NUM_LEDS) < p] = 1.0
        bass = env * _sample(scene.palette, 0.25)[None, :] * BASS_WEIGHT[:, None]
        treble = (self._spark[:, None] * _sample(scene.palette, 0.75)[None, :]
                  * (1.0 - BASS_WEIGHT)[:, None])
        return _out(bass + treble)


# --- Drop storm ---------------------------------------------------------------------------

_BUILD_WINDOW_S = 4.0
_FLAT_FLUX = 0.2
_RIPPLE_COUNT = 5
_RIPPLE_GAP_S = 0.3
_DS_CENTRE = (NUM_LEDS - 1) / 2.0
_DS_RADIUS = np.abs(_X - _DS_CENTRE)


class _FlashBudget:
    """Event times in the last 1 s (closed window, slightly stretched)."""

    def __init__(self, max_per_s: int = 3):
        self.max_per_s = max_per_s
        self._times: deque = deque()

    def full(self, now: float) -> bool:
        while self._times and self._times[0] <= now - 1.0001:
            self._times.popleft()
        return len(self._times) >= self.max_per_s

    def spend(self, now: float) -> None:
        self._times.append(now)


_COL_LUM = np.array([0.2126, 0.7152, 0.0722])
_GOV_EPS = 1e-3


class _FlashGovernor:
    """Holds the mean luminance of a frame stream to at most `max_per_s` flashes per 1 s.

    Luminance is measured in linear light (frame ** GAMMA), as WCAG 2.3.1 measures relative
    luminance. A flash is a rise of >= 0.1 followed by a fall of >= 0.1 (WCAG 2.3.1, as the
    tests count it). It tracks the running trough and peak of its own output; a rise is only allowed
    through while the rise budget has room, a fall only while the fall budget has room, and
    otherwise the frame is moved (scaled down, or lifted toward white) so its mean luminance
    stays 0.1 - eps inside the held band. Rises and falls are budgeted separately, so the
    count is <= max_per_s whether flashes are timed at their rise or at their fall.
    """

    def __init__(self, max_per_s: int = 3):
        self.rises = _FlashBudget(max_per_s)
        self.falls = _FlashBudget(max_per_s)
        self._level: float | None = None
        self._trough = 0.0
        self._peak = 0.0
        self._rising = False

    def rise_room(self, now: float) -> bool:
        return not self.rises.full(now)

    def apply(self, frame: np.ndarray, now: float) -> np.ndarray:
        if not np.isfinite(frame).all():
            frame = np.zeros_like(frame)
        lin = np.power(np.clip(frame, 0.0, 1.0), GAMMA)     # emitted light
        lum = float((lin @ _COL_LUM).mean())
        if self._level is None:
            self._trough = self._peak = lum
            self._level = lum
        target = lum
        if self._rising:
            if self.falls.full(now):
                target = max(target, self._peak - 0.1 + _GOV_EPS)
        elif self.rises.full(now):
            target = min(target, self._trough + 0.1 - _GOV_EPS)
        # Moves are made in linear light, where luminance is linear in the frame, then encoded.
        if target < lum:
            frame = np.power(lin * (target / lum), 1.0 / GAMMA)
        elif target > lum:
            lin = lin + (1.0 - lin) * ((target - lum) / max(1.0 - lum, 1e-9))
            frame = np.power(lin, 1.0 / GAMMA)
        if self._rising:
            self._peak = max(self._peak, target)
            if self._peak - target >= 0.1:
                self._rising, self._trough = False, target
                self.falls.spend(now)
        else:
            self._trough = min(self._trough, target)
            if target - self._trough >= 0.1:
                self._rising, self._peak = True, target
                self.rises.spend(now)
        return frame


class DropStorm(Effect):
    """Dim build, ripples on the drop.

    Guarantee (any palette, centroid, energy, dt and future terms): the final frame goes
    through a _FlashGovernor(3), so over every closed 1 s window of its output there are at
    most 3 flashes by luminance (>= 0.1 rise then >= 0.1 fall), counted at either the rise
    or the fall. The base level and base colour are also slewed, and ripples are only
    started while the rise budget has room, so the governor rarely has to intervene."""
    name = "drop_storm"

    def __init__(self):
        self._now = 0.0
        self._hist: deque = deque()               # (t, energy, flux) over the build window
        self._tension = ExpEnvelope(0.4, 1.0)
        self._base = ExpEnvelope(0.5, 0.8)
        self._col: np.ndarray | None = None
        self._limiter = FlashLimiter(3)
        self._gov = _FlashGovernor(3)
        self._pending: list[float] = []           # times of ripples still to request
        self._ripples: list[float] = []           # start times of live ripples
        self._cooldown_until = 0.0

    def on_activate(self) -> None:
        self._hist.clear()
        self._tension.value = 0.0
        self._pending = []
        self._ripples = []
        self._cooldown_until = 0.0

    def render(self, scene: Scene) -> np.ndarray:
        f = scene.features
        dt = _dt(scene)
        self._now += dt
        now = self._now
        e = float(np.clip(_finite(f.energy), 0.0, 1.0))
        self._hist.append((now, e, _finite(f.flux)))
        while self._hist and self._hist[0][0] < now - _BUILD_WINDOW_S:
            self._hist.popleft()

        # build: energy has climbed over most of the window while flux stayed flat
        span = now - self._hist[0][0]
        target = 0.0
        if span >= 0.6 * _BUILD_WINDOW_S:
            old = [h for h in self._hist if h[0] <= self._hist[0][0] + 0.5]
            old_e = sum(h[1] for h in old) / len(old)
            mean_flux = sum(h[2] for h in self._hist) / len(self._hist)
            if mean_flux < _FLAT_FLUX:
                target = float(np.clip((e - old_e) / 0.5, 0.0, 1.0))
        tension = self._tension.update(target, dt)

        # drop: a >= 0.35 energy jump inside 250 ms while the build was tense
        recent = [h[1] for h in self._hist if h[0] >= now - 0.25]
        if tension >= 0.5 and now >= self._cooldown_until and e - min(recent) >= 0.35:
            self._pending = [now + _RIPPLE_GAP_S * i for i in range(_RIPPLE_COUNT)]
            self._tension.value = 0.0
            tension = 0.0
            self._cooldown_until = now + 2.0
        while self._pending and self._pending[0] <= now:
            self._pending.pop(0)
            if self._gov.rise_room(now) and _allow(self._limiter, now):
                self._ripples.append(now)
        self._ripples = [t0 for t0 in self._ripples if now - t0 < 0.9]

        col_now = _sample(scene.palette, 0.5 + 0.3 * _finite(f.centroid))
        if self._col is None:
            self._col = col_now
        else:
            self._col = self._col + (col_now - self._col) * (1.0 - math.exp(-dt / 0.4))
        level = self._base.update(0.6 * e * (1.0 - 0.7 * tension), dt)
        base = level * self._col[None, :] * np.ones((NUM_LEDS, 1))
        flash = np.zeros(NUM_LEDS)
        for t0 in self._ripples:
            a = now - t0
            ring = np.exp(-0.5 * ((_DS_RADIUS - 220.0 * a) / 5.0) ** 2) * math.exp(-a / 0.3)
            flash += math.exp(-a / 0.1) * (1.0 - 0.4 * _DS_RADIUS / _DS_CENTRE) + 0.5 * ring
        frame = np.clip(base + np.clip(flash, 0.0, 1.0)[:, None] * _WHITE[None, :], 0.0, 1.0)
        return _out(self._gov.apply(frame, now))


# --- Strobe -------------------------------------------------------------------------------

_STROBE_S = 0.03


class Strobe(_BeatEffect):
    name = "strobe"

    def __init__(self):
        super().__init__()
        self._now = 0.0
        self._timer = 0.0
        self._limiter = FlashLimiter(3)
        self._gov = _FlashGovernor(3)

    def render(self, scene: Scene) -> np.ndarray:
        """Flashes are decided by the beat gate, then the final frame goes through a
        _FlashGovernor(3): <= 3 flashes in any closed 1 s window, timed at rise or at fall,
        even across a long (stalled) frame. A flash the governor has no rise room for is not
        fired at all (no slot consumed), so the output stays pure white/black; only a fall
        held back by a full fall budget keeps the strip white a little longer."""
        f = scene.features
        dt = _dt(scene)
        self._now += dt
        fired = bool(self._new_beats(f) and f.beat_strength >= 0.3
                     and self._gov.rise_room(self._now)
                     and _allow(self._limiter, self._now))
        if fired:
            self._timer = _STROBE_S
        # 30 ms is a bit over one frame at 40 FPS; every flash lasts at least one frame
        on = fired or self._timer > 0.5 * dt
        self._timer = max(self._timer - dt, 0.0)
        frame = (np.ones if on else np.zeros)((NUM_LEDS, 3), dtype=np.float64)
        return _out(self._gov.apply(frame, self._now))


# --- Autopilot ----------------------------------------------------------------------------

_AP_WINDOW_S = 2.0
_AP_DWELL_S = 8.0
_AP_FADE_S = 1.5
_AP_STATE_EFFECT = {"calm": "lofi", "groove": "emerald_wave", "peak": "beat_comets"}
_AP_CALM_BELOW = 0.30
_AP_PEAK_ABOVE = 0.60
_AP_HYST = 0.05


class AutoPilot(Effect):
    """calm -> lofi, groove -> emerald_wave, peak -> beat_comets, crossfaded over 1.5 s."""
    name = "autopilot"

    def __init__(self):
        self.state = "calm"
        self.current = _AP_STATE_EFFECT[self.state]
        self.fade_from: str | None = None
        self.blend = 1.0                       # weight of the incoming effect while fading
        self.child_frames: tuple[np.ndarray, np.ndarray] | None = None   # (outgoing, incoming)
        self._children = {"lofi": Lofi(), "emerald_wave": EmeraldWave(), "beat_comets": BeatComets()}
        self._since_switch = 0.0
        self._win: deque = deque()             # (dt, flux, crest)

    def on_activate(self) -> None:
        for c in self._children.values():
            c.on_activate()

    def _activity(self) -> float:
        total = sum(w[0] for w in self._win)
        if total <= 0.0:
            return 0.0
        flux = sum(w[0] * w[1] for w in self._win) / total
        crest = sum(w[0] * w[2] for w in self._win) / total
        return 0.6 * flux + 0.4 * crest

    def _wanted(self, act: float) -> str:
        """Next state; the current state's own threshold is shifted by the hysteresis."""
        peak_at = _AP_PEAK_ABOVE - (_AP_HYST if self.state == "peak" else 0.0)
        calm_at = _AP_CALM_BELOW + (_AP_HYST if self.state == "calm" else -_AP_HYST)
        if act > peak_at:
            return "peak"
        if act < calm_at:
            return "calm"
        return "groove"

    def render(self, scene: Scene) -> np.ndarray:
        f = scene.features
        dt = _dt(scene)
        self._since_switch += dt
        self._win.append((dt, float(f.flux), float(f.crest)))
        total = sum(w[0] for w in self._win)
        while len(self._win) > 1 and total - self._win[0][0] >= _AP_WINDOW_S:
            total -= self._win.popleft()[0]

        if self.fade_from is not None and self._since_switch >= _AP_FADE_S:
            self.fade_from, self.blend = None, 1.0
        want = self._wanted(self._activity())
        if want != self.state and self._since_switch >= _AP_DWELL_S:
            old = self.current
            self.state = want
            self.current = _AP_STATE_EFFECT[want]
            self.fade_from, self.blend = old, 0.0
            self._since_switch = 0.0
            self._children[self.current].on_activate()

        if self.fade_from is None:
            self.child_frames = None
            return self._children[self.current].render(scene)
        self.blend = min(self._since_switch / _AP_FADE_S, 1.0)
        a = self._children[self.fade_from].render(scene)
        b = self._children[self.current].render(scene)
        self.child_frames = (a, b)
        return _out((1.0 - self.blend) * a.astype(np.float64) + self.blend * b.astype(np.float64))



EFFECTS: dict[str, Callable[[], Effect]] = {
    "beat_comets": BeatComets,
    "horse_race": HorseRace,
    "acoustic_fountain": AcousticFountain,
    "dual_pingpong": DualPingPong,
    "chase": Chase,
    "heartbeat": Heartbeat,
    "pulse": Pulse,
    "vocal": Vocal,
    "flow": Flow,
    "earthquake": Earthquake,
    "spectrum": Spectrum,
    "lofi": Lofi,
    "vibe_match": VibeMatch,
    "affective_field": AffectiveField,      # legacy key (the old `aurora` alias resolves to it)
    "emerald_wave": EmeraldWave,
    "dual_split": DualSplit,
    "drop_storm": DropStorm,
    "strobe": Strobe,
    "autopilot": AutoPilot,
}

merge_effects(EFFECTS)      # idempotent; keeps registration right whichever module is imported first
