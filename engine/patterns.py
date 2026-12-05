"""Vectorized renderer for the 210 hardware-style patterns.

Port of the per-pixel Python loops in app.py. One shared phase, measured in
LEDs, advances by speed * dt. Chases wrap it at stride * n_colours so the loop
point lands on an identical frame (no seam). Every category draws with
fractional positions and one-LED soft edges instead of integer truncation.
Output is perceptual float32 (148, 3) in [0, 1]. Master brightness is never
applied here (WLED bri is the only master); `swell` scales the final colour.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from engine.color import GradientPalette
from engine.config import FPS, NUM_LEDS
from engine.motion import PhaseAccumulator

# speed 50 == 0.012 of the strip per frame at 40 FPS == 71.04 LEDs per second
LEDS_PER_S_AT_50 = 0.012 * FPS * NUM_LEDS
_DEFAULT_COLOURS = ("#FF0050", "#00C8FF")  # used when a pid is missing from the data
_BG_LEVEL = 0.35
_WAVE_PERIOD = 37.0  # single-colour flow wave; 148 = 4 * 37 so it loops cleanly
_CHASES = {"Horse Race": (5, 16), "Color Runs & Chases": (6, 12)}  # (runner, gap) in LEDs


def _hex_to_rgb01(h: str) -> np.ndarray:
    h = h.lstrip("#")
    return np.array([int(h[k:k + 2], 16) for k in (0, 2, 4)], dtype=np.float64) / 255.0


def _ramp(x):
    return np.clip(x, 0.0, 1.0)


class PatternRenderer:
    def __init__(self, patterns: list[dict]):
        self._patterns = {int(p["id"]): p for p in patterns}
        self._palettes: dict[int, GradientPalette] = {}
        self._i = np.arange(NUM_LEDS, dtype=np.float64)
        self._phase = PhaseAccumulator(period=float(NUM_LEDS))

    def __len__(self) -> int:
        return len(self._patterns)

    @property
    def patterns(self) -> dict[int, dict]:
        return self._patterns

    @classmethod
    def default(cls) -> "PatternRenderer":
        path = Path(__file__).resolve().parent.parent / "static" / "patterns_data.json"
        return cls(json.loads(path.read_text(encoding="utf-8")))

    # -- pattern lookup ---------------------------------------------------
    def _info(self, pid: int):
        p = self._patterns.get(pid) or {}
        colours = np.array([_hex_to_rgb01(h) for h in (p.get("colors") or _DEFAULT_COLOURS)])
        name = p.get("name", "")
        sign = -1.0 if p.get("direction") == "backward" else 1.0
        has_bg = " ON " in name.upper()
        eff = colours[1:] if (has_bg and len(colours) > 1) else colours
        return p.get("category", ""), name, sign, colours, eff, has_bg

    def loop_length(self, pid: int) -> float:
        """Phase (in LEDs) after which the pattern repeats exactly."""
        category, _, _, _, eff, _ = self._info(pid)
        if category in _CHASES:
            runner, gap = _CHASES[category]
            return float((runner + gap) * len(eff))
        return float(NUM_LEDS)

    @property
    def phase_leds(self) -> float:
        return self._phase.phase

    @phase_leds.setter
    def phase_leds(self, value: float) -> None:
        self._phase.phase = value % self._phase.period

    # -- rendering --------------------------------------------------------
    def render(self, pid: int, dt: float, speed: int, swell: float) -> np.ndarray:
        category, name, sign, colours, eff, has_bg = self._info(pid)
        loop = self.loop_length(pid)
        self._phase.period = loop
        self._phase.phase %= loop  # switching pid keeps running
        p = self._phase.advance(LEDS_PER_S_AT_50 * (speed / 50.0), dt)

        bg = colours[0] * _BG_LEVEL if has_bg else np.zeros(3)
        s = (sign * p) % NUM_LEDS  # signed travel around the strip

        if category in _CHASES:
            cov, col = self._chase(category, sign, p, eff)
        elif category == "Trailing":
            cov, col = self._trailing(s, sign, eff, bg)
        elif category == "Follow Spot & Flutter":
            cov, col = self._spot(s, eff, "FLUTTER" in name.upper())
        elif category == "Curtains & Splits":
            cov, col = self._curtains(s, eff, "OPEN" in name.upper())
        elif category == "Swabs":
            cov, col = self._swabs(p, sign, s, eff)
        elif category == "Strobe, Hop & Gradual":
            cov, col = self._hop(s, eff)
        else:
            out = self._flow(eff, s, p, sign)
            return (np.clip(out, 0.0, 1.0) * swell).clip(0.0, 1.0).astype(np.float32)

        out = bg * (1.0 - cov[:, None]) + col * cov[:, None]
        return (np.clip(out, 0.0, 1.0) * swell).clip(0.0, 1.0).astype(np.float32)

    # -- categories: each returns (coverage (N,), colour (N,3)) ------------
    def _chase(self, category, sign, p, eff):
        runner, gap = _CHASES[category]
        stride = runner + gap
        x = self._i - sign * p + 0.5
        k = np.floor(x / stride)
        m = x - k * stride - 0.5  # in [-0.5, stride - 0.5): continuous across runners
        cov = _ramp(m + 0.5) * _ramp(runner + 0.5 - m)
        col = eff[k.astype(np.int64) % len(eff)]
        if category == "Horse Race":  # white-hot leading head
            head_pos = (runner - 1) if sign > 0 else 0
            w = _ramp(1.0 - np.abs(m - head_pos))[:, None]
            col = np.clip(col * (1.0 + 0.25 * w) + (30.0 / 255.0) * w, 0.0, 1.0)
        return cov, col

    def _trailing(self, s, sign, eff, bg):
        N, tail = float(NUM_LEDS), 18.0
        comets = min(3, max(1, len(eff)))
        heads = (s + np.arange(comets) * (N / comets)) % N  # (K,)
        dist = (sign * (heads[None, :] - self._i[:, None])) % N  # (N, K)
        decay = (np.maximum(tail - dist, 0.0) / tail) ** 2.2
        c = decay[:, :, None] * eff[np.arange(comets) % len(eff)][None, :, :]
        w = (_ramp(1.0 - dist) * (dist < tail))[:, :, None]  # white-hot head
        c = c * (1.0 - 0.3 * w) + 0.3 * w
        best = np.argmax(c.sum(axis=2), axis=1)
        pick = c[np.arange(NUM_LEDS), best]
        col = np.where((pick.sum(axis=1) > bg.sum())[:, None], pick, bg)
        return np.ones(NUM_LEDS), col

    def _spot(self, s, eff, flutter):
        N, radius = float(NUM_LEDS), 8.0
        d = np.abs(self._i - s)
        d = np.minimum(d, N - d)
        ease = np.where(d <= radius, 0.5 * (1.0 + np.cos(math.pi * d / radius)), 0.0)
        mod = (0.65 + 0.35 * math.sin(s / N * 30.0 * math.pi)) if flutter else 1.0
        return ease * mod, np.broadcast_to(eff[int(s / N * len(eff)) % len(eff)], (NUM_LEDS, 3))

    def _curtains(self, s, eff, is_open):
        half = NUM_LEDS // 2
        span = (math.sin(s / NUM_LEDS * 2.0 * math.pi) * 0.5 + 0.5) * half
        d = np.abs(self._i - half)
        cov = _ramp(span - d + 0.5) if is_open else _ramp(d - (half - span) + 0.5)
        return cov, eff[(d / max(1, half) * len(eff)).astype(np.int64) % len(eff)]

    def _swabs(self, p, sign, s, eff):
        N = float(NUM_LEDS)
        ph = (p / N * 2.0) % 2.0
        head = (ph if ph < 1.0 else 2.0 - ph) * N
        cov = _ramp(head - self._i + 0.5) if sign > 0 else _ramp(self._i - (N - head) + 0.5)
        return cov, np.broadcast_to(eff[int(s / N * len(eff)) % len(eff)], (NUM_LEDS, 3))

    def _hop(self, s, eff):
        block = 8
        slots = max(1, NUM_LEDS // block)
        slot = int(s / NUM_LEDS * slots) % slots
        start = slot * block
        cov = _ramp(self._i - start + 0.5) * _ramp(start + block - self._i)
        return cov, np.broadcast_to(eff[slot % len(eff)], (NUM_LEDS, 3))

    def _flow(self, eff, s, p, sign):
        n = len(eff)
        if n == 1:  # moving brightness wave so a single colour is not a flat bar
            phase = (sign * p) / _WAVE_PERIOD
            level = 0.15 + 0.85 * (0.5 + 0.5 * np.cos(2.0 * math.pi * (self._i / _WAVE_PERIOD - phase)))
            return eff[0][None, :] * level[:, None]
        key = hash(eff.tobytes())
        pal = self._palettes.get(key)
        if pal is None:
            pal = GradientPalette([(k / n, tuple(c * 255.0)) for k, c in enumerate(eff)], cyclic=True)
            self._palettes[key] = pal
        return pal.sample(self._i / NUM_LEDS * (n / 2.0) + s / NUM_LEDS)
