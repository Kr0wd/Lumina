import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np
import pytest

from engine.transport import DdpSender, WledClient


class _Server:
    def __init__(self, delay=0.0):
        self.requests = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _reply(self, obj):
                body = json.dumps(obj).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                time.sleep(delay)
                outer.requests.append((self.path, json.loads(raw)))
                self._reply({"success": True})

            def do_GET(self):
                outer.requests.append((self.path, None))
                self._reply({"ver": "0.14.0", "leds": {"count": 148}})

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.host = f"127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(2)


@pytest.fixture
def fake_wled():
    s = _Server()
    yield s
    s.close()


@pytest.fixture
def slow_wled():
    s = _Server(delay=0.5)
    yield s
    s.close()


def _receiver():
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(("127.0.0.1", 0))
    rx.settimeout(2.0)
    return rx


def send_and_capture(frame, n=1):
    """Send n frames from one sender to a localhost UDP socket; return packet(s)."""
    rx = _receiver()
    s = DdpSender(host="127.0.0.1", port=rx.getsockname()[1])
    try:
        out = []
        for _ in range(n):
            assert s.send(frame) is True
            out.append(rx.recvfrom(2048)[0])
        return out[0] if n == 1 else out
    finally:
        s.close()
        rx.close()


def capture_seq(n):
    """Sequence numbers of n consecutive packets from one sender."""
    pkts = send_and_capture(np.zeros((148, 3), np.uint8), n=n)
    return [p[1] for p in pkts]


def test_ddp_golden_header_and_length():
    data = send_and_capture(np.zeros((148, 3), np.uint8))
    assert len(data) == 454
    assert data[:10] == bytes([0x41, 0x01, 0x0B, 0x01, 0, 0, 0, 0, 0x01, 0xBC])


def test_ddp_pixels_are_rgb_not_reordered():
    f = np.zeros((148, 3), np.uint8)
    f[0] = (10, 20, 30)
    assert send_and_capture(f)[10:13] == bytes([10, 20, 30])


def test_sequence_cycles_1_to_15_and_skips_zero():
    assert capture_seq(16) == [*range(1, 16), 1]


def test_send_black_is_all_zero_payload():
    rx = _receiver()
    s = DdpSender(host="127.0.0.1", port=rx.getsockname()[1])
    try:
        assert s.send_black() is True
        data = rx.recvfrom(2048)[0]
        assert len(data) == 454 and data[10:] == bytes(444)
    finally:
        s.close()
        rx.close()


def test_send_survives_network_errors():
    s = DdpSender(host="256.256.256.256")
    try:
        assert s.send(np.zeros((148, 3), np.uint8)) is False and s.errors == 1
    finally:
        s.close()


def test_post_state_sends_exact_json(fake_wled):
    assert WledClient(fake_wled.host).post_state({"on": False, "transition": 7}) is True
    assert fake_wled.requests == [("/json/state", {"on": False, "transition": 7})]


def test_get_info_fetches_json_info(fake_wled):
    info = WledClient(fake_wled.host).get_info()
    assert info == {"ver": "0.14.0", "leds": {"count": 148}}
    assert fake_wled.requests == [("/json/info", None)]


def test_client_returns_false_on_timeout_and_refusal():
    # Refusal: a port with nothing listening.
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    dead_port = probe.getsockname()[1]
    probe.close()
    refused = WledClient(f"127.0.0.1:{dead_port}", timeout=0.5)
    assert refused.post_state({"on": True}) is False
    assert refused.get_info() is None

    # Timeout: listening socket that never replies.
    hang = socket.socket()
    hang.bind(("127.0.0.1", 0))
    hang.listen(1)
    try:
        c = WledClient(f"127.0.0.1:{hang.getsockname()[1]}", timeout=0.2)
        t0 = time.monotonic()
        assert c.post_state({"on": True}) is False
        assert c.get_info() is None
        assert time.monotonic() - t0 < 2.0
    finally:
        hang.close()


def test_post_async_coalesces_and_never_blocks(slow_wled):
    c = WledClient(slow_wled.host, timeout=2.0)
    try:
        t0 = time.perf_counter()
        for i in range(50):
            c.post_async("bri", {"bri": i + 1})
        elapsed = time.perf_counter() - t0
        assert elapsed < 0.005
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and not any(
                r[1] == {"bri": 50} for r in slow_wled.requests):
            time.sleep(0.02)
    finally:
        c.stop()
    assert 1 <= len(slow_wled.requests) <= 3
    assert slow_wled.requests[-1] == ("/json/state", {"bri": 50})
