"""WLED's websocket live view (ws://<host>/ws, {"lv": true}) mirrored on the panel strip.

WLED 16 builds answer /json/live with 501, so the panel uses the websocket live view that
WLED's own web page uses. Binary frames are b"L" + version + RGB triples (version 2 adds
width and height bytes before the pixels). Localhost only.
"""
import asyncio
import logging
import socket
import threading
import time

import aiohttp
from aiohttp import web

from engine.wled_bridge import LiveViewSocket, parse_ws_frame
from tests.test_runtime import build, wait_for  # noqa: F401  (build is a fixture)


def _frame(rgb, version=1):
    head = b"L" + bytes([version]) + (bytes([len(rgb) // 3, 1]) if version == 2 else b"")
    return head + bytes(rgb)


def test_parse_ws_frame_version_1():
    b = parse_ws_frame(_frame([255, 0, 0] * 148))
    assert len(b) == 444 and b[:3] == bytes([255, 0, 0]) and b[-3:] == bytes([255, 0, 0])


def test_parse_ws_frame_version_2_skips_the_size_bytes():
    b = parse_ws_frame(_frame([1, 2, 3] * 148, version=2))
    assert len(b) == 444 and b[:3] == bytes([1, 2, 3])


def test_parse_ws_frame_pads_and_truncates():
    assert parse_ws_frame(_frame([9, 9, 9] * 10))[30:] == bytes(444 - 30)
    assert len(parse_ws_frame(_frame([7, 7, 7] * 200))) == 444


def test_parse_ws_frame_rejects_garbage():
    assert parse_ws_frame(b"") is None
    assert parse_ws_frame(b"X\x01" + bytes(444)) is None        # not a live-view frame
    assert parse_ws_frame(b"L") is None
    assert parse_ws_frame(b"L\x09" + bytes(444)) is None        # unknown version
    assert parse_ws_frame("text") is None


class FakeWled:
    """A websocket endpoint at /ws that streams live-view frames after {"lv": true}."""

    def __init__(self, rgb=(0, 0, 255)):
        self.rgb = list(rgb) * 148
        self.messages = []
        self.connections = 0
        self.port = None
        self._loop = None
        self._runner = None
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._serve, daemon=True)

    def __enter__(self):
        self._thread.start()
        assert self._ready.wait(5)
        return self

    def __exit__(self, *exc):
        asyncio.run_coroutine_threadsafe(self._runner.cleanup(), self._loop).result(5)
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(5)

    def _serve(self):
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        app = web.Application()
        app.router.add_get("/ws", self._ws)
        self._runner = web.AppRunner(app)
        self._loop.run_until_complete(self._runner.setup())
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        self._loop.run_until_complete(site.start())
        self.port = site._server.sockets[0].getsockname()[1]
        self._ready.set()
        self._loop.run_forever()

    async def _ws(self, request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        self.connections += 1
        streaming = False
        await ws.send_str('{"state":{"on":true}}')
        while not ws.closed:
            try:
                msg = await asyncio.wait_for(ws.receive(), 0.05)
            except TimeoutError:
                msg = None
            if msg is not None:
                if msg.type != aiohttp.WSMsgType.TEXT:
                    break
                self.messages.append(msg.data)
                streaming = '"lv":true' in msg.data.replace(" ", "")
            if streaming:
                await ws.send_bytes(_frame(self.rgb))
        return ws


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_frames_arrive_only_while_active():
    with FakeWled() as wled:
        lv = LiveViewSocket(f"127.0.0.1:{wled.port}")
        try:
            time.sleep(0.3)
            assert lv.latest() is None and wled.connections == 0     # inactive: no socket
            lv.set_active(True)
            wait_for(lambda: lv.latest() is not None)
            assert lv.latest()[:3] == bytes([0, 0, 255])
            assert any('"lv":true' in m.replace(" ", "") for m in wled.messages)
            lv.set_active(False)
            assert lv.latest() is None
        finally:
            lv.stop()


def test_reasserting_active_keeps_one_connection():
    with FakeWled() as wled:
        lv = LiveViewSocket(f"127.0.0.1:{wled.port}")
        try:
            for _ in range(30):                 # the runtime re-asserts every tick
                lv.set_active(True)
                time.sleep(0.02)
            wait_for(lambda: lv.latest() is not None)
            assert wled.connections == 1
        finally:
            lv.stop()


def test_unreachable_wled_warns_once_and_backs_off(caplog):
    caplog.set_level(logging.WARNING, logger="engine.wled_bridge")
    warned = lambda: sum("live preview" in r.message for r in caplog.records)
    lv = LiveViewSocket(f"127.0.0.1:{_free_port()}")
    try:
        lv.set_active(True)
        # Windows takes about 2 s to refuse a localhost connection, so wait for the failure.
        assert wait_for(lambda: warned() == 1, timeout=8)
        first = lv.attempts
        time.sleep(3.0)
        assert lv.latest() is None
        assert lv.attempts - first <= 3          # backoff 0.5, 1, 2 s: no tight retry loop
        assert warned() == 1                     # one warning per outage
    finally:
        lv.stop()


def test_stop_is_prompt_while_streaming():
    with FakeWled() as wled:
        lv = LiveViewSocket(f"127.0.0.1:{wled.port}")
        lv.set_active(True)
        wait_for(lambda: lv.latest() is not None)
        t0 = time.monotonic()
        lv.stop()
        assert time.monotonic() - t0 < 1.5


def test_runtime_uses_the_injected_preview(build):
    class Stub:
        def __init__(self): self.active = []
        def set_active(self, a): self.active.append(a)
        def latest(self): return bytes([0, 255, 0]) * 148
        def stop(self): pass
    stub = Stub()
    r = build(preview=stub)
    assert r.preview is stub


def test_the_real_strip_gets_the_websocket_live_view():
    import inspect
    from engine import runtime
    src = inspect.getsource(runtime.LuminaRuntime.__init__)
    assert "LiveViewSocket(WLED_HOST)" in src and "elif wled is None" in src
