import json

import numpy as np

import tray_app


class FakeRecorder:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def record(self, block):
        return np.zeros(block, dtype=np.float32)


class FakeBackend:
    def default_device_name(self):
        return "fake-speakers"

    def open(self, name, rate, block):
        return FakeRecorder()


class DeadBackend(FakeBackend):
    def open(self, name, rate, block):
        raise OSError("no such device")


def _run(tmp_path, monkeypatch, backend):
    monkeypatch.setattr(tray_app, "_CAPTURE_WINDOW_S", 0.05)
    monkeypatch.setattr(tray_app, "_CAPTURE_TIMEOUT_S", 0.2)
    out = tmp_path / "r.json"
    code = tray_app.selftest(str(out), capture_backend=backend)
    return code, json.loads(out.read_text(encoding="utf-8"))


def test_selftest_writes_passing_report(tmp_path, monkeypatch):
    code, r = _run(tmp_path, monkeypatch, FakeBackend())
    assert code == 0
    assert r["patterns_loaded"] == 210
    assert r["static_ok"] is True
    assert r["frame_ms_p99"] < 3.0
    assert "numpy_version" in r


def test_selftest_receives_a_block_through_loopback_capture(tmp_path, monkeypatch):
    _, r = _run(tmp_path, monkeypatch, FakeBackend())
    assert r["capture_opened"] is True
    assert r["device_name"] == "fake-speakers"
    assert r["underruns"] == 0


def _fast_clock(monkeypatch):
    """Exit-code checks about capture must not depend on how busy the machine is."""
    clock = {"t": 0.0}

    def tick():
        clock["t"] += 0.0001
        return clock["t"]

    monkeypatch.setattr(tray_app, "_perf_counter", tick)


def test_selftest_reports_a_capture_that_never_delivers(tmp_path, monkeypatch):
    _fast_clock(monkeypatch)
    code, r = _run(tmp_path, monkeypatch, DeadBackend())
    assert code == 0                                # capture is reported, not an exit condition
    assert r["capture_opened"] is False
    assert r["underruns"] is None                   # nothing measured, so no claim of zero


def test_selftest_underruns_are_measured_from_the_capture(tmp_path, monkeypatch):
    from engine import audio

    real_deliver = audio.LoopbackCapture._deliver

    def counting(self, arr):
        self.underruns = 7
        real_deliver(self, arr)

    monkeypatch.setattr(audio.LoopbackCapture, "_deliver", counting)
    _, r = _run(tmp_path, monkeypatch, FakeBackend())
    assert r["underruns"] == 7


def test_selftest_timing_covers_every_effect_and_every_pattern(tmp_path, monkeypatch):
    from engine import renderer as renderer_mod
    from engine.effects import EFFECTS

    seen = set()
    real_tick = renderer_mod.Renderer.tick

    def spy(self, dt):
        seen.add(self.view.get_effective_mode())
        return real_tick(self, dt)

    monkeypatch.setattr(renderer_mod.Renderer, "tick", spy)
    _, r = _run(tmp_path, monkeypatch, FakeBackend())
    for key in EFFECTS:
        assert key in seen
    assert {"flowing_river:ocean", "flowing_river:lava"} <= seen
    assert sum(1 for m in seen if m.startswith("hw_pattern_")) == 210
    # every panel mode now has its own effect; the zone bridge is only the unknown-id fallback
    assert not any(renderer_mod.resolve_preset(m) == renderer_mod.ZONE_BRIDGE
                   and not m.startswith("hw_pattern_") for m in seen)
    assert r["frames_measured"] >= 210


def test_selftest_fails_when_frames_are_too_slow(tmp_path, monkeypatch):
    clock = {"t": 0.0}

    def slow_clock():
        clock["t"] += 0.05
        return clock["t"]

    monkeypatch.setattr(tray_app, "_perf_counter", slow_clock)
    code, r = _run(tmp_path, monkeypatch, FakeBackend())
    assert code == 1 and r["frame_ms_p99"] > 3.0
