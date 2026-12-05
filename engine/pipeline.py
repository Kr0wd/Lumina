"""Last stage of every frame: fade, anti-strobe, night colour, gamma with dither, power budget.

Input frames are float32 (NUM_LEDS, 3) sRGB-encoded ("perceptual") values in [0, 1]; the
output is uint8 (NUM_LEDS, 3) LED duty. Everything is vectorised over the strip, and a pixel
that is exactly 0 on the way in is exactly 0 on the way out.
"""
from __future__ import annotations

import datetime

import numpy as np

from engine.color import GAMMA_LUT
from engine.config import GAMMA, LED_MA_FULL, NUM_LEDS, POWER_BUDGET_MA
from engine.motion import ease_in_out_cubic

_FLASH_SWING = 0.10        # opposing linear-light swing (fraction of full scale); a pair is one flash
_MAX_FLASHES_PER_S = 3     # WCAG 2.3.1: no more than three flashes in any one second
_LIMITED_RANGE = 0.08      # while limiting, luminance and red swing at most this much over a second
_RELEASE_PER_S = 2.0       # limiter gain recovers at this rate (full recovery in 0.5 s)
_LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
_FLASH_WINDOW_S = 1.0
_DARK_DUTY = 2.0           # below this duty a pixel bypasses dither (flicker is most visible when dark)
_NIGHT_GAIN = np.array([1.08, 0.92, 0.65], dtype=np.float32)   # R, G, B after sunset (blue 0.45 left saturated blues at duty 38/255)
_GAMMA_TABLE = (np.arange(256, dtype=np.float64) / 255.0) ** GAMMA * 255.0
_GRID = np.arange(256, dtype=np.float64)
_BASE_MA = NUM_LEDS  # 1 mA idle draw per LED


def _is_night(hour: int) -> bool:
    return hour >= 20 or hour < 6


class FrameFinisher:
    def __init__(self, dither: bool = True, circadian: bool = True):
        self.dither = dither
        self.circadian = circadian

        self.fade_gain = 1.0
        self._fade_len = 0.0
        self._fade_t = 0.0

        self.anti_strobe_active = False
        self.circadian_active = False
        self.melanopic_attenuation = 1.0

        self._clock = 0.0
        self._flashes: list[float] = []
        self._window: list[tuple[float, float, float]] = []   # (time, luminance, red) over the last second
        # per signal (luminance, red): [last turning point, direction, swings in the current pair]
        self._det = [[0.0, 0, 0], [0.0, 0, 0]]
        self._limit_gain = 1.0
        self._err = np.zeros((NUM_LEDS, 3), dtype=np.float32)

    # -- public ---------------------------------------------------------------
    def start_fade_in(self, seconds: float = 0.5) -> None:
        self._fade_len = max(float(seconds), 1e-6)
        self._fade_t = 0.0
        self.fade_gain = 0.0

    @staticmethod
    def estimate_ma(frame_u8: np.ndarray) -> float:
        return float(np.asarray(frame_u8, dtype=np.int64).sum()) / 255.0 * LED_MA_FULL / 3.0 + _BASE_MA

    def finish(self, frame: np.ndarray, dt: float, hour: int | None = None,
               encoded: bool = False) -> np.ndarray:
        f = np.clip(np.asarray(frame, dtype=np.float32), 0.0, 1.0)

        if self._fade_len > 0.0:                                   # 1. fade gain
            self._fade_t += dt
            p = min(1.0, self._fade_t / self._fade_len)
            self.fade_gain = float(ease_in_out_cubic(p))
            if p >= 1.0:
                self._fade_len = 0.0
        if self.fade_gain != 1.0:
            f = f * np.float32(self.fade_gain)

        f = self._limit_flashes(f, dt, encoded)                             # 2. flash limiter
        f = self._night_colour(f, hour)                            # 3. circadian

        if encoded:                                                # 4. gamma (skipped if encoded)
            out = np.rint(f * 255.0).astype(np.uint8)
        elif self.dither:
            out = self._dithered_gamma(f)
        else:
            out = GAMMA_LUT[np.rint(f * 255.0).astype(np.intp)]

        return self._fit_power(out)                                # 5. power budget

    # -- stages ---------------------------------------------------------------
    def _limit_flashes(self, f: np.ndarray, dt: float, encoded: bool) -> np.ndarray:
        self._clock += dt
        now = self._clock
        # Emitted light: perceptual ** GAMMA, or the value itself for encoded (duty) frames.
        lin = f if encoded else np.power(f, GAMMA)
        lum = float((lin @ _LUMA).mean())
        # Saturated-red term (WCAG red flash): how much red exceeds green and blue.
        red = float(np.clip(lin[:, 0] - lin[:, 1] - lin[:, 2], 0.0, 1.0).mean())

        flashed = False
        for i, v in enumerate((lum, red)):
            # An opposing swing of more than 10% from the last turning point is half a flash;
            # WCAG 2.3.1 counts a pair of opposing changes (rise then fall) as one flash.
            ext, direction, half = self._det[i]
            d = v - ext
            sign = 1 if d > 0 else -1
            if abs(d) > _FLASH_SWING and sign != direction:
                if half:
                    flashed = True
                self._det[i] = [v, sign, 1 - half]
            elif d * direction > 0:
                self._det[i][0] = v  # same direction, further along: extend the extremum
        if flashed:
            self._flashes.append(now)
        self._flashes = [t for t in self._flashes if now - t <= _FLASH_WINDOW_S]
        self._window = [w for w in self._window if now - w[0] <= _FLASH_WINDOW_S]
        self._window.append((now, lum, red))

        if len(self._flashes) > _MAX_FLASHES_PER_S:
            # Scale so that neither signal swings more than _LIMITED_RANGE over the last second.
            lums = [w[1] for w in self._window]
            reds = [w[2] for w in self._window]
            span = max(max(lums) - min(lums), max(reds) - min(reds), 1e-9)
            self._limit_gain = min(self._limit_gain, _LIMITED_RANGE / span, 1.0)
        else:
            # Release slowly, so recovery is a ramp rather than one more flash.
            self._limit_gain = min(1.0, self._limit_gain + _RELEASE_PER_S * dt)
        self.anti_strobe_active = self._limit_gain < 1.0

        if self.anti_strobe_active:
            # Pure gain scaling: a pixel at exactly 0 stays 0. Light is linear in duty.
            g = self._limit_gain if encoded else self._limit_gain ** (1.0 / GAMMA)
            f = f * np.float32(g)
        return f

    def _night_colour(self, f: np.ndarray, hour: int | None) -> np.ndarray:
        if not self.circadian:
            self.circadian_active = False
            self.melanopic_attenuation = 1.0
            return f
        if hour is None:
            hour = datetime.datetime.now().hour
        self.circadian_active = _is_night(hour)
        if not self.circadian_active:
            self.melanopic_attenuation = 1.0
            return f
        self.melanopic_attenuation = float(_NIGHT_GAIN[2])
        return np.minimum(f * _NIGHT_GAIN, 1.0)

    def _dithered_gamma(self, f: np.ndarray) -> np.ndarray:
        duty = np.interp(f.astype(np.float64) * 255.0, _GRID, _GAMMA_TABLE)
        dark = duty < _DARK_DUTY
        t = duty + self._err
        out = np.floor(t + 0.5)
        np.clip(out, 0.0, 255.0, out=out)
        out = np.where(dark, np.rint(duty), out)           # exact 0 stays 0; darks never toggle
        self._err = np.where(dark, 0.0, t - out).astype(np.float32)
        return out.astype(np.uint8)

    @staticmethod
    def _fit_power(out: np.ndarray) -> np.ndarray:
        total = int(out.sum(dtype=np.int64))
        ma = total / 255.0 * LED_MA_FULL / 3.0 + _BASE_MA
        if ma <= POWER_BUDGET_MA:
            return out
        scale = (POWER_BUDGET_MA - _BASE_MA) * 3.0 * 255.0 / (LED_MA_FULL * total)
        return np.floor(out.astype(np.float64) * scale).astype(np.uint8)
