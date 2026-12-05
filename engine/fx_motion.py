"""Custom effects: motion streams. 65 fluid and kinetic effects.

Motion runs on its own clock (dt * speed); music only nudges it through energy. Colour
always comes from `self.palette.sample(pos)` (see engine.fx_audio.PaletteFx).
"""
from __future__ import annotations

import math
from typing import Callable

import numpy as np

from engine.effects import Effect, merge_effects
from engine.fx_ambient import (MID, POS, N, PaletteFx, Swarm, X, blob, fv, lap_n, lap_p, noise, substeps,
                               weighted_blobs)


def _push(f) -> float:
    """Music nudge: 1.0 in silence, up to 1.6 at full energy."""
    return 1.0 + 0.6 * fv(f.energy)


class _Motion(PaletteFx):
    """Adds self.m: motion time, the integral of dt * music nudge (no jumps when energy moves)."""

    m = 0.0

    def advance(self, f) -> None:
        self.m = (self.m + self.dt * _push(f)) % 1.0e4


class PerlinDrift(_Motion):
    """Two-octave Perlin field drifting along the strip."""
    name = "mo_perlin_drift"

    def setup(self):
        self.x = 0.0

    def step(self, f):
        self.x += 0.6 * _push(f) * self.dt
        u = noise(X / 22.0 - self.x, 3) + 0.5 * noise(X / 9.0 + 17.0 - 1.7 * self.x, 4)
        return self.shade(POS + 0.35 * u, 0.25 + 0.75 * np.clip(u + 0.5, 0, 1))


class ShearLayers(_Motion):
    """Two noise layers sliding past each other; light where they overlap."""
    name = "mo_shear_layers"

    def step(self, f):
        s = self.m
        a = np.clip(noise(X / 16.0 - 0.8 * s, 5) * 2 + 0.5, 0, 1)
        b = np.clip(noise(X / 16.0 + 0.8 * s + 40.0, 6) * 2 + 0.5, 0, 1)
        return self.shade(POS * 0.5 + 0.5 * a - 0.25 * b, np.maximum(a, b) * (0.35 + 0.65 * a * b))


class SineTraverse(_Motion):
    """A raised-cosine band travelling end to end, carrying the gradient with it."""
    name = "mo_sine_traverse"

    def setup(self):
        self.x = 0.0

    def step(self, f):
        self.x = (self.x + 35.0 * _push(f) * self.dt) % (N + 40)
        d = X - (self.x - 20.0)
        lv = np.where(np.abs(d) < 20, 0.5 + 0.5 * np.cos(np.pi * d / 20.0), 0.0)
        return self.shade(POS, 0.06 + 0.94 * lv)


class Solitons(_Motion):
    """KdV solitons: sech^2 pulses whose speed is proportional to their height."""
    name = "mo_solitons"

    def setup(self):
        self.amp = np.array([1.0, 0.6, 0.35])
        self.x = np.array([10.0, 50.0, 100.0])

    def step(self, f):
        self.x = (self.x + 40.0 * self.amp * _push(f) * self.dt) % (N + 30)
        w = 5.0 / np.sqrt(self.amp)
        d = X[:, None] - (self.x[None, :] - 15.0)
        lv = (self.amp[None, :] / np.cosh(d / w[None, :]) ** 2).sum(1)
        return self.shade(POS + 0.2 * lv, np.clip(lv, 0, 1))


class ParticleFountain(_Motion):
    """A continuous fountain from the centre: droplets arc out and fall back."""
    name = "mo_particle_fountain"

    def setup(self):
        self.s = Swarm(64)
        self.acc = 0.0

    def step(self, f):
        self.acc += 18.0 * _push(f) * self.dt
        while self.acc >= 1.0:
            self.acc -= 1.0
            side = 1.0 if self.rng.random() < 0.5 else -1.0
            self.s.spawn(MID, side * self.rng.uniform(25, 60), 2.5, self.rng.random())
        self.s.step(self.dt, drag=0.9)
        m, k = self.s.alive()
        lv = weighted_blobs(self.s.p[m], 1.5, k ** 1.5)
        return self.shade(POS * 0.6 + np.abs(X - MID) / N, np.clip(lv, 0, 1))


class CometTrain(_Motion):
    """Evenly spaced comets on a loop, each with a power-law tail."""
    name = "mo_comet_train"

    def setup(self):
        self.x = 0.0

    def step(self, f):
        self.x = (self.x + 30.0 * _push(f) * self.dt) % 37.0
        d = (self.x - X) % 37.0
        lv = (1.0 - np.clip(d / 18.0, 0, 1)) ** 2.4
        return self.shade(POS, lv)


class BouncingBalls(_Motion):
    """Balls under gravity bouncing off LED 0 with restitution 0.9, relaunched when spent."""
    name = "mo_bouncing_balls"

    def setup(self):
        self.p = np.array([40.0, 80.0, 120.0])
        self.v = np.zeros(3)
        self.hue = np.array([0.1, 0.45, 0.8])

    def step(self, f):
        g = -120.0 * _push(f)
        self.v += g * self.dt
        self.p += self.v * self.dt
        low = self.p < 0
        self.p[low] = -self.p[low]
        self.v[low] = -self.v[low] * 0.9
        spent = low & (np.abs(self.v) < 15)
        self.v[spent] = self.rng.uniform(110, 150, spent.sum())
        self.p = np.minimum(self.p, N - 1.0)
        lv, hue = _mix(self.p, 2.0, 1.0, self.hue)
        return self.shade(np.where(lv > 1e-6, hue, 0.5) + 0.1 * POS, np.clip(lv, 0, 1))


class BreakingWave(_Motion):
    """Sawtooth wave train that steepens toward its crest, like surf."""
    name = "mo_breaking_wave"

    def step(self, f):
        ph = (X / 30.0 - 0.7 * self.m) % 1.0
        lv = ph ** 3.0
        return self.shade(POS + 0.2 * ph, lv)


class VortexStreet(_Motion):
    """Karman vortex street: blobs shed alternately and advected downstream."""
    name = "mo_vortex_street"

    def step(self, f):
        s = 20.0 * self.m
        x = (np.arange(8) * 20.0 + s) % (N + 20) - 10
        sign = np.where(np.arange(8) % 2, 1.0, -1.0)            # alternate spin per vortex
        lv = weighted_blobs(x, 5.0, 0.9)
        spin = weighted_blobs(x, 5.0, sign)
        return self.shade(POS + 0.15 * spin, np.clip(lv, 0, 1))


class LavaConvection(_Motion):
    """Hot blobs rising and cooling: buoyant plumes on a slow noise field."""
    name = "mo_lava_convection"

    def step(self, f):
        s = 0.25 * self.m
        u = noise(X / 30.0 - s, 7) + 0.6 * noise(X / 12.0 - 2.3 * s + 9.0, 8)
        heat = np.clip(u * 1.6 + 0.5, 0, 1)
        return self.shade(0.1 + 0.8 * heat, 0.15 + 0.85 * heat ** 1.5)


class DualConveyor(_Motion):
    """Two belts running in opposite directions, interleaved by noise."""
    name = "mo_dual_conveyor"

    def step(self, f):
        s = self.m
        a = 0.5 + 0.5 * np.sin(2 * np.pi * (X / 24.0 - 0.6 * s))
        b = 0.5 + 0.5 * np.sin(2 * np.pi * (X / 24.0 + 0.6 * s))
        mix = np.clip(noise(X / 40.0 + 0.1 * s, 10) * 2 + 0.5, 0, 1)
        col = self.sample(POS) * (a * mix)[:, None] + self.sample(1.0 - POS) * (b * (1 - mix))[:, None]
        return col


class SpringChain(_Motion):
    """Mass-spring chain with random impulses: waves travel and reflect off the ends."""
    name = "mo_spring_chain"

    def setup(self):
        self.y = np.zeros(N)
        self.v = np.zeros(N)

    def step(self, f):
        if self.rng.random() < 1.0 - math.exp(-1.2 * _push(f) * self.dt):
            self.v += 2.0 * blob(self.rng.uniform(0, N), 3.0)
        sub = max(1, int(math.ceil(self.dt / 0.01)))
        h = self.dt / sub
        for _ in range(sub):
            lap = np.empty(N)
            lap[1:-1] = self.y[2:] + self.y[:-2] - 2 * self.y[1:-1]
            lap[0], lap[-1] = self.y[1] - self.y[0], self.y[-2] - self.y[-1]
            self.v += (900.0 * lap - 2.0 * self.v) * h
            self.y = np.clip(self.y + self.v * h, -1.5, 1.5)
        return self.shade(POS + 0.3 * self.y, 0.12 + 0.88 * np.clip(np.abs(self.y), 0, 1))


class GradientScroll(_Motion):
    """The full palette gradient, scrolling."""
    name = "mo_gradient_scroll"

    def setup(self):
        self.x = 0.0

    def step(self, f):
        self.x = (self.x + 0.08 * _push(f) * self.dt) % 1.0
        return self.shade(POS + self.x, 1.0)


class Scanner(_Motion):
    """Eased ping-pong scanner with a fading wake."""
    name = "mo_scanner"

    def setup(self):
        self.trail = np.zeros(N)

    def step(self, f):
        ph = (0.35 * self.m) % 2.0
        ph = ph if ph < 1 else 2 - ph
        e = ph * ph * (3 - 2 * ph)
        self.trail = np.maximum(self.trail * math.exp(-5.0 * self.dt), blob(e * (N - 1), 2.5))
        return self.shade(POS, self.trail)


class Interference(_Motion):
    """Two counter-propagating waves of slightly different wavelength beat against each other."""
    name = "mo_interference"

    def step(self, f):
        s = self.m
        w = np.sin(2 * np.pi * (X / 20.0 - 0.5 * s)) + np.sin(2 * np.pi * (X / 23.0 + 0.4 * s))
        lv = (w / 2.0) ** 2
        return self.shade(POS + 0.1 * w, lv)


class RainStreaks(_Motion):
    """Droplets falling toward LED 0 at terminal velocity, with short streaks."""
    name = "mo_rain_streaks"

    def setup(self):
        self.s = Swarm(24)

    def step(self, f):
        if self.rng.random() < 1.0 - math.exp(-6.0 * _push(f) * self.dt):
            self.s.spawn(N + 2.0, -self.rng.uniform(40, 90), 5.0, self.rng.random())
        self.s.step(self.dt)
        m, _ = self.s.alive()
        lv = np.zeros(N)
        for p in self.s.p[m]:
            d = X - p
            lv += np.where(d >= 0, (1 - np.clip(d / 10.0, 0, 1)) ** 2, 0.0)
        return self.shade(POS, np.clip(lv, 0, 1))


class FireflySwarm(_Motion):
    """Fireflies wander on noise paths and blink on their own slow cycles."""
    name = "mo_firefly_swarm"

    def setup(self):
        self.base = self.rng.uniform(0, N, 12)
        self.ph = self.rng.uniform(0, 2 * np.pi, 12)
        self.hue = self.rng.random(12)

    def step(self, f):
        s = 0.3 * self.m
        x = np.clip(self.base + 20.0 * noise(s + np.arange(12) * 13.0, 11), 0, N - 1)
        k = np.clip(np.sin(self.t * 1.3 + self.ph), 0, 1) ** 2
        lv, hue = _mix(x, 1.6, k, self.hue)          # one palette lookup, with the shared floor
        return self.shade(np.where(lv > 1e-6, hue, 0.5), np.clip(lv, 0, 1))


class TidalFlow(_Motion):
    """The gradient sloshes back and forth like a tide."""
    name = "mo_tidal_flow"

    def step(self, f):
        off = 0.25 * math.sin(0.4 * self.m)
        crest = 0.5 + 0.5 * np.sin(2 * np.pi * (POS * 2.0 + off * 4.0))
        return self.shade(POS + off, 0.3 + 0.7 * crest)


class KelvinHelmholtz(_Motion):
    """Shear-layer roll-up: a noise field displaced by a travelling sinusoid."""
    name = "mo_kelvin_helmholtz"

    def step(self, f):
        s = self.m
        disp = 6.0 * np.sin(2 * np.pi * (X / 30.0 - 0.3 * s))
        u = noise((X + disp) / 14.0 - 0.5 * s, 12)
        return self.shade(POS + 0.3 * u, np.clip(0.5 + 1.6 * u, 0.05, 1))


class RibbonTwist(_Motion):
    """A twisted ribbon: brightness is the visible face, cos of a rotating helix."""
    name = "mo_ribbon_twist"

    def step(self, f):
        th = 2 * np.pi * (X / 50.0) - 1.5 * self.m
        face = np.cos(th)
        return self.shade(np.where(face >= 0, POS, 1.0 - POS), 0.1 + 0.9 * np.abs(face) ** 1.5)


class MeteorStream(_Motion):
    """Meteors of random speed with long glowing wakes that slowly cool."""
    name = "mo_meteor_stream"

    def setup(self):
        self.glow = np.zeros(N)
        self.s = Swarm(6)

    def step(self, f):
        if self.rng.random() < 1.0 - math.exp(-0.9 * _push(f) * self.dt):
            self.s.spawn(N + 2.0, -self.rng.uniform(30, 80), 5.0, 0)
        self.s.step(self.dt)
        m, _ = self.s.alive()
        self.glow *= math.exp(-2.5 * self.dt)
        for p in self.s.p[m]:
            self.glow = np.maximum(self.glow, blob(p, 1.3))
        return self.shade(POS, self.glow)


class PulseTrain(_Motion):
    """Evenly timed pulses emitted from LED 0, each a little further along the gradient."""
    name = "mo_pulse_train"

    def step(self, f):
        s = self.m
        x = (s * 45.0 - np.arange(6) * 30.0) % 180.0
        lv = weighted_blobs(x, 4.0, 1.0)
        return self.shade(POS, np.clip(lv, 0, 1))


class DiffusionBloom(_Motion):
    """Heat spots dropped at random diffuse outward (explicit heat equation)."""
    name = "mo_diffusion_bloom"

    def setup(self):
        self.u = np.zeros(N)

    def step(self, f):
        if self.rng.random() < 1.0 - math.exp(-1.5 * _push(f) * self.dt):
            self.u[self.rng.integers(0, N)] += 6.0
        sub = max(1, int(math.ceil(self.dt / 0.02)))
        for _ in range(sub):
            lap = np.roll(self.u, 1) + np.roll(self.u, -1) - 2 * self.u
            self.u = np.clip(self.u + 0.4 * min(self.dt / sub / 0.02, 1.0) * lap, 0, 6)
            self.u *= math.exp(-0.25 * self.dt / sub)
        return self.shade(POS + 0.1 * self.u, np.clip(self.u, 0, 1))


class OrbitalBeads(_Motion):
    """Beads orbiting the strip loop at Kepler-like speeds (inner fast, outer slow)."""
    name = "mo_orbital_beads"

    def setup(self):
        self.ang = self.rng.uniform(0, 1, 7)
        self.w = 0.35 / np.arange(1, 8) ** 0.5

    def step(self, f):
        self.ang = (self.ang + self.w * _push(f) * self.dt) % 1.0
        c = self.ang * N
        centres = np.concatenate([c, c - N, c + N])           # wrap the loop
        lv, hue = _mix(centres, 2.0, 1.0, np.tile(np.arange(7) / 7.0, 3))
        return self.shade(np.where(lv > 1e-6, hue, 0.5), np.clip(lv, 0, 1))


class ChromaticWavefront(_Motion):
    """Palette carried by a drift plus a travelling compression wave (wavefronts bunch colour)."""
    name = "mo_chromatic_wavefront"

    def setup(self):
        self.x = 0.0

    def step(self, f):
        self.x = (self.x + _push(f) * self.dt) % 1000.0
        ph = 0.12 * self.x + 0.08 * np.sin(2 * np.pi * (2.0 * POS - 0.3 * self.x))
        return self.shade(POS + ph, 0.85)


# --- 26-35 conservative and dispersive simulations ---------------------------------------------

class KdvOvertake(_Motion):
    """The exact KdV two-soliton solution u = 2 (ln tau)_xx, tau = 1 + e1 + e2 + A e1 e2,
    A = ((k1 - k2) / (k1 + k2))^2: the taller, faster soliton catches the shorter one, they merge,
    and both emerge unchanged but displaced, the fast one forward and the slow one back."""
    name = "mo_kdv_overtake"
    S = 6.0             # LEDs per KdV length unit
    EDGE = (N / 2.0) / 6.0 + 2.5

    def setup(self):
        self._new()

    def _new(self):
        self.k1 = self.rng.uniform(1.0, 1.4)
        self.k2 = self.k1 * self.rng.uniform(0.45, 0.7)
        self.xc = self.rng.uniform(-3.0, 5.0)           # where they meet
        self.ts = (-self.EDGE - self.xc) / self.k2 ** 2   # the slow one just off the left end

    def step(self, f):
        self.ts += 3.0 * _push(f) * self.dt
        if self.xc + self.k2 ** 2 * self.ts > self.EDGE:
            self._new()
        k1, k2 = self.k1, self.k2
        xs = (X - MID) / self.S - self.xc
        e1 = np.exp(np.clip(k1 * xs - k1 ** 3 * self.ts, -80, 80))
        e2 = np.exp(np.clip(k2 * xs - k2 ** 3 * self.ts, -80, 80))
        a = ((k1 - k2) / (k1 + k2)) ** 2
        e12 = a * e1 * e2
        tau = 1.0 + e1 + e2 + e12
        tx = k1 * e1 + k2 * e2 + (k1 + k2) * e12
        txx = k1 * k1 * e1 + k2 * k2 * e2 + (k1 + k2) ** 2 * e12
        u = np.clip(2.0 * (tau * txx - tx * tx) / (tau * tau) / (0.5 * k1 * k1), 0.0, 1.0)
        return self.shade(0.1 + 0.25 * POS + 0.6 * u, 0.04 + 0.96 * u)


class CherenkovWake(_Motion):
    """A charged particle crosses a medium whose refractive index n(x) wanders. Where beta n > 1 it
    outruns its own light and radiates (Frank-Tamm: I ~ 1 - 1 / (beta n)^2): the wavelets pile into
    a trailing shock; where beta n < 1 it slips through dark."""
    name = "mo_cherenkov_wake"
    C0 = 70.0           # vacuum light speed, LEDs per second
    EVERY = 0.02
    CAP = 48

    def setup(self):
        self.x, self.dir, self.clock = 0.0, 1.0, 0.0
        self.ex, self.age, self.ec, self.ei = np.zeros(0), np.zeros(0), np.zeros(0), np.zeros(0)

    def _index(self, x):
        return 1.25 + 0.35 * noise(np.atleast_1d(x) / 35.0 + 0.05 * self.t, 41)

    def step(self, f):
        beta = 0.78 + 0.17 * math.sin(0.21 * self.t) + 0.04 * fv(f.energy)
        self.x += self.dir * beta * self.C0 * self.dt
        if self.x > N - 1.0:
            self.x, self.dir = N - 1.0, -1.0
        elif self.x < 0.0:
            self.x, self.dir = 0.0, 1.0
        n_here = float(self._index(self.x)[0])
        inten = max(0.0, 1.0 - 1.0 / (beta * n_here) ** 2)
        self.clock += self.dt
        k = int(self.clock / self.EVERY)
        self.clock -= k * self.EVERY
        for _ in range(min(k, 6)):
            self.ex = np.append(self.ex, self.x)[-self.CAP:]
            self.age = np.append(self.age, 0.0)[-self.CAP:]
            self.ec = np.append(self.ec, self.C0 / n_here)[-self.CAP:]
            self.ei = np.append(self.ei, inten)[-self.CAP:]
        self.age = self.age + self.dt
        keep = self.age < 0.6
        self.ex, self.age, self.ec, self.ei = (a[keep] for a in (self.ex, self.age, self.ec, self.ei))
        r = self.ec * self.age
        a = 2.2 * self.ei * np.exp(-self.age / 0.25)
        wake = weighted_blobs(np.concatenate((self.ex + r, self.ex - r)), 1.6, np.concatenate((a, a)))
        core = blob(self.x, 1.2) * (0.35 + 0.6 * min(1.0, 4.0 * inten))
        tot = wake + core
        return self.shade((0.62 * wake + 0.95 * core) / (tot + 1e-6), tot)


class AlfvenWaves(_Motion):
    """Transverse Alfven waves on a magnetic field line, u_tt = d/dx (vA^2 du/dx), with
    vA = B / sqrt(rho): density clumps drifting along the line slow and partly reflect the waves.
    Driven at the left footpoint, absorbed by a sponge at the right."""
    name = "mo_alfven_waves"

    def setup(self):
        self.u, self.v = np.zeros(N), np.zeros(N)
        self.ph = 0.0
        self.sponge = 6.0 * np.clip((X - (N - 25.0)) / 25.0, 0, 1) ** 2

    def step(self, f):
        rho = 1.0 + 1.6 * np.clip(noise(X / 22.0 - 0.06 * self.m, 43) + 0.4, 0, None)
        va2 = (34.0 * _push(f)) ** 2 / rho
        c2 = 0.5 * (va2[1:] + va2[:-1])
        n, h = substeps(self.dt, 0.8 / math.sqrt(float(va2.max())), 12)
        acc = np.zeros(N)
        for _ in range(n):
            self.ph += h * 2.0 * math.pi * (0.9 + 0.4 * math.sin(0.13 * self.t))
            flux = c2 * np.diff(self.u)
            acc[1:-1] = flux[1:] - flux[:-1]
            acc[-1] = -flux[-1]
            self.v += h * (acc - self.sponge * self.v)
            self.u += h * self.v
            self.u[0] = 0.8 * math.sin(self.ph) * (0.6 + 0.4 * math.sin(0.05 * self.t))
        u = self.u
        return self.shade(0.45 + 0.35 * np.tanh(u) + 0.15 * (rho - 1.0) / 1.6, 0.05 + 0.9 * np.clip(np.abs(u), 0, 1))


class MarangoniFilm(_Motion):
    """Marangoni spreading on a thin liquid film: surfactant lowers the surface tension, the
    tension gradient drags the surface (u = -beta h dG/dx), so each drop spreads with a sharp front
    and shoves a thickened rim ahead of it. Colour is thin-film interference of the thickness."""
    name = "mo_marangoni_film"

    def setup(self):
        self.h = np.ones(N)
        self.g = np.zeros(N)
        self.clock = 0.0

    def step(self, f):
        self.clock -= self.dt
        if self.clock <= 0.0:
            self.clock = self.rng.uniform(2.5, 5.0) / _push(f)
            self.g += 1.2 * blob(self.rng.uniform(0.0, N), 3.0)
        n, hh = substeps(self.dt, 0.04, 16)
        h, g = self.h, self.g
        for _ in range(n):                              # conservative fluxes at faces i + 1/2
            gr, hr = np.roll(g, -1), np.roll(h, -1)
            hf = 0.5 * (h + hr)
            us = -20.0 * hf * (gr - g)
            fg = us * 0.5 * (g + gr) - 6.0 * (gr - g)
            fh = 0.5 * us * hf - 2.0 * (hr - h)
            g -= hh * (fg - np.roll(fg, 1))
            h -= hh * (fh - np.roll(fh, 1))
        g *= math.exp(-0.08 * self.dt)
        np.clip(h, 0.2, 3.0, out=h)
        np.clip(g, 0.0, 3.0, out=g)
        opt = 1.6 * h + 0.03 * self.m
        return self.shade(0.5 * opt, 0.2 + 0.7 * np.sin(np.pi * opt) ** 2)


class QuantumTunnel(_Motion):
    """Split-step Fourier Schrodinger equation (hbar = m = 1, dx = 1 LED): a Gaussian wave packet
    meets a barrier close to its own energy and splits into transmitted and reflected parts.
    Brightness is |psi|^2, colour is the phase arg(psi), the barrier glows faintly."""
    name = "mo_quantum_tunnel"
    RATE = 22.0

    def setup(self):
        k = 2.0 * np.pi * np.fft.fftfreq(N)
        self.kin = 0.5 * k * k
        edge = np.minimum(X, N - 1.0 - X)
        self.absorb = np.where(edge < 12.0, np.exp(-0.06 * ((12.0 - edge) / 12.0) ** 2), 1.0)
        self._launch()

    def _launch(self):
        rng = self.rng
        k0 = rng.uniform(0.9, 1.3) * (1.0 if rng.random() < 0.5 else -1.0)
        x0 = 22.0 if k0 > 0 else N - 23.0
        psi = np.exp(-((X - x0) / 12.0) ** 2 + 1j * k0 * X)
        self.psi = psi / math.sqrt(float((np.abs(psi) ** 2).sum()))
        self.vmax = 0.5 * k0 * k0 * rng.uniform(0.85, 1.25)
        c, w = MID + rng.uniform(-10.0, 10.0), rng.uniform(3.0, 7.0)
        self.pot = self.vmax * 0.5 * (np.tanh((X - c + w / 2) / 0.8) - np.tanh((X - c - w / 2) / 0.8))
        self.peak = float((np.abs(self.psi) ** 2).max())
        self.age = 0.0

    def step(self, f):
        n, h = substeps(self.dt * self.RATE * _push(f), 0.6, 8)
        if n:
            half = np.exp(-0.5j * h * self.pot)
            kin = np.exp(-1j * h * self.kin)
            for _ in range(n):
                self.psi = half * np.fft.ifft(kin * np.fft.fft(half * self.psi)) * self.absorb
        self.age += self.dt
        rho = np.abs(self.psi) ** 2
        if rho.sum() < 0.05 or self.age > 10.0:
            self._launch()
            rho = np.abs(self.psi) ** 2
        lv = 0.03 + 0.95 * np.clip(rho / self.peak, 0, 1) ** 0.6 + 0.12 * self.pot / self.vmax
        return self.shade(np.angle(self.psi) / (2.0 * math.pi) + 0.5, lv)


class BurgersShocks(_Motion):
    """The viscous Burgers equation u_t + (u^2 / 2)_x = nu u_xx on a ring (conservative Rusanov
    flux): smooth swells steepen into shocks that run, collide and merge, dissipating energy;
    occasional random stirring keeps feeding it. Shock fronts glow, flow speed sets the colour."""
    name = "mo_burgers_shocks"
    NU = 0.3

    def setup(self):
        self.u = np.zeros(N)
        self.clock = 0.0

    def _stir(self, amp):
        for m in self.rng.choice(np.arange(1, 5), 2, replace=False):
            self.u += amp * self.rng.uniform(0.5, 1.0) / m * np.sin(2 * np.pi * m * X / N + self.rng.uniform(0, 2 * np.pi))

    def step(self, f):
        self.clock -= self.dt
        if self.clock <= 0.0:
            self.clock = self.rng.uniform(4.0, 7.0)
            self._stir(14.0 * _push(f))
        u = self.u
        n, h = substeps(self.dt, 0.6 / max(1.0, float(np.abs(u).max())), 16)
        for _ in range(n):
            ur = np.roll(u, -1)
            fl = 0.25 * (u * u + ur * ur) - (0.5 * np.maximum(np.abs(u), np.abs(ur)) + self.NU) * (ur - u)
            u -= h * (fl - np.roll(fl, 1))
        np.clip(u, -45.0, 45.0, out=u)
        grad = np.abs(np.roll(u, -1) - u)
        return self.shade(0.5 + 0.4 * np.tanh(u / 18.0),
                          0.06 + 0.25 * np.clip(np.abs(u) / 25.0, 0, 1) + 0.75 * np.clip(grad / 6.0, 0, 1))


class ElasticCradle(_Motion):
    """Seven beads of different mass on a frictionless wire between elastic walls. Every contact
    is a perfectly elastic 1-D collision, v1' = ((m1 - m2) v1 + 2 m2 v2) / (m1 + m2): momentum and
    kinetic energy are conserved exactly, so heavy beads shove light ones and light ones rebound."""
    name = "mo_elastic_cradle"
    B = 7

    def setup(self):
        self.m = self.rng.uniform(0.6, 3.0, self.B)
        self.r = 1.2 + 1.1 * np.sqrt(self.m)
        self.x = np.linspace(12.0, N - 13.0, self.B)
        self.v = self.rng.uniform(-45.0, 45.0, self.B)
        self.sx, self.sa = np.zeros(0), np.zeros(0)

    def step(self, f):
        n, h = substeps(self.dt * _push(f), 0.004, 40)
        m, r = self.m, self.r
        for _ in range(n):
            self.x += h * self.v
            lo, hi = self.x - r < 0.0, self.x + r > N - 1.0
            self.x[lo], self.v[lo] = r[lo], np.abs(self.v[lo])
            self.x[hi], self.v[hi] = N - 1.0 - r[hi], -np.abs(self.v[hi])
            gap = (self.x[1:] - r[1:]) - (self.x[:-1] + r[:-1])
            for i in np.flatnonzero((gap < 0.0) & (self.v[:-1] > self.v[1:])):
                m1, m2, v1, v2 = m[i], m[i + 1], self.v[i], self.v[i + 1]
                self.v[i] = ((m1 - m2) * v1 + 2.0 * m2 * v2) / (m1 + m2)
                self.v[i + 1] = ((m2 - m1) * v2 + 2.0 * m1 * v1) / (m1 + m2)
                self.sx = np.append(self.sx, self.x[i] + r[i])[-12:]
                self.sa = np.append(self.sa, min(0.8, (v1 - v2) / 60.0))[-12:]
        self.sa = self.sa * math.exp(-self.dt / 0.15)
        beads = weighted_blobs(self.x, 0.8 * r, 0.85)
        sparks = weighted_blobs(self.sx, 1.0, self.sa)
        tone = 0.1 + 0.8 * (m - 0.6) / 2.4
        body = np.exp(-((X[:, None] - self.x[None, :]) / (0.8 * r[None, :])) ** 2)
        pos = (body * tone[None, :]).sum(1) / (body.sum(1) + 1e-6)
        tot = beads + sparks
        return self.shade((pos * beads + 0.95 * sparks) / (tot + 1e-6), tot)


class TrafficJams(_Motion):
    """Bando optimal-velocity car following on a ring road: each car relaxes toward the speed its
    headway allows, dv/dt = a (V(gap) - v). Above the stability limit (a < 2 V') small disturbances
    grow into stop-and-go jams that travel backwards while the cars drive forwards."""
    name = "mo_traffic_jams"
    M = 22

    def setup(self):
        self.x = np.linspace(0.0, N, self.M, endpoint=False) + self.rng.normal(0.0, 0.4, self.M)
        self.v = np.full(self.M, 12.0)
        self.acc = np.zeros(self.M)

    @staticmethod
    def _ov(gap):
        return 15.0 * (np.tanh((gap - 6.0) / 2.0) + math.tanh(3.0))

    def step(self, f):
        n, h = substeps(self.dt * _push(f), 0.03, 16)
        for _ in range(n):
            gap = np.mod(np.roll(self.x, -1) - self.x, N)
            self.acc = 1.6 * (self._ov(gap) - self.v)
            self.v = np.clip(self.v + h * self.acc, 0.0, np.maximum(gap - 1.0, 0.0) / 0.25)
            self.x = np.mod(self.x + h * self.v, N)
        brake = np.clip(-self.acc / 30.0, 0, 1)
        cent = np.concatenate((self.x, self.x - N, self.x + N))
        wt = np.tile(0.5 + 0.5 * brake, 3)
        tone = np.tile(0.05 + 0.6 * np.clip(self.v / 30.0, 0, 1), 3)
        g = np.exp(-((X[:, None] - cent[None, :]) / 1.5) ** 2) * wt[None, :]
        lv = g.sum(1)
        return self.shade((g * tone[None, :]).sum(1) / (lv + 1e-6), lv)


class DamBreak(_Motion):
    """1-D shallow-water (Saint-Venant) equations with a Rusanov finite-volume flux: a released
    water column runs out as a bore (a moving hydraulic jump), reflects off the walls and
    sloshes. Height sets brightness; supercritical flow (Froude > 1) turns to white water."""
    name = "mo_dam_break"
    G = 900.0           # so c = sqrt(g h) = 30 LEDs per second at rest depth

    def setup(self):
        self.h, self.q = np.ones(N), np.zeros(N)
        self.clock, self.side = 0.5, 1

    def step(self, f):
        self.clock -= self.dt
        if self.clock <= 0.0:
            self.clock = self.rng.uniform(5.0, 8.0)
            self.side = -self.side
            self.h[(X < 30) if self.side > 0 else (X > N - 31)] += 1.2
        g = self.G
        c = np.abs(self.q / self.h) + np.sqrt(g * self.h)          # CFL from the fastest wave
        n, hh = substeps(self.dt, 0.8 / float(c.max()), 16)
        for _ in range(n):
            H = np.concatenate(([self.h[0]], self.h, [self.h[-1]]))
            Q = np.concatenate(([-self.q[0]], self.q, [-self.q[-1]]))
            U = Q / H
            a = np.maximum(np.abs(U[:-1]) + np.sqrt(g * H[:-1]), np.abs(U[1:]) + np.sqrt(g * H[1:]))
            f2 = Q * U + 0.5 * g * H * H
            fh = 0.5 * (Q[:-1] + Q[1:]) - 0.5 * a * (H[1:] - H[:-1])
            fq = 0.5 * (f2[:-1] + f2[1:]) - 0.5 * a * (Q[1:] - Q[:-1])
            self.h -= hh * (fh[1:] - fh[:-1])
            self.q -= hh * (fq[1:] - fq[:-1])
            self.q *= math.exp(-0.4 * hh)
            np.maximum(self.h, 0.05, out=self.h)
        self.h += (1.0 - self.h.mean()) * min(1.0, 0.1 * self.dt)
        fr = np.abs(self.q / self.h) / np.sqrt(g * self.h)
        depth = np.clip((self.h - 0.6) / 1.8, 0, 1)
        white = np.clip((fr - 0.6) / 0.6, 0, 1)
        return self.shade(0.15 + 0.45 * depth + 0.4 * white, 0.08 + 0.7 * depth + 0.3 * white)


class SineGordonKinks(_Motion):
    """The sine-Gordon field phi_tt = phi_xx - sin(phi) (fluxons in a Josephson junction). Kinks are
    2 pi twists that move like relativistic particles, Lorentz-contracted by sqrt(1 - v^2): a kink
    and antikink pass through each other, two kinks repel, and a breather pulses in place."""
    name = "mo_sine_gordon_kinks"
    DX = 0.2            # field length units per LED
    RATE = 5.0

    def setup(self):
        self._seed()

    def _seed(self):
        rng = self.rng
        xs = X * self.DX
        v = rng.uniform(0.3, 0.85)
        g = 1.0 / math.sqrt(1.0 - v * v)
        kind = int(rng.integers(0, 3))
        if kind == 2:                                   # breather, born with phi = 0
            w = rng.uniform(0.3, 0.8)
            self.phi = np.zeros(N)
            self.pt = 4.0 * math.sqrt(1 - w * w) / np.cosh(math.sqrt(1 - w * w) * (xs - xs[-1] / 2))
        else:
            s1 = np.clip(g * (xs - 0.22 * xs[-1]), -50, 50)
            s2 = np.clip(g * (xs - 0.78 * xs[-1]), -50, 50)
            bump1 = 4.0 * g * v * np.exp(s1) / (1.0 + np.exp(2 * s1))
            bump2 = 4.0 * g * v * np.exp(s2) / (1.0 + np.exp(2 * s2))
            sign2 = -1.0 if kind == 0 else 1.0          # 0: kink + antikink, 1: two kinks
            self.phi = 4.0 * np.arctan(np.exp(s1)) + sign2 * 4.0 * np.arctan(np.exp(s2))
            self.pt = -bump1 + sign2 * bump2
        self.age, self.life = 0.0, rng.uniform(10.0, 16.0)

    def step(self, f):
        n, h = substeps(self.dt * self.RATE * _push(f), 0.15, 16)
        inv = 1.0 / self.DX ** 2
        for _ in range(n):
            self.pt += h * (lap_n(self.phi) * inv - np.sin(self.phi) - 0.02 * self.pt)
            self.phi += h * self.pt
        self.age += self.dt
        if self.age > self.life:
            self._seed()
        fade = min(1.0, self.age / 1.0, (self.life - self.age) / 1.5)
        grad = np.abs(np.gradient(self.phi)) / self.DX
        return self.shade(self.phi / (2.0 * math.pi), (0.1 + 0.85 * np.clip(grad / 2.4, 0, 1)) * (0.3 + 0.7 * fade))


# --- 36-55 transport, kinetic and field theories --------------------------------------

def _wrap(d):
    """Signed shortest distance on the periodic strip."""
    return (np.asarray(d) + N / 2.0) % N - N / 2.0


def _mix(centres, width, weights, hues):
    """Blob level plus the brightness-weighted mean palette position of overlapping blobs."""
    lv = weighted_blobs(centres, width, weights)
    hue = weighted_blobs(centres, width, np.asarray(weights) * np.asarray(hues))
    return lv, hue / np.maximum(lv, 1e-9)


class PilotWave(_Motion):
    """Silk Currents: two soft waves meet and weave, with bright beads riding their brightest folds.

    Under the hood: Bohmian mechanics: two Gaussian wavepackets meet and interfere while point
    particles ride the guidance equation v = Im(psi'/psi), bunching into the bright fringes but
    never crossing.
    """
    name = "mo_pilot_wave"
    seed = 56
    SIG0, K0, RATE, COUNT, SPAN = 6.0, 0.7, 10.0, 26, 115.0

    def setup(self):
        self._seed()

    def _seed(self):
        self.tau = 0.0
        half = self.COUNT // 2
        self.p = np.concatenate([MID - 38.0 + self.SIG0 * self.rng.standard_normal(half),
                                 MID + 38.0 + self.SIG0 * self.rng.standard_normal(self.COUNT - half)])

    def _psi(self, tau):
        st = self.SIG0 * (1.0 + 1j * tau / (2.0 * self.SIG0 ** 2))
        out = np.zeros(N, dtype=np.complex128)
        for x0, k in ((MID - 38.0, self.K0), (MID + 38.0, -self.K0)):
            arg = X - x0 - k * tau
            out += np.sqrt(self.SIG0 / st) * np.exp(-arg ** 2 / (4.0 * self.SIG0 * st)
                                                    + 1j * k * (X - x0 - k * tau / 2.0))
        return out

    def step(self, f):
        n, h = substeps(self.dt * _push(f) * self.RATE, 0.2, cap=8)
        for _ in range(n):
            psi = self._psi(self.tau)
            v = np.imag(np.conj(psi) * np.gradient(psi)) / (np.abs(psi) ** 2 + 1e-9)
            self.p += h * np.interp(self.p, X, np.clip(v, -5.0, 5.0))
            self.tau += h
        if self.tau > self.SPAN:
            self._seed()
        psi = self._psi(self.tau)
        dens = np.abs(psi) ** 2
        fade = max(min(1.0, self.tau / 6.0, (self.SPAN - self.tau) / 8.0), 0.0)
        lv = (0.3 * dens / max(dens.max(), 1e-9) + 0.9 * blob(self.p, 1.0)) * fade
        return self.shade(np.angle(psi) / (2.0 * np.pi) + 0.5, np.clip(0.03 + lv, 0, 1))


class TodaLattice(_Motion):
    """Domino Echo: pulses knock down the strip like dominoes and echo back from the far end.

    Under the hood: Masses joined by exponential springs (the integrable Toda lattice): a piston
    at LED 0 fires compression solitons of random height, taller ones running faster, and they
    reflect off the far wall and pass through each other unchanged.
    """
    name = "mo_toda_lattice"
    seed = 57
    RATE = 14.0

    def setup(self):
        self.u = np.zeros(N)
        self.p = np.zeros(N)
        self.clock = 0.0
        self.kick_t = -40.0
        self.kick_a = 2.0

    def _force(self, piston):
        left = np.concatenate(([piston], self.u[:-1]))
        right = np.concatenate((self.u[1:], [0.0]))
        return np.exp(-(self.u - left)) - np.exp(-(right - self.u))

    def step(self, f):
        n, h = substeps(self.dt * _push(f) * self.RATE, 0.1, cap=12)
        for _ in range(n):
            self.clock += h
            if self.clock - self.kick_t > 30.0:
                self.kick_t, self.kick_a = self.clock + 4.0, float(self.rng.uniform(1.0, 3.0))
            piston = self.kick_a * math.exp(-((self.clock - self.kick_t) / 1.2) ** 2)
            self.p += 0.5 * h * self._force(piston)
            self.u += h * self.p
            self.p += 0.5 * h * self._force(piston)
            self.p *= 1.0 - 0.003 * h
        c = np.maximum(-np.diff(np.concatenate((self.u, [0.0]))), 0.0)
        return self.shade(0.25 + 0.5 * np.tanh(c) + 0.2 * POS, 0.04 + 0.9 * np.tanh(1.2 * c))


class VortexLattice(_Motion):
    """Drifting Constellations: rings of light with dark hearts drift along, stalling and slipping free.

    Under the hood: Abrikosov flux vortices pushed by a transport current (Lorentz force J x
    Phi0) through pinning sites: they repel as exp(-r/lambda), stick and slip as the drive
    swells and ebbs, and each shows its dark normal core inside a bright field halo.
    """
    name = "mo_vortex_lattice"
    seed = 58
    COUNT, LAM = 20, 3.5

    def setup(self):
        self.x = np.sort(self.rng.uniform(0, N, self.COUNT))
        self.pins = self.rng.uniform(0, N, 26)

    def step(self, f):
        drive = 0.9 + 0.8 * math.sin(0.12 * self.m)
        n, h = substeps(self.dt * _push(f) * 6.0, 0.1, cap=6)
        for _ in range(n):
            d = _wrap(self.x[:, None] - self.x[None, :])
            np.fill_diagonal(d, np.inf)
            rep = (np.sign(d) * np.exp(-np.abs(d) / self.LAM)).sum(1) * 3.0
            dp = _wrap(self.x[:, None] - self.pins[None, :])
            pin = (-2.0 * dp / 2.25 * np.exp(-dp ** 2 / 2.25)).sum(1) * 1.2
            self.x = np.mod(self.x + h * (drive + rep + pin), N)
        dx = _wrap(X[:, None] - self.x[None, :])
        field = np.exp(-np.abs(dx) / self.LAM).sum(1)
        core = np.exp(-(dx / 0.9) ** 2).max(1)
        lv = np.clip(field / 1.3, 0, 1) * (1.0 - 0.85 * core)
        return self.shade(0.3 + 0.5 * np.clip(field / 1.5, 0, 1), 0.04 + 0.85 * lv)


class ChaplyginGas(_Motion):
    """Liquid Silk: smooth swells glide both ways and pass through each other untouched.

    Under the hood: A Chaplygin gas (p = -A/rho) is linearly degenerate: in mass coordinates its
    specific volume obeys the plain wave equation, so density pulses cross and travel on without
    ever steepening into shocks (the shock-free counterpart of Burgers flow).
    """
    name = "mo_chaplygin_gas"
    seed = 59
    M = np.arange(N, dtype=np.float64)
    C = 9.0

    def setup(self):
        sgn = self.rng.choice([-1.0, 1.0], 8)
        self.cen = self.rng.uniform(0, N, 8)
        self.amp = self.rng.uniform(0.25, 0.5, 8) * sgn
        self.wid = self.rng.uniform(3.0, 7.0, 8)

    def _family(self, s, sl):
        d = _wrap(s[:, None] - self.cen[None, sl])
        return (self.amp[None, sl] * np.exp(-(d / self.wid[None, sl]) ** 2)).sum(1)

    def step(self, f):
        ct = self.C * self.m
        right = self._family(self.M - ct, slice(0, 4))
        left = self._family(self.M + ct, slice(4, 8))
        tau = np.clip(1.0 + right + left, 0.25, 3.0)
        x = np.concatenate(([0.0], np.cumsum(tau)[:-1]))
        x *= N / (x[-1] + tau[-1])
        rho = np.interp(X, x, 1.0 / tau, period=N)
        fam = np.interp(X, x, right - left, period=N)
        return self.shade(0.5 + 0.6 * fam, 0.04 + 0.9 * np.clip((rho - 0.45) / 1.8, 0, 1))


class VlasovFilaments(_Motion):
    """Plasma Ribbons: a smooth glow gathers into bright ribbons that roll and drift.

    Under the hood: Particle-in-cell two-stream instability (Vlasov-Poisson): two
    counter-streaming electron beams bunch, trap each other and roll up into phase-space holes;
    the strip shows the density clumps and their drift, and the plasma resets every half minute.
    """
    name = "mo_vlasov_filaments"
    seed = 60
    P, WP, V0, LIFE = 640, 1.0, 5.0, 30.0
    K = 2.0 * np.pi * np.fft.rfftfreq(N)

    def setup(self):
        self._seed()

    def _seed(self):
        half = self.P // 2
        base = np.arange(half) * (N / half)
        self.x = np.concatenate([base, base + N / self.P])
        self.x += 0.4 * np.sin(2.0 * np.pi * 4.0 * self.x / N + self.rng.uniform(0, 2 * np.pi))
        self.x %= N
        self.v = np.concatenate([np.full(half, self.V0), np.full(self.P - half, -self.V0)])
        self.v += 0.15 * self.rng.standard_normal(self.P)
        self.age = 0.0

    def _deposit(self, weights=None):
        i = np.floor(self.x).astype(np.int64) % N
        w = self.x - np.floor(self.x)
        q = np.ones(self.P) if weights is None else weights
        n = np.bincount(i, (1.0 - w) * q, N) + np.bincount((i + 1) % N, w * q, N)
        return n, i, w

    def step(self, f):
        n, h = substeps(self.dt * _push(f) * 5.0, 0.1, cap=10)
        for _ in range(n):
            cnt, i, w = self._deposit()
            ek = np.fft.rfft(cnt * (N / self.P) - 1.0)
            ek[1:] = 1j * self.WP ** 2 * ek[1:] / self.K[1:]
            ek[0] = 0.0
            e = np.fft.irfft(ek, N)
            self.v -= h * (e[i] * (1.0 - w) + e[(i + 1) % N] * w)
            self.x = np.mod(self.x + h * self.v, N)
        self.age += self.dt * _push(f)
        if self.age > self.LIFE:
            self._seed()
        cnt, _, _ = self._deposit()
        mom, _, _ = self._deposit(self.v)
        vm = mom / np.maximum(cnt, 1e-6)
        dens = cnt * (N / self.P)
        smooth = (np.roll(dens, 1) + 2.0 * dens + np.roll(dens, -1)) / 4.0
        fade = max(min(1.0, self.age / 1.5, (self.LIFE - self.age) / 2.0), 0.0)
        return self.shade(0.5 + 0.35 * np.tanh(vm / self.V0),
                          0.04 + 0.9 * np.clip((smooth - 0.4) / 2.2, 0, 1) * fade)


class EkmanSpiral(_Motion):
    """Ocean Undercurrent: colors twist slowly from one end to the other as streaks glide past.

    Under the hood: The strip is depth below a wind-blown sea: the Ekman current sits 45 degrees
    right of the wind and turns clockwise as it decays, exp(-(1 + i) z/D), so colour (current
    direction) spirals down the strip while dye streaks drift at each depth's own speed.
    """
    name = "mo_ekman_spiral"
    seed = 61
    Z = X / 22.0

    def setup(self):
        self.trace = np.zeros(N)

    def step(self, f):
        wind = 0.8 * float(noise(np.array([0.02 * self.m]), 62)[0]) + 0.05 * self.m
        w = np.exp(1j * (wind - np.pi / 4.0)) * np.exp(-(1.0 + 1j) * self.Z) \
            + 0.3 * np.exp(-1j * 0.5 * self.m) * np.exp(-0.5 * self.Z)       # inertial oscillation
        speed = np.abs(w)
        self.trace = (self.trace + speed * self.dt * _push(f) * 0.8) % 1.0e3
        streak = 0.65 + 0.35 * np.cos(2.0 * np.pi * (self.trace - X / 9.0))
        return self.shade(np.angle(w) / (2.0 * np.pi) + 0.5,
                          (0.08 + 0.85 * np.clip(speed, 0, 1) ** 0.7) * streak)


class RayleighPlateauJet(_Motion):
    """Dewdrop String: a thread of light ripples, then breaks into a string of glowing drops.

    Under the hood: A liquid jet from LED 0 breaking into drops: the varicose mode at k r0 =
    0.697 (wavelength 9.02 r0) grows as exp(sigma t) on its way down the strip until the thread
    pinches off and the beads fly on as separate drops.
    """
    name = "mo_rayleigh_plateau"
    seed = 63
    R0, EPS = 1.6, 0.02
    K = 0.697 / R0

    def setup(self):
        self.ph = 0.0

    def step(self, f):
        u = 14.0 * _push(f)
        self.ph = (self.ph + self.K * u * self.dt) % (2.0 * np.pi * 1000.0)
        x_break = 70.0 + 25.0 * math.sin(0.07 * self.m)
        amp = self.EPS ** (1.0 - X / x_break)               # eps * exp(sigma x / u)
        theta = self.K * X - self.ph
        thread = np.clip((1.0 + np.minimum(amp, 1.0) * np.cos(theta)) ** 2 / 2.5, 0, 1)
        crest = (theta + np.pi) % (2.0 * np.pi) - np.pi
        drops = np.exp(-(crest / 0.55) ** 2)
        s = np.clip((amp - 0.75) / 0.35, 0, 1)
        lv = (1.0 - s) * thread + s * drops
        return self.shade(0.2 + 0.5 * POS + 0.3 * lv, 0.03 + 0.85 * lv)


class FokkerPlanck(_Motion):
    """Golden Hour Cascade: soft pools of light spill from hollow to hollow, then drift back.

    Under the hood: Probability flowing through a tilted washboard, p_t = -(F p)_x + D p_xx with
    F = F0 - V'(x), solved conservatively with upwind fluxes: clouds pool in the wells, leak
    over the barriers and reverse when the tilt does.
    """
    name = "mo_fokker_planck"
    seed = 64
    LW, D, V0 = N / 8.0, 0.6, 2.2
    XF = X + 0.5

    def setup(self):
        self.p = np.zeros(N)
        self.next = 0.0

    def step(self, f):
        hm = self.dt * _push(f)
        self.next -= hm
        if self.next <= 0.0:
            self.p += np.exp(-((X - self.rng.uniform(0, N)) / 2.0) ** 2) / (2.0 * math.sqrt(math.pi))
            self.next = 5.0
        force = 1.3 * math.cos(0.09 * self.m) + self.V0 * (2 * np.pi / self.LW) * np.sin(2 * np.pi * self.XF / self.LW)
        n, h = substeps(hm * 14.0, 0.3)
        for _ in range(n):
            nxt = np.roll(self.p, -1)
            j = np.maximum(force, 0) * self.p + np.minimum(force, 0) * nxt - self.D * (nxt - self.p)
            self.p = np.maximum(self.p - h * (j - np.roll(j, 1)), 0.0)
        self.p *= math.exp(-0.06 * hm)
        lv = np.clip(self.p / 0.18, 0, 1) ** 0.7
        return self.shade(0.5 + 0.4 * np.cos(2 * np.pi * X / self.LW) + 0.1 * lv, 0.04 + 0.9 * lv)


class RossbyWaves(_Motion):
    """Countercurrent Tide: ripples run one way while their glow slowly travels the other.

    Under the hood: Planetary Rossby waves, w = -beta k / (k^2 + 1/Ld^2): every crest drifts
    west (left) while short waves carry their energy east, so wave groups slide right as their
    crests run left.
    """
    name = "mo_rossby_waves"
    seed = 65

    def setup(self):
        k = self.rng.uniform(0.08, 0.5, 6)
        ld2 = 1.0 / 64.0
        self.k = k
        self.w = -0.2 * k / (k ** 2 + ld2)
        self.cg = 0.2 * (k ** 2 - ld2) / (k ** 2 + ld2) ** 2
        self.x0 = self.rng.uniform(0, N, 6)
        self.ph = self.rng.uniform(0, 2 * np.pi, 6)
        self.a = self.rng.uniform(0.5, 1.0, 6)

    def step(self, f):
        t = self.m
        d = _wrap(X[:, None] - (self.x0 + self.cg * t)[None, :])
        env = np.exp(-(d / 14.0) ** 2)
        carrier = np.cos(self.k[None, :] * (d + self.x0 + self.cg * t) - self.w * t + self.ph)
        eta = (self.a * env * carrier).sum(1)
        return self.shade(0.5 + 0.35 * np.tanh(2.0 * eta), 0.05 + 0.85 * np.clip(np.abs(eta), 0, 1))


class SkyrmionTransport(_Motion):
    """Magnetic Rings: rainbow-edged rings appear at one end, pulse gently and glide away.

    Under the hood: Chiral magnetic skyrmions: current pulses nucleate them at LED 0,
    spin-transfer torque drives them against a pinning washboard, and each carries a full turn
    of magnetisation (one unit of topological charge) that breathes as it travels and
    annihilates at the far edge.
    """
    name = "mo_skyrmion_transport"
    seed = 66
    CAP, W = 8, 2.0

    def setup(self):
        self.x = np.full(self.CAP, -999.0)
        self.r = self.rng.uniform(4.0, 6.0, self.CAP)
        self.ph = self.rng.uniform(0, 2 * np.pi, self.CAP)
        self.next = 0.0

    def step(self, f):
        hm = self.dt * _push(f)
        self.next -= hm
        free = np.flatnonzero(self.x < -100.0)
        if self.next <= 0.0 and free.size:
            self.x[free[0]] = -6.0
            self.next = float(self.rng.uniform(2.5, 5.0))
        live = self.x > -100.0
        xs = self.x[live]
        d = xs[:, None] - xs[None, :]
        rep = (np.sign(d) * np.exp(-np.abs(d) / 6.0)).sum(1) * 5.0
        self.x[live] = xs + hm * (9.0 + 4.0 * math.sin(0.2 * self.m) + rep - 2.5 * np.sin(2 * np.pi * xs / 23.0))
        self.x[self.x > N + 8.0] = -999.0
        live = self.x > -100.0
        if not live.any():
            return self.shade(POS, np.full(N, 0.03))
        rad = self.r[live] * (1.0 + 0.15 * np.sin(3.0 * self.m + self.ph[live]))
        dx = X[:, None] - self.x[live][None, :]
        theta = 2.0 * np.arctan(np.sinh(rad / self.W)[None, :] / np.sinh(np.maximum(np.abs(dx), 1e-3) / self.W))
        j = np.argmax(theta, axis=1)
        th = theta[np.arange(N), j]
        sgn = np.sign(dx[np.arange(N), j])
        return self.shade(0.5 + sgn * th / (2.0 * np.pi), 0.04 + 0.8 * (1.0 - np.cos(th)) / 2.0)


class EffusionJets(_Motion):
    """Starlight Mist: specks of light stream in from both ends and pass through each other.

    Under the hood: Knudsen effusion from two reservoirs at either end: molecules leave with the
    flux-weighted Maxwell-Boltzmann law f(v) ~ v^3 exp(-m v^2 / 2kT) at rates ~ sqrt(T) and
    stream past each other collision-free as the two temperatures slowly trade places.
    """
    name = "mo_effusion_jets"
    seed = 67

    def setup(self):
        self.s = Swarm(70)
        self.acc = np.zeros(2)

    def step(self, f):
        hm = self.dt * _push(f)
        swing = math.sin(0.07 * self.m)
        temps = (1.0 + 0.8 * swing, 1.0 - 0.8 * swing)
        for side, temp in enumerate(temps):
            self.acc[side] += hm * 6.0 * math.sqrt(temp)
            while self.acc[side] >= 1.0:
                self.acc[side] -= 1.0
                v = 14.0 * math.sqrt(temp * self.rng.gamma(2.0))
                if side == 0:
                    self.s.spawn(0.0, v, 20.0, 0.12)
                else:
                    self.s.spawn(N - 1.0, -v, 20.0, 0.82)
        self.s.step(hm)
        m, k = self.s.alive()
        speed = np.abs(self.s.v[m])
        lv, hue = _mix(self.s.p[m], 0.8 + speed / 25.0, 0.3 + 0.4 * np.clip(speed / 30.0, 0, 1), self.s.hue[m])
        lv = lv + 0.25 * temps[0] * blob(0.0, 3.0) + 0.25 * temps[1] * blob(N - 1.0, 3.0)
        return self.shade(np.where(lv > 1e-6, hue, POS), np.clip(0.03 + lv, 0, 1))


class RayleighTaylor(_Motion):
    """Lava Plumes: bright fingers sink and dark bubbles rise until the whole strip turns over.

    Under the hood: Heavy fluid over light under gravity: the mixing zone grows self-similarly
    as h = alpha A g t^2 while heavy spikes fall and lighter bubbles rise through it; once the
    heavy fluid has sunk, gravity flips and the mixing runs the other way.
    """
    name = "mo_rayleigh_taylor"
    seed = 68
    AAG = 0.38

    def setup(self):
        self._cycle(1.0)

    def _cycle(self, sgn):
        self.age, self.sgn = 0.0, sgn
        self.cs = self.rng.uniform(0.3, 1.1, 7)
        self.cb = self.rng.uniform(0.2, 0.8, 7)

    def step(self, f):
        self.age += self.dt * _push(f)
        h = 1.0 + self.AAG * self.age ** 2
        if h > MID + 10.0:
            self._cycle(-self.sgn)
            h = 1.0
        y = (X - MID) * self.sgn
        heavy = 0.5 * (1.0 + np.tanh(1.2 * y / h))
        spikes = weighted_blobs(MID - self.sgn * h * self.cs, 1.5 + 0.06 * h, 0.9)
        bubbles = weighted_blobs(MID + self.sgn * h * self.cb * 0.8, 1.8 + 0.06 * h, 1.0)
        fade = min(1.0, self.age / 1.5)
        lv = np.clip(0.08 + 0.45 * heavy + 0.5 * spikes - 0.35 * bubbles * heavy, 0, 1)
        return self.shade(0.15 + 0.7 * np.clip(heavy + 0.4 * spikes, 0, 1), 0.04 + fade * lv)


class DirectedPercolation(_Motion):
    """Wildfire Trail: flickers of fire spread, branch and die out, then catch again.

    Under the hood: Bond directed percolation in 1+1 dimensions held near its critical point p_c
    = 0.6447: activity spreads in fractal fronts that branch, merge and die out, and a new seed
    lights whenever the cluster goes extinct.
    """
    name = "mo_directed_percolation"
    seed = 69

    def setup(self):
        self.s = np.zeros(N, dtype=bool)
        self.s[70:76] = True
        self.act = np.zeros(N)
        self.age = np.zeros(N)
        self.acc = 0.0

    def step(self, f):
        self.acc += self.dt * _push(f) * 14.0
        gens = min(int(self.acc), 6)
        self.acc -= gens
        p = 0.6447 + 0.025 * math.sin(0.06 * self.m)
        for _ in range(gens):
            r1 = self.rng.random(N) < p
            r2 = self.rng.random(N) < p
            self.s = (self.s & r1) | (np.roll(self.s, 1) & r2)
            if not self.s.any():
                i = int(self.rng.integers(0, N - 5))
                self.s[i:i + 5] = True
            self.age = np.where(self.s, self.age + 1.0, 0.0)
            self.act += (self.s - self.act) * 0.35
        return self.shade(0.2 + 0.6 * np.clip(self.age / 30.0, 0, 1), 0.04 + 0.85 * self.act)


class FrenkelKontorova(_Motion):
    """Pearl Chain: knots of light slide along a glowing chain faster than the chain itself.

    Under the hood: A Frenkel-Kontorova chain: 160 atoms joined by springs on a 148-well
    substrate, so 12 misfit dislocations (local compressions) form; a slowly varying push slides
    the chain, and the dislocations glide far faster than the atoms themselves.
    """
    name = "mo_frenkel_kontorova"
    seed = 70
    NA = 160

    def setup(self):
        self.x = np.arange(self.NA) * (N / self.NA)

    def _neighbours(self):
        nxt = np.roll(self.x, -1)
        nxt[-1] += N
        prv = np.roll(self.x, 1)
        prv[0] -= N
        return nxt, prv

    def step(self, f):
        force = 0.08 + 0.12 * (0.5 + 0.5 * math.sin(0.15 * self.m))
        n, h = substeps(self.dt * _push(f) * 8.0, 0.1, cap=10)
        for _ in range(n):
            nxt, prv = self._neighbours()
            self.x += h * (force + (nxt - 2.0 * self.x + prv) - 0.12 * 2 * np.pi * np.sin(2 * np.pi * self.x))
        if self.x[0] >= N:
            self.x -= N
        nxt, prv = self._neighbours()
        dens = 2.0 / np.maximum(nxt - prv, 1e-3)
        d = np.interp(X, self.x % N, dens, period=N)
        ph = np.interp(X, self.x % N, self.x % 1.0, period=N)
        return self.shade(0.3 + 0.4 * ph + 0.3 * np.clip(d - 1.0, 0, 1), 0.04 + 0.9 * np.clip((d - 1.0) / 0.6, 0, 1))


class GinzburgLandau(_Motion):
    """Phase Twists: colors swirl and twist along the strip, with dark pinches where they tear.

    Under the hood: The complex Ginzburg-Landau equation A_t = A + (1 + ib) A_xx - (1 + ic)|A|^2
    A past the Benjamin-Feir line (1 + bc < 0): phase twists ripple along the strip, colour
    follows the phase, and a dark spot marks a phase slip where |A| touches zero.
    """
    name = "mo_ginzburg_landau"
    seed = 71
    B, C, DX2 = 2.0, -1.2, 0.25

    def setup(self):
        self.a = 1.0 + 0.02 * (self.rng.standard_normal(N) + 1j * self.rng.standard_normal(N))

    def step(self, f):
        n, h = substeps(self.dt * _push(f) * 1.5, 0.02, cap=12)
        for _ in range(n):
            lap = (np.roll(self.a, 1) + np.roll(self.a, -1) - 2.0 * self.a) / self.DX2
            self.a = self.a + h * (self.a + (1.0 + 1j * self.B) * lap
                                   - (1.0 + 1j * self.C) * np.abs(self.a) ** 2 * self.a)
        return self.shade(np.angle(self.a) / (2.0 * np.pi) + 0.5,
                          0.04 + 0.9 * np.clip(np.abs(self.a) ** 2, 0, 1))


class PulsatilePoiseuille(_Motion):
    """Arterial Pulse: a glowing flow swells and eases like a heartbeat, painting tight stripes.

    Under the hood: Pulsatile channel flow (the Womersley problem) solved exactly mode by mode:
    the strip is the channel cross-section, the parabola-like profile breathes with the pressure
    pulse, and dye lines shear into tighter stripes where the flow runs fastest.
    """
    name = "mo_pulsatile_poiseuille"
    seed = 72
    NM = np.arange(1, 16, 2, dtype=np.float64)
    SIN = np.sin(np.pi * NM[None, :] * (X[:, None] + 0.5) / N)
    LAM = 0.45 * NM ** 2
    UMAX = 5.5

    def setup(self):
        self.a = np.zeros(self.NM.size)
        self.phi = np.zeros(N)

    def step(self, f):
        hm = self.dt * _push(f)
        g = 1.0 + 0.9 * math.sin(2.0 * np.pi * self.m / 7.0)
        e = np.exp(-self.LAM * hm)
        self.a = self.a * e + (4.0 * g / (np.pi * self.NM)) / self.LAM * (1.0 - e)
        u = self.SIN @ self.a
        self.phi = (self.phi + u * hm * 6.0) * math.exp(-0.08 * hm)
        stripes = 0.55 + 0.45 * np.cos(2.0 * np.pi * self.phi / 8.0)
        sp = np.clip(u / self.UMAX, 0, 1)
        return self.shade(0.2 + 0.6 * sp, (0.1 + 0.85 * sp) * stripes)


class DiracCarriers(_Motion):
    """Ghost Pass: some sparks slip straight through glowing walls while others bounce back.

    Under the hood: Graphene-like Dirac carriers all move at the Fermi velocity whatever their
    energy and Klein-tunnel straight through potential barriers (turning into holes inside),
    while gapped massive carriers slow down and bounce off the same barriers.
    """
    name = "mo_dirac_carriers"
    seed = 73
    CAP, VF, V0 = 28, 24.0, 1.6
    BAR = np.array([[30.0, 44.0], [70.0, 80.0], [108.0, 122.0]])

    def setup(self):
        self.x = np.full(self.CAP, -999.0)
        self.v = np.zeros(self.CAP)
        self.massive = np.zeros(self.CAP, dtype=bool)
        self.e = np.ones(self.CAP)
        self.acc = 0.0
        self.inb = self._inside(X)

    def _inside(self, x):
        return ((x[:, None] >= self.BAR[None, :, 0]) & (x[:, None] <= self.BAR[None, :, 1])).any(1)

    def step(self, f):
        hm = self.dt * _push(f)
        self.acc += hm * 3.0
        while self.acc >= 1.0:
            self.acc -= 1.0
            free = np.flatnonzero(self.x < -100.0)
            if free.size == 0:
                break
            i = free[0]
            left = self.rng.random() < 0.5
            self.massive[i] = self.rng.random() < 0.5
            self.e[i] = self.rng.uniform(1.2, 3.0)               # energy in units of the gap
            sp = self.VF * (math.sqrt(1.0 - 1.0 / self.e[i] ** 2) if self.massive[i] else 1.0)
            self.x[i], self.v[i] = (0.0, sp) if left else (N - 1.0, -sp)
        live = self.x > -100.0
        nx = self.x + self.v * hm
        enter = ~self._inside(self.x) & self._inside(nx)
        refl = live & self.massive & enter & (self.e - self.V0 < 1.0)
        self.v[refl] *= -1.0
        self.x = np.where(refl, self.x, nx)
        self.x[live & ((self.x < -3.0) | (self.x > N + 3.0))] = -999.0
        live = self.x > -100.0
        hole = live & ~self.massive & self._inside(self.x)
        hue = np.where(self.massive, 0.75, np.where(hole, 0.45, 0.15))
        lv, mix = _mix(self.x[live], 1.1, np.where(self.massive[live], 0.6, 0.9), hue[live])
        lv = lv + 0.08 * self.inb
        return self.shade(np.where(lv > 0.09, mix, 0.45), np.clip(0.03 + lv, 0, 1))


class MagnusSpin(_Motion):
    """Curveball Glow: balls of light fly down the strip and swell as they curve toward you.

    Under the hood: Spinning balls thrown down the strip curve under the Magnus force S w x v
    while quadratic drag slows them and their spin decays; the sideways swerve is drawn as
    depth, so a ball swells and brightens as it bends toward you.
    """
    name = "mo_magnus_spin"
    seed = 74
    CAP = 10

    def setup(self):
        self.x = np.full(self.CAP, -999.0)
        self.y = np.zeros(self.CAP)
        self.vx = np.zeros(self.CAP)
        self.vy = np.zeros(self.CAP)
        self.w = np.zeros(self.CAP)
        self.next = 0.0

    def step(self, f):
        hm = self.dt * _push(f)
        self.next -= hm
        free = np.flatnonzero(self.x < -100.0)
        if self.next <= 0.0 and free.size:
            i = free[0]
            self.x[i], self.y[i] = 0.0, 0.0
            self.vx[i], self.vy[i] = self.rng.uniform(32, 46), self.rng.uniform(-4, 4)
            self.w[i] = self.rng.uniform(4, 8) * self.rng.choice([-1.0, 1.0])
            self.next = float(self.rng.uniform(0.8, 1.6))
        live = self.x > -100.0
        n, h = substeps(hm, 0.02)
        for _ in range(n):
            sp = np.hypot(self.vx, self.vy)
            ax = -0.012 * sp * self.vx - 0.06 * self.w * self.vy
            ay = -0.012 * sp * self.vy + 0.06 * self.w * self.vx
            self.vx = np.where(live, self.vx + h * ax, self.vx)
            self.vy = np.where(live, self.vy + h * ay, self.vy)
            self.x = np.where(live, self.x + h * self.vx, self.x)
            self.y = np.where(live, self.y + h * self.vy, self.y)
            self.w *= math.exp(-0.3 * h)
        self.x[live & ((self.x > N + 4.0) | (self.vx < 2.0))] = -999.0
        live = self.x > -100.0
        depth = 0.5 + 0.5 * np.tanh(self.y[live] / 12.0)
        lv, hue = _mix(self.x[live], 0.8 + 1.6 * depth, 0.35 + 0.65 * depth, 0.3 + 0.4 * depth)
        return self.shade(np.where(lv > 1e-6, hue, 0.3), np.clip(0.03 + lv, 0, 1))


class TuringDrift(_Motion):
    """Coral Ripples: spots of color grow into stripes that drift, split and merge.

    Under the hood: A Schnakenberg reaction-diffusion system past its Turing instability (the
    inhibitor diffusing 20x faster) with the activator carried by a flow: the stationary Turing
    spots become a train of travelling stripes that split and merge as they drift.
    """
    name = "mo_turing_drift"
    seed = 75
    A, B, D, FLOW = 0.1, 0.9, 20.0, 0.8

    def setup(self):
        self.u = 1.0 + 0.05 * self.rng.standard_normal(N)
        self.v = 0.9 + 0.05 * self.rng.standard_normal(N)

    def step(self, f):
        n, h = substeps(self.dt * _push(f) * 6.0, 0.024, cap=8)       # D h 4 = 1.92 < 2: stable
        for _ in range(n):
            u, v = self.u, self.v
            uuv = u * u * v
            self.u = np.clip(u + h * (self.A - u + uuv + lap_p(u) - self.FLOW * (u - np.roll(u, 1))), 0.0, 6.0)
            self.v = np.clip(v + h * (self.B - uuv + self.D * lap_p(v)), 0.0, 6.0)
        return self.shade(0.2 + 0.6 * np.clip((self.v - 0.3) / 1.0, 0, 1),
                          0.04 + 0.9 * np.clip((self.u - 0.3) / 2.2, 0, 1))


class HallEdge(_Motion):
    """Borderline Glow: sparks skip along the edge while soft circles glow in place.

    Under the hood: Quantum Hall edge transport: carriers skip along the edge on cyclotron
    orbits that bounce off the wall (lit at each touch) and all drift one way, while bulk orbits
    circle in place and glow only when the filling factor sits between plateaus.
    """
    name = "mo_hall_edge"
    seed = 76
    NE, NB = 16, 12

    def setup(self):
        self.xe = self.rng.uniform(0, N, self.NE)
        self.pe = self.rng.uniform(0, 2 * np.pi, self.NE)
        self.xb = self.rng.uniform(5, N - 5, self.NB)
        self.pb = self.rng.uniform(0, 2 * np.pi, self.NB)

    def step(self, f):
        hm = self.dt * _push(f)
        bfield = 1.0 + 0.5 * math.sin(0.05 * self.m)
        r, w = 4.0 / bfield, 3.0 * bfield
        self.pe += w * hm
        self.pb += w * hm
        self.xe = np.mod(self.xe + 0.6 * r * w * hm, N)
        touch = (0.5 + 0.5 * np.cos(self.pe)) ** 3
        nu = 3.0 / bfield
        between = 2.0 * abs(nu - round(nu))
        centres = np.concatenate([np.mod(self.xe + r * np.sin(self.pe), N), self.xb + r * np.sin(self.pb)])
        weights = np.concatenate([0.25 + 0.75 * touch, 0.6 * between * (0.5 + 0.5 * np.cos(self.pb))])
        hues = np.concatenate([np.full(self.NE, 0.2), np.full(self.NB, 0.7)])
        lv, hue = _mix(centres, 1.2, weights, hues)
        return self.shade(np.where(lv > 1e-6, hue, 0.2), np.clip(0.03 + lv, 0, 1))


# --- 56-65 artist's set -----------------------------------------------------------------

class PrismWaterfall(_Motion):
    """Prism Waterfall: four veils of colour pour down the strip at different speeds, the nearer
    ones faster, and gather into a soft mist where they land.

    Under the hood: four noise textures scrolled toward LED 0 at parallax speeds, each sampling
    its own band of the palette, plus a mist glow at the base."""
    name = "mo_prism_waterfall"
    seed = 121
    V = np.array([12.0, 20.0, 32.0, 48.0])
    S = np.array([9.0, 6.0, 4.0, 3.0])
    HUE = np.array([0.0, 0.25, 0.5, 0.75])

    def step(self, f):
        lv = np.zeros(N)
        num = np.zeros(N)
        for i in range(4):                               # four layers, each vectorised over LEDs
            tex = noise((X + self.V[i] * self.m) / self.S[i], 122 + i)
            streak = np.clip((tex - 0.15) * 1.6, 0, 1) ** 1.5 * (0.35 + 0.15 * i)
            lv += streak
            num += streak * (self.HUE[i] + 0.15 * POS)
        mist = 0.35 * np.exp(-X / 10.0) * (0.7 + 0.3 * noise(X / 3.0 + 0.5 * self.m, 126))
        pos = np.where(lv > 1e-6, num / np.maximum(lv, 1e-9), 0.6)
        return self.shade(pos, np.clip(0.04 + lv + mist, 0, 1))


class SilkLanterns(_Motion):
    """Silk Lanterns: warm paper lanterns drift up the strip on the night air, swaying and
    flickering, the nearer ones bigger, brighter and quicker.

    Under the hood: lanterns with a depth value that sets size, speed and glow, swaying speed
    and noise flicker, recycled when they leave the far end."""
    name = "mo_silk_lanterns"
    seed = 127
    K = 9

    def setup(self):
        self.x = self.rng.uniform(-6, N, self.K)
        self.near = self.rng.uniform(0.3, 1.0, self.K)
        self.ph = self.rng.uniform(0, 2 * np.pi, self.K)

    def step(self, f):
        hm = self.dt * _push(f)
        self.x += hm * (4.0 + 9.0 * self.near) * (1.0 + 0.35 * np.sin(0.9 * self.m + self.ph))
        gone = self.x > N + 8.0
        self.x[gone] = -8.0
        self.near[gone] = self.rng.uniform(0.3, 1.0, int(gone.sum()))
        flick = 0.85 + 0.15 * noise(3.0 * self.m + 10.0 * self.ph, 128)
        width = 1.5 + 2.5 * self.near
        core = weighted_blobs(self.x, width, (0.5 + 0.5 * self.near) * flick)
        halo = weighted_blobs(self.x, width * 3.0, 0.25 * self.near * flick)
        return self.shade(0.08 + 0.15 * np.clip(core, 0, 1) + 0.05 * POS, np.clip(0.04 + core + halo, 0, 1))


class PaperBoats(_Motion):
    """Paper Boats: little boats bob on a gentle swell, rising and dipping with each wave while
    the water slowly carries them along.

    Under the hood: two travelling surface waves; each boat follows the wave orbital motion and
    the slow Stokes drift, brightening on the crests."""
    name = "mo_paper_boats"
    seed = 129
    B = 7
    K1, W1, A1 = 2.0 * np.pi / 37.0, 1.3, 3.0
    K2, W2, A2 = 2.0 * np.pi / 23.0, 1.7, 1.5

    def setup(self):
        self.x0 = np.linspace(8, N - 8, self.B) + self.rng.uniform(-4, 4, self.B)

    def step(self, f):
        t = self.m
        stokes = 0.15 * (self.A1 ** 2 * self.K1 * self.W1 + self.A2 ** 2 * self.K2 * self.W2)
        self.x0 = (self.x0 + stokes * self.dt * _push(f)) % N
        ph1 = self.K1 * self.x0 - self.W1 * t
        ph2 = self.K2 * self.x0 - self.W2 * t
        x = np.mod(self.x0 + 0.6 * self.A1 * np.sin(ph1) + 0.6 * self.A2 * np.sin(ph2), N)
        lift = 0.5 + 0.25 * np.cos(ph1) + 0.15 * np.cos(ph2)
        eta = (self.A1 * np.cos(self.K1 * X - self.W1 * t) + self.A2 * np.cos(self.K2 * X - self.W2 * t)) / 4.5
        boats = weighted_blobs(x, 1.3, 0.4 + 0.6 * lift)
        return self.shade(0.5 + 0.1 * eta + 0.3 * np.clip(boats, 0, 1), np.clip(0.12 + 0.08 * eta + boats, 0, 1))


class Murmuration(_Motion):
    """Starling Murmuration: a flock of light wheels along the strip, bunching, stretching and
    splitting around an unseen hawk before flowing back together.

    Under the hood: a 1-D boids flock (alignment, cohesion, separation, noise) fleeing a slowly
    wandering predator."""
    name = "mo_murmuration"
    seed = 131
    B = 70

    def setup(self):
        self.x = np.mod(MID + self.rng.normal(0.0, 10.0, self.B), N)
        self.v = self.rng.normal(0.0, 3.0, self.B)

    def step(self, f):
        hm = self.dt * _push(f)
        n, h = substeps(hm, 0.05, cap=6)
        hawk = MID + 60.0 * math.sin(0.13 * self.m)
        steer = 6.0 * float(noise(np.array([0.05 * self.m]), 132)[0])
        for _ in range(n):
            d = _wrap(self.x[None, :] - self.x[:, None])            # neighbour minus self
            near = np.abs(d) < 12.0
            cnt = near.sum(1)
            align = (near * self.v[None, :]).sum(1) / cnt - self.v
            coh = (near * d).sum(1) / cnt
            sep = -(np.sign(d) * np.exp(-(d / 1.5) ** 2)).sum(1)
            dh = _wrap(self.x - hawk)
            flee = np.sign(dh) * 40.0 * np.exp(-(dh / 10.0) ** 2)
            acc = 1.5 * align + 0.6 * coh + 6.0 * sep + flee + steer - 0.2 * self.v + self.rng.normal(0.0, 4.0, self.B)
            self.v = np.clip(self.v + h * acc, -45.0, 45.0)
            self.x = np.mod(self.x + h * self.v, N)
        dens = np.exp(-(_wrap(X[:, None] - self.x[None, :]) / 1.6) ** 2).sum(1)
        lv = np.clip(dens / 3.0, 0, 1)
        return self.shade(0.3 + 0.4 * lv + 0.1 * POS, 0.04 + 0.9 * lv)


class InkInWater(_Motion):
    """Ink in Water: drops of coloured ink bloom into the water and are stretched into fine
    threads by slow swirling currents before softly blending away.

    Under the hood: two dye fields advected conservatively by a smooth time-varying velocity
    field (so converging flow concentrates them into filaments), with weak diffusion."""
    name = "mo_ink_in_water"
    seed = 133

    def setup(self):
        self.a = np.zeros(N)
        self.b = np.zeros(N)
        self.next = 0.0
        self.which = 0

    def step(self, f):
        hm = self.dt * _push(f)
        self.next -= hm
        if self.next <= 0.0:
            drop = 1.2 * np.exp(-(_wrap(X - self.rng.uniform(0, N)) / 3.0) ** 2)
            if self.which == 0:
                self.a += drop
            else:
                self.b += drop
            self.which ^= 1
            self.next = float(self.rng.uniform(2.5, 4.5))
        u = 9.0 * np.sin(2 * np.pi * X / 74.0 + 0.3 * self.m) + 5.0 * np.sin(2 * np.pi * X / 37.0 - 0.5 * self.m + 1.0) + 3.0
        src = np.mod(X - u * hm, N)
        jac = np.clip(1.0 - np.gradient(u) * hm, 0.2, 5.0)
        decay = math.exp(-0.05 * hm)
        self.a = np.interp(src, X, self.a, period=N) * jac * decay
        self.b = np.interp(src, X, self.b, period=N) * jac * decay
        self.a += hm * 0.4 * lap_p(self.a)
        self.b += hm * 0.4 * lap_p(self.b)
        tot = self.a + self.b
        return self.shade(0.15 + 0.6 * self.b / (tot + 1e-6), 0.04 + 0.9 * np.clip(tot, 0, 1) ** 0.8)


class DragonDance(_Motion):
    """Dragon Dance: a long dragon of light weaves back and forth along the strip, its body
    following the head's path in graceful loops, chasing a glowing pearl.

    Under the hood: a wandering head whose position history is replayed with a fixed delay per
    body segment, plus a small travelling undulation."""
    name = "mo_dragon_dance"
    seed = 135
    SEG, LAG, HIST = 28, 0.08, 512
    IDX = np.arange(28, dtype=np.float64)

    def setup(self):
        self.clock = 0.0
        self.ht = np.zeros(0)
        self.hx = np.zeros(0)

    def step(self, f):
        self.clock += self.dt * _push(f)
        c = self.clock
        head = MID + 60.0 * math.sin(0.35 * c + 1.3 * math.sin(0.13 * c))
        self.ht = np.append(self.ht, c)[-self.HIST:]
        self.hx = np.append(self.hx, head)[-self.HIST:]
        ts = c - self.LAG * self.IDX
        xs = np.interp(ts, self.ht, self.hx) + 1.5 * np.sin(6.0 * ts) * (self.IDX > 0)
        dirn = 1.0 if self.hx.size < 2 or self.hx[-1] >= self.hx[-2] else -1.0
        taper = 1.0 - 0.75 * self.IDX / self.SEG
        lv, hue = _mix(xs, 1.4 + 0.8 * taper, 0.55 * taper, 0.1 + 0.6 * self.IDX / self.SEG)
        lv = lv + 0.6 * blob(xs[0], 2.0) + 0.7 * blob(head + 8.0 * dirn, 1.5)
        return self.shade(np.where(lv > 1e-3, hue, 0.1), np.clip(0.04 + lv, 0, 1))


class WindThroughGrass(_Motion):
    """Wind Through Grass: gusts sweep across a meadow of light, each blade bending, catching the
    glow and springing back so waves roll through the field.

    Under the hood: a damped oscillator per LED with its own stiffness, driven by travelling
    Gaussian gusts and a gentle noise breeze."""
    name = "mo_wind_grass"
    seed = 137

    def setup(self):
        self.th = np.zeros(N)
        self.om = np.zeros(N)
        self.w2 = self.rng.uniform(2.2, 3.4, N) ** 2
        self.gx = self.rng.uniform(0, N, 3)
        self.gs = self.rng.uniform(10, 18, 3)

    def step(self, f):
        hm = self.dt * _push(f)
        self.gx += self.gs * hm
        gone = self.gx > N + 20.0
        self.gx[gone] = -20.0
        self.gs[gone] = self.rng.uniform(10, 18, int(gone.sum()))
        force = 6.0 * np.exp(-((X[:, None] - self.gx[None, :]) / 9.0) ** 2).sum(1) + 0.6 * noise(X / 15.0 + 0.4 * self.m, 138)
        n, h = substeps(hm, 0.02)
        for _ in range(n):
            self.om += h * (-self.w2 * self.th - 1.2 * self.om + force)
            self.th += h * self.om
        bend = np.clip(self.th / 0.8, -1, 1)
        return self.shade(0.3 + 0.25 * bend + 0.1 * POS,
                          np.clip(0.12 + 0.75 * np.clip(bend, 0, 1) ** 1.2 + 0.05 * (1.0 + bend), 0, 1))


class DandelionSeeds(_Motion):
    """Dandelion Seeds: puffs of glowing seeds lift off and drift on a gusty breeze, spreading and
    wandering as they float along the strip.

    Under the hood: seeds relax toward a noise-based gusty wind field with random turbulent
    kicks, released in puffs and fading with age."""
    name = "mo_dandelion_seeds"
    seed = 139
    C = 80

    def setup(self):
        self.x = np.full(self.C, -999.0)
        self.v = np.zeros(self.C)
        self.age = np.zeros(self.C)
        self.life = np.ones(self.C)
        self.next = 0.0

    def step(self, f):
        hm = self.dt * _push(f)
        self.next -= hm
        if self.next <= 0.0:
            free = np.flatnonzero(self.x < -100.0)[:16]
            self.x[free] = self.rng.uniform(5, N * 0.6) + self.rng.normal(0.0, 1.5, free.size)
            self.v[free], self.age[free] = 0.0, 0.0
            self.life[free] = self.rng.uniform(7, 12, free.size)
            self.next = float(self.rng.uniform(3, 5))
        live = self.x > -100.0
        xl = self.x[live]
        wind = 6.0 + 10.0 * noise(xl / 25.0 + 0.15 * self.m, 140) + 4.0 * math.sin(0.2 * self.m)
        self.v[live] += (wind - self.v[live]) * min(1.0, hm * 1.5) + self.rng.normal(0.0, 6.0, xl.size) * hm
        self.x[live] += self.v[live] * hm
        self.age[live] += hm
        dead = live & ((self.age > self.life) | (self.x > N + 4.0) | (self.x < -4.0))
        self.x[dead] = -999.0
        live = self.x > -100.0
        fade = np.clip(np.minimum(self.age[live] / 0.8, (self.life[live] - self.age[live]) / 2.0), 0, 1)
        lv = weighted_blobs(self.x[live], 1.1, 0.55 * fade)
        return self.shade(0.6 + 0.2 * np.clip(lv, 0, 1), np.clip(0.04 + lv, 0, 1))


class ChampagneBubbles(_Motion):
    """Champagne Bubbles: streams of tiny bubbles rise from a few sparkling points, growing and
    speeding up as they climb, wobbling, and popping at the top.

    Under the hood: bubbles from four nucleation sites grow as they rise, with rise speed
    following Stokes' r^2 law, and leave a short sparkle where they burst."""
    name = "mo_champagne"
    seed = 141
    C = 90
    SITES = np.array([20.0, 55.0, 96.0, 128.0])
    RATES = np.array([5.0, 3.5, 4.5, 3.0])

    def setup(self):
        self.x = np.full(self.C, -999.0)
        self.r = np.zeros(self.C)
        self.ph = self.rng.uniform(0, 2 * np.pi, self.C)
        self.acc = np.zeros(4)
        self.spark = np.zeros(N)

    def step(self, f):
        hm = self.dt * _push(f)
        self.acc += self.RATES * hm
        for s in range(4):
            while self.acc[s] >= 1.0:
                self.acc[s] -= 1.0
                free = np.flatnonzero(self.x < -100.0)
                if free.size == 0:
                    break
                self.x[free[0]], self.r[free[0]] = self.SITES[s], float(self.rng.uniform(0.25, 0.4))
        live = self.x > -100.0
        self.r[live] += hm * 0.06
        self.x[live] += (8.0 + 140.0 * self.r[live] ** 2) * hm
        popped = live & (self.x > N - 2.0)
        if popped.any():
            self.spark = np.maximum(self.spark, weighted_blobs(self.x[popped] - 2.0, 1.2, 0.8))
            self.x[popped] = -999.0
        self.spark *= math.exp(-6.0 * self.dt)
        live = self.x > -100.0
        shimmer = 0.75 + 0.25 * np.sin(self.ph[live] + 12.0 * self.m)
        bub = weighted_blobs(self.x[live], 0.6 + self.r[live], (0.35 + 0.5 * self.r[live]) * shimmer)
        return self.shade(0.15 + 0.25 * POS + 0.2 * np.clip(bub, 0, 1),
                          np.clip(0.04 + bub + self.spark + 0.06 * np.exp(-X / 30.0), 0, 1))


class KiteFestival(_Motion):
    """Kite Festival: bright kites dance on their strings above the strip, swooping as gusts roll
    through the field, their long tails trailing behind.

    Under the hood: five damped pendulums driven by a gust that travels across their anchors;
    each tail is a chain of lagged followers."""
    name = "mo_kite_festival"
    seed = 143
    K, TAIL = 5, 8
    ANCH = np.linspace(18.0, N - 18.0, 5)
    HUE = np.repeat(np.arange(5) / 5.0, 8)
    TW = np.tile(1.0 - np.arange(8) / 8.0, 5)

    def setup(self):
        self.th = self.rng.uniform(-0.3, 0.3, self.K)
        self.om = np.zeros(self.K)
        self.tail = np.repeat(self.ANCH[:, None], self.TAIL, axis=1)

    def step(self, f):
        hm = self.dt * _push(f)
        gust = 1.4 * noise(self.ANCH / 40.0 - 0.25 * self.m, 144) + 0.4 * math.sin(0.3 * self.m)
        n, h = substeps(hm, 0.02)
        for _ in range(n):
            self.om += h * (-4.0 * np.sin(self.th) - 0.8 * self.om + 3.0 * gust)
            self.th += h * self.om
        self.tail[:, 0] = self.ANCH + 14.0 * np.sin(self.th)
        for j in range(1, self.TAIL):                  # eight followers, each vectorised over kites
            self.tail[:, j] += (self.tail[:, j - 1] - self.tail[:, j]) * min(1.0, hm * 7.0)
        lv, hue = _mix(self.tail.ravel(), 1.2, 0.2 + 0.6 * self.TW ** 2, self.HUE)
        return self.shade(np.where(lv > 1e-3, hue, 0.5), np.clip(0.04 + lv, 0, 1))


EFFECTS: dict[str, Callable[[], Effect]] = {cls.name: cls for cls in (
    PerlinDrift, ShearLayers, SineTraverse, Solitons, ParticleFountain,
    CometTrain, BouncingBalls, BreakingWave, VortexStreet, LavaConvection,
    DualConveyor, SpringChain, GradientScroll, Scanner, Interference,
    RainStreaks, FireflySwarm, TidalFlow, KelvinHelmholtz, RibbonTwist,
    MeteorStream, PulseTrain, DiffusionBloom, OrbitalBeads, ChromaticWavefront,
    KdvOvertake, CherenkovWake, AlfvenWaves, MarangoniFilm, QuantumTunnel,
    BurgersShocks, ElasticCradle, TrafficJams, DamBreak, SineGordonKinks,
    PilotWave, TodaLattice, VortexLattice, ChaplyginGas, VlasovFilaments,
    EkmanSpiral, RayleighPlateauJet, FokkerPlanck, RossbyWaves, SkyrmionTransport,
    EffusionJets, RayleighTaylor, DirectedPercolation, FrenkelKontorova, GinzburgLandau,
    PulsatilePoiseuille, DiracCarriers, MagnusSpin, TuringDrift, HallEdge,
    PrismWaterfall, SilkLanterns, PaperBoats, Murmuration, InkInWater,
    DragonDance, WindThroughGrass, DandelionSeeds, ChampagneBubbles, KiteFestival,
)}

# Task 23 phase 5: per-effect (ceiling, curve) brightness calibration, measured by tests/fxmusic.py in
# batches of ~16 (sorted by key). Only effects that fail the standard and can be lifted inside the power budget.
_CALIBRATION: dict[str, tuple[float, float]] = {
    # batch 1 (mo_alfven_waves .. mo_dual_conveyor)
    'mo_burgers_shocks': (0.4, 0.85), 'mo_chaplygin_gas': (0.6, 1.0), 'mo_dam_break': (0.8, 0.9),
    'mo_diffusion_bloom': (0.9, 1.0), 'mo_directed_percolation': (1.0, 0.95),
    # batch 2 (mo_effusion_jets .. mo_magnus_spin)
    'mo_fokker_planck': (0.9, 1.0), 'mo_kdv_overtake': (0.65, 1.0),
}
for _key, (_ceil, _curve) in _CALIBRATION.items():
    EFFECTS[_key].ceiling, EFFECTS[_key].curve = _ceil, _curve

merge_effects(EFFECTS)
