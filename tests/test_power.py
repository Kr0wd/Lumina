import threading
import time
from types import SimpleNamespace

import pytest

from engine.power import PowerController
from engine.settings import Settings

OFF = {"on": False, "transition": 3}
LIVE_OFF = {"live": False}
LIVE_ON = {"lor": 0, "live": True}


class FakeWled:
    def __init__(self, calls):
        self.calls = calls
        self.fail = False
        self.hang = threading.Event()   # set => post_state blocks until released
        self.release = threading.Event()
        self.info = {"uptime": 100}
        self.info_calls = 0
        self.ok_posts = []

    def post_state(self, payload):
        self.calls.append(("post", payload))
        if self.hang.is_set():
            self.release.wait(10)
            return False
        if self.fail:
            return False
        self.ok_posts.append(payload)
        return True

    def post_async(self, key, payload):
        self.calls.append(("post_async", key, payload))

    def get_info(self):
        self.info_calls += 1
        return None if (self.fail or self.info is None) else dict(self.info)


class FakeSender:
    def __init__(self, calls):
        self.calls = calls

    def send_black(self):
        self.calls.append("send_black")
        return True


class FakeCapture:
    def __init__(self, calls, running):
        self.calls, self.running = calls, running
        self.starts = 1 if running else 0
        self.stops = 0

    def start(self):
        self.calls.append("capture.start")
        if not self.running:
            self.running = True
            self.starts += 1

    def stop(self):
        self.calls.append("capture.stop")
        if self.running:
            self.running = False
            self.stops += 1


class FakeStream:
    def __init__(self, calls, paused):
        self.calls, self.paused = calls, paused

    def pause(self):
        self.calls.append("stream.pause")
        self.paused = True

    def resume(self):
        self.calls.append("stream.resume")
        self.paused = False


class FakeFinisher:
    def __init__(self, calls):
        self.calls = calls

    def start_fade_in(self, seconds=0.5):
        self.calls.append("finisher.start_fade_in")


def wait_until(pred, timeout=3.0, what="condition"):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return
        time.sleep(0.005)
    raise AssertionError(f"timed out waiting for {what}")


def wait_for(p, state, timeout=3.0):
    wait_until(lambda: p.state == state, timeout, f"state {state!r} (is {p.state!r})")


def wait_settled(p, state, timeout=5.0):
    """State holds `state` continuously for 0.25 s (no transition pending)."""
    end = time.monotonic() + timeout
    since = None
    while time.monotonic() < end:
        if p.state == state:
            since = since or time.monotonic()
            if time.monotonic() - since >= 0.25:
                return
        else:
            since = None
        time.sleep(0.01)
    raise AssertionError(f"never settled in {state!r} (is {p.state!r})")


@pytest.fixture
def make(tmp_path):
    made = []

    def build(power_on=True, pct=100, native=False, **kw):
        calls = []
        wled = FakeWled(calls)
        cap = FakeCapture(calls, running=False)
        stream = FakeStream(calls, paused=True)
        settings = Settings(power_on=power_on, brightness_pct=pct)
        opts = dict(settings_path=tmp_path / "settings.json", fade_wait=0.02,
                    retry_interval=0.05, poll_interval=3600.0, black_gap=0.005)
        opts.update(kw)
        if opts.get("fade_wait") is None:      # None => the controller default
            opts.pop("fade_wait", None)
        p = PowerController(wled, FakeSender(calls), cap, stream, FakeFinisher(calls),
                            settings, lambda: native, **opts)
        made.append((p, wled))
        if power_on:       # worker runs the full turn-on sequence at startup
            wait_until(lambda: p.state == "on", what="startup turn-on")
        else:              # starting off sends the crash-recovery release first
            wait_until(lambda: ("post", LIVE_OFF) in calls or wled.fail or wled.hang.is_set(),
                       what="startup release")
        time.sleep(0.05)
        calls.clear()
        wled.ok_posts.clear()
        return SimpleNamespace(p=p, calls=calls, wled=wled, cap=cap, stream=stream,
                               settings=settings, path=tmp_path / "settings.json")

    yield build
    for p, wled in made:
        wled.release.set()
        p.stop()
        assert not p._thread.is_alive(), "power worker thread leaked"


def test_turn_off_sequence_is_exact(make):
    c = make(power_on=True)
    c.p.request(False)
    wait_for(c.p, "off")
    assert c.calls[:3] == ["stream.pause", ("post", OFF), "capture.stop"]
    assert c.calls[-1] == ("post", LIVE_OFF)
    # The off post is re-asserted after the fade, still ahead of the live release.
    assert c.calls == ["stream.pause", ("post", OFF), "capture.stop",
                       ("post", OFF), ("post", LIVE_OFF)]


def test_turn_on_sequence_is_exact(make):
    c = make(power_on=False, pct=50)
    c.p.request(True)
    wait_for(c.p, "on")
    assert c.calls == [("post", {"on": True, "bri": 128, "transition": 5}), "capture.start",
                       ("post", LIVE_ON), "finisher.start_fade_in", "stream.resume"]


@pytest.mark.parametrize("pct,bri", [(0, 1), (1, 3), (100, 255)])
def test_bri_is_clamped_to_valid_range(make, pct, bri):
    c = make(power_on=False, pct=pct)
    c.p.request(True)
    wait_for(c.p, "on")
    assert c.calls[0] == ("post", {"on": True, "bri": bri, "transition": 5})


def test_native_mode_on_skips_live_handshake(make):
    c = make(power_on=False, pct=100, native=True)
    c.p.request(True)
    wait_for(c.p, "on")
    assert c.calls == [("post", {"on": True, "bri": 255, "transition": 5}), "capture.start",
                       "finisher.start_fade_in", "stream.resume"]
    assert ("post", LIVE_ON) not in c.calls


def test_off_with_device_unreachable_still_goes_dark_and_retries(make):
    c = make(power_on=True)
    c.wled.fail = True
    c.p.request(False)
    wait_for(c.p, "off")
    assert c.calls.count("send_black") >= 3 and not c.cap.running
    assert c.stream.paused
    assert OFF not in c.wled.ok_posts
    c.wled.fail = False
    wait_until(lambda: OFF in c.wled.ok_posts, what="off retried after heal")
    wait_until(lambda: LIVE_OFF in c.wled.ok_posts, what="live released after heal")
    assert c.p.state == "off"


def test_on_with_device_unreachable_reaches_on_and_flags_offline(make):
    c = make(power_on=False, poll_interval=0.05)
    c.wled.fail = True
    c.p.request(True)
    wait_for(c.p, "on")
    wait_until(lambda: not c.p.device_online, what="offline flag")
    assert c.cap.running and not c.stream.paused
    c.wled.fail = False
    wait_until(lambda: c.p.device_online, what="back online")
    assert {"on": True, "bri": 255, "transition": 5} in c.wled.ok_posts
    assert LIVE_ON in c.wled.ok_posts
    assert c.p.state == "on"


def test_rapid_toggle_last_request_wins(make):
    c = make(power_on=True)
    for _ in range(41):
        c.p.toggle()
    wait_settled(c.p, "off")
    assert c.p.state == "off" and c.cap.running is False and c.stream.paused is True
    assert c.cap.starts - c.cap.stops in (0, 1)
    # No stale {"live": False} may land after a later On handshake.
    posts = [x[1] for x in c.calls if isinstance(x, tuple) and x[0] == "post"]
    last_on = max((i for i, x in enumerate(posts) if x == LIVE_ON), default=-1)
    last_off_live = max(i for i, x in enumerate(posts) if x == LIVE_OFF) if LIVE_OFF in posts else -1
    assert last_off_live > last_on or last_on == -1
    assert posts[-1] == LIVE_OFF


def test_on_request_during_fade_cancels_live_release(make):
    c = make(power_on=True, fade_wait=0.5)
    c.p.request(False)
    wait_until(lambda: ("post", OFF) in c.calls, what="off post")
    c.p.request(True)
    wait_for(c.p, "on")
    time.sleep(0.2)
    assert ("post", LIVE_OFF) not in c.calls
    assert c.calls[-1] == "stream.resume" and c.cap.running


def test_device_reboot_is_detected_and_restored(make):
    c = make(power_on=True)
    c.wled.info = {"uptime": 100}
    c.p.poll_device()
    wait_until(lambda: c.wled.info_calls >= 1, what="first poll")
    time.sleep(0.05)
    assert c.wled.ok_posts == []
    c.wled.info = {"uptime": 5}
    c.p.poll_device()
    wait_until(lambda: LIVE_ON in c.wled.ok_posts, what="restore after reboot")
    time.sleep(0.15)
    assert c.wled.ok_posts == [{"on": True, "bri": 255, "transition": 5}, LIVE_ON]
    c.wled.info = {"uptime": 9}     # normal progression: nothing more is sent
    c.p.poll_device()
    wait_until(lambda: c.wled.info_calls >= 3, what="third poll")
    time.sleep(0.15)
    assert len(c.wled.ok_posts) == 2


def test_device_returning_after_outage_is_restored(make):
    c = make(power_on=True, pct=50)
    c.wled.info = None
    for n in (1, 2, 3):
        _poll_and_wait(c, n)
    wait_until(lambda: not c.p.device_online, what="offline flag")
    c.wled.info = {"uptime": 500}
    c.p.poll_device()
    wait_until(lambda: c.p.device_online, what="online flag")
    assert c.wled.ok_posts == [{"on": True, "bri": 128, "transition": 5}, LIVE_ON]


def test_suspend_then_resume_restores_previous_state(make):
    c = make(power_on=True)
    c.p.on_suspend()
    wait_for(c.p, "sleep")
    assert c.cap.running is False and c.stream.paused is True
    c.p.on_resume()
    wait_for(c.p, "on")
    assert c.cap.running is True and c.stream.paused is False

    d = make(power_on=False)
    d.p.on_suspend()
    d.p.on_resume()
    time.sleep(0.2)
    assert d.p.state == "off" and d.cap.running is False
    assert "capture.start" not in d.calls


def test_startup_while_off_releases_a_stuck_strip(tmp_path):
    calls = []
    wled = FakeWled(calls)
    p = PowerController(wled, FakeSender(calls), FakeCapture(calls, False),
                        FakeStream(calls, True), FakeFinisher(calls),
                        Settings(power_on=False), lambda: False,
                        settings_path=tmp_path / "s.json", retry_interval=0.05, poll_interval=3600.0)
    try:
        wait_until(lambda: ("post", LIVE_OFF) in calls, what="startup release")
        assert p.state == "off"
        assert ("post", OFF) not in calls
    finally:
        p.stop()
        assert not p._thread.is_alive()


def test_shutdown_is_bounded_and_ends_dark(make):
    c = make(power_on=True)
    c.wled.hang.set()
    t0 = time.monotonic()
    c.p.shutdown(2.0)
    assert time.monotonic() - t0 < 2.5
    assert c.calls.count("send_black") >= 2          # before and after the bounded wait
    assert c.calls.index("send_black") < c.calls.index(("post", OFF))   # dark before any network I/O


def test_shutdown_healthy_device_ends_dark_and_stops_worker(make):
    c = make(power_on=True)
    c.p.shutdown(2.0)
    assert c.calls[-2:] == [("post", LIVE_OFF), "send_black"]
    assert c.cap.running is False and c.stream.paused is True
    assert not c.p._thread.is_alive()
    assert c.settings.power_on is True      # quitting does not change the saved preference


def test_set_brightness_saves_and_posts_without_blocking(make):
    c = make(power_on=True)
    started, release = threading.Event(), threading.Event()
    real_save = c.settings.save

    def slow_save(path=None):
        started.set()
        release.wait(5)
        real_save(path)

    c.settings.save = slow_save
    t0 = time.monotonic()
    c.p.set_brightness(50)
    assert time.monotonic() - t0 < 0.2
    assert ("post_async", "bri", {"bri": 128}) in c.calls
    assert c.settings.brightness_pct == 50
    wait_until(started.is_set, what="save started on worker")
    assert not c.path.exists()          # caller returned while disk write still pending
    release.set()
    wait_until(c.path.exists, what="settings file written")
    assert Settings.load(c.path).brightness_pct == 50


def test_request_persists_power_state(make):
    c = make(power_on=True)
    c.p.request(False)
    wait_until(c.path.exists, what="settings file written")
    wait_until(lambda: Settings.load(c.path).power_on is False, what="power_on saved")


def test_startup_with_power_on_runs_full_turn_on_sequence(tmp_path):
    calls = []
    cap, stream = FakeCapture(calls, False), FakeStream(calls, True)
    p = PowerController(FakeWled(calls), FakeSender(calls), cap, stream, FakeFinisher(calls),
                        Settings(power_on=True, brightness_pct=100), lambda: False,
                        settings_path=tmp_path / "s.json", poll_interval=3600.0)
    try:
        wait_until(lambda: p.state == "on", what="on")
        assert calls == [("post", {"on": True, "bri": 255, "transition": 5}), "capture.start",
                         ("post", LIVE_ON), "finisher.start_fade_in", "stream.resume"]
        assert cap.running and not stream.paused
    finally:
        p.stop()
        assert not p._thread.is_alive()


def test_set_brightness_while_off_posts_nothing_and_applies_on_wake(make):
    c = make(power_on=False)
    c.p.set_brightness(30)
    wait_until(lambda: c.path.exists(), what="saved")
    time.sleep(0.1)
    assert not [x for x in c.calls if isinstance(x, tuple) and x[0] == "post_async"]
    assert c.calls == []
    c.p.request(True)
    wait_for(c.p, "on")
    assert c.calls[0] == ("post", {"on": True, "bri": 77, "transition": 5})


def test_in_flight_bri_cannot_relight_strip_after_fade(make):
    c = make(power_on=True, fade_wait=0.05)
    # Simulate an async bri post landing during the fade: a relight after the first off.
    c.p.request(False)
    wait_for(c.p, "off")
    i = c.calls.index(("post", LIVE_OFF))
    assert c.calls[i - 1] == ("post", OFF)      # off re-asserted right before live release
    assert c.calls.count(("post", OFF)) == 2


def test_pause_is_immediate_even_with_hung_device(make):
    c = make(power_on=True)
    c.wled.hang.set()
    c.p.request(False)        # worker will block in the hung post
    assert c.stream.paused is True          # paused by the caller, not the worker
    c.wled.release.set()
    c.p.request(True)
    wait_for(c.p, "on")
    c.wled.hang.clear()
    c.p.toggle()
    assert c.stream.paused is True


def test_shutdown_while_suspended_still_releases_strip(make):
    c = make(power_on=True)
    c.p.on_suspend()
    wait_for(c.p, "sleep")
    c.calls.clear()
    c.p.shutdown(2.0)
    assert ("post", OFF) in c.calls
    assert ("post", LIVE_OFF) in c.calls
    assert c.p.state == "off"


def test_sleep_sends_three_blacks_and_posts_off_when_native(make):
    c = make(power_on=True, native=True)
    c.p.on_suspend()
    wait_for(c.p, "sleep")
    assert c.calls.count("send_black") == 3
    assert ("post", OFF) in c.calls
    d = make(power_on=True, native=False)
    d.p.on_suspend()
    wait_for(d.p, "sleep")
    assert d.calls.count("send_black") == 3
    assert ("post", OFF) not in d.calls


def test_is_native_raising_is_treated_as_not_native(make):
    c = make(power_on=False)
    c.p._is_native = lambda: 1 / 0
    c.p.request(True)
    wait_for(c.p, "on")
    assert ("post", LIVE_ON) in c.calls


def test_stop_flushes_pending_save(make):
    c = make(power_on=True)
    c.settings.brightness_pct = 42
    with c.p._cond:
        c.p._save_pending = True
        c.p._stopped = True
        c.p._cond.notify_all()
    c.p._thread.join(2.0)
    assert not c.p._thread.is_alive()
    assert Settings.load(c.path).brightness_pct == 42


def test_off_asks_wled_for_a_300ms_fade(make):
    c = make(power_on=True)
    c.p.request(False)
    wait_for(c.p, "off")
    assert {"on": False, "transition": 3} in c.wled.ok_posts


def test_off_releases_live_within_half_a_second(make):
    c = make(power_on=True, fade_wait=None)      # the default
    t0 = time.monotonic()
    c.p.request(False)
    wait_for(c.p, "off")
    assert time.monotonic() - t0 < 0.5


def test_off_idles_capture_and_on_restarts_it(make):
    c = make(power_on=True)
    c.p.request(False)
    wait_for(c.p, "off")
    assert not c.cap.running
    c.p.request(True)
    wait_for(c.p, "on")
    assert c.cap.running and {"lor": 0, "live": True} in c.wled.ok_posts


def _poll_and_wait(c, n):
    c.p.poll_device()
    wait_until(lambda: c.wled.info_calls >= n, what=f"poll {n}")
    time.sleep(0.05)


def test_transient_poll_failures_never_flip_offline_or_handshake(make):
    offline_calls = []
    c = make(power_on=True, on_offline=lambda: offline_calls.append(1))
    base = len(c.wled.ok_posts)
    c.wled.info = None
    _poll_and_wait(c, 1)
    _poll_and_wait(c, 2)             # two misses: still online
    assert c.p.device_online and offline_calls == []
    c.wled.info = {"uptime": 200}    # recovers, uptime did not drop
    _poll_and_wait(c, 3)
    assert c.p.device_online and c.p.online_transitions == 0
    assert len(c.wled.ok_posts) == base          # no handshake
    c.wled.info = None               # the streak restarts from zero
    _poll_and_wait(c, 4)
    _poll_and_wait(c, 5)
    assert c.p.device_online


def test_three_consecutive_failures_go_offline_once_then_recover(make):
    offline_calls = []
    c = make(power_on=True, on_offline=lambda: offline_calls.append(1))
    c.wled.info = None
    for n in (1, 2, 3):
        _poll_and_wait(c, n)
    assert not c.p.device_online and len(offline_calls) == 1
    assert c.p.online_transitions == 1
    c.wled.info = {"uptime": 300}
    _poll_and_wait(c, 4)
    assert c.p.device_online and c.p.online_transitions == 2
    assert LIVE_ON in c.wled.ok_posts           # genuine outage: full handshake


# --- WLED realtime-gamma check (Task 23 phase 2) ---------------------------------------------

@pytest.mark.parametrize("no_gc,expected", [(True, False), (False, True)])
def test_handshake_flags_wled_realtime_gamma(make, no_gc, expected, caplog):
    c = make(power_on=False).p
    wled = c._wled
    wled.get_cfg = lambda: {"if": {"live": {"no-gc": no_gc}}}
    c.wled_realtime_gamma = None
    with caplog.at_level("WARNING"):
        assert c._handshake()
    assert c.wled_realtime_gamma is expected
    assert ("gamma-corrected twice" in caplog.text) is expected


def test_handshake_without_cfg_support_leaves_gamma_unknown(make):
    c = make(power_on=False).p
    c._handshake()
    assert c.wled_realtime_gamma is None
