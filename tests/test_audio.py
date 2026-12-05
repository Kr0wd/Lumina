import threading
import time
import warnings

import numpy as np
import pytest

from engine.audio import LoopbackCapture

BLOCK = 1024


class _Rig:
    """Per-test state shared by the helpers below."""

    def __init__(self):
        self.lock = threading.Lock()
        self.times = []
        self.blocks = []  # (dtype, shape, tag) per delivered block
        self.captures = []
        self.backend = None
        self.release = threading.Event()
        self.stopped_marker = None

    def on_block(self, arr):
        with self.lock:
            self.times.append(time.monotonic())
            self.blocks.append((arr.dtype, arr.shape, float(arr[0]) if arr.size else None))


_rig = _Rig()


@pytest.fixture(autouse=True)
def _fresh_rig():
    global _rig
    _rig = _Rig()
    yield
    _rig.release.set()
    for c in _rig.captures:
        c.stop(timeout=2.0)
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        if not [t for t in threading.enumerate() if t.name.startswith("LoopbackCapture")]:
            break
        time.sleep(0.01)
    assert not [t for t in threading.enumerate() if t.name.startswith("LoopbackCapture")], "thread leaked"


class FakeBackend:
    """No hardware. Each recorder is bound to the device it was opened on and
    tags every sample with that device's id, so tests can tell which device the
    delivered audio came from."""

    def __init__(self, device="A", record_blocks_forever=False, raise_on_record=None):
        self._device = device
        self.record_blocks_forever = record_blocks_forever
        self.raise_on_record = raise_on_record
        self.names = []
        self.opened = []
        self.check_delay = 0.0

    @property
    def device(self):
        return self._device

    @device.setter
    def device(self, value):
        self._device = value

    def tag(self, name):
        if name not in self.names:
            self.names.append(name)
        return float(self.names.index(name) + 1)

    def heal(self):
        self.raise_on_record = None

    def default_device_name(self):
        if self.check_delay:
            time.sleep(self.check_delay)
        if self._device is None:
            raise RuntimeError("no default speaker")
        return self._device

    def open(self, name, rate, block):
        self.opened.append(name)
        return _FakeRecorder(self, name, block)


class _FakeRecorder:
    def __init__(self, backend, name, block):
        self.b, self.name, self.block = backend, name, block

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def record(self, n):
        if self.b.record_blocks_forever:
            _rig.release.wait(5.0)  # bounded: a test can never hang
        elif self.b.raise_on_record is not None:
            raise self.b.raise_on_record
        else:
            time.sleep(0.002)
        return np.full((n, 1), self.b.tag(self.name), dtype=np.float64)


def start_with(backend, device_check_s=2.0, retry_s=0.05):
    _rig.backend = backend
    c = LoopbackCapture(_rig.on_block, backend=backend, block=BLOCK, device_check_s=device_check_s)
    c.RETRY_S = retry_s
    _rig.captures.append(c)
    c.start()
    return c


def delivered():
    with _rig.lock:
        return len(_rig.blocks)


def delivered_since_change():
    b = _rig.backend
    want = b.tag(b.device)
    with _rig.lock:
        return sum(1 for _, _, tag in _rig.blocks if tag == want)


def assert_soon(pred, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pred():
            return
        time.sleep(0.01)
    assert pred(), "condition not met within %.1fs" % timeout


def release_the_driver():
    _rig.release.set()


def no_more_callbacks():
    """After the driver is released, the abandoned thread must exit without delivering."""
    n = delivered()
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        if not [t for t in threading.enumerate() if t.name.startswith("LoopbackCapture")]:
            break
        time.sleep(0.01)
    time.sleep(0.1)
    return delivered() == n and not [t for t in threading.enumerate() if t.name.startswith("LoopbackCapture")]


def test_delivers_mono_float32_blocks():
    c = start_with(FakeBackend())
    assert_soon(lambda: delivered() >= 3)
    assert c.running and c.device_name == "A"
    with _rig.lock:
        assert all(d == np.float32 and s == (BLOCK,) for d, s, _ in _rig.blocks)


def test_stop_detaches_and_ends_callbacks():
    c = start_with(FakeBackend())
    assert_soon(lambda: delivered() > 0)
    assert c.stop() is True
    n = delivered()
    time.sleep(0.1)
    assert delivered() == n and not c.running


def test_stop_survives_a_wedged_driver():
    c = start_with(FakeBackend(record_blocks_forever=True))
    time.sleep(0.05)
    t = time.monotonic()
    assert c.stop(timeout=0.2) is False
    assert time.monotonic() - t < 0.5
    assert not c.running
    release_the_driver()
    assert no_more_callbacks()


def test_restart_uses_current_default_device():
    b = FakeBackend(device="A")
    c = start_with(b)
    assert_soon(lambda: c.device_name == "A")
    assert c.stop() is True
    b.device = "B"
    c.start()
    assert_soon(lambda: c.device_name == "B" and delivered_since_change() > 0)


def test_follows_default_device_change_while_running():
    b = FakeBackend(device="EMBERTON")
    c = start_with(b, device_check_s=0.05)
    assert_soon(lambda: delivered() > 0)
    b.device = "Laptop"
    assert_soon(lambda: c.device_name == "Laptop" and delivered_since_change() > 0)
    assert c.restarts >= 1


def test_recovers_when_device_disappears():
    b = FakeBackend(raise_on_record=OSError("device invalidated"))
    c = start_with(b, device_check_s=0.05)
    time.sleep(0.15)
    assert delivered() == 0
    b.heal()
    assert_soon(lambda: delivered() > 0 and c.restarts >= 1)


def test_no_device_at_startup_does_not_crash():
    b = FakeBackend(device=None)
    c = start_with(b)
    time.sleep(0.2)
    assert c.running and c.device_name is None and delivered() == 0
    b.device = "A"
    assert_soon(lambda: c.device_name == "A" and delivered() > 0)


def test_callback_exception_does_not_kill_capture():
    calls = []

    def bad(_arr):
        calls.append(1)
        raise ValueError("boom")

    b = FakeBackend()
    c = LoopbackCapture(bad, backend=b, block=BLOCK)
    _rig.captures.append(c)
    c.start()
    assert_soon(lambda: len(calls) >= 5)
    assert c.running


def test_discontinuity_warning_counts_as_underrun():
    import soundcard

    c = start_with(FakeBackend())
    assert_soon(lambda: delivered() > 0)
    before = c.underruns
    with warnings.catch_warnings():
        warnings.simplefilter("always")
        warnings.warn("data discontinuity in recording", soundcard.SoundcardRuntimeWarning)
    assert c.underruns == before + 1


def test_warning_hook_is_idempotent_and_leaves_other_warnings_alone():
    seen = []

    def sink(message, category, filename, lineno, file=None, line=None):
        seen.append(category)

    with warnings.catch_warnings():
        warnings.simplefilter("always")
        warnings.showwarning = sink
        c = start_with(FakeBackend())
        c.stop()
        c.start()
        c.stop()
        c.start()
        hook = warnings.showwarning
        assert hook is not sink
        assert getattr(hook, "_lumina_prev", None) is sink, "hook wrapped more than once"
        before = c.underruns
        warnings.warn("unrelated", UserWarning)
        assert seen == [UserWarning] and c.underruns == before


def test_every_discontinuity_counts_under_default_filters():
    import soundcard

    with warnings.catch_warnings():
        warnings.resetwarnings()
        warnings.simplefilter("default")  # Python's dedupe-per-location behaviour
        c = start_with(FakeBackend())
        assert_soon(lambda: delivered() > 0)
        before = c.underruns
        for _ in range(2):
            warnings.warn("data discontinuity in recording", soundcard.SoundcardRuntimeWarning)
        assert c.underruns == before + 2


def test_stop_from_inside_on_block_does_not_raise():
    holder = {}
    results = []

    def cb(_arr):
        if not results:
            results.append(holder["c"].stop())

    c = LoopbackCapture(cb, backend=FakeBackend(), block=BLOCK)
    holder["c"] = c
    _rig.captures.append(c)
    c.start()
    assert_soon(lambda: results == [True])
    assert not c.running


def test_start_stop_race_never_raises():
    c = LoopbackCapture(_rig.on_block, backend=FakeBackend(), block=BLOCK)
    _rig.captures.append(c)
    errors = []

    def hammer():
        try:
            for _ in range(50):
                c.start()
                c.stop(timeout=1.0)
        except Exception as e:  # pragma: no cover
            errors.append(e)

    ts = [threading.Thread(target=hammer) for _ in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(20)
    assert not errors and not any(t.is_alive() for t in ts)


def test_slow_device_check_does_not_delay_blocks():
    b = FakeBackend()
    c = start_with(b, device_check_s=0.02)
    assert_soon(lambda: delivered() > 5)
    b.check_delay = 0.3  # every device query now stalls 300 ms
    time.sleep(0.1)
    with _rig.lock:
        mark = len(_rig.times)
    time.sleep(1.0)
    with _rig.lock:
        ts = _rig.times[mark:]
    assert len(ts) > 50
    assert max(b2 - a for a, b2 in zip(ts, ts[1:])) < 0.1
    assert c.running


# -- BlockWorker: one-slot, latest-wins handoff ----------------------------------------
from engine.audio import BlockWorker


def _blk(v):
    return np.full(BLOCK, v, np.float32)


def test_worker_latest_block_wins_and_stale_blocks_drop():
    gate, seen = threading.Event(), []

    def handler(b):
        seen.append(float(b[0]))
        gate.wait(2)

    w = BlockWorker(handler)
    try:
        w.submit(_blk(1))
        while not seen:
            time.sleep(0.001)           # worker now busy inside the handler on block 1
        for v in (2, 3, 4):
            w.submit(_blk(v))           # 2 and 3 are stale by the time 4 arrives
        assert w.dropped == 2
        gate.set()
        deadline = time.monotonic() + 2
        while len(seen) < 2 and time.monotonic() < deadline:
            time.sleep(0.001)
        assert seen == [1.0, 4.0]
    finally:
        gate.set()
        w.stop()


def test_worker_saturation_stays_bounded_and_callback_stays_fast():
    gate = threading.Event()
    w = BlockWorker(lambda b: gate.wait(5))
    try:
        t0 = time.perf_counter()
        for i in range(5000):
            w.submit(_blk(i))
        elapsed = time.perf_counter() - t0
        assert w.dropped >= 4990                    # at most one block pending plus one in flight
        assert elapsed < 1.0                        # submit never waits for the handler
        assert w.stats()["audio_cb_p99_ms"] < 5.0
    finally:
        gate.set()
        w.stop()


def test_worker_survives_handler_errors_and_counts_them():
    seen = []

    def handler(b):
        if b[0] == 1:
            raise RuntimeError("boom")
        seen.append(float(b[0]))

    w = BlockWorker(handler)
    try:
        w.submit(_blk(1))
        deadline = time.monotonic() + 2
        while w.processed < 1 and time.monotonic() < deadline:
            time.sleep(0.001)
        w.submit(_blk(2))
        while not seen and time.monotonic() < deadline:
            time.sleep(0.001)
        assert w.errors == 1 and seen == [2.0]
    finally:
        w.stop()


def test_worker_stop_ends_thread_ignores_late_blocks_and_restarts():
    seen = []
    w = BlockWorker(lambda b: seen.append(float(b[0])))
    w.submit(_blk(1))
    deadline = time.monotonic() + 2
    while not seen and time.monotonic() < deadline:
        time.sleep(0.001)
    thread = w._thread
    w.stop()
    assert not thread.is_alive()
    w.submit(_blk(9))                               # late block from a dying capture thread
    time.sleep(0.05)
    assert seen == [1.0]
    w.start()
    w.submit(_blk(3))
    while len(seen) < 2 and time.monotonic() < deadline:
        time.sleep(0.001)
    assert seen == [1.0, 3.0]
    w.stop()


def test_worker_stop_with_wedged_handler_does_not_hang_and_start_replaces_it():
    gate, seen = threading.Event(), []

    def handler(b):
        if b[0] == 1:
            gate.wait(5)
        seen.append(float(b[0]))

    w = BlockWorker(handler)
    w.submit(_blk(1))
    time.sleep(0.05)
    t0 = time.monotonic()
    w.stop(timeout=0.1)
    assert time.monotonic() - t0 < 1.0
    w.start()
    w.submit(_blk(2))
    deadline = time.monotonic() + 2
    while 2.0 not in seen and time.monotonic() < deadline:
        time.sleep(0.001)
    assert 2.0 in seen
    gate.set()
    w.stop()
