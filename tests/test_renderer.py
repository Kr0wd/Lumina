import dataclasses
import json
import logging
import re
import time
from types import SimpleNamespace

import numpy as np

from engine import renderer as renderer_mod
from engine.color import GradientPalette
from engine.config import NUM_LEDS
from engine.dsp import AudioFeatures, DspEngine
from engine.patterns import PatternRenderer
from engine.pipeline import FrameFinisher
from engine.renderer import (
    LEGACY_MODE_MAP, MODE_PRESETS, NATIVE_PRESETS, Renderer, StreamLoop, resolve_preset,
)

DT = 1 / 40


def _palette(album=(30.0, 200.0, 120.0)):
    return {
        "dark": np.array([5.0, 20.0, 40.0]),
        "body": np.array(album),
        "beat": np.array([90.0, 255.0, 170.0]),
        "peak": np.array([255.0, 255.0, 255.0]),
    }


def make_view(**kw):
    view = SimpleNamespace(
        mode="flowing_river", palette=_palette(), palette_key="emerald",
        speed_multiplier=1.0, sensitivity=1.0, master_brightness=1.0,
        idle_behavior="off", hardware_pattern_idx=None, hardware_speed=50,
        hardware_music_reactive=False, beat_envelope=0.0,
        wled_native_fx=None, wled_native_speed=128, wled_native_intensity=128,
        wled_native_pal=0, mer=SimpleNamespace(valence=0.2, arousal=0.3),
        zone1_rgb=np.array([200.0, 0.0, 0.0]), zone2_rgb=np.array([0.0, 0.0, 200.0]),
    )
    for k, v in kw.items():
        setattr(view, k, v)
    view.get_effective_mode = lambda: view.mode
    return view


def make(**kw):
    view = make_view(**kw)
    dsp = DspEngine()
    fin = FrameFinisher(dither=False, circadian=False)
    return Renderer(view, dsp, PatternRenderer.default(), fin), view, dsp, fin


_RNG = np.random.default_rng(0)


def loud_block():
    return (0.4 * _RNG.standard_normal(1024)).astype(np.float32)


_TONE_N = [0]


def tone_block():
    n = np.arange(_TONE_N[0], _TONE_N[0] + 1024)
    _TONE_N[0] += 1024
    return (0.4 * np.sin(2 * np.pi * 110.0 * n / 44100.0)).astype(np.float32)


def run(r, dsp, seconds, feed=True, dt=0.025, block=None):
    """Tick for `seconds` of audio time, feeding one 1024-sample block per tick."""
    block = block or loud_block
    frames = []
    for _ in range(round(seconds / dt)):
        if feed:
            dsp.process(block())
        frames.append(r.tick(dt))
    return frames


def tick_with(mode, ticks=3):
    r, view, dsp, _ = make(mode=mode)
    out = None
    for _ in range(ticks):
        dsp.process(loud_block())
        out = r.tick(DT)
    return out


# --- paths --------------------------------------------------------------------

def test_path_priority_native_then_pattern_then_effect():
    r, view, dsp, _ = make(mode="flowing_river", wled_native_fx=9, hardware_pattern_idx=3)
    assert r.tick(DT) is None
    view.wled_native_fx = None
    pattern_frame = r.tick(DT)
    assert pattern_frame.shape == (NUM_LEDS, 3) and pattern_frame.dtype == np.uint8
    assert r._key == ("pattern", 3)
    view.hardware_pattern_idx = None
    run(r, dsp, 0.5)
    assert r._key == ("effect", "flowing_river")
    view.mode = "hw_pattern_7"
    r.tick(DT)
    assert r._key == ("pattern", 7)


def test_every_ui_mode_resolves():
    modes = re.findall(r'\["((?:au|mo|am)_[a-z_]+)", ',
                       open("static/app.js", encoding="utf-8").read())
    assert len(modes) > 20
    for m in modes:                                  # UI modes never select a native WLED effect
        out = tick_with(m)
        assert out is not None, m
        assert out.shape == (NUM_LEDS, 3) and out.dtype == np.uint8


def test_native_presets_exist_in_effect_list():
    names = {e["id"]: e["name"] for e in
             json.load(open("static/wled_effects.json", encoding="utf-8"))["effects"]}
    for fx, name in NATIVE_PRESETS:
        assert names[fx] == name


def test_preset_tables_and_legacy_map():
    assert MODE_PRESETS["rivers"] == ["emerald_wave", "flowing_river", "flowing_river:ocean",
                                      "flowing_river:lava"]
    assert resolve_preset("ocean") == "ocean"            # registered by fx_ambient
    assert resolve_preset("lava_flow") == "lava_flow"   # registered by fx_rivers, no longer an alias
    assert resolve_preset("ambient_waterfall") == "ambient_waterfall"   # registered by fx_rivers
    assert resolve_preset("dual_split") == "dual_split"   # registered by fx_beat
    assert resolve_preset("meteor_rain") == "meteor_rain"   # registered by fx_ambient
    assert resolve_preset("solid") == "solid"
    assert resolve_preset("zone_test") == "zone_bridge"
    assert resolve_preset("beat") == "beat_comets"
    for target in LEGACY_MODE_MAP.values():
        assert target in renderer_mod._EFFECT_KEYS
    r, *_ = make()
    assert r._effect("flowing_river:ocean").palette_override is renderer_mod.OCEAN_PALETTE
    assert r._effect("flowing_river:lava").palette_override is renderer_mod.LAVA_PALETTE


def test_zone_bridge_draws_both_zones():
    r, view, dsp, _ = make(mode="zone_test")     # an unknown id falls back to the zone bridge
    f = run(r, dsp, 1.0)[-1]
    assert f[0].tolist() == [200, 0, 0] and f[-1].tolist() == [0, 0, 200]
    mid = f[NUM_LEDS // 2]
    assert 0 < mid[0] < 200 and 0 < mid[2] < 200


# --- crossfade and beats ----------------------------------------------------------

def test_preset_switch_crossfades():
    r, view, dsp, _ = make(mode="zone_test",
                           zone1_rgb=np.full(3, 200.0), zone2_rgb=np.full(3, 200.0))
    a = run(r, dsp, 1.0, block=tone_block)[-1].astype(int)
    # what a hard cut to a fully running new mode looks like
    r2, v2, d2, _ = make(mode="emerald_wave")
    run(r2, d2, 1.0, block=tone_block)
    cut = run(r2, d2, 0.025, block=tone_block)[-1].astype(int)
    jump = np.abs(a - cut).max()
    assert jump > 50                                 # (after the power budget scales 200 duty down)

    view.mode = "emerald_wave"
    prev, worst = a, 0
    for f in run(r, dsp, 0.4, block=tone_block):                       # 400 ms
        cur = f.astype(int)
        worst = max(worst, np.abs(cur - prev).max())
        prev = cur
    assert worst < 0.5 * jump
    assert prev.max() > 30                           # it faded to a rendered effect, not black


def test_no_beat_lost_between_frames():
    r, view, dsp, _ = make(mode="beat_comets")
    live = dataclasses.replace(AudioFeatures.SILENT, is_silent=False, beat_strength=1.0)
    dsp.latest = dataclasses.replace(live, beat_count=10)
    r.tick(DT)                                       # baseline
    dsp.latest = dataclasses.replace(live, beat_count=12)
    r.tick(DT)
    assert len(r._effect("beat_comets").comets) == 2


def test_pattern_frames_do_not_include_master_brightness():
    outs = []
    for bri in (0.2, 1.0):
        r, view, dsp, _ = make(hardware_pattern_idx=12, master_brightness=bri,
                               hardware_music_reactive=True, beat_envelope=0.5)
        outs.append([r.tick(DT) for _ in range(5)])
    for a, b in zip(*outs):
        assert np.array_equal(a, b)
    assert outs[0][-1].max() > 0


# --- silence ----------------------------------------------------------------------

def test_paused_or_silent_music_decays_instead_of_freezing():
    r, view, dsp, _ = make(mode="flowing_river", idle_behavior="off")
    loud = run(r, dsp, 1.5)
    assert max(int(f.max()) for f in loud[-10:]) > 40
    frames = run(r, dsp, 3.0, feed=False)           # capture goes quiet: no blocks arrive
    assert not frames[-1].any()                      # exactly black within 3 s
    means = [float(f.mean()) for f in frames]
    for prev, cur in zip(means, means[1:]):          # no sudden cut: at most 30% lost per frame
        assert cur >= 0.7 * prev - 0.5


def test_stalled_capture_counts_as_silence():
    r, view, dsp, _ = make(mode="flowing_river")
    run(r, dsp, 1.0)
    before = dsp.latest
    assert before.low > 0.2 or before.mid > 0.2
    calls = []
    real = dsp.feed_silence

    def spy(blocks=1, block_size=1024, if_latest=None):
        calls.append(block_size)
        return real(blocks, block_size, if_latest)

    dsp.feed_silence = spy
    for _ in range(10):                              # 250 ms: still within tolerance
        r.tick(0.025)
    assert calls == []
    for _ in range(10):                              # past 300 ms: silence is fed
        r.tick(0.025)
    assert calls and set(calls) == {1024}
    assert dsp.latest is not before
    assert dsp.latest.energy < before.energy


def test_idle_breathe_is_dim_and_alive():
    r, view, dsp, _ = make(mode="flowing_river", idle_behavior="breathe")
    frames = run(r, dsp, 8.0, feed=False)[-120:]     # 3 s of settled idle
    peaks = [int(f.max()) for f in frames]
    ceiling = int(np.ceil(255 * 0.35 ** 2.4))        # glow is at most 0.35 perceptual
    assert max(peaks) <= ceiling
    assert max(peaks) > 0
    assert len({f.tobytes() for f in frames}) > 2


# --- state sync ----------------------------------------------------------------------

def test_palette_rebuilds_only_when_contents_change(monkeypatch):
    built = []
    real = GradientPalette.from_legacy.__func__

    def counting(cls, p):
        built.append(1)
        return real(cls, p)

    monkeypatch.setattr(GradientPalette, "from_legacy", classmethod(counting))
    r, view, dsp, _ = make()
    r.tick(DT)
    first = r._palette
    view.palette = _palette()                        # new dict, equal contents
    r.tick(DT)
    assert r._palette is first and len(built) == 1
    view.palette = _palette(album=(250.0, 40.0, 40.0))
    r.tick(DT)
    assert r._palette is not first and len(built) == 2


def test_sensitivity_flows_to_dsp():
    r, view, dsp, _ = make(sensitivity=1.75)
    r.tick(DT)
    assert dsp.sensitivity == 1.75
    view.sensitivity = 0.6
    r.tick(DT)
    assert dsp.sensitivity == 0.6


# --- stream loop ------------------------------------------------------------------------

class FakeRenderer:
    def __init__(self, fn=None):
        self.calls = 0
        self.fn = fn
        self.frame = np.zeros((NUM_LEDS, 3), np.uint8)

    def tick(self, dt):
        self.calls += 1
        if self.fn:
            return self.fn(self.calls)
        return self.frame


class FakeSender:
    def __init__(self):
        self.times = []

    def send(self, frame):
        self.times.append(time.perf_counter())
        return True


def run_loop(renderer, seconds):
    sender = FakeSender()
    loop = StreamLoop(renderer, sender)
    loop.start()
    time.sleep(seconds)
    loop.stop()
    return loop, sender


def test_stream_loop_holds_40fps():
    loop, sender = run_loop(FakeRenderer(), 1.0)
    assert 38 <= len(sender.times) <= 42
    assert 37 <= loop.stats()["fps"] <= 43
    assert loop.stats()["p99_ms"] < 5


def test_stream_loop_pause_stops_sends_within_one_frame():
    sender = FakeSender()
    loop = StreamLoop(FakeRenderer(), sender)
    loop.start()
    time.sleep(0.2)
    loop.pause()
    assert loop.paused
    time.sleep(0.03)
    n = len(sender.times)
    time.sleep(0.25)
    assert len(sender.times) == n
    loop.resume()
    time.sleep(0.2)
    loop.stop()
    assert len(sender.times) > n


def test_native_effect_frame_sends_nothing():
    loop, sender = run_loop(FakeRenderer(lambda n: None), 0.3)
    assert sender.times == []


def test_slow_frame_does_not_cause_burst_catchup():
    def fn(n):
        if n == 10:
            time.sleep(0.2)
        return np.zeros((NUM_LEDS, 3), np.uint8)

    loop, sender = run_loop(FakeRenderer(fn), 1.2)
    gaps = np.diff(sender.times)
    slow = int(np.argmax(gaps))
    assert gaps[slow] > 0.18
    after = gaps[slow + 1:]
    assert len(after) >= 10
    assert after.min() > 0.015                       # no burst of back-to-back frames
    assert abs(float(np.median(after)) - 0.025) < 0.006
    assert loop.stats()["late_frames"] >= 1


def test_render_exception_keeps_loop_alive(caplog):
    def fn(n):
        if n <= 5:
            raise RuntimeError("boom")
        return np.zeros((NUM_LEDS, 3), np.uint8)

    with caplog.at_level(logging.ERROR, logger="engine.renderer"):
        loop, sender = run_loop(FakeRenderer(fn), 0.6)
    assert len(sender.times) >= 8
    assert sum("boom" in rec.getMessage() for rec in caplog.records) == 1


# --- review fixes ---------------------------------------------------------------------

def test_zone_bridge_modes_decay_on_a_stalled_capture_but_solid_does_not():
    for mode, stays in (("spectrum", False), ("solid", True)):
        r, view, dsp, _ = make(mode=mode, idle_behavior="off")
        run(r, dsp, 1.0)
        frames = run(r, dsp, 4.0, feed=False)
        if stays:
            assert frames[-1].max() == 200 or frames[-1].max() > 50
            assert np.array_equal(frames[-1], frames[0])
        else:
            assert not frames[-1].any()
            means = [float(f.mean()) for f in frames]
            for prev, cur in zip(means, means[1:]):
                assert cur >= 0.7 * prev - 0.5


def test_ambient_modes_stay_lit_in_silence_but_direct_effects_decay():
    for mode in ("liquid_flow", "ocean", "aurora", "ambient_silk",
                 "ambient_nebula", "ambient_waterfall", "ocean_swell", "aurora_river"):
        r, view, dsp, _ = make(mode=mode, idle_behavior="off")
        frames = run(r, dsp, 6.0, feed=False)
        assert frames[-1].max() > 20, mode
    for mode in ("flowing_river", "emerald_wave", "beat_comets"):
        r, view, dsp, _ = make(mode=mode, idle_behavior="off")
        frames = run(r, dsp, 6.0, feed=False)
        assert not frames[-1].any(), mode


def test_comets_do_not_burst_when_reactivated():
    r, view, dsp, _ = make(mode="beat_comets")
    live = dataclasses.replace(AudioFeatures.SILENT, is_silent=False, beat_strength=1.0)
    dsp.latest = dataclasses.replace(live, beat_count=3)
    r.tick(DT)
    view.mode = "solid"
    dsp.latest = dataclasses.replace(live, beat_count=300)
    r.tick(DT)
    view.mode = "beat_comets"
    dsp.latest = dataclasses.replace(live, beat_count=301)
    r.tick(DT)
    assert len(r._effect("beat_comets").comets) == 0   # rebaselined on this frame
    dsp.latest = dataclasses.replace(live, beat_count=302)
    r.tick(DT)
    assert len(r._effect("beat_comets").comets) == 1


def test_failed_sends_are_not_counted():
    class Failing:
        def send(self, frame):
            return False

    loop = StreamLoop(FakeRenderer(), Failing())
    loop.start()
    time.sleep(0.3)
    loop.stop()
    assert loop.stats()["fps"] == 0.0


def _steady_on_palette(mode="flowing_river"):
    r, view, dsp, _ = make(mode=mode)
    prev = run(r, dsp, 1.0, block=tone_block)[-1].astype(int)
    baseline = 0
    for f in run(r, dsp, 0.25, block=tone_block):
        cur = f.astype(int)
        baseline = max(baseline, np.abs(cur - prev).max())
        prev = cur
    return r, view, dsp, prev, baseline


def _red_palette():
    p = _palette(album=(255.0, 0.0, 0.0))
    p["dark"], p["beat"] = np.array([40.0, 0.0, 0.0]), np.array([255.0, 30.0, 0.0])
    return p


def _hard_cut_size(prev):
    """How far the strip would jump if it cut straight to the new palette."""
    r2, v2, d2, _ = make(mode="flowing_river", palette=_red_palette(), palette_key="red")
    target = run(r2, d2, 1.25, block=tone_block)[-1].astype(int)
    return np.abs(target - prev).max()


def test_palette_switch_crossfades_instead_of_cutting():
    r, view, dsp, prev, _ = _steady_on_palette()
    jump = _hard_cut_size(prev)
    assert jump > 50
    view.palette, view.palette_key = _red_palette(), "red"
    worst = 0
    for f in run(r, dsp, 0.4, block=tone_block):
        cur = f.astype(int)
        worst = max(worst, np.abs(cur - prev).max())
        prev = cur
    assert worst < 0.5 * jump


def test_palette_contents_change_crossfades_too():
    # Album sync keeps the key "album" and swaps the colours when the cover arrives.
    r, view, dsp, prev, _ = _steady_on_palette()
    jump = _hard_cut_size(prev)
    view.palette = _red_palette()
    first = run(r, dsp, 0.025, block=tone_block)[-1].astype(int)
    assert np.abs(first - prev).max() < 0.5 * jump
    assert r._snap is not None


def test_palette_crossfade_ends_on_the_new_palette():
    r, view, dsp, _, _ = _steady_on_palette()
    view.palette, view.palette_key = _red_palette(), "red"
    run(r, dsp, 0.5, block=tone_block)
    assert r._snap is None


def test_palette_change_does_not_reactivate_the_effect(monkeypatch):
    r, view, dsp, _, _ = _steady_on_palette()
    effect = r._effect("flowing_river")
    calls = []
    monkeypatch.setattr(effect, "on_activate", lambda: calls.append(1))
    view.palette, view.palette_key = _red_palette(), "red"
    run(r, dsp, 0.1, block=tone_block)
    assert calls == []


def test_palette_change_does_not_ghost_a_pattern_that_ignores_palettes():
    r, view, dsp = make(mode="hw_pattern_11")[:3]
    run(r, dsp, 0.2, block=tone_block)
    view.palette, view.palette_key = _red_palette(), "red"
    run(r, dsp, 0.025, block=tone_block)
    assert r._snap is None


def test_mode_change_while_off_does_not_flash_the_old_frame_on_wake():
    r, view, dsp = make(mode="zone_test", zone1_rgb=np.full(3, 200.0), zone2_rgb=np.full(3, 200.0))[:3]
    lit = run(r, dsp, 0.5, block=tone_block)[-1]
    assert lit.max() > 30
    # power off: the stream pauses, then the mode changes through the panel
    view.mode = "emerald_wave"
    r.reset_transition()
    run(r, dsp, 0.025, block=tone_block)
    assert r._snap is None


def test_reset_transition_is_applied_by_the_render_thread_only():
    r, view, dsp = make()[:3]
    run(r, dsp, 0.1)
    held = r._last_out
    r.reset_transition()
    assert r._last_out is held                      # just a request until the next tick
    run(r, dsp, 0.025)
    assert r._last_out is not held


def test_stream_loop_exposes_the_frame_it_last_sent():
    sender = FakeSender()
    loop = StreamLoop(FakeRenderer(), sender)
    assert loop.latest_frame() is None
    loop.start()
    time.sleep(0.1)
    data = loop.latest_frame()
    assert isinstance(data, bytes) and len(data) == 148 * 3
    loop.pause()
    assert loop.latest_frame() is None      # paused means nothing is going to the strip
    loop.stop()


def test_stream_loop_has_no_frame_while_a_native_effect_runs():
    class NativeRenderer:
        def tick(self, dt):
            return None

    loop = StreamLoop(NativeRenderer(), FakeSender())
    loop.start()
    time.sleep(0.1)
    assert loop.latest_frame() is None
    loop.stop()


def test_a_registered_mode_id_resolves_to_itself(monkeypatch):
    from engine.effects import EFFECTS, FlowingRiver
    monkeypatch.setitem(EFFECTS, "liquid_flow", FlowingRiver)
    assert resolve_preset("liquid_flow") == "liquid_flow"


def test_scene_carries_the_solid_colour():
    r, view, dsp, fin = make(custom_color=np.array([0.0, 255.0, 0.0]), mode="emerald_wave")
    r.tick(1 / 40)
    assert r.last_scene.solid_rgb == (0.0, 1.0, 0.0)
    assert all(type(c) is float for c in r.last_scene.solid_rgb)


def test_mode_effects_lists_the_forty_panel_ids():
    from engine.renderer import MODE_EFFECTS
    assert len(MODE_EFFECTS) == 40 and "vibe_match" in MODE_EFFECTS and "autopilot" in MODE_EFFECTS


def test_music_reactive_patterns_do_not_change_brightness():
    r, view, _dsp, _fin = make(mode="hw_pattern_12", hardware_music_reactive=True)
    levels = []
    for env in (0.0, 1.0, 0.0, 1.0):
        view.beat_envelope = env
        levels.append(r.tick(1 / 40).astype(float).max())
    assert max(levels) - min(levels) <= 2        # dither only


def test_published_frame_is_the_frame_sent_with_increasing_sequence():
    import numpy as np

    class Counting:
        n = 0

        def tick(self, dt):
            Counting.n += 1
            return np.full((148, 3), Counting.n % 256, np.uint8)

    class Recording(FakeSender):
        def __init__(self):
            super().__init__()
            self.sent = {}

        def send(self, frame):
            self.sent[int(frame[0, 0])] = frame.tobytes()
            return super().send(frame)

    sender = Recording()
    loop = StreamLoop(Counting(), sender)
    loop.start()
    seqs = []
    for _ in range(10):
        time.sleep(0.03)
        info = loop.latest_info()
        assert info is not None and 0.0 <= info[2] < 0.5
        assert info[0] == bytes([info[0][0]]) * 444          # one whole frame, never a mix
        assert sender.sent.get(info[0][0]) == info[0]         # byte-identical to what was sent
        seqs.append(info[1])
    loop.stop()
    assert seqs == sorted(seqs) and seqs[-1] > seqs[0]


def test_stalled_loop_frame_goes_stale():
    now = [0.0]
    loop = StreamLoop(FakeRenderer(), FakeSender(), clock=lambda: now[0])
    loop._pub = (bytes(444), 1, 0.0)
    now[0] = 0.4
    assert loop.latest_info() is not None
    now[0] = 0.6
    assert loop.latest_info() is None
