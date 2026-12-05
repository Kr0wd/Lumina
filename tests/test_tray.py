import ast
import contextlib
import logging
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock
import uuid

import pytest
from PIL import Image

import tray_app
from tray_app import (
    MenuNode,
    TrayView,
    build_menu_model,
    make_icon,
    setup_logging,
    to_pystray,
)


def wait_for(cond, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cond():
            return True
        time.sleep(0.005)
    return cond()


class FakePower:
    def __init__(self, state="on", online=True):
        self.state = state
        self.desired = state in ("on", "waking")
        self.device_online = online
        self.bri_set = []

    def set_brightness(self, pct):
        self.bri_set.append(pct)


class FakeRuntime:
    def __init__(self, state="on", online=True, web_ok=True):
        self.power = FakePower(state=state, online=online)
        self.web_ok = web_ok
        self.web_port = 8080
        self.settings = SimpleNamespace(
            mode_group="beat",
            brightness_pct=100,
            sensitivity=1.0,
            palette_key="album",
            autostart=False,
        )
        self.shutdown_called = False
        self.group_set = []
        self.preset_cycled = 0
        self.palette_set = []
        self.sensitivity_set = []
        self.toggles = 0
        self.listeners = []
        self.autostart_noted = []

    @property
    def power_desired(self):
        return self.power.desired

    @property
    def active_mode_group(self):
        return self.settings.mode_group

    def toggle_power(self):
        self.toggles += 1
        self.power.desired = not self.power.desired

    def set_mode_group(self, group):
        self.group_set.append(group)
        self.settings.mode_group = group

    def next_preset(self):
        self.preset_cycled += 1

    def set_palette(self, key):
        self.palette_set.append(key)
        self.settings.palette_key = key

    def set_sensitivity(self, val):
        self.sensitivity_set.append(val)
        self.settings.sensitivity = val

    def note_autostart(self, enabled):
        self.autostart_noted.append(enabled)
        self.settings.autostart = enabled

    def add_change_listener(self, fn):
        self.listeners.append(fn)

    def on_suspend(self):
        pass

    def on_resume(self):
        pass

    def shutdown(self):
        self.shutdown_called = True


def test_menu_shape_and_labels():
    rt = FakeRuntime()
    nodes = build_menu_model(rt)
    labels = [n.label for n in nodes]
    assert labels == [
        "Power",
        "Mode",
        "Next Preset",
        "Brightness",
        "Sensitivity",
        "Palette",
        "Show LUMINA",
        "Run on Windows Startup",
        "Quit",
    ]


def test_power_item_toggles_and_reflects_state():
    rt = FakeRuntime(state="on")
    power_node = {n.label: n for n in build_menu_model(rt)}["Power"]
    assert power_node.checked() is True
    power_node.action()
    assert rt.toggles == 1
    assert power_node.checked() is False


def test_power_item_reads_the_desired_state_not_the_current_one():
    rt = FakeRuntime(state="on")
    power_node = {n.label: n for n in build_menu_model(rt)}["Power"]
    rt.power.desired = False                        # still "on" while it fades out
    assert power_node.checked() is False
    rt.power.state, rt.power.desired = "off", True  # waking, or asleep and wanted on
    assert power_node.checked() is True
    rt.power.state = "sleep"
    assert power_node.checked() is True


def test_mode_items_route_and_show_selected():
    rt = FakeRuntime()
    nodes = {n.label: n for n in build_menu_model(rt)}
    mode_node = nodes["Mode"]
    assert mode_node.children is not None
    mode_labels = [c.label for c in mode_node.children]
    assert "Beat Reactive" in mode_labels
    assert "Affective Emotion" in mode_labels
    assert "Flowing Rivers" in mode_labels
    assert "WLED Native Effects" in mode_labels

    beat_child = next(c for c in mode_node.children if c.label == "Beat Reactive")
    rivers_child = next(c for c in mode_node.children if c.label == "Flowing Rivers")
    assert beat_child.checked() is True
    assert rivers_child.checked() is False

    rivers_child.action()
    assert rt.settings.mode_group == "rivers"
    assert rivers_child.checked() is True


def test_brightness_item_goes_through_power_controller():
    rt = FakeRuntime()
    nodes = {n.label: n for n in build_menu_model(rt)}
    bri_node = nodes["Brightness"]
    assert bri_node.children is not None
    bri_labels = [c.label for c in bri_node.children]
    assert "10%" in bri_labels
    assert "50%" in bri_labels
    assert "100%" in bri_labels

    b50 = next(c for c in bri_node.children if c.label == "50%")
    b50.action()
    assert 50 in rt.power.bri_set


def test_sensitivity_and_palette_items_route():
    rt = FakeRuntime()
    nodes = {n.label: n for n in build_menu_model(rt)}

    # Sensitivity
    sens_node = nodes["Sensitivity"]
    assert sens_node.children is not None
    s_normal = next(c for c in sens_node.children if "1.0" in c.label or "Normal" in c.label)
    s_max = next(c for c in sens_node.children if "2.2" in c.label or "Max" in c.label)
    assert s_normal.checked() is True
    s_max.action()
    assert rt.settings.sensitivity == 2.2
    assert s_max.checked() is True

    # Palette
    pal_node = nodes["Palette"]
    assert pal_node.children is not None
    p_crimson = next(c for c in pal_node.children if "Crimson" in c.label)
    p_crimson.action()
    assert rt.settings.palette_key == "crimson"


def test_palette_items_come_from_palettes():
    from app import PALETTES

    rt = FakeRuntime()
    pal_node = {n.label: n for n in build_menu_model(rt)}["Palette"]
    assert len(pal_node.children) == len(PALETTES)
    for child in pal_node.children:
        assert "&" not in child.label               # a Win32 menu reads & as a mnemonic
        child.action()
    assert rt.palette_set == list(PALETTES)


def test_control_panel_disabled_when_web_failed():
    rt_fail = FakeRuntime(web_ok=False)
    node_fail = {n.label: n for n in build_menu_model(rt_fail)}["Show LUMINA"]
    assert node_fail.enabled is False

    rt_ok = FakeRuntime(web_ok=True)
    node_ok = {n.label: n for n in build_menu_model(rt_ok)}["Show LUMINA"]
    assert node_ok.enabled is True


def test_autostart_item_follows_settings_and_writes_the_registry(monkeypatch):
    calls = []
    monkeypatch.setattr(tray_app, "set_autostart", lambda on, cmd="": calls.append(on))
    monkeypatch.setattr(tray_app, "get_autostart",
                        lambda: pytest.fail("the tray item must read Settings.autostart"))
    rt = FakeRuntime()
    node = {n.label: n for n in build_menu_model(rt)}["Run on Windows Startup"]
    assert node.checked() is False
    node.action()
    assert calls == [True] and rt.autostart_noted == [True] and node.checked() is True
    node.action()
    assert calls == [True, False] and node.checked() is False


def test_autostart_failure_keeps_the_setting_and_tells_the_user(monkeypatch):
    def denied(on, cmd=""):
        raise OSError("access denied")

    monkeypatch.setattr(tray_app, "set_autostart", denied)
    rt = FakeRuntime()
    notices = []
    node = {n.label: n for n in build_menu_model(
        rt, notify=lambda title, msg: notices.append(msg))}["Run on Windows Startup"]
    node.action()
    assert rt.settings.autostart is False and rt.autostart_noted == []
    assert notices and "access denied" in notices[0]


@pytest.mark.parametrize("saved,registered,expected", [
    (True, False, [(True, "CMD")]),         # also rewrites a moved install path
    (True, True, [(True, "CMD")]),
    (False, True, [(False, "")]),
    (False, False, []),
])
def test_settings_autostart_drives_the_registry_at_startup(monkeypatch, saved, registered, expected):
    calls = []
    monkeypatch.setattr(tray_app, "set_autostart", lambda on, cmd="": calls.append((on, cmd)))
    monkeypatch.setattr(tray_app, "get_autostart", lambda: registered)
    monkeypatch.setattr(tray_app, "get_command_line", lambda: "CMD")
    tray_app.sync_autostart(SimpleNamespace(autostart=saved))
    assert calls == expected


def test_exit_shuts_down_then_stops_icon():
    rt = FakeRuntime()
    mock_icon = MagicMock()
    order = []

    def fake_shutdown():
        order.append("shutdown")

    def fake_stop():
        order.append("stop")

    rt.shutdown = fake_shutdown
    mock_icon.stop = fake_stop

    nodes = {n.label: n for n in build_menu_model(rt, icon=mock_icon)}
    exit_node = nodes["Quit"]
    exit_node.action()
    assert order == ["shutdown", "stop"]


def test_exit_stops_hotkeys_before_shutdown_and_runs_once():
    rt = FakeRuntime()
    icon = MagicMock()
    order = []
    rt.shutdown = lambda: order.append("shutdown")
    icon.stop = lambda: order.append("icon")
    exit_node = {n.label: n for n in build_menu_model(
        rt, icon=icon, before_exit=lambda: order.append("hotkeys"))}["Quit"]
    exit_node.action()
    exit_node.action()                              # Exit click and a --stop signal can race
    assert order == ["hotkeys", "shutdown", "icon"]


def test_exit_shuts_down_even_if_shutdown_raises():
    rt = FakeRuntime()
    mock_icon = MagicMock()
    order = []

    def bad_shutdown():
        order.append("shutdown")
        raise RuntimeError("boom")

    def fake_stop():
        order.append("stop")

    rt.shutdown = bad_shutdown
    mock_icon.stop = fake_stop

    nodes = {n.label: n for n in build_menu_model(rt, icon=mock_icon)}
    exit_node = nodes["Quit"]
    exit_node.action()
    assert "stop" in order


def test_icon_states_differ():
    img_on_online = make_icon("on", True)
    img_off = make_icon("off", True)
    img_on_offline = make_icon("on", False)

    assert isinstance(img_on_online, Image.Image)
    assert img_on_online.tobytes() != img_off.tobytes()
    assert img_on_offline.tobytes() != img_on_online.tobytes()


# -- real pystray items -------------------------------------------------------


def _pystray_items(menu, prefix=()):
    for item in menu.items:
        path = prefix + (item.text,)
        if item.submenu is not None:
            yield from _pystray_items(item.submenu, path)
        else:
            yield path, item


@pytest.fixture
def pystray_rig(monkeypatch):
    pytest.importorskip("pystray")
    opened = []
    autostart = []
    monkeypatch.setattr(tray_app, "open_ui", lambda port=8080: opened.append(f"http://localhost:{port}"))
    monkeypatch.setattr(tray_app, "set_autostart", lambda on, cmd="": autostart.append(on))
    rt = FakeRuntime()
    icon = MagicMock()
    menu = to_pystray(build_menu_model(rt, icon=icon))
    return SimpleNamespace(rt=rt, icon=icon, menu=menu, opened=opened, autostart=autostart,
                           items=dict(_pystray_items(menu)))


def test_every_real_pystray_item_runs_its_action(pystray_rig):
    rig = pystray_rig
    from app import PALETTES

    expected_leaves = 1 + 4 + 1 + 5 + 4 + len(PALETTES) + 1 + 1 + 1
    assert len(rig.items) == expected_leaves

    for path, item in rig.items.items():
        if path != ("Quit",):
            item(rig.icon)                          # how pystray fires it: action(icon, item)

    rt = rig.rt
    assert rt.toggles == 1
    assert rt.group_set == ["beat", "affective", "rivers", "native"]
    assert rt.preset_cycled == 1
    assert rt.power.bri_set == [10, 25, 50, 75, 100]
    assert rt.sensitivity_set == [0.6, 1.0, 1.5, 2.2]
    assert rt.palette_set == list(PALETTES)
    assert rig.opened == ["http://localhost:8080"]
    assert rig.autostart == [True]
    assert rig.icon.stop.call_count == 0

    rig.items[("Quit",)](rig.icon)
    assert rt.shutdown_called and rig.icon.stop.call_count == 1


def test_double_click_shows_the_window_through_the_real_menu(pystray_rig, monkeypatch):
    rig = pystray_rig
    opened = []
    monkeypatch.setattr(tray_app, "open_ui", lambda port=8080: opened.append(port))
    rig.menu(rig.icon)                              # pystray's Icon.__call__ does exactly this
    assert opened and rig.rt.toggles == 0


def test_real_items_expose_live_checked_and_radio_state(pystray_rig):
    rig = pystray_rig
    assert rig.items[("Power",)].checked is True
    assert rig.items[("Show LUMINA",)].default is True
    assert rig.items[("Power",)].radio is False
    beat = rig.items[("Mode", "Beat Reactive")]
    rivers = rig.items[("Mode", "Flowing Rivers")]
    assert beat.checked is True and beat.radio is True and rivers.checked is False
    rivers(rig.icon)
    assert beat.checked is False and rivers.checked is True
    assert rig.items[("Next Preset",)].checked is None


def test_a_raising_action_is_logged_and_stays_out_of_the_pystray_loop(caplog):
    pytest.importorskip("pystray")

    def boom():
        raise RuntimeError("menu action failed")

    menu = to_pystray([MenuNode(label="X", action=boom)])
    with caplog.at_level(logging.ERROR):
        menu.items[0](MagicMock())
    assert "menu action failed" in caplog.text


def test_disabled_control_panel_stays_disabled_on_the_real_item():
    pytest.importorskip("pystray")
    menu = to_pystray(build_menu_model(FakeRuntime(web_ok=False)))
    item = next(i for i in menu.items if i.text == "Show LUMINA")
    assert item.enabled is False


def test_tray_app_guards_pystray_import():
    tree = ast.parse(Path(tray_app.__file__).read_text(encoding="utf-8"))
    names = {a.name for n in tree.body if isinstance(n, ast.Import) for a in n.names}
    assert "pystray" not in names


# -- TrayView: icon, menu and notices follow the runtime ---------------------


class FakeIcon:
    def __init__(self):
        self.icon = None
        self.menu_updates = 0
        self.notices = []
        self.visible = False

    def update_menu(self):
        self.menu_updates += 1

    def notify(self, message, title=None):
        self.notices.append((title, message))


def test_view_queues_notices_until_the_icon_exists():
    view = TrayView(FakeRuntime())
    view.notify("Hotkeys", "first")
    view.notify("Web", "second")
    view.flush()                                    # no icon yet: nothing lost, nothing raised
    icon = FakeIcon()
    view.attach(icon)
    view.flush()
    assert len(icon.notices) == 1                   # a balloon shows only one at a time
    assert "first" in icon.notices[0][1] and "second" in icon.notices[0][1]
    view.flush()
    assert len(icon.notices) == 1


def test_view_passes_message_and_title_in_pystray_order():
    view = TrayView(FakeRuntime())
    icon = FakeIcon()
    view.attach(icon)
    view.notify("The title", "The message")
    view.flush()
    assert icon.notices == [("The title", "The message")]


def test_view_swallows_a_failing_notification(caplog):
    view = TrayView(FakeRuntime())
    icon = FakeIcon()

    def bad(message, title=None):
        raise OSError("shell is gone")

    icon.notify = bad
    view.attach(icon)
    view.notify("T", "M")
    with caplog.at_level(logging.WARNING):
        view.flush()
    assert "shell is gone" in caplog.text


def test_view_draws_the_real_state_and_online_flag():
    rt = FakeRuntime(state="off")
    view = TrayView(rt)
    icon = FakeIcon()
    view.attach(icon)
    view.flush()
    assert icon.icon.tobytes() == make_icon("off", True).tobytes()
    rt.power.state = "on"
    view.request_refresh()
    view.flush()
    assert icon.icon.tobytes() == make_icon("on", True).tobytes()
    rt.power.device_online = False
    view.request_refresh()
    view.flush()
    assert icon.icon.tobytes() == make_icon("on", False).tobytes()


def test_refresh_redraws_the_menu_and_only_replaces_a_changed_icon():
    rt = FakeRuntime()
    view = TrayView(rt)
    icon = FakeIcon()
    view.attach(icon)
    view.flush()
    first, updates = icon.icon, icon.menu_updates
    assert updates == 1
    view.request_refresh()
    view.flush()
    assert icon.icon is first and icon.menu_updates == updates + 1


def test_view_worker_applies_changes_from_other_threads():
    rt = FakeRuntime(state="off")
    view = TrayView(rt)
    icon = FakeIcon()
    view.start()
    try:
        view.attach(icon)
        assert wait_for(lambda: icon.menu_updates >= 1)
        rt.power.state = "on"
        threading.Thread(target=view.request_refresh).start()
        assert wait_for(lambda: icon.icon.tobytes() == make_icon("on", True).tobytes())
    finally:
        view.stop()
    view.stop()


# -- logging ------------------------------------------------------------------


@contextlib.contextmanager
def no_console(tmp_path, monkeypatch):
    """setup_logging as under pythonw, undone afterwards so nothing leaks into later tests.

    Used inside the test body: pytest swaps sys.stdout back between a fixture and its test.
    """
    log_file = tmp_path / "lumina.log"
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    undo = setup_logging(str(log_file))
    try:
        yield log_file
    finally:
        undo()


def _read(path):
    for handler in logging.getLogger().handlers:
        handler.flush()
    return path.read_text(encoding="utf-8")


def test_logging_handles_missing_console(tmp_path, monkeypatch):
    with no_console(tmp_path, monkeypatch) as log_file:
        print("Testing emoji 🚀 ✨ 💡 without console")
        print("to stderr 🔮", file=sys.stderr)
        text = _read(log_file)
    assert "Testing emoji 🚀 ✨ 💡 without console" in text
    assert "to stderr 🔮" in text


def test_log_records_still_reach_the_file(tmp_path, monkeypatch):
    with no_console(tmp_path, monkeypatch) as log_file:
        logging.getLogger("lumina.test").info("plain record 💡")
        assert "plain record 💡" in _read(log_file)


def test_thread_tracebacks_reach_the_log(tmp_path, monkeypatch):
    def die():
        raise ValueError("thread died 🚨")

    with no_console(tmp_path, monkeypatch) as log_file:
        t = threading.Thread(target=die, name="lumina-doomed")
        t.start()
        t.join()
        text = _read(log_file)
    assert "thread died 🚨" in text and "Traceback" in text


def test_threads_printing_together_do_not_interleave_lines(tmp_path, monkeypatch):
    def speak(tag):
        for _ in range(20):
            print(f"line-{tag}")

    with no_console(tmp_path, monkeypatch) as log_file:
        threads = [threading.Thread(target=speak, args=(i,)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        lines = _read(log_file).splitlines()
    assert sum(1 for line in lines if re.search(r"\) line-\d$", line)) == 80


def test_a_partial_last_line_is_not_lost(tmp_path, monkeypatch):
    with no_console(tmp_path, monkeypatch) as log_file:
        print("no newline yet", end="", flush=True)
    assert "no newline yet" in log_file.read_text(encoding="utf-8")


def test_console_still_gets_output_when_there_is_one(tmp_path, monkeypatch):
    import io

    console = io.StringIO()
    monkeypatch.setattr(sys, "stdout", console)
    undo = setup_logging(str(tmp_path / "lumina.log"))
    try:
        print("hello console")
    finally:
        undo()
    assert "hello console" in console.getvalue()


def test_setup_logging_undo_restores_everything(tmp_path):
    root = logging.getLogger()
    handlers = list(root.handlers)
    before_out, before_err = sys.stdout, sys.stderr
    before_hook = threading.excepthook
    undo = setup_logging(str(tmp_path / "lumina.log"))
    assert sys.stdout is not before_out
    undo()
    assert root.handlers == handlers
    assert sys.stdout is before_out and sys.stderr is before_err
    assert threading.excepthook is before_hook


# -- main ---------------------------------------------------------------------


def _forbid(name):
    def fail(*a, **k):
        pytest.fail(f"{name} must not run")
    return fail


def test_second_instance_exits_cleanly(monkeypatch):
    import engine.runtime as runtime_mod

    monkeypatch.setattr(tray_app, "acquire_single_instance", lambda name: False)
    monkeypatch.setattr(tray_app, "setup_logging", _forbid("setup_logging"))
    monkeypatch.setattr(runtime_mod, "LuminaRuntime", _forbid("LuminaRuntime"))
    root_handlers = list(logging.getLogger().handlers)
    out, err = sys.stdout, sys.stderr
    assert tray_app.main(["--no-web"]) == 0
    assert logging.getLogger().handlers == root_handlers
    assert sys.stdout is out and sys.stderr is err


def test_second_launch_wakes_the_running_instance_even_during_its_startup(monkeypatch):
    results = iter([False, False, True])
    calls = []
    monkeypatch.setattr(tray_app, "acquire_single_instance", lambda name: False)
    monkeypatch.setattr(tray_app, "setup_logging", _forbid("setup_logging"))
    monkeypatch.setattr(tray_app, "signal_show_event", lambda: calls.append(1) or next(results))
    monkeypatch.setattr(tray_app.time, "sleep", lambda s: None)
    assert tray_app.main([]) == 0
    assert len(calls) == 3          # retried until the owner's show event existed, then stopped


def test_a_startup_crash_reaches_the_log_and_returns_nonzero(tmp_path, monkeypatch):
    def crash(start_web):
        raise RuntimeError("startup failed 🚨")

    log_file = tmp_path / "lumina.log"
    monkeypatch.setattr(tray_app, "acquire_single_instance", lambda name: True)
    monkeypatch.setattr(tray_app, "get_default_log_path", lambda: log_file)
    monkeypatch.setattr(tray_app, "_run_tray", crash)
    assert tray_app.main([]) == 1
    assert "startup failed 🚨" in log_file.read_text(encoding="utf-8")


class FakeHotkeys:
    last = None

    def __init__(self, bindings, on_fail=None, on_fallback=None):
        self.bindings, self.on_fail, self.on_fallback = bindings, on_fail, on_fallback
        self.started = False
        self.stops = 0
        FakeHotkeys.last = self

    def start(self):
        self.started = True

    def stop(self):
        self.stops += 1


class MainRuntime(FakeRuntime):
    """A runtime whose start() blocks and reports the way the real one does."""

    last = None

    def __init__(self, settings, start_web=True):
        super().__init__(web_ok=False)
        self.settings = settings
        self.start_web = start_web
        self.events = []
        MainRuntime.last = self

    def start(self):
        self.events.append("start")
        # A hotkey fallback lands while this blocks, long before the icon exists.
        hk = FakeHotkeys.last
        hk.on_fallback(hk.bindings[0], SimpleNamespace(
            mods=tray_app.MOD_CONTROL | tray_app.MOD_ALT, vk=hk.bindings[0].vk))

    def shutdown(self):
        self.events.append("shutdown")


class ScriptedIcon(FakeIcon):
    """Follows pystray.Icon: run(setup) calls setup, then blocks until stop()."""

    last = None
    script = None

    def __init__(self, name, image, title, menu=None):
        super().__init__()
        self.icon = image
        self.menu = menu
        self.stopped = threading.Event()
        ScriptedIcon.last = self

    def run(self, setup=None):
        setup(self)
        assert self.visible is True
        ScriptedIcon.script(self)
        assert self.stopped.wait(5.0)

    def stop(self):
        self.stopped.set()


@pytest.fixture
def main_rig(tmp_path, monkeypatch):
    pystray = pytest.importorskip("pystray")
    import engine.runtime as runtime_mod
    from engine import settings as settings_mod

    monkeypatch.setattr(pystray, "Icon", ScriptedIcon)
    monkeypatch.setattr(runtime_mod, "LuminaRuntime", MainRuntime)
    monkeypatch.setattr(settings_mod, "default_path", lambda: tmp_path / "settings.json")
    monkeypatch.setattr(tray_app, "acquire_single_instance", lambda name: True)
    monkeypatch.setattr(tray_app, "setup_logging", lambda *a: (lambda: None))
    monkeypatch.setattr(tray_app, "GlobalHotkeys", FakeHotkeys)
    monkeypatch.setattr(tray_app, "create_stop_event", lambda name: "HANDLE")
    monkeypatch.setattr(tray_app, "close_stop_event", lambda handle: None)
    monkeypatch.setattr(tray_app, "get_autostart", lambda: False)
    monkeypatch.setattr(tray_app, "set_autostart", _forbid("set_autostart"))
    rig = SimpleNamespace(stop_fns=[], suspend=[])

    def fake_watch(on_suspend, on_resume, on_error=None):
        rig.suspend.append((on_suspend, on_resume, on_error))
        return lambda: None

    def fake_stop_watch(handle, on_stop):
        rig.stop_fns.append(on_stop)
        return lambda: None

    monkeypatch.setattr(tray_app, "watch_suspend", fake_watch)
    monkeypatch.setattr(tray_app, "watch_stop_event", fake_stop_watch)
    return rig


def _exit_via_menu(icon):
    next(i for i in icon.menu.items if i.text == "Quit")(icon)


def test_main_shows_notices_that_arrived_before_the_icon_existed(main_rig):
    seen = {}

    def script(icon):
        assert wait_for(lambda: icon.notices)
        seen["notices"] = list(icon.notices)
        _exit_via_menu(icon)

    ScriptedIcon.script = staticmethod(script)
    assert tray_app.main([]) == 0
    text = " ".join(m for _, m in seen["notices"])
    assert "Ctrl+Alt+L" in text and "Win+Alt+L" in text     # the hotkey fallback
    assert "8080" in text                                    # the web port failure


def test_main_routes_hotkeys_and_exit_through_the_runtime(main_rig):
    def script(icon):
        hk = FakeHotkeys.last
        assert hk.started
        hk.bindings[0].action()
        hk.bindings[1].action()
        assert MainRuntime.last.toggles == 1 and MainRuntime.last.preset_cycled == 1
        _exit_via_menu(icon)
        assert hk.stops >= 1 and "shutdown" in MainRuntime.last.events

    ScriptedIcon.script = staticmethod(script)
    assert tray_app.main(["--no-web"]) == 0
    assert MainRuntime.last.start_web is False


def test_main_refreshes_the_icon_through_the_runtime_change_listener(main_rig):
    def script(icon):
        rt = MainRuntime.last
        assert len(rt.listeners) == 1
        rt.power.state = "off"
        rt.listeners[0]()
        assert wait_for(lambda: icon.icon.tobytes() == make_icon("off", True).tobytes())
        _exit_via_menu(icon)

    ScriptedIcon.script = staticmethod(script)
    assert tray_app.main([]) == 0


def test_main_reports_suspend_registration_failure_in_the_tray(main_rig):
    def script(icon):
        main_rig.suspend[0][2]("registration failed (5)")
        assert wait_for(lambda: any("registration failed" in m for _, m in icon.notices))
        _exit_via_menu(icon)

    ScriptedIcon.script = staticmethod(script)
    assert tray_app.main([]) == 0


def test_stop_signal_takes_the_same_path_as_exit(main_rig):
    def script(icon):
        assert len(main_rig.stop_fns) == 1
        main_rig.stop_fns[0]()

    ScriptedIcon.script = staticmethod(script)
    assert tray_app.main([]) == 0
    assert FakeHotkeys.last.stops >= 1
    assert MainRuntime.last.events[:2] == ["start", "shutdown"]
    assert ScriptedIcon.last.stopped.is_set()


def test_a_failing_shutdown_step_does_not_skip_the_rest(main_rig, monkeypatch):
    closed = []
    monkeypatch.setattr(tray_app, "close_stop_event", lambda handle: closed.append(handle))

    def boom(self):
        raise RuntimeError("hotkey teardown failed")

    monkeypatch.setattr(FakeHotkeys, "stop", boom)
    ScriptedIcon.script = staticmethod(_exit_via_menu)
    assert tray_app.main([]) == 0
    assert "shutdown" in MainRuntime.last.events      # runtime still stopped
    assert closed == ["HANDLE"]                        # and the stop event still closed


def test_exit_process_flushes_logging_then_ends_the_process(monkeypatch):
    calls = []
    monkeypatch.setattr(tray_app.logging, "shutdown", lambda: calls.append("logging"))
    monkeypatch.setattr(tray_app.os, "_exit", lambda code: calls.append(("exit", code)))
    tray_app._exit_process(3)
    assert calls == ["logging", ("exit", 3)]

@pytest.mark.parametrize("raised, expected", [(None, 0), (0, 0), (1, 1)])
def test_main_code_maps_system_exit_to_the_process_exit_code(monkeypatch, raised, expected):
    def fake_main():
        raise SystemExit(raised)

    monkeypatch.setattr(tray_app, "main", fake_main)
    assert tray_app._main_code() == expected

# -- --stop -------------------------------------------------------------------


def test_stop_flag_signals_without_taking_the_mutex(monkeypatch):
    monkeypatch.setattr(tray_app, "acquire_single_instance", _forbid("acquire_single_instance"))
    monkeypatch.setattr(tray_app, "setup_logging", _forbid("setup_logging"))
    monkeypatch.setattr(tray_app, "stop_running_instance", lambda: 0)
    assert tray_app.main(["--stop"]) == 0


def test_stop_returns_zero_when_nothing_is_running(monkeypatch):
    monkeypatch.setattr(tray_app, "signal_stop_event", lambda name: False)
    monkeypatch.setattr(tray_app, "instance_running", lambda name: False)
    assert tray_app.stop_running_instance() == 0


def test_stop_returns_zero_once_the_instance_has_gone(monkeypatch):
    states = iter([True, True, False])
    monkeypatch.setattr(tray_app, "signal_stop_event", lambda name: True)
    monkeypatch.setattr(tray_app, "instance_running", lambda name: next(states))
    assert tray_app.stop_running_instance(timeout=2.0, poll=0.001) == 0


def test_stop_returns_nonzero_when_the_instance_will_not_leave(monkeypatch):
    monkeypatch.setattr(tray_app, "signal_stop_event", lambda name: True)
    monkeypatch.setattr(tray_app, "instance_running", lambda name: True)
    assert tray_app.stop_running_instance(timeout=0.02, poll=0.001) == 2


def test_stop_returns_nonzero_for_an_instance_that_does_not_listen(monkeypatch):
    # An older build holds the mutex but has no stop event.
    monkeypatch.setattr(tray_app, "signal_stop_event", lambda name: False)
    monkeypatch.setattr(tray_app, "instance_running", lambda name: True)
    assert tray_app.stop_running_instance(timeout=0.02, poll=0.001) == 2


_HOLDER = """
import sys
sys.path.insert(0, sys.argv[1])
from engine import winapi
assert winapi.acquire_single_instance(sys.argv[2])
handle = winapi.create_stop_event(sys.argv[3])
print("ready", flush=True)
import ctypes
winapi._kernel32().WaitForSingleObject(handle, 20000)
"""


@pytest.mark.skipif(sys.platform != "win32", reason="Win32-specific test")
def test_stop_reaches_another_process_through_real_named_objects(monkeypatch):
    # The private names are the point: the real LUMINA on this machine must never hear this.
    tag = uuid.uuid4().hex
    mutex, event = f"LuminaTestMutex_{tag}", f"LuminaTestStop_{tag}"
    monkeypatch.setattr(tray_app, "LUMINA_MUTEX", mutex)
    monkeypatch.setattr(tray_app, "LUMINA_STOP_EVENT", event)
    assert tray_app.stop_running_instance(timeout=0.1) == 0     # nothing running yet

    root = str(Path(tray_app.__file__).resolve().parent)
    child = subprocess.Popen([sys.executable, "-c", _HOLDER, root, mutex, event],
                             stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == "ready"
        assert tray_app.stop_running_instance(timeout=10.0, poll=0.02) == 0
        assert child.wait(5.0) == 0
    finally:
        child.kill()
        child.stdout.close()


@pytest.mark.skipif(sys.platform != "win32", reason="Win32-specific test")
def test_real_win32_menu_builds_from_our_items():
    # A hidden real pystray icon: it builds the HMENU but is never shown or run.
    pystray = pytest.importorskip("pystray")
    icon = pystray.Icon("LuminaTest", make_icon("on", True), "LuminaTest", menu=None)
    icon.menu = to_pystray(build_menu_model(FakeRuntime(), icon=icon))
    icon.update_menu()
    assert icon._menu_handle is not None
    hmenu, callbacks = icon._menu_handle
    assert hmenu and len(callbacks) > 9


def test_open_ui_delegates_to_window_manager(monkeypatch):
    mock_mgr = MagicMock()
    monkeypatch.setattr(tray_app, "_window_manager", mock_mgr)
    tray_app.open_ui(8080)
    mock_mgr.show.assert_called_once_with("http://localhost:8080")


def test_open_ui_signals_show_event_if_no_local_manager(monkeypatch):
    monkeypatch.setattr(tray_app, "_window_manager", None)
    mock_signal = MagicMock(return_value=True)
    monkeypatch.setattr(tray_app, "signal_show_event", mock_signal)
    tray_app.open_ui(8080)
    mock_signal.assert_called_once()
