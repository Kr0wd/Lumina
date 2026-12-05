"""Multi-band audio analysis with loudness-independent (AGC) band levels.

Band levels are computed in dBFS against a tracked peak and noise floor, so a quiet
and a loud track produce the same visual contrast. `process` runs on the audio thread:
buffers are preallocated and there are no loops over FFT bins.
"""
import math
import threading
from collections import deque
from dataclasses import dataclass

import numpy as np

from engine.config import TAU_ATTACK_S, TAU_DECAY_S
from engine.motion import AsymmetricSmoother

BANDS_HZ = ((20.0, 150.0), (150.0, 2500.0), (2500.0, 16000.0))

_DB_MIN = -120.0            # lower clamp for dB values
_PEAK_FALL_DB_S = 3.0       # band peak decays at this rate (dB per second)
_FLOOR_TAU_DOWN_S = 0.5     # noise floor follows drops quickly...
_FLOOR_TAU_UP_S = 8.0       # ...and rises slowly
_FLOOR_PEAK_GAP_DB = 6.0    # floor never closer than this to the peak
_MIN_SPAN_DB = 12.0
# Floor never sits more than this far below the peak: a start-up click or leakage that set
# the peak must not leave the band stuck wide open (AGC would amplify residue to mid-level).
_MAX_RANGE_DB = 45.0
_GATE_DB = -70.0            # band peak below this reads as silence

# Crest = fast peak minus slow rms. With the starting formula (exponent 1 + 1.5*(1 - crest_norm))
# a steady drone sits at raw 0.5 and level 0.5 ** 2.5 = 0.18, below the 0.35 floor of the drone
# test. The exponent range is therefore 1.0 .. 1.3: a drone gives 0.5 ** 1.3 = 0.41, while
# dynamic material (high crest) keeps exponent ~1 and compressed material gets more contrast.
_CREST_LO_DB = 3.0
_CREST_SPAN_DB = 15.0
_CREST_EXP_BASE = 1.0
_CREST_EXP_RANGE = 0.3
_CREST_PEAK_FALL_DB_S = 10.0
_CREST_RMS_TAU_S = 1.0

_BEAT_RISE = 0.25
_BEAT_REFRACTORY_S = 0.12
_BEAT_STRENGTH_TAU_S = 0.15

_VOCAL_HZ = (300.0, 3400.0)
_VOCAL_ATTACK_S = 0.03
_VOCAL_RELEASE_S = 0.15
_BPM_MIN, _BPM_MAX = 60.0, 200.0
_BPM_INTERVALS = 8
_BPM_MIN_BEATS = 4
_BPM_SMOOTH = 0.2

_SILENCE_RMS = 1e-4
_SILENCE_HOLD_S = 0.5


@dataclass(frozen=True)
class AudioFeatures:
    low: float = 0.0
    mid: float = 0.0
    high: float = 0.0
    energy: float = 0.0
    centroid: float = 0.0
    flux: float = 0.0
    crest: float = 0.0
    beat_strength: float = 0.0
    beat_count: int = 0
    is_silent: bool = True
    peak_hz: float = 0.0
    peak_mag: float = 0.0
    bpm: float = 0.0
    vocal: float = 0.0

    SILENT = None  # assigned below (a dataclass field cannot hold its own type)


AudioFeatures.SILENT = AudioFeatures()


class _BandAgc:
    """Tracks peak and noise floor of one band in dB and yields a 0..1 raw level."""

    def __init__(self):
        self.peak = _DB_MIN
        self.floor = _DB_MIN

    def update(self, ms: float, dt: float) -> float:
        db = max(10.0 * math.log10(ms + 1e-18), _DB_MIN)  # == 20*log10(rms)
        self.peak = db if db > self.peak else self.peak - _PEAK_FALL_DB_S * dt
        tau = _FLOOR_TAU_DOWN_S if db < self.floor else _FLOOR_TAU_UP_S
        self.floor += (db - self.floor) * (1.0 - math.exp(-dt / tau))
        self.floor = min(self.floor, self.peak - _FLOOR_PEAK_GAP_DB)
        self.floor = max(self.floor, self.peak - _MAX_RANGE_DB, _DB_MIN)
        if self.peak < _GATE_DB:
            return 0.0
        span = max(self.peak - self.floor, _MIN_SPAN_DB)
        return min(max((db - self.floor) / span, 0.0), 1.0)


class DspEngine:
    def __init__(self, sample_rate: int = 44100, fft_size: int = 2048):
        self.sample_rate = sample_rate
        self.fft_size = fft_size
        self.sensitivity = 1.0
        self.latest = AudioFeatures.SILENT
        # process() runs on the audio thread and feed_silence() on the render thread
        self._lock = threading.Lock()

        n = fft_size
        self._ring = np.zeros(n, dtype=np.float32)
        # Blackman-Harris rather than Hann: Hann sidelobes leak a steady low tone into the mid
        # band at about -60 dBFS, which the per-band AGC would amplify to a mid-level reading.
        k = 2.0 * np.pi * np.arange(n) / n
        self._window = (0.35875 - 0.48829 * np.cos(k) + 0.14128 * np.cos(2 * k)
                        - 0.01168 * np.cos(3 * k)).astype(np.float32)
        self._buf = np.zeros(n, dtype=np.float32)
        # one-sided power -> mean-square scale (Parseval, any window)
        self._ms_scale = 2.0 / (n * float(np.sum(self._window.astype(np.float64) ** 2)))
        freqs = np.fft.rfftfreq(n, 1.0 / sample_rate)
        self._freqs = freqs
        last = len(freqs) - 1
        self._edges = []
        for lo, hi in BANDS_HZ:
            a = min(int(np.searchsorted(freqs, lo, side="left")), last)
            b = int(np.searchsorted(freqs, hi, side="left"))
            self._edges.append((a, max(min(b, len(freqs)), a + 1)))
        self._c_start = self._edges[0][0]
        va = min(int(np.searchsorted(freqs, _VOCAL_HZ[0], side="left")), last)
        vb = int(np.searchsorted(freqs, _VOCAL_HZ[1], side="left"))
        self._vocal_edge = (va, max(min(vb, len(freqs)), va + 1))
        self._vocal_agc = _BandAgc()
        self._vocal_smooth = AsymmetricSmoother(_VOCAL_ATTACK_S, _VOCAL_RELEASE_S)
        self._beat_times = deque(maxlen=_BPM_INTERVALS + 1)
        self._bpm = 0.0

        self._agc = [_BandAgc() for _ in BANDS_HZ]
        self._smooth = [AsymmetricSmoother(TAU_ATTACK_S, TAU_DECAY_S) for _ in BANDS_HZ]
        self._prev_mag = np.zeros(len(freqs), dtype=np.float32)

        self._crest_peak_db = _DB_MIN
        self._crest_ms = 0.0
        self._prev_low_raw = 0.0
        self._clock = 0.0
        self._last_beat_t = -1e9
        self._beat_count = 0
        self._beat_strength = 0.0
        self._centroid = 0.0
        self._silent_for = 0.0
        self._filled = 0

    def process(self, samples: np.ndarray) -> AudioFeatures:
        with self._lock:
            return self._process(samples)

    def feed_silence(self, blocks: int = 1, block_size: int = 1024, if_latest=None):
        """Render-thread helper: run zero blocks so levels keep decaying when capture stalls.

        Under the lock, does nothing (returns None) if a real block has replaced `if_latest`
        in the meantime, or if no real audio has arrived yet: zeros must not use up the
        warm-up that protects the first real block from a start-up click. Otherwise returns
        the new `latest`.
        """
        with self._lock:
            if self._filled < self.fft_size:
                return None
            if if_latest is not None and self.latest is not if_latest:
                return None
            zeros = np.zeros(block_size, dtype=np.float32)
            for _ in range(blocks):
                self._process(zeros)
            return self.latest

    def _process(self, samples: np.ndarray) -> AudioFeatures:
        x = np.asarray(samples, dtype=np.float32).reshape(-1)
        n = len(x)
        if n == 0:
            return self.latest
        dt = n / self.sample_rate
        self._clock += dt

        size = self.fft_size
        if n >= size:
            self._ring[:] = x[-size:]
        else:
            self._ring[:-n] = self._ring[n:]
            self._ring[-n:] = x

        if self._filled < size:
            # Warm-up: the ring is still part zeros, and the step into the signal would be read
            # as a broadband click. Stay silent until one full window of audio has arrived.
            self._filled += n
            if self._filled < size:
                return self.latest
        np.multiply(self._ring, self._window, out=self._buf)
        spec = np.fft.rfft(self._buf)
        power = spec.real ** 2 + spec.imag ** 2
        mag = np.sqrt(power)

        if float(np.dot(self._ring, self._ring)) / size < _SILENCE_RMS ** 2:
            self._silent_for += dt
        else:
            self._silent_for = 0.0
        is_silent = self._silent_for >= _SILENCE_HOLD_S

        # crest from the time domain: fast peak minus slow rms
        pk_db = max(20.0 * math.log10(float(np.max(np.abs(x))) + 1e-9), _DB_MIN)
        self._crest_peak_db = (pk_db if pk_db > self._crest_peak_db
                               else self._crest_peak_db - _CREST_PEAK_FALL_DB_S * dt)
        a = 1.0 - math.exp(-dt / _CREST_RMS_TAU_S)
        self._crest_ms += (float(np.dot(x, x)) / n - self._crest_ms) * a
        crest_db = self._crest_peak_db - 10.0 * math.log10(self._crest_ms + 1e-18)
        crest_norm = min(max((crest_db - _CREST_LO_DB) / _CREST_SPAN_DB, 0.0), 1.0)
        exponent = _CREST_EXP_BASE + _CREST_EXP_RANGE * (1.0 - crest_norm)
        inv_sens = 1.0 / max(self.sensitivity, 1e-3)

        levels = []
        low_raw = 0.0
        for i, (lo, hi) in enumerate(self._edges):  # three bands, not bins
            ms = float(power[lo:hi].sum()) * self._ms_scale
            raw = self._agc[i].update(ms, dt)
            if i == 0:
                low_raw = raw
            target = (raw ** exponent) ** inv_sens if raw > 0.0 else 0.0
            levels.append(self._smooth[i].update(target, dt))
        low, mid, high = levels

        va, vb = self._vocal_edge
        v_raw = self._vocal_agc.update(float(power[va:vb].sum()) * self._ms_scale, dt)
        vocal = self._vocal_smooth.update(v_raw, dt)

        # beats: rise in low-band raw level with a refractory period
        rise = low_raw - self._prev_low_raw
        self._prev_low_raw = low_raw
        self._beat_strength *= math.exp(-dt / _BEAT_STRENGTH_TAU_S)
        if rise > _BEAT_RISE and self._clock - self._last_beat_t >= _BEAT_REFRACTORY_S:
            self._last_beat_t = self._clock
            self._beat_count += 1
            self._beat_strength = min(rise, 1.0)
            self._update_bpm(self._clock)

        total = float(mag.sum())
        flux = float(np.maximum(mag - self._prev_mag, 0.0).sum()) / total if total > 1e-9 else 0.0
        self._prev_mag[:] = mag

        peak_hz = 0.0
        peak_mag = 0.0
        if not is_silent and total > 1e-9:
            m = mag[self._c_start:]
            c = float(np.dot(self._freqs[self._c_start:], m)) / max(float(m.sum()), 1e-9)
            self._centroid = min(max(math.log2(max(c, 1e-3) / 150.0)
                                     / math.log2(8000.0 / 150.0), 0.0), 1.0)
            i_lo = int(np.searchsorted(self._freqs, 55.0))
            i_hi = int(np.searchsorted(self._freqs, 5000.0))
            if i_hi > i_lo:
                rel_idx = int(np.argmax(mag[i_lo:i_hi]))
                peak_bin = i_lo + rel_idx
                if 0 < peak_bin < len(mag) - 1:
                    alpha = float(mag[peak_bin - 1])
                    beta = float(mag[peak_bin])
                    gamma = float(mag[peak_bin + 1])
                    denom = alpha - 2.0 * beta + gamma
                    delta = 0.5 * (alpha - gamma) / denom if abs(denom) > 1e-6 else 0.0
                    peak_hz = float((peak_bin + delta) * (self.sample_rate / self.fft_size))
                else:
                    peak_hz = float(self._freqs[peak_bin])
                peak_mag = float(mag[peak_bin])

        composite = 0.5 * low + 0.3 * mid + 0.2 * high
        # The bands fade out on silence, so energy fades with them instead of cutting to black.
        energy = max(composite, max(low, mid, high) * 0.85)

        self.latest = AudioFeatures(
            low=low, mid=mid, high=high, energy=energy,
            centroid=self._centroid, flux=min(flux, 1.0), crest=crest_norm,
            beat_strength=self._beat_strength, beat_count=self._beat_count,
            is_silent=is_silent, peak_hz=peak_hz, peak_mag=peak_mag,
            bpm=self._bpm, vocal=vocal)
        return self.latest

    def _update_bpm(self, t: float) -> None:
        self._beat_times.append(t)
        if len(self._beat_times) < _BPM_MIN_BEATS:
            return
        times = list(self._beat_times)
        ivals = sorted(b - a for a, b in zip(times, times[1:]))
        median = ivals[len(ivals) // 2] if len(ivals) % 2 else             0.5 * (ivals[len(ivals) // 2 - 1] + ivals[len(ivals) // 2])
        new = 60.0 / max(median, 1e-3)
        while new < _BPM_MIN:
            new *= 2.0
        while new > _BPM_MAX:
            new /= 2.0
        self._bpm = new if self._bpm == 0.0 else self._bpm + _BPM_SMOOTH * (new - self._bpm)
