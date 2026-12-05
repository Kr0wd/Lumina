"""dt-based motion primitives and Perlin gradient noise.

Everything here integrates elapsed seconds, never a fixed step per frame.
"""
import functools
import math

import numpy as np

from engine.config import TAU_ATTACK_S, TAU_DECAY_S


class PhaseAccumulator:
    """Wrapped phase that advances by omega * dt."""

    def __init__(self, period: float = 2 * math.pi, phase: float = 0.0):
        self.period = period
        self.phase = phase % period

    def advance(self, omega: float, dt: float) -> float:
        self.phase = (self.phase + omega * dt) % self.period
        return self.phase


class AsymmetricSmoother:
    """One-pole smoother with separate attack (rising) and decay (falling) constants."""

    def __init__(self, tau_attack: float = TAU_ATTACK_S, tau_decay: float = TAU_DECAY_S,
                 value: float = 0.0):
        self.tau_attack = tau_attack
        self.tau_decay = tau_decay
        self.value = value

    def update(self, target: float, dt: float) -> float:
        tau = self.tau_attack if target > self.value else self.tau_decay
        alpha = 1.0 - math.exp(-dt / tau) if tau > 0 else 1.0
        self.value += (target - self.value) * alpha
        return self.value


def ease_in_out_cubic(t):
    """Cubic ease-in-out on [0, 1]; works on scalars and arrays."""
    a = np.asarray(t, dtype=np.float64)
    out = np.where(a < 0.5, 4.0 * a ** 3, 1.0 - (-2.0 * a + 2.0) ** 3 / 2.0)
    return float(out) if out.ndim == 0 else out


# Raw 1-D Perlin output with gradients in [-1, 1] stays within +-0.5. Scaling by 1.4 (not 2.0)
# keeps the output inside [-1, 1] and the slope gentle enough to stay smooth when sampled
# at LED spacing, at the cost of rarely reaching exactly +-1.
_NOISE_SCALE = 1.4


@functools.lru_cache(maxsize=32)
def _gradients(seed: int, period: int) -> np.ndarray:
    grads = np.random.default_rng(seed).uniform(-1.0, 1.0, period)
    grads.setflags(write=False)
    return grads


def noise1d(x: np.ndarray, seed: int = 0, period: int = 256) -> np.ndarray:
    """Seeded 1-D Perlin gradient noise, periodic every `period` units.

    Output is nominally [-1, 1] but in practice reaches only about +-0.65.
    """
    grads = _gradients(seed, period)
    x = np.asarray(x, dtype=np.float64)
    x0 = np.floor(x)
    f = x - x0
    i0 = x0.astype(np.int64) % period
    i1 = (i0 + 1) % period
    u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0)
    a = grads[i0] * f
    b = grads[i1] * (f - 1.0)
    return (a + u * (b - a)) * _NOISE_SCALE
