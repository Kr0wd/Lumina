import math

import numpy as np
import pytest

from engine.effects import Effect
from engine.fx_physics import (ExpEnvelope, FlashLimiter, Particles, advect,
                               splat, tail_profile)
from tests.fxkit import feat, lum, run


def test_tail_profile_matches_the_spec_curve():
    d = np.array([-1.0, 0.0, 5.0, 10.0, 12.0])
    np.testing.assert_allclose(tail_profile(d, 10.0), [0, 1, 0.5 ** 2.4, 0, 0])


def test_splat_is_subpixel():
    out = np.zeros((148, 3)); splat(out, 10.25, np.array([1.0, 1, 1]))
    assert out[10, 0] == pytest.approx(0.75) and out[11, 0] == pytest.approx(0.25)
    assert out[:10].max() == 0 and out[12:].max() == 0


def test_splat_max_blends_and_clips_edges():
    out = np.zeros((148, 3)); out[10] = 0.9
    splat(out, 10.0, np.array([0.5, 0.5, 0.5]))
    assert out[10, 0] == pytest.approx(0.9)
    edge = np.zeros((148, 3)); splat(edge, -0.5, np.array([1.0, 1, 1]))
    assert edge[0, 0] == pytest.approx(0.5) and edge[1:].max() == 0
    edge = np.zeros((148, 3)); splat(edge, 147.5, np.array([1.0, 1, 1]))
    assert edge[147, 0] == pytest.approx(0.5) and edge[:147].max() == 0


def test_gravity_and_bounce_conserve_restitution():
    p = Particles(4); p.spawn(pos=5.0, vel=-100.0)
    hits = p.step(0.2, bounds="bounce", restitution=0.5)
    assert len(hits) == 1 and p.vel[0] == pytest.approx(50.0, rel=0.05) and 0 <= p.pos[0] < 148


def test_drag_slows_and_large_dt_does_not_tunnel():
    p = Particles(1); p.spawn(pos=0.0, vel=500.0)
    p.step(1.0, drag=0.02, bounds="bounce")
    assert 0 <= p.pos[0] <= 147 and abs(p.vel[0]) < 500


def test_kill_and_wrap_and_overflow():
    p = Particles(2)
    p.spawn(pos=146.0, vel=50.0)
    hits = p.step(0.1, bounds="kill")
    assert list(hits) == [0] and not p.alive[0]
    p.spawn(pos=146.0, vel=50.0)
    p.step(0.1, bounds="wrap")
    assert p.alive[0] and 0 <= p.pos[0] < 148
    q = Particles(2)
    q.spawn(pos=1.0, vel=0.0); q.spawn(pos=2.0, vel=0.0); q.spawn(pos=3.0, vel=0.0)
    assert sorted(q.pos[q.alive]) == [2.0, 3.0]


def test_gravity_accelerates():
    p = Particles(1); p.spawn(pos=100.0, vel=0.0)
    p.step(0.1, gravity=-50.0, bounds="bounce")
    assert p.vel[0] == pytest.approx(-5.0, rel=0.05)


def test_advect_shifts_a_spike_by_v_dt():
    f = np.zeros(148); f[20] = 1.0
    g = advect(f, 40.0, 0.25)
    assert int(np.argmax(g)) == 30


def test_flash_limiter_allows_three_per_second():
    lim = FlashLimiter(3)
    assert [lim.allow(t) for t in (0.0, 0.1, 0.2, 0.3, 1.05)] == [True, True, True, False, True]


def test_exp_envelope_time_constants():
    env = ExpEnvelope(0.008, 0.190)
    assert env.update(1.0, 0.008) == pytest.approx(1 - math.exp(-1), rel=1e-3)


def test_fxkit():
    f = feat(low=0.5)
    assert f.low == 0.5 and not f.is_silent
    assert feat(is_silent=True).is_silent

    class Const(Effect):
        def render(self, scene):
            return np.full((148, 3), 0.5, np.float32)

    frames = run(Const(), 3, features=lambda i: feat(energy=i))
    assert len(frames) == 3 and lum(frames[0]) == pytest.approx(0.5, abs=1e-5)


def test_kill_with_partial_deaths_keeps_survivors():
    p = Particles(4)
    p.spawn(pos=50.0, vel=10.0); p.spawn(pos=147.0, vel=100.0); p.spawn(pos=80.0, vel=-20.0)
    hits = p.step(0.1, bounds="kill")
    assert list(hits) == [1] and list(p.alive[:3]) == [True, False, True]
    assert p.pos[0] == pytest.approx(51.0) and p.vel[0] == pytest.approx(10.0)
    assert p.pos[2] == pytest.approx(78.0) and p.vel[2] == pytest.approx(-20.0)


@pytest.mark.parametrize("bounds", ["bounce", "wrap", "kill"])
def test_stall_frame_stays_bounded(bounds):
    p = Particles(8)
    for i in range(8):
        p.spawn(pos=10.0 + 15 * i, vel=600.0 if i % 2 else -600.0)
    p.step(1.0, gravity=-300.0, drag=0.001, bounds=bounds, vmax=600.0)
    assert np.isfinite(p.pos).all() and np.isfinite(p.vel).all()
    assert (np.abs(p.vel) <= 600.0 + 1e-9).all()
    live = p.alive
    assert ((p.pos[live] >= 0) & (p.pos[live] <= 147)).all()


def test_gravity_drop_rebounds_lower():
    p = Particles(1); p.spawn(pos=20.0, vel=0.0)
    hit = False; peak_after = 0.0
    for _ in range(80):
        if len(p.step(0.025, gravity=-100.0, bounds="bounce", restitution=0.5)):
            hit = True
        elif hit:
            peak_after = max(peak_after, p.pos[0])
    assert hit and 0 < peak_after < 20.0


def test_envelope_zero_tau_and_negative_dt_do_not_move():
    env = ExpEnvelope(0.0, 0.0)
    assert env.update(1.0, 0.0) == 0.0 and env.update(1.0, -1.0) == 0.0
    assert env.update(1.0, 0.025) == 1.0


def test_advect_keeps_dtype():
    f = np.zeros((148, 3), np.float32)
    assert advect(f, 5.0, 0.1).dtype == np.float32
