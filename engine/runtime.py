"""Wires the engine modules and app.py's MusicEngine/WebStation into one running LUMINA.

Threads: LoopbackCapture (audio), lumina-stream (render), lumina-power (state machine) and
lumina-asyncio (web server, telemetry, track monitor and the 25 Hz housekeeping tick).
PowerController alone starts and stops capture and streaming; start() never touches them.
"""
import asyncio
import logging
import ipaddress
import math
import socket
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
import time

import numpy as np

from engine.audio import BlockWorker, LoopbackCapture
from engine.audiosync import AudioSyncSender
from engine.config import WLED_HOST
from engine.security import bind_host
from engine.config_manager import get_config_manager
from engine.dsp import DspEngine
from engine.patterns import PatternRenderer
from engine.pipeline import FrameFinisher
from engine.power import LIVE_ON, PowerController, pct_to_bri
from engine.renderer import MODE_PRESETS, NATIVE_PRESETS, Renderer, StreamLoop, resolve_preset
from engine.settings import Settings
from engine.transport import DdpSender, WledClient
from engine.wled_bridge import LivePreview, LiveViewSocket

log = logging.getLogger(__name__)

NATIVE_GROUP = "native"
DEFAULT_GROUP = "beat"
_HISTORY_SAMPLES = 2048
_TICK_S = 0.04
_BRI_MIN_INTERVAL_S = 0.1
_SAVE_DELAY_S = 0.5
_WEB_READY_TIMEOUT_S = 5.0
_WEB_SHUTDOWN_TIMEOUT_S = 0.5
_ASYNC_JOIN_TIMEOUT_S = 3.0
_SENSITIVITY_RANGE = (0.5, 2.5)
_STATS_INTERVAL_S = 60.0
_WLED_MDNS = "wled.local"           # found by name when the configured IP stops answering
_ONLINE_POLL_S = 10.0
_OFFLINE_POLL_S = 3.0
_SCAN_TIMEOUT_S = 0.4
_RESOLVE_WAIT_S = 2.0
_SCAN_EVERY_S = 30.0               # a /24 sweep is 253 requests: not on every 3 s poll
_TRANSIENT_MODES = frozenset()     # modes the panel picks that are never saved


class WledFacade:
    """What WebStation expects of its `ble` argument, backed by the power controller."""

    client = None

    def __init__(self, runtime: "LuminaRuntime"):
        self._rt = runtime

    @property
    def is_connected(self) -> bool:
        power = self._rt.power
        return power is not None and bool(power.device_online)

    @property
    def power_off_sent(self) -> bool:
        power = self._rt.power
        return power is None or power.state == "off"

    def request_power_on(self) -> None:
        self._rt.request_power_on()

    def request_power_off(self) -> None:
        self._rt.request_power_off()

    @property
    def host(self) -> str:
        return self._rt.wled_host

    def reconnect(self) -> None:
        self._rt.reconnect()

    def set_host(self, host) -> bool:
        return self._rt.set_wled_host(host)


class LuminaRuntime:
    def __init__(self, settings: Settings, start_web: bool = True, *, app_module=None,
                 settings_path=None, web_port: int = 8080, web_host=None,
                 wled=None, sender=None, capture_backend=None, power_options=None,
                 audio_sync=None, preview=None):
        if app_module is None:
            import app as app_module        # tray launch; app.py itself always passes its module
        self._app = app_module
        self.settings = settings
        self.start_web = start_web
        self.web_port = web_port
        self.web_host = web_host or bind_host()
        self.web_ok = False
        self._settings_path = settings_path
        self._power_options = dict(power_options or {})

        self.db = app_module.TrackDatabase()
        self.engine = app_module.MusicEngine(self.db)
        self.engine.zones_ignore_master = True      # WLED bri is the only master brightness
        self.dsp = DspEngine()
        self.finisher = FrameFinisher()
        self.wled = wled if wled is not None else WledClient()
        self.sender = sender if sender is not None else DdpSender()
        self.audio_sync = audio_sync if audio_sync is not None else AudioSyncSender()
        self.renderer = Renderer(self.engine, self.dsp, PatternRenderer.default(), self.finisher)
        self.stream = StreamLoop(self.renderer, self.sender)
        self.stream.pause()
        if preview is not None:
            self.preview = preview
        elif wled is None:      # the real strip: WLED 16 answers /json/live with 501
            self.preview = LiveViewSocket(WLED_HOST)
        else:                   # an injected client (tests) is polled directly
            self.preview = LivePreview(lambda: self.wled.get_live())
        self.engine.strip_source = lambda: self.strip_frame_and_kind()[0]
        self.engine.strip_frame_and_kind = self.strip_frame_and_kind
        self.engine.strip_state = self.strip_state
        self.audio_worker = BlockWorker(self._on_audio_block)   # DSP off the capture thread
        self.capture = LoopbackCapture(self.audio_worker.submit, backend=capture_backend)
        self.facade = WledFacade(self)
        self.wled_host = WLED_HOST
        # Only the real strip is rediscovered; injected test clients keep their host.
        self._discoverable = wled is None and sender is None
        self._discover_lock = threading.Lock()
        self._discovering = False
        self._next_scan = 0.0
        self.power: PowerController | None = None
        self.mpris = None

        self._history = np.zeros(_HISTORY_SAMPLES, dtype=np.float32)
        self._group_lock = threading.Lock()
        self._lifecycle_lock = threading.Lock()
        self._closing = False
        self._started = False
        self._async_thread: threading.Thread | None = None
        self._async_loop = None
        self._async_stop = None
        self._web_ready = threading.Event()

        self._native_sent = None        # (fx, sx, ix, pal) last posted since this wake
        self._live_owed = False         # a native wake skipped the live handshake
        self._was_online = True
        self._last_bri_at = -1e9
        self._dirty_at = None
        self._failing_steps = set()     # tick steps already logged, until they recover
        self._next_stats_at = None
        self._listeners = []
        self._restore()

    # -- startup restore ------------------------------------------------------------
    def _restore(self) -> None:
        s, engine = self.settings, self.engine
        engine.set_palette(s.palette_key)
        engine.sensitivity = s.sensitivity
        self._applied_pct = max(0, min(100, int(s.brightness_pct)))
        engine.master_brightness = self._applied_pct / 100.0
        engine.power_on = bool(s.power_on)
        if s.mode_group not in self._groups():
            s.mode_group = DEFAULT_GROUP
        saved_fx = s.wled_fx
        engine.speed_multiplier = s.speed
        engine.custom_color[:] = s.solid_rgb
        self._apply_preset(s.mode_group, self._preset_index(s.mode_group))
        if (s.mode_group == NATIVE_GROUP and saved_fx >= 0 and not s.custom_mode
                and saved_fx != engine.wled_native_fx):
            try:
                names = dict(NATIVE_PRESETS)
                engine.set_wled_effect(saved_fx, names.get(saved_fx))
                s.wled_fx = saved_fx
            except Exception:
                log.exception("saved WLED effect %r could not be restored", saved_fx)
                s.wled_fx = -1
        if s.custom_mode:
            try:
                engine.set_mode(s.custom_mode)
                s.wled_fx = -1
            except Exception:
                log.exception("saved mode %r could not be restored", s.custom_mode)
                s.custom_mode = ""
        if s.palette_key != engine.palette_key:     # an unknown key that set_palette ignored
            s.palette_key = engine.palette_key
            self._mark_dirty()
        self._note_engine_values()

    # -- change listeners -----------------------------------------------------------
    def add_change_listener(self, listener) -> None:
        """listener() runs on whichever thread made the change, so it must not block."""
        self._listeners.append(listener)

    def _notify_change(self) -> None:
        for listener in tuple(self._listeners):
            try:
                listener()
            except Exception:
                log.exception("change listener failed")

    # -- modes and user settings ----------------------------------------------------
    @property
    def active_mode_group(self) -> str | None:
        """The group to show as selected; None while the panel has chosen something else."""
        s = self.settings
        return None if s.custom_mode else s.mode_group

    @staticmethod
    def _groups() -> dict:
        return {**MODE_PRESETS, NATIVE_GROUP: NATIVE_PRESETS}

    def _preset_index(self, group: str) -> int:
        i = self.settings.preset_index.get(group, 0)
        if not isinstance(i, int) or isinstance(i, bool):
            i = 0
        return i % len(self._groups()[group])

    def _apply_preset(self, group: str, index: int) -> None:
        preset = self._groups()[group][index]
        if group == NATIVE_GROUP:
            self.engine.set_wled_effect(preset[0], preset[1])
            self.settings.wled_fx = int(preset[0])
        else:
            self.engine.set_mode(preset)
            self.settings.wled_fx = -1
        self._seen_mode = self._mode_signature()

    def _mode_signature(self) -> tuple:
        engine = self.engine
        return (engine.mode, engine.wled_native_fx)

    def set_mode_group(self, group: str) -> None:
        if group not in self._groups():
            raise ValueError(f"unknown mode group: {group!r}")
        with self._group_lock:
            self.settings.mode_group = group
            self.settings.custom_mode = ""
            self._apply_preset(group, self._preset_index(group))
        self._mark_dirty()
        self._notify_change()

    def next_preset(self) -> None:
        with self._group_lock:
            group = self.settings.mode_group
            index = (self._preset_index(group) + 1) % len(self._groups()[group])
            # A new dict, because the power worker may be serializing the old one.
            self.settings.preset_index = {**self.settings.preset_index, group: index}
            self.settings.custom_mode = ""
            self._apply_preset(group, index)
        self._mark_dirty()
        self._notify_change()

    def set_palette(self, key: str) -> None:
        self.engine.set_palette(key)
        self.settings.palette_key = self.engine.palette_key
        self._mark_dirty()
        self._notify_change()

    def set_sensitivity(self, value: float) -> None:
        lo, hi = _SENSITIVITY_RANGE
        value = max(lo, min(hi, float(value)))
        self.engine.sensitivity = value
        self.settings.sensitivity = value
        self._mark_dirty()
        self._notify_change()

    def note_autostart(self, enabled: bool) -> None:
        self.settings.autostart = bool(enabled)
        self._mark_dirty()
        self._notify_change()

    def _mark_dirty(self) -> None:
        if self._dirty_at is None:
            self._dirty_at = time.monotonic()

    # -- power ----------------------------------------------------------------------
    @property
    def power_desired(self) -> bool:
        """What the user asked for. PowerController.state lags it, and reads "sleep" in sleep."""
        power = self.power
        return power.desired if power is not None else bool(self.settings.power_on)

    def toggle_power(self) -> None:
        """Tray and hotkey toggle, so they share the closing check and the re-wake."""
        if self.power is None or self._closing:
            return
        if self.power.desired:
            self.request_power_off()
        else:
            self.request_power_on()

    def on_suspend(self) -> None:
        power = self.power
        if power is not None and not self._closing:
            power.on_suspend()

    def on_resume(self) -> None:
        power = self.power
        if power is not None and not self._closing:
            power.on_resume()

    def request_power_on(self) -> None:
        power = self.power
        if power is None or self._closing:
            return
        already_on = power.state == "on"
        power.request(True)
        if already_on:
            # The strip may have been switched off or rebooted from outside: repeat the wake
            # posts, and let the next tick send the native effect again.
            self.wled.post_async("wake", {"on": True, "transition": 5,
                                          "bri": pct_to_bri(self.settings.brightness_pct)})
            self._native_sent = None
            if self.engine.wled_native_fx is None:
                self.wled.post_async("native", dict(LIVE_ON))
        self._notify_change()

    def reconnect(self) -> None:
        """Probe the strip now; a failed probe starts discovery."""
        if self.power is not None and not self._closing:
            self.power.poll_device()

    def _discover(self) -> None:
        """Look for the strip at the configured IP and at wled.local, off the power worker."""
        with self._discover_lock:
            if self._discovering or self._closing:
                return
            self._discovering = True
        threading.Thread(target=self._discover_run, name="lumina-wled-discover",
                         daemon=True).start()

    @staticmethod
    def _is_wled(ip: str, timeout: float = 1.0) -> bool:
        info = WledClient(ip, timeout=timeout).get_info()
        return info is not None and (info.get("brand") == "WLED" or "leds" in info)

    def _discover_run(self) -> None:
        try:
            for name in (WLED_HOST, _WLED_MDNS):
                if self._closing:
                    return
                ip = self._resolve(name)
                if ip is not None and ip != self.wled_host and self._is_wled(ip):
                    self._set_wled_host(ip, persist=True)
                    return
            if time.monotonic() >= self._next_scan and not self._closing:
                self._next_scan = time.monotonic() + _SCAN_EVERY_S
                ip = self._scan_subnet()
                if ip is not None and ip != self.wled_host:
                    self._set_wled_host(ip, persist=True)
        except Exception:
            log.exception("WLED discovery failed")
        finally:
            with self._discover_lock:
                self._discovering = False

    @staticmethod
    def _resolve(name: str, wait: float = _RESOLVE_WAIT_S) -> str | None:
        """IPv4 for name, or None. A missing .local name blocks ~30 s on Windows: stop waiting
        after `wait` and let the lookup thread finish on its own."""
        out = []

        def lookup():
            try:
                out.append(socket.getaddrinfo(name, 80, socket.AF_INET)[0][4][0])
            except (OSError, UnicodeError, IndexError):
                pass
        t = threading.Thread(target=lookup, name="lumina-resolve", daemon=True)
        t.start()
        t.join(wait)
        return out[0] if out else None

    def _scan_subnet(self) -> str | None:
        """GET /json/info on every host of this PC's /24 at once; the first WLED wins."""
        try:    # UDP connect sends nothing; it only picks the LAN interface's address
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect((self.wled_host, 80))
                local = s.getsockname()[0]
        except OSError:
            local = self.wled_host
        net = ipaddress.ip_network(f"{local}/24", strict=False)
        hosts = [str(h) for h in net.hosts() if str(h) != local]
        with ThreadPoolExecutor(max_workers=64, thread_name_prefix="lumina-scan") as pool:
            futures = {pool.submit(self._is_wled, h, _SCAN_TIMEOUT_S): h for h in hosts}
            for fut in as_completed(futures):
                if fut.result():
                    for other in futures:
                        other.cancel()
                    return futures[fut]
        return None

    def set_wled_host(self, host) -> bool:
        """Manual IP from the panel: validate, save, retarget, reconnect."""
        try:
            ip = str(ipaddress.IPv4Address(str(host).strip()))
        except ValueError:
            return False
        self._set_wled_host(ip, persist=True)
        return True

    def _set_wled_host(self, ip: str, persist: bool = False) -> None:
        if self._closing:
            return
        log.info("WLED target %s (was %s)", ip, self.wled_host)
        self.wled_host = ip
        self.wled.set_host(ip)
        self.sender.set_host(ip)
        update = getattr(self.preview, "update_host", None)
        if update is not None:
            update(ip)
        if persist:
            try:
                get_config_manager().update(wled_host=ip)
            except Exception:
                log.exception("could not save WLED host")
        self.reconnect()        # handshake and re-sync the new address now
        self._notify_change()

    def request_power_off(self) -> None:
        power = self.power
        if power is not None and not self._closing:
            power.request(False)
            self._notify_change()

    def _handshake_is_native(self) -> bool:
        """Answer the power worker's is_native, and note that the strip was just re-woken.

        It asks during every wake and handshake, including a reboot that device_online never
        showed, so the strip may have lost the seg payload and the live handshake is skipped.
        """
        native = self.engine.wled_native_fx is not None
        self._live_owed = native
        self._native_sent = None
        return native

    def _on_power_change(self, state: str) -> None:
        self.engine.power_on = state in ("on", "waking")
        if state == "waking":
            self.renderer.reset_transition()
        self._notify_change()

    # -- panel strip ----------------------------------------------------------------
    def _native_showing(self) -> bool:
        return (self.engine.wled_native_fx is not None
                and self.power is not None and self.power.state == "on")

    def strip_state(self):
        """(frame, kind, seq, age_s) from one read, so a frame is never mislabelled.

        "duty" is the exact frame handed to the DDP sender; "wled" is the strip's own live
        view, which is approximate. seq and age_s are None when there is no frame.
        """
        info = self.stream.latest_info()
        if info is not None:
            return info[0], "duty", info[1], info[2]
        if self._native_showing():
            info = self.preview.latest_info()
            if info is not None:
                return info[0], "wled", info[1], info[2]
            return None, "wled", None, None
        return None, "duty", None, None

    def strip_frame_and_kind(self):
        frame, kind = self.strip_state()[:2]
        return frame, kind

    def _sync_preview(self) -> None:
        # No visible panel, no live-view socket: nobody would see the frames.
        visible = getattr(self.engine, "ui_visible", None)
        self.preview.set_active(self._native_showing() and (visible is None or bool(visible())))

    # -- audio thread ---------------------------------------------------------------
    def _on_audio_block(self, block: np.ndarray) -> None:
        self.dsp.process(block)
        h = self._history
        n = min(block.shape[0], h.shape[0])
        h[:-n] = h[n:]
        h[-n:] = block[-n:]
        self.engine.process_frame(h)
        self._bridge_safety()   # process_frame's legacy limiter just overwrote the telemetry
        if self.engine.wled_native_fx is not None and self.power is not None and self.power.state == "on":
            self.audio_sync.send(self.dsp.latest, self.engine.spectrum_bins)

    # -- housekeeping tick ----------------------------------------------------------
    def _tick(self, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        self._run_step("safety bridge", self._bridge_safety)
        self._run_step("brightness sync", self._sync_brightness, now)
        self._run_step("native sync", self._sync_native)
        self._run_step("live preview", self._sync_preview)
        self._run_step("settings sync", self._sync_settings)
        self._run_step("stats log", self._log_stats, now)

    def _run_step(self, name: str, step, *args) -> None:
        """Keep one failing step from stopping the rest; log each failure episode once."""
        try:
            step(*args)
        except Exception:
            if name not in self._failing_steps:
                self._failing_steps.add(name)
                log.exception("runtime tick: %s failed", name)
        else:
            self._failing_steps.discard(name)

    def _bridge_safety(self) -> None:
        safety, fin = self.engine.safety, self.finisher
        safety.anti_strobe_active = fin.anti_strobe_active
        safety.circadian_active = fin.circadian_active
        safety.melanopic_attenuation = fin.melanopic_attenuation

    def _sync_brightness(self, now: float) -> None:
        level = float(self.engine.master_brightness)
        if not math.isfinite(level):        # JSON NaN or Infinity from the web panel
            self.engine.master_brightness = self._applied_pct / 100.0
            return
        pct = int(round(level * 100.0))
        if pct != self._applied_pct:
            # Rate-limited, not delayed: a slider drag dims live, and the last value lands.
            if now - self._last_bri_at >= _BRI_MIN_INTERVAL_S:
                self._last_bri_at = now
                clamped = max(0, min(100, pct))
                if clamped != pct:
                    self.engine.master_brightness = clamped / 100.0
                self._applied_pct = clamped
                self.power.set_brightness(clamped)
                self._notify_change()
        elif self.settings.brightness_pct != self._applied_pct:
            # Changed through power.set_brightness directly: only the telemetry is behind.
            self._applied_pct = self.settings.brightness_pct
            self.engine.master_brightness = self._applied_pct / 100.0
            self._notify_change()

    def _sync_native(self) -> None:
        engine, power = self.engine, self.power
        online = bool(power.device_online)
        if power.state != "on" or (online and not self._was_online):
            self._native_sent = None    # the strip may have lost it: send again when it is back
        self._was_online = online
        if power.state != "on":
            return
        fx = engine.wled_native_fx
        if fx is not None:
            sig = (fx, engine.wled_native_speed, engine.wled_native_intensity,
                   engine.wled_native_pal)
            if sig != self._native_sent:
                self._native_sent = sig
                # One key for seg and resume, so a queued seg post can't land after a resume.
                self.wled.post_async("native", {
                    "on": True, "live": False,
                    "bri": pct_to_bri(self.settings.brightness_pct),
                    "seg": [{"id": 0, "fx": sig[0], "sx": sig[1], "ix": sig[2], "pal": sig[3]}],
                })
        elif self._native_sent is not None or self._live_owed:
            self._native_sent = None
            self._live_owed = False
            self.wled.post_async("native", dict(LIVE_ON))

    def _note_engine_values(self) -> None:
        """Remember the engine's values, so that only later changes count as user changes."""
        engine = self.engine
        self._seen_sensitivity = engine.sensitivity
        self._seen_palette = engine.palette_key
        self._seen_mode = self._mode_signature()
        self._seen_speed = engine.speed_multiplier
        self._seen_color = self._engine_color()

    def _engine_color(self) -> list:
        return [int(c) for c in self.engine.custom_color]

    def _adopt_engine_changes(self) -> None:
        """Copy what the web panel wrote on the engine into the settings."""
        s, engine = self.settings, self.engine
        changed = False
        if engine.sensitivity != self._seen_sensitivity:
            self._seen_sensitivity = s.sensitivity = engine.sensitivity
            changed = True
        if engine.palette_key != self._seen_palette:
            self._seen_palette = s.palette_key = engine.palette_key
            changed = True
        if engine.speed_multiplier != self._seen_speed:
            self._seen_speed = s.speed = float(engine.speed_multiplier)
            changed = True
        # A diagnostic test colour (and the solid mode it shows in) is never saved;
        # the engine restores the user's colour when the test ends.
        testing = bool(getattr(engine, "color_test_active", False))
        color = self._engine_color()
        if color != self._seen_color and not testing:
            self._seen_color = color
            s.solid_rgb = color
            changed = True
        with self._group_lock:
            signature = self._mode_signature()
            if signature != self._seen_mode and not testing:
                self._seen_mode = signature
                self._adopt_mode(*signature)
                changed = True
        if changed:
            self._mark_dirty()
            self._notify_change()

    def _adopt_mode(self, mode: str, native_fx) -> None:
        s = self.settings
        s.wled_fx = -1 if native_fx is None else int(native_fx)
        if native_fx is not None:
            s.mode_group, s.custom_mode = NATIVE_GROUP, ""
            for index, (fx, _name) in enumerate(NATIVE_PRESETS):
                if fx == native_fx:
                    s.preset_index = {**s.preset_index, NATIVE_GROUP: index}
            return
        if mode in _TRANSIENT_MODES:
            return
        if self.engine.hardware_pattern_idx is None:
            effect = resolve_preset(mode)
            for group, presets in MODE_PRESETS.items():
                if effect in presets:
                    s.mode_group, s.custom_mode = group, ""
                    s.preset_index = {**s.preset_index, group: presets.index(effect)}
                    return
        s.custom_mode = mode

    def _apply_track_change(self, meta: dict) -> None:
        """A saved track profile changes the engine for this song, not the user's settings."""
        self._adopt_engine_changes()    # a panel change no tick has seen yet is still the user's
        self.engine.on_track_change(meta.get("title", ""), meta.get("artist", ""),
                                    meta.get("album", ""), meta.get("profile"))
        with self._group_lock:
            self._note_engine_values()

    def _sync_settings(self) -> None:
        self._adopt_engine_changes()
        dirty_at = self._dirty_at
        if dirty_at is not None and time.monotonic() - dirty_at >= _SAVE_DELAY_S:
            self._dirty_at = None
            self.power.request_save()

    def _log_stats(self, now: float) -> None:
        if self._next_stats_at is None:
            self._next_stats_at = now + _STATS_INTERVAL_S
        elif now >= self._next_stats_at:
            self._next_stats_at = now + _STATS_INTERVAL_S
            self._write_stats()

    def _write_stats(self) -> None:
        st = self.stats()
        log.info("stats fps=%.1f p99_ms=%.2f late_frames=%d underruns=%d restarts=%d ddp_errors=%d "
                 "audio_dropped=%d audio_cb_p99_ms=%.3f dsp_p99_ms=%.2f online_flips=%d state=%s online=%s web_ok=%s device=%r mode=%s native_fx=%s",
                 st["fps"], st["p99_ms"], st["late_frames"], st["underruns"], st["restarts"],
                 st["ddp_errors"], st["audio_dropped"], st["audio_cb_p99_ms"], st["dsp_p99_ms"],
                 st["online_flips"], st["state"], st["device_online"], st["web_ok"],
                 st["device_name"], st["mode"], st["wled_native_fx"])

    # -- lifecycle ------------------------------------------------------------------
    def start(self) -> None:
        with self._lifecycle_lock:
            if self._started or self._closing:
                return
            self._started = True
            self.mpris = self._app.MPRISTracker(self.db, on_cover_extracted=self._on_cover)
            self.stream.start()     # paused until the power worker's wake sequence resumes it
            if self._discoverable:  # start on the last address that answered as WLED
                try:
                    saved = str(ipaddress.IPv4Address(get_config_manager().config.wled_host))
                except Exception:
                    saved = WLED_HOST
                if saved != self.wled_host:
                    self._set_wled_host(saved)
            self.power = PowerController(
                self.wled, self.sender, self.capture, self.stream, self.finisher, self.settings,
                self._handshake_is_native, self._on_power_change,
                settings_path=self._settings_path,
                **{"poll_interval": _ONLINE_POLL_S, "offline_poll_interval": _OFFLINE_POLL_S,
                   "on_offline": self._discover if self._discoverable else None,
                   **self._power_options})
            self._async_thread = threading.Thread(
                target=self._async_main, name="lumina-asyncio", daemon=True)
            self._async_thread.start()
        self._web_ready.wait(_WEB_READY_TIMEOUT_S)

    def shutdown(self) -> None:
        with self._lifecycle_lock:
            if self._closing:
                return
            self._closing = True
        if self._started:
            self._run_step("stats log", self._write_stats)
        if self.power is not None:
            if self._dirty_at is not None:
                self._dirty_at = None
                self.power.request_save()
            self.power.shutdown()
        self.preview.stop()
        self.stream.stop()
        self.capture.stop()
        self.audio_worker.stop()
        self._stop_async()
        if self.mpris is not None:
            stop = getattr(self.mpris, "stop", None)
            if stop is not None:
                stop()
            else:
                self.mpris.running = False
        self.wled.stop()
        self.sender.close()
        self.audio_sync.close()

    def _stop_async(self) -> None:
        loop, stop, thread = self._async_loop, self._async_stop, self._async_thread
        if loop is not None and stop is not None:
            try:
                loop.call_soon_threadsafe(stop.set)
            except RuntimeError:
                pass                # the loop already ended
        if thread is not None:
            thread.join(_ASYNC_JOIN_TIMEOUT_S)

    def stats(self) -> dict:
        power = self.power
        return {
            **self.stream.stats(),
            "state": power.state if power is not None else "off",
            "device_online": bool(power.device_online) if power is not None else False,
            "online_flips": power.online_transitions if power is not None else 0,
            "web_ok": self.web_ok,
            **self.audio_worker.stats(),
            "underruns": self.capture.underruns,
            "restarts": self.capture.restarts,
            "device_name": self.capture.device_name,
            "ddp_errors": self.sender.errors,
            "mode": self.engine.mode,
            "wled_native_fx": self.engine.wled_native_fx,
        }

    def _on_cover(self, palette) -> None:
        engine = self.engine
        if engine.album_sync_enabled or engine.palette_key == "album":
            engine.palette = palette
            engine.palette_key = "album"

    # -- lumina-asyncio thread ------------------------------------------------------
    def _async_main(self) -> None:
        try:
            asyncio.run(self._serve())
        except Exception:
            log.exception("lumina-asyncio ended unexpectedly")
        finally:
            self._web_ready.set()

    async def _serve(self) -> None:
        self._async_loop = asyncio.get_running_loop()
        self._async_stop = asyncio.Event()
        if self._closing:
            self._web_ready.set()
            return
        tasks = [asyncio.create_task(self._tick_loop()),
                 asyncio.create_task(self._track_monitor())]
        runner = None
        try:
            if self.start_web:
                runner, station = await self._start_web()
                if self.web_ok:
                    tasks.append(asyncio.create_task(self._broadcast(station)))
            self._web_ready.set()
            await self._async_stop.wait()
        finally:
            self._web_ready.set()
            self.web_ok = False
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if runner is not None:
                await runner.cleanup()

    async def _start_web(self):
        from aiohttp import web

        station = self._app.WebStation(self.engine, self.mpris, self.facade, self.db)
        runner = web.AppRunner(station.app, shutdown_timeout=_WEB_SHUTDOWN_TIMEOUT_S,
                               handle_signals=False)
        await runner.setup()
        try:
            await web.TCPSite(runner, self.web_host, self.web_port).start()
            self.web_ok = True
            try:    # "localhost" resolves to ::1 first: answer there too, or each load waits ~2 s
                await web.TCPSite(runner, "::1", self.web_port).start()
            except OSError as exc:
                log.info("web panel not listening on ::1: %s", exc)
        except OSError as exc:
            log.warning("web panel unavailable on port %s: %s", self.web_port, exc)
        return runner, station

    async def _tick_loop(self) -> None:
        while True:
            self._tick()
            await asyncio.sleep(_TICK_S)

    async def _broadcast(self, station) -> None:
        while True:
            try:
                await station.broadcast_loop()
            except Exception:
                log.exception("telemetry broadcast failed; restarting")
                await asyncio.sleep(1.0)

    async def _track_monitor(self) -> None:
        engine, last_id, logged = self.engine, "", False
        while True:
            try:
                meta = self.mpris.get_metadata()
                curr_id = f"{meta.get('artist')} - {meta.get('title')}"
                if curr_id != last_id and meta.get("title") != "No music detected":
                    self._apply_track_change(meta)
                    last_id = curr_id
            except Exception:
                if not logged:
                    logged = True
                    log.exception("track monitor failed")
            await asyncio.sleep(1.0)
