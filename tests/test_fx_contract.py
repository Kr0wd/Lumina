"""Every panel mode id has its own effect, and every effect honours the same contract."""
import time
from dataclasses import replace
from html.parser import HTMLParser
from pathlib import Path

import numpy as np
import pytest

from engine.dsp import AudioFeatures
from engine.effects import EFFECTS
from engine.renderer import resolve_preset
from tests.fxkit import feat, lum, run

INDEX = Path(__file__).resolve().parent.parent / "static" / "index.html"
TABS = {"musicModesTabContent", "flowingModesTabContent", "ambientModesTabContent"}
VOID = {"input", "br", "img", "hr", "meta", "link"}


class _Modes(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack = []          # (tag, inside-a-mode-tab)
        self.modes = []

    def handle_starttag(self, tag, attrs):
        if tag in VOID:
            return
        a = dict(attrs)
        inside = (bool(self.stack) and self.stack[-1][1]) or a.get("id") in TABS
        if inside and a.get("data-mode") and a["data-mode"] not in self.modes:
            self.modes.append(a["data-mode"])
        self.stack.append((tag, inside))

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        while self.stack:
            if self.stack.pop()[0] == tag:
                break


def _panel_modes():
    # Custom Effects cards are built in app.js from CUSTOM_FX (Audio, Motion, Ambient).
    import re
    js = (INDEX.parent / "app.js").read_text(encoding="utf-8")
    return list(dict.fromkeys(re.findall(r'\["((?:au|mo|am)_[a-z_]+)", ', js)))


PANEL_MODES = _panel_modes()


def test_panel_has_one_hundred_ninety_five_modes():
    assert len(PANEL_MODES) == 195


@pytest.mark.parametrize("mode", PANEL_MODES)
def test_every_panel_mode_has_its_own_effect(mode):
    assert mode in EFFECTS and resolve_preset(mode) == mode


@pytest.mark.parametrize("mode", PANEL_MODES)
def test_effect_contract(mode):
    e = EFFECTS[mode]()
    for f in run(e, 3, features=AudioFeatures.SILENT):                     # silence from frame 1
        assert f.shape == (148, 3) and f.dtype == np.float32 and np.isfinite(f).all()
        assert f.min() >= 0.0 and f.max() <= 1.0
    loud = feat(low=1, mid=1, high=1, energy=1, flux=1, beat_strength=1, vocal=1, bpm=128)
    stall = run(e, 1, dt=1.0, features=loud)[0]                              # one long frame
    assert np.isfinite(stall).all() and stall.min() >= 0.0 and stall.max() <= 1.0
    e2 = EFFECTS[mode]()
    run(e2, 5, features=feat(beat_count=0))
    e2.on_activate()
    burst = run(e2, 1, features=feat(beat_count=50))[0]                      # reactivation
    assert lum(burst) <= 0.95


@pytest.mark.parametrize("mode", PANEL_MODES)
def test_effect_is_fast_enough(mode):
    # Median of 5 repeats of 200 frames, so a loaded machine cannot fail it on one slow run.
    e = EFFECTS[mode]()
    fs = feat(energy=0.7, low=0.7, bpm=120, beat_count=0)
    per_frame = []
    for _ in range(5):
        t0 = time.perf_counter()
        run(e, 200, features=lambda i: replace(fs, beat_count=i // 10))
        per_frame.append((time.perf_counter() - t0) / 200)
    assert sorted(per_frame)[2] < 0.0015


@pytest.mark.parametrize("mode", PANEL_MODES)
def test_every_panel_mode_runs_its_engine_effect_through_set_mode(mode):
    # A real MusicEngine.set_mode, as the panel's mode buttons call it: no panel id may
    # be diverted to an IC pattern or a native WLED effect instead of its own effect.
    from types import SimpleNamespace

    import app
    from tests.test_renderer import make
    engine = app.MusicEngine(SimpleNamespace(get_profile=lambda *a: None))
    engine.wled_native_fx, engine.wled_native_fx_name = 9, "Rainbow"
    engine.hardware_pattern_idx = 7
    engine.set_mode(mode)
    assert engine.hardware_pattern_idx is None
    assert engine.wled_native_fx is None
    assert engine.get_effective_mode() == mode
    r, view, _, _ = make(mode=engine.mode, hardware_pattern_idx=engine.hardware_pattern_idx)
    assert resolve_preset(view.get_effective_mode()) == mode
    assert r.tick(1 / 40) is not None
