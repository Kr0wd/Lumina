"""Fail-safe power state machine.

All public requests return immediately. A single worker thread moves the
real state (strip, audio capture, render loop) toward the latest request.
"""
import logging
import threading
import time

log = logging.getLogger(__name__)

OFF_PAYLOAD = {"on": False, "transition": 3}
LIVE_OFF = {"live": False}
LIVE_ON = {"lor": 0, "live": True}
_OFFLINE_AFTER_FAILURES = 3


def pct_to_bri(pct) -> int:
    # Integer round-half-up of pct * 2.55: float round() turns 50 % into 127.
    return max(1, min(255, (int(pct) * 255 + 50) // 100))


class PowerController:
    def __init__(self, wled, sender, capture, stream, finisher, settings,
                 is_native, on_change=None, *, settings_path=None,
                 fade_wait=0.35, retry_interval=5.0, poll_interval=5.0,
                 black_gap=0.05, offline_poll_interval=None, on_offline=None):
        self._wled, self._sender = wled, sender
        self._capture, self._stream, self._finisher = capture, stream, finisher
        self._settings = settings
        self._settings_path = settings_path
        self._is_native = is_native
        self._on_change = on_change
        self._fade_wait = fade_wait
        self._retry_interval = retry_interval
        self._poll_interval = poll_interval
        # Poll sooner while the device is unreachable, so it is found soon after it boots.
        self._offline_poll_interval = (poll_interval if offline_poll_interval is None
                                       else offline_poll_interval)
        self._on_offline = on_offline       # called (must not block) after a failed poll
        self._black_gap = black_gap

        self._cond = threading.Condition()
        self._stopped = False
        self._desired = bool(settings.power_on)
        self._suspended = False
        self._shutting = False
        self._save_pending = False
        self._poll_req = False
        self._off_pending = False                   # off post still owed to the device
        # Starting off: release a strip a crashed run may have left in live mode.
        self._release_pending = not self._desired   # {"live": False} still owed
        self._next_retry = 0.0
        self._next_poll = time.monotonic() + poll_interval
        self._last_uptime = None
        # Always start "off": if power_on, the worker runs the full _turn_on
        # sequence (strip, capture, stream) instead of claiming a state it never set up.
        self.state = "off"
        self.device_online = True
        self.wled_realtime_gamma = None             # True when WLED would gamma LUMINA frames again
        self.online_transitions = 0                 # offline<->online flips since start
        self._poll_failures = 0                     # consecutive failed polls
        self._thread = threading.Thread(target=self._run, name="lumina-power", daemon=True)
        self._thread.start()

    @property
    def desired(self) -> bool:
        """What was last asked for; `state` is what the strip has reached so far."""
        return self._desired

    # -- public requests (never block) ------------------------------------
    def request(self, on: bool):
        self._set_desired(bool(on), persist=True)
        if not on:
            self._pause_stream()

    def toggle(self):
        with self._cond:
            self._desired = not self._desired
            want = self._desired
            self._settings.power_on = want
            self._save_pending = True
            self._cond.notify_all()
        if not want:
            self._pause_stream()

    def on_suspend(self):
        with self._cond:
            self._suspended = True
            self._cond.notify_all()

    def on_resume(self):
        with self._cond:
            self._suspended = False
            self._cond.notify_all()

    def poll_device(self):
        with self._cond:
            self._poll_req = True
            self._cond.notify_all()

    def set_brightness(self, pct: int):
        pct = max(0, min(100, int(pct)))
        self._settings.brightness_pct = pct
        with self._cond:
            self._save_pending = True
            live = self._desired and self.state == "on"
            self._cond.notify_all()
        # A bri-only post relights an off strip (WLED: on = root["on"] | (bri > 0)),
        # so only post while on; otherwise _on_payload delivers it on next wake.
        if live:
            self._wled.post_async("bri", {"bri": pct_to_bri(pct)})

    def request_save(self):
        """Write the settings on the worker, the only thread that saves them."""
        with self._cond:
            self._save_pending = True
            self._cond.notify_all()

    def shutdown(self, timeout=2.0):
        """Go dark within `timeout`, then end the worker."""
        deadline = time.monotonic() + timeout
        self._safe(self._sender.send_black)
        self._pause_stream()
        with self._cond:
            self._shutting = True
        self._set_desired(False, persist=False)
        with self._cond:
            self._cond.wait_for(
                lambda: self._stopped or (self.state == "off" and not self._desired),
                max(0.0, deadline - time.monotonic()))
        self._safe(self._sender.send_black)
        self.stop(join_timeout=0.3)

    def stop(self, join_timeout=1.0):
        """End the worker without touching the lights."""
        with self._cond:
            self._stopped = True
            self._cond.notify_all()
        if threading.current_thread() is not self._thread:
            self._thread.join(join_timeout)

    # -- internals --------------------------------------------------------
    def _pause_stream(self):
        # StreamLoop.pause is a non-blocking Event.clear: safe from any thread.
        self._safe(self._stream.pause)

    def _native(self):
        try:
            return bool(self._is_native())
        except Exception:
            log.exception("power: is_native failed")
            return False

    def _set_desired(self, on, persist):
        with self._cond:
            self._desired = on
            if persist:
                self._settings.power_on = on
                self._save_pending = True
            self._cond.notify_all()

    def _set_state(self, state):
        with self._cond:
            changed = self.state != state
            self.state = state
            self._cond.notify_all()
        if changed and self._on_change is not None:
            self._safe(self._on_change, state)

    def _set_online(self, ok):
        if self.device_online != ok:
            self.device_online = ok
            self.online_transitions += 1
            if self._on_change is not None:
                self._safe(self._on_change, self.state)

    @staticmethod
    def _safe(fn, *args):
        try:
            return fn(*args)
        except Exception:
            log.exception("power: %s failed", getattr(fn, "__name__", fn))
            return None

    def _wait_interruptible(self, secs):
        """Sleep up to secs; True if an On request or stop interrupted it."""
        with self._cond:
            return self._cond.wait_for(lambda: self._stopped or self._desired, secs)

    def _nap(self, secs):
        with self._cond:
            self._cond.wait_for(lambda: self._stopped, secs)

    def _on_payload(self):
        return {"on": True, "transition": 5,
                "bri": pct_to_bri(self._settings.brightness_pct)}

    def _work_due(self):
        now = time.monotonic()
        if self._save_pending or self._poll_req or now >= self._next_poll:
            return True
        if self._suspended and not self._shutting:
            return self.state == "on"
        if self._desired and self.state != "on":
            return True
        if not self._desired and self.state != "off":
            return True
        return (not self._desired and (self._off_pending or self._release_pending)
                and now >= self._next_retry)

    def _wait_timeout(self):
        now = time.monotonic()
        t = self._next_poll - now
        if not self._desired and (not self._suspended or self._shutting) and (
                self._off_pending or self._release_pending):
            t = min(t, self._next_retry - now)
        return max(0.0, t)

    def _run(self):
        while True:
            with self._cond:
                while not self._stopped and not self._work_due():
                    self._cond.wait(self._wait_timeout())
                if self._stopped:
                    save, self._save_pending = self._save_pending, False
                    break
            try:
                self._step()
            except Exception:
                log.exception("power worker step failed")
                self._nap(0.2)
        if save:
            self._safe(self._settings.save, self._settings_path)

    def _step(self):
        with self._cond:
            want = self._desired
            susp = self._suspended and not self._shutting
            save, pollreq = self._save_pending, self._poll_req
            self._save_pending = self._poll_req = False
        if save:
            self._safe(self._settings.save, self._settings_path)
        if susp:
            if self.state == "on":
                self._sleep()
        elif want and self.state != "on":
            self._turn_on()
        elif not want and self.state != "off":
            self._turn_off()
        elif (not want and (self._off_pending or self._release_pending)
              and time.monotonic() >= self._next_retry):
            self._retry_off()
        if pollreq or time.monotonic() >= self._next_poll:
            self._next_poll = time.monotonic() + self._poll_interval
            if self.state in ("on", "off") and not susp:
                self._do_poll()
            if not self.device_online:
                self._next_poll = min(self._next_poll,
                                      time.monotonic() + self._offline_poll_interval)

    def _handshake(self):
        """Post on + brightness (+ live handshake unless native). True if all landed."""
        ok = bool(self._wled.post_state(self._on_payload()))
        if ok and not self._native():
            ok = bool(self._wled.post_state(dict(LIVE_ON)))
        self._set_online(ok)
        if ok:
            self._check_realtime_gamma()
        return ok

    def _check_realtime_gamma(self):
        """LUMINA applies gamma 2.4 itself; WLED's realtime gamma on top would apply it twice."""
        if self.wled_realtime_gamma is not None or not hasattr(self._wled, "get_cfg"):
            return
        cfg = self._wled.get_cfg()
        live = (cfg or {}).get("if", {}).get("live", {}) if isinstance(cfg, dict) else {}
        if "no-gc" in live:
            self.wled_realtime_gamma = not live["no-gc"]
            if self.wled_realtime_gamma:
                log.warning("WLED realtime gamma is ON: LUMINA frames are gamma-corrected twice "
                            "(turn on 'Disable gamma correction for realtime' in WLED LED settings)")

    def _turn_on(self):
        if self._stopped:
            return
        self._set_state("waking")
        # Device posts first, but an unreachable device never blocks audio/render.
        ok = bool(self._wled.post_state(self._on_payload()))
        self._set_online(ok)
        if self._stopped:
            return
        self._safe(self._capture.start)
        if ok and not self._native():
            self._set_online(bool(self._wled.post_state(dict(LIVE_ON))))
        self._safe(self._finisher.start_fade_in)
        self._safe(self._stream.resume)
        self._off_pending = self._release_pending = False
        self._set_state("on")

    def _turn_off(self):
        self._set_state("fading")
        if not self._stream.paused:
            self._pause_stream()
        ok = bool(self._wled.post_state(dict(OFF_PAYLOAD)))
        self._set_online(ok)
        self._safe(self._capture.stop)
        if ok:
            self._off_pending = False
            self._finish_off()
            return
        # Device unreachable: go dark ourselves and keep retrying the off post.
        for i in range(3):
            self._safe(self._sender.send_black)
            if i < 2 and self._wait_interruptible(self._black_gap):
                break
        self._off_pending = True
        self._release_pending = False
        self._next_retry = time.monotonic() + self._retry_interval
        if not self._desired:
            self._set_state("off")

    def _finish_off(self):
        """Wait out the fade, then release live mode. Aborts if On is requested."""
        if self._wait_interruptible(self._fade_wait):
            return
        # Re-assert off: an async bri post still in flight could have relit the
        # strip during the fade. This stays ahead of the live release.
        self._wled.post_state(dict(OFF_PAYLOAD))
        ok = bool(self._wled.post_state(dict(LIVE_OFF)))
        self._set_online(ok)
        self._release_pending = not ok
        self._next_retry = time.monotonic() + self._retry_interval
        self._set_state("off")

    def _retry_off(self):
        self._next_retry = time.monotonic() + self._retry_interval
        if self._off_pending:
            ok = bool(self._wled.post_state(dict(OFF_PAYLOAD)))
            self._set_online(ok)
            if not ok:
                self._safe(self._sender.send_black)
                return
            self._off_pending = False
            self._finish_off()
        elif self._release_pending:
            ok = bool(self._wled.post_state(dict(LIVE_OFF)))
            self._set_online(ok)
            self._release_pending = not ok

    def _sleep(self):
        self._pause_stream()
        self._safe(self._capture.stop)
        for i in range(3):
            self._safe(self._sender.send_black)
            if i < 2:
                self._nap(self._black_gap)
        if self._native():
            # On-chip effect keeps running regardless of DDP; switch the strip off.
            self._safe(self._wled.post_state, dict(OFF_PAYLOAD))
        self._set_state("sleep")

    def _do_poll(self):
        info = self._wled.get_info()
        if info is None:
            # One missed poll is normal on a busy ESP32; only a streak means offline.
            self._poll_failures += 1
            if self._poll_failures < _OFFLINE_AFTER_FAILURES:
                self._next_poll = min(self._next_poll,
                                      time.monotonic() + self._offline_poll_interval)
                return
            self._set_online(False)
            if self._on_offline is not None:
                self._safe(self._on_offline)
            return
        self._poll_failures = 0
        up = info.get("uptime")
        up = up if isinstance(up, (int, float)) and not isinstance(up, bool) else None
        rebooted = up is not None and self._last_uptime is not None and up < self._last_uptime
        returned = not self.device_online
        if up is not None:
            self._last_uptime = up
        if rebooted or returned:
            if self.state == "on":
                self._handshake()
            else:
                # A rebooted WLED comes up lit; push it back off.
                self._off_pending = True
                self._next_retry = 0.0
                self._set_online(True)
        else:
            self._set_online(True)
