"""Desktop window manager using Edge WebView2 (pywebview).

Provides an in-process native desktop window for LUMINA's Web Station UI.
Closing it (X) hides it to the tray; only the tray's Quit exits the app.
"""
import ctypes
import logging
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import urllib.request
from typing import Any, Callable, Optional

log = logging.getLogger("lumina.window")

try:
    import webview
    WEBVIEW_AVAILABLE = True
except ImportError:
    webview = None  # type: ignore
    WEBVIEW_AVAILABLE = False


INIT_TIMEOUT_S = 20.0        # CoreWebView2 init plus first page: median 4 s, worst seen 35 s
MAX_RECOVERIES = 2           # reloads before the window is declared broken; never unbounded
RECOVERY_BACKOFF_S = 3.0
PROBE_STEP_S = 0.5
_WEBVIEW_EXE = "msedgewebview2.exe"
_RESET_MARKER = "webview-reset"
_NO_WINDOW = 0x08000000      # CREATE_NO_WINDOW


# --- server readiness -----------------------------------------------------------------
def _fetch_index(url: str) -> bool:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    # "localhost" tries IPv6 first and a refused ::1 costs ~2 s on Windows: probe IPv4 directly.
    url = url.replace("//localhost", "//127.0.0.1", 1)
    with opener.open(url, timeout=2.0) as resp:
        return resp.status == 200 and len(resp.read(64)) > 0


def wait_for_server(url: str, timeout: float = 10.0, interval: float = 0.25,
                    fetch: Callable[[str], bool] = _fetch_index) -> bool:
    """True once GET url answers 200 with a body: a bound port is not yet a serving one."""
    started = time.monotonic()
    deadline = started + timeout
    last = None
    while True:
        try:
            if fetch(url):
                log.info("Web server ready after %.2fs", time.monotonic() - started)
                return True
            last = "empty or non-200 response"
        except Exception as exc:
            last = repr(exc)
        if time.monotonic() >= deadline:
            log.error("Web server not ready after %.1fs: %s", timeout, last)
            return False
        time.sleep(interval)


# --- stale WebView2 processes ---------------------------------------------------------
def _list_processes() -> list:
    """[(pid, parent pid, exe name)] via a Toolhelp snapshot (no extra dependency)."""
    from ctypes import wintypes

    class ENTRY(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG),
                    ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]

    k32 = ctypes.windll.kernel32
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)       # TH32CS_SNAPPROCESS
    out = []
    try:
        entry = ENTRY()
        entry.dwSize = ctypes.sizeof(ENTRY)
        ok = k32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            out.append((entry.th32ProcessID, entry.th32ParentProcessID, entry.szExeFile.lower()))
            ok = k32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        k32.CloseHandle(snap)
    return out


def _command_lines(pids) -> dict:
    """{pid: command line} for a few pids, or {} if it cannot be read."""
    if not pids:
        return {}
    query = " -or ".join(f"$_.ProcessId -eq {int(p)}" for p in pids)
    script = ("Get-CimInstance Win32_Process | Where-Object { " + query +
              " } | ForEach-Object { \"$($_.ProcessId)`t$($_.CommandLine)\" }")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                             capture_output=True, text=True, timeout=10,
                             creationflags=_NO_WINDOW).stdout
    except Exception as exc:
        log.warning("could not read WebView2 command lines: %r", exc)
        return {}
    lines = {}
    for line in out.splitlines():
        pid, _, cmd = line.partition("\t")
        if pid.strip().isdigit():
            lines[int(pid)] = cmd
    return lines


def _kill_tree(pid: int) -> None:
    subprocess.run(["taskkill", "/PID", str(int(pid)), "/T", "/F"], capture_output=True,
                   timeout=10, creationflags=_NO_WINDOW)


def cleanup_stale_webview(storage_path: Optional[str], list_fn=_list_processes,
                          cmd_fn=_command_lines, kill_fn=_kill_tree) -> int:
    """Kill WebView2 browser processes left by a dead LUMINA on our user-data folder.

    A candidate has no live parent and a command line naming `storage_path`, so another
    app's WebView2 is never touched. Returns how many process trees were killed.
    """
    if not storage_path:
        return 0
    try:
        procs = list_fn()
        alive = {pid for pid, _, _ in procs}
        orphans = [pid for pid, ppid, name in procs if name == _WEBVIEW_EXE and ppid not in alive]
        if not orphans:
            return 0
        needle = os.path.normcase(storage_path)
        killed = 0
        for pid, cmd in cmd_fn(orphans).items():
            if "--type=" in cmd or needle not in os.path.normcase(cmd):
                continue
            log.warning("Killing stale WebView2 browser process %d (orphaned, our profile)", pid)
            kill_fn(pid)
            killed += 1
        return killed
    except Exception:
        log.exception("stale WebView2 cleanup failed")
        return 0


def reap_own_webview(grace: float = 1.5, list_fn=_list_processes, kill_fn=_kill_tree,
                     pid: Optional[int] = None) -> int:
    """After the window is destroyed, give our WebView2 children `grace` s to exit, then kill."""
    me = os.getpid() if pid is None else pid
    deadline = time.monotonic() + grace
    try:
        while True:
            mine = [p for p, pp, name in list_fn() if pp == me and name == _WEBVIEW_EXE]
            if not mine:
                return 0
            if time.monotonic() >= deadline:
                break
            time.sleep(0.1)
        for p in mine:
            log.warning("WebView2 process %d outlived the window; killing it", p)
            kill_fn(p)
        return len(mine)
    except Exception:
        log.exception("WebView2 shutdown reaper failed")
        return 0


def is_webview_available() -> bool:
    """Returns True if pywebview is installed and supported on the current platform."""
    return WEBVIEW_AVAILABLE and sys.platform == "win32"


class DesktopWindowManager:
    """Manages the in-process WebView2 native window lifecycle."""

    def __init__(
        self,
        title: str = "LUMINA",
        width: int = 1280,           # above the 1100px breakpoint: two-column dashboard
        height: int = 820,
        min_size: tuple[int, int] = (720, 560),
        background_color: str = "#141415",  # = --bg-page, no flash before first paint
        icon_path: Optional[str] = None,
    ):
        self.title = title
        self.width = width
        self.height = height
        self.min_size = min_size
        self.background_color = background_color
        self.icon_path = icon_path or self._find_default_icon()

        self._window: Any = None
        self._allow_close = False
        self._visible = False
        # Re-entrant: show() may call create_window() while holding the lock.
        self._lock = threading.RLock()
        self._loop_running = False
        # Set once CoreWebView2 has finished initializing and the first page loaded.
        self._ready = threading.Event()
        # Visibility requested before CoreWebView2 was ready; applied on ready.
        self._pending_visible: Optional[bool] = None
        self._page_hidden = False       # what the page was last told
        self._url: Optional[str] = None
        self._storage_path: Optional[str] = None
        self.on_failure: Optional[Callable[[str], None]] = None
        self._watchdog: Optional[threading.Thread] = None

    @property
    def is_ready(self) -> bool:
        return self._ready.is_set()

    def wait_ready(self, timeout: Optional[float] = None) -> bool:
        """Blocks until CoreWebView2 initialization has completed (or timeout)."""
        return self._ready.wait(timeout)

    @staticmethod
    def _find_default_icon() -> Optional[str]:
        # Check assets/lumina.ico relative to executable or repo
        candidates = [
            Path(__file__).resolve().parent.parent / "assets" / "lumina.ico",
            Path(getattr(sys, "_MEIPASS", "")) / "assets" / "lumina.ico",
            Path("assets/lumina.ico"),
        ]
        for c in candidates:
            if c.is_file():
                return str(c)
        return None

    @property
    def window(self) -> Any:
        return self._window

    @property
    def is_visible(self) -> bool:
        return self._visible

    def create_window(self, url: str, hidden: bool = False) -> Any:
        """Creates the native WebView2 window instance without starting the loop yet."""
        if not is_webview_available():
            log.warning("pywebview not available; cannot create native window")
            return None

        with self._lock:
            if self._window is not None:
                return self._window

            log.info("Creating WebView2 window for %s (hidden=%s)", url, hidden)
            self._url = url
            self._window = webview.create_window(
                title=self.title,
                url=url,
                width=self.width,
                height=self.height,
                min_size=self.min_size,
                background_color=self.background_color,
                hidden=hidden,
                focus=not hidden,
            )
            self._visible = not hidden

            def _on_closing():
                # X hides to the tray; lights and audio keep running. Only destroy()
                # (tray Quit) sets _allow_close and lets start_loop() return.
                if self._allow_close:
                    self._visible = False
                    return True
                log.info("Window closed: hiding to tray.")
                self._hide_now()
                return False

            def _on_shown():
                self._visible = True

            def _on_minimized():
                self._visible = False
                self._tell_page_hidden(True)

            def _on_loaded():
                # `loaded` only fires after CoreWebView2InitializationCompleted
                # and the first navigation, so the control is fully usable now.
                if self._ready.is_set():
                    return
                with self._lock:
                    self._ready.set()
                    pending, self._pending_visible = self._pending_visible, None
                log.info("WebView2 (CoreWebView2) initialized.")
                # Apply outside the lock: native calls marshal onto this GUI thread.
                if pending is True:
                    self.show()
                elif pending is False:
                    self.hide()

            self._window.events.closing += _on_closing
            self._window.events.shown += _on_shown
            self._window.events.minimized += _on_minimized
            self._window.events.loaded += _on_loaded
            # Minimize -> restore of a maximized window raises only `maximized`, never `restored`.
            for name in ("restored", "maximized"):
                event = getattr(self._window.events, name, None)
                if event is not None:
                    event += self._on_window_visible

            return self._window

    def show(self, url: Optional[str] = None) -> None:
        """Restores and focuses the window. Safe to call from any thread.

        If CoreWebView2 has not finished initializing yet, the request is
        deferred and applied once initialization completes.
        """
        with self._lock:
            if self._window is None:
                if url:
                    self.create_window(url, hidden=False)
                return

            if not self._ready.is_set():
                log.info("show() before CoreWebView2 ready: deferring.")
                self._pending_visible = True
                return

            try:
                self._window.show()
                self._window.restore()
                # Bring window to foreground on Windows
                if hasattr(self._window, "native") and self._window.native:
                    try:
                        import ctypes
                        ctypes.windll.user32.SetForegroundWindow(int(self._window.native.Handle))
                    except Exception:
                        pass
                self._visible = True
                self._tell_page_hidden(False)
            except Exception as exc:
                log.warning("Failed to show window: %s", exc)

    def _on_window_visible(self) -> None:
        # `maximized` also fires on plain resizes: only tell a page that was told it was hidden.
        if self._page_hidden:
            self._tell_page_hidden(False)

    def _tell_page_hidden(self, hidden: bool) -> None:
        """Tell the panel, so it asks the server for 1 Hz telemetry while nobody can see it.

        Off the GUI thread: evaluate_js waits for a result the GUI thread must deliver.
        """
        window = self._window
        if window is None or not self._ready.is_set():
            return
        self._page_hidden = hidden
        js = "window.luminaHostHidden && window.luminaHostHidden(%s)" % ("true" if hidden else "false")

        def run():
            try:
                window.evaluate_js(js)
            except Exception as exc:
                log.debug("could not tell the page it is hidden=%s: %r", hidden, exc)

        threading.Thread(target=run, name="lumina-page-visibility", daemon=True).start()

    # -- initialization watchdog -------------------------------------------------------
    def _page_ok(self) -> bool:
        """False only when the page is Chromium's error page (e.g. ERR_EMPTY_RESPONSE)."""
        try:
            proto = self._window.evaluate_js("location.protocol")
        except Exception as exc:
            log.warning("page probe failed: %r", exc)
            return False
        return proto != "chrome-error:"

    def _await_good_page(self, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._allow_close or self._window is None:
                return True                     # shutting down: nothing to recover
            if self._ready.is_set() and self._page_ok():
                return True
            time.sleep(PROBE_STEP_S)
        return False

    def _watchdog_run(self) -> None:
        started = time.monotonic()
        for attempt in range(MAX_RECOVERIES + 1):
            if self._await_good_page(INIT_TIMEOUT_S):
                if not self._allow_close:
                    log.info("WebView2 page healthy after %.1fs (%d recoveries)",
                             time.monotonic() - started, attempt)
                return
            if attempt == MAX_RECOVERIES:
                break
            log.warning("WebView2 not usable after %.0fs (ready=%s); recovery %d/%d",
                        INIT_TIMEOUT_S, self._ready.is_set(), attempt + 1, MAX_RECOVERIES)
            time.sleep(RECOVERY_BACKOFF_S * (attempt + 1))
            if self._allow_close or self._window is None:
                return
            if wait_for_server(self._url, timeout=10.0):
                try:
                    self._window.load_url(self._url)
                except Exception as exc:
                    log.warning("WebView2 reload failed: %r", exc)
        log.error("WebView2 did not recover after %d reloads; the tray and the lights keep "
                  "running. The browser profile is reset on the next launch.", MAX_RECOVERIES)
        self._mark_profile_broken()
        if self.on_failure is not None:
            try:
                self.on_failure("The LUMINA window could not load. Use the tray menu to retry, "
                                "or restart LUMINA.")
            except Exception:
                log.exception("on_failure callback failed")

    def _mark_profile_broken(self) -> None:
        if self._storage_path:
            try:
                (Path(self._storage_path) / _RESET_MARKER).write_text("1", encoding="utf-8")
            except OSError as exc:
                log.warning("could not mark the WebView2 profile for reset: %r", exc)

    def _reset_profile_if_marked(self) -> None:
        """Move a profile that failed to start aside (kept as one backup) before its next use."""
        if not self._storage_path:
            return
        marker = Path(self._storage_path) / _RESET_MARKER
        profile = Path(self._storage_path) / "EBWebView"
        if not marker.exists():
            return
        try:
            backup = Path(self._storage_path) / "EBWebView.broken"
            if backup.exists():
                import shutil
                shutil.rmtree(backup, ignore_errors=True)
            if profile.exists():
                profile.rename(backup)
                log.warning("WebView2 profile reset: moved to %s", backup)
            marker.unlink(missing_ok=True)
        except OSError as exc:
            log.warning("could not reset the WebView2 profile: %r", exc)

    def hide(self) -> None:
        """Hides the window to the tray. Safe to call from any thread.

        If CoreWebView2 has not finished initializing yet, the request is
        deferred and applied once initialization completes.
        """
        with self._lock:
            if self._window is None:
                return

            if not self._ready.is_set():
                log.info("hide() before CoreWebView2 ready: deferring.")
                self._pending_visible = False
                return

            self._hide_now()

    def _hide_now(self) -> None:
        """Hides the host form immediately (no CoreWebView2 access needed)."""
        if self._window is None:
            return
        try:
            self._window.hide()
            self._visible = False
            self._tell_page_hidden(True)
        except Exception as exc:
            log.warning("Failed to hide window: %s", exc)

    def destroy(self) -> None:
        """Signals clean shutdown and destroys the native window."""
        with self._lock:
            self._allow_close = True
            if self._window is not None:
                try:
                    self._window.destroy()
                except Exception as exc:
                    log.warning("Failed to destroy window: %s", exc)
                finally:
                    self._window = None
                    self._visible = False
                    self._ready.clear()
                    self._pending_visible = None

    @staticmethod
    def _resolve_storage_path() -> Optional[str]:
        import tempfile

        candidates = []
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            # Explicit WebView2 user data folder: %LOCALAPPDATA%\LUMINA
            candidates.append(Path(local_app_data) / "LUMINA")
        candidates.append(Path.home() / ".lumina" / "WebView2Data")
        candidates.append(Path(tempfile.gettempdir()) / "LUMINA_WebView2")

        for path in candidates:
            try:
                path.mkdir(parents=True, exist_ok=True)
                test_file = path / ".write_test"
                test_file.write_text("ok", encoding="utf-8")
                test_file.unlink(missing_ok=True)
                return str(path)
            except Exception:
                continue
        return None

    def start_loop(self, on_start: Optional[Callable[[], None]] = None) -> None:
        """Starts the native message loop on the calling thread (blocks until destroy)."""
        if not is_webview_available():
            if on_start:
                on_start()
            return

        self._loop_running = True
        storage_path = self._resolve_storage_path()
        if storage_path:
            # Honored by the WebView2 runtime itself, so the user data folder is
            # pinned even if the backend does not forward storage_path.
            os.environ["WEBVIEW2_USER_DATA_FOLDER"] = storage_path
        self._storage_path = storage_path
        cleanup_stale_webview(storage_path)      # first: a stale browser would hold the profile
        self._reset_profile_if_marked()

        if self._url is not None:
            self._watchdog = threading.Thread(target=self._watchdog_run,
                                              name="lumina-webview-watchdog", daemon=True)
            self._watchdog.start()

        try:
            log.info("Starting WebView2 message loop (gui=edgechromium, storage_path=%s)", storage_path)
            kwargs = {
                "func": on_start,
                "gui": "edgechromium",
                "icon": self.icon_path,
                "private_mode": False,
            }
            if storage_path:
                kwargs["storage_path"] = storage_path
            webview.start(**kwargs)
        finally:
            self._loop_running = False
            log.info("WebView2 message loop exited.")

