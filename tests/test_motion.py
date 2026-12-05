import math

import numpy as np
import pytest

from engine.motion import AsymmetricSmoother, PhaseAccumulator, ease_in_out_cubic, noise1d


def test_phase_is_frame_rate_independent():
    a, b = PhaseAccumulator(), PhaseAccumulator()
    for _ in range(40): a.advance(3.0, 1/40)
    for _ in range(20): b.advance(3.0, 1/20)
    assert a.phase == pytest.approx(b.phase, abs=1e-9)
    assert 0 <= a.phase < 2 * math.pi


def test_smoother_time_constants():
    s = AsymmetricSmoother()
    assert s.update(1.0, 0.015) == pytest.approx(1 - math.exp(-1), abs=1e-6)
    d = AsymmetricSmoother(value=1.0)
    assert d.update(0.0, 0.250) == pytest.approx(math.exp(-1), abs=1e-6)


def test_smoother_settles_same_at_any_hop():
    a, b = AsymmetricSmoother(), AsymmetricSmoother()
    for _ in range(40): a.update(1.0, 0.0025)
    for _ in range(2): b.update(1.0, 0.05)
    assert a.value == pytest.approx(b.value, abs=1e-6)


def test_noise_is_bounded_continuous_and_periodic():
    x = np.linspace(0, 512, 20001)
    n = noise1d(x)
    assert n.min() >= -1 and n.max() <= 1 and abs(n.mean()) < 0.1
    assert np.abs(np.diff(n)).max() < 0.05
    assert noise1d(np.array([3.3]))[0] == pytest.approx(noise1d(np.array([3.3 + 256]))[0])


def test_ease_endpoints():
    assert ease_in_out_cubic(0.0) == 0 and ease_in_out_cubic(1.0) == 1 and ease_in_out_cubic(0.5) == 0.5
