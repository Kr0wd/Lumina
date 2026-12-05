"""Detachable WASAPI loopback capture that follows default-device changes."""
import logging
import sys
import threading
import time
import warnings
import weakref
from collections import deque

import numpy as np

log = logging.getLogger(__name__)


class SoundcardBackend:
    """Thin wrapper over the `soundcard` package (imported lazily)."""

    def default_device_name(self):
        import soundcard as sc

        return str(sc.default_speaker().name)

    def open(self, name, rate, block):
        import soundcard as sc

        mic = sc.get_microphone(id=str(name), include_loopback=True)
        return mic.recorder(samplerate=rate, channels=1, blocksize=block)


# ---- discontinuity counting -------------------------------------------------
# soundcard reports glitches via warnings.warn(SoundcardRuntimeWarning). We wrap
# warnings.showwarning once; the wrapper is recognised by identity so repeated
# starts never stack it, and everything else is passed to the previous handler.

_live = weakref.WeakSet()
_live_lock = threading.Lock()


def _soundcard_warning_class():
    try:
        import soundcard

        return soundcard.SoundcardRuntimeWarning
    except Exception:
        return None


def _install_warning_hook():
    cls = _soundcard_warning_class()
    if cls is None:
        return
    # Python's default filter dedupes before showwarning is called; "always"
    # makes every discontinuity reach the hook so none are undercounted.
    warnings.filterwarnings("always", category=cls)
    current = warnings.showwarning
    if getattr(current, "_lumina_hook", False):
        return
    prev = current

    def hook(message, category, filename, lineno, file=None, line=None):
        if isinstance(category, type) and issubclass(category, cls):
            with _live_lock:
                targets = list(_live)
            for cap in targets:
                cap.underruns += 1
            return
        prev(message, category, filename, lineno, file, line)

    hook._lumina_hook = True
    hook._lumina_prev = prev
    warnings.showwarning = hook


def _raise_thread_priority():
    if sys.platform != "win32":
        return
    try:
        import ctypes

        k32 = ctypes.windll.kernel32
        k32.SetThreadPriority(k32.GetCurrentThread(), 1)  # THREAD_PRIORITY_ABOVE_NORMAL
    except Exception:
        pass


class LoopbackCapture:
    """Records mono float32 blocks from the default output device's loopback.

    Each start() makes a new generation; a thread only delivers while its
    generation is current, so a thread abandoned by a timed-out stop() can
    never call on_block again.
    """

    RETRY_S = 2.0

    def __init__(self, on_block, backend=None, rate=44100, block=1024, device_check_s=2.0):
        self._on_block = on_block
        self._backend = backend if backend is not None else SoundcardBackend()
        self._rate = rate
        self._block = block
        self._check_s = device_check_s
        self._gen = 0
        self._thread = None
        self._wake = threading.Event()
        self._lock = threading.Lock()
        self._cb_error_logged = False
        self._default_seen = None
        self.device_name = None
        self.underruns = 0
        self.restarts = 0

    @property
    def running(self):
        return self._thread is not None

    def start(self):
        with self._lock:
            if self._thread is not None:
                return
            self._gen += 1
            self._wake = threading.Event()
            self.device_name = None
            self._default_seen = None
            _install_warning_hook()
            with _live_lock:
                _live.add(self)
            t = threading.Thread(
                target=self._run, args=(self._gen, self._wake), name="LoopbackCapture", daemon=True
            )
            self._thread = t
            t.start()  # inside the lock so a concurrent stop() never joins an unstarted thread

    def stop(self, timeout=1.0):
        """Detach. True if the thread ended in time; False if a wedged driver
        forced us to abandon it (it can no longer deliver either way)."""
        with self._lock:
            t = self._thread
            if t is None:
                return True
            self._gen += 1
            self._thread = None
            self._wake.set()
        with _live_lock:
            _live.discard(self)
        if t is threading.current_thread():  # stop() called from on_block
            return True
        t.join(timeout)
        return not t.is_alive()

    # -- worker ---------------------------------------------------------------

    def _run(self, gen, wake):
        _raise_thread_priority()
        # default_device_name() can stall for tens of ms on Windows, so it is
        # polled off this thread; the capture loop only reads the cached result.
        threading.Thread(
            target=self._watch_default, args=(gen, wake), name="LoopbackCapture-check", daemon=True
        ).start()
        while self._gen == gen:
            try:
                name = self._backend.default_device_name()
            except Exception as e:
                log.debug("no default output device: %s", e)
                self.device_name = None
                wake.wait(self.RETRY_S)
                continue
            try:
                self._record(gen, wake, name)
            except Exception as e:
                log.warning("loopback capture on %r failed: %s", name, e)
                if self._gen != gen:
                    return
                self.restarts += 1
                self.device_name = None
                wake.wait(self.RETRY_S)

    def _watch_default(self, gen, wake):
        while self._gen == gen:
            wake.wait(self._check_s)
            if self._gen != gen:
                return
            try:
                self._default_seen = self._backend.default_device_name()
            except Exception:
                pass  # a vanished device surfaces through record() or the retry path

    def _record(self, gen, wake, name):
        block = self._block
        with self._backend.open(name, self._rate, block) as rec:
            self.device_name = name
            while self._gen == gen:
                data = rec.record(block)
                if self._gen != gen:
                    return
                arr = self._to_block(data)
                if arr is None:
                    wake.wait(0.005)  # silent/absent data must not spin the CPU
                else:
                    self._deliver(arr)
                seen = self._default_seen
                if seen is not None and seen != name:
                    self.restarts += 1
                    return

    def _to_block(self, data):
        if data is None:
            return None
        a = np.asarray(data, dtype=np.float32)
        if a.size == 0:
            return None
        if a.ndim > 1:
            a = a.mean(axis=1, dtype=np.float32)
        a = a.reshape(-1)
        if a.shape[0] != self._block:
            out = np.zeros(self._block, np.float32)
            n = min(self._block, a.shape[0])
            out[:n] = a[:n]
            return out
        return np.array(a, dtype=np.float32, copy=True)

    def _deliver(self, arr):
        try:
            self._on_block(arr)
        except Exception as e:
            if not self._cb_error_logged:
                self._cb_error_logged = True
                log.warning("audio callback raised: %r", e)


class BlockWorker:
    """One-slot, latest-wins handoff from the capture callback to a dedicated DSP thread.

    submit() never blocks and never allocates a queue: a block still waiting when the next
    arrives is dropped. The thread starts on first submit and again after stop(), so
    capture restarts need no coordination.
    """

    def __init__(self, handler, name="lumina-dsp"):
        self._handler = handler
        self._name = name
        self._cond = threading.Condition()
        self._slot = None
        self._stopped = False
        self._thread = None
        self._submit_ms = deque(maxlen=400)
        self._dsp_ms = deque(maxlen=400)
        self.dropped = 0
        self.processed = 0
        self.errors = 0
        self._err_logged = False

    def submit(self, block) -> None:
        t0 = time.perf_counter()
        with self._cond:
            if self._stopped:
                return
            if self._slot is not None:
                self.dropped += 1       # stale block replaced by a newer one
            self._slot = block
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name=self._name, daemon=True)
                self._thread.start()
            self._cond.notify()
        self._submit_ms.append((time.perf_counter() - t0) * 1000.0)

    def stop(self, timeout=1.0) -> None:
        """Drop pending audio and end the thread. submit() works again after start()."""
        with self._cond:
            self._stopped = True
            self._slot = None
            thread = self._thread
            self._cond.notify_all()
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)

    def start(self) -> None:
        with self._cond:
            self._stopped = False
            self._thread = None     # a thread wedged in the handler exits when it wakes

    def stats(self) -> dict:
        def p99(d):
            v = sorted(d)
            return v[min(len(v) - 1, int(0.99 * len(v)))] if v else 0.0
        return {"audio_dropped": self.dropped, "audio_processed": self.processed,
                "audio_errors": self.errors,
                "audio_cb_p99_ms": p99(self._submit_ms), "dsp_p99_ms": p99(self._dsp_ms)}

    def _run(self):
        me = threading.current_thread()
        while True:
            with self._cond:
                while self._slot is None and not self._stopped and self._thread is me:
                    self._cond.wait()
                if self._stopped or self._thread is not me:
                    return
                block, self._slot = self._slot, None
            t0 = time.perf_counter()
            try:
                self._handler(block)
            except Exception as exc:
                self.errors += 1
                if not self._err_logged:
                    self._err_logged = True
                    log.warning("audio DSP raised: %r", exc)
            self._dsp_ms.append((time.perf_counter() - t0) * 1000.0)
            self.processed += 1
