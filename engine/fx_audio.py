"""Custom effects: audio reactive. 65 psychoacoustic physics effects.

Physics and colour are separate: each effect computes a per-LED palette position and a
per-LED level, and colour always comes from `self.palette.sample(pos)` with pos in [0, 1]
(pos = i / (NUM_LEDS - 1) is the full gradient). The palette is the panel's selection.
The shared base (PaletteFx, Swarm, blob helpers) is engine.fx_ambient's.
"""
from __future__ import annotations

import math
from dataclasses import replace
from typing import Callable

import numpy as np
from scipy.linalg import solve_banded

from engine.effects import Effect, merge_effects
# The palette-sampling base lives in fx_ambient, which engine.effects always loads first,
# so importing this module first cannot hit a partially initialised base.
from engine.fx_ambient import (MID, isolate_gate, POS, N, PaletteFx, Swarm, X, blob, fhn_step, fv, lap_n, noise, substeps,
                               weighted_blobs)

class MusicFx(PaletteFx):
    """Audio base: every effect hears the music the same way, whatever the genre.

    Raw DSP features jump frame to frame and favour drums, so before an effect sees them:
    - band levels get attack/release envelopes (fast rise, slower fall): no strobe on one loud
      frame, no dead drop between notes;
    - a melodic drive (voice, strings, sitar, pads: the larger of mid and vocal) is folded into
      the bass and energy drives, so kick-led effects still breathe in vocal-only passages;
    - when no kick has been heard for a second, a clear rise in the melodic drive (a sung
      phrase, a plucked note) counts as a beat.
    """
    ATTACK, RELEASE = 0.03, 0.22                      # seconds
    BANDS = ("low", "mid", "high", "energy", "vocal", "centroid")

    def __init__(self):
        self._env = dict.fromkeys(self.BANDS, 0.0)
        self._mel_slow = 0.0
        self._synth = 0
        self._quiet = 0.0
        self._cool = 0.0
        self._last_bc: int | None = None
        super().__init__()

    def render(self, scene):
        return super().render(replace(scene, features=self._listen(scene.features, scene.dt)))

    def _listen(self, f, dt):
        dt = float(dt) if math.isfinite(float(dt)) else 0.0
        dt = min(max(dt, 0.0), 0.25)
        env = self._env
        if dt > 0.0:
            for k in self.BANDS:
                x = fv(getattr(f, k))
                tau = self.ATTACK if x > env[k] else self.RELEASE
                env[k] += (x - env[k]) * (1.0 - math.exp(-dt / tau))
        mel = max(env["mid"], env["vocal"])
        bc = int(f.beat_count)
        if self._last_bc is not None and bc > self._last_bc:
            self._quiet = 0.0                            # a real kick: drums lead
        else:
            self._quiet += dt
        self._last_bc = bc
        strength = fv(f.beat_strength)
        self._cool -= dt
        if self._quiet > 1.0 and self._cool <= 0.0 and mel - self._mel_slow > 0.08:
            self._synth += 1                             # melodic onset stands in for a kick
            self._cool = 0.35
            strength = max(strength, 0.4 + 0.5 * mel)
        self._mel_slow += (mel - self._mel_slow) * min(1.0, dt / 0.6)
        return replace(f, low=max(env["low"], 0.6 * mel), mid=env["mid"], high=env["high"],
                       energy=max(env["energy"], 0.75 * mel), vocal=env["vocal"],
                       centroid=env["centroid"], beat_count=bc + self._synth, beat_strength=strength)


# --- 1-5 shockwaves, fountains, ripples, formants, overtone ladders -----------------

class BassShockwave(MusicFx):
    """Each kick launches a pressure ring from the centre; rings expand and decay."""
    name = "au_bass_shockwave"

    def setup(self):
        self.r = np.zeros(0)
        self.a = np.zeros(0)

    def step(self, f):
        for _ in range(self.new_beats(f)):
            self.r = np.append(self.r, 0.0)[-8:]
            self.a = np.append(self.a, 0.4 + 0.5 * fv(f.low))[-8:]
        self.r += (45.0 + 40.0 * fv(f.energy)) * self.dt
        self.a *= math.exp(-1.6 * self.dt)
        keep = (self.r < N) & (self.a > 0.01)
        self.r, self.a = self.r[keep], self.a[keep]
        d = np.abs(X - MID)
        lv = (np.exp(-((d[:, None] - self.r[None, :]) / 3.0) ** 2) * self.a[None, :]).sum(1)
        return self.shade(POS + 0.15 * d / N, np.clip(lv + 0.08 * fv(f.low), 0, 1))


class KickFountain(MusicFx):
    """Ballistic droplets launched from LED 0 on beats, falling back under gravity."""
    name = "au_kick_fountain"

    def setup(self):
        self.s = Swarm(48)

    def step(self, f):
        for _ in range(self.new_beats(f)):
            for _ in range(6):
                self.s.spawn(0.0, 60.0 + 70.0 * self.rng.random() * (0.5 + fv(f.low)), 3.0,
                             self.rng.random())
        self.s.step(self.dt, gravity=-55.0)
        m, k = self.s.alive()
        lv = weighted_blobs(self.s.p[m], 1.8, k)
        return self.shade(POS * 0.7 + 0.3 * fv(f.centroid), np.clip(lv, 0, 1))


class RippleTank(MusicFx):
    """Damped 1-D wave equation, struck at random points by spectral flux."""
    name = "au_ripple_tank"

    def setup(self):
        self.u = np.zeros(N)
        self.up = np.zeros(N)

    def step(self, f):
        hits = self.new_beats(f) + (1 if fv(f.flux) > 0.6 and self.rng.random() < 0.15 else 0)
        for _ in range(hits):
            self.u += 0.9 * blob(self.rng.uniform(10, N - 10), 2.5)
        sub = max(1, int(math.ceil(self.dt / 0.02)))
        h = self.dt / sub
        c2 = (0.45 * min(h / 0.02, 1.0)) ** 2
        for _ in range(sub):
            lap = np.roll(self.u, 1) + np.roll(self.u, -1) - 2.0 * self.u
            nxt = (2.0 * self.u - self.up + c2 * lap) * math.exp(-1.2 * h)
            self.up, self.u = self.u, np.clip(nxt, -2.0, 2.0)
        return self.shade(POS + 0.25 * self.u, np.clip(np.abs(self.u), 0, 1))


class FormantBands(MusicFx):
    """Three formant resonances (low, mid, high) as Gaussian bands sliding with centroid."""
    name = "au_formant_bands"

    def setup(self):
        self.lv = np.zeros(3)

    def step(self, f):
        tgt = np.array([fv(f.low), fv(f.mid), fv(f.high)])
        self.lv += (tgt - self.lv) * (1.0 - math.exp(-self.dt / 0.08))
        c = fv(f.centroid)
        centres = np.array([0.18, 0.5, 0.82]) * N + (c - 0.5) * 20.0
        lv = weighted_blobs(centres, 6.0 + 18.0 * self.lv, self.lv)
        return self.shade(POS, np.clip(lv, 0, 1))


class HarmonicLadder(MusicFx):
    """Overtone rungs k*f0 on a log axis, fading with harmonic number."""
    name = "au_harmonic_ladder"

    def setup(self):
        self.f0 = 110.0

    def step(self, f):
        hz = float(f.peak_hz) if math.isfinite(float(f.peak_hz)) else 0.0
        if 40.0 < hz < 2000.0:
            self.f0 += (hz - self.f0) * (1.0 - math.exp(-self.dt / 0.2))
        k = np.arange(1, 9, dtype=np.float64)
        x = np.log2(self.f0 * k / 40.0) / np.log2(16000.0 / 40.0) * (N - 1)
        lv = weighted_blobs(x, 2.2, (0.3 + 0.7 * fv(f.energy)) / np.sqrt(k))
        return self.shade(POS, np.clip(lv + 0.04, 0, 1))


# --- 6-10 meters and mirrors ---------------------------------------------------------

class SpectralMirror(MusicFx):
    """Low at the centre, high at both ends; symmetric smooth spectrum envelope."""
    name = "au_spectral_mirror"

    def setup(self):
        self.b = np.zeros(3)

    def step(self, f):
        self.b += (np.array([fv(f.low), fv(f.mid), fv(f.high)]) - self.b) * (1 - math.exp(-self.dt / 0.06))
        d = np.abs(X - MID) / MID
        lv = np.interp(d, [0.0, 0.5, 1.0], self.b)
        return self.shade(d, lv)


class OnsetSparks(MusicFx):
    """Spectral flux onsets ignite sparks that cool exponentially."""
    name = "au_onset_sparks"

    def setup(self):
        self.heat = np.zeros(N)

    def step(self, f):
        n = int(6 * fv(f.flux) ** 2) + 3 * self.new_beats(f)
        if n:
            self.heat[self.rng.integers(0, N, n)] = 1.0
        self.heat *= math.exp(-4.0 * self.dt)
        return self.shade(POS, self.heat)


class VuMeter(MusicFx):
    """Ballistic VU fill from LED 0 with a falling peak-hold marker."""
    name = "au_vu_meter"

    def setup(self):
        self.level = 0.0
        self.peak = 0.0

    def step(self, f):
        e = fv(f.energy)
        tau = 0.03 if e > self.level else 0.3
        self.level += (e - self.level) * (1 - math.exp(-self.dt / tau))
        self.peak = max(self.level, self.peak - 0.4 * self.dt)
        fill = np.clip(self.level * N - X, 0.0, 1.0)
        lv = np.maximum(fill * 0.85, blob(self.peak * (N - 1), 1.2))
        return self.shade(POS, lv)


class CenterVu(MusicFx):
    """Symmetric VU from the centre outward."""
    name = "au_center_vu"

    def setup(self):
        self.level = 0.0

    def step(self, f):
        e = fv(f.energy)
        self.level += (e - self.level) * (1 - math.exp(-self.dt / (0.03 if e > self.level else 0.25)))
        d = np.abs(X - MID)
        lv = np.clip(self.level * MID - d, 0.0, 1.0) * (0.35 + 0.65 * (1 - d / MID))
        return self.shade(d / MID, lv)


class BeatComets(MusicFx):
    """Beats launch comets alternately from each end; tails decay as power laws."""
    isolate = (0.02, 0.05, 1)        # exact darkness beyond the comet tails (tails fade to ~0.02, not cut)
    name = "au_beat_comets"

    def setup(self):
        self.s = Swarm(16)
        self.side = 0

    def step(self, f):
        for _ in range(self.new_beats(f)):
            self.side ^= 1
            v = 70.0 + 60.0 * fv(f.energy)
            self.s.spawn(0.0 if self.side else N - 1.0, v if self.side else -v, 4.0, self.rng.random())
        self.s.step(self.dt)
        m, _ = self.s.alive()
        lv = np.zeros(N)
        for p, v in zip(self.s.p[m], self.s.v[m]):
            behind = (p - X) * np.sign(v)
            lv += np.where(behind >= 0, (1.0 - np.clip(behind / 22.0, 0, 1)) ** 2.4, 0.0)
        return self.shade(POS, np.clip(lv, 0, 1))


# --- 11-15 waves and glows -------------------------------------------------------------

class DopplerWave(MusicFx):
    """Travelling wave whose wavelength compresses with spectral centroid."""
    name = "au_doppler_wave"

    def setup(self):
        self.phi = 0.0

    def step(self, f):
        k = 2 * math.pi / (40.0 - 28.0 * fv(f.centroid))
        self.phi = (self.phi + (2.0 + 6.0 * fv(f.energy)) * self.dt) % (2 * math.pi)
        w = 0.5 + 0.5 * np.sin(k * X - self.phi)
        return self.shade(POS + 0.1 * w, w ** 2 * (0.25 + 0.75 * fv(f.energy)))


class ResonantStrings(MusicFx):
    """Standing-wave modes of a string; mode number follows centroid, amplitude energy."""
    name = "au_resonant_strings"

    def setup(self):
        self.mode = 2.0

    def step(self, f):
        self.mode += (1 + 7 * fv(f.centroid) - self.mode) * (1 - math.exp(-self.dt / 0.4))
        osc = 0.6 + 0.4 * math.sin(2 * math.pi * 0.7 * self.t)
        shape = np.sin(math.pi * self.mode * POS) * osc
        return self.shade(POS + 0.1 * shape, 0.04 + np.abs(shape) * (0.2 + 0.8 * fv(f.energy)))


class SoftFlash(MusicFx):
    """Beat flash spread across the whole gradient, decaying; capped at 3 per second."""
    name = "au_soft_flash"

    def setup(self):
        self.g = 0.0
        self.last = -1.0

    def step(self, f):
        if self.new_beats(f) and self.t - self.last > 0.34:
            self.g, self.last = 0.85, self.t
        self.g *= math.exp(-6.0 * self.dt)
        return self.shade(POS, 0.06 + self.g * (0.5 + 0.5 * fv(f.low)))


class VocalGlow(MusicFx):
    """Voice presence opens a glow from the centre."""
    name = "au_vocal_glow"

    def setup(self):
        self.v = 0.0

    def step(self, f):
        self.v += (fv(f.vocal) - self.v) * (1 - math.exp(-self.dt / 0.12))
        lv = blob(MID, 4.0 + 50.0 * self.v) * (0.15 + 0.85 * self.v)
        return self.shade(POS, lv)


class BassBreath(MusicFx):
    """Whole gradient breathes with the bass envelope."""
    name = "au_bass_breath"

    def setup(self):
        self.b = 0.0

    def step(self, f):
        x = fv(f.low)
        self.b += (x - self.b) * (1 - math.exp(-self.dt / (0.05 if x > self.b else 0.4)))
        return self.shade(POS, 0.08 + 0.92 * self.b)


# --- 16-20 textures and fields -----------------------------------------------------------

class TrebleGlitter(MusicFx):
    """Twinkle density follows the treble band."""
    name = "au_treble_glitter"

    def setup(self):
        self.g = np.zeros(N)

    def step(self, f):
        p = 1.0 - math.exp(-self.dt * 6.0 * fv(f.high))
        self.g = np.maximum(self.g * math.exp(-5.0 * self.dt), (self.rng.random(N) < p) * 1.0)
        return self.shade(POS, self.g)


class PressureWave(MusicFx):
    """Acoustic density injected at LED 0 propagates down the strip."""
    name = "au_pressure_wave"

    def setup(self):
        self.d = np.zeros(N)
        self.acc = 0.0

    def step(self, f):
        self.acc += 60.0 * self.dt
        n = int(self.acc)
        self.acc -= n
        if n:
            n = min(n, N)
            self.d = np.concatenate([np.full(n, fv(f.energy)), self.d[:-n]])
        return self.shade(POS, self.d)


class RipplePool(MusicFx):
    """Beats drop stones at random points; each makes two fronts moving apart."""
    name = "au_ripple_pool"

    def setup(self):
        self.c = np.zeros(0)
        self.r = np.zeros(0)
        self.a = np.zeros(0)

    def step(self, f):
        for _ in range(self.new_beats(f)):
            self.c = np.append(self.c, self.rng.uniform(0, N))[-6:]
            self.r = np.append(self.r, 0.0)[-6:]
            self.a = np.append(self.a, 0.9)[-6:]
        self.r += 30.0 * self.dt
        self.a *= math.exp(-1.5 * self.dt)
        d = np.abs(X[:, None] - self.c[None, :])
        lv = (np.exp(-((d - self.r[None, :]) / 2.5) ** 2) * self.a[None, :]).sum(1) if self.c.size else np.zeros(N)
        return self.shade(POS, np.clip(lv, 0, 1))


class SpectrumScroll(MusicFx):
    """Spectrogram ribbon: centroid picks the colour, energy the brightness, scrolling."""
    name = "au_spectrum_scroll"

    def setup(self):
        self.pos = np.zeros(N)
        self.lv = np.zeros(N)
        self.acc = 0.0

    def step(self, f):
        self.acc += 40.0 * self.dt
        n = min(int(self.acc), N)
        self.acc -= int(self.acc)
        if n:
            self.pos = np.concatenate([np.full(n, fv(f.centroid)), self.pos[:-n]])
            self.lv = np.concatenate([np.full(n, fv(f.energy)), self.lv[:-n]])
        return self.shade(self.pos, self.lv)


class TempoPendulum(MusicFx):
    """A pendulum bob swinging once per beat period."""
    name = "au_tempo_pendulum"

    def setup(self):
        self.phi = 0.0

    def step(self, f):
        bpm = float(f.bpm) if math.isfinite(float(f.bpm)) and f.bpm > 40 else 90.0
        self.phi = (self.phi + math.pi * min(bpm, 200.0) / 60.0 * self.dt) % (2 * math.pi)
        x = MID + 0.42 * N * math.sin(self.phi)
        lv = blob(x, 3.0 + 6.0 * fv(f.energy)) + 0.05
        return self.shade(POS, np.clip(lv, 0, 1))


# --- 21-25 dynamics -------------------------------------------------------------------

class EnergyTide(MusicFx):
    """Fill level is a mass on a spring driven by energy; it overshoots and settles."""
    name = "au_energy_tide"

    def setup(self):
        self.x = 0.0
        self.v = 0.0

    def step(self, f):
        k, c = 60.0, 6.0
        a = k * (fv(f.energy) - self.x) - c * self.v
        self.v += a * self.dt
        self.x = min(max(self.x + self.v * self.dt, 0.0), 1.2)
        edge = self.x * N
        lv = np.clip(edge - X, 0.0, 1.0) * 0.8 + blob(edge, 2.0) * 0.3
        return self.shade(POS, np.clip(lv, 0, 1))


class OvertoneShimmer(MusicFx):
    """Harmonic series k=1..6 as standing waves summed, each phase rotating at k times f."""
    name = "au_overtone_shimmer"

    def step(self, f):
        k = np.arange(1, 7, dtype=np.float64)
        amp = (0.3 + 0.7 * fv(f.energy)) / k
        w = (np.sin(np.pi * k[None, :] * POS[:, None]) * np.cos(2 * np.pi * 0.5 * k[None, :] * self.t)
             * amp[None, :]).sum(1)
        return self.shade(POS + 0.15 * w, np.clip(np.abs(w), 0, 1))


class CrestLightning(MusicFx):
    """High crest factor (peaky audio) strikes jagged noise bolts."""
    name = "au_crest_lightning"

    def setup(self):
        self.g = 0.0
        self.seedn = 0

    def step(self, f):
        if (self.new_beats(f) and fv(f.crest) > 0.3) or (fv(f.crest) > 0.8 and self.rng.random() < 0.05):
            self.g = 0.9
            self.seedn = int(self.rng.integers(0, 64))
        self.g *= math.exp(-8.0 * self.dt)
        bolt = np.clip(noise(X / 3.0 + self.seedn * 7.0, 9) * 2.5, 0, 1)
        return self.shade(POS, bolt * self.g + 0.04)


class GravityWell(MusicFx):
    """Particles attracted to the centre, blasted outward by bass hits."""
    isolate = (0.02, 0.05, 1)        # exact darkness between particles; their gaussian tails are kept
    name = "au_gravity_well"

    def setup(self):
        self.s = Swarm(24)
        self.k = self.rng.uniform(0.6, 3.0, 24)        # each particle its own orbit period
        for i in range(24):
            self.s.spawn(self.rng.uniform(0, N), 0.0, 1e9, i / 24)

    def step(self, f):
        kick = self.new_beats(f) * (20.0 + 40.0 * fv(f.low))       # impulse, LEDs/s
        m = self.s.life > 0
        off = self.s.p[m] - MID
        self.s.v[m] += -self.k[m] * off * self.dt + np.where(off >= 0, 1.0, -1.0) * kick
        self.s.v[m] *= math.exp(-0.5 * self.dt)
        p = self.s.p[m] + self.s.v[m] * self.dt
        hit = (p < 0) | (p > N - 1)                   # walls reflect, losing half the speed
        self.s.v[m] = np.where(hit, -0.5 * self.s.v[m], self.s.v[m])
        self.s.p[m] = np.clip(p, 0, N - 1)
        lv = weighted_blobs(self.s.p[m], 1.6, 0.7)
        return self.shade(POS + 0.3 * np.abs(X - MID) / N, np.clip(lv, 0, 1))


class BandSplit(MusicFx):
    """Bass drives the left third, mids the centre, treble the right; seams blend."""
    name = "au_band_split"

    def setup(self):
        self.b = np.zeros(3)

    def step(self, f):
        self.b += (np.array([fv(f.low), fv(f.mid), fv(f.high)]) - self.b) * (1 - math.exp(-self.dt / 0.05))
        lv = np.interp(POS, [0.0, 0.17, 0.5, 0.83, 1.0], [self.b[0], self.b[0], self.b[1], self.b[2], self.b[2]])
        return self.shade(POS, lv)


# --- 26-35 physical systems driven by the music ------------------------------------------------

class ChladniNodes(MusicFx):
    """Chladni standing waves: the spectral centroid sets the mode number n, so the dark nodes sit
    where sin(n pi x / L) = 0 and two neighbouring modes cross-fade as n glides. Sand grains drift
    down the |psi|^2 gradient and collect on the nodes; kicks jolt them loose."""
    name = "au_chladni_nodes"

    def setup(self):
        self.n, self.ph, self.amp = 3.0, 0.0, 0.2
        self.sand = self.rng.uniform(0.0, N - 1.0, 48)

    def step(self, f):
        self.n += (2.0 + 13.0 * fv(f.centroid) ** 0.8 - self.n) * (1.0 - math.exp(-self.dt / 0.35))
        self.amp += (0.2 + 0.8 * fv(f.energy) - self.amp) * (1.0 - math.exp(-self.dt / 0.08))
        self.ph = (self.ph + self.dt * (2.0 + 4.0 * fv(f.low))) % (2.0 * math.pi * 1.0e3)
        n0 = math.floor(self.n)
        w = self.n - n0
        x = POS * math.pi
        m0, m1 = np.sin(n0 * x), np.sin((n0 + 1) * x)
        psi = ((1.0 - w) * m0 * math.cos(self.ph * math.sqrt(n0))
               + w * m1 * math.cos(self.ph * math.sqrt(n0 + 1)))
        grad = np.gradient((1.0 - w) * m0 * m0 + w * m1 * m1)
        jolt = 6.0 if self.new_beats(f) else 0.6 * math.sqrt(self.dt)
        self.sand = np.clip(self.sand - 60.0 * self.amp * np.interp(self.sand, X, grad) * self.dt
                            + self.rng.normal(0.0, jolt, self.sand.size), 0.0, N - 1.0)
        lv = self.amp * np.abs(psi) + 0.35 * np.clip(weighted_blobs(self.sand, 1.2, 0.5), 0, 1)
        return self.shade(0.5 + 0.38 * psi, lv)


class KuramotoLock(MusicFx):
    """148 Kuramoto phase oscillators, dtheta = w + K r sin(psi - theta) + neighbour coupling.
    Kicks lift K past the critical coupling so the strip snaps into phase and flashes as one;
    vocals add phase noise that drifts it apart. r, the order parameter, sets the brightness."""
    name = "au_kuramoto_lock"

    def setup(self):
        self.th = self.rng.uniform(0.0, 2.0 * math.pi, N)
        self.w = 2.0 * math.pi * (0.7 + 0.22 * self.rng.standard_normal(N))
        self.k = 0.6

    def step(self, f):
        for _ in range(self.new_beats(f)):
            self.k = min(self.k + 4.0 + 5.0 * fv(f.low), 14.0)
        self.k = 0.6 + (self.k - 0.6) * math.exp(-self.dt / 1.5)
        sd = 0.3 + 3.0 * fv(f.vocal)
        n, h = substeps(self.dt, 0.02, 12)
        th = self.th
        for _ in range(n):
            z = np.exp(1j * th).mean()
            nb = np.sin(np.roll(th, 1) - th) + np.sin(np.roll(th, -1) - th)
            th += (h * (self.w + self.k * abs(z) * np.sin(np.angle(z) - th) + 0.8 * nb)
                   + math.sqrt(h) * sd * self.rng.standard_normal(N))
        th %= 2.0 * math.pi
        r = abs(np.exp(1j * th).mean())
        flash = (0.5 + 0.5 * np.cos(th)) ** 2
        return self.shade(0.2 * POS + th / (2.0 * math.pi), 0.08 + 0.85 * flash * (0.4 + 0.6 * r))


class SeismicWaves(MusicFx):
    """Each kick is a quake at a random epicentre: a narrow fast P front, a broader S front at
    vp / sqrt(3) (a Poisson solid), then a slower dispersive Rayleigh coda; all spread
    geometrically and attenuate. Highs keep a faint microseismic hiss."""
    name = "au_seismic_waves"
    VP = 95.0

    def setup(self):
        self.x0, self.age, self.amp = np.zeros(0), np.zeros(0), np.zeros(0)

    def step(self, f):
        for _ in range(self.new_beats(f)):
            self.x0 = np.append(self.x0, self.rng.uniform(12, N - 12))[-6:]
            self.age = np.append(self.age, 0.0)[-6:]
            self.amp = np.append(self.amp, 0.35 + 0.65 * fv(f.low))[-6:]
        self.age = self.age + self.dt
        keep = self.age < 3.0
        self.x0, self.age, self.amp = self.x0[keep], self.age[keep], self.amp[keep]
        d = np.abs(X[:, None] - self.x0[None, :])
        vs = self.VP / math.sqrt(3.0)
        rp, rs, rr = self.VP * self.age, vs * self.age, 0.92 * vs * self.age
        spread = self.amp / np.sqrt(1.0 + d / 20.0)
        p = np.exp(-((d - rp) / 2.0) ** 2) * np.exp(-self.age / 0.9)
        s = 1.3 * np.exp(-((d - rs) / (3.0 + 0.04 * rs)) ** 2) * np.exp(-self.age / 1.3)
        r = (0.8 * np.exp(-((d - rr + 10.0) / (6.0 + 0.08 * rr)) ** 2) * np.cos(0.9 * (d - rr)) ** 2
             * np.exp(-self.age / 1.6) * (d < rr))
        p, s, r = (p * spread).sum(1), (s * spread).sum(1), (r * spread).sum(1)
        tot = p + s + r
        pos = (0.12 * p + 0.5 * s + 0.85 * r) / (tot + 1e-6)
        hiss = 0.05 * fv(f.high) * (0.5 + noise(X / 3.0 + 7.0 * self.t, 9))
        return self.shade(pos, np.clip(tot, 0, 1) + hiss)


class FerrofluidSpikes(MusicFx):
    """Rosensweig instability: above a critical field the ferrofluid surface breaks into spikes on
    a fixed lattice. Each spike's amplitude obeys the Landau equation dA/dt = s (H - Hc) A - g A^3,
    with H from the bass (plus kicks) and a little spatial unevenness; spikes sharpen as they grow."""
    name = "au_ferrofluid_spikes"
    SPIKES = 16

    def setup(self):
        self.lam = N / self.SPIKES
        self.c = (np.arange(self.SPIKES) + 0.5) * self.lam
        self.a = np.full(self.SPIKES, 0.02)
        self.kick = 0.0

    def step(self, f):
        if self.new_beats(f):
            self.kick = min(1.0, self.kick + 0.5)
        self.kick *= math.exp(-self.dt / 0.25)
        field = 0.75 * fv(f.low) + 0.35 * fv(f.energy) + 0.5 * self.kick
        growth = 7.0 * (field * (1.0 + 0.3 * noise(self.c / 14.0 + 0.15 * self.t, 31)) - 0.3)
        n, h = substeps(self.dt, 0.02, 12)
        for _ in range(n):
            self.a += h * (growth * self.a - 5.0 * self.a ** 3)
            np.clip(self.a, 0.01, 1.2, out=self.a)
        ph = X / self.lam
        j = np.minimum(ph.astype(np.int64), self.SPIKES - 1)
        aj = self.a[j]
        cusp = np.clip(np.cos(np.pi * (ph - j - 0.5)), 0, 1) ** (2.0 + 14.0 * aj)
        return self.shade(0.15 + 0.7 * cusp * np.minimum(aj, 1.0), 0.04 + aj * cusp)


class MachCone(MusicFx):
    """A sound source runs along the strip emitting wavefronts at speed C. Loud passages push it
    past Mach 1 and the fronts ahead pile into a shock; fronts ahead are blue-shifted
    (f / (1 - M)), those behind red-shifted (f / (1 + M))."""
    name = "au_mach_cone"
    C = 60.0
    EVERY = 0.05
    CAP = 36

    def setup(self):
        self.x, self.dir, self.v, self.clock = 20.0, 1.0, 20.0, 0.0
        self.ex, self.age, self.mach, self.amp = np.zeros(0), np.zeros(0), np.zeros(0), np.zeros(0)

    def step(self, f):
        self.v += ((0.35 + 1.5 * fv(f.energy)) * self.C - self.v) * (1.0 - math.exp(-self.dt / 0.4))
        self.x += self.dir * self.v * self.dt
        if self.x > N - 4.0:
            self.x, self.dir = N - 4.0, -1.0
        elif self.x < 3.0:
            self.x, self.dir = 3.0, 1.0
        self.clock += self.dt
        k = int(self.clock / self.EVERY)
        self.clock -= k * self.EVERY
        for _ in range(min(k, 4)):
            self.ex = np.append(self.ex, self.x)[-self.CAP:]
            self.age = np.append(self.age, 0.0)[-self.CAP:]
            self.mach = np.append(self.mach, self.dir * self.v / self.C)[-self.CAP:]
            self.amp = np.append(self.amp, 0.3 + 0.7 * max(fv(f.high), fv(f.energy)))[-self.CAP:]
        self.age = self.age + self.dt
        keep = self.age < 1.6
        self.ex, self.age, self.mach, self.amp = (a[keep] for a in (self.ex, self.age, self.mach, self.amp))
        r = self.C * self.age
        a = self.amp * np.exp(-self.age / 0.7)
        cent = np.concatenate((self.ex + r, self.ex - r, [self.x]))
        wt = np.concatenate((a, a, [0.9]))
        tone = np.concatenate((0.5 + 0.35 * np.tanh(1.5 * self.mach), 0.5 - 0.35 * np.tanh(1.5 * self.mach), [0.5]))
        g = np.exp(-((X[:, None] - cent[None, :]) / 1.4) ** 2) * wt[None, :]
        lv = g.sum(1)
        return self.shade((g * tone[None, :]).sum(1) / (lv + 1e-6), lv)


class AxonSpikes(MusicFx):
    """A FitzHugh-Nagumo excitable axon: kicks fire the left end, sharp onsets fire random interior
    sites. Pulses run at constant speed, leave a refractory wake, cannot fire twice in a row,
    and annihilate head-on."""
    isolate = (0.01, 0.03, 0, 0)      # per LED: dark unless the pulse or its refractory wake is there
    name = "au_axon_spikes"
    RATE = 40.0

    def setup(self):
        self.u, self.v = np.zeros(N), np.zeros(N)
        self.cool = 0.0

    def step(self, f):
        if self.new_beats(f):
            self.u[:4] = 1.0
        self.cool -= self.dt
        if fv(f.flux) > 0.55 and self.cool <= 0.0:
            c = int(self.rng.integers(10, N - 10))
            self.u[c - 2:c + 3] = 1.0
            self.cool = 0.15
        n, h = substeps(self.dt * self.RATE, 0.4, 16)
        for _ in range(n):
            fhn_step(self.u, self.v, h, 0.1, 0.012, 0.5)
        u, v = np.clip(self.u, 0, 1), np.clip(self.v, 0, 1)
        lv = 0.9 * u + 0.25 * v                       # the pulse and the wake it leaves behind
        base = 0.03 if not self.isolate else 0.03 * np.minimum(lv / 0.03, 1.0)   # no glow where there is neither
        return self.shade(0.15 + 0.6 * u + 0.25 * v, base + lv)


class FaradayRipples(MusicFx):
    """Faraday waves: the bass shakes the tank at drive frequency W, set by the centroid. Each
    standing mode obeys the damped Mathieu equation a'' + g a' + w_m^2 (1 + h cos W t) a + b a^3 = 0,
    so only modes near w_m = W / 2 enter the instability tongue and grow; the rest stay flat."""
    name = "au_faraday_ripples"
    M = 8

    def setup(self):
        m = np.arange(1, self.M + 1)
        self.w = 2.0 * math.pi * (0.45 + 0.32 * m)
        self.shape = np.cos(np.outer(X, m * math.pi / (N - 1)))
        self.a = self.rng.normal(0.0, 1e-3, self.M)
        self.da = np.zeros(self.M)
        self.ph = 0.0

    def step(self, f):
        drive = 2.0 * (self.w[0] + (self.w[-1] - self.w[0]) * fv(f.centroid))
        depth = 0.05 + 0.7 * fv(f.low) + 0.3 * fv(f.energy)
        n, h = substeps(self.dt, 0.004, 24)
        w2 = self.w ** 2
        for _ in range(n):              # symplectic Euler
            self.ph += drive * h
            acc = -0.5 * self.da - w2 * (1.0 + depth * math.cos(self.ph)) * self.a - 30.0 * self.a ** 3
            self.da += h * acc
            self.a += h * self.da
        self.ph %= 2.0 * math.pi
        self.a += self.rng.normal(0.0, 2e-4, self.M)
        np.clip(self.a, -1.2, 1.2, out=self.a)
        u = self.shape @ self.a
        return self.shade(0.5 + 0.4 * np.tanh(2.0 * u), 0.04 + np.clip(np.abs(u), 0, 1))


class FputRecurrence(MusicFx):
    """Fermi-Pasta-Ulam-Tsingou beta chain: 32 masses, fixed ends, cubic bond forces. Kicks load
    energy into the lowest normal mode; the nonlinearity hands it up to higher modes and back
    again (the FPUT recurrence). Colour follows the modal energy centroid."""
    name = "au_fput_recurrence"
    M = 32
    RATE = 90.0

    def setup(self):
        j = np.arange(1, self.M + 1)
        self.modes = np.sin(np.pi * np.outer(j, j) / (self.M + 1))
        self.wk = 2.0 * np.sin(np.pi * j / (2.0 * (self.M + 1)))
        self.q = 1.5 * self.modes[0].copy()
        self.p = np.zeros(self.M)
        self.xs = np.linspace(0.0, N - 1.0, self.M + 2)
        self.e0 = self._energy().sum()

    def _energy(self):
        a, b = self.modes @ self.q, self.modes @ self.p
        return 0.5 * (b * b + (self.wk * a) ** 2)

    def step(self, f):
        for _ in range(self.new_beats(f)):
            self.p += (0.4 + 0.8 * fv(f.low)) * self.wk[0] * self.modes[0]
        n, h = substeps(self.dt * self.RATE, 0.25, 16)
        damp = math.exp(-0.002 * h)
        for _ in range(n):
            d = np.diff(np.concatenate(([0.0], self.q, [0.0])))
            force = d + 1.2 * d ** 3
            self.p = (self.p + h * (force[1:] - force[:-1])) * damp
            self.q += h * self.p
        e = self._energy()
        tot = float(e.sum()) + 1e-9
        cen = min(1.0, max(0.0, (float((np.arange(1, self.M + 1) * e).sum()) / tot - 1.0) / 6.0))
        u = np.interp(X, self.xs, np.concatenate(([0.0], self.q, [0.0])))
        un = u / max(float(np.abs(u).max()), 0.3)
        fade = min(1.0, tot / self.e0)
        return self.shade(0.15 + 0.7 * cen + 0.15 * un, 0.06 + 0.9 * np.abs(un) * fade)


class Sonoluminescence(MusicFx):
    """Cavitation bubbles at scattered sites. Each kick's rarefaction inflates them to R_max; then
    they implode on the Rayleigh collapse curve R = R_max (1 - (t / tc)^2)^(2/5), tc ~ R_max, and
    end in a short hot flash, after which the bubble re-forms somewhere else."""
    name = "au_sonoluminescence"
    K = 12
    GROW = 0.12

    def setup(self):
        self.x = self.rng.uniform(6, N - 6, self.K)
        self.jit = self.rng.uniform(0.6, 1.0, self.K)
        self.rmax = np.zeros(self.K)
        self.age = np.full(self.K, 9.0)
        self.fired = np.ones(self.K, dtype=bool)
        self.flash = np.zeros(self.K)

    def step(self, f):
        if self.new_beats(f):
            self.rmax = (0.3 + 0.7 * fv(f.low)) * self.jit
            self.age[:] = 0.0
            self.fired[:] = False
        self.age += self.dt
        tc = 0.08 + 0.25 * self.rmax
        tau = np.maximum(self.age - self.GROW, 0.0)
        r = np.where(self.age < self.GROW, self.rmax * np.sin(0.5 * np.pi * self.age / self.GROW),
                     self.rmax * np.clip(1.0 - (tau / tc) ** 2, 0, 1) ** 0.4)
        pop = (tau >= tc) & ~self.fired
        self.flash[pop] = np.minimum(1.0, 1.4 * self.rmax[pop] ** 2)
        self.fired |= pop
        self.flash *= math.exp(-self.dt / 0.06)
        if pop.any():
            self.x[pop] = self.rng.uniform(6, N - 6, int(pop.sum()))
        r = r + 0.08 * fv(f.energy) * (1.0 + np.sin(2.0 * math.pi * 3.0 * self.t + self.x))
        ring = np.clip(weighted_blobs(self.x, 1.0 + 5.0 * r, 0.6 * r)
                       - weighted_blobs(self.x, 0.5 + 2.5 * r, 0.45 * r), 0, None)
        fl = weighted_blobs(self.x, 1.3, self.flash)
        tot = ring + fl
        return self.shade((0.25 * ring + 0.95 * fl) / (tot + 1e-6), tot)


class LangmuirPackets(MusicFx):
    """Plasma (Langmuir) wave packets with the Bohm-Gross dispersion w^2 = wp^2 + 3 k^2 vth^2: the
    carrier runs at w / k, the envelope at the slower group velocity 3 k vth^2 / w, packets spread
    as they go and short wavelengths are Landau-damped. Mids and vocals set the density (wp)."""
    name = "au_langmuir_packets"
    VTH2 = 400.0        # 3 vth^2, LED^2 / s^2
    CAP = 8

    def setup(self):
        self.wp = 2.0 * math.pi * 0.8
        self.x0, self.xg, self.k, self.sgn = np.zeros(0), np.zeros(0), np.zeros(0), np.zeros(0)
        self.ph, self.age, self.a = np.zeros(0), np.zeros(0), np.zeros(0)

    def step(self, f):
        target = 2.0 * math.pi * (0.6 + 1.2 * max(fv(f.mid), fv(f.vocal)))
        self.wp += (target - self.wp) * (1.0 - math.exp(-self.dt / 0.3))
        for _ in range(self.new_beats(f)):
            sgn = 1.0 if self.rng.random() < 0.5 else -1.0
            x = 6.0 if sgn > 0 else N - 7.0
            k = 2.0 * math.pi / (14.0 - 9.0 * fv(f.centroid))
            for name, val in (("x0", x), ("xg", x), ("k", k), ("sgn", sgn), ("ph", 0.0), ("age", 0.0),
                              ("a", 0.5 + 0.5 * fv(f.low))):
                setattr(self, name, np.append(getattr(self, name), val)[-self.CAP:])
        w = np.sqrt(self.wp ** 2 + self.VTH2 * self.k ** 2)
        self.xg = self.xg + self.sgn * self.VTH2 * self.k / w * self.dt
        self.ph = self.ph + w * self.dt
        self.age = self.age + self.dt
        kld = self.k * math.sqrt(self.VTH2 / 3.0) / self.wp
        self.a = self.a * np.exp(-self.dt * (0.15 + 0.35 * self.wp * np.exp(-0.5 / kld ** 2)))
        keep = (self.a > 0.02) & (self.age < 6.0)
        for name in ("x0", "xg", "k", "sgn", "ph", "age", "a"):
            setattr(self, name, getattr(self, name)[keep])
        w = w[keep]
        sig0 = 4.0
        sig = np.sqrt(sig0 ** 2 + (self.VTH2 * self.wp ** 2 / w ** 3 * self.age / sig0) ** 2)
        env = np.exp(-((X[:, None] - self.xg[None, :]) / sig[None, :]) ** 2) * (self.a * np.sqrt(sig0 / sig))[None, :]
        carrier = np.cos(self.sgn * self.k * (X[:, None] - self.x0[None, :]) - self.ph)
        u = (env * carrier).sum(1)
        return self.shade(0.5 + 0.35 * np.tanh(2.0 * u), 0.03 + np.clip(np.abs(u), 0, 1))


# --- 36-55 noise, chaos, quantum and condensed-matter models driven by the music -------

_BLOOM = np.exp(-(np.arange(-9, 10) / 4.0) ** 2)
_BLOOM *= 2.2 / _BLOOM.sum()


def _ema(cur, target, rate: float, dt: float):
    """First-order lag toward target; rate in 1/s."""
    return cur + (target - cur) * min(1.0, rate * dt)


def _log_pitch(f, lo: float = 80.0, octaves: float = 6.0) -> float:
    """Peak pitch as 0..1 over `octaves` above `lo` Hz; 0 when there is no pitch."""
    hz = float(f.peak_hz)
    if not math.isfinite(hz) or hz <= lo:
        return 0.0
    return min(math.log2(hz / lo) / octaves, 1.0)


class StochasticResonance(MusicFx):
    """Midnight Fireflies: scattered sparks wink on and off, gathering in time with the bass.

    Under the hood: Bistable wells x' = x - x^3 + A(t) + noise: the bass forcing stays below the
    switching threshold 2/(3 sqrt 3), so only units whose noise level is right hop in time with
    it.
    """
    name = "au_stochastic_resonance"
    seed = 36
    TH = 2.0 / (3.0 * math.sqrt(3.0))

    def setup(self):
        self.x = -np.ones(N)
        self.d = 0.04 + 0.40 * POS ** 1.5          # noise intensity rises along the strip
        self.up = np.zeros(N)

    def step(self, f):
        a = 0.9 * self.TH * (2.0 * fv(f.low) - 1.0)
        n, h = substeps(self.dt, 0.02)
        amp = np.sqrt(2.0 * self.d * h)
        for _ in range(n):
            self.x += h * (self.x - self.x ** 3 + a) + amp * self.rng.standard_normal(N)
        np.clip(self.x, -2.0, 2.0, out=self.x)
        self.up = _ema(self.up, np.clip((self.x + 1.0) / 2.0, 0.0, 1.0), 15.0, self.dt)
        return self.shade(0.15 + 0.45 * POS + 0.3 * self.up,
                          0.05 + 0.85 * self.up ** 1.5 * (0.5 + 0.5 * fv(f.energy)))


class FeigenbaumCascade(MusicFx):
    """Fractal Pulse: calm color splits into restless flickering patterns as the music builds.

    Under the hood: Logistic map x -> r x (1 - x) with r rising along the strip: energy and
    beats push r through the period-doubling cascade into chaos (r = 3.5699), lighting each LED
    by the spread of its attractor.
    """
    name = "au_feigenbaum_cascade"
    seed = 37

    def setup(self):
        self.x = 0.2 + 0.6 * self.rng.random(N)
        self.hist = np.tile(self.x, (8, 1))
        self.spread = np.zeros(N)
        self.mean = np.full(N, 0.5)
        self.push = 0.0

    def step(self, f):
        if self.new_beats(f):
            self.push = max(self.push, 0.15 + 0.25 * fv(f.beat_strength))
        self.push *= math.exp(-1.2 * self.dt)
        r = np.clip(2.85 + 0.45 * fv(f.energy) + self.push + 0.55 * POS, 2.5, 3.999)
        for k in range(8):
            self.x = np.clip(r * self.x * (1.0 - self.x), 1e-6, 1.0 - 1e-6)
            self.hist[k] = self.x
        self.spread = _ema(self.spread, self.hist.max(0) - self.hist.min(0), 6.0, self.dt)
        self.mean = _ema(self.mean, self.hist.mean(0), 6.0, self.dt)
        return self.shade(0.1 + 0.6 * self.mean + 0.3 * self.spread,
                          0.05 + 0.9 * np.sqrt(np.clip(self.spread, 0, 1)))


class QuantumZeno(MusicFx):
    """Strobe Freeze: a glowing orb sways across the strip and freezes in place on every hit.

    Under the hood: A split-step Schroedinger wavepacket sloshing in a harmonic trap; every
    transient is a position measurement that collapses it, so dense percussion freezes its
    motion (Zeno).
    """
    isolate = (0.12, 0.3, 5)          # region isolation: exact darkness away from the lit regions
    name = "au_quantum_zeno"
    seed = 38
    K = 2.0 * np.pi * np.fft.fftfreq(N)
    V = 0.5 * 0.052 ** 2 * (X - MID) ** 2
    RATE = 30.0                                   # simulation time per second

    def setup(self):
        self.psi = self._packet(MID - 40.0)
        self.flux_hi = False

    @staticmethod
    def _packet(x0, sigma=4.0):
        p = np.exp(-((X - x0) / (2.0 * sigma)) ** 2).astype(np.complex128)
        return p / np.linalg.norm(p)

    def step(self, f):
        hit = self.new_beats(f) > 0
        fl = fv(f.flux) > 0.6
        hit |= fl and not self.flux_hi
        self.flux_hi = fl
        n, h = substeps(self.dt * self.RATE, 0.5)
        if n:
            half_v = np.exp(-0.5j * self.V * h)
            kin = np.exp(-0.5j * self.K ** 2 * h)
            for _ in range(n):
                self.psi = half_v * np.fft.ifft(kin * np.fft.fft(half_v * self.psi))
        if hit:                                   # Born-rule position measurement
            prob = np.abs(self.psi) ** 2
            prob /= prob.sum()
            self.psi = self._packet(float(self.rng.choice(N, p=prob)), 2.5)
        prob = np.abs(self.psi) ** 2
        lv = np.sqrt(prob / max(prob.max(), 1e-12))
        return self.shade(0.5 + np.angle(self.psi) / (4.0 * np.pi) + 0.2 * POS,
                          0.03 + 0.9 * lv * (0.5 + 0.5 * fv(f.energy)))


class BraggDiffraction(MusicFx):
    """Prism Cathedral: bright bands of light fan out and sharpen as the singer holds a note.

    Under the hood: N-slit Bragg pattern I = sin^2(N phi/2) / (N^2 sin^2(phi/2)), phi = 2 pi d
    sin(theta)/lambda: vocal pitch sets the lattice spacing d and sustained voice adds coherent
    planes, so the bright orders sharpen and slide across the strip.
    """
    name = "au_bragg_diffraction"
    seed = 39
    S = np.linspace(-1.0, 1.0, N)                 # sin(theta) across the strip

    def setup(self):
        self.d = 5.0
        self.n = 3.0
        self.flash = 0.0

    def step(self, f):
        self.d = _ema(self.d, 3.0 + 9.0 * _log_pitch(f), 3.0, self.dt)
        self.n = _ema(self.n, 3.0 + 13.0 * fv(f.vocal), 1.5, self.dt)
        if self.new_beats(f):
            self.flash = 0.3 * fv(f.beat_strength)
        self.flash *= math.exp(-5.0 * self.dt)
        phi = 2.0 * np.pi * self.d * self.S / 2.0
        den = np.sin(phi / 2.0) ** 2
        i = np.where(den > 1e-9, np.sin(self.n * phi / 2.0) ** 2 / (self.n ** 2 * np.maximum(den, 1e-9)), 1.0)
        lv = np.clip(i, 0, 1) * (0.25 + 0.6 * max(fv(f.vocal), fv(f.energy)) + self.flash)
        return self.shade(0.5 + 0.45 * self.S * (self.d / 12.0), 0.03 + lv)


class CasimirVacuum(MusicFx):
    """Velvet Compression: two bright walls squeeze a soft glow between them, pushed apart by the music.

    Under the hood: Two plates in a fluctuating vacuum: only modes sin(n pi x / a) fit between
    them, the richer noise outside presses them together (F ~ -1/a^4), and loudness and beats
    pry them apart.
    """
    name = "au_casimir_vacuum"
    seed = 40
    NM = np.arange(1, 13, dtype=np.float64)

    def setup(self):
        self.a = 70.0
        self.v = 0.0
        self.ph = self.rng.uniform(0.0, 2.0 * np.pi, 12)
        self.w = 1.0 + self.rng.random(12)

    def step(self, f):
        rest = 25.0 + 75.0 * fv(f.energy)
        if self.new_beats(f):
            self.v += 30.0 * fv(f.beat_strength)
        n, h = substeps(self.dt, 0.01)
        for _ in range(n):
            acc = 2.0 * (rest - self.a) - 3.0 * self.v - 3.0e5 / max(self.a, 6.0) ** 4
            self.v += h * acc
            self.a = min(max(self.a + h * self.v, 6.0), 130.0)
        self.ph += self.w * self.dt * 3.0
        left, right = MID - self.a / 2.0, MID + self.a / 2.0
        inside = (X > left) & (X < right)
        s = np.clip((X - left) / self.a, 0.0, 1.0)
        cav = np.abs(np.sin(np.pi * s[:, None] * self.NM[None, :]) @ (np.cos(self.ph) / np.sqrt(self.NM))) / 3.0
        out = np.abs(noise(X / 2.5 + 3.0 * self.t, 41) + noise(X / 1.3 - 4.0 * self.t, 42))
        field = np.where(inside, 0.3 * cav, 0.55 * out)
        plates = blob([left, right], 1.2)
        return self.shade(0.25 + 0.5 * inside + 0.2 * field,
                          0.04 + field * (0.3 + 0.7 * fv(f.mid)) + 0.8 * plates)


class BzClock(MusicFx):
    """Neon Heartbeat: waves of neon spread from every beat like the ripples of a living pulse.

    Under the hood: Belousov-Zhabotinsky chemical clock (two-variable Oregonator, diffusively
    coupled): beats drop catalyst that triggers oxidation waves, and the centroid tunes the
    stoichiometric factor f and with it the period.
    """
    name = "au_bz_clock"
    seed = 41
    EPS, Q = 0.08, 0.02
    RATE = 1.6

    def setup(self):
        self.u = 0.02 + 0.02 * self.rng.random(N)
        self.v = 0.02 + 0.05 * self.rng.random(N)

    def step(self, f):
        for _ in range(self.new_beats(f)):
            self.u += 0.8 * blob(self.rng.uniform(8, N - 8), 2.0)
        ff = 0.9 + 0.9 * fv(f.centroid)
        n, h = substeps(self.dt * self.RATE, 0.004, cap=16)
        for _ in range(n):
            u, v = self.u, self.v
            du = (u * (1.0 - u) - ff * v * (u - self.Q) / (u + self.Q)) / self.EPS + 1.5 * lap_n(u)
            self.v = v + h * (u - v)
            self.u = np.clip(u + h * du, 0.0, 1.0)
        lv = np.clip(self.u / 0.8, 0, 1)
        return self.shade(0.2 + 0.6 * np.clip(self.v / 0.3, 0, 1),
                          0.04 + 0.85 * lv * (0.5 + 0.5 * fv(f.energy)))


class LorentzCyclotron(MusicFx):
    """Solar Orbit: glowing sparks loop and drift along the strip, curling tighter with the bass.

    Under the hood: Charges gyrating in crossed fields (Boris pusher): bass tightens the
    magnetic field and the gyroradius, mids raise the electric field, and the guiding centres
    drift at E/B along the strip while each charge brightens as its orbit swings toward you.
    """
    name = "au_lorentz_cyclotron"
    seed = 42
    CAP = 24

    def setup(self):
        self.x = self.rng.uniform(0, N, self.CAP)
        self.y = np.zeros(self.CAP)
        ang = self.rng.uniform(0, 2 * np.pi, self.CAP)
        sp = self.rng.uniform(10, 30, self.CAP)
        self.vx, self.vy = sp * np.cos(ang), sp * np.sin(ang)
        self.age = self.rng.uniform(0, 6, self.CAP)

    def step(self, f):
        for _ in range(self.new_beats(f)):
            i = int(np.argmax(self.age))
            ang = self.rng.uniform(0, 2 * np.pi)
            sp = 20.0 + 40.0 * fv(f.beat_strength)
            self.x[i], self.y[i], self.vx[i], self.vy[i], self.age[i] = self.rng.uniform(0, N), 0.0, sp * math.cos(ang), sp * math.sin(ang), 0.0
        b = 0.7 + 2.5 * fv(f.low)
        e = 6.0 + 30.0 * fv(f.mid)
        n, h = substeps(self.dt, 0.02)
        for _ in range(n):
            self.vy += 0.5 * h * e
            c, s = math.cos(b * h), math.sin(b * h)
            self.vx, self.vy = c * self.vx + s * self.vy, -s * self.vx + c * self.vy
            self.vy += 0.5 * h * e
            self.x = np.mod(self.x + h * self.vx, N)
            self.y += h * self.vy
        self.age += self.dt
        old = self.age > 9.0
        self.x[old], self.y[old], self.age[old] = self.rng.uniform(0, N, old.sum()), 0.0, 0.0
        r = np.hypot(self.vx, self.vy) / b + 1.0
        depth = 0.5 + 0.5 * np.tanh(self.y / r)
        fade = np.clip(np.minimum(self.age, 9.0 - self.age), 0, 1)
        lv = weighted_blobs(self.x, 1.2 + depth, (0.25 + 0.75 * depth) * fade)
        return self.shade(POS * 0.4 + 0.5 * fv(f.low) + 0.1, np.clip(0.03 + lv, 0, 1))


class PiezoFracture(MusicFx):
    """Crystal Shatter: pressure builds under the bass until cracks of light race across the strip.

    Under the hood: Fibre-bundle fracture with local load sharing: bass loads the bundle, a
    fibre past its Weibull threshold snaps and dumps its load on its neighbours, and every snap
    releases a piezoelectric spark, so avalanches crackle along the strip and then heal.
    """
    name = "au_piezo_fracture"
    seed = 43

    def setup(self):
        self.th = 0.4 + self.rng.weibull(4.0, N)
        self.load = np.zeros(N)
        self.ok = np.ones(N, dtype=bool)
        self.spark = np.zeros(N)

    def step(self, f):
        kick = 0.6 * fv(f.beat_strength) if self.new_beats(f) else 0.0
        self.load = self.load * math.exp(-0.3 * self.dt)
        self.load[self.ok] += self.dt * (0.05 + 1.2 * fv(f.low)) + kick * self.rng.random(int(self.ok.sum()))
        for _ in range(24):
            snap = self.ok & (self.load > self.th)
            if not snap.any():
                break
            self.spark[snap] = np.maximum(self.spark[snap], 0.6 + 0.4 * np.clip(self.load[snap] / self.th[snap] - 1.0, 0, 1))
            self.ok &= ~snap
            dump = np.where(~self.ok, self.load, 0.0)
            self.load[~self.ok] = 0.0
            self.load += 0.5 * (np.roll(dump, 1) + np.roll(dump, -1))
        heal = ~self.ok & (self.rng.random(N) < self.dt * 0.6)
        self.ok |= heal
        self.th[heal] = 0.4 + self.rng.weibull(4.0, int(heal.sum()))
        self.spark *= math.exp(-6.0 * self.dt)
        stress = np.clip(self.load / self.th, 0, 1) * self.ok
        return self.shade(0.15 + 0.6 * stress + 0.25 * self.spark, 0.03 + 0.15 * stress + 0.85 * self.spark)


class AcousticLevitation(MusicFx):
    """Floating Pearls: pearls of light hover in a row, held up by the music and sinking when it fades.

    Under the hood: Beads in a standing-wave levitator: the Gor'kov potential U = A cos^2(kx)
    traps them at the pressure nodes, pitch sets the node spacing and loudness the trap depth,
    and when the music thins they sag toward LED 0 under gravity.
    """
    PEARL_GATE = (0.001, 0.005, 0, 0)  # pearl light only where a pearl is; the standing-wave shimmer is not gated
    name = "au_acoustic_levitation"
    seed = 44
    G = 30.0

    def setup(self):
        self.p = self.rng.uniform(5, N - 5, 18)
        self.v = np.zeros(18)
        self.k = 2.0 * np.pi / 22.0

    def step(self, f):
        self.k = _ema(self.k, 2.0 * np.pi / (8.0 + 30.0 * (1.0 - _log_pitch(f, 100.0, 5.0))), 1.5, self.dt)
        a = 400.0 * (0.1 + fv(f.energy))
        n, h = substeps(self.dt, 0.01)
        for _ in range(n):
            force = a * self.k * np.sin(2.0 * self.k * self.p) - self.G - 4.0 * self.v
            self.v += h * force
            self.p += h * self.v
            low = self.p < 1.0
            self.p[low], self.v[low] = 1.0, 0.0
            high = self.p > N - 2.0
            self.p[high], self.v[high] = N - 2.0, 0.0
        wave = np.abs(np.cos(self.k * X)) * 0.12 * fv(f.energy)
        pearls = blob(self.p, 1.3)
        if self.PEARL_GATE:
            pearls = pearls * isolate_gate(pearls, *self.PEARL_GATE)
        lv = pearls + wave
        return self.shade(0.3 + 0.4 * np.abs(np.sin(self.k * X)), np.clip(0.03 + lv, 0, 1))


class HopfCycles(MusicFx):
    """Harmonic Bloom: color blooms out of the dark and swirls faster as the music swells.

    Under the hood: Stuart-Landau oscillators z' = (mu + i w) z - (1 + i b)|z|^2 z: loudness
    pushes mu through zero (a supercritical Hopf bifurcation), so limit cycles of radius
    sqrt(mu) are born across the strip, each LED turning at its own centroid-tuned frequency.
    """
    name = "au_hopf_cycles"
    seed = 45
    W = 1.5 + 4.0 * POS

    def setup(self):
        self.z = 0.05 * (self.rng.standard_normal(N) + 1j * self.rng.standard_normal(N))
        self.pulse = 0.0

    def step(self, f):
        if self.new_beats(f):
            self.pulse = 0.5 * fv(f.beat_strength)
        self.pulse *= math.exp(-2.0 * self.dt)
        mu = -0.6 + 1.6 * fv(f.energy) + self.pulse
        w = self.W * (0.6 + 0.8 * fv(f.centroid))
        n, h = substeps(self.dt * 3.0, 0.02)       # amplitude dynamics run 3x real time
        for _ in range(n):
            self.z += h * ((mu + 1j * w / 3.0) * self.z - (1.0 + 0.8j) * np.abs(self.z) ** 2 * self.z)
        self.z += 2e-3 * (self.rng.standard_normal(N) + 1j * self.rng.standard_normal(N))
        lv = np.clip(np.abs(self.z) ** 2 / max(mu, 0.25), 0, 1)
        return self.shade(np.angle(self.z) / (2.0 * np.pi) + 0.5, 0.03 + 0.9 * lv)


class MathieuTongues(MusicFx):
    """Tempo Lock: only the part of the strip in step with the tempo wakes up and sways.

    Under the hood: Parametric oscillators x'' + g x' + w0^2 (1 + h cos 2Wt) x + x^3 = 0 with w0
    spread along the strip: the bass pump h opens the first Arnold tongue around w0 = W (the
    tempo), so only the LEDs tuned to the beat grow.
    """
    name = "au_mathieu_tongues"
    seed = 46
    W0 = 2.0 * np.pi * (0.5 + 2.5 * POS)

    def setup(self):
        self.x = 0.02 * self.rng.standard_normal(N)
        self.v = np.zeros(N)
        self.ph = 0.0
        self.big_w = 2.0 * np.pi

    def step(self, f):
        bpm = float(f.bpm) if math.isfinite(float(f.bpm)) and f.bpm > 30 else 60.0
        big_w = 2.0 * np.pi * min(bpm, 200.0) / 60.0
        self.big_w = big_w
        hp = 0.1 + 0.9 * fv(f.low)
        n, h = substeps(self.dt, 0.008, cap=16)
        w2 = self.W0 ** 2
        for _ in range(n):
            self.ph = (self.ph + 2.0 * big_w * h) % (2.0 * np.pi)
            self.v += h * (-0.15 * self.v - w2 * (1.0 + hp * math.cos(self.ph)) * self.x - 40.0 * self.x ** 3)
            self.x += h * self.v
        self.x += 1e-3 * self.rng.standard_normal(N)
        amp = np.clip(np.sqrt(self.x ** 2 + (self.v / self.W0) ** 2) / 0.35, 0, 1)
        tongue = np.exp(-((self.W0 - self.big_w) / 2.0) ** 2) * hp   # where the pump can bite
        return self.shade(0.2 + 0.5 * POS + 0.3 * amp, 0.03 + 0.12 * tongue + 0.85 * amp)


class AndersonLocalization(MusicFx):
    """Lantern Burst: each beat lights a lantern that stays put when it is quiet and spills out when it is loud.

    Under the hood: A tight-binding chain with on-site disorder W: in quiet passages W is large
    and a packet launched on each beat stays exponentially localized; loud music lowers W until
    it spreads ballistically across the strip (unitary Crank-Nicolson steps, banded solve).
    """
    name = "au_anderson_localization"
    seed = 47
    floor = 0.0                                   # lanterns sit in true darkness (was 0.12: a faint glow everywhere)
    isolate = (0.12, 0.30, 5)                     # the sqrt tail and bloom halo end where the lantern ends
    RATE = 12.0                                   # hopping times per second

    def setup(self):
        self.eps = self.rng.uniform(-0.5, 0.5, N)
        self.w = 4.0
        self.psi = self._packet(MID)

    @staticmethod
    def _packet(x0):
        p = np.exp(-((X - x0) / 1.5) ** 2).astype(np.complex128)
        return p / np.linalg.norm(p)

    def step(self, f):
        self.w = _ema(self.w, 0.5 + 4.5 * (1.0 - fv(f.energy)), 1.0, self.dt)
        if self.new_beats(f):
            self.psi = self._packet(self.rng.uniform(15, N - 15))
        n, h = substeps(self.dt * self.RATE, 0.15)
        if n:
            d = self.w * self.eps
            a = 0.5j * h
            ab = np.empty((3, N), dtype=np.complex128)
            ab[0, :] = -a
            ab[1, :] = 1.0 + a * d
            ab[2, :] = -a
            for _ in range(n):
                hop = np.zeros(N, dtype=np.complex128)
                hop[1:] += self.psi[:-1]
                hop[:-1] += self.psi[1:]
                rhs = self.psi - a * (d * self.psi - hop)
                self.psi = solve_banded((1, 1), ab, rhs)
        prob = np.abs(self.psi) ** 2
        lv = np.sqrt(prob / max(prob.max(), 1e-12))
        bloom = np.convolve(lv, _BLOOM, mode="same")          # soft halo around each lantern
        return self.shade(0.2 + 0.6 * (self.eps + 0.5),
                          0.04 + (0.75 * lv + 0.45 * bloom) * (0.55 + 0.45 * fv(f.energy)))


class VacuumRabi(MusicFx):
    """Twin Mirage: a bright center flutters slowly while its mirrored edges shimmer faster.

    Under the hood: Jaynes-Cummings atoms detuned across the strip: each beat drops a photon
    into the cavity and every atom oscillates as P_e = (g/W)^2 sin^2(W t/2), W = sqrt(g^2 +
    D^2), drawing a chevron of fast, faint off-resonant flicker around a full-contrast resonant
    centre.
    """
    name = "au_vacuum_rabi"
    seed = 48

    def setup(self):
        self.tau = 99.0
        self.centre = 0.5

    def step(self, f):
        if self.new_beats(f):
            self.tau = 0.0
        self.tau += self.dt
        self.centre = _ema(self.centre, 0.25 + 0.5 * fv(f.centroid), 0.8, self.dt)
        g = 1.2 + 5.0 * math.sqrt(fv(f.energy))
        det = (POS - self.centre) * 14.0
        wr = np.sqrt(g * g + det * det)
        pe = (g / wr) ** 2 * np.sin(wr * self.tau / 2.0) ** 2
        env = math.exp(-0.25 * self.tau)
        return self.shade(0.3 + 0.5 * pe + 0.2 * POS, 0.04 + 0.9 * pe * env)


class FermiSea(MusicFx):
    """Ember Tide: a glowing tide rises with the bass, and sparks leap out of it on the beat.

    Under the hood: The strip is an energy axis filled by the Fermi-Dirac distribution times the
    free-electron density of states sqrt(E): bass raises the Fermi level, treble heats and
    smears the edge, and every beat lifts a particle-hole pair out of the sea.
    """
    name = "au_fermi_sea"
    seed = 49

    def setup(self):
        self.mu = 0.35
        self.ep = np.zeros(0)
        self.eh = np.zeros(0)
        self.a = np.zeros(0)

    def step(self, f):
        self.mu = _ema(self.mu, 0.3 + 0.45 * fv(f.low), 3.0, self.dt)
        kt = 0.01 + 0.08 * fv(f.high)
        for _ in range(self.new_beats(f)):
            d = self.rng.uniform(0.03, 0.12 + 0.12 * fv(f.beat_strength))
            self.ep = np.append(self.ep, self.mu + d)[-6:]
            self.eh = np.append(self.eh, self.mu - d)[-6:]
            self.a = np.append(self.a, 1.0)[-6:]
        self.a *= math.exp(-2.0 * self.dt)
        occ = 0.5 * (1.0 - np.tanh((POS - self.mu) / (2.0 * kt)))
        sea = occ * np.sqrt(POS + 0.02)
        lv = 0.6 * sea + weighted_blobs(self.ep * (N - 1), 2.0, self.a) - 0.5 * weighted_blobs(self.eh * (N - 1), 2.0, self.a)
        return self.shade(POS * 0.8 + 0.1, np.clip(0.02 + lv, 0, 1))


class KondoCloud(MusicFx):
    """Aura Halo: a rippling halo around a bright core, drawing tighter as the bass deepens.

    Under the hood: A magnetic impurity at the centre screened by conduction electrons: bass
    raises the exchange J and with it T_K = D exp(-1/(J rho)), shrinking the cloud (size
    v_F/T_K), and its Friedel ripples cos(2 k_F r) fade as treble heat above T_K breaks the
    singlet.
    """
    name = "au_kondo_cloud"
    seed = 50
    R = np.abs(X - MID) + 0.5

    def setup(self):
        self.jr = 0.15
        self.ph = 0.0
        self.spin = 0.0

    def step(self, f):
        self.jr = _ema(self.jr, 0.12 + 0.18 * fv(f.low), 2.0, self.dt)
        tk = math.exp(-1.0 / self.jr)
        xi = min(max(0.3 / tk, 4.0), 140.0)
        temp = 0.0005 + 0.02 * fv(f.high)
        screen = 1.0 / (1.0 + temp / tk)
        self.ph += self.dt * (1.0 + 3.0 * fv(f.energy))
        self.spin += self.dt * (2.0 + 40.0 * tk)
        env = np.exp(-self.R / xi) / np.sqrt(1.0 + self.R / 3.0)
        ripple = 0.5 + 0.5 * np.cos(1.8 * self.R - self.ph)
        core = blob(MID, 1.5) * (0.6 + 0.4 * math.sin(self.spin))
        lv = 0.06 + (0.15 + 0.85 * screen) * 0.75 * env * ripple + 0.7 * core
        return self.shade(0.3 + 0.5 * env + 0.2 * screen, np.clip(0.03 + lv, 0, 1))


class JosephsonSlips(MusicFx):
    """Arc Flash: sparks crackle along the strip once the music is loud enough to set them off.

    Under the hood: An array of independent overdamped junctions phi' = w (I - Ic sin phi),
    critical currents graded along the strip: loudness biases them, junctions above Ic run and
    fire a flux-quantum pulse at every 2 pi phase slip, and those below stay locked and dark.
    """
    name = "au_josephson_slips"
    seed = 51

    def setup(self):
        self.ic = 0.3 + 0.9 * POS + 0.05 * self.rng.standard_normal(N)
        self.phi = np.zeros(N)
        self.pulse = np.zeros(N)
        self.kick = 0.0

    def step(self, f):
        if self.new_beats(f):
            self.kick = 0.4 * fv(f.beat_strength)
        self.kick *= math.exp(-3.0 * self.dt)
        bias = 0.15 + 1.1 * fv(f.energy) + self.kick
        n, h = substeps(self.dt, 0.01)
        slips = np.zeros(N)
        for _ in range(n):
            self.phi += h * 8.0 * (bias - self.ic * np.sin(self.phi))
            k = np.floor(self.phi / (2.0 * np.pi))
            slips += np.abs(k)
            self.phi -= 2.0 * np.pi * k
        self.pulse = np.maximum(self.pulse * math.exp(-8.0 * self.dt), np.minimum(slips, 1.0))
        volt = np.sqrt(np.maximum(bias ** 2 - self.ic ** 2, 0.0))
        return self.shade(0.5 * POS + 0.5 * self.phi / (2.0 * np.pi),
                          np.clip(0.03 + 0.8 * self.pulse + 0.15 * volt, 0, 1))


class LandauZener(MusicFx):
    """Horizon Leap: pairs of light lines glide together on each beat and leap past each other.

    Under the hood: Four avoided crossings swept on each beat: levels E = +-sqrt((a t)^2 + D^2),
    and a hard (fast) sweep jumps diabatically with probability exp(-2 pi D^2 / a) while a
    gentle one follows the adiabatic branch, so the two lines either swap brightness or keep it.
    """
    name = "au_landau_zener"
    seed = 52
    C = (np.arange(4) + 0.5) * N / 4.0
    GAP = np.array([0.15, 0.3, 0.5, 0.8])

    def setup(self):
        self.s = -1.0
        self.dirn = 1.0
        self.rate = 0.0
        self.upper = np.full(4, 0.15)
        self.lower = np.ones(4)
        self.idle = 0.0

    def step(self, f):
        hit = self.new_beats(f) > 0
        self.idle += self.dt
        if (hit or self.idle > 3.0) and self.rate == 0.0:
            strength = fv(f.beat_strength) if hit else 0.0
            self.rate = 0.4 + 3.6 * strength
            self.idle = 0.0
        if self.rate > 0.0:
            s0 = self.s
            self.s += self.dirn * self.rate * self.dt
            if s0 * self.s <= 0.0:              # crossed the gap: Landau-Zener transition
                gap = self.GAP * (0.5 + fv(f.vocal))
                p = np.exp(-2.0 * np.pi * gap ** 2 / (0.15 * self.rate))
                self.upper, self.lower = p * self.lower + (1 - p) * self.upper, p * self.upper + (1 - p) * self.lower
            if abs(self.s) >= 1.0:
                self.s = math.copysign(1.0, self.s)
                self.dirn, self.rate = -self.dirn, 0.0
        gap = self.GAP * (0.5 + fv(f.vocal))
        off = 4.0 + 12.0 * np.sqrt(self.s ** 2 + gap ** 2) / np.sqrt(1.0 + gap ** 2)
        lv = weighted_blobs(np.concatenate([self.C + off, self.C - off]), 1.4,
                            np.concatenate([self.upper, self.lower]))
        return self.shade(POS * 0.5 + 0.25 + 0.2 * (X > 0), np.clip(0.02 + 0.85 * lv, 0, 1))


class SynchrotronBeaming(MusicFx):
    """Laser Sweep: bright beams race around the strip and narrow into lasers as it gets louder.

    Under the hood: Relativistic bunches circling the strip as a storage ring radiate into a
    forward cone of half-angle 1/gamma boosted by D^4, D = 1/(gamma (1 - beta cos psi)): louder
    music raises gamma, narrowing each searchlight and pushing its critical frequency up the
    palette.
    """
    name = "au_synchrotron_beaming"
    seed = 53
    RING = N / (2.0 * np.pi)

    def setup(self):
        self.b = np.array([0.0, N / 2.0])
        self.cur = np.array([0.6, 0.6])
        self.gam = 3.0

    def step(self, f):
        for _ in range(self.new_beats(f)):
            self.b = np.append(self.b, self.rng.uniform(0, N))[-6:]
            self.cur = np.append(self.cur, 0.6 + 0.4 * fv(f.beat_strength))[-6:]
        self.cur = np.maximum(self.cur * math.exp(-0.08 * self.dt), 0.25)
        self.gam = _ema(self.gam, 2.0 + 14.0 * fv(f.energy), 2.0, self.dt)
        beta = math.sqrt(1.0 - 1.0 / self.gam ** 2)
        self.b = np.mod(self.b + 40.0 * self.dt, N)
        psi = (X[:, None] - (self.b[None, :] + N / 4.0)) / self.RING
        dop = 1.0 / (self.gam * (1.0 - beta * np.cos(psi)))
        i = (dop / (2.0 * self.gam)) ** 4
        lv = np.clip((i * self.cur[None, :]).sum(1), 0, 1)
        crit = min(self.gam ** 3 / 3000.0, 1.0)
        return self.shade(0.15 + 0.6 * crit + 0.25 * lv, 0.03 + 0.95 * lv)


class MeissnerExpulsion(MusicFx):
    """Magnetic Shield: a dark shield holds back the glow until a loud surge breaks through.

    Under the hood: A superconducting slab expels the bass-driven field, which decays inside as
    cosh(x/lambda)/cosh(a/lambda); past the critical field the order parameter collapses and
    flux floods in, then is pushed back out as the slab recovers.
    """
    name = "au_meissner_expulsion"
    seed = 54
    HALF = 42.0
    D = X - MID

    def setup(self):
        self.b0 = 0.0
        self.s = 1.0

    def step(self, f):
        self.b0 = _ema(self.b0, 0.1 + 0.8 * fv(f.low), 6.0, self.dt)
        target = 1.0 if self.b0 < 0.62 else 0.0
        self.s = _ema(self.s, target, 1.5 if target else 10.0, self.dt)
        lam = 3.0 / max(self.s, 0.03)
        inside = np.abs(self.D) < self.HALF
        prof = np.cosh(np.clip(self.D / lam, -60, 60)) / math.cosh(min(self.HALF / lam, 60.0))
        b = np.where(inside, self.b0 * prof, self.b0)
        return self.shade(0.15 + 0.5 * b + 0.3 * inside * self.s, 0.04 + 0.85 * b)


class StarkSplitting(MusicFx):
    """Vocal Aurora: thin lines of color split and fan apart as the voice rises.

    Under the hood: The Balmer lines (H-alpha to H-delta) on a 400-670 nm strip split by the
    linear Stark effect into components shifted by n k F (k = -(n-1)..n-1): mids and vocals
    raise the field F, so higher lines fan out wider, and treble broadens every component.
    """
    name = "au_stark_splitting"
    seed = 55

    def setup(self):
        centres, shifts, weights = [], [], []
        for lam, n, s in ((656.3, 3, 1.0), (486.1, 4, 0.7), (434.0, 5, 0.5), (410.2, 6, 0.4)):
            for k in range(-(n - 1), n):
                centres.append((lam - 400.0) / 270.0 * (N - 1))
                shifts.append(n * k)
                weights.append(s / math.sqrt(2 * n - 1))
        self.c = np.array(centres)
        self.k = np.array(shifts, dtype=np.float64)
        self.w = np.array(weights) * 1.6
        self.field = 0.0

    def step(self, f):
        pulse = 0.3 * fv(f.beat_strength) if self.new_beats(f) else 0.0
        self.field = _ema(self.field, max(fv(f.mid), fv(f.vocal)), 3.0, self.dt) + pulse
        width = 0.7 + 2.0 * fv(f.high)
        pos = self.c + 0.6 * self.k * self.field
        lor = width ** 2 / ((X[:, None] - pos[None, :]) ** 2 + width ** 2)
        lv = np.clip(lor @ self.w, 0, 1)
        return self.shade(POS, 0.02 + 0.9 * lv * (0.5 + 0.5 * fv(f.energy)))


# --- 56-65 artist's set: film scores, strings, voice, lo-fi and the drop ------------------

def _mixw(centres, width, weights, hues):
    """Blob level plus the brightness-weighted mean palette position of overlapping blobs."""
    lv = weighted_blobs(centres, width, weights)
    hue = weighted_blobs(centres, width, np.asarray(weights) * np.asarray(hues))
    return lv, np.where(lv > 1e-6, hue / np.maximum(lv, 1e-9), 0.5)


def _sigm(x):
    return 0.5 * (1.0 + np.tanh(x))


class SitarResonance(MusicFx):
    """Sitar Resonance: twelve shimmering strings ring out whenever the melody touches their
    note, with sympathetic fifths humming along under a buzzing sparkle.

    Under the hood: twelve segments tuned to the pitch classes; the peak pitch excites the
    nearest string and its fifth, each rings down over 1.5 s with a jawari-like buzz."""
    name = "au_sitar_resonance"
    seed = 101
    SEG = N / 12.0
    PC = np.clip(np.floor(X / (N / 12.0)), 0, 11).astype(np.int64)
    LOCAL = (X % (N / 12.0)) / (N / 12.0)
    KEYS = np.arange(12, dtype=np.float64)

    def setup(self):
        self.amp = np.zeros(12)

    def step(self, f):
        hz = float(f.peak_hz)
        mel = max(fv(f.mid), fv(f.vocal))
        if math.isfinite(hz) and hz > 60.0 and mel > 0.05:
            pc = (12.0 * math.log2(hz / 65.406)) % 12.0
            d = np.abs((self.KEYS - pc + 6.0) % 12.0 - 6.0)
            d5 = np.abs((self.KEYS - pc - 7.0 + 6.0) % 12.0 - 6.0)
            drive = np.exp(-(d / 0.45) ** 2) + 0.4 * np.exp(-(d5 / 0.45) ** 2)
            self.amp = np.minimum(1.0, self.amp + drive * mel * self.dt * 6.0)
        for _ in range(self.new_beats(f)):
            self.amp = np.minimum(1.0, self.amp + 0.25 * fv(f.beat_strength))
        self.amp *= math.exp(-self.dt / 1.5)
        a = self.amp[self.PC]
        mode = np.sin(np.pi * self.LOCAL) * (0.75 + 0.25 * np.sin(2 * np.pi * (3 * self.LOCAL - 1.7 * self.t)))
        buzz = 0.9 + 0.1 * noise(X / 1.5 + 9.0 * self.t, 102)
        return self.shade(self.PC / 12.0 + 0.04 * self.LOCAL, 0.06 + 0.9 * a * mode * buzz)


class BollywoodSpotlight(MusicFx):
    """Bollywood Spotlight: three warm spotlights sweep the stage, glide together onto the singer
    when the voice soars, and flare apart on every big beat.

    Under the hood: critically damped springs chase targets that blend random stage marks
    (picked on beats) with the centre in proportion to the vocal level."""
    name = "au_bollywood_spotlight"
    seed = 103
    SPREAD = np.array([-10.0, 0.0, 10.0])

    def setup(self):
        self.x = np.array([30.0, MID, N - 30.0])
        self.v = np.zeros(3)
        self.tgt = self.x.copy()
        self.flash = 0.0
        self.lv = 0.3

    def step(self, f):
        voc = fv(f.vocal)
        if self.new_beats(f):
            self.tgt = self.rng.uniform(15, N - 15, 3)
            self.flash = 0.25 + 0.2 * fv(f.beat_strength)
        target = self.tgt * (1.0 - voc) + (MID + self.SPREAD) * voc
        n, h = substeps(self.dt, 0.02)
        for _ in range(n):
            self.v += h * (9.0 * (target - self.x) - 6.0 * self.v)
            self.x += h * self.v
        self.flash *= math.exp(-4.0 * self.dt)
        self.lv = _ema(self.lv, 0.35 + 0.55 * max(voc, fv(f.energy)), 3.0, self.dt)
        width = 9.0 + 6.0 * (1.0 - voc)
        beams = np.exp(-((X[:, None] - self.x[None, :]) / width) ** 2)
        core = np.exp(-((X[:, None] - self.x[None, :]) / 2.5) ** 2)
        lv = (0.55 * beams + 0.45 * core).max(1) * (self.lv + self.flash)
        haze = 0.1 + 0.05 * noise(X / 12.0 + 0.2 * self.t, 104)
        return self.shade(0.1 + 0.25 * core.max(1) + 0.2 * POS, np.clip(haze + lv, 0, 1))


class FireworkFinale(MusicFx):
    """Firework Finale: every beat sends a shell climbing the strip that bursts into a shower of
    sparks, bigger when the music swells, crackling and twinkling as they fall.

    Under the hood: ballistic shells burst at their apex into sparks with quadratic-free drag
    and gravity; spark count follows the energy."""
    name = "au_firework_finale"
    seed = 105
    SH, SP = 6, 160

    def setup(self):
        self.sx = np.full(self.SH, -1.0)
        self.sv = np.zeros(self.SH)
        self.sh = np.zeros(self.SH)
        self.sn = np.zeros(self.SH)
        self.px = np.zeros(self.SP)
        self.pv = np.zeros(self.SP)
        self.age = np.full(self.SP, 99.0)
        self.life = np.ones(self.SP)
        self.hue = np.zeros(self.SP)

    def step(self, f):
        for _ in range(self.new_beats(f)):
            i = int(np.argmin(self.sx))
            if self.sx[i] < 0.0:
                self.sx[i], self.sv[i] = 0.0, float(self.rng.uniform(55, 80))
                self.sh[i], self.sn[i] = float(self.rng.random()), 14 + 26 * fv(f.energy)
        live = self.sx >= 0.0
        self.sv[live] -= 45.0 * self.dt
        self.sx[live] += self.sv[live] * self.dt
        burst = live & (self.sv < 8.0)
        for i in np.flatnonzero(burst):               # at most SH shells
            k = int(self.sn[i])
            slots = np.argsort(-self.age)[:k]
            self.px[slots] = self.sx[i]
            self.pv[slots] = self.rng.uniform(-1, 1, k) * self.rng.uniform(15, 45, k)
            self.age[slots] = 0.0
            self.life[slots] = self.rng.uniform(1.2, 2.2, k)
            self.hue[slots] = self.sh[i] + 0.08 * self.rng.standard_normal(k)
            self.sx[i] = -1.0
        self.pv = self.pv * math.exp(-1.8 * self.dt) - 12.0 * self.dt
        self.px += self.pv * self.dt
        self.age += self.dt
        on = self.age < self.life
        fade = np.clip(1.0 - self.age[on] / self.life[on], 0, 1)
        twinkle = np.where(fade < 0.35, 0.5 + 0.5 * np.sin(40.0 * self.age[on] + self.hue[on] * 50.0), 1.0)
        lv, hue = _mixw(self.px[on], 1.2, fade ** 1.5 * twinkle, self.hue[on])
        rising = live & ~burst & (self.sx >= 0.0)
        lv = lv + weighted_blobs(self.sx[rising], 1.0, 0.7)
        return self.shade(hue, np.clip(0.04 + lv, 0, 1))


class VelvetWave(MusicFx):
    """Velvet Wave: a deep, full-strip swell woven from three soft waves (bass long, voice in the
    middle, treble fine) that breathe with each part of the mix.

    Under the hood: three travelling cosines whose amplitudes follow the low, melodic and high
    bands and whose phases drift with the energy."""
    name = "au_velvet_wave"
    seed = 107
    KS = 2.0 * np.pi / np.array([148.0, 37.0, 12.0])
    W = np.array([1.0, 0.7, 0.4])

    def setup(self):
        self.ph = np.zeros(3)

    def step(self, f):
        amps = np.array([fv(f.low), max(fv(f.mid), fv(f.vocal)), fv(f.high)]) * self.W
        self.ph += self.dt * np.array([0.35, 0.8, 1.6]) * (0.6 + fv(f.energy))
        s = np.cos(np.outer(X, self.KS) - self.ph) @ amps
        tot = float(amps.sum())
        lv = 0.22 + 0.5 * tot / 2.1 + 0.35 * s / 2.1
        return self.shade(0.5 + 0.3 * s / max(tot, 0.3) + 0.1 * POS, np.clip(lv, 0, 1))


class GoldenLotus(MusicFx):
    """Golden Lotus: a lotus of light opens from the centre as the melody swells, its petals
    multiplying with brighter music and pulsing outward on the beat.

    Under the hood: mirrored cos^2 petals inside a radius that follows the melodic drive, with
    the petal count set by the centroid and a sprung outward pulse on beats."""
    name = "au_golden_lotus"
    seed = 109
    D = np.abs(X - MID)

    def setup(self):
        self.open = 0.2
        self.k = 5.0
        self.pulse = 0.0
        self.pv = 0.0

    def step(self, f):
        mel = max(fv(f.mid), fv(f.vocal), fv(f.energy))
        self.open = _ema(self.open, 0.25 + 0.75 * mel, 1.2, self.dt)
        self.k = _ema(self.k, 3.0 + 5.0 * fv(f.centroid), 0.6, self.dt)
        if self.new_beats(f):
            self.pv += 6.0 * fv(f.beat_strength)
        n, h = substeps(self.dt, 0.02)
        for _ in range(n):
            self.pv += h * (-30.0 * self.pulse - 6.0 * self.pv)
            self.pulse += h * self.pv
        r = 6.0 + 60.0 * self.open + 4.0 * self.pulse
        s = self.D / r
        petals = np.cos(np.pi * self.k * s) ** 2 * np.clip((1.0 - s) / 0.15, 0, 1) * (1.0 - 0.5 * np.clip(s, 0, 1))
        heart = np.exp(-(self.D / 4.0) ** 2)
        return self.shade(0.12 + 0.2 * np.clip(s, 0, 1) + 0.15 * heart,
                          np.clip(0.1 + 0.7 * petals + 0.6 * heart, 0, 1))


class DholThunder(MusicFx):
    """Dhol Thunder: every kick rolls a thick wave in from both ends that crashes together in the
    middle in a bright bloom, over a deep glow that swells with the sub-bass.

    Under the hood: mirrored wavefronts launched per beat, a centre bloom when they meet, and
    an end-weighted sub-bass glow."""
    name = "au_dhol_thunder"
    seed = 111
    DEND = np.minimum(X, N - 1 - X)

    def setup(self):
        self.r = np.zeros(0)
        self.a = np.zeros(0)
        self.bloom = 0.0

    def step(self, f):
        for _ in range(self.new_beats(f)):
            self.r = np.append(self.r, 0.0)[-6:]
            self.a = np.append(self.a, 0.5 + 0.5 * fv(f.beat_strength))[-6:]
        self.r += (70.0 + 40.0 * fv(f.energy)) * self.dt
        met = self.r >= MID
        if met.any():
            self.bloom = max(self.bloom, float(self.a[met].max()))
        self.r, self.a = self.r[~met], self.a[~met]
        self.bloom *= math.exp(-3.0 * self.dt)
        waves = (np.exp(-((self.DEND[:, None] - self.r[None, :]) / 5.0) ** 2) * self.a[None, :]).sum(1)
        deep = 0.5 * fv(f.low) * np.exp(-self.DEND / 30.0)
        bloom = self.bloom * np.exp(-((X - MID) / (8.0 + 20.0 * (1.0 - self.bloom))) ** 2)
        lv = np.clip(waves + deep + bloom, 0, 1)
        return self.shade(0.15 + 0.4 * np.clip(waves, 0, 1) + 0.3 * bloom, 0.04 + 0.96 * lv)


class RagaRibbon(MusicFx):
    """Raga Ribbon: the melody leaves a glowing ribbon that unspools from the centre, its colour
    tracing every rise, fall and ornament of the tune.

    Under the hood: a scrolling history of the smoothed log pitch and melodic level, mirrored
    outward from the centre at 30 LEDs per second."""
    name = "au_raga_ribbon"
    seed = 113
    HALF = N // 2
    FADE = np.exp(-np.arange(N // 2) / 45.0)

    def setup(self):
        self.pitch = np.full(self.HALF, 0.5)
        self.lv = np.zeros(self.HALF)
        self.acc = 0.0
        self.cur = 0.5

    def step(self, f):
        p = _log_pitch(f, 80.0, 5.0)
        mel = max(fv(f.vocal), fv(f.mid))
        if p > 0.0:
            self.cur = _ema(self.cur, p, 12.0, self.dt)
        self.acc += self.dt * 30.0
        k = min(int(self.acc), self.HALF)
        self.acc -= k
        if k:
            self.pitch = np.concatenate((np.full(k, self.cur), self.pitch[:-k]))
            self.lv = np.concatenate((np.full(k, mel), self.lv[:-k]))
        else:
            self.pitch[0], self.lv[0] = self.cur, mel
        side = self.lv * self.FADE
        pos = np.concatenate((self.pitch[::-1], self.pitch))
        lv = np.concatenate((side[::-1], side))
        return self.shade(0.05 + 0.9 * pos, 0.06 + 0.85 * lv)


class StringSection(MusicFx):
    """String Section: long glowing bow strokes sweep back and forth along the strip, leaving a
    warm sustained trail that trembles with vibrato as the strings swell.

    Under the hood: a bow point whose speed follows the melodic drive, reversing at the ends and
    on beats, painting a trail whose decay lengthens with sustained playing."""
    name = "au_string_section"
    seed = 115

    def setup(self):
        self.bow = 20.0
        self.dirn = 1.0
        self.trail = np.zeros(N)
        self.ph = 0.0

    def step(self, f):
        mel = max(fv(f.mid), fv(f.vocal))
        if self.new_beats(f):
            self.dirn = -self.dirn
        self.bow += self.dirn * (25.0 + 70.0 * mel) * self.dt
        if self.bow > N - 8.0:
            self.bow, self.dirn = N - 8.0, -1.0
        elif self.bow < 8.0:
            self.bow, self.dirn = 8.0, 1.0
        self.trail = np.maximum(self.trail * math.exp(-self.dt / (0.6 + 1.6 * mel)),
                                blob(self.bow, 3.0) * (0.4 + 0.6 * mel))
        self.ph = (self.ph + self.dt * 2.0 * np.pi * 5.5) % (2.0 * np.pi)
        vib = 0.85 + 0.15 * np.sin(self.ph + X / 4.0)
        lv = self.trail * vib + 0.9 * blob(self.bow, 1.5) * (0.3 + 0.7 * mel)
        return self.shade(0.3 + 0.4 * np.clip(self.trail, 0, 1) + 0.2 * POS, np.clip(0.05 + lv, 0, 1))


class BassCanyon(MusicFx):
    """Bass Canyon: the sub-bass carves a dark canyon through a bright field, its glowing walls
    thrown wide by every kick while treble dust glitters across the plain.

    Under the hood: a sprung canyon half-width tracking the low band, kicked open on beats, with
    soft walls and a noise-textured field outside."""
    name = "au_bass_canyon"
    seed = 117
    D = np.abs(X - MID)

    def setup(self):
        self.w = 4.0
        self.v = 0.0

    def step(self, f):
        target = 4.0 + 50.0 * fv(f.low)
        if self.new_beats(f):
            self.v += 60.0 * fv(f.beat_strength)
        n, h = substeps(self.dt, 0.02)
        for _ in range(n):
            self.v += h * (25.0 * (target - self.w) - 8.0 * self.v)
            self.w = max(self.w + h * self.v, 2.0)
        inside = _sigm((self.w - self.D) / 1.5)
        walls = np.exp(-((self.D - self.w) / 2.5) ** 2)
        dust = np.clip(noise(X / 1.2 + 6.0 * self.t, 118) - 0.55, 0, 1) * 2.0 * fv(f.high)
        field = 0.35 + 0.25 * noise(X / 20.0 + 0.1 * self.t, 119)
        lv = (1.0 - inside) * (field + dust) + 0.9 * walls + 0.04 * inside
        return self.shade(0.2 + 0.6 * self.D / MID * (1.0 - inside) + 0.15 * walls, np.clip(lv, 0, 1))


class ConfettiDrop(MusicFx):
    """Confetti Drop: as the build rises, confetti gathers and sparkles in the middle, then the
    drop blasts it out across the strip to flutter down in every colour.

    Under the hood: a fast-vs-slow energy envelope detects the build; a beat after it (or a
    very strong beat) releases the swarm with random velocities, drag and flutter."""
    isolate = (0.12, 0.3, 5)          # region isolation: exact darkness away from the lit regions
    name = "au_confetti_drop"
    seed = 120
    C = 64

    def setup(self):
        self.x = MID + self.rng.normal(0.0, 2.0, self.C)
        self.v = np.zeros(self.C)
        self.hue = self.rng.random(self.C)
        self.t_drop = 99.0
        self.e_fast = 0.0
        self.e_slow = 0.0

    def step(self, f):
        e = fv(f.energy)
        self.e_fast = _ema(self.e_fast, e, 4.0, self.dt)
        self.e_slow = _ema(self.e_slow, e, 0.4, self.dt)
        build = max(self.e_fast - self.e_slow, 0.0)
        beats = self.new_beats(f)
        self.t_drop += self.dt
        if beats and self.t_drop > 4.0 and (build > 0.12 or (fv(f.beat_strength) > 0.85 and self.t_drop > 8.0)):
            self.v = self.rng.uniform(-1, 1, self.C) * self.rng.uniform(25, 75, self.C)
            self.t_drop = 0.0
        flying = self.t_drop < 3.5
        if flying:
            self.v *= math.exp(-1.6 * self.dt)
            self.x += self.v * self.dt + self.dt * 6.0 * np.sin(9.0 * self.t + self.hue * 20.0)
            weight = np.full(self.C, 0.9 * max(1.0 - self.t_drop / 3.5, 0.0) ** 0.7)
        else:
            spot = MID + 6.0 * np.sin(self.hue * 40.0 + 0.8 * self.t) * (0.3 + 4.0 * build)
            self.x += self.dt * 2.0 * (spot - self.x)
            weight = (0.25 + 1.5 * build + 0.3 * e) * (0.6 + 0.4 * np.sin(7.0 * self.t + self.hue * 30.0))
        self.x = np.clip(self.x, 0.0, N - 1.0)
        lv, hue = _mixw(self.x, 1.0, weight, self.hue)
        return self.shade(hue, np.clip(0.04 + lv, 0, 1))


EFFECTS: dict[str, Callable[[], Effect]] = {cls.name: cls for cls in (
    BassShockwave, KickFountain, RippleTank, FormantBands, HarmonicLadder,
    SpectralMirror, OnsetSparks, VuMeter, CenterVu, BeatComets,
    DopplerWave, ResonantStrings, SoftFlash, VocalGlow, BassBreath,
    TrebleGlitter, PressureWave, RipplePool, SpectrumScroll, TempoPendulum,
    EnergyTide, OvertoneShimmer, CrestLightning, GravityWell, BandSplit,
    ChladniNodes, KuramotoLock, SeismicWaves, FerrofluidSpikes, MachCone,
    AxonSpikes, FaradayRipples, FputRecurrence, Sonoluminescence, LangmuirPackets,
    StochasticResonance, FeigenbaumCascade, QuantumZeno, BraggDiffraction, CasimirVacuum,
    BzClock, LorentzCyclotron, PiezoFracture, AcousticLevitation, HopfCycles,
    MathieuTongues, AndersonLocalization, VacuumRabi, FermiSea, KondoCloud,
    JosephsonSlips, LandauZener, SynchrotronBeaming, MeissnerExpulsion, StarkSplitting,
    SitarResonance, BollywoodSpotlight, FireworkFinale, VelvetWave, GoldenLotus,
    DholThunder, RagaRibbon, StringSection, BassCanyon, ConfettiDrop,
)}

# Task 23 phase 5: per-effect brightness calibration, (ceiling, curve) as in fx_ambient.tone(). Fitted per effect
# as the mildest pair that meets tests/fxmusic.STANDARD on three palettes and keeps the animation and its beat
# response. Never applied to the effects with an audio-region isolation fix or an over-budget wash.
_CALIBRATION: dict[str, tuple[float, float]] = {
    # batch 1 (au_acoustic_levitation .. au_crest_lightning)
    'au_bass_shockwave': (0.75, 1.0), 'au_bz_clock': (0.9, 0.85), 'au_crest_lightning': (0.9, 0.8),
    # batch 2 (au_dhol_thunder .. au_kick_fountain)
    'au_fermi_sea': (1.0, 0.85), 'au_harmonic_ladder': (0.85, 0.95), 'au_josephson_slips': (0.6, 0.95),
    # batch 3 (au_kondo_cloud .. au_ripple_pool)
    'au_landau_zener': (0.95, 1.0), 'au_langmuir_packets': (0.6, 1.0), 'au_onset_sparks': (0.75, 1.0),
    'au_piezo_fracture': (0.55, 0.95), 'au_raga_ribbon': (0.9, 0.9), 'au_ripple_pool': (0.85, 0.95),
    # batch 4 (au_ripple_tank .. au_vu_meter)
    'au_sitar_resonance': (0.95, 1.0), 'au_sonoluminescence': (0.6, 1.0), 'au_stark_splitting': (0.95, 1.0),
    'au_vocal_glow': (0.95, 1.0),
}
for _key, (_ceil, _curve) in _CALIBRATION.items():
    EFFECTS[_key].ceiling, EFFECTS[_key].curve = _ceil, _curve

merge_effects(EFFECTS)
