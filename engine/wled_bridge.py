"""WLED live preview: polled /json/live and the websocket live view.

The DDP stream itself is engine.transport.DdpSender. This module captures
WLED's on-chip live preview frames via WebSocket (ws://<host>/ws) so the 148-LED virtual canvas
remains continuously illuminated even during native WLED effect modes.
"""
from __future__ import annotations

import asyncio
import logging
import threading
import time
from typing import Callable, Optional

import aiohttp

from engine.config import NUM_LEDS, WLED_HOST

log = logging.getLogger(__name__)

_BACKOFF_START_S = 0.5
_BACKOFF_MAX_S = 5.0
_STOP_JOIN_S = 1.0
_MAX_AGE_S = 1.0
_WS_CONNECT_S = 3.0
_WS_SILENT_S = 3.0
_WS_STEP_S = 0.05

# --- Frame Parsers --------------------------------------------------------------

def parse_live(payload) -> Optional[bytes]:
    """WLED /json/live -> NUM_LEDS * 3 RGB bytes, or None when unusable."""
    if not isinstance(payload, dict):
        return None
    leds = payload.get("leds")
    if not isinstance(leds, list) or not leds:
        return None
    try:
        n = int(payload.get("n", 1))
        if n < 1:
            return None
        out = bytearray()
        for entry in leds:
            if not isinstance(entry, str) or len(entry) != 6:
                return None
            rgb = bytes.fromhex(entry)
            out += rgb * n
            if len(out) >= NUM_LEDS * 3:
                break
    except (ValueError, TypeError):
        return None
    out = out[:NUM_LEDS * 3]
    out += bytes(NUM_LEDS * 3 - len(out))
    return bytes(out)


def parse_ws_frame(data) -> Optional[bytes]:
    """WLED live-view binary frame -> NUM_LEDS * 3 RGB bytes, or None.

    Layout: b"L", version (1 for strips; 2 adds width and height bytes), then RGB triples.
    """
    if not isinstance(data, (bytes, bytearray)) or len(data) < 2 or data[0] != ord("L"):
        return None
    start = {1: 2, 2: 4}.get(data[1])
    if start is None or len(data) < start:
        return None
    rgb = bytes(data[start:start + NUM_LEDS * 3])
    rgb = rgb[:len(rgb) - len(rgb) % 3]
    return rgb + bytes(NUM_LEDS * 3 - len(rgb))


# --- Live Preview Base ----------------------------------------------------------

class LivePreview:
    def __init__(self, fetch: Callable[[], Optional[dict]], interval: float = 0.1,
                 max_age: float = _MAX_AGE_S):
        self._fetch = fetch
        self._interval = interval
        self._max_age = max_age
        self._active = threading.Event()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._lock = threading.Lock()
        self._frame: Optional[bytes] = None
        self._frame_at = 0.0
        self._seq = 0
        self._thread: Optional[threading.Thread] = None
        self._start_lock = threading.Lock()

    def start(self) -> None:
        with self._start_lock:
            if self._thread is None and not self._stop.is_set():
                self._thread = threading.Thread(
                    target=self._run, name="lumina-live-preview", daemon=True)
                self._thread.start()

    def set_active(self, active: bool) -> None:
        if active:
            self.start()
            if self._active.is_set():
                return
            self._active.set()
        else:
            if not self._active.is_set():
                return
            self._active.clear()
            with self._lock:
                self._frame = None
        self._wake.set()

    def latest_info(self):
        """(rgb bytes, sequence, age in seconds) of the newest live frame, or None when stale."""
        if not self._active.is_set():
            return None
        with self._lock:
            age = time.monotonic() - self._frame_at
            if self._frame is None or age > self._max_age:
                return None
            return self._frame, self._seq, age

    def latest(self) -> Optional[bytes]:
        info = self.latest_info()
        return None if info is None else info[0]

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(_STOP_JOIN_S)

    def _run(self) -> None:
        backoff = 0.0
        failing = False
        while not self._stop.is_set():
            self._wake.clear()
            if self._stop.is_set():
                return
            if not self._active.is_set():
                backoff = 0.0
                self._wake.wait(0.5)
                continue
            frame = None
            try:
                frame = parse_live(self._fetch())
            except Exception:
                frame = None
            if self._stop.is_set():
                return
            if frame is not None and self._active.is_set():
                with self._lock:
                    self._frame, self._frame_at = frame, time.monotonic()
                    self._seq += 1
                if failing:
                    failing = False
                    log.info("WLED live preview recovered")
                backoff = 0.0
                delay = self._interval
            else:
                with self._lock:
                    self._frame = None
                if not failing:
                    failing = True
                    log.warning("WLED live preview unavailable; retrying with backoff")
                backoff = _BACKOFF_START_S if backoff == 0.0 else min(backoff * 2, _BACKOFF_MAX_S)
                delay = backoff
            self._wake.wait(delay)


# --- WLED WebSocket Live Peek Client --------------------------------------------

class LiveViewSocket(LivePreview):
    """WLED websocket live view: connects to ws://<host>/ws, sends {"lv": true}, keeps frames."""

    def __init__(self, host: str = WLED_HOST, max_age: float = _MAX_AGE_S):
        super().__init__(lambda: None, max_age=max_age)
        self._host = host
        self._url = f"ws://{host}/ws"
        self.attempts = 0

    def update_host(self, host: str) -> None:
        if host != self._host:
            self._host = host
            self._url = f"ws://{host}/ws"
            self._wake.set()

    def _run(self) -> None:
        try:
            asyncio.run(self._main())
        except Exception:
            log.exception("WLED live preview thread stopped")

    def _wanted(self) -> bool:
        return self._active.is_set() and not self._stop.is_set()

    async def _pause(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while self._wanted() and time.monotonic() < end:
            await asyncio.sleep(_WS_STEP_S)

    async def _main(self) -> None:
        backoff = 0.0
        failing = False
        async with aiohttp.ClientSession() as session:
            while not self._stop.is_set():
                if not self._active.is_set():
                    backoff = 0.0
                    await asyncio.sleep(_WS_STEP_S)
                    continue
                self.attempts += 1
                try:
                    got = await self._stream(session)
                except Exception:
                    got = False
                if self._stop.is_set():
                    return
                if got:
                    if failing:
                        failing = False
                        log.info("WLED live preview recovered")
                    backoff = 0.0
                    await self._pause(_BACKOFF_START_S)
                    continue
                with self._lock:
                    self._frame = None
                if not self._active.is_set():
                    continue
                if not failing:
                    failing = True
                    log.warning("WLED live preview unavailable; retrying with backoff")
                backoff = _BACKOFF_START_S if backoff == 0.0 else min(backoff * 2, _BACKOFF_MAX_S)
                await self._pause(backoff)

    async def _stream(self, session) -> bool:
        ws = await asyncio.wait_for(session.ws_connect(self._url), _WS_CONNECT_S)
        got = False
        last = time.monotonic()
        try:
            await ws.send_str('{"lv":true}')
            while self._wanted():
                try:
                    msg = await asyncio.wait_for(ws.receive(), _WS_STEP_S * 2)
                except TimeoutError:
                    if time.monotonic() - last > _WS_SILENT_S:
                        break
                    continue
                if msg.type == aiohttp.WSMsgType.BINARY:
                    frame = parse_ws_frame(msg.data)
                    if frame is not None and self._active.is_set():
                        with self._lock:
                            self._frame, self._frame_at = frame, time.monotonic()
                            self._seq += 1
                        got, last = True, time.monotonic()
                elif msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSED,
                                  aiohttp.WSMsgType.ERROR):
                    break
        finally:
            if not ws.closed:
                try:
                    await ws.send_str('{"lv":false}')
                except Exception:
                    pass
                await ws.close()
        return got
