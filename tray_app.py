"""LUMINA System Tray Application for Windows.

Provides a taskbar notification icon, status menus, global hotkeys,
power state reflection, and background control without an open console window.
"""
from dataclasses import dataclass
import io
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import sys
import threading
import time
from typing import Callable, List, Optional

from PIL import Image, ImageDraw

from engine.winapi import (
    DEFAULT_BINDINGS,
    LUMINA_MUTEX,
    LUMINA_SHOW_EVENT,
    LUMINA_STOP_EVENT,
    MOD_ALT,
    MOD_CONTROL,
    MOD_WIN,
    VK_L,
    VK_RIGHT,
    Binding,
    GlobalHotkeys,
    acquire_single_instance,
    close_show_event,
    close_stop_event,
    create_show_event,
    create_stop_event,
    get_autostart,
    instance_running,
    set_autostart,
    signal_show_event,
    signal_stop_event,
    watch_show_event,
    watch_stop_event,
    watch_suspend,
)
from engine.window import DesktopWindowManager, is_webview_available, reap_own_webview, wait_for_server

log = logging.getLogger("lumina.tray")

_window_manager: Optional[DesktopWindowManager] = None

LOG_MAX_BYTES = 5 * 1024 * 1024
LOG_BACKUPS = 3
_STOP_TIMEOUT_S = 15.0

_CAPTURE_TIMEOUT_S = 3.0        # selftest: how long to wait for the first audio block
_CAPTURE_WINDOW_S = 1.0         # selftest: how long to keep recording to count underruns
_EFFECT_FRAMES = 30             # selftest: frames timed per effect
_PATTERN_FRAMES = 2             # selftest: frames timed per hardware pattern
_perf_counter = time.perf_counter

SENSITIVITY_OPTIONS = [
    (0.6, "Low (0.6)"),
    (1.0, "Normal (1.0)"),
    (1.5, "High (1.5)"),
    (2.2, "Max (2.2)"),
]

BRIGHTNESS_OPTIONS = [10, 25, 50, 75, 100]

MODE_OPTIONS = [
    ("beat", "Beat Reactive"),
    ("affective", "Affective Emotion"),
    ("rivers", "Flowing Rivers"),
    ("native", "WLED Native Effects"),
]


@dataclass
class MenuNode:
    label: str
    action: Optional[Callable[[], None]] = None
    checked: Optional[Callable[[], bool]] = None
    enabled: bool = True
    radio: bool = False
    children: Optional[List["MenuNode"]] = None
    default: bool = False


def get_default_log_path() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        base = Path(local_app_data) / "LUMINA"
    else:
        base = Path.home() / ".lumina"
    base.mkdir(parents=True, exist_ok=True)
    return base / "lumina.log"


class LogStream(io.TextIOBase):
    """Stands in for stdout or stderr: each complete line becomes a log record.

    Under pythonw and the windowed exe the real streams are None, so without this every print
    in app.py and every thread traceback would be lost. A real console keeps getting the text.
    """

    encoding = "utf-8"
    errors = "replace"

    def __init__(self, logger: logging.Logger, level: int, console=None):
        super().__init__()
        self._logger = logger
        self._level = level
        self._console = console
        self._local = threading.local()     # threads print text and newline separately

    def writable(self) -> bool:
        return True

    def write(self, text: str) -> int:
        if self._console is not None:
            try:
                self._console.write(text)
            except Exception:
                pass                        # a cp1252 console and an emoji; the log still gets it
        if getattr(self._local, "busy", False):
            return len(text)                # logging itself is reporting an error: don't recurse
        buffered = getattr(self._local, "buffer", "") + text
        *lines, self._local.buffer = buffered.split("\n")
        self._emit(lines)
        return len(text)

    def flush(self) -> None:
        if self._console is not None:
            try:
                self._console.flush()
            except Exception:
                pass
        # A flush after a partial line keeps waiting for the newline; drain() emits any remainder.

    def drain(self) -> None:
        rest = getattr(self._local, "buffer", "")
        self._local.buffer = ""
        if rest:
            self._emit([rest])

    def _emit(self, lines) -> None:
        self._local.busy = True
        try:
            for line in lines:
                if line.strip():
                    self._logger.log(self._level, line.rstrip("\r"))
        finally:
            self._local.busy = False


def setup_logging(log_path: Optional[str] = None) -> Callable[[], None]:
    """Sends log records, stdout, stderr and uncaught exceptions to the rotating UTF-8 log.

    Returns the function that undoes all of it.
    """
    path = Path(log_path) if log_path else get_default_log_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger()
    previous_level = root.level
    root.setLevel(logging.INFO)

    handler = RotatingFileHandler(str(path), maxBytes=LOG_MAX_BYTES, backupCount=LOG_BACKUPS,
                                  encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] (%(name)s) %(message)s"))
    root.addHandler(handler)

    saved = (sys.stdout, sys.stderr, sys.excepthook, threading.excepthook)
    out = LogStream(logging.getLogger("lumina.stdout"), logging.INFO, sys.stdout)
    err = LogStream(logging.getLogger("lumina.stderr"), logging.ERROR, sys.stderr)
    sys.stdout, sys.stderr = out, err

    def log_uncaught(exc_type, exc, tb):
        logging.getLogger("lumina.crash").critical("uncaught exception",
                                                   exc_info=(exc_type, exc, tb))

    def log_thread_uncaught(args):
        if args.exc_type is SystemExit:
            return
        name = args.thread.name if args.thread is not None else "?"
        logging.getLogger("lumina.crash").critical(
            "uncaught exception in thread %s", name,
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    sys.excepthook = log_uncaught
    threading.excepthook = log_thread_uncaught

    def undo():
        out.drain()
        err.drain()
        sys.stdout, sys.stderr, sys.excepthook, threading.excepthook = saved
        root.removeHandler(handler)
        handler.close()
        root.setLevel(previous_level)

    return undo


def make_icon(state: str, online: bool) -> Image.Image:
    """Generates a 64x64 dynamic icon based on power and connectivity."""
    size = (64, 64)
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    center = (32, 32)
    radius = 26

    if state in ("on", "waking") and online:
        # Bright neon cyan/emerald glowing circle
        draw.ellipse([center[0] - radius, center[1] - radius, center[0] + radius, center[1] + radius],
                     fill=(0, 220, 180, 255), outline=(255, 255, 255, 255), width=3)
        # Inner highlight
        inner = 14
        draw.ellipse([center[0] - inner, center[1] - inner, center[0] + inner, center[1] + inner],
                     fill=(200, 255, 245, 255))
    elif state in ("on", "waking") and not online:
        # Amber warning outline (offline)
        draw.ellipse([center[0] - radius, center[1] - radius, center[0] + radius, center[1] + radius],
                     fill=(40, 30, 10, 255), outline=(255, 170, 0, 255), width=4)
        # Amber center exclamation or dot
        inner = 10
        draw.ellipse([center[0] - inner, center[1] - inner, center[0] + inner, center[1] + inner],
                     fill=(255, 180, 0, 255))
    else:
        # Dim dark gray / off state
        draw.ellipse([center[0] - radius, center[1] - radius, center[0] + radius, center[1] + radius],
                     fill=(30, 30, 35, 255), outline=(80, 80, 90, 255), width=3)
        inner = 8
        draw.ellipse([center[0] - inner, center[1] - inner, center[0] + inner, center[1] + inner],
                     fill=(60, 60, 70, 255))

    return img


def open_ui(port: int = 8080) -> None:
    """Shows and focuses the in-process WebView2 window (never an external browser)."""
    if _window_manager is not None:
        _window_manager.show(f"http://localhost:{port}")
        return
    # Another LUMINA instance owns the window: ask it to restore.
    if not signal_show_event():
        log.warning("No native window to show (pywebview/WebView2 unavailable).")


def get_command_line() -> str:
    """Returns the command line to launch this script or executable."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --silent'
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    exe = str(pythonw) if pythonw.exists() else sys.executable
    script = os.path.abspath(__file__)
    return f'"{exe}" "{script}" --silent'


def palette_options() -> List[tuple]:
    """(key, label) for every palette in app.PALETTES."""
    from app import PALETTES

    # A Win32 menu would read "&" as a mnemonic and swallow it.
    return [(key, str(p.get("name", key)).replace("&", "and")) for key, p in PALETTES.items()]


def sync_autostart(settings) -> None:
    """Settings.autostart decides. Rewriting the entry also follows a moved install."""
    if settings.autostart:
        set_autostart(True, get_command_line())
    elif get_autostart():
        set_autostart(False)


def build_menu_model(runtime, icon=None, before_exit: Optional[Callable[[], None]] = None,
                     notify: Optional[Callable[[str, str], None]] = None) -> List[MenuNode]:
    """Builds a declarative data tree representing the system tray menu."""
    # 1. Power
    power_node = MenuNode(
        label="Power",
        action=runtime.toggle_power,
        checked=lambda: bool(runtime.power_desired),
    )

    # 2. Mode Submenu
    mode_children = []
    for grp_key, grp_label in MODE_OPTIONS:
        def make_mode_action(k=grp_key):
            return lambda: runtime.set_mode_group(k)

        def make_mode_checked(k=grp_key):
            return lambda: runtime.active_mode_group == k

        mode_children.append(MenuNode(
            label=grp_label,
            action=make_mode_action(),
            checked=make_mode_checked(),
            radio=True,
        ))
    mode_node = MenuNode(label="Mode", children=mode_children)

    # 3. Next Preset
    next_preset_node = MenuNode(
        label="Next Preset",
        action=runtime.next_preset,
    )

    # 4. Brightness Submenu
    bri_children = []
    for pct in BRIGHTNESS_OPTIONS:
        def make_bri_action(p=pct):
            return lambda: runtime.power.set_brightness(p) if runtime.power else None

        def make_bri_checked(p=pct):
            return lambda: abs(runtime.settings.brightness_pct - p) <= 7

        bri_children.append(MenuNode(
            label=f"{pct}%",
            action=make_bri_action(),
            checked=make_bri_checked(),
            radio=True,
        ))
    bri_node = MenuNode(label="Brightness", children=bri_children)

    # 5. Sensitivity Submenu
    sens_children = []
    for val, label in SENSITIVITY_OPTIONS:
        def make_sens_action(v=val):
            return lambda: runtime.set_sensitivity(v)

        def make_sens_checked(v=val):
            return lambda: abs(runtime.settings.sensitivity - v) < 0.1

        sens_children.append(MenuNode(
            label=label,
            action=make_sens_action(),
            checked=make_sens_checked(),
            radio=True,
        ))
    sens_node = MenuNode(label="Sensitivity", children=sens_children)

    # 6. Palette Submenu
    pal_children = []
    for pal_key, pal_label in palette_options():
        def make_pal_action(k=pal_key):
            return lambda: runtime.set_palette(k)

        def make_pal_checked(k=pal_key):
            return lambda: runtime.settings.palette_key == k

        pal_children.append(MenuNode(
            label=pal_label,
            action=make_pal_action(),
            checked=make_pal_checked(),
            radio=True,
        ))
    pal_node = MenuNode(label="Palette", children=pal_children)

    # 7. Open Control Panel
    def open_control_panel():
        open_ui(runtime.web_port)

    control_panel_node = MenuNode(
        label="Show LUMINA",
        action=open_control_panel,
        enabled=bool(runtime.web_ok),
        default=True,   # tray double-click

    )

    # 8. Start with Windows
    def toggle_autostart():
        want = not runtime.settings.autostart
        try:
            if want:
                set_autostart(True, get_command_line())
            else:
                set_autostart(False)
        except OSError as exc:
            log.warning("could not change autostart: %s", exc)
            if notify is not None:
                notify("LUMINA autostart", f"Could not change Start with Windows: {exc}")
            return
        runtime.note_autostart(want)

    autostart_node = MenuNode(
        label="Run on Windows Startup",
        action=toggle_autostart,
        checked=lambda: bool(runtime.settings.autostart),
    )

    # 9. Exit. A menu click and a --stop signal may both get here.
    exit_lock = threading.Lock()

    def exit_app():
        if not exit_lock.acquire(blocking=False):
            return
        try:
            if before_exit is not None:
                before_exit()
            runtime.shutdown()
        except Exception:
            log.exception("shutdown raised error during exit")
        finally:
            if icon is not None:
                icon.stop()

    exit_node = MenuNode(label="Quit", action=exit_app)

    return [
        power_node,
        mode_node,
        next_preset_node,
        bri_node,
        sens_node,
        pal_node,
        control_panel_node,
        autostart_node,
        exit_node,
    ]


def _wrap_action(action: Callable[[], None]):
    # Exactly two parameters: pystray inspects the argument count and calls action(icon, item).
    def on_click(icon, item):
        try:
            action()
        except Exception:
            log.exception("tray action %r failed", str(item))
    return on_click


def _wrap_checked(checked: Callable[[], bool]):
    return lambda item: checked()


def to_pystray(nodes: List[MenuNode]):
    """Recursively converts MenuNode objects to pystray Menu items."""
    import pystray

    items = []
    for n in nodes:
        if n.children:
            items.append(pystray.MenuItem(
                n.label,
                to_pystray(n.children),
                enabled=n.enabled,
                default=n.default,
            ))
        else:
            items.append(pystray.MenuItem(
                n.label,
                _wrap_action(n.action) if n.action else None,
                checked=_wrap_checked(n.checked) if n.checked else None,
                radio=n.radio,
                enabled=n.enabled,
                default=n.default,
            ))
    return pystray.Menu(*items)


class TrayView:
    """Keeps the tray icon and menu in step with the runtime, and shows notices.

    Any thread may ask, without blocking: the hotkey thread, the power worker and the asyncio
    loop must not wait on the shell. Notices wait here until the icon exists and is visible.
    """

    def __init__(self, runtime):
        self._runtime = runtime
        self._icon = None
        self._shown = None
        self._lock = threading.Lock()
        self._notices: List[tuple] = []
        self._dirty = False
        self._wake = threading.Event()
        self._stopping = False
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="lumina-tray-view", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stopping = True
        self._wake.set()
        thread, self._thread = self._thread, None
        if thread is not None and thread is not threading.current_thread():
            thread.join(1.0)

    def attach(self, icon) -> None:
        self._icon = icon
        self.request_refresh()

    def request_refresh(self) -> None:
        with self._lock:
            self._dirty = True
        self._wake.set()

    def notify(self, title: str, message: str) -> None:
        log.warning("%s: %s", title, message)
        with self._lock:
            self._notices.append((title, message))
        self._wake.set()

    def current_look(self) -> tuple:
        power = self._runtime.power
        if power is None:
            return ("off", True)
        return (power.state, bool(power.device_online))

    def flush(self) -> None:
        """Apply whatever is waiting. Does nothing until the icon is attached."""
        icon = self._icon
        if icon is None:
            return
        with self._lock:
            dirty, self._dirty = self._dirty, False
            notices, self._notices = self._notices, []
        if dirty:
            self._refresh(icon)
        if notices:
            title = notices[0][0] if len(notices) == 1 else "LUMINA"
            try:
                icon.notify("\n".join(m for _, m in notices), title)
            except Exception as exc:
                log.warning("tray notification failed: %s", exc)

    def _refresh(self, icon) -> None:
        look = self.current_look()
        try:
            if look != self._shown:
                icon.icon = make_icon(*look)
                self._shown = look
            icon.update_menu()
        except Exception as exc:
            log.warning("tray refresh failed: %s", exc)

    def _loop(self) -> None:
        while True:
            self._wake.wait()
            self._wake.clear()
            if self._stopping:
                return
            self.flush()


def hotkey_label(mods: int, vk: int) -> str:
    parts = []
    if mods & MOD_WIN:
        parts.append("Win")
    if mods & MOD_CONTROL:
        parts.append("Ctrl")
    if mods & MOD_ALT:
        parts.append("Alt")
    parts.append({VK_L: "L", VK_RIGHT: "Right"}.get(vk, f"key {vk:#x}"))
    return "+".join(parts)


def build_hotkeys(runtime, view: TrayView) -> GlobalHotkeys:
    def on_fallback(binding: Binding, active: Binding):
        view.notify("LUMINA hotkeys", f"{hotkey_label(binding.mods, binding.vk)} is taken. "
                                      f"Use {hotkey_label(active.mods, active.vk)}.")

    def on_fail(binding: Binding, fallback_tried: bool):
        tried = " and its Ctrl+Alt fallback are" if fallback_tried else " is"
        view.notify("LUMINA hotkeys",
                    f"{hotkey_label(binding.mods, binding.vk)}{tried} taken. "
                    "That hotkey is off; the tray menu still works.")

    bindings = [
        Binding(mods=DEFAULT_BINDINGS[0].mods, vk=DEFAULT_BINDINGS[0].vk,
                action=runtime.toggle_power),
        Binding(mods=DEFAULT_BINDINGS[1].mods, vk=DEFAULT_BINDINGS[1].vk,
                action=runtime.next_preset),
    ]
    return GlobalHotkeys(bindings, on_fail=on_fail, on_fallback=on_fallback)


def _time_frames(renderer, dsp, engine, block, modes_and_frames) -> List[float]:
    """Time renderer.tick across mode changes, so effect switches and crossfades are included."""
    times_ms = []
    for mode, frames in modes_and_frames:
        engine.mode = mode
        dsp.process(block)
        engine.process_frame(block)
        for _ in range(frames):
            t0 = _perf_counter()
            renderer.tick(dt=0.025)
            times_ms.append((_perf_counter() - t0) * 1000.0)
    return times_ms


def _probe_capture(backend=None) -> dict:
    """Really open the loopback device with LoopbackCapture and wait for a block of audio."""
    from engine.audio import LoopbackCapture

    got_block = threading.Event()
    capture = None
    try:
        capture = LoopbackCapture(lambda block: got_block.set(), backend=backend)
        capture.start()
        opened = got_block.wait(_CAPTURE_TIMEOUT_S)
        if opened:
            time.sleep(_CAPTURE_WINDOW_S)
        return {
            "capture_opened": opened,
            "device_name": capture.device_name or "None",
            "underruns": capture.underruns if opened else None,
        }
    except Exception as exc:
        return {"capture_opened": False, "device_name": f"Error: {exc}", "underruns": None}
    finally:
        if capture is not None:
            capture.stop()


def selftest(out_path: str, capture_backend=None) -> int:
    """Runs an internal benchmark and subsystem self-test without network or LED I/O."""
    import json
    import numpy as np

    # 1. Patterns
    from engine.patterns import PatternRenderer
    patterns = PatternRenderer.default()
    patterns_loaded = len(patterns.patterns)

    # 2. Static directory
    base_dir = Path(__file__).resolve().parent
    static_dir = base_dir / "static"
    index_html = static_dir / "index.html"
    static_ok = index_html.is_file() and (static_dir / "app.js").is_file()

    # 3. Render time: every effect, the zone bridge and every hardware pattern
    import app
    from engine.dsp import DspEngine
    from engine.effects import EFFECTS
    from engine.pipeline import FrameFinisher
    from engine.renderer import Renderer

    engine = app.MusicEngine(app.TrackDatabase())
    dsp = DspEngine()
    finisher = FrameFinisher()
    renderer = Renderer(engine, dsp, patterns, finisher)

    rng = np.random.default_rng(42)
    block = (0.5 * rng.standard_normal(2048)).astype(np.float32)
    effect_modes = [*EFFECTS, "flowing_river:ocean", "flowing_river:lava", "breathe"]
    plan = [(m, _EFFECT_FRAMES) for m in effect_modes]
    plan += [(f"hw_pattern_{pid}", _PATTERN_FRAMES) for pid in sorted(patterns.patterns)]

    _time_frames(renderer, dsp, engine, block, [(m, 1) for m, _ in plan])   # warm up each one
    times_ms = _time_frames(renderer, dsp, engine, block, plan)
    p99 = float(np.percentile(times_ms, 99))

    # 4. Audio capture
    capture = _probe_capture(capture_backend)

    report = {
        "patterns_loaded": patterns_loaded,
        "static_ok": bool(static_ok),
        "frame_ms_p99": round(p99, 3),
        "frames_measured": len(times_ms),
        "capture_opened": bool(capture["capture_opened"]),
        "device_name": capture["device_name"],
        "underruns": capture["underruns"],
        "numpy_version": np.__version__,
    }

    out_file = Path(out_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(report, indent=2), encoding="utf-8")

    passed = (patterns_loaded == 210 and static_ok and p99 < 3.0)
    return 0 if passed else 1


def stop_running_instance(timeout: float = _STOP_TIMEOUT_S, poll: float = 0.2) -> int:
    """Ask the running LUMINA to exit, and wait for it. 0: nothing left running. 2: still there."""
    if not signal_stop_event(LUMINA_STOP_EVENT):
        # No event: nothing is running, or an older build that cannot hear the request.
        return 2 if instance_running(LUMINA_MUTEX) else 0
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not instance_running(LUMINA_MUTEX):
            return 0
        time.sleep(poll)
    return 2


def main(argv: Optional[List[str]] = None) -> int:
    args = argv if argv is not None else sys.argv[1:]

    if "--selftest" in args:
        idx = args.index("--selftest")
        out_path = args[idx + 1] if idx + 1 < len(args) else "lumina-selftest.json"
        return selftest(out_path)

    if "--stop" in args:
        return stop_running_instance()

    if not acquire_single_instance(LUMINA_MUTEX):
        if "--no-web" not in args and "--silent" not in args:
            # The owner creates its show event a moment after taking the mutex,
            # so a launch during its startup waits briefly instead of being lost.
            for _ in range(20):
                if signal_show_event():
                    break
                time.sleep(0.25)
        return 0                # before logging: only the owner may rotate the log

    undo_logging = setup_logging()
    try:
        return _run_tray(start_web="--no-web" not in args)
    except Exception:
        log.exception("LUMINA stopped on an unexpected error")     # no console to show it on
        return 1
    finally:
        undo_logging()


def _run_tray(start_web: bool) -> int:
    global _window_manager
    import pystray

    from engine.runtime import LuminaRuntime
    from engine.settings import Settings

    log.info("Starting LUMINA System Tray Application...")
    settings = Settings.load()
    stop_event = create_stop_event(LUMINA_STOP_EVENT)   # now, so --stop works during startup
    show_event = create_show_event(LUMINA_SHOW_EVENT)
    runtime = LuminaRuntime(settings, start_web=start_web)

    view = TrayView(runtime)
    view.start()
    runtime.add_change_listener(view.request_refresh)
    hotkeys = build_hotkeys(runtime, view)
    hotkeys.start()

    window_mgr: Optional[DesktopWindowManager] = None
    use_webview = is_webview_available() and start_web

    cleanups = []
    try:
        runtime.start()
        if start_web and not runtime.web_ok:
            view.notify("LUMINA control panel",
                        f"Port {runtime.web_port} is busy, so the control panel is off. "
                        "The lights and the tray menu still work.")
        try:
            sync_autostart(settings)
        except OSError as exc:
            view.notify("LUMINA autostart", f"Could not update Start with Windows: {exc}")
        cleanups.append(watch_suspend(
            runtime.on_suspend, runtime.on_resume,
            on_error=lambda message: view.notify("LUMINA sleep handling", message)))

        if use_webview and runtime.web_ok:
            url = f"http://localhost:{runtime.web_port}"
            if wait_for_server(url):
                window_mgr = DesktopWindowManager()
                window_mgr.on_failure = lambda msg: view.notify("LUMINA window", msg)
                _window_manager = window_mgr
                hidden = ("--silent" in sys.argv)
                window_mgr.create_window(url, hidden=hidden)
                cleanups.append(watch_show_event(show_event, lambda: window_mgr.show(url)))
            else:
                view.notify("LUMINA window", "The control panel did not answer, so the window "
                            "was not opened. The lights and the tray menu still work.")

        tray_icon = pystray.Icon("LUMINA", make_icon(*view.current_look()), "LUMINA", menu=None)

        def before_exit():
            hotkeys.stop()
            if window_mgr is not None:
                window_mgr.destroy()

        nodes = build_menu_model(runtime, icon=tray_icon, before_exit=before_exit,
                                 notify=view.notify)
        tray_icon.menu = to_pystray(nodes)
        exit_action = next(n.action for n in nodes if n.label == "Quit")

        def on_icon_ready(icon):
            icon.visible = True
            view.attach(icon)
            cleanups.append(watch_stop_event(stop_event, exit_action))

        if start_web and not use_webview:
            log.error("pywebview is not installed: no window. Run: pip install pywebview")
            view.notify("LUMINA window", "Native window unavailable (pip install pywebview). "
                        "Lights keep running from the tray.")

        log.info("LUMINA tray icon running.")
        if window_mgr is not None and window_mgr.window is not None:
            tray_icon.run_detached(setup=on_icon_ready)
            try:
                window_mgr.start_loop()      # blocks until the window closes
            except Exception as exc:
                log.exception("WebView2 start_loop failed: %s", exc)
            finally:
                tray_icon.stop()
        else:
            tray_icon.run(setup=on_icon_ready)
    finally:
        # Every step runs even if an earlier one raises: a skipped step leaves the process alive.
        def step(fn):
            try:
                fn()
            except Exception:
                log.exception("shutdown step failed: %s", getattr(fn, "__name__", fn))

        for cleanup in cleanups:
            step(cleanup)
        step(hotkeys.stop)
        if window_mgr is not None:
            step(window_mgr.destroy)
            step(reap_own_webview)       # no WebView2 process may outlive Quit
        _window_manager = None
        step(runtime.shutdown)
        step(view.stop)
        step(lambda: close_stop_event(stop_event))
        step(lambda: close_show_event(show_event))

    return 0


def _exit_process(code: int) -> None:
    """Ends the process now. pystray's loop thread is not a daemon, so a plain return from
    main() can leave the process (and its single-instance mutex) alive after Quit."""
    logging.shutdown()
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:
            pass
    os._exit(code)


def _main_code() -> int:
    try:
        return main()
    except SystemExit as exc:
        return 0 if exc.code is None else exc.code if isinstance(exc.code, int) else 1
    except BaseException:
        return 1


if __name__ == "__main__":
    _exit_process(_main_code())
