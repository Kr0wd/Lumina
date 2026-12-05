"""LuminaRuntime wiring: fakes and localhost only, never the real strip or real profile."""
import asyncio
import base64
import json
import logging
import socket
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import aiohttp
import numpy as np
import pytest

import app
from engine.config import NUM_LEDS
from engine.power import pct_to_bri
from engine.renderer import MODE_PRESETS, NATIVE_PRESETS
from engine.runtime import LuminaRuntime, WledFacade
from engine.settings import Settings

LIVE_ON = {"lor": 0, "live": True}
OFF = {"on": False, "transition": 3}


class FakeWled:
    def __init__(self):
        self.posts = []
        self.asyncs = []
        self.uptime = 100

    def post_state(self, payload):
        self.posts.append(payload)
        return True

    def post_async(self, key, payload):
        self.asyncs.append((key, payload))

    def get_info(self):
        return {"uptime": self.uptime}

    def get_live(self):
        return None

    def stop(self):
        pass

    def of_key(self, key):
        return [p for k, p in self.asyncs if k == key]


class FakeSender:
    def __init__(self):
        self.frames = 0
        self.last = None
        self.errors = 0

    def send(self, frame):
        self.frames += 1
        self.last = frame
        return True

    def send_black(self):
        return True

    def close(self):
        pass


class FakeRecorder:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def record(self, block):
        time.sleep(block / 44100)
        return (0.3 * np.random.default_rng().standard_normal(block)).astype(np.float32)


class FakeBackend:
    def default_device_name(self):
        return "fake-speakers"

    def open(self, name, rate, block):
        return FakeRecorder()


class FakeMpris:
    album_swatches = []
    album_dominant_hex = "#000000"
    cached_art_bytes = None

    def __init__(self, db, on_cover_extracted=None):
        self.on_cover_extracted = on_cover_extracted
        self.running = True

    def get_metadata(self):
        return {"title": "No music detected", "artist": "", "album": "", "profile": None}


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_for(cond, timeout=4.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cond():
            return True
        time.sleep(0.01)
    return cond()


@pytest.fixture
def build(tmp_path):
    made = []

    def _build(settings=None, start_web=False, **kw):
        app_module = SimpleNamespace(
            MusicEngine=app.MusicEngine, MPRISTracker=FakeMpris, WebStation=app.WebStation,
            PALETTES=app.PALETTES,
            TrackDatabase=lambda: app.TrackDatabase(str(tmp_path / "presets.json")),
        )
        kw.setdefault("web_port", free_port())
        kw.setdefault("web_host", "127.0.0.1")
        r = LuminaRuntime(
            settings or Settings(), start_web=start_web, app_module=app_module,
            settings_path=tmp_path / "settings.json",
            wled=FakeWled(), sender=FakeSender(), capture_backend=FakeBackend(),
            power_options={"fade_wait": 0.01, "black_gap": 0.0}, **kw)
        made.append(r)
        return r

    yield _build
    for r in made:
        r.shutdown()


@pytest.fixture
def r(build):
    rt = build()
    rt.start()
    assert wait_for(lambda: rt.power.state == "on")
    return rt


def ws_send(port, *messages):
    async def go():
        async with aiohttp.ClientSession() as session:
            async with session.ws_connect(f"http://127.0.0.1:{port}/ws") as ws:
                for m in messages:
                    await ws.send_str(json.dumps(m))
                await asyncio.sleep(0.05)
    asyncio.run(go())


# -- audio ----------------------------------------------------------------------------
def test_audio_block_feeds_dsp_and_legacy_engine(build, monkeypatch):
    r = build()
    seen = []
    monkeypatch.setattr(r.engine, "process_frame", lambda h: seen.append((h, h.copy())))
    before = r.dsp.latest
    block1 = np.full(1024, 0.25, np.float32)
    block2 = np.full(1024, -0.5, np.float32)
    r._on_audio_block(block1)
    r._on_audio_block(block2)
    assert r.dsp.latest is not before
    assert seen[0][0] is seen[1][0], "history must be one preallocated buffer"
    assert seen[1][0].shape == (2048,)
    assert np.all(seen[0][1][-1024:] == 0.25) and np.all(seen[0][1][:1024] == 0.0)
    assert np.all(seen[1][1][:1024] == 0.25) and np.all(seen[1][1][-1024:] == -0.5)


def test_capture_blocks_reach_dsp_and_engine_after_wake(r):
    assert wait_for(lambda: r.engine.current_rms > 0.01)
    assert wait_for(lambda: r.dsp.latest.energy > 0.0)


# -- modes ----------------------------------------------------------------------------
def test_mode_group_switch_and_next_preset_cycle(r):
    r.set_mode_group("rivers")
    assert r.engine.mode == "emerald_wave"
    r.next_preset()
    assert r.engine.mode == "flowing_river"
    for _ in range(len(MODE_PRESETS["rivers"]) - 1):
        r.next_preset()
    assert r.engine.mode == "emerald_wave"          # wraps
    r.next_preset()
    r.set_mode_group("beat")
    r.set_mode_group("rivers")
    assert r.engine.mode == "flowing_river"         # each group remembers its preset


CARD_MODES = ("emerald_wave", "beat_comets", "horse_race", "acoustic_fountain")


@pytest.mark.parametrize("mode", CARD_MODES)
def test_new_card_modes_stream_visible_frames_with_real_engine(r, mode):
    r.engine.set_mode(mode)
    start = r.sender.frames
    assert wait_for(lambda: r.sender.frames > start and r.sender.last.max() > 0)
    assert r.engine.get_effective_mode() == mode
    assert not r.stream._logged


def test_web_panel_has_cards_for_new_modes():
    js = (Path(app.__file__).parent / "static" / "app.js").read_text(encoding="utf-8")
    for mode in ("au_bass_shockwave", "mo_perlin_drift", "am_circadian_embers"):
        assert f'["{mode}", ' in js


def test_unknown_mode_group_is_rejected(r):
    with pytest.raises(ValueError):
        r.set_mode_group("nope")


def test_next_preset_in_native_group_sets_wled_effect(r):
    r.set_mode_group("native")
    assert r.engine.wled_native_fx == NATIVE_PRESETS[0][0]
    r.next_preset()
    assert r.engine.wled_native_fx == NATIVE_PRESETS[1][0]
    assert r.engine.wled_native_fx_name == NATIVE_PRESETS[1][1]


def native_payload(fx, bri, sx=128, ix=128, pal=0):
    return {"on": True, "live": False, "bri": bri,
            "seg": [{"id": 0, "fx": fx, "sx": sx, "ix": ix, "pal": pal}]}


def test_entering_native_sends_seg_payload_once(r):
    r.settings.brightness_pct = 50
    r.engine.master_brightness = 0.5
    r.set_mode_group("native")
    for _ in range(5):
        r._tick()
    fx = NATIVE_PRESETS[0][0]
    assert r.wled.of_key("native") == [native_payload(fx, 128)]
    r.engine.wled_native_speed = 200                # a changed value is one more post
    r._tick()
    r._tick()
    assert r.wled.of_key("native")[1:] == [native_payload(fx, 128, sx=200)]


def test_native_is_not_posted_while_off_and_is_sent_on_wake(build):
    r = build(Settings(power_on=False))
    r.start()
    r.set_mode_group("native")
    for _ in range(3):
        r._tick()
    assert r.wled.of_key("native") == []
    r.power.request(True)
    assert wait_for(lambda: r.power.state == "on")
    assert LIVE_ON not in r.wled.posts              # native wake skips the live handshake
    assert wait_for(lambda: len(r.wled.of_key("native")) == 1)
    r._tick()
    assert len(r.wled.of_key("native")) == 1


def test_leaving_native_resumes_live_stream(r):
    assert wait_for(lambda: r.sender.frames > 0)
    r.set_mode_group("native")
    r._tick()
    time.sleep(0.1)                                 # let a frame in flight finish
    held = r.sender.frames
    time.sleep(0.15)
    assert r.sender.frames == held                  # native: nothing on the wire

    r.set_mode_group("rivers")
    r._tick()
    r._tick()
    assert r.wled.of_key("native")[-1] == LIVE_ON
    assert r.wled.of_key("native").count(LIVE_ON) == 1
    assert wait_for(lambda: r.sender.frames > held)


def test_leaving_native_right_after_a_native_wake_still_sends_live(build):
    r = build(Settings(power_on=False, mode_group="native"))
    r.start()
    # Same order as the wake: the worker asks is_native, then the mode leaves native
    # before any tick could post the seg payload.
    assert r._handshake_is_native() is True
    r.power.state = "on"
    r.set_mode_group("rivers")
    r._tick()
    assert r.wled.of_key("native") == [LIVE_ON]
    r.power.state = "off"


# -- power ----------------------------------------------------------------------------
def test_start_wakes_only_through_power_controller(build):
    r = build(Settings(power_on=True, brightness_pct=50))
    assert r.power is None
    r.start()
    assert wait_for(lambda: r.power.state == "on")
    assert r.wled.posts[0] == {"on": True, "transition": 5, "bri": 128}
    assert LIVE_ON in r.wled.posts
    assert r.capture.running and not r.stream.paused
    assert r.engine.power_on is True


def test_start_with_saved_power_off_keeps_everything_off(build):
    r = build(Settings(power_on=False))
    r.start()
    time.sleep(0.15)
    assert r.power.state == "off"
    assert not r.capture.running and r.stream.paused
    assert r.sender.frames == 0
    assert r.engine.power_on is False


def test_facade_shape(r):
    f = r.facade
    assert isinstance(f, WledFacade)
    assert f.client is None
    assert f.is_connected is True
    assert f.power_off_sent is False
    r.power.device_online = False
    assert f.is_connected is False
    r.power.device_online = True


def test_facade_power_routes_and_engine_power_on_tracks_state(r):
    r.facade.request_power_off()
    assert wait_for(lambda: r.power.state == "off")
    assert r.engine.power_on is False
    assert r.facade.power_off_sent is True
    r.facade.request_power_on()
    assert wait_for(lambda: r.power.state == "on")
    assert r.engine.power_on is True


def test_request_power_on_while_on_rewakes_the_strip(r):
    r.settings.brightness_pct = 40
    r.facade.request_power_on()
    assert r.wled.of_key("wake") == [{"on": True, "bri": 102, "transition": 5}]
    assert r.wled.of_key("native") == [LIVE_ON]     # same queue slot as seg, so never reordered
    assert r.wled.of_key("wake_live") == []


def test_rewake_in_native_mode_resends_seg_and_does_not_ask_for_live(r):
    r.set_mode_group("native")
    assert wait_for(lambda: len(r.wled.of_key("native")) == 1)
    r.facade.request_power_on()                     # a card click, or wake_strip
    assert wait_for(lambda: len(r.wled.of_key("native")) == 2)
    assert len(r.wled.of_key("wake")) == 1
    assert r.wled.of_key("native")[1] == r.wled.of_key("native")[0]
    assert LIVE_ON not in r.wled.of_key("native")


def test_native_seg_is_resent_after_a_reboot_no_poll_saw_as_offline(r):
    r.power.poll_device()
    assert wait_for(lambda: r.power._last_uptime == 100)
    r.set_mode_group("native")
    assert wait_for(lambda: len(r.wled.of_key("native")) == 1)

    r.wled.uptime = 5                               # rebooted between two polls
    r.power.poll_device()
    assert wait_for(lambda: len(r.wled.of_key("native")) == 2)
    assert r.power.device_online is True
    assert r.wled.of_key("native")[1] == r.wled.of_key("native")[0]


def test_web_set_power_routes_to_power_controller(build):
    r = build(start_web=True)
    r.start()
    assert r.web_ok
    assert wait_for(lambda: r.power.state == "on")
    ws_send(r.web_port, {"action": "set_power", "power": False})
    assert wait_for(lambda: r.power.state == "off")
    assert r.engine.power_on is False
    assert OFF in r.wled.posts
    ws_send(r.web_port, {"action": "set_power", "power": True})
    assert wait_for(lambda: r.power.state == "on")
    assert r.engine.power_on is True


def test_web_set_mode_while_off_turns_on(build):
    r = build(Settings(power_on=False), start_web=True)
    r.start()
    time.sleep(0.05)
    assert r.power.state == "off"
    ws_send(r.web_port, {"action": "set_mode", "mode": "horse_race"})
    assert wait_for(lambda: r.power.state == "on")
    assert r.engine.mode == "horse_race"


# -- brightness -----------------------------------------------------------------------
def test_web_brightness_change_reaches_wled_bri_debounced(build):
    r = build(start_web=True)
    r.start()
    assert wait_for(lambda: r.power.state == "on")
    ws_send(r.web_port, *[{"action": "set_brightness", "value": v} for v in range(90, 39, -5)])
    assert wait_for(lambda: bool(r.wled.of_key("bri"))
                    and r.wled.of_key("bri")[-1] == {"bri": pct_to_bri(40)})
    assert len(r.wled.of_key("bri")) <= 3           # 11 slider messages in a burst
    assert r.settings.brightness_pct == 40


def test_brightness_rate_limit_is_leading_and_trailing(r):
    r._tick(now=1000.0)
    r.engine.master_brightness = 0.9
    r._tick(now=1001.0)
    assert r.wled.of_key("bri") == [{"bri": pct_to_bri(90)}]
    r.engine.master_brightness = 0.8
    r._tick(now=1001.01)
    r.engine.master_brightness = 0.7
    r._tick(now=1001.02)
    assert len(r.wled.of_key("bri")) == 1
    r._tick(now=1001.2)
    assert r.wled.of_key("bri")[-1] == {"bri": pct_to_bri(70)}
    assert len(r.wled.of_key("bri")) == 2
    r._tick(now=1002.0)
    assert len(r.wled.of_key("bri")) == 2           # no change, no post


def test_off_state_brightness_is_saved_and_applied_on_wake_not_posted(build):
    r = build(Settings(power_on=False))
    r.start()
    r.engine.master_brightness = 0.3
    r._tick(now=time.monotonic() + 10.0)
    assert r.settings.brightness_pct == 30
    assert r.wled.of_key("bri") == []
    assert not [p for p in r.wled.posts if "bri" in p]
    r.power.request(True)
    assert wait_for(lambda: r.power.state == "on")
    assert {"on": True, "transition": 5, "bri": pct_to_bri(30)} in r.wled.posts


def test_power_brightness_set_elsewhere_shows_in_telemetry(r):
    r.power.set_brightness(25)
    r._tick()
    assert r.engine.master_brightness == pytest.approx(0.25)
    assert len(r.wled.of_key("bri")) == 1           # no echo post


def test_out_of_range_web_brightness_is_clamped_once(r):
    r.engine.master_brightness = 1.5
    r._tick(now=time.monotonic() + 10.0)
    r._tick(now=time.monotonic() + 20.0)
    assert r.engine.master_brightness == pytest.approx(1.0)
    assert r.settings.brightness_pct == 100


@pytest.mark.parametrize("idle", ["breathe", "off"])
def test_master_brightness_never_reaches_the_new_pixel_path(monkeypatch, idle):
    def zones(master):
        clock = iter(np.arange(5000.0, 5100.0, 0.025))
        history = []
        with monkeypatch.context() as m:
            m.setattr(app.time, "monotonic", lambda: float(next(clock)))
            engine = app.MusicEngine(SimpleNamespace(get_profile=lambda *a: None))
            engine.master_brightness = master
            engine.idle_behavior = idle
            engine.zones_ignore_master = True       # what LuminaRuntime sets
            rng = np.random.default_rng(7)
            for _ in range(20):
                engine.process_frame((0.4 * rng.standard_normal(2048)).astype(np.float32))
            for _ in range(40):                     # the idle fade once the music stops
                engine.process_frame(np.zeros(2048, np.float32))
                history.append((engine.zone1_rgb.copy(), engine.zone2_rgb.copy()))
        return np.array(history)

    full, dim = zones(1.0), zones(0.2)
    assert full[0].max() > 1.0
    np.testing.assert_allclose(full, dim)
    if idle == "off":
        assert np.all(full[-1] == 0.0)              # off pixels end exactly black


def test_non_finite_brightness_is_ignored(r, caplog):
    for bad in (float("nan"), float("inf")):
        r.engine.master_brightness = bad
        r._tick(now=time.monotonic() + 10.0)
        assert r.engine.master_brightness == pytest.approx(1.0)
    assert r.wled.of_key("bri") == []
    assert r.settings.brightness_pct == 100
    assert "tick" not in caplog.text


# -- tick isolation -------------------------------------------------------------------
def test_failing_tick_step_does_not_stop_the_others_and_logs_again_after_recovery(
        r, monkeypatch, caplog):
    def boom(now):
        raise RuntimeError("step broke")

    def log_count():
        return caplog.text.count("RuntimeError: step broke")

    # Deterministic: stop the background tick loop and the render thread (which rewrites
    # finisher.anti_strobe_active every frame), then drive _tick from this thread only.
    r._stop_async()
    r.stream.stop()
    real = r._sync_brightness
    monkeypatch.setattr(r, "_sync_brightness", boom)
    r.finisher.anti_strobe_active = True
    r.set_mode_group("native")
    r._tick()
    assert len(r.wled.of_key("native")) == 1        # the later step still ran
    assert r.engine.safety.anti_strobe_active is True
    assert log_count() == 1
    r._tick()
    assert log_count() == 1                         # no flood while it keeps failing

    monkeypatch.setattr(r, "_sync_brightness", real)
    r._tick()
    assert "brightness sync" not in r._failing_steps
    monkeypatch.setattr(r, "_sync_brightness", boom)
    r._tick()
    assert log_count() == 2


# -- telemetry bridge -----------------------------------------------------------------
def test_tick_bridges_finisher_status_to_engine_safety(r):
    f = r.finisher
    f.anti_strobe_active, f.circadian_active, f.melanopic_attenuation = True, True, 0.4
    r._tick()
    s = r.engine.safety
    assert (s.anti_strobe_active, s.circadian_active, s.melanopic_attenuation) == (True, True, 0.4)


# -- web port -------------------------------------------------------------------------
def test_port_8080_in_use_does_not_stop_the_lights(build):
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    try:
        r = build(start_web=True, web_port=blocker.getsockname()[1])
        r.start()
        assert r.web_ok is False
        assert wait_for(lambda: r.sender.frames > 5)
        assert r.stats()["web_ok"] is False
        assert r.sender.last.shape == (NUM_LEDS, 3)
        assert not r.stream._logged
    finally:
        blocker.close()


def test_port_taken_by_another_instance_on_the_default_host(build):
    blocker = socket.socket()
    blocker.bind(("0.0.0.0", 0))        # bound, never listening: no firewall prompt
    try:
        r = build(start_web=True, web_port=blocker.getsockname()[1], web_host="0.0.0.0")
        r.start()
        assert r.web_ok is False
        assert wait_for(lambda: r.sender.frames > 5)
    finally:
        blocker.close()


def test_web_binds_and_serves_when_port_is_free(build):
    r = build(start_web=True)
    r.start()
    assert r.web_ok is True
    with socket.create_connection(("127.0.0.1", r.web_port), timeout=2):
        pass


def test_shutdown_stops_asyncio_thread_even_with_a_client_connected(build):
    r = build(start_web=True)
    r.start()
    assert wait_for(lambda: r.power.state == "on")

    async def hold_then_shutdown():
        async with aiohttp.ClientSession() as session:
            async with session.ws_connect(f"http://127.0.0.1:{r.web_port}/ws"):
                t0 = time.monotonic()
                await asyncio.to_thread(r.shutdown)
                return time.monotonic() - t0

    took = asyncio.run(hold_then_shutdown())
    assert took < 5.0
    assert not r._async_thread.is_alive()
    assert r.power.state == "off"
    assert r.wled.posts[-2:] == [OFF, {"live": False}]
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", r.web_port), timeout=0.3)


def test_shutdown_is_idempotent_and_safe_before_start(build):
    r = build()
    r.shutdown()
    r.shutdown()
    r2 = build()
    r2.start()
    r2.shutdown()
    r2.shutdown()
    assert not r2._async_thread.is_alive()


def test_facade_cannot_relight_after_shutdown(r):
    r.shutdown()
    posts = len(r.wled.posts)
    r.facade.request_power_on()
    time.sleep(0.05)
    assert len(r.wled.posts) == posts
    assert r.wled.of_key("wake") == []


# -- settings -------------------------------------------------------------------------
def _other_palette():
    return next(k for k in app.PALETTES if k != "album")


def test_settings_restore_at_startup(build):
    key = _other_palette()
    s = Settings(power_on=False, brightness_pct=42, sensitivity=1.7, mode_group="rivers",
                 preset_index={"rivers": 2}, palette_key=key)
    r = build(s)
    assert r.engine.mode == MODE_PRESETS["rivers"][2]
    assert r.engine.sensitivity == pytest.approx(1.7)
    assert r.engine.master_brightness == pytest.approx(0.42)
    assert r.engine.palette_key == key
    assert r.engine.album_sync_enabled is False
    assert r.engine.power_on is False


def test_settings_restore_native_group(build):
    r = build(Settings(mode_group="native", preset_index={"native": 3}))
    assert r.engine.wled_native_fx == NATIVE_PRESETS[3][0]


@pytest.mark.parametrize("group,index,mode", [
    ("gone", {}, MODE_PRESETS["beat"][0]),
    ("rivers", {"rivers": "x"}, MODE_PRESETS["rivers"][0]),
    ("rivers", {"rivers": 99}, MODE_PRESETS["rivers"][99 % len(MODE_PRESETS["rivers"])]),
])
def test_settings_restore_survives_bad_values(build, group, index, mode):
    assert build(Settings(mode_group=group, preset_index=index)).engine.mode == mode


def test_setters_update_engine_and_persist_through_power_worker(r, tmp_path):
    key = _other_palette()
    r.set_mode_group("rivers")
    r.next_preset()
    r.set_palette(key)
    r.set_sensitivity(1.5)
    assert r.engine.palette_key == key
    assert r.engine.sensitivity == pytest.approx(1.5)
    path = tmp_path / "settings.json"
    assert wait_for(lambda: path.exists() and Settings.load(path).sensitivity == pytest.approx(1.5))
    s = Settings.load(path)
    assert (s.mode_group, s.preset_index, s.palette_key) == ("rivers", {"rivers": 1}, key)


def test_web_sensitivity_and_palette_changes_are_persisted(r):
    key = _other_palette()
    r.engine.sensitivity = 2.0
    r.engine.set_palette(key)
    r._tick()
    assert r.settings.sensitivity == pytest.approx(2.0)
    assert r.settings.palette_key == key


def test_set_palette_ignores_unknown_key(r):
    before = r.engine.palette_key
    r.set_palette("no-such-palette")
    assert r.engine.palette_key == before
    assert r.settings.palette_key == before


def test_stats_reports_stream_and_device_fields(r):
    assert wait_for(lambda: r.sender.frames > 2)
    st = r.stats()
    for key in ("fps", "p99_ms", "late_frames", "state", "device_online", "web_ok",
                "underruns", "restarts", "device_name", "ddp_errors", "mode", "wled_native_fx",
                "online_flips"):
        assert key in st
    assert st["state"] == "on"
    assert st["device_name"] == "fake-speakers"


# -- app.main branch selection --------------------------------------------------------
class _Selected(Exception):
    pass


@pytest.mark.parametrize("platform,output", [("linux", "wled"), ("linux", "ble"), ("win32", "ble")])
def test_linux_path_unchanged(monkeypatch, platform, output):
    import engine.runtime as runtime_mod

    class FakeCapture:
        def __init__(self, engine):
            pass

        def start(self):
            raise _Selected

    def no_runtime(*a, **kw):
        raise AssertionError("non-Windows-WLED branches must not build LuminaRuntime")

    monkeypatch.setattr(runtime_mod, "LuminaRuntime", no_runtime)
    monkeypatch.setattr(app, "PulseAudioMonitorCapture", FakeCapture)
    monkeypatch.setattr(app, "MPRISTracker", FakeMpris)
    monkeypatch.setattr(app, "TrackDatabase", lambda: SimpleNamespace(get_profile=lambda *a: None))
    monkeypatch.setattr(app, "OUTPUT_MODE", output)
    monkeypatch.setattr(sys, "platform", platform)
    with pytest.raises(_Selected):
        asyncio.run(app.main())


def test_windows_wled_main_uses_runtime_and_passes_app_classes(monkeypatch, tmp_path):
    import engine.runtime as runtime_mod
    from engine import settings as settings_mod

    seen = {}

    class FakeRuntime:
        def __init__(self, settings, **kw):
            seen.update(kw, settings=settings)

        def start(self):
            raise _Selected

        def shutdown(self):
            seen["shutdown"] = True

    monkeypatch.setattr(runtime_mod, "LuminaRuntime", FakeRuntime)
    monkeypatch.setattr(settings_mod, "default_path", lambda: tmp_path / "settings.json")
    monkeypatch.setattr(app, "OUTPUT_MODE", "wled")
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr("engine.winapi.acquire_single_instance", lambda name: True)
    with pytest.raises(_Selected):
        asyncio.run(app.main())
    assert seen["app_module"] is app
    assert isinstance(seen["settings"], Settings)
    assert seen["shutdown"] is True


def test_windows_main_refuses_to_double_stream_beside_the_tray(monkeypatch, capsys):
    import engine.runtime as runtime_mod
    from engine.winapi import LUMINA_MUTEX

    asked = []

    def taken(name):
        asked.append(name)
        return False

    def no_runtime(*a, **k):
        pytest.fail("a second stream must not start")

    monkeypatch.setattr(runtime_mod, "LuminaRuntime", no_runtime)
    monkeypatch.setattr(app, "OUTPUT_MODE", "wled")
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr("engine.winapi.acquire_single_instance", taken)
    asyncio.run(app.main())
    assert asked == [LUMINA_MUTEX]
    assert "already running" in capsys.readouterr().out


# -- change listeners ---------------------------------------------------------


@pytest.fixture
def changes(r):
    seen = []
    r.add_change_listener(lambda: seen.append(1))
    return seen


def test_listeners_hear_tray_and_hotkey_changes(r, changes):
    for act in (lambda: r.set_mode_group("rivers"), r.next_preset,
                lambda: r.set_palette(_other_palette()), lambda: r.set_sensitivity(1.5),
                r.toggle_power):
        changes.clear()
        act()
        assert changes


def test_listeners_hear_power_state_and_online_changes(r, changes):
    changes.clear()
    r.power._set_online(False)
    assert changes
    changes.clear()
    r.request_power_off()
    assert wait_for(lambda: r.power.state == "off")
    assert changes


def test_listeners_hear_web_panel_changes(r, changes):
    for act in (lambda: setattr(r.engine, "sensitivity", 2.0),
                lambda: r.engine.set_palette(_other_palette()),
                lambda: r.engine.set_mode("horse_race")):
        changes.clear()
        act()
        r._tick()
        assert changes


def test_listeners_hear_brightness_changes(r, changes):
    changes.clear()
    r.power.set_brightness(25)      # the tray's route
    r._tick()
    assert changes
    changes.clear()
    r.engine.master_brightness = 0.6    # the web panel's route
    r._tick(now=1e9)
    assert changes


def test_a_raising_listener_cannot_stop_the_others(r, caplog):
    seen = []

    def boom():
        raise RuntimeError("listener failed")

    r.add_change_listener(boom)
    r.add_change_listener(lambda: seen.append(1))
    with caplog.at_level(logging.ERROR):
        r.next_preset()
    assert seen and "listener failed" in caplog.text


def test_power_desired_leads_the_state(r):
    assert r.power_desired is True
    r.toggle_power()
    assert r.power_desired is False         # at once, before the worker gets there
    assert wait_for(lambda: r.power.state == "off")
    r.toggle_power()
    assert r.power_desired is True
    assert wait_for(lambda: r.power.state == "on")


def test_power_desired_before_start_reads_settings(build):
    assert build(Settings(power_on=False)).power_desired is False
    assert build(Settings(power_on=True)).power_desired is True


def test_toggle_power_persists_the_choice(r):
    r.toggle_power()
    assert r.settings.power_on is False
    r.toggle_power()
    assert r.settings.power_on is True


def test_toggle_on_goes_through_the_rewake_path(build, monkeypatch):
    rt = build(Settings(power_on=False))
    rt.start()
    seen = []
    monkeypatch.setattr(rt, "request_power_on", lambda: seen.append("on"))
    monkeypatch.setattr(rt, "request_power_off", lambda: seen.append("off"))
    rt.toggle_power()
    assert seen == ["on"]


def test_toggle_after_shutdown_cannot_change_the_saved_power_state(build):
    rt = build(Settings(power_on=True))
    rt.start()
    assert wait_for(lambda: rt.power.state == "on")
    rt.shutdown()
    rt.toggle_power()
    assert rt.settings.power_on is True


def test_toggle_before_start_is_harmless(build):
    build().toggle_power()


def test_suspend_and_resume_route_to_power_and_are_safe_before_start(build):
    rt = build()
    rt.on_suspend()
    rt.on_resume()
    rt.start()
    assert wait_for(lambda: rt.power.state == "on")
    rt.on_suspend()
    assert wait_for(lambda: rt.power.state == "sleep")
    rt.on_resume()
    assert wait_for(lambda: rt.power.state == "on")


def test_waking_clears_the_renderer_transition(r, monkeypatch):
    calls = []
    monkeypatch.setattr(r.renderer, "reset_transition", lambda: calls.append(1))
    r._on_power_change("waking")
    assert calls
    calls.clear()
    r._on_power_change("fading")
    assert not calls


# -- web panel modes reach Settings; track profiles do not ---------------------


@pytest.mark.parametrize("mode,group,index", [
    ("horse_race", "beat", 1),
    ("vibe_match", "affective", 0),
    ("flowing_river:lava", "rivers", 3),
    ("beat", "beat", 0),                    # legacy alias, as the panel's Beat button sends it
])
def test_web_mode_updates_group_and_preset(r, mode, group, index):
    r.engine.set_mode(mode)
    r._tick()
    assert r.settings.mode_group == group
    assert r.settings.preset_index[group] == index
    assert r.active_mode_group == group


def test_web_ocean_is_a_custom_mode_outside_the_groups(r):
    r.engine.set_mode("ocean")
    r._tick()
    assert r.settings.custom_mode == "ocean"
    assert r.active_mode_group is None


def test_web_native_effect_selects_the_native_group(r):
    fx, _ = NATIVE_PRESETS[3]
    r.engine.set_wled_effect(fx, "x")
    r._tick()
    assert r.settings.mode_group == "native"
    assert r.settings.preset_index["native"] == 3


def test_web_native_effect_outside_the_presets_keeps_the_saved_index(r):
    r.engine.set_wled_effect(999, "x")
    r._tick()
    assert r.settings.mode_group == "native"
    assert "native" not in r.settings.preset_index


def test_web_hardware_pattern_shows_no_group_and_survives_restart(r, build):
    r.engine.set_mode("hw_pattern_45")
    r._tick()
    assert r.active_mode_group is None
    assert r.settings.custom_mode == "hw_pattern_45"
    again = build(Settings(custom_mode="hw_pattern_45"))
    assert again.engine.mode == "hw_pattern_45" and again.engine.hardware_pattern_idx == 45


def test_legacy_mode_that_is_really_a_pattern_is_not_filed_under_a_group(r):
    r.engine.set_mode("meteor_rain")        # set_mode routes this to hardware pattern 45
    r._tick()
    assert r.active_mode_group is None


def test_tray_group_choice_clears_a_custom_mode(r):
    r.engine.set_mode("hw_pattern_45")
    r._tick()
    r.set_mode_group("rivers")
    assert r.settings.custom_mode == ""
    assert r.active_mode_group == "rivers"
    r._tick()
    assert r.active_mode_group == "rivers"


def test_next_preset_clears_a_custom_mode(r):
    r.engine.set_mode("hw_pattern_45")
    r._tick()
    r.next_preset()
    assert r.settings.custom_mode == ""


def test_solid_colour_and_speed_survive_a_restart(r):
    r.engine.custom_color[:] = [10, 200, 30]
    r.engine.set_mode("solid")
    r.engine.speed_multiplier = 2.0
    r._tick()
    r._dirty_at = -1e9
    r._tick()                                       # adopt, then flush the debounced save
    assert wait_for(lambda: Settings.load(r._settings_path).solid_rgb == [10, 200, 30])
    s = Settings.load(r._settings_path)
    assert (s.custom_mode, s.solid_rgb, s.speed) == ("solid", [10, 200, 30], 2.0)


def test_restored_native_effect_outside_the_presets(build):
    r = build(Settings(wled_fx=212, mode_group="native"))
    assert r.engine.wled_native_fx == 212


def test_adopting_a_non_listed_native_effect_and_leaving_it(r):
    r.engine.set_wled_effect(212, "Odd")
    r._tick()
    assert (r.settings.mode_group, r.settings.wled_fx) == ("native", 212)
    r.engine.set_mode("spectrum")
    r._tick()
    assert r.settings.wled_fx == -1


def test_first_frame_after_restore_is_the_saved_colour_not_white(build):
    r = build(Settings(custom_mode="solid", solid_rgb=[0, 0, 255]))
    assert r.engine.mode == "solid" and list(r.engine.custom_color) == [0, 0, 255]
    frame = r.renderer.tick(1 / 40)
    assert frame is not None and frame[:, 0].max() == 0 and frame[:, 1].max() == 0


def test_bad_saved_custom_mode_does_not_stop_startup(build, monkeypatch, caplog):
    real = app.MusicEngine.set_mode

    def picky(self, mode):
        if mode == "broken":
            raise ValueError("bad mode")
        real(self, mode)

    monkeypatch.setattr(app.MusicEngine, "set_mode", picky)
    s = Settings(custom_mode="broken", mode_group="rivers")
    with caplog.at_level(logging.WARNING):
        rt = build(s)
    assert s.custom_mode == ""
    assert rt.engine.mode == "emerald_wave"
    assert "broken" in caplog.text


def test_tray_mode_changes_are_not_read_back_as_web_changes(r):
    r.set_mode_group("rivers")
    r.next_preset()
    r._tick()
    assert r.settings.mode_group == "rivers"
    assert r.settings.preset_index == {"rivers": 1}
    assert r.settings.custom_mode == ""


PROFILE = {"mode": "acoustic_fountain", "palette": "crimson", "sensitivity": 2.2, "speed": 1.5}


def _track(r, profile=PROFILE):
    r._apply_track_change({"title": "T", "artist": "A", "album": "", "profile": profile})


def test_track_profile_applies_but_is_not_persisted_globally(build):
    s = Settings(mode_group="rivers", palette_key="cyan", sensitivity=1.1)
    rt = build(s)
    rt.start()
    assert wait_for(lambda: rt.power.state == "on")
    _track(rt)
    assert rt.engine.mode == "acoustic_fountain"
    assert rt.engine.palette_key == "crimson"
    assert rt.engine.sensitivity == pytest.approx(2.2)
    rt._tick()
    assert (s.mode_group, s.palette_key) == ("rivers", "cyan")
    assert s.sensitivity == pytest.approx(1.1)
    assert rt._dirty_at is None


def test_user_change_after_a_track_profile_still_persists(r):
    _track(r)
    r._tick()
    r.engine.set_palette("cyan")
    r.engine.sensitivity = 0.7
    r.engine.set_mode("horse_race")
    r._tick()
    assert r.settings.palette_key == "cyan"
    assert r.settings.sensitivity == pytest.approx(0.7)
    assert r.settings.mode_group == "beat" and r.settings.preset_index["beat"] == 1


def test_panel_change_pending_when_a_track_starts_is_not_lost(r):
    r.engine.sensitivity = 0.7              # no tick has seen this yet
    _track(r, {"palette": "crimson"})
    r._tick()
    assert r.settings.sensitivity == pytest.approx(0.7)
    assert r.settings.palette_key != "crimson"


def test_track_monitor_uses_the_track_change_path(build, monkeypatch):
    rt = build()
    seen = []
    monkeypatch.setattr(rt, "_apply_track_change", seen.append)
    monkeypatch.setattr(FakeMpris, "get_metadata", lambda self: {
        "title": "T", "artist": "A", "album": "", "profile": None})
    rt.start()
    assert wait_for(lambda: seen)
    assert seen[0]["title"] == "T"


def test_invalid_saved_palette_is_corrected_and_saved(build):
    s = Settings(palette_key="no-such-palette")
    rt = build(s)
    assert s.palette_key == rt.engine.palette_key
    assert rt._dirty_at is not None


def test_autostart_note_is_saved_through_the_worker(r, changes):
    changes.clear()
    r.note_autostart(True)
    assert r.settings.autostart is True
    assert r._dirty_at is not None and changes


# -- periodic stats for the hardware acceptance run ----------------------------


def test_stats_reach_the_log_about_once_a_minute(r, caplog):
    def stat_lines():
        return [m for m in caplog.messages if m.startswith("stats ")]

    with caplog.at_level(logging.INFO, logger="engine.runtime"):
        r._next_stats_at = None
        r._tick(now=1000.0)
        assert stat_lines() == []
        r._tick(now=1059.0)
        assert stat_lines() == []
        r._tick(now=1060.5)
        assert len(stat_lines()) == 1
        r._tick(now=1061.0)
        assert len(stat_lines()) == 1
        r._tick(now=1121.0)
        assert len(stat_lines()) == 2
    line = stat_lines()[0]
    for field in ("fps=", "p99_ms=", "underruns=", "state=", "ddp_errors="):
        assert field in line


def test_final_stats_are_logged_at_shutdown(build, caplog):
    rt = build()
    rt.start()
    assert wait_for(lambda: rt.power.state == "on")
    with caplog.at_level(logging.INFO, logger="engine.runtime"):
        rt.shutdown()
    assert any(m.startswith("stats ") for m in caplog.messages)


def _read_telemetry(port):
    async def go():
        async with aiohttp.ClientSession() as session:
            async with session.ws_connect(f"http://127.0.0.1:{port}/ws") as ws:
                msg = await asyncio.wait_for(ws.receive(), 3.0)
                return json.loads(msg.data)
    return asyncio.run(go())


def test_telemetry_carries_the_real_strip_frame(build):
    r = build(start_web=True)
    r.start()
    assert r.web_ok
    assert wait_for(lambda: r.power.state == "on" and r.stream.latest_frame() is not None)
    data = _read_telemetry(r.web_port)
    assert len(base64.b64decode(data["strip"])) == NUM_LEDS * 3


def test_telemetry_strip_is_null_when_off(build):
    r = build(start_web=True)
    r.start()
    assert r.web_ok
    assert wait_for(lambda: r.power.state == "on")
    r.power.request(False)
    assert wait_for(lambda: r.power.state == "off")
    assert _read_telemetry(r.web_port)["strip"] is None


class FakeAudioSync:
    def __init__(self):
        self.sent = []
        self.closed = False

    def send(self, features, spectrum):
        self.sent.append((features, list(spectrum)))
        return True

    def close(self):
        self.closed = True


def test_audio_reaches_wled_only_while_a_native_effect_runs(build):
    sync = FakeAudioSync()
    r = build(audio_sync=sync)
    r.start()
    assert wait_for(lambda: r.power.state == "on")
    block = np.full(1024, 0.25, np.float32)

    sync.sent.clear()
    r._on_audio_block(block)
    assert sync.sent == []                  # LUMINA is drawing, so WLED's effects are not showing

    r.set_mode_group("native")
    sync.sent.clear()
    r._on_audio_block(block)
    assert len(sync.sent) == 1
    assert sync.sent[0][0] is r.dsp.latest and len(sync.sent[0][1]) == 32

    r.power.request(False)
    assert wait_for(lambda: r.power.state == "off")
    sync.sent.clear()
    r._on_audio_block(block)
    assert sync.sent == []


def test_audio_sync_closes_on_shutdown(build):
    sync = FakeAudioSync()
    r = build(audio_sync=sync)
    r.start()
    r.shutdown()
    assert sync.closed


def test_switching_groups_keeps_wled_fx_in_step(r):
    r.set_mode_group("native")
    assert r.settings.wled_fx == NATIVE_PRESETS[0][0]
    r.set_mode_group("beat")
    assert r.settings.wled_fx == -1


def test_restore_of_a_listed_native_effect_keeps_its_preset_name(build):
    fx, name = NATIVE_PRESETS[1]
    r = build(Settings(mode_group="native", wled_fx=fx))
    assert (r.engine.wled_native_fx, r.engine.wled_native_fx_name) == (fx, name)


def test_vibe_match_and_autopilot_pass_through():
    engine = app.MusicEngine(SimpleNamespace(get_profile=lambda *a: None))
    for m in ("vibe_match", "autopilot"):
        engine.set_mode(m)
        assert engine.get_effective_mode() == m


# -- WLED live preview ----------------------------------------------------------------
def test_wled_client_get_live_never_raises():
    from engine.transport import WledClient
    assert WledClient(host="127.0.0.1:1", timeout=0.2).get_live() is None


@pytest.fixture
def runtime_with_native_fx(build):
    rt = build()
    rt.wled.get_live = lambda: {"leds": ["0000FF"] * NUM_LEDS}
    rt.engine.wled_native_fx = 212
    rt.start()
    assert wait_for(lambda: rt.power.state == "on")
    return rt


def test_telemetry_marks_wled_frames(runtime_with_native_fx):
    rt = runtime_with_native_fx
    station = app.WebStation.__new__(app.WebStation)
    station.engine, station.ble, station.mpris = rt.engine, rt.facade, FakeMpris(None)
    rt._tick()
    assert wait_for(lambda: rt.engine.strip_source() is not None)
    t = station.telemetry()
    assert t["strip_kind"] == "wled" and t["strip"]


def test_streamed_frames_are_marked_duty(r):
    station = app.WebStation.__new__(app.WebStation)
    station.engine, station.ble, station.mpris = r.engine, r.facade, FakeMpris(None)
    assert wait_for(lambda: r.engine.strip_source() is not None)
    t = station.telemetry()
    assert t["strip_kind"] == "duty" and t["strip"]


def test_strip_pair_is_consistent_while_streaming_and_native(runtime_with_native_fx):
    rt = runtime_with_native_fx
    rt.stream.latest_info = lambda: (bytes(444), 7, 0.01)
    frame, kind = rt.strip_frame_and_kind()
    assert frame == bytes(444) and kind == "duty"
    assert rt.strip_state() == (bytes(444), "duty", 7, 0.01)
    rt.stream.latest_info = lambda: None
    rt._tick()
    assert wait_for(lambda: rt.strip_frame_and_kind()[0] is not None)
    assert rt.strip_frame_and_kind()[1] == "wled"


def test_power_off_gives_no_strip_and_duty_kind(build):
    rt = build()
    rt.engine.wled_native_fx = 212
    assert rt.strip_frame_and_kind() == (None, "duty")


# -- set_cct ----------------------------------------------------------------------------
@pytest.fixture
def web(build):
    rt = build(start_web=True)
    rt.start()
    assert rt.web_ok
    assert wait_for(lambda: rt.power.state == "on")
    return rt


def test_set_cct_sets_a_warm_solid(web):
    r = web
    ws_send(r.web_port, {"action": "set_cct", "kelvin": 2700})
    assert wait_for(lambda: r.engine.mode == "solid")
    cr, cg, cb = r.engine.custom_color
    assert cr == 255 and cb < cg < cr


def test_set_cct_is_calibrated_and_clamped(web):
    r = web
    from engine.color import kelvin_to_rgb
    ws_send(r.web_port, {"action": "set_cct", "kelvin": 6500})
    assert wait_for(lambda: r.engine.mode == "solid")
    assert tuple(int(c) for c in r.engine.custom_color) == tuple(kelvin_to_rgb(6500))
    ws_send(r.web_port, {"action": "set_cct", "kelvin": "junk"})   # bad input must not crash the handler
    ws_send(r.web_port, {"action": "set_cct", "kelvin": 4000})
    assert wait_for(lambda: tuple(int(c) for c in r.engine.custom_color) == tuple(kelvin_to_rgb(4000)))


# -- Colors tab leaves patterns and native effects ------------------------------------
def _enter_wled_effect(r):
    r.engine.set_wled_effect(9, "Rainbow")
    r._tick()
    assert wait_for(lambda: r.wled.of_key("native") and r.wled.of_key("native")[-1] != LIVE_ON)


def _enter_ic_pattern(r):
    r.engine.set_mode("hw_pattern_45")


def _enter_vibe_curator(r):
    r.engine.set_mode("vibe_curator")
    assert r.engine.hardware_pattern_idx is not None


COLOUR_PICKS = {
    "set_custom_color": ({"action": "set_custom_color", "color": [255, 0, 0]}, [255, 0, 0]),
    "set_cct": ({"action": "set_cct", "kelvin": 2700}, None),
    "test_color": ({"action": "test_color", "color": "blue"}, [0, 0, 255]),
}


@pytest.mark.parametrize("pick", sorted(COLOUR_PICKS))
@pytest.mark.parametrize("enter", [_enter_wled_effect, _enter_ic_pattern, _enter_vibe_curator],
                         ids=["wled_effect", "ic_pattern", "vibe_curator"])
def test_colour_pick_leaves_any_pattern_or_native_effect_for_solid(web, enter, pick):
    r = web
    enter(r)
    message, rgb = COLOUR_PICKS[pick]
    if rgb is None:
        from engine.color import kelvin_to_rgb
        rgb = list(kelvin_to_rgb(message["kelvin"]))
    ws_send(r.web_port, message)
    assert wait_for(lambda: r.engine.mode == "solid")
    assert r.engine.hardware_pattern_idx is None
    assert r.engine.wled_native_fx is None and r.engine.wled_native_fx_name is None
    assert [int(c) for c in r.engine.custom_color] == rgb
    assert r.engine.get_effective_mode() == "solid"
    assert wait_for(lambda: r.renderer._key == ("effect", "solid"))   # the renderer draws it
    if enter is _enter_wled_effect:
        r._tick()
        assert wait_for(lambda: r.wled.of_key("native")[-1] == LIVE_ON)  # DDP streaming resumes


# -- diagnostic colours are not the user's settings -------------------------------------
def _saved(r):
    r._sync_settings()
    s = r.settings
    return (list(s.solid_rgb), s.mode_group, s.custom_mode, s.wled_fx)


def test_test_colour_is_not_adopted_into_settings(build):
    r = build(Settings(solid_rgb=[10, 20, 30], mode_group="ambient"), start_web=True)
    r.start()
    assert wait_for(lambda: r.power.state == "on")
    before = _saved(r)
    ws_send(r.web_port, {"action": "test_color", "color": "red"})
    assert wait_for(lambda: r.engine.mode == "solid")
    assert [int(c) for c in r.engine.custom_color] == [255, 0, 0]
    assert _saved(r) == before
    r._tick()
    assert _saved(r) == before
    # Leaving the test for a real mode keeps the saved colour, and adopts only the mode.
    ws_send(r.web_port, {"action": "set_mode", "mode": "ocean"})
    assert wait_for(lambda: r.engine.mode == "ocean")
    assert [int(c) for c in r.engine.custom_color] == [10, 20, 30]
    after = _saved(r)
    assert after[0] == [10, 20, 30]
    assert after[2] != "solid"


def test_real_colour_pick_after_a_test_colour_is_saved(build):
    r = build(Settings(solid_rgb=[10, 20, 30], mode_group="ambient"), start_web=True)
    r.start()
    assert wait_for(lambda: r.power.state == "on")
    ws_send(r.web_port, {"action": "test_color", "color": "green"})
    assert wait_for(lambda: r.engine.mode == "solid")
    ws_send(r.web_port, {"action": "set_custom_color", "color": [1, 2, 3]})
    assert wait_for(lambda: [int(c) for c in r.engine.custom_color] == [1, 2, 3])
    saved = _saved(r)
    assert saved[0] == [1, 2, 3]
    assert saved[2] == "solid" or "solid" in MODE_PRESETS.get(saved[1], ())


def test_real_colour_pick_is_saved(build):
    r = build(Settings(solid_rgb=[10, 20, 30], mode_group="ambient"), start_web=True)
    r.start()
    assert wait_for(lambda: r.power.state == "on")
    ws_send(r.web_port, {"action": "set_cct", "kelvin": 2700})
    assert wait_for(lambda: r.engine.mode == "solid")
    from engine.color import kelvin_to_rgb
    assert _saved(r)[0] == list(kelvin_to_rgb(2700))


# -- set_speed --------------------------------------------------------------------------
def test_set_speed_is_clamped_and_ignores_non_finite_values(web):
    r = web
    ws_send(r.web_port, {"action": "set_speed", "value": 1.5})
    assert wait_for(lambda: r.engine.speed_multiplier == 1.5)
    ws_send(r.web_port, {"action": "set_speed", "value": float("nan")},
            {"action": "set_speed", "value": float("inf")},
            {"action": "set_speed", "value": "junk"})
    time.sleep(0.1)
    assert r.engine.speed_multiplier == 1.5
    ws_send(r.web_port, {"action": "set_speed", "value": 9})
    assert wait_for(lambda: r.engine.speed_multiplier == 2.5)
    ws_send(r.web_port, {"action": "set_speed", "value": 0.01})
    assert wait_for(lambda: r.engine.speed_multiplier == 0.5)
    r._sync_settings()
    assert r.settings.speed == 0.5


def test_telemetry_reports_custom_colour(r):
    station = app.WebStation.__new__(app.WebStation)
    station.engine, station.ble, station.mpris = r.engine, r.facade, FakeMpris(None)
    r.engine.custom_color[:] = [10, 20, 30]
    assert station.telemetry()["custom_color"] == [10, 20, 30]


def _stub_discovery(r, monkeypatch, found):
    calls = []
    monkeypatch.setattr(r, "_resolve", staticmethod(lambda name, wait=0: None))
    monkeypatch.setattr(r, "_scan_subnet", lambda: found)
    monkeypatch.setattr(r, "_set_wled_host", lambda ip, persist=False: calls.append(ip))
    r._next_scan = 0.0
    return calls


def test_discovery_finding_the_current_host_does_not_retarget(r, monkeypatch):
    calls = _stub_discovery(r, monkeypatch, r.wled_host)
    r._discover_run()
    assert calls == []


def test_discovery_finding_a_new_host_retargets(r, monkeypatch):
    calls = _stub_discovery(r, monkeypatch, "10.9.8.7")
    r._discover_run()
    assert calls == ["10.9.8.7"]


def test_capture_blocks_reach_dsp_through_the_worker_and_stats_report_it(r):
    seen = []
    r.audio_worker._handler = lambda b: seen.append(b.shape)
    r.capture._on_block(np.zeros(1024, np.float32))
    assert wait_for(lambda: seen)
    st = r.stats()
    for key in ("audio_dropped", "audio_cb_p99_ms", "dsp_p99_ms", "audio_errors"):
        assert key in st


# -- Phase 3: frame sequence, staleness, adaptive and bounded telemetry --------------------


class _FakeWs:
    def __init__(self, delay=0.0, fail=False):
        self.delay, self.fail, self.sent, self.closed = delay, fail, [], False

    async def send_str(self, payload):
        if self.fail:
            raise ConnectionResetError("gone")
        if self.delay:
            await asyncio.sleep(self.delay)
        self.sent.append(payload)

    def force_close(self):
        self.closed = True


def _station(rt):
    st = app.WebStation.__new__(app.WebStation)
    st.engine, st.ble, st.mpris = rt.engine, rt.facade, FakeMpris(None)
    st.websockets, st.ws_state = set(), {}
    st._slow_json, st._slow_at = None, -1e9
    return st


def _join(st, ws, visible=True):
    st.websockets.add(ws)
    st.ws_state[ws] = {"visible": visible, "full": True, "last": 0.0}


def test_stream_frames_carry_increasing_sequence_and_match_what_is_sent(r):
    assert wait_for(lambda: r.stream.latest_info() is not None)
    a = r.stream.latest_info()
    assert wait_for(lambda: r.stream.latest_info()[1] > a[1])
    b = r.stream.latest_info()
    assert len(b[0]) == NUM_LEDS * 3 and 0.0 <= b[2] < 0.5
    # the preview bytes are the bytes the sender got: the last sent frame equals latest
    frame, kind, seq, age = r.strip_state()
    assert kind == "duty" and seq >= b[1] and age < 0.5


def test_stalled_stream_frame_is_rejected_as_stale(r):
    assert wait_for(lambda: r.stream.latest_info() is not None)
    r.stream.pause()
    assert r.stream.latest_info() is None
    r.stream.resume()
    r.stream._stop.set()                # stall the loop without clearing the last frame
    r.stream._thread.join(2)
    time.sleep(0.6)
    assert r.stream.latest_info() is None and r.strip_state()[0] is None


def test_wled_live_frames_carry_sequence_and_go_stale(runtime_with_native_fx):
    rt = runtime_with_native_fx
    rt._tick()
    assert wait_for(lambda: rt.strip_state()[0] is not None)
    frame, kind, seq, age = rt.strip_state()
    assert kind == "wled" and seq >= 1 and age < 1.0
    assert wait_for(lambda: rt.strip_state()[2] > seq)


def test_telemetry_strip_encoded_once_per_frame_and_has_seq_and_age(r):
    st = _station(r)
    assert wait_for(lambda: r.stream.latest_info() is not None)
    r.stream.latest_info = lambda: (bytes(444), 5, 0.02)
    t1, t2 = st._hot(), st._hot()
    assert t1["strip_seq"] == 5 and t1["strip_age_ms"] == 20 and t1["strip_kind"] == "duty"
    assert t1["strip"] is t2["strip"]            # same cached string, no re-encode
    assert "album_palette" not in t1 and "album_palette" in st.telemetry()


def test_hidden_client_gets_one_round_per_second_and_slow_part_only_on_change(r):
    st = _station(r)
    vis, hid = _FakeWs(), _FakeWs()
    _join(st, vis)
    _join(st, hid, visible=False)

    async def go():
        await st.broadcast_once(100.0)
        await st.broadcast_once(100.1)
        await st.broadcast_once(100.2)
        await st.broadcast_once(101.2)

    asyncio.run(go())
    assert len(vis.sent) == 4 and len(hid.sent) == 2
    assert "album_palette" in json.loads(vis.sent[0])      # first message is full
    assert "album_palette" not in json.loads(vis.sent[1])  # then only the fast part
    assert all(len(m) < len(vis.sent[0]) for m in vis.sent[1:3])


def test_slow_and_disconnected_clients_never_block_or_leak(r, monkeypatch):
    monkeypatch.setattr(app, "SEND_TIMEOUT_S", 0.05)
    st = _station(r)
    fast, slow, dead = _FakeWs(), _FakeWs(delay=5.0), _FakeWs(fail=True)
    for ws in (fast, slow, dead):
        _join(st, ws)

    async def go():
        t0 = time.monotonic()
        await st.broadcast_once(10.0)
        return time.monotonic() - t0

    took = asyncio.run(go())
    assert took < 1.0 and len(fast.sent) == 1
    assert slow.closed and dead.closed
    assert st.websockets == {fast} and set(st.ws_state) == {fast}


def test_telemetry_interval_backs_off_and_recovers_within_bounds():
    base = 1 / 30
    cur = base
    for _ in range(20):
        cur = app.next_telemetry_interval(cur, work=cur, base=base)      # always overloaded
    assert cur == pytest.approx(0.1)                                      # capped at 10 Hz
    for _ in range(60):
        cur = app.next_telemetry_interval(cur, work=0.0, base=base)
    assert cur == pytest.approx(base)


def test_high_frequency_rounds_stay_cheap_and_never_slow_the_stream(r):
    st = _station(r)
    ws = _FakeWs()
    _join(st, ws)

    async def go():
        t0 = time.perf_counter()
        for i in range(300):
            await st.broadcast_once(50.0 + i * 0.033)
        return (time.perf_counter() - t0) / 300 * 1000

    ms = asyncio.run(go())
    assert len(ws.sent) == 300 and ms < 5.0
    # stats()["fps"] is 0.0 until two frames have been sent; wait (bounded) for that, never for a good reading
    assert wait_for(lambda: r.stream.stats()["fps"] > 0), "the stream never rendered two frames"
    assert r.stream.stats()["fps"] > 30


def test_preview_socket_idles_when_no_panel_is_visible(runtime_with_native_fx):
    rt = runtime_with_native_fx
    rt.engine.ui_visible = lambda: False
    rt._sync_preview()
    assert not rt.preview._active.is_set()
    rt.engine.ui_visible = lambda: True
    rt._sync_preview()
    assert rt.preview._active.is_set()
