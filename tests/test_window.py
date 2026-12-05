"""Tests for engine.window (DesktopWindowManager and WebView2 lifecycle)."""
import sys

import pytest

from engine.window import DesktopWindowManager, is_webview_available


def test_is_webview_available():
    available = is_webview_available()
    if sys.platform == "win32":
        assert available is True
    else:
        assert available is False


def test_window_manager_defaults():
    mgr = DesktopWindowManager()
    assert mgr.title == "LUMINA"
    assert mgr.width == 1280
    assert mgr.height == 820
    assert mgr.min_size == (720, 560)
    assert mgr.background_color == "#141415"
    assert mgr.icon_path is not None
    assert mgr.window is None
    assert mgr.is_visible is False


def test_window_manager_safe_noops_when_no_window():
    mgr = DesktopWindowManager()
    # None of these should raise even if window was not created
    mgr.show()
    mgr.hide()
    mgr.destroy()
    assert mgr.is_visible is False
    assert mgr.window is None


def test_window_manager_close_hides_to_tray(monkeypatch):
    mgr = DesktopWindowManager()

    class FakeEvent:
        def __init__(self):
            self.handlers = []

        def __iadd__(self, handler):
            self.handlers.append(handler)
            return self

    class FakeEvents:
        def __init__(self):
            self.closing = FakeEvent()
            self.shown = FakeEvent()
            self.minimized = FakeEvent()
            self.loaded = FakeEvent()

    class FakeWindow:
        def __init__(self):
            self.events = FakeEvents()
            self.shown = False
            self.hidden = False
            self.destroyed = False

        def show(self):
            self.shown = True
            self.hidden = False

        def hide(self):
            self.hidden = True
            self.shown = False

        def restore(self):
            pass

        focus = True

        def destroy(self):
            self.destroyed = True

    fake_win = FakeWindow()
    monkeypatch.setattr("webview.create_window", lambda **kw: fake_win)

    win = mgr.create_window("http://localhost:8080", hidden=False)
    assert win is fake_win
    assert mgr.is_visible is True
    assert len(fake_win.events.closing.handlers) == 1

    # Simulate user clicking X on the window
    on_closing = fake_win.events.closing.handlers[0]
    result = on_closing()
    # X hides to the tray: the close is cancelled so the lights keep running
    assert result is False
    assert fake_win.hidden is True
    assert mgr.is_visible is False

    # Simulate exit / shutdown
    mgr.destroy()
    assert fake_win.destroyed is True
    assert mgr.window is None
    assert mgr.is_visible is False


# -- Phase 4: readiness, recovery, stale processes, hidden windows --------------------------
import threading
import time

import engine.window as W


class _Ev:
    def __init__(self):
        self.handlers = []

    def __iadd__(self, h):
        self.handlers.append(h)
        return self


class _Win:
    def __init__(self, proto="http:", ready_after_load=False):
        self.events = type("E", (), {k: _Ev() for k in ("closing", "shown", "minimized", "maximized", "restored", "loaded")})()
        self.proto, self.js, self.loads = proto, [], []
        self.bad_until_load = False

    def evaluate_js(self, code):
        self.js.append(code)
        return self.proto

    def load_url(self, url):
        self.loads.append(url)
        if self.bad_until_load:
            self.proto = "http:"

    def hide(self): pass
    def show(self): pass
    def restore(self): pass
    def destroy(self): pass


@pytest.fixture
def fast(monkeypatch, tmp_path):
    monkeypatch.setattr(W, "INIT_TIMEOUT_S", 0.2)
    monkeypatch.setattr(W, "RECOVERY_BACKOFF_S", 0.01)
    monkeypatch.setattr(W, "PROBE_STEP_S", 0.01)

    def build(win, server_ok=True):
        monkeypatch.setattr("webview.create_window", lambda **kw: win)
        monkeypatch.setattr(W, "wait_for_server", lambda url, **kw: server_ok)
        mgr = DesktopWindowManager()
        mgr.create_window("http://localhost:8080")
        mgr._storage_path = str(tmp_path)
        mgr.failures = []
        mgr.on_failure = mgr.failures.append
        return mgr

    return build


def _loaded(win):
    win.events.loaded.handlers[0]()


def test_wait_for_server_succeeds_after_a_delayed_start():
    t0 = time.monotonic()
    answers = iter([OSError("refused"), OSError("refused"), False, True])

    def fetch(url):
        a = next(answers)
        if isinstance(a, Exception):
            raise a
        return a

    assert W.wait_for_server("http://x", timeout=5, interval=0.02, fetch=fetch) is True
    assert time.monotonic() - t0 < 2


def test_wait_for_server_gives_up_and_never_waits_forever():
    t0 = time.monotonic()
    assert W.wait_for_server("http://x", timeout=0.2, interval=0.02,
                             fetch=lambda u: (_ for _ in ()).throw(ConnectionResetError("empty"))) is False
    assert 0.15 < time.monotonic() - t0 < 1.5


def test_watchdog_healthy_page_needs_no_recovery(fast):
    win = _Win()
    mgr = fast(win)
    _loaded(win)
    mgr._watchdog_run()
    assert win.loads == [] and mgr.failures == []


def test_watchdog_reloads_an_error_page_and_recovers(fast):
    win = _Win(proto="chrome-error:")
    win.bad_until_load = True
    mgr = fast(win)
    _loaded(win)
    mgr._watchdog_run()
    assert win.loads == ["http://localhost:8080"] and mgr.failures == []


def test_watchdog_retries_are_bounded_then_marks_profile_and_reports(fast, tmp_path):
    win = _Win()                         # CoreWebView2 never finishes initializing
    mgr = fast(win)
    mgr._watchdog_run()
    assert len(win.loads) == W.MAX_RECOVERIES
    assert len(mgr.failures) == 1
    assert (tmp_path / "webview-reset").exists()


def test_watchdog_does_not_reload_while_the_server_is_down(fast):
    win = _Win()
    mgr = fast(win, server_ok=False)
    mgr._watchdog_run()
    assert win.loads == [] and len(mgr.failures) == 1


def test_watchdog_stops_when_the_app_quits(fast):
    win = _Win()
    mgr = fast(win)
    t = threading.Thread(target=mgr._watchdog_run)
    t.start()
    time.sleep(0.05)
    mgr.destroy()
    t.join(2)
    assert not t.is_alive() and mgr.failures == [] and win.loads == []


def test_repeated_launch_quit_cycles_leave_no_threads_or_reloads(fast):
    before = threading.active_count()
    for _ in range(25):
        win = _Win()
        mgr = fast(win)
        _loaded(win)
        t = threading.Thread(target=mgr._watchdog_run)
        t.start()
        mgr.destroy()
        t.join(2)
        assert not t.is_alive() and win.loads == []
    assert threading.active_count() <= before + 1


def test_profile_reset_moves_it_aside_and_keeps_settings(tmp_path):
    (tmp_path / "EBWebView").mkdir()
    (tmp_path / "EBWebView" / "cookie").write_text("x")
    (tmp_path / "EBWebView.broken").mkdir()
    (tmp_path / "EBWebView.broken" / "old").write_text("old")
    (tmp_path / "settings.json").write_text("{}")
    (tmp_path / "webview-reset").write_text("1")
    mgr = DesktopWindowManager()
    mgr._storage_path = str(tmp_path)
    mgr._reset_profile_if_marked()
    assert not (tmp_path / "EBWebView").exists() and not (tmp_path / "webview-reset").exists()
    assert (tmp_path / "EBWebView.broken" / "cookie").exists()
    assert not (tmp_path / "EBWebView.broken" / "old").exists()
    assert (tmp_path / "settings.json").read_text() == "{}"
    mgr._reset_profile_if_marked()                     # no marker: nothing happens
    assert (tmp_path / "EBWebView.broken").exists()


def test_hide_and_minimize_tell_a_ready_page_it_is_hidden(fast):
    win = _Win()
    mgr = fast(win)
    mgr.hide()                                        # not ready yet: deferred, no JS
    assert win.js == []
    _loaded(win)
    win.js.clear()
    mgr._hide_now()
    win.events.minimized.handlers[0]()
    mgr.show()
    deadline = time.monotonic() + 2
    while len(win.js) < 3 and time.monotonic() < deadline:
        time.sleep(0.01)
    assert sorted(j.endswith("(true)") for j in win.js) == [False, True, True]


def _settle(win, n):
    deadline = time.monotonic() + 2
    while len(win.js) < n and time.monotonic() < deadline:
        time.sleep(0.01)
    time.sleep(0.05)        # room for a stray extra call
    return [j.endswith("(true)") for j in win.js]


@pytest.mark.parametrize("event", ["maximized", "restored"])
def test_restoring_a_minimized_window_unhides_the_page(fast, event):
    win = _Win()
    fast(win)
    _loaded(win)
    win.js.clear()
    win.events.minimized.handlers[0]()
    assert _settle(win, 1) == [True]
    getattr(win.events, event).handlers[0]()
    assert _settle(win, 2) == [True, False]


def test_window_visible_events_do_not_resend_when_page_is_already_visible(fast):
    win = _Win()
    fast(win)
    _loaded(win)
    win.js.clear()
    win.events.maximized.handlers[0]()              # a resize while visible
    win.events.restored.handlers[0]()
    assert _settle(win, 1) == []
    win.events.minimized.handlers[0]()
    win.events.maximized.handlers[0]()
    win.events.maximized.handlers[0]()              # second one is a duplicate
    assert _settle(win, 2) == [True, False]


ME, STORE = r"C:\Users\x\AppData\Local\LUMINA", None


def _procs(*rows):
    return lambda: list(rows)


def test_stale_cleanup_kills_only_orphans_on_our_profile():
    killed = []
    rows = [(1, 0, "explorer.exe"),
            (10, 99, "msedgewebview2.exe"),      # orphan of ours
            (11, 99, "msedgewebview2.exe"),      # orphan of another app
            (12, 99, "msedgewebview2.exe"),      # orphan but a child process type
            (13, 1, "msedgewebview2.exe")]       # parent alive
    cmds = {10: f'x --user-data-dir="{ME}\\EBWebView"', 11: r'x --user-data-dir="C:\Teams"',
            12: f'x --type=renderer --user-data-dir="{ME}\\EBWebView"'}
    n = W.cleanup_stale_webview(ME, list_fn=_procs(*rows), cmd_fn=lambda pids: {p: cmds[p] for p in pids},
                                kill_fn=killed.append)
    assert n == 1 and killed == [10]


def test_stale_cleanup_skips_the_slow_command_line_lookup_when_clean():
    called = []
    n = W.cleanup_stale_webview(ME, list_fn=_procs((1, 0, "a.exe"), (2, 1, "msedgewebview2.exe")),
                                cmd_fn=lambda p: called.append(p) or {}, kill_fn=called.append)
    assert n == 0 and called == []
    assert W.cleanup_stale_webview(None) == 0


def test_stale_cleanup_survives_lookup_failure():
    def boom():
        raise OSError("snapshot failed")
    assert W.cleanup_stale_webview(ME, list_fn=boom) == 0


def test_reaper_waits_for_a_clean_exit_then_kills_stragglers():
    killed = []
    assert W.reap_own_webview(grace=0.1, list_fn=_procs((5, 1, "a.exe")), kill_fn=killed.append, pid=1) == 0
    seq = iter([[(7, 1, "msedgewebview2.exe")], []])
    assert W.reap_own_webview(grace=1, list_fn=lambda: next(seq), kill_fn=killed.append, pid=1) == 0
    assert killed == []
    t0 = time.monotonic()
    n = W.reap_own_webview(grace=0.2, list_fn=_procs((8, 1, "msedgewebview2.exe"), (9, 2, "msedgewebview2.exe")),
                           kill_fn=killed.append, pid=1)
    assert n == 1 and killed == [8] and time.monotonic() - t0 < 1.5


def test_localhost_answers_on_ipv6_too_so_loads_do_not_wait_for_a_refused_connection():
    import asyncio
    import socket

    from aiohttp import web

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    async def go():
        app = web.Application()
        app.router.add_get("/", lambda r: web.Response(text="ok"))
        runner = web.AppRunner(app)
        await runner.setup()
        await web.TCPSite(runner, "127.0.0.1", port).start()
        try:
            await web.TCPSite(runner, "::1", port).start()
        except OSError:
            pytest.skip("no IPv6 loopback")
        loop = asyncio.get_running_loop()
        t0 = time.monotonic()
        # the same name the window loads; default fetch rewrites it, so call urllib directly
        import urllib.request
        body = await loop.run_in_executor(
            None, lambda: urllib.request.build_opener(urllib.request.ProxyHandler({}))
            .open(f"http://localhost:{port}/", timeout=5).read())
        took = time.monotonic() - t0
        await runner.cleanup()
        return body, took

    body, took = asyncio.run(go())
    assert body == b"ok" and took < 1.0
