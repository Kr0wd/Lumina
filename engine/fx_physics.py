"""Physics kernels shared by the particle and fluid effects."""
from __future__ import annotations

import math
from collections import deque

import numpy as np

from .config import NUM_LEDS

_LAST = NUM_LEDS - 1


def tail_profile(d, length: float, power: float = 2.4) -> np.ndarray:
    """(1 - d/L)^power for 0 <= d < L, zero elsewhere (including d < 0)."""
    d = np.asarray(d, dtype=np.float64)
    if length <= 0:
        return np.zeros_like(d)
    inside = (d >= 0.0) & (d < length)
    base = np.where(inside, 1.0 - d / length, 0.0)
    return np.where(inside, base ** power, 0.0)


def splat(out: np.ndarray, pos: float, colour, width: float = 1.0) -> None:
    """Max-blend an anti-aliased box of `width` LEDs starting at float `pos`.

    Pixel i covers [i, i + 1); its value is colour * overlap with [pos, pos + width].
    """
    n = out.shape[0]
    if not math.isfinite(pos) or width <= 0:
        return
    lo, hi = pos, pos + width
    i0 = max(int(math.floor(lo)), 0)
    i1 = min(int(math.floor(hi)), n - 1)
    if i1 < i0:
        return
    idx = np.arange(i0, i1 + 1)
    cov = np.clip(np.minimum(idx + 1.0, hi) - np.maximum(idx, lo), 0.0, 1.0)
    col = np.asarray(colour, dtype=np.float64)
    out[i0:i1 + 1] = np.maximum(out[i0:i1 + 1], (cov[:, None] * col).astype(out.dtype))


class Particles:
    def __init__(self, capacity: int):
        n = int(capacity)
        self.capacity = n
        self.pos = np.zeros(n)
        self.vel = np.zeros(n)
        self.mass = np.ones(n)
        self.life = np.full(n, np.inf)
        self.colour = np.ones((n, 3))
        self.alive = np.zeros(n, dtype=bool)
        self._serial = np.zeros(n, dtype=np.int64)
        self._counter = 0

    def spawn(self, pos, vel, mass=1.0, colour=(1.0, 1.0, 1.0), life=math.inf) -> None:
        free = np.flatnonzero(~self.alive)
        i = int(free[0]) if free.size else int(np.argmin(self._serial))
        self._counter += 1
        self._serial[i] = self._counter
        self.pos[i] = pos
        self.vel[i] = vel
        self.mass[i] = max(float(mass), 1e-6)
        self.life[i] = life
        self.colour[i] = colour
        self.alive[i] = True

    def step(self, dt, *, gravity=0.0, drag=0.0, bounds="kill",
             restitution=0.8, vmax=600.0) -> np.ndarray:
        hit = np.zeros(self.capacity, dtype=bool)
        if dt <= 0 or not self.alive.any():
            return np.flatnonzero(hit)
        np.clip(self.vel, -vmax, vmax, out=self.vel)
        peak = float(np.abs(self.vel[self.alive]).max())
        n_sub = max(math.ceil((peak + abs(gravity) * dt) * dt), 1)
        h = dt / n_sub
        for _ in range(n_sub):
            idx = np.flatnonzero(self.alive)  # snapshot: kill shrinks self.alive
            if idx.size == 0:
                break
            v = self.vel[idx]
            acc = gravity - drag * v * np.abs(v) / self.mass[idx]
            v_new = np.clip(v + acc * h, -vmax, vmax)
            if drag > 0.0:  # quadratic drag may not reverse the velocity
                v_new = np.where(v * v_new < 0.0, 0.0, v_new)
            p = self.pos[idx] + v_new * h
            crossed = (p < 0.0) | (p > _LAST)
            if bounds == "bounce":
                lo, hi = p < 0.0, p > _LAST
                p = np.where(lo, -p, p)
                p = np.where(hi, 2.0 * _LAST - p, p)
                p = np.clip(p, 0.0, _LAST)
                v_new = np.where(crossed, -v_new * restitution, v_new)
            elif bounds == "wrap":
                p = np.mod(p, NUM_LEDS)
            self.vel[idx] = v_new
            self.pos[idx] = p
            hit[idx[crossed]] = True
            if bounds not in ("bounce", "wrap"):
                self.alive[idx[crossed]] = False
        live = self.alive
        self.life[live] -= dt
        self.alive &= self.life > 0.0
        return np.flatnonzero(hit)


def advect(field: np.ndarray, velocity, dt: float, wrap: bool = True) -> np.ndarray:
    """Semi-Lagrangian advection along axis 0 with linear interpolation."""
    f = np.asarray(field)
    n = f.shape[0]
    src = np.arange(n, dtype=np.float64) - np.asarray(velocity, dtype=np.float64) * dt
    if wrap:
        src = np.mod(src, n)
    else:
        src = np.clip(src, 0.0, n - 1)
    i0 = np.floor(src).astype(np.int64)
    frac = src - i0
    i1 = i0 + 1
    if wrap:
        i0 %= n
        i1 %= n
    else:
        i0 = np.clip(i0, 0, n - 1)
        i1 = np.clip(i1, 0, n - 1)
    if f.ndim > 1:
        frac = frac.reshape((-1,) + (1,) * (f.ndim - 1))
    return (f[i0] * (1.0 - frac) + f[i1] * frac).astype(f.dtype, copy=False)


class ExpEnvelope:
    def __init__(self, attack_s: float, release_s: float):
        self.attack_s = attack_s
        self.release_s = release_s
        self.value = 0.0

    def update(self, target: float, dt: float) -> float:
        dt = max(float(dt), 0.0)
        tau = self.attack_s if target > self.value else self.release_s
        if dt == 0.0:
            k = 0.0
        else:
            k = 1.0 if tau <= 0 else 1.0 - math.exp(-dt / tau)
        self.value += (target - self.value) * k
        return self.value


class FlashLimiter:
    def __init__(self, max_per_s: int = 3):
        self.max_per_s = max_per_s
        self._times: deque[float] = deque()

    def allow(self, now: float) -> bool:
        while self._times and self._times[0] <= now - 1.0:
            self._times.popleft()
        if len(self._times) >= self.max_per_s:
            return False
        self._times.append(now)
        return True
