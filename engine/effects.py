"""Per-LED spatial effects.

Every effect renders a float32 (NUM_LEDS, 3) array of perceptual (sRGB-encoded)
values in [0, 1]. Motion always integrates scene.dt; pixels meant to be off are
exactly 0. Per-frame work is vectorised over the 148 LEDs.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np

from engine.color import GradientPalette
from engine.config import NUM_LEDS
from engine.dsp import AudioFeatures
from engine.motion import PhaseAccumulator, noise1d

_X = np.arange(NUM_LEDS, dtype=np.float64)

# --- shared helpers ------------------------------------------------------------


@dataclass
class Scene:
    dt: float
    t: float
    features: AudioFeatures
    palette: GradientPalette
    valence: float = 0.0
    arousal: float = 0.0
    speed: float = 1.0
    solid_rgb: tuple[float, float, float] = (1.0, 0.0, 0.3)   # perceptual 0-1


class Effect:
    name: str = "effect"
    encoded: bool = False  # False: output is perceptual and still needs the gamma LUT

    def on_activate(self) -> None:
        """Called when a cached instance becomes the active effect again."""

    def render(self, scene: Scene) -> np.ndarray:
        raise NotImplementedError


def _smoothstep(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _out(rgb: np.ndarray) -> np.ndarray:
    return np.clip(rgb, 0.0, 1.0).astype(np.float32)


# --- Emerald wave / flowing river -----------------------------------------------

_NOISE_PERIOD = 256
_CELL = 18.0            # LEDs per cell of the coarse noise layer
_X_COARSE = _X / _CELL
_X_FINE = _X / 7.0 + 40.0
# noise1d reaches only about +-0.65 per layer (about +-0.85 for the two-layer sum, with
# 5%/95% percentiles near +-0.41), so the thresholds sit well inside that: troughs go to
# true dark and crests reach full level.
_DARK_BELOW = -0.25
_BRIGHT_ABOVE = 0.35
# palette position = mid + span*u; centred a little below 0.5 so crests stay green, not mint
_PALETTE_MID = 0.45
_PALETTE_SPAN = 0.4


class _NoiseRiver(Effect):
    """Advection of a two-layer noise field toward increasing LED index."""

    seed = 0

    def __init__(self):
        self._phase = PhaseAccumulator(period=_NOISE_PERIOD)
        self._phase_fine = PhaseAccumulator(period=_NOISE_PERIOD)

    def _palette(self, scene: Scene) -> GradientPalette:
        return scene.palette

    def render(self, scene: Scene) -> np.ndarray:
        f = scene.features
        leds_per_s = (4.0 + 28.0 * f.centroid + 16.0 * f.energy) * scene.speed
        cells_per_s = leds_per_s / _CELL
        phi = self._phase.advance(cells_per_s, scene.dt)
        # the fine layer has its own wrapped phase so it stays continuous at the wrap
        phi_fine = self._phase_fine.advance(1.7 * cells_per_s, scene.dt)
        u = (noise1d(_X_COARSE - phi, self.seed, _NOISE_PERIOD)
             + 0.5 * noise1d(_X_FINE - phi_fine, self.seed, _NOISE_PERIOD))
        colour = self._palette(scene).sample(_PALETTE_MID + _PALETTE_SPAN * u).astype(np.float64)
        level = _smoothstep(_DARK_BELOW, _BRIGHT_ABOVE, u) * (0.25 + 0.75 * f.energy)
        return _out(colour * level[:, None])


class FlowingRiver(_NoiseRiver):
    name = "flowing_river"
    seed = 5

    def __init__(self, palette_override: GradientPalette | None = None):
        super().__init__()
        self.palette_override = palette_override

    def _palette(self, scene: Scene) -> GradientPalette:
        return self.palette_override or scene.palette


EFFECTS: dict[str, Callable[[], Effect]] = {
    "flowing_river": FlowingRiver,
}


def merge_effects(extra: dict[str, Callable[[], Effect]]) -> None:
    """Add a module's effects to EFFECTS. Safe to call more than once."""
    EFFECTS.update(extra)


def _merge_split_modules() -> None:
    # Deferred (but static, so PyInstaller sees them) imports: the fx_* modules
    # import Scene and Effect from this one, which are defined by now.
    from engine import fx_ambient, fx_beat, fx_rivers
    for mod in (fx_rivers, fx_beat, fx_ambient):
        merge_effects(getattr(mod, "EFFECTS", {}))


_merge_split_modules()

ALIASES: dict[str, str] = {
    "kinetic_shockwave": "pulse",
    "molten_magma": "lava_flow",
    "contra_flow": "cyber_stream",
    "warm_hearth": "candle",
    "deep_sleep_478": "breathe",
}


def get_effect(name: str) -> Effect:
    """Retrieve effect by name or alias."""
    target = ALIASES.get(name, name)
    factory = EFFECTS.get(target)
    if factory is None:
        raise KeyError(f"Unknown effect: {name!r}")
    return factory()
