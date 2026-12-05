"""Shared helpers for effect tests."""
from __future__ import annotations

import dataclasses

import numpy as np

from engine.color import EMERALD
from engine.dsp import AudioFeatures
from engine.effects import Scene


def feat(**kw) -> AudioFeatures:
    kw.setdefault("is_silent", False)
    return dataclasses.replace(AudioFeatures.SILENT, **kw)


def run(effect, frames: int, dt: float = 1 / 40, features=None, **scene_kw) -> list:
    scene_kw.setdefault("palette", EMERALD)
    out = []
    t = 0.0
    for i in range(frames):
        if callable(features):
            f = features(i)
        else:
            f = features if features is not None else AudioFeatures.SILENT
        scene = Scene(dt=dt, t=t, features=f, **scene_kw)
        out.append(effect.render(scene))
        t += dt
    return out


def lum(frame) -> float:
    f = np.asarray(frame, dtype=np.float64)
    return float((f * np.array([0.2126, 0.7152, 0.0722])).sum(axis=1).mean())


def lin_lum(frame) -> float:
    """Mean relative luminance of the emitted light (WCAG 2.3.1 measures flashes on this)."""
    from engine.config import GAMMA
    f = np.clip(np.asarray(frame, dtype=np.float64), 0.0, 1.0) ** GAMMA
    return float((f * np.array([0.2126, 0.7152, 0.0722])).sum(axis=1).mean())
