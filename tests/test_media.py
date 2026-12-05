"""The media poller: one worker thread, one event loop, logged failures, clean stop and restart."""
import asyncio
import logging
import threading
import time
from types import SimpleNamespace

import pytest

import app


class _Db:
    def get_profile(self, title, artist):
        return None


def _wait(cond, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.005)
    return False


@pytest.fixture
def tracker(monkeypatch):
    """A tracker whose worker is the Windows loop with a fake GSMTC; nothing touches winsdk."""
    real_start = app.MPRISTracker.start
    monkeypatch.setattr(app.MPRISTracker, "start", lambda self: None)
    t = app.MPRISTracker(_Db())
    monkeypatch.setattr(app.MPRISTracker, "start", real_start)
    monkeypatch.setattr(app, "_MEDIA_POLL_S", 0.01)
    monkeypatch.setattr(app, "_MEDIA_IDLE_S", 0.01)
    monkeypatch.setattr(app, "_MEDIA_BACKOFF_MAX_S", 0.05)
    t.loops, t.threads, t.managers, t.polls = [], set(), [], 0

    async def manager():
        t.managers.append(1)
        return object()

    async def poll(mgr):
        t.polls += 1
        t.loops.append(asyncio.get_running_loop())
        t.threads.add(threading.get_ident())
        return True

    monkeypatch.setattr(t, "_poll_worker", t._win_loop)
    monkeypatch.setattr(t, "_win_manager", manager)
    monkeypatch.setattr(t, "_win_poll", poll)
    yield t
    t.stop()


def test_repeated_polls_share_one_thread_one_loop_and_one_manager(tracker):
    tracker.start()
    assert _wait(lambda: tracker.polls >= 8)
    assert len({id(lp) for lp in tracker.loops}) == 1
    assert len(tracker.threads) == 1 and len(tracker.managers) == 1
    tracker.stop()
    assert tracker.loops[0].is_closed()


def test_failures_are_logged_once_per_episode_then_recover(tracker, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger="lumina.media")
    state = {"fail": True, "n": 0}

    async def poll(mgr):
        state["n"] += 1
        if state["fail"]:
            raise RuntimeError("session gone")
        return True

    monkeypatch.setattr(tracker, "_win_poll", poll)
    tracker.start()
    assert _wait(lambda: state["n"] >= 6)
    state["fail"] = False
    assert _wait(lambda: any("recovered" in r.message for r in caplog.records))
    failures = [r for r in caplog.records if "media poll failed" in r.message]
    assert len(failures) == 1 and "session gone" in failures[0].message
    assert len(tracker.managers) > 1                   # the manager was re-requested after errors


def test_a_missing_sdk_stops_the_poller_instead_of_spinning(tracker, monkeypatch, caplog):
    async def manager():
        raise ImportError("No module named winsdk")

    monkeypatch.setattr(tracker, "_win_manager", manager)
    tracker.start()
    assert _wait(lambda: not tracker.thread.is_alive())
    assert any("poller stopped" in r.message for r in caplog.records)


def test_stop_is_prompt_even_between_slow_polls(tracker, monkeypatch):
    monkeypatch.setattr(app, "_MEDIA_POLL_S", 30.0)
    tracker.start()
    assert _wait(lambda: tracker.polls >= 1)
    t0 = time.monotonic()
    tracker.stop()
    assert time.monotonic() - t0 < 1.0 and not tracker.thread.is_alive()


def test_idle_polling_uses_the_idle_interval(tracker, monkeypatch):
    monkeypatch.setattr(app, "_MEDIA_POLL_S", 30.0)
    n = []

    async def poll(mgr):
        n.append(1)
        return False

    monkeypatch.setattr(tracker, "_win_poll", poll)
    tracker.start()
    assert _wait(lambda: len(n) >= 5)                  # idle interval (0.01 s), not the 30 s one


def test_start_is_idempotent_and_restart_leaks_nothing(tracker):
    before = threading.active_count()
    tracker.start()
    first = tracker.thread
    tracker.start()
    assert tracker.thread is first
    loops = []
    for _ in range(10):
        tracker.stop()
        assert not first.is_alive()
        tracker.start()
        first = tracker.thread
        assert _wait(lambda: tracker.polls >= 1)
        loops.append(tracker.loops[-1])
    tracker.stop()
    assert all(lp.is_closed() for lp in tracker.loops)
    assert threading.active_count() <= before
    assert tracker.running is False


def test_win_apply_publishes_metadata_for_a_session(tracker):
    info = SimpleNamespace(title="Song", artist="Band", album_title="LP")
    playback = SimpleNamespace(playback_status=4)
    tracker._win_apply((info, playback, "Band - Song", None, None))
    md = tracker.get_metadata()
    assert md["title"] == "Song" and md["artist"] == "Band" and md["is_playing"] is True


# -- Linux (busctl) loop: same lifecycle and failure logging ------------------------------
def test_linux_loop_logs_failures_once_and_stops_promptly(tracker, monkeypatch, caplog):
    calls = []

    def boom(*a, **k):
        calls.append(1)
        raise FileNotFoundError("busctl")

    monkeypatch.setattr(app.subprocess, "run", boom)
    monkeypatch.setattr(tracker, "_poll_worker", tracker._linux_loop)
    caplog.set_level(logging.WARNING, logger="lumina.media")
    tracker.start()
    assert _wait(lambda: len(calls) >= 1)
    t0 = time.monotonic()
    tracker.stop()
    assert time.monotonic() - t0 < 1.0 and not tracker.thread.is_alive()
    assert len([r for r in caplog.records if "media poll failed" in r.message]) == 1


def test_linux_loop_with_no_players_idles_without_error(tracker, monkeypatch, caplog):
    monkeypatch.setattr(app.subprocess, "run",
                        lambda *a, **k: SimpleNamespace(stdout="NAME\n", returncode=0))
    monkeypatch.setattr(tracker, "_poll_worker", tracker._linux_loop)
    caplog.set_level(logging.WARNING, logger="lumina.media")
    tracker.start()
    assert _wait(lambda: tracker.cached_metadata["playback_status"] == "Stopped")
    tracker.stop()
    assert not caplog.records
