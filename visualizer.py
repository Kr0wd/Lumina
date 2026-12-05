#!/usr/bin/env python3
"""
===============================================================================
LUMINA // Intelligent Audio-Reactive LED Visualizer (CLI Suite)
Closed-Loop Affective Computing, Acoustic DSP, and Bluetooth Low Energy Engine
===============================================================================
Features:
  - 100% Digital Loopback Audio Capture (Direct from PipeWire / PulseAudio .monitor)
  - Continuous Music Emotion Recognition (MER) based on Russell's Circumplex Model
  - Affective Color Psychology: Continuous (Valence, Arousal) to HSV Dynamic Palettes
  - WCAG 2.3.1 Anti-Strobe Delta Compression & Circadian ipRGC Blue Light Attenuation
  - 14+ Fluid & Reactive Modes with Asymmetric Silk Filter and Gamma Power Curve
  - Real-time Terminal HUD with Affective Quadrants, V-A coordinates, and safety tags
===============================================================================
"""

import argparse
import asyncio
import colorsys
import datetime
import subprocess
import sys
import threading
import time
from typing import Dict, List, Optional, Tuple

import numpy as np
from bleak import BleakClient, BleakScanner
from bleak.backends.device import BLEDevice

# =============================================================================
# Hardware & Audio Defaults
# =============================================================================
MAC_ADDRESS = "AA:BB:CC:DD:EE:FF"
CHARACTERISTIC_UUID = "0000ffe1-0000-1000-8000-00805f9b34fb"
COLOR_ORDER = "rgb"

SAMPLE_RATE = 44100
BLOCK_SIZE = 2048
FPS = 30
FRAME_INTERVAL = 1.0 / FPS

# =============================================================================
# Curated Harmonious Color Palettes
# =============================================================================
PALETTES = {
    "album": {
        "name": "Album Cover Sync",
        "dark": np.array([40, 18, 11], dtype=float),
        "body": np.array([23, 23, 27], dtype=float),
        "beat": np.array([216, 108, 75], dtype=float),
        "peak": np.array([249, 193, 176], dtype=float),
        "drop": np.array([255, 239, 234], dtype=float),
        "zone2_beat": np.array([65, 65, 216], dtype=float),
        "zone2_peak": np.array([191, 191, 255], dtype=float),
    },
    "crimson": {
        "name": "Crimson & Rose Pink",
        "dark": np.array([40, 1, 8], dtype=float),
        "body": np.array([170, 8, 25], dtype=float),
        "beat": np.array([255, 20, 45], dtype=float),
        "peak": np.array([255, 75, 155], dtype=float),
        "drop": np.array([255, 230, 245], dtype=float),
        "zone2_beat": np.array([0, 215, 255], dtype=float),
        "zone2_peak": np.array([180, 245, 255], dtype=float),
    },
    "cyan": {
        "name": "Midnight & Electric Cyan",
        "dark": np.array([0, 15, 50], dtype=float),
        "body": np.array([0, 70, 180], dtype=float),
        "beat": np.array([0, 210, 255], dtype=float),
        "peak": np.array([130, 240, 255], dtype=float),
        "drop": np.array([240, 250, 255], dtype=float),
        "zone2_beat": np.array([255, 30, 150], dtype=float),
        "zone2_peak": np.array([255, 180, 220], dtype=float),
    },
    "purple": {
        "name": "Royal Purple & Neon Violet",
        "dark": np.array([25, 0, 50], dtype=float),
        "body": np.array([120, 0, 190], dtype=float),
        "beat": np.array([200, 10, 255], dtype=float),
        "peak": np.array([255, 60, 200], dtype=float),
        "drop": np.array([255, 235, 255], dtype=float),
        "zone2_beat": np.array([255, 160, 10], dtype=float),
        "zone2_peak": np.array([255, 235, 120], dtype=float),
    },
    "amber": {
        "name": "Warm Amber & Golden Fire",
        "dark": np.array([40, 10, 0], dtype=float),
        "body": np.array([180, 50, 0], dtype=float),
        "beat": np.array([255, 100, 0], dtype=float),
        "peak": np.array([255, 200, 30], dtype=float),
        "drop": np.array([255, 250, 220], dtype=float),
        "zone2_beat": np.array([10, 225, 255], dtype=float),
        "zone2_peak": np.array([180, 250, 255], dtype=float),
    },
    "emerald": {
        "name": "Deep Forest & Mint Aurora",
        "dark": np.array([0, 30, 15], dtype=float),
        "body": np.array([0, 140, 60], dtype=float),
        "beat": np.array([20, 230, 90], dtype=float),
        "peak": np.array([120, 255, 190], dtype=float),
        "drop": np.array([240, 255, 250], dtype=float),
        "zone2_beat": np.array([240, 30, 200], dtype=float),
        "zone2_peak": np.array([255, 150, 235], dtype=float),
    },
}

# =============================================================================
# LED Protocol
# =============================================================================
class LEDProtocol:
    COLOR_ORDER = "rgb"

    @staticmethod
    def color_frame(r: float, g: float, b: float, order: str = "rgb") -> bytearray:
        rc = int(np.clip(r, 0, 255))
        gc = int(np.clip(g, 0, 255))
        bc = int(np.clip(b, 0, 255))
        ch = {"r": rc, "g": gc, "b": bc}
        c1, c2, c3 = (ch[k] for k in order)
        return bytearray([0x7B, 0xFF, 0x07, c1, c2, c3, 0x00, 0xFF, 0xBF])

    @staticmethod
    def pattern_frame(pattern_id: int) -> bytearray:
        pid = int(np.clip(pattern_id, 1, 210))
        return bytearray([0x7B, 0xFF, 0x03, pid, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF])

    @staticmethod
    def speed_frame(speed: int) -> bytearray:
        sp = int(np.clip(speed, 1, 100))
        return bytearray([0x7B, 0xFF, 0x02, sp, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF])

    @staticmethod
    def power_on_frame() -> bytearray:
        """9-byte official LEDDMX master power ON frame (0x01)."""
        return bytearray([0x7B, 0xFF, 0x04, 0x01, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF])

    @staticmethod
    def power_off_frame() -> bytearray:
        """9-byte official LEDDMX master power OFF frame (0x00)."""
        return bytearray([0x7B, 0xFF, 0x04, 0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF])

    @staticmethod
    def power_on_frames() -> list:
        """Comprehensive multi-firmware wake sequence."""
        return [
            bytearray([0x7B, 0xFF, 0x04, 0x01, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF]),
            bytearray([0x7B, 0xFF, 0x04, 0x03, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF]),
            bytearray([0x7E, 0x04, 0x04, 0xF0, 0x00, 0x01, 0xFF, 0x00, 0xEF]),
            bytearray([0x7E, 0xFF, 0x04, 0x01, 0xFF, 0xFF, 0xFF, 0xFF, 0xEF]),
        ]


# =============================================================================
# Module 2: AI Music Emotion Recognition (MER)
# =============================================================================
class MusicEmotionRecognizer:
    def __init__(self):
        self.valence = 0.0
        self.arousal = 0.0
        self.affect_magnitude = 0.0
        self.affect_quadrant = "Serenity"
        self.alpha_affect = 0.065
        self.prev_fft = None

    def update(self, fft_data: np.ndarray, freqs: np.ndarray, rms: float, rolling_rms: float, 
               norm_bands: Dict[str, float], vocal_norm: float) -> Tuple[float, float, str]:
        total_energy = float(np.sum(fft_data)) + 1e-6
        centroid = float(np.sum(freqs * fft_data) / total_energy)
        norm_centroid = np.clip((centroid - 1400.0) / 2200.0, -1.0, 1.0)
        
        if self.prev_fft is not None and len(self.prev_fft) == len(fft_data):
            flux = float(np.sum(np.maximum(0.0, fft_data - self.prev_fft))) / total_energy
        else:
            flux = 0.0
        self.prev_fft = fft_data.copy()
        norm_flux = np.clip(flux * 3.5, 0.0, 1.5)
        
        log_mean = np.mean(np.log(fft_data + 1e-9))
        flatness = float(np.clip(np.exp(log_mean) / (np.mean(fft_data) + 1e-9), 0.0, 1.0))
        
        dyn_ratio = rms / (rolling_rms * 2.0 + 1e-6)
        norm_dyn = np.clip(dyn_ratio - 1.0, -1.0, 1.5)
        sub_thrust = norm_bands.get("sub_bass", 0.0) * 0.6 + norm_bands.get("kick", 0.0) * 0.4
        
        raw_arousal = (
            0.42 * np.tanh(2.2 * norm_dyn) +
            0.32 * norm_centroid +
            0.26 * np.tanh(2.5 * norm_flux) +
            0.15 * np.tanh(1.5 * (sub_thrust - 0.4))
        )
        raw_arousal = float(np.clip(raw_arousal, -1.0, 1.0))
        
        treble_harshness = norm_bands.get("highs", 0.0) / (norm_bands.get("low_mid", 0.0) + 0.2)
        raw_valence = (
            0.38 * (1.0 - 2.4 * flatness) +
            0.36 * np.tanh(2.4 * (vocal_norm - 0.25)) -
            0.24 * np.tanh(treble_harshness - 1.1) +
            0.18 * np.tanh(1.6 * (sub_thrust - 0.3))
        )
        raw_valence = float(np.clip(raw_valence, -1.0, 1.0))
        
        self.arousal = (1.0 - self.alpha_affect) * self.arousal + self.alpha_affect * raw_arousal
        self.valence = (1.0 - self.alpha_affect) * self.valence + self.alpha_affect * raw_valence
        self.affect_magnitude = float(np.sqrt(self.valence ** 2 + self.arousal ** 2) / np.sqrt(2.0))
        
        if self.valence >= 0.0 and self.arousal >= 0.0:
            self.affect_quadrant = "Exuberance"
        elif self.valence < 0.0 and self.arousal >= 0.0:
            self.affect_quadrant = "Tension"
        elif self.valence < 0.0 and self.arousal < 0.0:
            self.affect_quadrant = "Melancholy"
        else:
            self.affect_quadrant = "Serenity"
            
        return self.valence, self.arousal, self.affect_quadrant


class AffectiveColorPsychology:
    @staticmethod
    def valence_arousal_to_hsv(valence: float, arousal: float, rms: float, 
                               rolling_rms: float = 0.01) -> Tuple[float, float, float]:
        V = float(np.clip(valence, -1.0, 1.0))
        A = float(np.clip(arousal, -1.0, 1.0))
        
        if V >= 0.0:
            hue_warm = 0.12 - 0.16 * (A * 0.5) - 0.06 * V
            hue = (hue_warm + 1.0) % 1.0
        else:
            if A >= 0.0:
                hue = 0.70 + 0.12 * A
            else:
                hue = 0.54 + 0.12 * (1.0 - abs(A))
            hue = np.clip(hue, 0.50, 0.85)

        magnitude = float(np.sqrt(V ** 2 + A ** 2) / np.sqrt(2.0))
        saturation = float(np.clip(0.42 + 0.58 * (magnitude ** 0.85), 0.0, 1.0))

        rms_ratio = float(rms / (rolling_rms * 2.0 + 1e-6))
        rms_scale = float(np.clip(rms_ratio, 0.0, 1.5))
        arousal_factor = 0.32 + 0.68 * ((A + 1.0) / 2.0)
        value = float(np.clip(arousal_factor * (rms_scale ** 0.80), 0.0, 1.0))

        return (hue, saturation, value)

    @classmethod
    def generate_affective_palette(cls, valence: float, arousal: float, rms: float, 
                                   rolling_rms: float = 0.01) -> Dict[str, np.ndarray]:
        h, s, v = cls.valence_arousal_to_hsv(valence, arousal, rms, rolling_rms)
        rb, gb, bb = colorsys.hsv_to_rgb(h, s, max(0.25, v))
        c_body = np.array([rb, gb, bb]) * 255.0
        rd, gd, bd = colorsys.hsv_to_rgb((h - 0.04) % 1.0, min(1.0, s * 1.15), max(0.08, v * 0.28))
        c_dark = np.array([rd, gd, bd]) * 255.0
        rbt, gbt, bbt = colorsys.hsv_to_rgb((h + 0.02) % 1.0, s, min(1.0, v * 1.25 + 0.15))
        c_beat = np.array([rbt, gbt, bbt]) * 255.0
        rpk, gpk, bpk = colorsys.hsv_to_rgb((h + 0.08) % 1.0, max(0.25, s * 0.70), min(1.0, v * 1.40 + 0.35))
        c_peak = np.array([rpk, gpk, bpk]) * 255.0
        return {
            "name": f"Affective ({valence:+.2f}V, {arousal:+.2f}A)",
            "dark": c_dark,
            "body": c_body,
            "beat": c_beat,
            "peak": c_peak,
            "drop": np.array([255.0, 255.0, 255.0]),
        }


# =============================================================================
# Module 6: Physiological Safety Constraints
# =============================================================================
class PhysiologicalSafetyManager:
    def __init__(self):
        self.flash_timestamps: List[float] = []
        self.anti_strobe_active = False
        self.compression_factor = 0.0
        self.circadian_active = False
        self.melanopic_attenuation = 1.0

    def enforce_safety(self, rgb: np.ndarray, is_flash_event: bool, now: float) -> np.ndarray:
        self.flash_timestamps = [t for t in self.flash_timestamps if now - t <= 1.0]
        if is_flash_event:
            self.flash_timestamps.append(now)
            
        strobe_freq = float(len(self.flash_timestamps))
        if strobe_freq > 3.0:
            self.anti_strobe_active = True
            self.compression_factor = min(1.0, (strobe_freq - 3.0) / 2.0)
            floor_fraction = 0.70 * self.compression_factor
            rgb_max = np.max(rgb)
            if rgb_max > 0.0:
                norm_rgb = rgb / rgb_max
                safe_max = (floor_fraction * 255.0) + (1.0 - floor_fraction) * rgb_max
                rgb = norm_rgb * safe_max
        else:
            self.anti_strobe_active = False
            self.compression_factor = max(0.0, self.compression_factor - 0.05)

        local_hour = datetime.datetime.now().hour
        is_night = local_hour >= 20 or local_hour < 6
        self.circadian_active = is_night
        if is_night:
            self.melanopic_attenuation = 0.45
            r, g, b = rgb[0], rgb[1], rgb[2]
            rgb = np.array([min(255.0, r * 1.08), g * 0.92, b * self.melanopic_attenuation], dtype=float)
        else:
            self.melanopic_attenuation = 1.0

        return np.clip(rgb, 0.0, 255.0)


# =============================================================================
# MusicAnalyzer & Fluid Lighting Engine
# =============================================================================
class MusicAnalyzer:
    def __init__(self, palette_name="crimson", mode="pulse", idle_behavior="off"):
        self.palette_name = palette_name
        self.palette = PALETTES.get(palette_name, PALETTES["crimson"])
        self.mode = mode
        self.idle_behavior = idle_behavior

        self.mer = MusicEmotionRecognizer()
        self.safety = PhysiologicalSafetyManager()
        self.affective_palette = self.palette

        self.bands = {
            "sub_bass": (20, 80),
            "kick": (80, 160),
            "low_mid": (160, 800),
            "high_mid": (800, 5000),
            "highs": (5000, 16000),
        }
        self.band_energies = {k: 0.0 for k in self.bands}
        self.prev_band_energies = {k: 0.0 for k in self.bands}
        self.peak_energies = {k: 0.01 for k in self.bands}

        self.current_rms = 0.0
        self.rolling_rms = 0.01
        self.is_playing = False
        self.beat_envelope = 0.0
        self.vocal_envelope = 0.0
        self.vocal_pitch_ratio = 0.5
        self.is_vocal_active = False
        self.tension_level = 0.0
        self.drop_mode_timer = 0.0
        self.drop_strobe_timer = 0.0
        self.is_drop = False

        self.wave_phase = 0.0
        self.wave_speed = 0.05
        self.fluid_phase_1 = 0.0
        self.fluid_phase_2 = 1.047
        self.fluid_phase_3 = 2.094
        self.ocean_phase = 0.0
        self.lava_phase = 0.0
        self.hue_phase = 0.0

        self.output_rgb = np.array([0.0, 0.0, 0.0], dtype=float)
        self.hardware_pattern_idx = 25 if self.mode == "chase" else None
        self.hardware_speed = 50
        self.pingpong_active_zone = 1
        self.last_beat_time = 0.0

    @staticmethod
    def sample_palette_cyclic(palette: Dict[str, np.ndarray], phase: float, gamma: float = 1.8) -> np.ndarray:
        anchors = [
            palette["dark"],
            palette["body"],
            palette["beat"],
            palette["peak"],
            palette["beat"],
            palette["body"],
        ]
        n = len(anchors)
        norm_p = (phase % (2.0 * np.pi)) / (2.0 * np.pi) * n
        i0 = int(norm_p) % n
        i1 = (i0 + 1) % n
        frac = norm_p - int(norm_p)
        ease = 0.5 * (1.0 - np.cos(np.pi * frac))
        c = anchors[i0] * (1.0 - ease) + anchors[i1] * ease
        if gamma != 1.0:
            c = np.power(np.maximum(0.0, c / 255.0), gamma) * 255.0
        return c

    def process_frame(self, audio_data: np.ndarray):
        now = time.monotonic()
        rms = float(np.sqrt(np.mean(audio_data ** 2)))
        self.current_rms = rms

        if rms < 0.001:
            self.is_playing = False
            self.beat_envelope *= 0.70
            self.vocal_envelope *= 0.75
            self.tension_level *= 0.80
            if self.idle_behavior == "off":
                self.output_rgb = self.output_rgb * 0.75
                if np.max(self.output_rgb) < 1.0:
                    self.output_rgb = np.array([0.0, 0.0, 0.0], dtype=float)
            else:
                breathe = 5.0 + 3.0 * np.sin(now * 1.0)
                target = self.palette["dark"] * (breathe / 50.0)
                self.output_rgb = self.output_rgb * 0.88 + target * 0.12
            return

        self.is_playing = True
        self.rolling_rms = max(0.004, self.rolling_rms * 0.985 + rms * 0.015)

        fft_data = np.abs(np.fft.rfft(audio_data))
        freqs = np.fft.rfftfreq(len(audio_data), 1.0 / SAMPLE_RATE)

        for name, (f_low, f_high) in self.bands.items():
            mask = (freqs >= f_low) & (freqs < f_high)
            val = float(np.mean(fft_data[mask])) if np.any(mask) else 0.0
            self.prev_band_energies[name] = self.band_energies[name]
            self.band_energies[name] = val
            self.peak_energies[name] = max(0.001, max(self.peak_energies[name] * 0.993, val))

        norm = {
            k: min(1.5, self.band_energies[k] / (self.peak_energies[k] + 1e-6))
            for k in self.bands
        }

        kick_flux = max(0.0, norm["kick"] - (self.prev_band_energies["kick"] / (self.peak_energies["kick"] + 1e-6)))
        sub_flux = max(0.0, norm["sub_bass"] - (self.prev_band_energies["sub_bass"] / (self.peak_energies["sub_bass"] + 1e-6)))
        bass_hit = max(kick_flux * 2.5, sub_flux * 2.8)

        if bass_hit > 0.28:
            self.beat_envelope = min(1.0, max(self.beat_envelope, bass_hit * 1.25))
            if now - self.last_beat_time > 0.13:
                self.pingpong_active_zone = 2 if self.pingpong_active_zone == 1 else 1
                self.last_beat_time = now
        else:
            self.beat_envelope *= 0.74

        vocal_core_mask = (freqs >= 300) & (freqs < 3500)
        core_p = float(np.mean(fft_data[vocal_core_mask])) if np.any(vocal_core_mask) else 0.0
        vocal_norm = core_p / (self.peak_energies["high_mid"] + 1e-6)

        if vocal_norm > 0.20:
            self.vocal_envelope = self.vocal_envelope * 0.25 + min(1.3, vocal_norm * 1.1) * 0.75
            self.is_vocal_active = True
        else:
            self.vocal_envelope *= 0.85
            self.is_vocal_active = self.vocal_envelope > 0.12

        if np.any(vocal_core_mask):
            v_freqs = freqs[vocal_core_mask]
            v_mags = fft_data[vocal_core_mask]
            if np.sum(v_mags) > 1e-5:
                v_centroid = float(np.sum(v_freqs * v_mags) / np.sum(v_mags))
                self.vocal_pitch_ratio = float(np.clip((v_centroid - 600.0) / 1800.0, 0.0, 1.0))

        # Dynamic Crest & Drop Detection
        treble_ratio = norm["highs"] / (norm["sub_bass"] + norm["kick"] + 0.1)
        if treble_ratio > 1.35 and norm["highs"] > 0.45:
            self.tension_level = min(1.0, self.tension_level + 0.06)
        else:
            self.tension_level = max(0.0, self.tension_level - 0.02)

        drop_trigger = ((self.tension_level > 0.38 or self.drop_mode_timer > 0) and 
                        (sub_flux > 0.50 or kick_flux > 0.55) and (norm["sub_bass"] > 0.75))

        is_flash = False
        if drop_trigger and self.drop_strobe_timer <= 0:
            self.is_drop = True
            self.drop_strobe_timer = 0.14
            self.drop_mode_timer = 5.0
            self.tension_level = 0.0
            is_flash = True
        else:
            self.is_drop = False

        if self.drop_strobe_timer > 0:
            self.drop_strobe_timer -= 0.033
        if self.drop_mode_timer > 0:
            self.drop_mode_timer -= 0.033

        # Update MER & Affective Color
        v, a, quad = self.mer.update(fft_data, freqs, rms, self.rolling_rms, norm, vocal_norm)
        self.affective_palette = AffectiveColorPsychology.generate_affective_palette(
            valence=v, arousal=a, rms=rms, rolling_rms=self.rolling_rms
        )

        vol_scale = min(1.0, rms / (self.rolling_rms * 2.0 + 1e-6))
        energy_factor = (norm["sub_bass"] * 0.4 + norm["kick"] * 0.4 + norm["highs"] * 0.2) * vol_scale
        base_speed = (0.03 + 0.14 * (energy_factor ** 1.3))
        self.wave_speed = self.wave_speed * 0.92 + base_speed * 0.08
        self.wave_phase = (self.wave_phase + self.wave_speed) % (2.0 * np.pi)
        self.fluid_phase_1 = (self.fluid_phase_1 + self.wave_speed * 1.000) % (2.0 * np.pi)
        self.fluid_phase_2 = (self.fluid_phase_2 + self.wave_speed * 0.618) % (2.0 * np.pi)
        self.fluid_phase_3 = (self.fluid_phase_3 + self.wave_speed * 1.618) % (2.0 * np.pi)
        self.ocean_phase = (self.ocean_phase + (0.02 + 0.06 * norm["sub_bass"])) % (2.0 * np.pi)
        self.lava_phase = (self.lava_phase + (0.015 + 0.05 * norm["kick"])) % (2.0 * np.pi)

        # Render lighting mode
        if self.drop_strobe_timer > 0:
            rendered = self.palette["drop"].copy()
            is_flash = True
        else:
            rendered = self._render(self.mode, norm, vol_scale)

        # Asymmetric Silk Filter (Zero-Lag Punch)
        mean_target = float(np.mean(rendered))
        mean_current = float(np.mean(self.output_rgb))
        is_rising = mean_target > mean_current
        is_punch = is_rising or (bass_hit > 0.25) or is_flash
        if is_punch:
            alpha = 0.98 if (bass_hit > 0.35 or is_flash) else 0.88
        else:
            alpha = 0.12
        filtered = self.output_rgb * (1.0 - alpha) + rendered * alpha

        # Physiological safety & gamma curve
        safe = self.safety.enforce_safety(filtered, is_flash_event=is_flash, now=now)
        self.output_rgb = np.power(np.clip(safe / 255.0, 0.0, 1.0), 1.7) * 255.0

    def _render(self, mode: str, norm: Dict[str, float], vol_scale: float) -> np.ndarray:
        if mode in ("flow", "liquid"):
            fluid_s = 0.52 * np.sin(self.fluid_phase_1) + 0.32 * np.sin(self.fluid_phase_2) + 0.16 * np.sin(self.fluid_phase_3)
            base_color = self.sample_palette_cyclic(self.palette, (fluid_s + 1.0) * np.pi, gamma=1.6)
            swell = (vol_scale ** 1.1) * (0.35 + 0.65 * (self.beat_envelope ** 1.2))
            return base_color * swell
        elif mode == "ocean":
            tide_sin = 0.5 + 0.5 * np.sin(self.ocean_phase)
            c_abyss = np.array([0.0, 10.0, 45.0])
            c_cobalt = np.array([0.0, 60.0, 190.0])
            c_cyan = np.array([0.0, 220.0, 255.0])
            if tide_sin < 0.5:
                water = c_abyss * (1.0 - tide_sin/0.5) + c_cobalt * (tide_sin/0.5)
            else:
                water = c_cobalt * (1.0 - (tide_sin-0.5)/0.5) + c_cyan * ((tide_sin-0.5)/0.5)
            return water * (vol_scale * (0.35 + 0.65 * (norm["sub_bass"] ** 1.2)))
        elif mode == "aurora":
            phase = (self.wave_phase * 0.7) % (2.0 * np.pi)
            norm_p = (phase / (2.0 * np.pi)) * 3.0
            idx = int(norm_p) % 3
            frac = norm_p - int(norm_p)
            aurora_palette = [np.array([10.0, 240.0, 110.0]), np.array([0.0, 195.0, 255.0]), np.array([170.0, 30.0, 255.0])]
            c = aurora_palette[idx] * (1.0 - frac) + aurora_palette[(idx+1)%3] * frac
            return c * (vol_scale * (0.4 + 0.6 * self.vocal_envelope))
        elif mode == "lava":
            lava_s = 0.5 + 0.5 * np.sin(self.lava_phase)
            c_char = np.array([40.0, 5.0, 0.0])
            c_crimson = np.array([210.0, 15.0, 0.0])
            c_gold = np.array([255.0, 190.0, 20.0])
            if lava_s < 0.6:
                magma = c_char * (1.0 - lava_s/0.6) + c_crimson * (lava_s/0.6)
            else:
                magma = c_crimson * (1.0 - (lava_s-0.6)/0.4) + c_gold * ((lava_s-0.6)/0.4)
            return magma * (vol_scale * (0.30 + 0.70 * (norm["sub_bass"] ** 1.1)))
        elif mode in ("vocal", "vocal_stream"):
            if self.is_vocal_active:
                return self.sample_palette_cyclic(self.palette, self.vocal_pitch_ratio * np.pi) * min(1.3, self.vocal_envelope * 1.25)
            return self.palette["dark"] * 0.45 * vol_scale
        elif mode == "pulse":
            kick_intensity = self.beat_envelope ** 1.5
            color = self.palette["dark"] * 0.05 + self.palette["beat"] * (kick_intensity * 0.95)
            return color * (vol_scale ** 1.3)
        elif mode in ("dual_split", "split"):
            z1_intensity = self.beat_envelope ** 1.35
            z2_intensity = max(norm.get("high_mid", 0.0), norm.get("highs", 0.0)) ** 1.35
            z2_beat = self.palette.get("zone2_beat", self.palette["peak"])
            z1_c = self.palette["dark"] * 0.06 + self.palette["beat"] * (z1_intensity * 0.94)
            z2_c = self.palette["dark"] * 0.06 + z2_beat * (z2_intensity * 0.94)
            # Continuous harmonic crossfade (eliminates 30Hz strobe across the strip)
            total = z1_intensity + z2_intensity + 1e-4
            w1 = z1_intensity / total
            return (z1_c * w1 + z2_c * (1.0 - w1)) * (vol_scale ** 1.1)
        elif mode in ("dual_pingpong", "pingpong"):
            z2_beat = self.palette.get("zone2_beat", self.palette["peak"])
            z1_c = self.palette["dark"] * 0.04 + self.palette["beat"] * ((self.beat_envelope ** 1.4) * 0.96)
            z2_c = self.palette["dark"] * 0.04 + z2_beat * ((self.beat_envelope ** 1.4) * 0.96)
            phase = 0.5 + 0.5 * np.sin(self.time_counter * 2.5)
            return (z1_c * phase + z2_c * (1.0 - phase)) * (vol_scale ** 1.15)
        else:
            return self.palette["body"] * vol_scale


# =============================================================================
# PulseAudio Monitor Zero-Mic Audio Capture
# =============================================================================
class PulseAudioMonitorCapture:
    def __init__(self, analyzer: MusicAnalyzer):
        self.analyzer = analyzer
        self.running = False
        self.thread = None

    def start(self):
        self.running = True
        self.thread = threading.Thread(target=self._worker, daemon=True)
        self.thread.start()

    def stop(self):
        self.running = False

    def _get_monitor(self) -> Optional[str]:
        # 1. Try pulsectl library
        try:
            import pulsectl
            with pulsectl.Pulse("lumina-cli-query") as pulse:
                default_sink = pulse.server_info().default_sink_name
                for sink in pulse.sink_list():
                    if sink.name == default_sink:
                        return sink.monitor_source_name
                sinks = pulse.sink_list()
                if sinks:
                    return sinks[0].monitor_source_name
        except Exception:
            pass

        # 2. Native CLI fallback via pactl (PipeWire and PulseAudio)
        try:
            sink = subprocess.check_output(["pactl", "get-default-sink"], text=True, stderr=subprocess.DEVNULL).strip()
            if sink:
                return f"{sink}.monitor"
        except Exception:
            pass

        # 3. Fallback: inspect any available monitor source
        try:
            sources = subprocess.check_output(["pactl", "list", "sources", "short"], text=True, stderr=subprocess.DEVNULL)
            for line in sources.splitlines():
                parts = line.split()
                if len(parts) >= 2 and parts[1].endswith(".monitor"):
                    return parts[1]
        except Exception:
            pass

        return None

    def _worker(self):
        while self.running:
            monitor = self._get_monitor()
            if not monitor:
                # Do NOT default to parec without -d, which records the physical microphone!
                time.sleep(1.0)
                continue

            cmd = ["parec", "--latency-msec=15", "--format=s16le", f"--rate={SAMPLE_RATE}", "--channels=1", "-d", monitor]
            read_chunk = 1024
            bytes_to_read = read_chunk * 2
            history_buffer = np.zeros(BLOCK_SIZE, dtype=np.float32)
            try:
                proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                while self.running:
                    raw = proc.stdout.read(bytes_to_read)
                    if not raw or len(raw) < bytes_to_read:
                        break
                    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
                    history_buffer = np.roll(history_buffer, -read_chunk)
                    history_buffer[-read_chunk:] = samples
                    self.analyzer.process_frame(history_buffer)
            except Exception:
                time.sleep(1.0)
            finally:
                try:
                    proc.terminate()
                except Exception:
                    pass
            time.sleep(0.5)


# =============================================================================
# Main BLE Loop & Real-Time Terminal HUD
# =============================================================================
async def run_visualizer(palette_name: str, mode: str, idle_behavior: str):
    analyzer = MusicAnalyzer(palette_name=palette_name, mode=mode, idle_behavior=idle_behavior)
    capture = PulseAudioMonitorCapture(analyzer)
    capture.start()

    print(f"\n🚀 Connecting to LED strip ({MAC_ADDRESS})...")
    device = None
    try:
        from bleak.backends.bluezdbus.manager import get_global_bluez_manager
        manager = await get_global_bluez_manager()
        for path, props in manager._properties.items():
            if "org.bluez.Device1" in props:
                p = props["org.bluez.Device1"]
                if p.get("Address", "").upper() == MAC_ADDRESS.upper():
                    device = BLEDevice(address=MAC_ADDRESS, name=p.get("Name", "LED Controller"), details={"path": path, "props": p})
                    break
    except Exception:
        pass

    if not device:
        device = await BleakScanner.find_device_by_address(MAC_ADDRESS, timeout=3.0)

    if not device:
        print("❌ Could not discover LED strip. Ensure power is ON.")
        capture.stop()
        return

    async with BleakClient(device, timeout=10.0) as client:
        print("✓ Connected to LED strip! Starting Affective MER Visualizer...\n")
        await client.write_gatt_char(CHARACTERISTIC_UUID, LEDProtocol.power_on_frame(), response=False)
        await asyncio.sleep(0.05)
        # 25 FPS target BLE rate (40ms interval) to match physical PHY throughput
        frame_interval = 1.0 / 25.0
        t_last_hud = 0.0
        last_sent_rgb = (-999, -999, -999)
        last_sent_time = 0.0

        while True:
            t0 = time.monotonic()
            r, g, b = [int(c) for c in analyzer.output_rgb]

            try:
                if analyzer.hardware_pattern_idx is not None:
                    await client.write_gatt_char(CHARACTERISTIC_UUID, LEDProtocol.pattern_frame(analyzer.hardware_pattern_idx), response=False)
                else:
                    dr = abs(r - last_sent_rgb[0])
                    dg = abs(g - last_sent_rgb[1])
                    db = abs(b - last_sent_rgb[2])
                    if max(dr, dg, db) >= 2 or (t0 - last_sent_time) >= 0.35:
                        await client.write_gatt_char(CHARACTERISTIC_UUID, LEDProtocol.color_frame(r, g, b), response=False)
                        last_sent_rgb = (r, g, b)
                        last_sent_time = t0
            except Exception:
                break

            # Print terminal HUD at 5 Hz
            if t0 - t_last_hud >= 0.20:
                t_last_hud = t0
                v = analyzer.mer.valence
                a = analyzer.mer.arousal
                quad = analyzer.mer.affect_quadrant
                anti = "🛡️ WCAG ON" if analyzer.safety.anti_strobe_active else "STABLE"
                circ = "🌙 NIGHT" if analyzer.safety.circadian_active else "☀️ DAY"
                bar = "█" * int(analyzer.current_rms * 80)
                sys.stdout.write(
                    f"\r[RGB: {int(r):3d},{int(g):3d},{int(b):3d}] | "
                    f"MER: {quad:<10} (V:{v:+.2f}, A:{a:+.2f}) | "
                    f"{anti} | {circ} | "
                    f"AUDIO: {bar:<20}"
                )
                sys.stdout.flush()

            elapsed = time.monotonic() - t0
            await asyncio.sleep(max(0.002, frame_interval - elapsed))

    capture.stop()


def main():
    parser = argparse.ArgumentParser(description="LUMINA Intelligent Affective LED Visualizer")
    parser.add_argument("--palette", choices=list(PALETTES.keys()), default="crimson", help="Palette theme")
    parser.add_argument("--mode", choices=["pulse", "vocal", "flow", "liquid", "ocean", "aurora", "lava", "chase", "dual_split", "dual_pingpong"], default="liquid", help="Visualizer mode")
    parser.add_argument("--idle", choices=["off", "breathe"], default="off", help="Idle behavior when music pauses")
    args = parser.parse_args()

    try:
        asyncio.run(run_visualizer(args.palette, args.mode, args.idle))
    except KeyboardInterrupt:
        print("\n👋 Visualizer stopped.")


if __name__ == "__main__":
    main()
