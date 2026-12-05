"""Windows API integration: global hotkeys, named mutex single-instance, a named stop event,
suspend/resume notifications, and HKCU autostart registry entries.

Everything Win32 is imported inside functions, so this module imports on any platform. Each DLL
is a private WinDLL: argtypes set on the shared ctypes.windll objects would leak into pystray.
"""
from dataclasses import dataclass
import logging
import sys
import threading
from typing import Callable, List, Optional

log = logging.getLogger(__name__)

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

VK_L = 0x4C
VK_RIGHT = 0x27

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

PBT_APMSUSPEND = 0x0004
PBT_APMRESUMESUSPEND = 0x0007
PBT_APMRESUMEAUTOMATIC = 0x0012
DEVICE_NOTIFY_CALLBACK = 2

ERROR_ACCESS_DENIED = 5
ERROR_ALREADY_EXISTS = 183
SYNCHRONIZE = 0x00100000
EVENT_MODIFY_STATE = 0x0002
WAIT_OBJECT_0 = 0

ASFW_ANY = -1

ASFW_ANY = -1

LUMINA_MUTEX = "LUMINA_SINGLE_INSTANCE_MUTEX"
LUMINA_STOP_EVENT = "LUMINA_STOP_EVENT"
LUMINA_SHOW_EVENT = "LUMINA_SHOW_EVENT"

_STOP_POLL_MS = 250
_MUTEX_HANDLE = None
_suspend_watches = {}           # keeps each registered callback alive until it is unregistered


def _user32():
    import ctypes
    from ctypes import wintypes

    dll = ctypes.WinDLL("user32", use_last_error=True)
    dll.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    dll.RegisterHotKey.restype = wintypes.BOOL
    dll.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    dll.UnregisterHotKey.restype = wintypes.BOOL
    dll.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                                wintypes.UINT, wintypes.UINT]
    dll.GetMessageW.restype = ctypes.c_int      # -1 on error, so not a BOOL
    dll.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    dll.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    dll.DispatchMessageW.restype = wintypes.LPARAM
    dll.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT,
                                       wintypes.WPARAM, wintypes.LPARAM]
    dll.PostThreadMessageW.restype = wintypes.BOOL
    return dll


def _kernel32():
    import ctypes
    from ctypes import wintypes

    dll = ctypes.WinDLL("kernel32", use_last_error=True)
    dll.GetCurrentThreadId.restype = wintypes.DWORD
    dll.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    dll.CreateMutexW.restype = wintypes.HANDLE
    dll.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    dll.OpenMutexW.restype = wintypes.HANDLE
    dll.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    dll.CreateEventW.restype = wintypes.HANDLE
    dll.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    dll.OpenEventW.restype = wintypes.HANDLE
    dll.SetEvent.argtypes = [wintypes.HANDLE]
    dll.SetEvent.restype = wintypes.BOOL
    dll.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    dll.WaitForSingleObject.restype = wintypes.DWORD
    dll.CloseHandle.argtypes = [wintypes.HANDLE]
    dll.CloseHandle.restype = wintypes.BOOL
    return dll


def _powrprof():
    import ctypes

    return ctypes.WinDLL("powrprof", use_last_error=True)


@dataclass
class Binding:
    mods: int
    vk: int
    action: Optional[Callable[[], None]] = None


DEFAULT_BINDINGS: List[Binding] = [
    Binding(mods=MOD_WIN | MOD_ALT, vk=VK_L),
    Binding(mods=MOD_WIN | MOD_ALT, vk=VK_RIGHT),
]


def register_with_fallback(
    register: Callable[[int, int], bool],
    bindings: List[Binding]
) -> List[Binding]:
    """Attempts to register each binding with the primary modifiers.
    If registration fails and MOD_WIN is present, falls back to replacing
    MOD_WIN with MOD_CONTROL.
    """
    active: List[Binding] = []
    for b in bindings:
        if register(b.mods, b.vk):
            active.append(b)
        elif b.mods & MOD_WIN:
            fallback_mods = (b.mods & ~MOD_WIN) | MOD_CONTROL
            if register(fallback_mods, b.vk):
                active.append(Binding(mods=fallback_mods, vk=b.vk, action=b.action))
    return active


class GlobalHotkeys:
    """on_fail(binding, fallback_tried): nothing could be registered for this binding.
    on_fallback(binding, active): the binding works, but under its fallback combination.
    """

    def __init__(
        self,
        bindings: List[Binding],
        on_fail: Optional[Callable[[Binding, bool], None]] = None,
        register_fn: Optional[Callable[[int, int], bool]] = None,
        on_fallback: Optional[Callable[[Binding, Binding], None]] = None,
    ):
        self.bindings = bindings
        self.on_fail = on_fail
        self.on_fallback = on_fallback
        self.active: List[Binding] = []
        self._binding_map = {}  # (mods, vk) -> action
        self._thread: Optional[threading.Thread] = None
        self._thread_id: Optional[int] = None
        self._running = False
        self._ready = threading.Event()

        if register_fn is not None:
            self._register_and_report(register_fn)

    def _register_and_report(self, register: Callable[[int, int], bool]) -> None:
        """The one registration path, for the hotkey thread and for an injected register_fn."""
        self.active = register_with_fallback(register, self.bindings)
        for b in self.active:
            self._binding_map[(b.mods, b.vk)] = b.action
        by_vk = {b.vk: b for b in self.active}
        for b in self.bindings:
            got = by_vk.get(b.vk)
            if got is None:
                self._report(self.on_fail, b, bool(b.mods & MOD_WIN))
            elif got.mods != b.mods:
                self._report(self.on_fallback, b, got)

    @staticmethod
    def _report(callback, *args) -> None:
        if callback is None:
            return
        try:
            callback(*args)
        except Exception:
            log.exception("hotkey report callback raised")

    def dispatch(self, mods: int, vk: int) -> None:
        action = self._binding_map.get((mods, vk))
        if action:
            try:
                action()
            except Exception:
                log.exception("hotkey action raised")

    def start(self) -> None:
        if sys.platform != "win32" or self._running:
            return
        self._running = True
        self._ready.clear()
        self._thread = threading.Thread(target=self._loop, name="lumina-hotkeys", daemon=True)
        self._thread.start()

    def _loop(self) -> None:
        import ctypes
        from ctypes import wintypes

        registered = []
        try:
            user32 = _user32()
            self._thread_id = _kernel32().GetCurrentThreadId()
            id_to_binding = {}
            next_id = [1]

            def reg(mods, vk):
                hotkey_id = next_id[0]
                next_id[0] += 1
                if user32.RegisterHotKey(None, hotkey_id, mods | MOD_NOREPEAT, vk):
                    id_to_binding[hotkey_id] = (mods, vk)
                    registered.append(hotkey_id)
                    return True
                return False

            self._register_and_report(reg)
            self._ready.set()

            msg = wintypes.MSG()
            while self._running:
                if user32.GetMessageW(ctypes.byref(msg), None, 0, 0) <= 0:  # WM_QUIT or error
                    break
                if msg.message == WM_HOTKEY and msg.wParam in id_to_binding:
                    self.dispatch(*id_to_binding[msg.wParam])
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))

            for hid in registered:
                user32.UnregisterHotKey(None, hid)
        except Exception:
            log.exception("hotkey thread failed")
        finally:
            self._ready.set()

    def stop(self) -> None:
        was_running, self._running = self._running, False
        thread = self._thread
        if not was_running or thread is None:
            return
        self._ready.wait(1.0)       # a WM_QUIT posted before the thread has a queue is lost
        if self._thread_id is not None:
            _user32().PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        if thread is not threading.current_thread():
            thread.join(1.0)


def watch_suspend(
    on_suspend: Callable[[], None],
    on_resume: Callable[[], None],
    on_error: Optional[Callable[[str], None]] = None,
) -> Callable[[], None]:
    """Calls the handlers on suspend and resume, through PowerRegisterSuspendResumeNotification.

    Windows calls back on a thread of its own and holds the suspend until the callback returns,
    so handlers must not block. A wake sends PBT_APMRESUMEAUTOMATIC, and PBT_APMRESUMESUSPEND as
    well when a person woke it: on_resume runs once per suspend. A failed registration is logged
    and passed to on_error. Returns the idempotent function that unregisters.
    """
    if sys.platform != "win32":
        return lambda: None

    def fail(detail: str) -> Callable[[], None]:
        log.error("suspend/resume notification unavailable: %s", detail)
        if on_error is not None:
            try:
                on_error(f"Sleep handling is off: {detail}")
            except Exception:
                log.exception("suspend on_error callback raised")
        return lambda: None

    try:
        import ctypes
        from ctypes import wintypes

        callback_type = ctypes.WINFUNCTYPE(
            wintypes.ULONG, ctypes.c_void_p, wintypes.ULONG, ctypes.c_void_p)

        class SubscribeParameters(ctypes.Structure):    # DEVICE_NOTIFY_SUBSCRIBE_PARAMETERS
            _fields_ = [("Callback", callback_type), ("Context", ctypes.c_void_p)]

        suspended = [False]

        def run(handler, name):
            try:
                handler()
            except Exception:
                log.exception("%s handler failed", name)

        def on_power_event(_context, event, _setting):
            if event == PBT_APMSUSPEND:
                if not suspended[0]:
                    suspended[0] = True
                    run(on_suspend, "suspend")
            elif event in (PBT_APMRESUMEAUTOMATIC, PBT_APMRESUMESUSPEND):
                if suspended[0]:
                    suspended[0] = False
                    run(on_resume, "resume")
            return 0

        params = SubscribeParameters(callback_type(on_power_event), None)
        handle = wintypes.HANDLE()
        powrprof = _powrprof()
        register = powrprof.PowerRegisterSuspendResumeNotification
        register.argtypes = [wintypes.DWORD, ctypes.POINTER(SubscribeParameters),
                             ctypes.POINTER(wintypes.HANDLE)]
        register.restype = wintypes.DWORD
        unregister = powrprof.PowerUnregisterSuspendResumeNotification
        unregister.argtypes = [wintypes.HANDLE]
        unregister.restype = wintypes.DWORD

        rc = register(DEVICE_NOTIFY_CALLBACK, ctypes.byref(params), ctypes.byref(handle))
        if rc != 0:
            return fail(f"PowerRegisterSuspendResumeNotification returned {rc}")
    except Exception as exc:
        return fail(str(exc))

    _suspend_watches[id(params)] = params
    lock = threading.Lock()
    done = [False]

    def cleanup():
        with lock:
            if done[0]:
                return
            done[0] = True
        try:
            rc = unregister(handle)
            if rc != 0:
                log.warning("PowerUnregisterSuspendResumeNotification returned %s", rc)
                return          # still registered: the callback has to stay alive
            _suspend_watches.pop(id(params), None)
        except Exception:
            log.exception("could not unregister the suspend notification")

    return cleanup


def acquire_single_instance(name: str = LUMINA_MUTEX) -> bool:
    """Acquires a named Win32 mutex. Returns True if this is the first instance."""
    global _MUTEX_HANDLE
    if sys.platform != "win32":
        return True

    import ctypes

    kernel32 = _kernel32()
    handle = kernel32.CreateMutexW(None, True, name)
    error = ctypes.get_last_error()
    if error == ERROR_ALREADY_EXISTS or (not handle and error == ERROR_ACCESS_DENIED):
        if handle:
            kernel32.CloseHandle(handle)
        return False
    if not handle:
        log.warning("could not create the single-instance mutex (error %s)", error)
        return True

    _MUTEX_HANDLE = handle
    return True


def instance_running(name: str = LUMINA_MUTEX) -> bool:
    """True while some process holds the named mutex. Never takes it."""
    if sys.platform != "win32":
        return False

    import ctypes

    kernel32 = _kernel32()
    handle = kernel32.OpenMutexW(SYNCHRONIZE, False, name)
    if handle:
        kernel32.CloseHandle(handle)
        return True
    return ctypes.get_last_error() == ERROR_ACCESS_DENIED


def create_stop_event(name: str = LUMINA_STOP_EVENT):
    """Creates the event another process signals to ask this one to exit. None if unavailable."""
    if sys.platform != "win32":
        return None

    import ctypes

    handle = _kernel32().CreateEventW(None, True, False, name)
    if not handle:
        log.warning("could not create the stop event (error %s)", ctypes.get_last_error())
        return None
    return handle


def close_stop_event(handle) -> None:
    if handle and sys.platform == "win32":
        _kernel32().CloseHandle(handle)


def signal_stop_event(name: str = LUMINA_STOP_EVENT) -> bool:
    """Signals the named event. False when no running instance has created it."""
    if sys.platform != "win32":
        return False

    kernel32 = _kernel32()
    handle = kernel32.OpenEventW(EVENT_MODIFY_STATE, False, name)
    if not handle:
        return False
    try:
        return bool(kernel32.SetEvent(handle))
    finally:
        kernel32.CloseHandle(handle)


def watch_stop_event(handle, on_stop: Callable[[], None]) -> Callable[[], None]:
    """Calls on_stop once, on a thread of its own, when the event is signalled.

    Returns the idempotent function that ends the watch.
    """
    if not handle or sys.platform != "win32":
        return lambda: None

    cancelled = threading.Event()
    kernel32 = _kernel32()

    def wait():
        while not cancelled.is_set():
            if kernel32.WaitForSingleObject(handle, _STOP_POLL_MS) == WAIT_OBJECT_0:
                try:
                    on_stop()
                except Exception:
                    log.exception("stop handler failed")
                return

    thread = threading.Thread(target=wait, name="lumina-stop-watch", daemon=True)
    thread.start()

    def cancel():
        cancelled.set()
        if thread is not threading.current_thread():
            thread.join(1.0)

    return cancel


def create_show_event(name: str = LUMINA_SHOW_EVENT):
    """Creates the auto-reset event another process signals to ask this one to show/focus its window."""
    if sys.platform != "win32":
        return None

    import ctypes

    # bManualReset = False (auto-reset), bInitialState = False
    handle = _kernel32().CreateEventW(None, False, False, name)
    if not handle:
        log.warning("could not create the show event (error %s)", ctypes.get_last_error())
        return None
    return handle


def close_show_event(handle) -> None:
    if handle and sys.platform == "win32":
        _kernel32().CloseHandle(handle)


def signal_show_event(name: str = LUMINA_SHOW_EVENT) -> bool:
    """Signals the show event. False when no running instance has created it."""
    if sys.platform != "win32":
        return False

    kernel32 = _kernel32()
    handle = kernel32.OpenEventW(EVENT_MODIFY_STATE, False, name)
    if not handle:
        return False
    try:
        return bool(kernel32.SetEvent(handle))
    finally:
        kernel32.CloseHandle(handle)


def watch_show_event(handle, on_show: Callable[[], None]) -> Callable[[], None]:
    """Calls on_show whenever the show event is signalled.

    Returns the idempotent function that ends the watch.
    """
    if not handle or sys.platform != "win32":
        return lambda: None

    cancelled = threading.Event()
    kernel32 = _kernel32()

    def wait():
        while not cancelled.is_set():
            res = kernel32.WaitForSingleObject(handle, _STOP_POLL_MS)
            if res == WAIT_OBJECT_0:
                try:
                    on_show()
                except Exception:
                    log.exception("show handler failed")

    thread = threading.Thread(target=wait, name="lumina-show-watch", daemon=True)
    thread.start()

    def cancel():
        cancelled.set()
        if thread is not threading.current_thread():
            thread.join(1.0)

    return cancel


def set_autostart(enabled: bool, command: str = "", app_name: str = "LUMINA") -> None:
    """Configures HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run."""
    if sys.platform != "win32":
        return

    import winreg
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE | winreg.KEY_READ)
    try:
        if enabled:
            winreg.SetValueEx(key, app_name, 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, app_name)
            except FileNotFoundError:
                pass
    finally:
        winreg.CloseKey(key)


def get_autostart(app_name: str = "LUMINA") -> bool:
    """Checks whether the application is registered to run at logon."""
    if sys.platform != "win32":
        return False

    import winreg
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_READ)
        try:
            winreg.QueryValueEx(key, app_name)
            return True
        finally:
            winreg.CloseKey(key)
    except FileNotFoundError:
        return False
    except Exception:
        return False
