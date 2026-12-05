import logging
import time


from engine.wled_bridge import LivePreview, parse_live
from tests.test_runtime import wait_for


def test_parse_live_expands_and_pads():
    b = parse_live({"leds": ["FF0000", "00FF00"], "n": 2})
    assert len(b) == 444 and b[:12] == bytes([255, 0, 0, 255, 0, 0, 0, 255, 0, 0, 255, 0])
    assert b[12:] == bytes(432)


def test_parse_live_truncates():
    b = parse_live({"leds": ["010203"] * 200})
    assert len(b) == 444 and b[:3] == bytes([1, 2, 3])


def test_parse_live_rejects_garbage():
    assert parse_live({"leds": ["zz"]}) is None and parse_live({}) is None
    assert parse_live(None) is None and parse_live({"leds": "FF"}) is None
    assert parse_live({"leds": ["FF0000"], "n": "x"}) is None


def test_poller_serves_fresh_frames_only_while_active():
    lp = LivePreview(lambda: {"leds": ["0000FF"] * 148}, interval=0.01)
    assert lp.latest() is None
    lp.set_active(True)
    assert wait_for(lambda: lp.latest() is not None)
    lp.set_active(False)
    assert lp.latest() is None
    lp.stop()


def test_stale_frame_is_not_served():
    lp = LivePreview(lambda: {"leds": ["0000FF"] * 148}, interval=0.01, max_age=0.05)
    lp.set_active(True)
    assert wait_for(lambda: lp.latest() is not None)
    lp._fetch = lambda: None
    assert wait_for(lambda: lp.latest() is None)
    lp.stop()


def test_unreachable_wled_returns_none_and_backs_off(caplog):
    caplog.set_level(logging.INFO)
    calls = []
    lp = LivePreview(lambda: calls.append(1) or None, interval=0.01)
    lp.set_active(True)
    time.sleep(0.6)
    lp.stop()
    assert lp.latest() is None and len(calls) <= 3
    assert sum("live preview" in r.getMessage() for r in caplog.records
               if r.levelno == logging.WARNING) == 1


def test_stop_does_not_hang_on_a_slow_fetch():
    lp = LivePreview(lambda: time.sleep(0.3), interval=0.01)
    lp.set_active(True)
    time.sleep(0.05)
    t = time.monotonic()
    lp.stop()
    assert time.monotonic() - t < 2.0


def _poll_for_3s_like_the_runtime(result):
    calls = []
    lp = LivePreview(lambda: calls.append(1) or result)
    t0 = time.monotonic()
    while time.monotonic() - t0 < 3.0:
        lp.set_active(True)          # the runtime's tick re-asserts the state every 40 ms
        time.sleep(0.04)
    lp.stop()
    return len(calls)


def test_reasserting_active_keeps_the_poll_interval():
    n = _poll_for_3s_like_the_runtime({"leds": ["FF0000"] * 148, "n": 1})
    assert 20 <= n <= 36, n          # about 30 at the 0.1 s interval, not one per tick


def test_reasserting_active_keeps_the_failure_backoff():
    assert _poll_for_3s_like_the_runtime(None) <= 8


def test_reactivation_is_picked_up_promptly():
    calls = []
    lp = LivePreview(lambda: calls.append(time.monotonic()) or None, interval=0.01)
    lp.set_active(True)
    assert wait_for(lambda: calls)
    lp.set_active(False)
    time.sleep(0.2)
    n, t = len(calls), time.monotonic()
    lp.set_active(True)
    assert wait_for(lambda: len(calls) > n, timeout=1.0)
    assert calls[n] - t < 0.3
    lp.stop()
