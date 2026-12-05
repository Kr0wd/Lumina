import ast
import gc
import logging
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace
import uuid

import pytest

from engine import winapi
from engine.winapi import (
    DEFAULT_BINDINGS,
    MOD_ALT,
    MOD_CONTROL,
    MOD_WIN,
    VK_L,
    VK_RIGHT,
    Binding,
    GlobalHotkeys,
    acquire_single_instance,
    get_autostart,
    register_with_fallback,
    set_autostart,
    watch_suspend,
)

win32_only = pytest.mark.skipif(sys.platform != "win32", reason="Win32-specific test")

PBT_APMSUSPEND = 4
PBT_APMRESUMESUSPEND = 7
PBT_APMRESUMEAUTOMATIC = 0x12


def test_constants():
    assert MOD_ALT == 1
    assert MOD_CONTROL == 2
    assert MOD_WIN == 8
    assert VK_L == 0x4C
    assert VK_RIGHT == 0x27


def test_default_bindings_defined():
    assert len(DEFAULT_BINDINGS) == 2
    # Win+Alt+L
    assert DEFAULT_BINDINGS[0].mods == (MOD_WIN | MOD_ALT)
    assert DEFAULT_BINDINGS[0].vk == VK_L
    # Win+Alt+Right
    assert DEFAULT_BINDINGS[1].mods == (MOD_WIN | MOD_ALT)
    assert DEFAULT_BINDINGS[1].vk == VK_RIGHT


def test_win32_imports_are_guarded():
    tree = ast.parse(Path(winapi.__file__).read_text(encoding="utf-8"))
    top_level = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
    names = {a.name for n in top_level for a in n.names}
    assert not names & {"WINFUNCTYPE", "WinDLL", "windll", "winreg", "c_void_p", "c_ulong"}


# -- hotkeys ------------------------------------------------------------------


def test_hotkey_fallback_when_taken():
    def register(mod, vk):
        return not bool(mod & MOD_WIN)

    active = register_with_fallback(register, DEFAULT_BINDINGS)
    assert len(active) == len(DEFAULT_BINDINGS)
    assert all(b.mods & MOD_CONTROL and not (b.mods & MOD_WIN) for b in active)
    assert active[0].vk == VK_L
    assert active[1].vk == VK_RIGHT


def test_hotkey_primary_succeeds_when_not_taken():
    registered = []

    def register(mod, vk):
        registered.append((mod, vk))
        return True

    active = register_with_fallback(register, DEFAULT_BINDINGS)
    assert len(active) == len(DEFAULT_BINDINGS)
    assert all(b.mods & MOD_WIN for b in active)
    assert len(registered) == 2


def test_hotkey_failure_reports_and_continues():
    calls = []

    def on_fail(binding, fallback_tried):
        calls.append((binding, fallback_tried))

    # All registrations fail
    hotkeys = GlobalHotkeys(DEFAULT_BINDINGS, on_fail=on_fail, register_fn=lambda m, v: False)
    assert hotkeys.active == []
    assert len(calls) == 2


def test_successful_fallback_reports_a_notice_not_a_failure():
    failed, fell_back = [], []
    hotkeys = GlobalHotkeys(
        DEFAULT_BINDINGS,
        on_fail=lambda b, tried: failed.append(b),
        on_fallback=lambda original, active: fell_back.append((original, active)),
        register_fn=lambda m, v: not m & MOD_WIN,
    )
    assert failed == []
    assert [(o.mods, a.mods) for o, a in fell_back] == [
        (MOD_WIN | MOD_ALT, MOD_CONTROL | MOD_ALT)] * 2
    assert [a.vk for _, a in fell_back] == [VK_L, VK_RIGHT]
    assert len(hotkeys.active) == 2


def test_no_notice_when_the_primary_hotkey_registers():
    failed, fell_back = [], []
    GlobalHotkeys(DEFAULT_BINDINGS, on_fail=lambda *a: failed.append(a),
                  on_fallback=lambda *a: fell_back.append(a), register_fn=lambda m, v: True)
    assert failed == [] and fell_back == []


def test_raising_report_callbacks_do_not_escape(caplog):
    def boom(*a):
        raise RuntimeError("notice failed")

    with caplog.at_level(logging.ERROR):
        GlobalHotkeys(DEFAULT_BINDINGS, on_fail=boom, register_fn=lambda m, v: False)
        hotkeys = GlobalHotkeys(DEFAULT_BINDINGS, on_fallback=boom,
                                register_fn=lambda m, v: not m & MOD_WIN)
    assert len(hotkeys.active) == 2
    assert "notice failed" in caplog.text


def test_hotkey_lifecycle_mocked():
    actions = []
    b = Binding(mods=MOD_CONTROL | MOD_ALT, vk=VK_L, action=lambda: actions.append("hit"))
    hotkeys = GlobalHotkeys([b], on_fail=lambda *a: None, register_fn=lambda m, v: True)
    assert len(hotkeys.active) == 1
    hotkeys.dispatch(b.mods, b.vk)
    assert actions == ["hit"]
    hotkeys.stop()


class FakeUser32:
    """Stands in for user32 on the real hotkey thread: no hotkey is ever registered."""

    def __init__(self, allow):
        self.allow = allow
        self.registered = []
        self.unregistered = []
        self.quit = threading.Event()
        self.posted = []
        self.RegisterHotKey = self._register
        self.UnregisterHotKey = self._unregister
        self.GetMessageW = self._get_message
        self.TranslateMessage = lambda m: 0
        self.DispatchMessageW = lambda m: 0
        self.PostThreadMessageW = self._post

    def _register(self, hwnd, hotkey_id, mods, vk):
        self.registered.append((hotkey_id, mods, vk))
        return 1 if self.allow(mods & ~winapi.MOD_NOREPEAT, vk) else 0

    def _unregister(self, hwnd, hotkey_id):
        self.unregistered.append(hotkey_id)
        return 1

    def _get_message(self, msg, hwnd, lo, hi):
        self.quit.wait(5.0)
        return 0

    def _post(self, thread_id, message, wparam, lparam):
        self.posted.append((thread_id, message))
        self.quit.set()
        return 1


@win32_only
def test_real_hotkey_thread_reports_fallback_and_survives_a_raising_callback(monkeypatch):
    fake = FakeUser32(lambda mods, vk: not mods & MOD_WIN)
    monkeypatch.setattr(winapi, "_user32", lambda: fake)
    notices = []

    def on_fallback(original, active):
        notices.append((original.mods, active.mods))
        raise RuntimeError("tray not ready")

    hotkeys = GlobalHotkeys(DEFAULT_BINDINGS, on_fallback=on_fallback)
    hotkeys.start()
    deadline = time.monotonic() + 2.0
    while len(notices) < 2 and time.monotonic() < deadline:
        time.sleep(0.005)
    assert len(notices) == 2
    thread = hotkeys._thread
    assert thread.is_alive()                        # the raising callback did not end it
    assert all(not b.mods & MOD_WIN for b in hotkeys.active)
    hotkeys.stop()
    assert not thread.is_alive()
    assert fake.posted and fake.posted[0][1] == winapi.WM_QUIT
    assert sorted(fake.unregistered) == sorted(
        hid for hid, mods, vk in fake.registered if not mods & MOD_WIN)


@win32_only
def test_hotkey_stop_is_idempotent(monkeypatch):
    fake = FakeUser32(lambda mods, vk: True)
    monkeypatch.setattr(winapi, "_user32", lambda: fake)
    hotkeys = GlobalHotkeys(DEFAULT_BINDINGS)
    hotkeys.start()
    hotkeys.stop()
    hotkeys.stop()
    assert len(fake.posted) == 1


# -- suspend and resume -------------------------------------------------------


class FakePowrprof:
    """Records what watch_suspend registers; the callback in it is the real ctypes thunk."""

    def __init__(self, rc=0):
        self.rc = rc
        self.flags = None
        self.params = None
        self.unregistered = []
        # Plain functions: like ctypes functions, these accept argtypes and restype.
        self.PowerRegisterSuspendResumeNotification = lambda *a: self._register(*a)
        self.PowerUnregisterSuspendResumeNotification = lambda *a: self._unregister(*a)

    def _register(self, flags, recipient, handle_out):
        self.flags = flags
        self.params = recipient._obj
        if self.rc == 0:
            handle_out._obj.value = 0xBEEF
        return self.rc

    def _unregister(self, handle):
        self.unregistered.append(handle)
        return 0

    def fire(self, code):
        return self.params.Callback(None, code, None)


@pytest.fixture
def suspend_events(monkeypatch):
    fake = FakePowrprof()
    monkeypatch.setattr(winapi, "_powrprof", lambda: fake)
    events = []
    cleanup = watch_suspend(lambda: events.append("suspend"), lambda: events.append("resume"))
    yield fake, events, cleanup
    cleanup()


@win32_only
def test_suspend_registers_a_device_notify_callback(suspend_events):
    fake, _, _ = suspend_events
    assert fake.flags == 2                          # DEVICE_NOTIFY_CALLBACK
    assert fake.params.Callback is not None


@win32_only
def test_callback_routes_pbt_codes_and_returns_success(suspend_events):
    fake, events, _ = suspend_events
    assert fake.fire(PBT_APMSUSPEND) == 0
    assert events == ["suspend"]
    assert fake.fire(PBT_APMRESUMESUSPEND) == 0
    assert events == ["suspend", "resume"]


@win32_only
def test_resume_firing_twice_resumes_once_and_next_cycle_works(suspend_events):
    fake, events, _ = suspend_events
    fake.fire(PBT_APMSUSPEND)
    fake.fire(PBT_APMRESUMEAUTOMATIC)
    fake.fire(PBT_APMRESUMESUSPEND)
    assert events == ["suspend", "resume"]
    fake.fire(PBT_APMSUSPEND)
    fake.fire(PBT_APMRESUMESUSPEND)
    fake.fire(PBT_APMRESUMEAUTOMATIC)
    assert events == ["suspend", "resume", "suspend", "resume"]


@win32_only
def test_unrelated_power_events_are_ignored(suspend_events):
    fake, events, _ = suspend_events
    assert fake.fire(0x8013) == 0                   # PBT_POWERSETTINGCHANGE
    assert fake.fire(PBT_APMRESUMEAUTOMATIC) == 0   # resume with no suspend seen
    assert events == []


@win32_only
def test_raising_handler_does_not_escape_the_callback(monkeypatch, caplog):
    fake = FakePowrprof()
    monkeypatch.setattr(winapi, "_powrprof", lambda: fake)

    def boom():
        raise RuntimeError("handler failed")

    cleanup = watch_suspend(boom, boom)
    with caplog.at_level(logging.ERROR):
        assert fake.fire(PBT_APMSUSPEND) == 0
    assert "handler failed" in caplog.text
    cleanup()


@win32_only
def test_cleanup_unregisters_once_and_callback_survives_gc(monkeypatch):
    fake = FakePowrprof()
    monkeypatch.setattr(winapi, "_powrprof", lambda: fake)
    events = []
    cleanup = watch_suspend(lambda: events.append("s"), lambda: None)
    gc.collect()
    fake.fire(PBT_APMSUSPEND)
    assert events == ["s"]
    cleanup()
    cleanup()
    assert len(fake.unregistered) == 1
    assert getattr(fake.unregistered[0], "value", fake.unregistered[0]) == 0xBEEF


@win32_only
def test_registration_failure_is_reported_not_silent(monkeypatch, caplog):
    monkeypatch.setattr(winapi, "_powrprof", lambda: FakePowrprof(rc=5))
    errors = []
    with caplog.at_level(logging.ERROR):
        cleanup = watch_suspend(lambda: None, lambda: None, on_error=errors.append)
    assert len(errors) == 1 and "5" in errors[0]
    assert "suspend" in caplog.text.lower()
    cleanup()


@win32_only
def test_missing_powrprof_is_reported_not_raised(monkeypatch):
    def missing():
        raise OSError("powrprof not found")

    monkeypatch.setattr(winapi, "_powrprof", missing)
    errors = []
    cleanup = watch_suspend(lambda: None, lambda: None, on_error=errors.append)
    assert len(errors) == 1 and "powrprof not found" in errors[0]
    cleanup()


@win32_only
def test_real_registration_and_unregistration_succeed():
    # Only checks the ctypes signatures against the OS. Nothing sleeps, so nothing fires.
    errors = []
    cleanup = watch_suspend(lambda: None, lambda: None, on_error=errors.append)
    assert errors == []
    cleanup()


# -- single instance and graceful stop ----------------------------------------


@win32_only
def test_win32_single_instance():
    name = f"LuminaTestMutex_{uuid.uuid4().hex}"
    assert winapi.instance_running(name) is False
    assert acquire_single_instance(name) is True
    assert acquire_single_instance(name) is False
    assert winapi.instance_running(name) is True


@win32_only
def test_stop_event_round_trip_uses_only_a_private_name():
    name = f"LuminaTestStop_{uuid.uuid4().hex}"
    assert winapi.signal_stop_event(name) is False  # nobody listening yet
    handle = winapi.create_stop_event(name)
    assert handle
    fired = threading.Event()
    cancel = winapi.watch_stop_event(handle, fired.set)
    assert not fired.wait(0.1)
    assert winapi.signal_stop_event(name) is True
    assert fired.wait(2.0)
    cancel()
    winapi.close_stop_event(handle)


@win32_only
def test_stop_watcher_cancels_without_firing():
    handle = winapi.create_stop_event(f"LuminaTestStop_{uuid.uuid4().hex}")
    fired = threading.Event()
    cancel = winapi.watch_stop_event(handle, fired.set)
    cancel()
    cancel()
    assert not fired.is_set()
    winapi.close_stop_event(handle)


@win32_only
def test_show_event_signals_and_watches():
    name = f"LuminaTestShow_{uuid.uuid4().hex}"
    handle = winapi.create_show_event(name)
    assert handle is not None
    fired = []
    cancel = winapi.watch_show_event(handle, lambda: fired.append(True))
    assert winapi.signal_show_event(name) is True
    deadline = time.monotonic() + 1.0
    while not fired and time.monotonic() < deadline:
        time.sleep(0.01)
    assert len(fired) >= 1
    cancel()
    winapi.close_show_event(handle)


# -- autostart (a fake winreg: the real HKCU Run key is never touched) ---------


class FakeWinreg(SimpleNamespace):
    def __init__(self):
        values = {}
        opened = []

        def open_key(root, path, reserved=0, access=0):
            opened.append((root, path))
            return values

        def query(key, name):
            if name not in key:
                raise FileNotFoundError(name)
            return key[name], 1

        def delete(key, name):
            if name not in key:
                raise FileNotFoundError(name)
            del key[name]

        super().__init__(
            HKEY_CURRENT_USER="HKCU", KEY_SET_VALUE=2, KEY_READ=1, REG_SZ=1,
            OpenKey=open_key, CloseKey=lambda key: None, QueryValueEx=query, DeleteValue=delete,
            SetValueEx=lambda key, name, res, kind, value: key.__setitem__(name, value),
            values=values, opened=opened,
        )


@win32_only
def test_win32_autostart_registry(monkeypatch):
    fake = FakeWinreg()
    monkeypatch.setitem(sys.modules, "winreg", fake)
    cmd = r'"C:\Program Files\LUMINA\LUMINA.exe"'
    assert get_autostart("LuminaTestEntry") is False
    set_autostart(True, cmd, app_name="LuminaTestEntry")
    assert fake.values["LuminaTestEntry"] == cmd
    assert get_autostart("LuminaTestEntry") is True
    set_autostart(False, app_name="LuminaTestEntry")
    set_autostart(False, app_name="LuminaTestEntry")    # already gone: no error
    assert get_autostart("LuminaTestEntry") is False
    assert all(p == ("HKCU", r"Software\Microsoft\Windows\CurrentVersion\Run")
               for p in fake.opened)
