"""DDP UDP sender and non-blocking WLED JSON client."""
import json
import socket
import threading
import urllib.request

import numpy as np

from engine.config import DDP_PORT, NUM_LEDS, WLED_HOST

_DDP_FLAGS = 0x41  # version 1, push
_DDP_TYPE_RGB24 = 0x0B
_DDP_DEST = 0x01
_HEADER_LEN = 10


class DdpSender:
    """Sends RGB frames to WLED over DDP. Never raises, never blocks."""

    def __init__(self, host=WLED_HOST, port=DDP_PORT):
        self.errors = 0
        self._seq = 0
        self._buf = bytearray(_HEADER_LEN + NUM_LEDS * 3)
        self._view = memoryview(self._buf)
        self._buf[0] = _DDP_FLAGS
        self._buf[2] = _DDP_TYPE_RGB24
        self._buf[3] = _DDP_DEST
        self._black = np.zeros((NUM_LEDS, 3), np.uint8)
        self._port = port
        self._addr = None
        self._sock = None
        self.set_host(host)

    def set_host(self, host) -> bool:
        """Retarget the stream. Resolves here, so send() never touches DNS."""
        try:
            addr = socket.getaddrinfo(host, self._port, socket.AF_INET, socket.SOCK_DGRAM)[0][4]
            if self._sock is None:
                sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                sock.setblocking(False)
                self._sock = sock
            self._addr = addr
            return True
        except (OSError, UnicodeError, OverflowError):
            return False

    def send(self, frame_u8: np.ndarray) -> bool:
        sock = self._sock
        if sock is None:
            self.errors += 1
            return False
        try:
            data = np.ascontiguousarray(frame_u8, dtype=np.uint8).reshape(-1)
            n = data.size
            if n > NUM_LEDS * 3:
                raise ValueError("frame too large")
            self._seq = self._seq % 15 + 1
            buf = self._buf
            buf[1] = self._seq
            buf[8] = (n >> 8) & 0xFF
            buf[9] = n & 0xFF
            buf[_HEADER_LEN:_HEADER_LEN + n] = data.data
            sock.sendto(self._view[:_HEADER_LEN + n], self._addr)
            return True
        except (OSError, ValueError):
            self.errors += 1
            return False

    def send_black(self) -> bool:
        return self.send(self._black)

    def close(self):
        sock, self._sock = self._sock, None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass


class WledClient:
    """WLED JSON API client. post_state/get_info never raise."""

    def __init__(self, host=WLED_HOST, timeout=1.0):
        self.set_host(host)
        self._timeout = timeout
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self._cond = threading.Condition()
        self._pending = {}  # key -> latest unsent payload
        self._stopped = False
        self._thread = None

    def set_host(self, host):
        self.host = host
        self._base = f"http://{host}"

    def _request(self, path, payload=None):
        data = None
        headers = {}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self._base + path, data=data, headers=headers)
        with self._opener.open(req, timeout=self._timeout) as resp:
            return resp.status, resp.read()

    def post_state(self, payload: dict) -> bool:
        try:
            status, _ = self._request("/json/state", payload)
            return 200 <= status < 300
        except Exception:
            return False

    def get_info(self):
        try:
            status, body = self._request("/json/info")
            if not 200 <= status < 300:
                return None
            info = json.loads(body)
            return info if isinstance(info, dict) else None
        except Exception:
            return None

    def get_cfg(self):
        """GET /cfg.json: the device configuration, or None. Never raises."""
        try:
            status, body = self._request("/cfg.json")
            cfg = json.loads(body) if 200 <= status < 300 else None
            return cfg if isinstance(cfg, dict) else None
        except Exception:
            return None

    def get_live(self):
        """GET /json/live: the strip's current pixels, or None. Never raises."""
        try:
            status, body = self._request("/json/live")
            if not 200 <= status < 300:
                return None
            live = json.loads(body)
            return live if isinstance(live, dict) else None
        except Exception:
            return None

    def post_async(self, key: str, payload: dict):
        with self._cond:
            if self._stopped:
                return
            self._pending[key] = payload
            if self._thread is None:
                self._thread = threading.Thread(
                    target=self._worker, name="wled-post", daemon=True)
                self._thread.start()
            self._cond.notify()

    def _worker(self):
        while True:
            with self._cond:
                while not self._pending and not self._stopped:
                    self._cond.wait()
                if self._stopped:
                    return
                key = next(iter(self._pending))
                payload = self._pending.pop(key)
            self.post_state(payload)

    def stop(self):
        with self._cond:
            self._stopped = True
            self._pending.clear()
            self._cond.notify_all()
            thread = self._thread
        if thread is not None:
            thread.join(self._timeout + 1.0)
