#!/usr/bin/env python3
"""
===============================================================================
LUMINA // Intelligent Audio-Reactive LED Visualizer Suite
Closed-Loop Affective Computing, Acoustic DSP, and Bluetooth Low Energy (BLE) Engine
===============================================================================
Architecture & Modules:
  - Module 1: Audio Capture & Zero-Mic DSP Pipeline (PipeWire/PulseAudio loopback, 32-band FFT,
              Sub-Bass 20-80Hz, Kick 80-160Hz, Vocal Formant 300-3500Hz, Highs 5-16kHz, Drop Detector)
  - Module 2: AI Music Emotion Recognition (MER) & Color Psychology (Russell's Circumplex V-A,
              Affective HSV Transformation, Dynamic 4-Tier Palettes)
  - Module 3: Track Intelligence & Auto-Pilot Director (DBus MPRIS2 metadata + Affective Trajectory)
  - Module 4: Fluidity Visual Engine (Continuous Cosine Smoothstep, Golden Ratio Harmonics,
              Asymmetric Silk Filter, Perceptual Gamma Power Curve gamma=1.6-1.8)
  - Module 5: Dual Output Delivery (30 FPS WebSocket Telemetry, 9-Byte BLE GATT Protocol)
  - Module 6: Physiological Safety Constraints (WCAG 2.3.1 Anti-Strobe Delta Compression,
              Circadian Post-Sunset ipRGC Blue Light Attenuation)
===============================================================================
"""

import asyncio
import base64
import colorsys
import datetime
import io
import json
import logging
import math
import os
import re
import socket
import subprocess
import sys
import threading

if sys.platform == "win32":
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if sys.stderr and hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
import time
import urllib.parse
import urllib.request
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image
from aiohttp import web
from engine.security import bind_host, security_middleware

if TYPE_CHECKING:
    from bleak import BleakClient
    from bleak.backends.device import BLEDevice

# =============================================================================
# Hardware & Communication Constants
# =============================================================================
STRIP_MAC = os.environ.get("LUMINA_BLE_MAC", "AA:BB:CC:DD:EE:FF")  # legacy BLE path only
CHARACTERISTIC_UUID = "0000ffe1-0000-1000-8000-00805f9b34fb"

# Hardware Output Mode: "wled" (ESP32 High-Speed UDP DDP) or "ble" (Legacy Bluetooth)
OUTPUT_MODE = "wled"
WLED_HOST = "192.168.1.100"
WLED_PORT = 4048
WLED_NUM_LEDS = 148
SAMPLE_RATE = 44100
CHUNK_SIZE = 2048
FPS = 30
SEND_TIMEOUT_S = 0.3             # a telemetry client slower than this is dropped
HIDDEN_INTERVAL_S = 1.0          # telemetry period for a hidden panel
SLOW_REFRESH_S = 0.5             # how often the rarely-changing fields are rechecked
MIN_TELEMETRY_HZ_INTERVAL_S = 0.1
FRAME_INTERVAL = 1.0 / FPS
PRESETS_FILE = os.path.expanduser("~/.lumina_presets.json")
PATTERNS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "patterns_data.json")

# Preload 210 original app hardware patterns
HARDWARE_PATTERNS: List[dict] = []
HARDWARE_PATTERNS_MAP: Dict[int, dict] = {}
HARDWARE_PATTERNS_RGB: Dict[int, List[np.ndarray]] = {}

def _init_hardware_patterns():
    global HARDWARE_PATTERNS, HARDWARE_PATTERNS_MAP, HARDWARE_PATTERNS_RGB
    if os.path.exists(PATTERNS_FILE):
        try:
            with open(PATTERNS_FILE, encoding="utf-8") as f:
                HARDWARE_PATTERNS = json.load(f)
                for p in HARDWARE_PATTERNS:
                    pid = p["id"]
                    rgb_list = []
                    for hx in p.get("colors", []):
                        h = hx.lstrip("#")
                        if len(h) == 6:
                            rgb_list.append(np.array([int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)], dtype=float))
                    HARDWARE_PATTERNS_RGB[pid] = rgb_list
                    HARDWARE_PATTERNS_MAP[pid] = p
        except Exception as e:
            print(f"Warning: could not load patterns_data.json: {e}")

_init_hardware_patterns()


# =============================================================================
# Predefined Harmonious Color Palettes
# =============================================================================
PALETTES = {
    "album": {
        "name": "Album Cover Sync",
        "dark": np.array([0.0, 11.0, 40.0]),
        "body": np.array([187.0, 80.0, 122.0]),
        "beat": np.array([14.0, 80.0, 255.0]),
        "peak": np.array([143.0, 173.0, 249.0]),
        "drop": np.array([234.0, 240.0, 255.0]),
        "zone2_beat": np.array([255.0, 197.0, 76.0]),
        "zone2_peak": np.array([255.0, 234.0, 191.0]),
    },
    "crimson": {
        "name": "Crimson & Rose Pink",
        "dark": np.array([45.0, 0.0, 10.0]),
        "body": np.array([220.0, 15.0, 50.0]),
        "beat": np.array([255.0, 40.0, 100.0]),
        "peak": np.array([255.0, 180.0, 210.0]),
        "drop": np.array([255.0, 255.0, 255.0]),
        "zone2_beat": np.array([0.0, 215.0, 255.0]),    # Electric Cyan contrast
        "zone2_peak": np.array([180.0, 245.0, 255.0]),
    },
    "cyan": {
        "name": "Midnight & Electric Cyan",
        "dark": np.array([0.0, 15.0, 45.0]),
        "body": np.array([0.0, 100.0, 220.0]),
        "beat": np.array([0.0, 210.0, 255.0]),
        "peak": np.array([200.0, 245.0, 255.0]),
        "drop": np.array([255.0, 255.0, 255.0]),
        "zone2_beat": np.array([255.0, 30.0, 150.0]),   # Hot Magenta contrast
        "zone2_peak": np.array([255.0, 180.0, 220.0]),
    },
    "purple": {
        "name": "Royal Purple & Neon Violet",
        "dark": np.array([25.0, 0.0, 50.0]),
        "body": np.array([120.0, 0.0, 220.0]),
        "beat": np.array([210.0, 10.0, 255.0]),
        "peak": np.array([255.0, 180.0, 255.0]),
        "drop": np.array([255.0, 255.0, 255.0]),
        "zone2_beat": np.array([255.0, 160.0, 10.0]),   # Solar Amber contrast
        "zone2_peak": np.array([255.0, 235.0, 120.0]),
    },
    "amber": {
        "name": "Warm Amber & Golden Fire",
        "dark": np.array([40.0, 12.0, 0.0]),
        "body": np.array([220.0, 70.0, 0.0]),
        "beat": np.array([255.0, 140.0, 15.0]),
        "peak": np.array([255.0, 240.0, 160.0]),
        "drop": np.array([255.0, 255.0, 255.0]),
        "zone2_beat": np.array([10.0, 225.0, 255.0]),   # Arctic Cyan contrast
        "zone2_peak": np.array([180.0, 250.0, 255.0]),
    },
    "emerald": {
        "name": "Deep Forest & Mint Aurora",
        "dark": np.array([0.0, 30.0, 12.0]),
        "body": np.array([0.0, 180.0, 60.0]),
        "beat": np.array([30.0, 255.0, 120.0]),
        "peak": np.array([190.0, 255.0, 220.0]),
        "drop": np.array([255.0, 255.0, 255.0]),
        "zone2_beat": np.array([240.0, 30.0, 200.0]),   # Royal Magenta contrast
        "zone2_peak": np.array([255.0, 150.0, 235.0]),
    },
    "sunset": {
        "name": "Sunset Horizon",
        "dark": np.array([35.0, 5.0, 40.0]),
        "body": np.array([200.0, 25.0, 60.0]),
        "beat": np.array([255.0, 90.0, 20.0]),
        "peak": np.array([255.0, 220.0, 120.0]),
        "drop": np.array([255.0, 255.0, 255.0]),
        "zone2_beat": np.array([170.0, 40.0, 255.0]),   # Twilight Violet contrast
        "zone2_peak": np.array([230.0, 160.0, 255.0]),
    },
    "ice": {
        "name": "Diamond Ice & Silver",
        "dark": np.array([10.0, 18.0, 28.0]),
        "body": np.array([65.0, 105.0, 160.0]),
        "beat": np.array([140.0, 180.0, 240.0]),
        "peak": np.array([235.0, 245.0, 255.0]),
        "drop": np.array([255.0, 255.0, 255.0]),
        "zone2_beat": np.array([255.0, 205.0, 80.0]),   # Champagne Gold contrast
        "zone2_peak": np.array([255.0, 245.0, 190.0]),
    },
}


# =============================================================================
# LEDDMX Hardware Binary Protocol (Module 5)
# =============================================================================
class LEDProtocol:
    COLOR_ORDER = "rgb"  # Confirmed standard hardware channel order on LEDDMX-03

    @staticmethod
    def color_frame(r: float, g: float, b: float, order: str = "rgb") -> bytearray:
        """9-byte static whole-strip RGB write frame for LEDDMX-03."""
        rc = int(np.clip(r, 0.0, 255.0))
        gc = int(np.clip(g, 0.0, 255.0))
        bc = int(np.clip(b, 0.0, 255.0))
        ch = {"r": rc, "g": gc, "b": bc}
        c1, c2, c3 = (ch[k] for k in order)
        return bytearray([0x7B, 0xFF, 0x07, c1, c2, c3, 0x00, 0xFF, 0xBF])

    @staticmethod
    def pattern_frame(pattern_id: int) -> bytearray:
        """9-byte addressable RGBIC running pattern frame (0 to 210, 0 = off)."""
        pid = int(np.clip(pattern_id, 0, 210))
        return bytearray([0x7B, 0xFF, 0x03, pid, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF])

    @staticmethod
    def speed_frame(speed: int) -> bytearray:
        """9-byte addressable RGBIC speed frame (1 to 100)."""
        sp = int(np.clip(speed, 1, 100))
        return bytearray([0x7B, 0xFF, 0x02, sp, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF])

    @staticmethod
    def brightness_frame(brightness_pct: int) -> bytearray:
        """9-byte addressable RGBIC hardware brightness frame (1 to 100)."""
        pct = int(np.clip(brightness_pct, 1, 100))
        adj = int((pct * 32) // 100)
        return bytearray([0x7B, 0xFF, 0x01, adj, pct, 0x00, 0xFF, 0xFF, 0xBF])

    @staticmethod
    def power_on_frame() -> bytearray:
        """9-byte official LEDDMX master power ON frame (0x01)."""
        return bytearray([0x7B, 0xFF, 0x04, 0x01, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF])

    @staticmethod
    def power_off_frame() -> bytearray:
        """9-byte official LEDDMX master power OFF frame (0x00)."""
        return bytearray([0x7B, 0xFF, 0x04, 0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF])

    @staticmethod
    def power_on_frames() -> List[bytearray]:
        """Multi-firmware power ON wake sequence to ensure strip wakes from physical remote sleep."""
        return [
            # 1. Official LEDDMX-00/-03 Master Power ON (0x01) from 'LED LAMP' APK
            bytearray([0x7B, 0xFF, 0x04, 0x01, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF]),
            # 2. LEDDMX Zone/Channel 1&2 Power ON (0x03)
            bytearray([0x7B, 0xFF, 0x04, 0x03, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF]),
            # 3. Standard ELK / HiFlying 0x7E Power ON Frame
            bytearray([0x7E, 0x04, 0x04, 0xF0, 0x00, 0x01, 0xFF, 0x00, 0xEF]),
            # 4. Variant 0x7E Power ON Frame
            bytearray([0x7E, 0xFF, 0x04, 0x01, 0xFF, 0xFF, 0xFF, 0xFF, 0xEF]),
        ]

    @staticmethod
    def power_off_frames() -> List[bytearray]:
        """Multi-firmware power OFF sequence."""
        return [
            # 1. Official LEDDMX Master Power OFF (0x00)
            bytearray([0x7B, 0xFF, 0x04, 0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF]),
            # 2. LEDDMX Zone/Channel Power OFF (0x02)
            bytearray([0x7B, 0xFF, 0x04, 0x02, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF]),
            # 3. Standard ELK 0x7E Power OFF Frame
            bytearray([0x7E, 0x04, 0x04, 0x00, 0x00, 0x00, 0xFF, 0x00, 0xEF]),
            # 4. Variant 0x7E Power OFF Frame
            bytearray([0x7E, 0xFF, 0x04, 0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0xEF]),
        ]


# =============================================================================
# Track Preset Storage
# =============================================================================
class TrackDatabase:
    def __init__(self, filepath: str = PRESETS_FILE):
        self.filepath = filepath
        self.presets = self._load()

    def _load(self) -> Dict[str, dict]:
        if os.path.exists(self.filepath):
            try:
                with open(self.filepath, encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return {}
        return {}

    def save(self):
        try:
            with open(self.filepath, "w", encoding="utf-8") as f:
                json.dump(self.presets, f, indent=2)
        except Exception as e:
            print(f"Error saving track presets: {e}")

    def get_profile(self, title: str, artist: str) -> Optional[dict]:
        key = f"{artist.strip().lower()} - {title.strip().lower()}"
        return self.presets.get(key)

    def set_profile(self, title: str, artist: str, mode: str, palette: str, sensitivity: float, speed: float, vibe: Optional[str] = None, hw_pattern: Optional[int] = None):
        key = f"{artist.strip().lower()} - {title.strip().lower()}"
        self.presets[key] = {
            "title": title,
            "artist": artist,
            "mode": mode,
            "palette": palette,
            "sensitivity": sensitivity,
            "speed": speed,
            "vibe": vibe,
            "hw_pattern": hw_pattern,
            "saved_at": time.time(),
        }
        self.save()


# =============================================================================
# Album Cover Color Extraction & Generative Fallback
# =============================================================================
def generate_fallback_album_svg(title: str, artist: str, accent_hex: str) -> str:
    t_safe = title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")[:28] if title else "No Music Detected"
    a_safe = artist.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")[:32] if artist else "LUMINA Music Station"
    acc = accent_hex if (accent_hex and accent_hex.startswith("#")) else "#0e50ff"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 300" width="300" height="300">
  <defs>
    <radialGradient id="bgGlow" cx="50%" cy="50%" r="75%">
      <stop offset="0%" stop-color="{acc}" stop-opacity="0.30" />
      <stop offset="60%" stop-color="#0c0e17" stop-opacity="0.95" />
      <stop offset="100%" stop-color="#07080d" stop-opacity="1" />
    </radialGradient>
    <linearGradient id="discShine" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="0.12" />
      <stop offset="45%" stop-color="#ffffff" stop-opacity="0.02" />
      <stop offset="50%" stop-color="{acc}" stop-opacity="0.25" />
      <stop offset="55%" stop-color="#ffffff" stop-opacity="0.02" />
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0.08" />
    </linearGradient>
  </defs>
  <rect width="300" height="300" rx="20" fill="url(#bgGlow)" />
  <circle cx="150" cy="138" r="105" fill="#11131c" stroke="#25293d" stroke-width="2"/>
  <circle cx="150" cy="138" r="92" fill="none" stroke="rgba(255,255,255,0.06)" stroke-width="1.5"/>
  <circle cx="150" cy="138" r="80" fill="none" stroke="rgba(255,255,255,0.05)" stroke-width="1.5"/>
  <circle cx="150" cy="138" r="68" fill="none" stroke="rgba(255,255,255,0.06)" stroke-width="1.5"/>
  <circle cx="150" cy="138" r="56" fill="none" stroke="rgba(255,255,255,0.05)" stroke-width="1.5"/>
  <circle cx="150" cy="138" r="105" fill="url(#discShine)"/>
  <circle cx="150" cy="138" r="42" fill="#181c2b" stroke="{acc}" stroke-width="2.5"/>
  <circle cx="150" cy="138" r="10" fill="#090a0f"/>
  <circle cx="150" cy="138" r="4" fill="{acc}"/>
  <g fill="{acc}" transform="translate(142, 129)">
    <path d="M12 3v10.55c-.59-.34-1.27-.55-2-.55-2.21 0-4 1.79-4 4s1.79 4 4 4 4-1.79 4-4V7h4V3h-6z"/>
  </g>
  <text x="150" y="260" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif" font-size="13" font-weight="600" fill="#ffffff" text-anchor="middle">{t_safe}</text>
  <text x="150" y="278" font-family="-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif" font-size="11" font-weight="400" fill="rgba(255,255,255,0.6)" text-anchor="middle">{a_safe}</text>
</svg>"""


class AlbumPaletteExtractor:
    @staticmethod
    def fallback_palette(title: str = "Track", artist: str = "Artist") -> dict:
        seed_str = f"{artist} - {title}"
        val = sum(ord(c) * (i + 1) for i, c in enumerate(seed_str))
        h = (val % 1000) / 1000.0

        r, g, b = colorsys.hsv_to_rgb(h, 0.88, 1.0)
        beat = np.array([r * 255.0, g * 255.0, b * 255.0])

        dr, dg, db = colorsys.hsv_to_rgb(h, 0.95, 0.16)
        dark = np.array([dr * 255.0, dg * 255.0, db * 255.0])

        br, bg, bb = colorsys.hsv_to_rgb((h + 0.05) % 1.0, 0.70, 0.75)
        body = np.array([br * 255.0, bg * 255.0, bb * 255.0])

        pr, pg, pb = colorsys.hsv_to_rgb(h, 0.35, 0.98)
        peak = np.array([pr * 255.0, pg * 255.0, pb * 255.0])

        drop = np.array([245.0, 245.0, 255.0])

        comp_h = (h + 0.5) % 1.0
        z2r, z2g, z2b = colorsys.hsv_to_rgb(comp_h, 0.85, 0.95)
        zone2_beat = np.array([z2r * 255.0, z2g * 255.0, z2b * 255.0])
        zone2_peak = np.array([255.0, 240.0, 200.0])

        return {
            "dark": dark,
            "body": body,
            "beat": beat,
            "peak": peak,
            "drop": drop,
            "zone2_beat": zone2_beat,
            "zone2_peak": zone2_peak,
            "dominant_hex": f"#{int(beat[0]):02x}{int(beat[1]):02x}{int(beat[2]):02x}",
            "swatches": [
                [int(x) for x in beat],
                [int(x) for x in body],
                [int(x) for x in dark],
                [int(x) for x in peak],
                [int(x) for x in zone2_beat]
            ]
        }

    @staticmethod
    def extract_from_image_bytes(data: bytes, title: str = "", artist: str = "") -> dict:
        try:
            with Image.open(io.BytesIO(data)) as img:
                return AlbumPaletteExtractor._extract(img, title, artist)
        except Exception as e:
            print(f"Error extracting palette from bytes: {e}")
            return AlbumPaletteExtractor.fallback_palette(title, artist)

    @staticmethod
    def extract_from_file(file_path: str, title: str = "", artist: str = "") -> dict:
        try:
            if not os.path.exists(file_path):
                return AlbumPaletteExtractor.fallback_palette(title, artist)
            with Image.open(file_path) as img:
                return AlbumPaletteExtractor._extract(img, title, artist)
        except Exception as e:
            print(f"Error extracting palette from file {file_path}: {e}")
            return AlbumPaletteExtractor.fallback_palette(title, artist)

    @staticmethod
    def _extract(img: Image.Image, title: str = "", artist: str = "") -> dict:
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            bg = Image.new("RGB", img.size, (15, 18, 28))
            bg.paste(img, mask=img.convert("RGBA").split()[3])
            img = bg
        else:
            img = img.convert("RGB")

        thumb = img.resize((64, 64), Image.Resampling.LANCZOS)
        quantized = thumb.quantize(colors=16, method=Image.Quantize.MEDIANCUT)
        palette_bytes = quantized.getpalette()[:48]
        counts = quantized.histogram()[:16]

        color_candidates = []
        for i in range(16):
            count = counts[i] if i < len(counts) else 0
            if count <= 0:
                continue
            r = palette_bytes[i*3]
            g = palette_bytes[i*3 + 1]
            b = palette_bytes[i*3 + 2]
            h, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
            color_candidates.append({
                "rgb": np.array([float(r), float(g), float(b)]),
                "hsv": (h, s, v),
                "count": count,
                "saturation": s,
                "value": v,
                "score": count * (0.35 + (s ** 1.3) * 3.0 + (v ** 0.8) * 0.7)
            })

        if not color_candidates:
            return AlbumPaletteExtractor.fallback_palette(title, artist)

        max_s = max(c["saturation"] for c in color_candidates)
        if max_s < 0.12:
            return {
                "dark": np.array([12.0, 15.0, 22.0]),
                "body": np.array([85.0, 105.0, 140.0]),
                "beat": np.array([215.0, 230.0, 255.0]),
                "peak": np.array([255.0, 255.0, 255.0]),
                "drop": np.array([255.0, 255.0, 255.0]),
                "zone2_beat": np.array([130.0, 180.0, 240.0]),
                "zone2_peak": np.array([255.0, 255.0, 255.0]),
                "dominant_hex": "#d7e6ff",
                "swatches": [
                    [215, 230, 255], [85, 105, 140], [12, 15, 22], [255, 255, 255], [130, 180, 240]
                ]
            }

        color_candidates.sort(key=lambda x: x["score"], reverse=True)

        beat_cand = color_candidates[0]
        bh, bs, bv = beat_cand["hsv"]
        punch_s = min(1.0, max(0.65, bs * 1.25))
        punch_v = min(1.0, max(0.85, bv * 1.20))
        pr, pg, pb = colorsys.hsv_to_rgb(bh, punch_s, punch_v)
        beat_rgb = np.array([pr * 255.0, pg * 255.0, pb * 255.0])

        body_candidate = None
        for c in color_candidates[1:]:
            dh = min(abs(c["hsv"][0] - bh), 1.0 - abs(c["hsv"][0] - bh))
            if dh > 0.08 or abs(c["value"] - bv) > 0.25:
                body_candidate = c
                break
        if not body_candidate:
            body_rgb = np.clip(beat_rgb * 0.65, 0.0, 255.0)
        else:
            body_rgb = body_candidate["rgb"].copy()

        dark_r, dark_g, dark_b = colorsys.hsv_to_rgb(bh, min(1.0, punch_s * 1.1), 0.16)
        dark_rgb = np.array([dark_r * 255.0, dark_g * 255.0, dark_b * 255.0])

        peak_r, peak_g, peak_b = colorsys.hsv_to_rgb(bh, max(0.20, punch_s * 0.45), 0.98)
        peak_rgb = np.array([peak_r * 255.0, peak_g * 255.0, peak_b * 255.0])

        drop_r, drop_g, drop_b = colorsys.hsv_to_rgb(bh, 0.08, 1.0)
        drop_rgb = np.array([drop_r * 255.0, drop_g * 255.0, drop_b * 255.0])

        zone2_candidate = None
        max_dh = 0.0
        for c in color_candidates:
            dh = min(abs(c["hsv"][0] - bh), 1.0 - abs(c["hsv"][0] - bh))
            if dh > max_dh and c["saturation"] > 0.2:
                max_dh = dh
                zone2_candidate = c

        comp_h = (bh + 0.5) % 1.0
        if zone2_candidate and max_dh > 0.15:
            z2_h, z2_s, z2_v = zone2_candidate["hsv"]
            z2_r, z2_g, z2_b = colorsys.hsv_to_rgb(z2_h, min(1.0, max(0.7, z2_s * 1.2)), min(1.0, max(0.85, z2_v * 1.2)))
            zone2_beat_rgb = np.array([z2_r * 255.0, z2_g * 255.0, z2_b * 255.0])
            z2_pk_r, z2_pk_g, z2_pk_b = colorsys.hsv_to_rgb(z2_h, 0.25, 1.0)
        else:
            z2_r, z2_g, z2_b = colorsys.hsv_to_rgb(comp_h, 0.85, 0.95)
            zone2_beat_rgb = np.array([z2_r * 255.0, z2_g * 255.0, z2_b * 255.0])
            z2_pk_r, z2_pk_g, z2_pk_b = colorsys.hsv_to_rgb(comp_h, 0.25, 1.0)

        zone2_peak_rgb = np.array([z2_pk_r * 255.0, z2_pk_g * 255.0, z2_pk_b * 255.0])

        return {
            "dark": dark_rgb,
            "body": body_rgb,
            "beat": beat_rgb,
            "peak": peak_rgb,
            "drop": drop_rgb,
            "zone2_beat": zone2_beat_rgb,
            "zone2_peak": zone2_peak_rgb,
            "dominant_hex": f"#{int(beat_rgb[0]):02x}{int(beat_rgb[1]):02x}{int(beat_rgb[2]):02x}",
            "swatches": [
                [int(x) for x in beat_rgb],
                [int(x) for x in body_rgb],
                [int(x) for x in dark_rgb],
                [int(x) for x in peak_rgb],
                [int(x) for x in zone2_beat_rgb],
            ]
        }


# =============================================================================
# Module 3: Track Intelligence (Linux DBus MPRIS2)
# =============================================================================
_media_log = logging.getLogger("lumina.media")
_MEDIA_POLL_S = 1.5          # while a player session exists
_MEDIA_IDLE_S = 3.0          # no session: nothing changes quickly
_MEDIA_BACKOFF_MAX_S = 10.0


class MPRISTracker:
    def __init__(self, db: TrackDatabase, on_cover_extracted=None):
        self.db = db
        self.on_cover_extracted = on_cover_extracted
        self.cached_art_bytes: Optional[bytes] = None
        self.cached_art_mime: str = "image/jpeg"
        self.last_art_url: str = ""
        self.album_dominant_hex: str = "#0e50ff"
        self.album_swatches: List[List[int]] = [[14, 80, 255], [187, 80, 122], [0, 11, 40], [143, 173, 249], [255, 197, 76]]
        self.extracted_palette: dict = PALETTES["album"].copy()
        self.cached_metadata = {
            "title": "No music detected",
            "artist": "Waiting for player",
            "album": "",
            "art_url": "",
            "playback_status": "Stopped",
            "position_str": "0:00",
            "length_str": "0:00",
            "progress_pct": 0,
            "profile": None,
        }
        self.last_track_id = ""
        self._win_thumb_ok = False  # current track's GSMTC thumbnail has been read
        self._art_rev = 0           # bumps per new thumbnail so the panel refetches /api/album-art
        self.running = False
        self.thread: Optional[threading.Thread] = None
        self._stop_evt = threading.Event()
        self._last_error: Optional[str] = None
        self._fail_streak = 0
        self.start()

    def get_metadata(self) -> dict:
        """Returns cached metadata instantaneously with 0ns blocking."""
        return self.cached_metadata

    @staticmethod
    def detect_mime(data: bytes) -> str:
        if data.startswith(b"\x89PNG\r\n\x1a\n"):
            return "image/png"
        elif data.startswith(b"\xff\xd8\xff"):
            return "image/jpeg"
        elif data.startswith(b"RIFF") and b"WEBP" in data[:12]:
            return "image/webp"
        elif data.startswith(b"GIF8"):
            return "image/gif"
        return "image/jpeg"

    def _process_album_art(self, art_url: str, title: str, artist: str, album: str, data: Optional[bytes] = None):
        extracted = None
        if data:  # raw cover bytes (Windows GSMTC thumbnail)
            try:
                self.cached_art_bytes = data
                self.cached_art_mime = self.detect_mime(data)
                extracted = AlbumPaletteExtractor.extract_from_image_bytes(data, title, artist)
            except Exception as e:
                print(f"Error decoding media thumbnail: {e}")
        elif art_url.startswith("file://"):
            try:
                parsed = urllib.parse.urlparse(art_url)
                local_path = urllib.parse.unquote(parsed.path)
                if os.path.exists(local_path) and os.path.isfile(local_path):
                    with open(local_path, "rb") as f:
                        data = f.read()
                    self.cached_art_bytes = data
                    self.cached_art_mime = self.detect_mime(data)
                    extracted = AlbumPaletteExtractor.extract_from_image_bytes(data, title, artist)
            except Exception as e:
                print(f"Error loading local album art: {e}")
        elif art_url.startswith("http://") or art_url.startswith("https://"):
            try:
                req = urllib.request.Request(art_url, headers={"User-Agent": "Mozilla/5.0 LUMINA/1.0"})
                with urllib.request.urlopen(req, timeout=3.0) as resp:
                    data = resp.read()
                self.cached_art_bytes = data
                self.cached_art_mime = self.detect_mime(data)
                extracted = AlbumPaletteExtractor.extract_from_image_bytes(data, title, artist)
            except Exception as e:
                print(f"Error downloading remote album art: {e}")

        if not extracted:
            self.cached_art_bytes = None
            extracted = AlbumPaletteExtractor.fallback_palette(title, artist)

        if extracted:
            p_name = f"Album: {album or title}" if (album or title) and title != "Unknown Track" else "Album Cover Sync"
            PALETTES["album"] = {
                "name": p_name[:24],
                "dark": extracted["dark"],
                "body": extracted["body"],
                "beat": extracted["beat"],
                "peak": extracted["peak"],
                "drop": extracted["drop"],
                "zone2_beat": extracted["zone2_beat"],
                "zone2_peak": extracted["zone2_peak"],
            }
            self.extracted_palette = PALETTES["album"]
            self.album_dominant_hex = extracted.get("dominant_hex", "#0e50ff")
            self.album_swatches = extracted.get("swatches", [])
            print(f"🎨 Extracted Album Palette for '{title}': Beat={extracted['beat'].astype(int).tolist()}, DomHex={self.album_dominant_hex}")

            if self.on_cover_extracted:
                try:
                    self.on_cover_extracted(PALETTES["album"])
                except Exception as e:
                    print(f"Error in on_cover_extracted callback: {e}")

    # -- media worker: one thread, one event loop, stoppable and restartable ---------------
    def start(self) -> None:
        if self.thread is not None and self.thread.is_alive():
            return
        self.running = True
        self._stop_evt = threading.Event()
        self.thread = threading.Thread(target=self._poll_worker, name="lumina-media", daemon=True)
        self.thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        self.running = False
        self._stop_evt.set()
        t = self.thread
        if t is not None and t is not threading.current_thread():
            t.join(timeout)

    def _poll_ok(self) -> None:
        if self._last_error is not None:
            _media_log.info("media poller recovered")
        self._last_error, self._fail_streak = None, 0

    def _poll_failed(self, exc: Exception) -> float:
        """Log a failure once per episode (not every poll); returns the backoff to wait."""
        msg = f"{type(exc).__name__}: {exc}"
        if msg != self._last_error:
            self._last_error = msg
            _media_log.warning("media poll failed: %s", msg, exc_info=exc)
        self._fail_streak += 1
        return min(_MEDIA_POLL_S * 2 ** self._fail_streak, _MEDIA_BACKOFF_MAX_S)

    def _poll_worker(self):
        if sys.platform == "win32":
            self._win_loop()
        else:
            self._linux_loop()

    def _win_loop(self) -> None:
        loop = asyncio.new_event_loop()
        mgr = None
        try:
            while self.running:
                delay = _MEDIA_POLL_S
                try:
                    if mgr is None:
                        mgr = loop.run_until_complete(self._win_manager())
                    if not loop.run_until_complete(self._win_poll(mgr)):
                        delay = _MEDIA_IDLE_S           # no player session: poll lazily
                    self._poll_ok()
                except ImportError as exc:
                    _media_log.warning("media info unavailable (%s); poller stopped", exc)
                    return
                except Exception as exc:
                    mgr = None                          # a stale manager is re-requested
                    delay = self._poll_failed(exc)
                if self._stop_evt.wait(delay):
                    break
        finally:
            loop.close()

    async def _win_manager(self):
        from winsdk.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as GSMTC
        return await GSMTC.request_async()

    async def _win_poll(self, mgr) -> bool:
        res = await self._win_fetch(mgr)
        if not res:
            return False
        self._win_apply(res)
        return True

    async def _win_fetch(self, mgr):
        session = mgr.get_current_session()
        if not session:
            return None
        info = await session.try_get_media_properties_async()
        playback = session.get_playback_info()
        timeline = session.get_timeline_properties()
        # The cover is an IRandomAccessStreamReference: read it only when the
        # track changes, or while a new track's thumbnail has not arrived yet.
        thumb = None
        key = f"{info.artist or 'Unknown Artist'} - {info.title or 'Unknown Track'}"
        if info.thumbnail is not None and (key != self.last_track_id or not self._win_thumb_ok):
            try:
                from winsdk.windows.storage.streams import Buffer, DataReader, InputStreamOptions
                stream = await info.thumbnail.open_read_async()
                buf = Buffer(stream.size)
                await stream.read_async(buf, buf.capacity, InputStreamOptions.READ_AHEAD)
                thumb = bytearray(buf.length)
                DataReader.from_buffer(buf).read_bytes(thumb)
            except Exception:
                thumb = None  # not ready yet; retried next poll
        return info, playback, key, bytes(thumb) if thumb else None, timeline

    def _win_apply(self, res):
        info, playback, key, thumb, timeline = res
        title = str(info.title or "Unknown Track")
        artist = str(info.artist or "Unknown Artist")
        album = str(info.album_title or "")
        if thumb or key != self.last_track_id:
            self._win_thumb_ok = bool(thumb)
            if thumb:
                self._art_rev += 1
                print(f"[album-art] GSMTC thumbnail for '{title}': {len(thumb)} bytes ({self.detect_mime(thumb)})")
            else:
                print(f"[album-art] no GSMTC thumbnail for '{title}'; using generated cover")
            self._process_album_art("", title, artist, album, data=thumb)
        status = "Playing"
        if playback and playback.playback_status:
            status_val = int(playback.playback_status)
            status = "Playing" if status_val == 4 else ("Paused" if status_val == 5 else "Stopped")

        # GSMTC position is a snapshot taken at last_updated_time (players only
        # push it on seek/play/pause), so add the time elapsed since while playing.
        is_playing = status == "Playing"
        dur = max(0.0, (timeline.end_time - timeline.start_time).total_seconds()) if timeline else 0.0
        pos = (timeline.position - timeline.start_time).total_seconds() if timeline else 0.0
        if is_playing and timeline and timeline.last_updated_time:
            import datetime as _dt
            pos += (_dt.datetime.now(_dt.UTC) - timeline.last_updated_time).total_seconds()
        pos = min(max(pos, 0.0), dur) if dur > 0 else max(pos, 0.0)
        fmt = lambda s: f"{int(s) // 60}:{int(s) % 60:02d}"

        profile = self.db.get_profile(title, artist)
        self.cached_metadata = {
            "title": title,
            "artist": artist,
            "album": album,
            "art_url": f"gsmtc:{self._art_rev}" if self._win_thumb_ok else "",
            "playback_status": status,
            "is_playing": is_playing,
            "position_sec": round(pos, 2),
            "duration_sec": round(dur, 2),
            "position_str": fmt(pos),
            "length_str": fmt(dur) if 0 < dur < 43200 else "--:--",
            "progress_pct": round(pos / dur * 100, 2) if dur > 0 else 0,
            "profile": profile,
        }
        self.last_track_id = f"{artist} - {title}"

    def _linux_loop(self):
        import re
        while self.running:
            try:
                res = subprocess.run(["busctl", "--user", "list"], capture_output=True, text=True, timeout=0.8)
                services = []
                for line in res.stdout.splitlines():
                    parts = line.split()
                    if parts and parts[0].startswith("org.mpris.MediaPlayer2."):
                        services.append(parts[0])

                if not services:
                    self.cached_metadata["playback_status"] = "Stopped"
                    self._stop_evt.wait(_MEDIA_IDLE_S)
                    continue

                player_service = services[0]
                for s in services:
                    if any(b in s.lower() for b in ["brave", "chrome", "firefox", "spotify", "vlc"]):
                        player_service = s
                        break

                cmd = ["busctl", "--user", "get-property", player_service, "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Player", "Metadata"]
                meta_out = subprocess.run(cmd, capture_output=True, text=True, timeout=0.8).stdout

                cmd_status = ["busctl", "--user", "get-property", player_service, "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Player", "PlaybackStatus"]
                status_out = subprocess.run(cmd_status, capture_output=True, text=True, timeout=0.8).stdout
                status = "Playing"
                if "Paused" in status_out:
                    status = "Paused"
                elif "Stopped" in status_out:
                    status = "Stopped"

                t_match = re.search(r'"xesam:title"\s+s\s+"([^"]+)"', meta_out)
                title = t_match.group(1) if t_match else "Unknown Track"

                a_match = re.search(r'"xesam:artist"\s+as\s+\d+\s+"([^"]+)"', meta_out)
                artist = a_match.group(1) if a_match else "Unknown Artist"

                alb_match = re.search(r'"xesam:album"\s+s\s+"([^"]+)"', meta_out)
                album = alb_match.group(1) if alb_match else ""

                art_match = re.search(r'"mpris:artUrl"\s+s\s+"([^"]+)"', meta_out)
                art_url = art_match.group(1) if art_match else ""

                len_match = re.search(r'"mpris:length"\s+[a-z]+\s+(\d+)', meta_out)
                len_us = int(len_match.group(1)) if len_match else 0
                len_sec = int(len_us / 1_000_000) if len_us else 0
                # Sanitize length: tracks are realistically between 1 second and 12 hours (43200s)
                if 0 < len_sec < 43200:
                    len_str = f"{len_sec // 60}:{len_sec % 60:02d}"
                else:
                    len_str = "--:--"

                profile = self.db.get_profile(title, artist)

                # Process album cover if changed
                if art_url != self.last_art_url or title != self.cached_metadata.get("title"):
                    self.last_art_url = art_url
                    self._process_album_art(art_url, title, artist, album)

                self.cached_metadata = {
                    "title": title,
                    "artist": artist,
                    "album": album,
                    "art_url": art_url,
                    "playback_status": status,
                    "position_str": "0:00",
                    "length_str": len_str,
                    "progress_pct": 50 if status == "Playing" else 0,
                    "profile": profile,
                }
                self.last_track_id = f"{artist} - {title}"
            except Exception as exc:
                self._poll_failed(exc)
            else:
                self._poll_ok()
            self._stop_evt.wait(1.2)



# =============================================================================
# Module 2: AI Music Emotion Recognition (MER) & Color Psychology
# =============================================================================
class MusicEmotionRecognizer:
    """
    Continuous Music Emotion Recognition (MER) based on Russell's Circumplex Model.
    Projects acoustic feature manifolds (spectral centroid, flux, rolloff, flatness,
    harmonic formants, and RMS dynamics) onto 2D continuous coordinates:
      - Valence in [-1.0, 1.0] (Pleasantness / Consonance vs Dark / Abrasive)
      - Arousal in [-1.0, 1.0] (Energy / Excitement vs Calm / Somber)
    """
    def __init__(self):
        self.valence = 0.0
        self.arousal = 0.0
        self.affect_magnitude = 0.0
        self.affect_quadrant = "Serenity"
        
        # Temporal smoothing filter (EMA with inertia to follow musical phrases)
        self.alpha_affect = 0.065
        
        # Spectral history for flux and dynamic range
        self.prev_fft = None
        self.prev_rms_history = []

    def update(self, fft_data: np.ndarray, freqs: np.ndarray, rms: float, rolling_rms: float, 
               norm_bands: Dict[str, float], vocal_norm: float) -> Tuple[float, float, str]:
        """
        Calculates instantaneous acoustic features and updates continuous Valence & Arousal.
        """
        total_energy = float(np.sum(fft_data)) + 1e-6
        
        # 1. Spectral Centroid (Brightness & Sharpness)
        centroid = float(np.sum(freqs * fft_data) / total_energy)
        norm_centroid = np.clip((centroid - 1400.0) / 2200.0, -1.0, 1.0)
        
        # 2. Spectral Rolloff (85% energy frequency)
        cum_energy = np.cumsum(fft_data)
        rolloff_idx = np.searchsorted(cum_energy, 0.85 * total_energy)
        rolloff_freq = freqs[min(len(freqs) - 1, rolloff_idx)]
        norm_rolloff = np.clip((rolloff_freq - 3000.0) / 5000.0, -1.0, 1.0)
        
        # 3. Spectral Flux (Acoustic novelty and onset transients)
        if self.prev_fft is not None and len(self.prev_fft) == len(fft_data):
            flux = float(np.sum(np.maximum(0.0, fft_data - self.prev_fft))) / total_energy
        else:
            flux = 0.0
        self.prev_fft = fft_data.copy()
        norm_flux = np.clip(flux * 3.5, 0.0, 1.5)
        
        # 4. Spectral Flatness (Wiener Entropy: Consonance vs Noise/Distortion)
        log_mean = np.mean(np.log(fft_data + 1e-9))
        geom_mean = np.exp(log_mean)
        arith_mean = np.mean(fft_data) + 1e-9
        flatness = float(np.clip(geom_mean / arith_mean, 0.0, 1.0))
        
        # 5. Energy Dynamics & Crest
        dyn_ratio = rms / (rolling_rms * 2.0 + 1e-6)
        norm_dyn = np.clip(dyn_ratio - 1.0, -1.0, 1.5)
        
        # 6. Rhythmic Sub-Bass Thrust
        sub_thrust = norm_bands.get("sub_bass", 0.0) * 0.6 + norm_bands.get("kick", 0.0) * 0.4
        
        # ---------------------------------------------------------------------
        # Psychoacoustic Continuous Affective Mapping
        # ---------------------------------------------------------------------
        # AROUSAL: Driven by loudness dynamics, high spectral centroid, and transient flux
        raw_arousal = (
            0.42 * np.tanh(2.2 * norm_dyn) +
            0.32 * norm_centroid +
            0.26 * np.tanh(2.5 * norm_flux) +
            0.15 * np.tanh(1.5 * (sub_thrust - 0.4))
        )
        raw_arousal = float(np.clip(raw_arousal, -1.0, 1.0))
        
        # VALENCE: Driven by harmonic consonance (low flatness), vocal formant purity,
        # and balanced bass warmth vs harsh treble distortion
        treble_harshness = norm_bands.get("treble", 0.0) / (norm_bands.get("low_mid", 0.0) + 0.2)
        raw_valence = (
            0.38 * (1.0 - 2.4 * flatness) +
            0.36 * np.tanh(2.4 * (vocal_norm - 0.25)) -
            0.24 * np.tanh(treble_harshness - 1.1) +
            0.18 * np.tanh(1.6 * (sub_thrust - 0.3))
        )
        raw_valence = float(np.clip(raw_valence, -1.0, 1.0))
        
        # Apply Temporal EMA Inertia
        self.arousal = (1.0 - self.alpha_affect) * self.arousal + self.alpha_affect * raw_arousal
        self.valence = (1.0 - self.alpha_affect) * self.valence + self.alpha_affect * raw_valence
        
        # Affective Magnitude and Quadrant classification
        self.affect_magnitude = float(np.sqrt(self.valence ** 2 + self.arousal ** 2) / np.sqrt(2.0))
        
        if self.valence >= 0.0 and self.arousal >= 0.0:
            self.affect_quadrant = "Exuberance"   # Q1: Joy, Euphoria, Dance
        elif self.valence < 0.0 and self.arousal >= 0.0:
            self.affect_quadrant = "Tension"      # Q2: Aggression, Rage, Heavy EDM
        elif self.valence < 0.0 and self.arousal < 0.0:
            self.affect_quadrant = "Melancholy"   # Q3: Somber, Deep Sadness, Cold Dark
        else:
            self.affect_quadrant = "Serenity"     # Q4: Peace, Calm, Ambient Glow
            
        return self.valence, self.arousal, self.affect_quadrant


class AffectiveColorPsychology:
    """
    Converts Russell's Circumplex (Valence, Arousal) coordinates into HSV color theory:
      - Hue: Valence (Positive V = warm/bright yellows, magentas, amber;
                      Negative V = cool/dark cyans, deep blues, purples)
      - Saturation: Absolute magnitude of Arousal and Valence
      - Value: Arousal combined with instantaneous audio RMS
    """
    @staticmethod
    def valence_arousal_to_hsv(valence: float, arousal: float, rms: float, 
                               rolling_rms: float = 0.01) -> Tuple[float, float, float]:
        V = float(np.clip(valence, -1.0, 1.0))
        A = float(np.clip(arousal, -1.0, 1.0))
        
        # 1. HUE: Map Valence to Warm vs Cool psychological gamut
        if V >= 0.0:
            # Positive Valence -> Warm/Bright Gamut (Gold 0.12, Rose/Magenta 0.92, Amber 0.08)
            # Higher arousal tilts towards exuberant rose/magenta, lower arousal towards calm amber/yellow
            hue_warm = 0.12 - 0.16 * (A * 0.5) - 0.06 * V
            hue = (hue_warm + 1.0) % 1.0
        else:
            # Negative Valence -> Cool/Dark Gamut (Icy Cyan 0.52, Deep Navy 0.64, Electric Violet 0.78)
            # Higher arousal tilts towards tense/electric purple, lower arousal towards deep abyss/cyan
            if A >= 0.0:
                hue = 0.70 + 0.12 * A          # Violent electric purple/indigo
            else:
                hue = 0.54 + 0.12 * (1.0 - abs(A)) # Deep somber abyss blue / cyan
            hue = np.clip(hue, 0.50, 0.85)

        # 2. SATURATION: Absolute magnitude of emotional displacement
        magnitude = float(np.sqrt(V ** 2 + A ** 2) / np.sqrt(2.0))
        saturation = float(np.clip(0.42 + 0.58 * (magnitude ** 0.85), 0.0, 1.0))

        # 3. VALUE: Arousal combined with instantaneous audio RMS
        rms_ratio = float(rms / (rolling_rms * 2.0 + 1e-6))
        rms_scale = float(np.clip(rms_ratio, 0.0, 1.5))
        arousal_factor = 0.32 + 0.68 * ((A + 1.0) / 2.0)
        value = float(np.clip(arousal_factor * (rms_scale ** 0.80), 0.0, 1.0))

        return (hue, saturation, value)

    @classmethod
    def generate_affective_palette(cls, valence: float, arousal: float, rms: float, 
                                   rolling_rms: float = 0.01) -> Dict[str, np.ndarray]:
        """Synthesizes an organic 4-tier RGB palette from dynamic affective HSV coordinates."""
        h, s, v = cls.valence_arousal_to_hsv(valence, arousal, rms, rolling_rms)
        
        # Primary body color
        rb, gb, bb = colorsys.hsv_to_rgb(h, s, max(0.25, v))
        c_body = np.array([rb, gb, bb]) * 255.0
        
        # Dark shadow tier (deeper value, slight hue contrast)
        rd, gd, bd = colorsys.hsv_to_rgb((h - 0.04) % 1.0, min(1.0, s * 1.15), max(0.08, v * 0.28))
        c_dark = np.array([rd, gd, bd]) * 255.0
        
        # Beat tier (boosted brightness, saturated harmonic)
        rbt, gbt, bbt = colorsys.hsv_to_rgb((h + 0.02) % 1.0, s, min(1.0, v * 1.25 + 0.15))
        c_beat = np.array([rbt, gbt, bbt]) * 255.0
        
        # Peak tier (radiant highlight with split-complementary hue shift)
        peak_h = (h + 0.08) % 1.0
        rpk, gpk, bpk = colorsys.hsv_to_rgb(peak_h, max(0.25, s * 0.70), min(1.0, v * 1.40 + 0.35))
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
    """
    Enforces human biophysical safety protocols:
      1. WCAG 2.3.1 Anti-Strobe Protection: Dynamically compresses luminance delta
         (e.g., pulsing strictly between 70% and 100% instead of 0% and 100%) if flash
         frequency exceeds 3 Hz (photosensitive epilepsy threshold).
      2. Circadian ipRGC Protection: Post-sunset, caps color temperature and suppresses
         blue light (melanopic lux) to prevent melatonin suppression.
    """
    def __init__(self):
        self.flash_timestamps: List[float] = []
        self.anti_strobe_active = False
        self.compression_factor = 0.0
        self.circadian_active = False
        self.melanopic_attenuation = 1.0

    def enforce_safety(self, rgb: np.ndarray, is_flash_event: bool, now: float) -> np.ndarray:
        # ---------------------------------------------------------------------
        # 1. WCAG 2.3.1 Anti-Strobe Delta Compression
        # ---------------------------------------------------------------------
        # Prune flash events older than 1.0 second
        self.flash_timestamps = [t for t in self.flash_timestamps if now - t <= 1.0]
        if is_flash_event:
            self.flash_timestamps.append(now)
            
        flash_count = len(self.flash_timestamps)
        strobe_freq = float(flash_count)
        
        if strobe_freq > 3.0:
            self.anti_strobe_active = True
            # Transition smoothly to safe compressed luminance
            self.compression_factor = min(1.0, (strobe_freq - 3.0) / 2.0)
            floor_fraction = 0.70 * self.compression_factor
            
            # Compress luminance range: L_out = floor + (1.0 - floor) * L_in
            rgb_max = np.max(rgb)
            if rgb_max > 0.0:
                norm_rgb = rgb / rgb_max
                safe_max = (floor_fraction * 255.0) + (1.0 - floor_fraction) * rgb_max
                rgb = norm_rgb * safe_max
        else:
            self.anti_strobe_active = False
            self.compression_factor = max(0.0, self.compression_factor - 0.05)

        # ---------------------------------------------------------------------
        # 2. Circadian Clock & Blue-Light ipRGC Attenuation
        # ---------------------------------------------------------------------
        local_hour = datetime.datetime.now().hour
        # Post-sunset mode active between 20:00 (8 PM) and 06:30 AM
        is_night = local_hour >= 20 or local_hour < 6
        self.circadian_active = is_night
        
        if is_night:
            # Attenuate blue channel (peak 480nm melanopic sensitivity) by 55%
            # and gently enrich warm red spectrum
            self.melanopic_attenuation = 0.45
            r, g, b = rgb[0], rgb[1], rgb[2]
            r_safe = min(255.0, r * 1.08)
            g_safe = g * 0.92
            b_safe = b * self.melanopic_attenuation
            rgb = np.array([r_safe, g_safe, b_safe], dtype=float)
        else:
            self.melanopic_attenuation = 1.0

        return np.clip(rgb, 0.0, 255.0)


# =============================================================================
# Module 3: Auto-Pilot Director
# =============================================================================
class AutoPilotDirector:
    """
    Directs visual mode and affective palette synthesis autonomously by combining
    MPRIS track metadata with real-time continuous Valence & Arousal trajectories.
    """
    def __init__(self, engine: "MusicEngine"):
        self.engine = engine
        self.dwell_timer = 0.0
        self.min_dwell_seconds = 4.5
        self.current_autonomous_mode = "liquid_flow"

    def update(self, valence: float, arousal: float, quadrant: str, dt: float):
        self.dwell_timer += dt
        
        # Immediate override on drop detonation
        if self.engine.drop_mode_timer > 0:
            self.current_autonomous_mode = "drop_storm"
            return
            
        # Hysteresis: only switch modes after stable dwell period
        if self.dwell_timer < self.min_dwell_seconds:
            return

        # Quadrant Mode Mapping
        if quadrant == "Exuberance":      # Q1: High Valence, High Arousal
            candidates = ["liquid_flow", "prism_river", "tempo_flow"]
            idx = int(time.time() * 0.1) % len(candidates)
            self.current_autonomous_mode = candidates[idx]
        elif quadrant == "Tension":       # Q2: Low Valence, High Arousal
            candidates = ["drop_storm", "rave", "sub_bass"]
            idx = int(time.time() * 0.1) % len(candidates)
            self.current_autonomous_mode = candidates[idx]
        elif quadrant == "Melancholy":    # Q3: Low Valence, Low Arousal
            candidates = ["ocean_swell", "lofi", "cardiac"]
            idx = int(time.time() * 0.1) % len(candidates)
            self.current_autonomous_mode = candidates[idx]
        else:                             # Q4: High Valence, Low Arousal
            candidates = ["aurora_river", "ambient_silk", "vocal_stream"]
            idx = int(time.time() * 0.1) % len(candidates)
            self.current_autonomous_mode = candidates[idx]
            
        self.dwell_timer = 0.0


# =============================================================================
# Module 7: Song Vibe Classifier & Intelligent Library Effect Curator
# =============================================================================
class SongVibeClassifier:
    """
    Intelligent Song Vibe Classifier & Library Effect Curator.
    
    Analyses the track theme, genre keywords, tempo/beats, and 7D acoustic features
    to automatically match and execute the most suitable pre-built effect, color palette,
    and dynamics from the library.
    """
    ARCHETYPES = {
        "TRAP_808": {
            "name": "808 Trap & Hip-Hop",
            "icon": "🌋",
            "keywords": [
                "trap", "808", "hip hop", "rap", "drill", "sub bass", "travis scott", "metro boomin",
                "drake", "future", "21 savage", "carti", "kendrick", "post malone", "gunna", "lil baby",
                "yeat", "migos", "roddy", "juice wrld", "young thug", "cardi", "asap", "eminem", "bass"
            ],
            "hw_pattern": 25,
            "pattern_name": "Forward Trailing RD",
            "category": "Trailing",
            "palette": "crimson",
            "centroid_target": 0.28,
            "sub_target": 0.45,
            "vocal_target": 0.25,
            "flatness_target": 0.15,
            "rationale": "Heavy 808 sub-bass kicks & trap percussions detected -> Curated Factory App Effect #25 (Forward Trailing RD) with kick-reactive speed sprint."
        },
        "SYNTHWAVE_CYBER": {
            "name": "Neon Synthwave & Cyberpunk",
            "icon": "🌆",
            "keywords": [
                "synthwave", "retrowave", "cyberpunk", "synth", "nightcall", "kavinsky", "the weeknd",
                "blinding lights", "drive", "80s", "outrun", "neon", "electro", "perturbator", "carpenter brut",
                "gunship", "timecop", "synthpop", "stranger things", "daft punk"
            ],
            "hw_pattern": 43,
            "pattern_name": "Forward Streaming YE/CN/VT",
            "category": "Streaming",
            "palette": "cyan",
            "centroid_target": 0.55,
            "sub_target": 0.28,
            "vocal_target": 0.30,
            "flatness_target": 0.20,
            "rationale": "Driving retro synths & neon arpeggios -> Curated Factory App Effect #43 (Forward Streaming YE/CN/VT) with tempo-reactive flow."
        },
        "EDM_FESTIVAL": {
            "name": "EDM Festival & Club Banger",
            "icon": "⛈️",
            "keywords": [
                "edm", "house", "techno", "festival", "rave", "drop", "bass house", "dubstep", "skrillex",
                "garrix", "tiesto", "avicii", "calvin harris", "fred again", "fisher", "david guetta",
                "swedish house", "hardstyle", "alesso", "marshmello", "chainsmokers", "illenium", "club", "dance"
            ],
            "hw_pattern": 81,
            "pattern_name": "Forward Horse Race 7 Colors",
            "category": "Horse Race",
            "palette": "sunset",
            "centroid_target": 0.65,
            "sub_target": 0.38,
            "vocal_target": 0.20,
            "flatness_target": 0.30,
            "rationale": "High-energy festival build & drop transients -> Curated Factory App Effect #81 (Forward Horse Race 7 Colors) with high-speed drop bursts."
        },
        "CHILL_LOFI": {
            "name": "Lo-Fi Chill & Bedroom Pop",
            "icon": "☕",
            "keywords": [
                "lofi", "lo-fi", "chill", "study", "relax", "coffee", "acoustic", "piano", "jazz",
                "chilledcow", "soft", "bedroom", "sleep", "slowed", "rain", "nostalgia", "peaceful", "lo fi"
            ],
            "hw_pattern": 1,
            "pattern_name": "Forward Dreaming",
            "category": "Dreaming & Rainbow",
            "palette": "amber",
            "centroid_target": 0.32,
            "sub_target": 0.20,
            "vocal_target": 0.35,
            "flatness_target": 0.10,
            "rationale": "Warm mellow acoustic frequencies & soft beats -> Curated Factory App Effect #1 (Forward Dreaming) with smooth ambient pace."
        },
        "VOCAL_POP": {
            "name": "Melodic Vocal & Pop Anthem",
            "icon": "🎤",
            "keywords": [
                "pop", "vocal", "acoustic pop", "singer", "ballad", "taylor swift", "adele", "billie eilish",
                "ed sheeran", "ariana", "dua lipa", "olivia rodrigo", "shawn mendes", "bruno mars", "sia",
                "sam smith", "charlie puth", "justin bieber", "rihanna", "halsey", "lewis capaldi", "love"
            ],
            "hw_pattern": 63,
            "pattern_name": "Forward Follow Spot 7 Colors",
            "category": "Follow Spot & Flutter",
            "palette": "album",
            "centroid_target": 0.45,
            "sub_target": 0.22,
            "vocal_target": 0.58,
            "flatness_target": 0.12,
            "rationale": "Prominent singing voice & vocal formant pitch sweeps -> Curated Factory App Effect #63 (Forward Follow Spot 7 Colors) with vocal-following speed."
        },
        "AMBIENT_DREAM": {
            "name": "Deep Ambient & Dreamwave",
            "icon": "🌌",
            "keywords": [
                "ambient", "drone", "meditation", "space", "brian eno", "tycho", "ether", "dream",
                "atmospheric", "nature", "peaceful", "celestial", "sleep", "soundscape", "stars"
            ],
            "hw_pattern": 133,
            "pattern_name": "Forward Flow VT/CN/VT",
            "category": "Liquid Flows & Waves",
            "palette": "emerald",
            "centroid_target": 0.38,
            "sub_target": 0.18,
            "vocal_target": 0.22,
            "flatness_target": 0.08,
            "rationale": "Ethereal atmospheric pads & floaty dreamscape -> Curated Factory App Effect #133 (Forward Flow VT/CN/VT) with celestial wave flow."
        },
        "HIGH_VOLTAGE": {
            "name": "Rock, Punk & High Voltage",
            "icon": "⚡",
            "keywords": [
                "rock", "metal", "guitar", "electric", "drums", "punk", "ac/dc", "metallica", "linkin park",
                "nirvana", "foo fighters", "queen", "led zeppelin", "slipknot", "system of a down", "arctic monkeys",
                "greenday", "muse", "radiohead", "distorted", "overdrive"
            ],
            "hw_pattern": 83,
            "pattern_name": "Forward Horse Race RD/GN/BU",
            "category": "Horse Race",
            "palette": "crimson",
            "centroid_target": 0.58,
            "sub_target": 0.32,
            "vocal_target": 0.30,
            "flatness_target": 0.40,
            "rationale": "Electric guitar overdrive & aggressive live drums -> Curated Factory App Effect #83 (Forward Horse Race RD/GN/BU) with rapid pulse."
        },
        "GROOVE_FUNK": {
            "name": "Funk, Groove & Nu-Disco",
            "icon": "🪩",
            "keywords": [
                "funk", "disco", "groove", "earth wind & fire", "chic", "get lucky", "24k magic",
                "levitating", "nu-disco", "jules", "kool & the gang", "motown", "boogie", "uptown funk"
            ],
            "hw_pattern": 69,
            "pattern_name": "Forward Flutter 7 Colors",
            "category": "Follow Spot & Flutter",
            "palette": "sunset",
            "centroid_target": 0.48,
            "sub_target": 0.35,
            "vocal_target": 0.35,
            "flatness_target": 0.18,
            "rationale": "Syncopated slap bass & bouncy dance rhythm -> Curated Factory App Effect #69 (Forward Flutter 7 Colors) with dance rhythm sync."
        },
        "OCEANIC_CHILL": {
            "name": "Deep Oceanic & Wave Float",
            "icon": "🐬",
            "keywords": [
                "ocean", "sea", "wave", "water", "deep blue", "coast", "surf", "tropical", "liquid dnb", "chillstep"
            ],
            "hw_pattern": 127,
            "pattern_name": "Forward Flow BU/GN/BU",
            "category": "Liquid Flows & Waves",
            "palette": "cyan",
            "centroid_target": 0.35,
            "sub_target": 0.42,
            "vocal_target": 0.25,
            "flatness_target": 0.12,
            "rationale": "Liquid marine waves & undulating sub-bass -> Curated Factory App Effect #127 (Forward Flow BU/GN/BU) with oceanic wave drift."
        }
    }

    def __init__(self, engine: "MusicEngine", db: TrackDatabase):
        self.engine = engine
        self.db = db
        
        # Active Curated State
        self.current_vibe_id = "CHILL_LOFI"
        self.current_vibe_name = "Lo-Fi Chill & Bedroom Pop"
        self.current_vibe_icon = "☕"
        self.current_confidence = 88
        self.current_hw_pattern = 1
        meta = HARDWARE_PATTERNS_MAP.get(1, {})
        self.current_hw_pattern_name = meta.get("name", "Forward Dreaming")
        self.current_hw_pattern_category = meta.get("category", "Dreaming & Rainbow")
        self.current_curated_mode = f"hw_pattern_{self.current_hw_pattern}"
        self.current_curated_palette_key = "amber"
        self.current_rationale = "Analyzing audio stream & song structure..."
        self.is_trained_profile = False
        
        # Continuous Acoustic Feature Accumulator
        self.rolling_sub = 0.25
        self.rolling_vocal = 0.25
        self.rolling_centroid = 0.40
        self.rolling_flatness = 0.15
        
        # Dwell Timer & Hysteresis to Prevent Rapid Mode Jitter
        self.dwell_timer = 0.0
        self.min_dwell_seconds = 5.0
        self.last_track_key = ""

    def update(self, norm: Dict[str, float], rms: float, freqs: np.ndarray, fft_data: np.ndarray, dt: float):
        """Processes live audio frame and maintains continuous acoustic classification."""
        self.dwell_timer += dt
        
        # 1. Update rolling acoustic features
        sub_in = norm.get("sub_bass", 0.0) * 0.6 + norm.get("kick", 0.0) * 0.4
        vocal_in = norm.get("vocal_formant", 0.0)
        self.rolling_sub = self.rolling_sub * 0.95 + sub_in * 0.05
        self.rolling_vocal = self.rolling_vocal * 0.95 + vocal_in * 0.05
        
        # Spectral Flatness
        log_m = np.mean(np.log(fft_data + 1e-9))
        flatness = float(np.clip(np.exp(log_m) / (np.mean(fft_data) + 1e-9), 0.0, 1.0))
        self.rolling_flatness = self.rolling_flatness * 0.95 + flatness * 0.05
        
        # Spectral Centroid
        tot_e = float(np.sum(fft_data)) + 1e-6
        c_freq = float(np.sum(freqs * fft_data) / tot_e)
        c_norm = float(np.clip((c_freq - 1000.0) / 4000.0, 0.0, 1.0))
        self.rolling_centroid = self.rolling_centroid * 0.95 + c_norm * 0.05
        
        # 2. Check if we should re-classify (dwell elapsed and not locked into custom trained profile)
        if self.dwell_timer >= self.min_dwell_seconds and not self.is_trained_profile:
            self.classify_live(force=False)
            self.dwell_timer = 0.0

    def classify_live(self, force: bool = False):
        """Evaluates semantic metadata + acoustic distance metrics to select best 210 factory app effect."""
        scores = {}
        for vid, arch in self.ARCHETYPES.items():
            dist = (
                2.2 * ((self.rolling_sub - arch["sub_target"]) ** 2) +
                1.8 * ((self.rolling_vocal - arch["vocal_target"]) ** 2) +
                1.4 * ((self.rolling_flatness - arch["flatness_target"]) ** 2) +
                1.0 * ((self.rolling_centroid - arch["centroid_target"]) ** 2)
            )
            scores[vid] = max(0.05, 1.0 - np.sqrt(dist))
            
        best_id = max(scores, key=scores.get)
        arch = self.ARCHETYPES[best_id]
        
        conf = int(np.clip(scores[best_id] * 100, 75, 96))
        self.current_vibe_id = best_id
        self.current_vibe_name = arch["name"]
        self.current_vibe_icon = arch["icon"]
        self.current_hw_pattern = arch["hw_pattern"]
        meta = HARDWARE_PATTERNS_MAP.get(self.current_hw_pattern, {})
        self.current_hw_pattern_name = meta.get("name", arch.get("pattern_name", f"Pattern #{self.current_hw_pattern}"))
        self.current_hw_pattern_category = meta.get("category", arch.get("category", "Factory Effects"))
        self.current_curated_mode = f"hw_pattern_{self.current_hw_pattern}"
        self.current_curated_palette_key = arch.get("palette", "album")
        self.current_confidence = conf
        self.current_rationale = arch["rationale"]

        if self.engine.mode in ("vibe_curator", "song_vibe", "ai_vibe"):
            self.engine.set_hardware_pattern(self.current_hw_pattern, music_reactive=True, preserve_mode=True)

    def on_track_change(self, title: str, artist: str, album: str = "", profile: Optional[dict] = None):
        """Triggered instantaneously when track changes."""
        self.last_track_key = f"{artist} - {title}"
        self.dwell_timer = 0.0
        
        # 1. Check if user already trained/saved a preset for this track
        if profile and (profile.get("hw_pattern") or profile.get("mode")):
            self.is_trained_profile = True
            pid = profile.get("hw_pattern")
            if not pid and profile.get("mode", "").startswith("hw_pattern_"):
                try:
                    pid = int(profile["mode"].split("_")[-1])
                except Exception:
                    pass
            if not pid:
                pid = 1
            self.current_hw_pattern = int(pid)
            meta = HARDWARE_PATTERNS_MAP.get(self.current_hw_pattern, {})
            self.current_hw_pattern_name = meta.get("name", f"Pattern #{self.current_hw_pattern}")
            self.current_hw_pattern_category = meta.get("category", "Factory Effects")
            
            vibe_id = profile.get("vibe", "TRAP_808")
            if vibe_id in self.ARCHETYPES:
                self.current_vibe_id = vibe_id
                self.current_vibe_name = self.ARCHETYPES[vibe_id]["name"]
                self.current_vibe_icon = self.ARCHETYPES[vibe_id]["icon"]
            else:
                self.current_vibe_id = "USER_TRAINED"
                self.current_vibe_name = "User Trained Profile"
                self.current_vibe_icon = "⭐"
            self.current_confidence = 100
            self.current_curated_mode = f"hw_pattern_{self.current_hw_pattern}"
            self.current_rationale = f"Trained Model Memory: Recognized '{title}' -> Loaded 210 App Effect #{self.current_hw_pattern} ({self.current_hw_pattern_name})."
            
            if self.engine.mode in ("vibe_curator", "song_vibe", "ai_vibe"):
                self.engine.set_hardware_pattern(self.current_hw_pattern, music_reactive=True, preserve_mode=True)
            print(f"✨ AI Vibe Match: Loaded user-trained profile for '{artist} - {title}' -> 210 App Effect #{self.current_hw_pattern} ({self.current_hw_pattern_name})")
            return
            
        self.is_trained_profile = False
        
        # 2. Semantic Analysis on Title, Artist, Album
        combined_text = f"{title} {artist} {album}".lower()
        keyword_hits = {vid: 0 for vid in self.ARCHETYPES}
        for vid, arch in self.ARCHETYPES.items():
            for kw in arch["keywords"]:
                if kw in combined_text:
                    keyword_hits[vid] += 1
                    
        max_hits = max(keyword_hits.values())
        if max_hits > 0:
            best_id = max(keyword_hits, key=keyword_hits.get)
            arch = self.ARCHETYPES[best_id]
            self.current_vibe_id = best_id
            self.current_vibe_name = arch["name"]
            self.current_vibe_icon = arch["icon"]
            self.current_hw_pattern = arch["hw_pattern"]
            meta = HARDWARE_PATTERNS_MAP.get(self.current_hw_pattern, {})
            self.current_hw_pattern_name = meta.get("name", arch.get("pattern_name", f"Pattern #{self.current_hw_pattern}"))
            self.current_hw_pattern_category = meta.get("category", arch.get("category", "Factory Effects"))
            self.current_curated_mode = f"hw_pattern_{self.current_hw_pattern}"
            self.current_confidence = min(98, 85 + max_hits * 4)
            self.current_rationale = f"Semantic match on '{title}': {arch['rationale']}"
            
            if self.engine.mode in ("vibe_curator", "song_vibe", "ai_vibe"):
                self.engine.set_hardware_pattern(self.current_hw_pattern, music_reactive=True, preserve_mode=True)
            print(f"✨ AI Vibe Match: Recognized '{title}' -> Curated 210 App Effect #{self.current_hw_pattern} ({self.current_hw_pattern_name})")
            return
            
        # 3. Fallback to immediate acoustic classification
        self.classify_live(force=True)
        print(f"✨ AI Vibe Match: Acoustic classification -> Curated 210 App Effect #{self.current_hw_pattern} ({self.current_hw_pattern_name})")


    def get_active_palette(self) -> Dict[str, np.ndarray]:
        """Returns album palette if album sync is enabled, else the curated vibe palette."""
        if self.engine.album_sync_enabled and "album" in PALETTES:
            return PALETTES["album"]
        return PALETTES.get(self.current_curated_palette_key, self.engine.palette)


# =============================================================================
# Module 4: Fluidity Visual Engine & DSP Engine
# =============================================================================
class MusicEngine:
    def __init__(self, db: TrackDatabase):
        self.db = db
        
        # Subsystems
        self.mer = MusicEmotionRecognizer()
        self.safety = PhysiologicalSafetyManager()
        self.autopilot = AutoPilotDirector(self)
        self.vibe_curator = SongVibeClassifier(self, db)
        
        # Active Modes & Palette
        self.mode = "dual_split"
        self.wled_native_fx: Optional[int] = None
        self.wled_native_fx_name: Optional[str] = None
        self.wled_native_speed: int = 128
        self.wled_native_intensity: int = 128
        self.wled_native_pal: int = 0
        self.album_sync_enabled = True
        self.palette_key = "album"
        self.palette = PALETTES["album"]
        self.affective_palette = PALETTES["album"]
        self.custom_color = np.array([255.0, 30.0, 80.0], dtype=float)
        # A diagnostic test colour is shown, never saved; the user's colour comes back after.
        self.color_test_active = False
        self._color_before_test = None
        
        # Real-time Sliders & Calibration
        self.master_brightness = 1.0  # 0.0 to 1.0
        self.zones_ignore_master = False  # LuminaRuntime: WLED bri is the only master brightness
        self.strip_source = None          # LuminaRuntime: callable returning the frame last sent
        self.strip_frame_and_kind = None  # LuminaRuntime: callable returning (frame, "duty"|"wled")
        self.sensitivity = 1.0        # 0.5 to 2.5
        self.speed_multiplier = 1.0   # 0.5 to 2.5
        self.smoothness = 1.0         # 0.4 (snappy) to 2.5 (ultra fluid liquid)
        self.drop_strobe_enabled = True
        self.idle_behavior = "breathe"    # 'breathe' (soft ambient resting glow) or 'off'
        self.power_on = True
        self.autopilot_enabled = False

        # Frequency Bands for 32-Band FFT Splitting (Module 1)
        self.bands = {
            "sub_bass": (20, 80),
            "kick": (80, 160),
            "vocal_formant": (300, 3500),
            "highs": (5000, 16000),
            "low_mid": (160, 800),
            "high_mid": (800, 5000),
            "treble": (5000, 16000),
        }
        self.band_energies = {k: 0.0 for k in self.bands}
        self.prev_band_energies = {k: 0.0 for k in self.bands}
        self.peak_energies = {k: 0.01 for k in self.bands}
        
        # Audio & Dynamic Tracking
        self.current_rms = 0.0
        self.rolling_rms = 0.01
        self.is_playing = False
        self.spectrum_bins = [0.0] * 32
        
        # Envelopes
        self.beat_envelope = 0.0
        self.snare_envelope = 0.0
        self.highs_envelope = 0.0
        self.vocal_envelope = 0.0
        self.vocal_pitch_ratio = 0.5
        self.is_vocal_active = False
        
        # Build-up & Drop Detection
        self.tension_level = 0.0
        self.drop_strobe_timer = 0.0
        self.drop_mode_timer = 0.0
        self.is_drop = False
        
        # Golden-Ratio Harmonic Phases (phi = 1.618)
        self.wave_phase = 0.0
        self.wave_speed = 0.05
        self.fluid_phase_1 = 0.0
        self.fluid_phase_2 = 1.047
        self.fluid_phase_3 = 2.094
        self.ocean_phase = 0.0
        self.lava_phase = 0.0
        self.hue_phase = 0.0

        # Output & Slew-Rate Filter State
        self.color_order: str = "rgb"
        self.output_rgb = np.array([0.0, 0.0, 0.0], dtype=float)
        self.hardware_pattern_idx: Optional[int] = None
        self.hardware_pattern_name: str = ""
        self.hardware_music_reactive: bool = True
        self.hardware_manual_speed: int = 50
        self.hardware_speed: int = 50
        self.hardware_speed_mode: str = "auto"   # "auto", "beat", "vocal"
        self.hw_texture_mode: str = "beat"       # Live classified texture: "beat" or "vocal"
        self.texture_balance: float = 0.5        # 0.0 = pure vocal/melody, 1.0 = pure beat/rhythm
        self.rhythm_density: float = 0.0         # Short-term presence of kick/sub-bass transients
        self.vocal_density: float = 0.0          # Short-term presence of vocal/melody formants
        self.hw_beat_envelope: float = 0.0       # Pure kick transient envelope
        self.hw_vocal_envelope: float = 0.0      # Vocal dynamic phrasing & melody flow envelope
        self.hw_speed_sustain_timer: float = 0.0 # Echo / Persistence window timer (seconds)
        self.last_frame_time: float = 0.0        # Time tracking for frame dt
        self.instant_speed_factor: float = 1.0

        # High-Contrast Beat Speed Ramp State Machine (Rapid Sprint & Deep Valley Dips)
        self.hw_ramp_phase: str = "DIP"          # "BURST" (high sprint), "DECAY" (ramp-down), "DIP" (crawling valley)
        self.hw_ramp_timer: float = 0.0          # Time remaining in current ramp phase
        self.hw_last_beat_time: float = 0.0      # Timestamp of latest beat onset
        self.hw_beat_hit_intensity: float = 0.8  # Dynamic strength of latest beat hit (0.7 to 1.0)
        self.hw_rolling_bass_flux: float = 0.0   # Adaptive rolling background flux for loud tracks

        # Dual-Zone Multi-Segment Reactive Engine
        self.zone1_rgb = np.array([0.0, 0.0, 0.0], dtype=float)  # Zone 1 (Left Half / Kick)
        self.zone2_rgb = np.array([0.0, 0.0, 0.0], dtype=float)  # Zone 2 (Right Half / Snare & Vocal)
        self.zone1_envelope = 0.0
        self.zone2_envelope = 0.0
        self.pingpong_active_zone = 1  # 1: Left / Zone 1, 2: Right / Zone 2
        self.last_beat_time = 0.0
        self.beat_count = 0

    def set_color_order(self, order: str):
        """Sets hardware color channel order ('rgb', 'rbg', 'grb', etc.) dynamically."""
        ord_clean = str(order).lower().strip()
        if ord_clean in ("rgb", "rbg", "grb", "gbr", "brg", "bgr"):
            self.color_order = ord_clean
            LEDProtocol.COLOR_ORDER = ord_clean
            print(f"🎨 Channel Order set to: '{ord_clean.upper()}'")

    @staticmethod
    def sample_palette_cyclic(palette: Dict[str, np.ndarray], phase: float, gamma: float = 1.8) -> np.ndarray:
        """
        Samples smoothly from a cyclic loop: dark -> body -> beat -> peak -> beat -> body -> dark.
        Uses C1-continuous cosine smoothstep interpolation to eliminate sharp corners.
        """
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
        # Cosine smoothstep ease curve
        ease = 0.5 * (1.0 - np.cos(np.pi * frac))
        c = anchors[i0] * (1.0 - ease) + anchors[i1] * ease
        if gamma != 1.0:
            c = np.power(np.maximum(0.0, c / 255.0), gamma) * 255.0
        return c

    def set_palette(self, key: str):
        from engine.palettes import CINEMA_PALETTES, get_cinema_palette
        if key in CINEMA_PALETTES:
            self.palette_key = key
            cp = get_cinema_palette(key)
            # Renderers index role arrays (palette["dark"] * x); to_dict() is the API shape.
            self.palette = {"name": cp.name,
                            **{k: np.array(v, dtype=float) for k, v in cp.roles.items()}}
            self.album_sync_enabled = False
        elif key in PALETTES:
            self.palette_key = key
            self.palette = PALETTES[key]
            self.album_sync_enabled = (key == "album")
        try:
            from engine.config_manager import get_config_manager
            get_config_manager().update(active_palette=self.palette_key)
        except Exception:
            pass

    def set_hardware_pattern(self, pattern_id: int, music_reactive: Optional[bool] = None, manual_speed: Optional[int] = None, preserve_mode: bool = False):
        """Activates one of the 210 factory IC patterns with optional music-reactive speed modulation."""
        pid = int(np.clip(pattern_id, 1, 210))
        self.hardware_pattern_idx = pid
        self.wled_native_fx = None
        self.wled_native_fx_name = None
        if not preserve_mode:
            self.mode = f"hw_pattern_{pid}"
        meta = HARDWARE_PATTERNS_MAP.get(pid, {})
        self.hardware_pattern_name = meta.get("name", f"Pattern #{pid}")
        if music_reactive is not None:
            self.hardware_music_reactive = bool(music_reactive)
        if manual_speed is not None:
            self.hardware_manual_speed = int(np.clip(manual_speed, 1, 100))
        # Initialize running speed to manual speed immediately to avoid starting in a stalled state
        self.hw_beat_envelope = 0.0
        self.hardware_speed = self.hardware_manual_speed
        self._end_color_test()
        print(f"✨ Activated Hardware Pattern #{pid}: '{self.hardware_pattern_name}' (Music Reactive: {self.hardware_music_reactive}, Speed: {self.hardware_speed})")

    def set_wled_effect(self, fx: int, name: Optional[str] = None, speed: int = 128, intensity: int = 128, palette: int = 0):
        """Activates one of the 220 native on-chip WLED effects."""
        self.wled_native_fx = int(fx)
        self.wled_native_fx_name = str(name) if name else f"Effect #{fx}"
        self.wled_native_speed = int(speed)
        self.wled_native_intensity = int(intensity)
        self.wled_native_pal = int(palette)
        self.hardware_pattern_idx = None
        self.mode = f"wled_{fx}"
        self._end_color_test()
        print(f"⚡ Activated WLED Native Effect #{fx} ('{self.wled_native_fx_name}') [Speed: {speed}, Int: {intensity}, Pal: {palette}]")

    def enter_solid(self, rgb, transient: bool = False) -> None:
        """A Colors-tab pick: leave any IC pattern or native WLED effect and show solid.

        Clearing wled_native_fx lets the runtime's native sync hand the strip back to
        DDP streaming on its next tick. transient marks a diagnostic test colour: the
        runtime does not save it, and the next real mode or colour change ends it.
        """
        if transient:
            if not self.color_test_active:
                self._color_before_test = np.array(self.custom_color, dtype=float)
            self.color_test_active = True       # before the colour, for the runtime's thread
        self.hardware_pattern_idx = None
        self.hardware_pattern_name = ""
        self.wled_native_fx = None
        self.wled_native_fx_name = None
        self.custom_color = np.array(rgb, dtype=float)
        self.mode = "solid"
        self.power_on = True
        if not transient:
            self.color_test_active = False
            self._color_before_test = None

    def _end_color_test(self) -> None:
        """A real mode change after a test colour: give the user's own colour back."""
        if self.color_test_active:
            if self._color_before_test is not None:
                self.custom_color = self._color_before_test
            self._color_before_test = None
            self.color_test_active = False      # after the colour, for the runtime's thread

    def get_effective_mode(self) -> str:
        """Resolves active rendering mode considering AI Vibe Curator, AutoPilot, and Direct Mode."""
        return self.mode

    def set_mode(self, mode: str):
        mode_str = str(mode).lower().strip()
        self.mode = mode_str
        self._end_color_test()
        self.wled_native_fx = None
        self.wled_native_fx_name = None

        if self.mode == "vibe_match":
            # a software effect on the engine renderer, not a native IC pattern
            self.vibe_curator.classify_live(force=True)
            self.hardware_pattern_idx = None
            self.hardware_pattern_name = ""
            return

        if self.mode in ("vibe_curator", "song_vibe", "ai_vibe"):
            self.vibe_curator.classify_live(force=True)
            pid = self.vibe_curator.current_hw_pattern
            self.set_hardware_pattern(pid, music_reactive=True, preserve_mode=True)
            print(f"🔮 AI Vibe Match activated -> Curating 210 App Effect #{pid}: '{self.vibe_curator.current_hw_pattern_name}' (Music-reactive beat sync active)")
            return

        # Check if hardware pattern mode like "hw_pattern_45" or "pattern_45" or "hw_45"
        hw_match = re.match(r"^(?:hw_pattern_|pattern_|hw_)(\d+)$", mode_str)
        if hw_match:
            pid = int(hw_match.group(1))
            self.set_hardware_pattern(pid)
        elif self.mode == "hardware_comet":
            self.set_hardware_pattern(25)
        elif self.mode in ("hardware_rainbow_stream", "ic_rainbow_dream"):
            self.set_hardware_pattern(1)
        elif self.mode in ("ic_meteor_shower",):
            self.set_hardware_pattern(45)
        elif self.mode in ("ic_waterfall",):
            self.set_hardware_pattern(8)
        else:
            self.hardware_pattern_idx = None
            self.hardware_pattern_name = ""

    def on_track_change(self, title: str, artist: str, album: str = "", profile: Optional[dict] = None):
        """Called automatically when track metadata changes."""
        self.vibe_curator.on_track_change(title, artist, album, profile)
        if profile:
            print(f"🎵 Recognized '{title}' by '{artist}' -> Restoring saved profile: Mode={profile.get('mode')}, HW_Pattern={profile.get('hw_pattern')}")
            if self.mode not in ("vibe_match", "vibe_curator", "song_vibe", "ai_vibe"):
                if profile.get("hw_pattern"):
                    self.set_hardware_pattern(int(profile["hw_pattern"]), music_reactive=True)
                elif profile.get("mode"):
                    self.set_mode(profile["mode"])
            if profile.get("palette"):
                self.set_palette(profile["palette"])
            if "sensitivity" in profile:
                self.sensitivity = profile["sensitivity"]
            if "speed" in profile:
                self.speed_multiplier = profile["speed"]
        else:
            if self.album_sync_enabled:
                self.set_palette("album")
            if self.autopilot_enabled or self.mode == "autopilot":
                print(f"🎵 New track '{title}' by '{artist}' -> Auto-Pilot adapting affective trajectory...")
                self.autopilot.dwell_timer = self.autopilot.min_dwell_seconds

    def process_frame(self, audio_data: np.ndarray):
        now = time.monotonic()
        dt = max(0.010, min(0.060, now - self.last_frame_time)) if self.last_frame_time > 0 else 0.025
        self.last_frame_time = now

        if self.hw_speed_sustain_timer > 0:
            self.hw_speed_sustain_timer = max(0.0, self.hw_speed_sustain_timer - dt)

        rms = float(np.sqrt(np.mean(audio_data ** 2)))
        self.current_rms = rms

        # Paused / silence detection
        if rms < 0.001:
            self.is_playing = False
            self.hw_speed_sustain_timer = 0.0
            self.hw_ramp_phase = "DIP"
            self.hw_ramp_timer = 0.0
            self.hw_rolling_bass_flux *= 0.90
            self.beat_envelope *= 0.70
            self.hw_beat_envelope *= 0.65
            self.hw_vocal_envelope *= 0.70
            self.rhythm_density *= 0.94
            self.vocal_density *= 0.94
            self.zone1_envelope *= 0.70
            self.zone2_envelope *= 0.70
            self.vocal_envelope *= 0.75
            self.tension_level *= 0.80
            self.drop_strobe_timer = 0.0
            self.drop_mode_timer = 0.0
            self.spectrum_bins = [v * 0.7 for v in self.spectrum_bins]
            
            effective_mode = self.get_effective_mode()
            ambient_modes = (
                "liquid_flow", "flow", "solid", "candle", "breathe", "sunset", "aurora", "rainbow_drift", "ocean",
                "cyberpunk", "party_rainbow", "meteor_rain", "ambient_silk", "ambient_aurora",
                "ambient_sunset", "ambient_nebula", "ambient_waterfall", "ic_waterfall",
                "ic_rainbow_dream", "ic_meteor_shower"
            )
            if effective_mode in ambient_modes or effective_mode.startswith("hw_pattern_") or self.hardware_pattern_idx is not None:
                self._render_ambient(effective_mode)
                return

            if self.idle_behavior == "off":
                self.output_rgb = self.output_rgb * 0.75
                self.zone1_rgb = self.zone1_rgb * 0.75
                self.zone2_rgb = self.zone2_rgb * 0.75
                output_dark = np.max(self.output_rgb) < 1.0
                # output_rgb carries master_brightness, so it cannot decide for master-free zones.
                zones_dark = (max(np.max(self.zone1_rgb), np.max(self.zone2_rgb)) < 1.0
                              if self.zones_ignore_master else output_dark)
                if output_dark:
                    self.output_rgb = np.array([0.0, 0.0, 0.0], dtype=float)
                if zones_dark:
                    self.zone1_rgb = np.array([0.0, 0.0, 0.0], dtype=float)
                    self.zone2_rgb = np.array([0.0, 0.0, 0.0], dtype=float)
            else:
                breathe = 5.0 + 3.0 * np.sin(now * 1.0)
                target = self.palette["dark"] * (breathe / 50.0)
                self.output_rgb = self.output_rgb * 0.88 + target * 0.12
                if self.zones_ignore_master:
                    # output_rgb carries master_brightness, so zones fade on their own values.
                    self.zone1_rgb = self.zone1_rgb * 0.88 + target * 0.12
                    self.zone2_rgb = self.zone2_rgb * 0.88 + target * 0.12
                else:
                    self.zone1_rgb = self.output_rgb.copy()
                    self.zone2_rgb = self.output_rgb.copy()
            return

        self.is_playing = True
        self.rolling_rms = max(0.004, self.rolling_rms * 0.985 + rms * 0.015)
        vol_scale = min(1.0, max(0.04, rms / (self.rolling_rms * 1.5 + 1e-6)))

        # ---------------------------------------------------------------------
        # Module 1: 32-Band FFT and Acoustic Filtering
        # ---------------------------------------------------------------------
        fft_data = np.abs(np.fft.rfft(audio_data))
        freqs = np.fft.rfftfreq(len(audio_data), 1.0 / SAMPLE_RATE)

        # 32 spectrum bins for live canvas UI and WLED 16-band audio sync (logarithmic)
        if not hasattr(self, "_log_edges") or len(self._log_edges) != 33:
            self._log_edges = np.geomspace(50.0, 14000.0, 33)
            self._fft_window = np.hanning(len(audio_data))
        if len(self._fft_window) != len(audio_data):
            self._fft_window = np.hanning(len(audio_data))

        windowed_fft = np.abs(np.fft.rfft(audio_data * self._fft_window))
        sens = getattr(self, "sensitivity", 1.0)
        new_bins = []
        for i in range(32):
            lo_idx = max(1, int(np.searchsorted(freqs, self._log_edges[i])))
            hi_idx = max(lo_idx + 1, int(np.searchsorted(freqs, self._log_edges[i + 1])))
            val = float(np.mean(windowed_fft[lo_idx:hi_idx])) if hi_idx > lo_idx else 0.0
            eq = (self._log_edges[i] / 150.0) ** 0.35
            norm_val = min(1.0, (val * eq / (self.rolling_rms * 70.0 + 1e-5)) * sens)
            new_bins.append(norm_val)
        self.spectrum_bins = [
            self.spectrum_bins[i] * 0.35 + new_bins[i] * 0.65 for i in range(32)
        ]

        # Extract isolated band energies
        for name, (f_low, f_high) in self.bands.items():
            mask = (freqs >= f_low) & (freqs < f_high)
            val = float(np.mean(fft_data[mask])) if np.any(mask) else 0.0
            self.prev_band_energies[name] = self.band_energies[name]
            self.band_energies[name] = val
            self.peak_energies[name] = max(0.001, max(self.peak_energies[name] * 0.993, val))

        norm = {
            k: min(1.5, (self.band_energies[k] / (self.peak_energies[k] + 1e-6)) * self.sensitivity)
            for k in self.bands
        }

        # Beat & kick transient detection (true half-wave rectified spectral flux)
        prev_norm = {
            k: min(1.5, (self.prev_band_energies[k] / (self.peak_energies[k] + 1e-6)) * self.sensitivity)
            for k in self.bands
        }
        kick_flux = max(0.0, norm["kick"] - prev_norm["kick"])
        sub_flux = max(0.0, norm["sub_bass"] - prev_norm["sub_bass"])
        bass_hit = max(kick_flux * 2.5, sub_flux * 2.8)

        if bass_hit > 0.28:
            self.beat_envelope = min(1.0, max(self.beat_envelope, bass_hit * 1.25))
        else:
            self.beat_envelope *= 0.74

        # High-Mid (Snare/Clap) & Highs Transient Detection for Zone 2
        high_mid_flux = max(0.0, norm["high_mid"] - prev_norm["high_mid"])
        highs_flux = max(0.0, norm["highs"] - prev_norm["highs"])
        snare_hit = max(high_mid_flux * 2.8, highs_flux * 2.5)

        # Alternating Beat State Machine (Dual-Zone Ping-Pong)
        if bass_hit > 0.28 and (now - self.last_beat_time > 0.13):
            self.pingpong_active_zone = 2 if self.pingpong_active_zone == 1 else 1
            self.beat_count += 1
            self.last_beat_time = now

        # Vocal Formant Extraction (300 - 3500 Hz)
        vocal_core_mask = (freqs >= 300) & (freqs < 3500)
        core_p = float(np.mean(fft_data[vocal_core_mask])) if np.any(vocal_core_mask) else 0.0
        vocal_norm = (core_p / (self.peak_energies["vocal_formant"] + 1e-6)) * self.sensitivity * vol_scale

        if vocal_norm > 0.20:
            self.vocal_envelope = self.vocal_envelope * 0.25 + min(1.3, vocal_norm * 1.1) * 0.75
            self.is_vocal_active = True
        else:
            self.vocal_envelope *= 0.85
            self.is_vocal_active = self.vocal_envelope > 0.12

        # Pure Background Rhythm (Bass & Kick Beat) Isolation:
        # Strictly focused on 20-80 Hz (Sub-bass, 808s) and 80-160 Hz (Kick drum transient onsets).
        pure_bass_hit = max(kick_flux * 2.8, sub_flux * 3.0)
        
        # Explicit Vocal & Pitch Rejection for Beat Envelope:
        # Suppress vocal formant energy so pure singing alone does not trigger kick transients
        vocal_bleed = max(0.0, vocal_norm - 0.20)
        if pure_bass_hit < 0.45 and vocal_bleed > 0.08:
            pure_bass_hit = max(0.0, pure_bass_hit - vocal_bleed * 0.85)

        # Adaptively track rolling background bass flux (fast adaptation to track volume)
        self.hw_rolling_bass_flux = self.hw_rolling_bass_flux * 0.88 + pure_bass_hit * 0.12

        # Beat Onset Detection (High-Contrast Speed Ramp Trigger):
        # Must exceed noise floor (0.22) AND significantly punch above rolling background flux
        # This guarantees that even in loud/heavy songs, only true kick attacks fire!
        onset_threshold = max(0.22, self.hw_rolling_bass_flux * 1.40 + 0.05)
        is_beat_onset = (pure_bass_hit >= onset_threshold)

        # Prevent double-triggering on single kick drums (minimum 170ms spacing = up to 350 BPM)
        time_since_last_beat = now - self.hw_last_beat_time
        can_trigger_beat = time_since_last_beat >= 0.170

        if is_beat_onset and can_trigger_beat:
            # BAM! A new kick beat onset has hit!
            self.hw_ramp_phase = "BURST"
            self.hw_ramp_timer = 0.135  # Hold high speed for ~135ms (visible rapid sprint)
            self.hw_last_beat_time = now
            # Harder kicks hit 100, softer kicks hit 88-94
            self.hw_beat_hit_intensity = float(np.clip(pure_bass_hit * 1.4, 0.70, 1.0))
            self.hw_beat_envelope = 1.0
        else:
            self.hw_beat_envelope *= 0.72

        # Dedicated Vocal Phrasing & Melodic Flow Envelope:
        # Scaled by volume so quiet pauses or whispers allow speed to slow down
        vocal_core = max(0.0, vocal_norm - 0.10)
        melody_support = max(0.0, ((norm["low_mid"] * 0.4 + norm["high_mid"] * 0.6) * vol_scale) - 0.12)
        vocal_melody_surge = min(1.0, vocal_core * 1.35 + melody_support * 0.40)

        if vocal_melody_surge > self.hw_vocal_envelope:
            # Smooth musical vocal attack (~80-100ms swell)
            self.hw_vocal_envelope = self.hw_vocal_envelope * 0.42 + vocal_melody_surge * 0.58
            if vocal_melody_surge > 0.28 and self.hw_texture_mode == "vocal":
                # Sustained vocal phrasing echo: 0.35 to 0.50 seconds
                self.hw_speed_sustain_timer = max(self.hw_speed_sustain_timer, 0.35 + min(0.20, vocal_melody_surge * 0.25))
        else:
            # Gentle, expressive lyrical decay (~350ms release)
            self.hw_vocal_envelope = self.hw_vocal_envelope * 0.86 + vocal_melody_surge * 0.14

        # Dynamic Audio Texture & Song Content Classifier:
        # Evaluates rhythm density vs vocal/melody presence over a rolling window
        if pure_bass_hit > 0.22:
            self.rhythm_density = min(1.0, self.rhythm_density + 0.35)
        else:
            self.rhythm_density *= 0.980  # ~1.8 second rolling half-life

        if (vocal_norm > 0.22 or self.is_vocal_active) and vol_scale > 0.15:
            self.vocal_density = min(1.0, self.vocal_density + 0.18)
        else:
            self.vocal_density *= 0.982  # ~2.0 second rolling half-life

        # Continuous Texture Balance: 1.0 = Pure Kick/Beat, 0.0 = Pure Vocal/Melody
        total_activity = self.rhythm_density + self.vocal_density
        if total_activity > 0.04:
            raw_balance = self.rhythm_density / (self.rhythm_density + self.vocal_density * 1.15 + 1e-5)
        else:
            raw_balance = 0.5  # Neutral

        # Smooth texture transition so the speed mode never flickers abruptly
        self.texture_balance = self.texture_balance * 0.94 + raw_balance * 0.06

        # Determine live texture mode based on user mode preference:
        if self.hardware_speed_mode == "beat":
            self.hw_texture_mode = "beat"
        elif self.hardware_speed_mode == "vocal":
            self.hw_texture_mode = "vocal"
        else:  # "auto"
            # Schmitt trigger / Hysteresis threshold to prevent chatter:
            if self.rhythm_density > 0.28 or self.texture_balance >= 0.45:
                self.hw_texture_mode = "beat"
            elif self.rhythm_density < 0.20 and self.texture_balance <= 0.35:
                self.hw_texture_mode = "vocal"

        # Dual-Zone Envelopes Update
        effective_mode = self.get_effective_mode()
        if effective_mode in ("dual_split", "dual_zone_split", "split_beat", "dual_split_beat"):
            # Zone 1 (Kick / 808 Sub-bass)
            if bass_hit > 0.24:
                self.zone1_envelope = min(1.0, max(self.zone1_envelope, bass_hit * 1.30))
            else:
                self.zone1_envelope *= 0.72

            # Zone 2 (Snare / Clap / Vocal / Highs)
            z2_trigger = max(snare_hit * 1.25, (vocal_norm * 0.95 if self.is_vocal_active else 0.0))
            if z2_trigger > 0.22:
                self.zone2_envelope = min(1.0, max(self.zone2_envelope, z2_trigger * 1.25))
            else:
                self.zone2_envelope *= 0.74

        elif effective_mode in ("dual_pingpong", "dual_zone_pingpong", "dual_bounce", "pingpong_beat", "dual_ping_pong"):
            # Alternating Ping-Pong: Beat triggers either Zone 1 or Zone 2
            if bass_hit > 0.24:
                if self.pingpong_active_zone == 1:
                    self.zone1_envelope = min(1.0, max(self.zone1_envelope, bass_hit * 1.35))
                else:
                    self.zone2_envelope = min(1.0, max(self.zone2_envelope, bass_hit * 1.35))
            self.zone1_envelope *= 0.72
            self.zone2_envelope *= 0.72
        else:
            self.zone1_envelope = self.beat_envelope
            self.zone2_envelope = self.beat_envelope

        # Vocal Pitch Centroid Tracking
        if np.any(vocal_core_mask):
            v_freqs = freqs[vocal_core_mask]
            v_mags = fft_data[vocal_core_mask]
            if np.sum(v_mags) > 1e-5:
                v_centroid = float(np.sum(v_freqs * v_mags) / np.sum(v_mags))
                target_pitch = np.clip((v_centroid - 600.0) / 1800.0, 0.0, 1.0)
                self.vocal_pitch_ratio = self.vocal_pitch_ratio * 0.82 + target_pitch * 0.18

        # Dynamic Crest & Drop Detector
        treble_ratio = norm["highs"] / (norm["sub_bass"] + norm["kick"] + 0.1)
        if treble_ratio > 1.35 and norm["highs"] > 0.45:
            self.tension_level = min(1.0, self.tension_level + 0.06)
        else:
            self.tension_level = max(0.0, self.tension_level - 0.02)

        drop_trigger = (
            self.drop_strobe_enabled and 
            (self.tension_level > 0.38 or self.drop_mode_timer > 0) and 
            (sub_flux > 0.50 or kick_flux > 0.55) and (norm["sub_bass"] > 0.75)
        )

        is_flash_strobe = False
        if drop_trigger and self.drop_strobe_timer <= 0:
            self.is_drop = True
            self.drop_strobe_timer = 0.14
            self.drop_mode_timer = 5.0
            self.tension_level = 0.0
            is_flash_strobe = True
        else:
            self.is_drop = False

        if self.drop_strobe_timer > 0:
            self.drop_strobe_timer -= 0.033
        if self.drop_mode_timer > 0:
            self.drop_mode_timer -= 0.033

        # ---------------------------------------------------------------------
        # Module 2: AI MER & Affective Color Palette Synthesis
        # ---------------------------------------------------------------------
        v, a, quad = self.mer.update(
            fft_data=fft_data,
            freqs=freqs,
            rms=rms,
            rolling_rms=self.rolling_rms,
            norm_bands=norm,
            vocal_norm=vocal_norm,
        )
        self.affective_palette = AffectiveColorPsychology.generate_affective_palette(
            valence=v, arousal=a, rms=rms, rolling_rms=self.rolling_rms
        )

        # ---------------------------------------------------------------------
        # Module 3 & 7: Auto-Pilot Director & AI Song Vibe Curator Update
        # ---------------------------------------------------------------------
        if self.mode in ("vibe_curator", "song_vibe", "ai_vibe"):
            self.vibe_curator.update(norm=norm, rms=rms, freqs=freqs, fft_data=fft_data, dt=dt)
            effective_mode = self.vibe_curator.current_curated_mode
            active_palette = self.vibe_curator.get_active_palette()
        elif self.mode == "autopilot":
            self.autopilot.update(valence=v, arousal=a, quadrant=quad, dt=0.033)
            effective_mode = self.autopilot.current_autonomous_mode
            active_palette = self.affective_palette
        else:
            effective_mode = self.mode
            active_palette = self.palette

        # Multi-harmonic wave phases (Golden Ratio phi = 1.618)
        vol_scale = min(1.0, rms / (self.rolling_rms * 2.0 + 1e-6))
        energy_factor = (norm["sub_bass"] * 0.45 + norm["kick"] * 0.40 + norm["highs"] * 0.15) * vol_scale

        # Dynamic Musical Energy / Transient Surge Calculation:
        beat_thrust = float(self.beat_envelope ** 0.72)
        vol_ratio = float(rms / (self.rolling_rms * 2.0 + 1e-6))
        loudness_surge = float(np.clip(vol_ratio ** 1.8, 0.0, 1.5))
        drop_multiplier = 1.45 if self.is_drop else 1.0

        # WIDE DYNAMIC RANGE SPEED (Software Flowing Lights & Rivers):
        # Baseline fluid crawl: ~0.016 (visibly alive and flowing at ~12s per full loop at 30 FPS)
        # Peak transient surge: ~0.38 (lightning rush on kick transients & drops!)
        crawl_speed = 0.016
        surge_speed = ((energy_factor ** 1.3) * 0.18 + beat_thrust * 0.28) * drop_multiplier
        target_wave_speed = (crawl_speed + surge_speed) * self.speed_multiplier

        # Zero-lag explosive attack on beat hits / Smooth musical deceleration
        if target_wave_speed > self.wave_speed:
            self.wave_speed = target_wave_speed
        else:
            self.wave_speed = self.wave_speed * 0.82 + target_wave_speed * 0.18

        self.wave_phase = (self.wave_phase + self.wave_speed) % (2.0 * np.pi)
        self.fluid_phase_1 = (self.fluid_phase_1 + self.wave_speed * 1.000) % (2.0 * np.pi)
        self.fluid_phase_2 = (self.fluid_phase_2 + self.wave_speed * 0.618) % (2.0 * np.pi)
        self.fluid_phase_3 = (self.fluid_phase_3 + self.wave_speed * 1.618) % (2.0 * np.pi)
        self.ocean_phase = (self.ocean_phase + self.wave_speed * (0.60 + 1.2 * norm["sub_bass"])) % (2.0 * np.pi)
        self.lava_phase = (self.lava_phase + self.wave_speed * (0.50 + 1.3 * norm["kick"])) % (2.0 * np.pi)

        # ---------------------------------------------------------------------
        # Render By Mode
        # ---------------------------------------------------------------------
        if not self.power_on:
            self.output_rgb = np.array([0.0, 0.0, 0.0])
            return

        effective_mode = self.get_effective_mode()

        if self.drop_strobe_timer > 0:
            rendered = active_palette["drop"].copy() * self.master_brightness
            is_flash_strobe = True
        else:
            rendered = self._render_mode(effective_mode, active_palette, norm, vol_scale)

        # ---------------------------------------------------------------------
        # Module 4: Asymmetric Silk Filter & Slew-Rate Limiter (Zero-Lag Punch)
        # ---------------------------------------------------------------------
        sm = max(0.35, min(3.0, self.smoothness))
        mean_target = float(np.mean(rendered))
        mean_current = float(np.mean(self.output_rgb))
        is_rising = mean_target > mean_current
        is_punch = is_rising or (bass_hit > 0.25) or is_flash_strobe
        
        # Snappy instantaneous attack on beats, velvety liquid slow decay on release
        if is_punch:
            alpha = float(np.clip(0.88 / sm, 0.50, 0.98))
            if bass_hit > 0.35 or is_flash_strobe:
                alpha = 0.98
        else:
            alpha = float(np.clip(0.12 / sm, 0.025, 0.35))
            
        filtered_rgb = self.output_rgb * (1.0 - alpha) + rendered * alpha

        # ---------------------------------------------------------------------
        # Module 6: Physiological Safety Constraints
        # ---------------------------------------------------------------------
        safe_rgb = self.safety.enforce_safety(filtered_rgb, is_flash_event=is_flash_strobe, now=now)

        # ---------------------------------------------------------------------
        # Module 4: Perceptual Gamma Power Curve (gamma = 1.6 - 1.8)
        # ---------------------------------------------------------------------
        gamma = 1.7
        normalized_c = np.clip(safe_rgb / 255.0, 0.0, 1.0)
        self.output_rgb = np.power(normalized_c, gamma) * 255.0
        self.zone1_rgb = np.power(np.clip(self.zone1_rgb / 255.0, 0.0, 1.0), gamma) * 255.0
        self.zone2_rgb = np.power(np.clip(self.zone2_rgb / 255.0, 0.0, 1.0), gamma) * 255.0

        if self.hardware_pattern_idx is not None:
            base_speed = float(self.hardware_manual_speed)
            if self.hardware_music_reactive:
                # High-Contrast Beat Speed Ramp Engine (Rapid Sprints & Deep Valley Dips):
                # Every beat explodes to high speed (88-100), then immediately dives down
                # into the valley dip (12-24) so each beat is clearly and unmistakably visible!
                dip_speed = max(12.0, base_speed * 0.38)
                high_speed = min(100.0, max(88.0, base_speed + (100.0 - base_speed) * self.hw_beat_hit_intensity))

                if self.hw_texture_mode == "vocal":
                    # --- VOCAL & MELODY FLOW MODE ---
                    vocal_surge = float(self.hw_vocal_envelope ** 1.1)
                    if vocal_surge > 0.18:
                        target_hw_speed = int(min(100.0, dip_speed + (100.0 - dip_speed) * min(1.0, vocal_surge * 1.35)))
                    else:
                        target_hw_speed = int(dip_speed)

                    if target_hw_speed > self.hardware_speed:
                        self.hardware_speed = target_hw_speed
                    else:
                        self.hardware_speed = max(int(dip_speed), int(self.hardware_speed * 0.82 + target_hw_speed * 0.18))
                else:
                    # --- BEAT & RHYTHM SPEED RAMP MODE ---
                    if self.hw_ramp_phase == "BURST":
                        self.hw_ramp_timer -= dt
                        target_hw_speed = int(high_speed)
                        if self.hw_ramp_timer <= 0:
                            self.hw_ramp_phase = "DECAY"
                            self.hw_ramp_timer = 0.150  # 150ms ramp-down into dip

                    elif self.hw_ramp_phase == "DECAY":
                        self.hw_ramp_timer -= dt
                        # Cosine smooth descent from high_speed down to dip_speed
                        progress = 1.0 - max(0.0, self.hw_ramp_timer / 0.150)
                        ease = 0.5 * (1.0 + np.cos(np.pi * progress))  # 1.0 -> 0.0
                        target_hw_speed = int(dip_speed + (high_speed - dip_speed) * ease)
                        if self.hw_ramp_timer <= 0:
                            self.hw_ramp_phase = "DIP"
                            target_hw_speed = int(dip_speed)

                    else:  # "DIP"
                        # Resting in the valley / crawl between beats
                        target_hw_speed = int(dip_speed)

                    self.hardware_speed = target_hw_speed
            else:
                self.hardware_speed = int(np.clip(base_speed * self.speed_multiplier, 1, 100))

    def _render_mode(self, mode: str, palette: Dict[str, np.ndarray], 
                     norm: Dict[str, float], vol_scale: float) -> np.ndarray:
        """Executes lighting shader algorithms for all 14+ modes."""
        # superseded by engine/fx_rivers.py, fx_beat.py and fx_ambient.py: the 40 panel modes are
        # drawn by engine.renderer. The branches below are kept (not deleted) because AutoPilotDirector
        # and the legacy colour/envelope state still run through this path for those ids; only the
        # ic_*/vibe modes and the zone colours are still consumed from it.
        rendered = np.array([0.0, 0.0, 0.0])

        # 1. LIQUID MERCURY RIVER (Multi-Harmonic Palette River)
        if mode in ("flow", "liquid_flow"):
            fluid_s = (
                0.52 * np.sin(self.fluid_phase_1) +
                0.32 * np.sin(self.fluid_phase_2) +
                0.16 * np.sin(self.fluid_phase_3)
            )
            sample_phase = (fluid_s + 1.0) * np.pi
            base_color = self.sample_palette_cyclic(palette, sample_phase, gamma=1.6)
            swell = (vol_scale ** 1.1) * (0.35 + 0.65 * (self.beat_envelope ** 1.2))
            rendered = base_color * swell

        # 2. TIDAL OCEAN WAVE (Abyss Navy -> Cobalt -> Electric Cyan -> Foam Crest)
        elif mode in ("ocean", "ocean_swell"):
            tide_sin = 0.5 + 0.5 * np.sin(self.ocean_phase)
            c_abyss = np.array([0.0, 10.0, 45.0])
            c_cobalt = np.array([0.0, 60.0, 190.0])
            c_cyan = np.array([0.0, 220.0, 255.0])
            c_crest = np.array([220.0, 250.0, 255.0])
            if tide_sin < 0.5:
                t = tide_sin / 0.5
                water_color = c_abyss * (1.0 - t) + c_cobalt * t
            else:
                t = (tide_sin - 0.5) / 0.5
                water_color = c_cobalt * (1.0 - t) + c_cyan * t
            if self.beat_envelope > 0.55:
                water_color = water_color * 0.7 + c_crest * (0.3 * self.beat_envelope)
            sub_lift = 0.35 + 0.65 * (norm["sub_bass"] ** 1.2)
            rendered = water_color * (vol_scale * sub_lift)

        # 3. AURORA RIVER FLOW (Aurora Green -> Arctic Teal -> Polar Violet)
        elif mode in ("aurora", "aurora_river"):
            aurora_phase = (self.wave_phase * 0.7 + np.sin(self.fluid_phase_2) * 0.8) % (2.0 * np.pi)
            norm_p = (aurora_phase / (2.0 * np.pi)) * 3.0
            idx = int(norm_p) % 3
            frac = norm_p - int(norm_p)
            ease = 0.5 * (1.0 - np.cos(np.pi * frac))
            aurora_palette = [
                np.array([10.0, 240.0, 110.0]),
                np.array([0.0, 195.0, 255.0]),
                np.array([170.0, 30.0, 255.0]),
            ]
            aurora_color = aurora_palette[idx] * (1.0 - ease) + aurora_palette[(idx + 1) % 3] * ease
            rendered = aurora_color * ((vol_scale ** 1.05) * (0.4 + 0.6 * self.vocal_envelope))

        # 4. MOLTEN MAGMA FLOW (Deep Obsidian -> Crimson -> Liquid Gold)
        elif mode in ("lava", "lava_flow"):
            lava_s = 0.5 + 0.5 * np.sin(self.lava_phase)
            c_char = np.array([40.0, 5.0, 0.0])
            c_crimson = np.array([210.0, 15.0, 0.0])
            c_gold = np.array([255.0, 190.0, 20.0])
            if lava_s < 0.6:
                t = lava_s / 0.6
                magma = c_char * (1.0 - t) + c_crimson * t
            else:
                t = (lava_s - 0.6) / 0.4
                magma = c_crimson * (1.0 - t) + c_gold * t
            heat_lift = 0.30 + 0.70 * (norm["sub_bass"] ** 1.1)
            rendered = magma * (vol_scale * heat_lift)

        # 5. CYBERPUNK RIVER (Hot Magenta & Electric Neon Cyan)
        elif mode in ("cyberpunk", "cyber_stream"):
            s1 = 0.5 + 0.5 * np.sin(self.wave_phase)
            c_pink = np.array([255.0, 15.0, 140.0])
            c_cyan = np.array([0.0, 235.0, 255.0])
            stream_mix = c_pink * s1 + c_cyan * (1.0 - s1)
            glow = (vol_scale ** 1.1) * (0.4 + 0.6 * self.beat_envelope)
            rendered = stream_mix * glow

        # 6. PRISMATIC RAINBOW RIVER (Full 360-degree continuous spectrum)
        elif mode in ("prism", "prism_river", "rainbow_river"):
            self.hue_phase = (self.hue_phase + (0.003 + 0.012 * self.beat_envelope) * self.speed_multiplier) % 1.0
            r, g, b = colorsys.hsv_to_rgb(self.hue_phase, 1.0, 1.0)
            rainbow_color = np.array([r * 255.0, g * 255.0, b * 255.0])
            swell = (vol_scale ** 1.05) * (0.35 + 0.65 * self.beat_envelope)
            rendered = rainbow_color * swell

        # 7. VOCAL HARMONIC STREAM (Silky singing voice ribbon)
        elif mode in ("vocal", "vocal_stream"):
            if self.is_vocal_active:
                vocal_boost = min(1.3, self.vocal_envelope * 1.25)
                # Pitch sweeps across dark -> body -> beat -> peak
                rendered = self.sample_palette_cyclic(palette, self.vocal_pitch_ratio * np.pi, gamma=1.5) * vocal_boost
            else:
                # Dim resting body
                rendered = palette["dark"] * 0.45 * vol_scale

        # 8. BEAT PULSE (High-contrast kick punch)
        elif mode == "pulse":
            kick_intensity = self.beat_envelope ** 1.5
            color = palette["dark"] * 0.05 + palette["beat"] * (kick_intensity * 0.95)
            rendered = color * (vol_scale ** 1.3)

        # 9. 808 EARTHQUAKE (Sub-Bass Trap Rumble)
        elif mode in ("sub_bass", "808"):
            sub_intensity = norm["sub_bass"] ** 1.4
            rendered = (palette["dark"] * 0.4 + palette["beat"] * 0.6) * (sub_intensity * vol_scale)

        # 10. DROP STORM (High-frequency risers into detonating strobes)
        elif mode == "drop_storm":
            if self.drop_mode_timer > 0:
                flash_state = (int(time.monotonic() * 16) % 2) == 0
                rendered = palette["peak"] if flash_state else palette["beat"]
            else:
                rendered = palette["body"] * (0.3 + 0.7 * self.tension_level)

        # 11. SPECTRUM MORPH (Tri-band split)
        elif mode in ("spectrum", "tri_band"):
            color_mix = (
                palette["dark"] * (norm["sub_bass"] * 0.5) +
                palette["beat"] * (norm["kick"] * 0.8) +
                palette["peak"] * (norm["highs"] * 0.5)
            )
            rendered = color_mix * vol_scale

        # 12. RAVE STROBE (Fast club percussion transients)
        elif mode == "rave":
            fast_transient = max(norm["kick"], norm["highs"])
            rave_on = fast_transient > 0.65 and (int(time.monotonic() * 20) % 2 == 0)
            rendered = palette["peak"] if rave_on else palette["dark"] * 0.2

        # 13. CARDIAC PULSE (Biological double-thump pulse)
        elif mode == "cardiac":
            pulse_wave = (np.sin(time.monotonic() * 4.5 * self.speed_multiplier) + 
                          0.5 * np.sin(time.monotonic() * 9.0 * self.speed_multiplier))
            cardiac_lift = max(0.0, pulse_wave) ** 1.8
            rendered = palette["beat"] * cardiac_lift * vol_scale

        # 14. LOFI AMBIENT (Zero-strain soft warm acoustic swells)
        elif mode == "lofi":
            gentle_swell = 0.4 + 0.6 * np.sin(time.monotonic() * 0.8 * self.speed_multiplier)
            rendered = palette["body"] * gentle_swell * vol_scale

        # 15. DUAL-ZONE FREQUENCY SPLIT (Kick vs Snare & Vocals)
        elif mode in ("dual_split", "dual_zone_split", "split_beat", "dual_split_beat"):
            z1_intensity = self.zone1_envelope ** 1.35
            z2_intensity = self.zone2_envelope ** 1.35

            # Zone 1 (Kick / Sub-bass): Dark bass floor + fiery beat punch
            z1_color = palette["dark"] * 0.06 + palette["beat"] * (z1_intensity * 0.94)
            if self.zone1_envelope > 0.78:
                z1_color = z1_color * 0.72 + palette["drop"] * (0.28 * self.zone1_envelope)

            # Zone 2 (Snare / Claps / Vocal): Dark floor + complementary vibrant contrast
            z2_beat_c = palette.get("zone2_beat", palette["peak"])
            z2_peak_c = palette.get("zone2_peak", palette["drop"])
            z2_color = palette["dark"] * 0.06 + z2_beat_c * (z2_intensity * 0.94)
            if self.zone2_envelope > 0.78:
                z2_color = z2_color * 0.72 + z2_peak_c * (0.28 * self.zone2_envelope)

            self.zone1_rgb = z1_color * (vol_scale ** 1.1)
            self.zone2_rgb = z2_color * (vol_scale ** 1.1)

            # Physical BLE strip: continuous harmonic crossfade based on zone frequency balance (no strobing)
            total_env = self.zone1_envelope + self.zone2_envelope + 1e-5
            w1 = float(np.clip(self.zone1_envelope / total_env, 0.0, 1.0))
            rendered = self.zone1_rgb * w1 + self.zone2_rgb * (1.0 - w1)

        # 16. DUAL-ZONE ALTERNATING PING-PONG (Stereo Beat Bounce)
        elif mode in ("dual_pingpong", "dual_zone_pingpong", "dual_bounce", "pingpong_beat", "dual_ping_pong"):
            z1_intensity = self.zone1_envelope ** 1.4
            z2_intensity = self.zone2_envelope ** 1.4

            # Zone 1: Beat 1 kick punch
            z1_color = palette["dark"] * 0.04 + palette["beat"] * (z1_intensity * 0.96)
            if self.zone1_envelope > 0.75:
                z1_color = z1_color * 0.7 + palette["drop"] * (0.3 * self.zone1_envelope)

            # Zone 2: Beat 2 bounce punch
            z2_beat_c = palette.get("zone2_beat", palette["peak"])
            z2_peak_c = palette.get("zone2_peak", palette["drop"])
            z2_color = palette["dark"] * 0.04 + z2_beat_c * (z2_intensity * 0.96)
            if self.zone2_envelope > 0.75:
                z2_color = z2_color * 0.7 + z2_peak_c * (0.3 * self.zone2_envelope)

            self.zone1_rgb = z1_color * (vol_scale ** 1.15)
            self.zone2_rgb = z2_color * (vol_scale ** 1.15)

            # Smooth beat-synced harmonic crossfade between zones (no harsh strobing)
            phase = 0.5 + 0.5 * np.sin(time.monotonic() * 2.8 * self.speed_multiplier)
            rendered = self.zone1_rgb * phase + self.zone2_rgb * (1.0 - phase)

        # 17. 210 FACTORY HARDWARE IC PATTERNS (Music-reactive virtual strip simulation)
        elif self.hardware_pattern_idx is not None or mode.startswith("hw_pattern_"):
            pid = self.hardware_pattern_idx or 1
            colors = HARDWARE_PATTERNS_RGB.get(pid, [])
            if not colors:
                colors = [palette["beat"], palette["body"]]
            num_colors = len(colors)
            if num_colors == 1:
                base_c = colors[0].copy()
            else:
                p_phase = (self.wave_phase * 1.5 + (time.monotonic() * 0.8 * self.speed_multiplier)) % (2.0 * np.pi)
                norm_pos = (p_phase / (2.0 * np.pi)) * num_colors
                idx0 = int(norm_pos) % num_colors
                idx1 = (idx0 + 1) % num_colors
                frac = norm_pos - int(norm_pos)
                ease = 0.5 * (1.0 - np.cos(np.pi * frac))
                base_c = colors[idx0] * (1.0 - ease) + colors[idx1] * ease

            swell = (vol_scale ** 1.05) * (0.35 + 0.65 * self.beat_envelope)
            rendered = base_c * swell

        else:
            # Default fallback
            rendered = palette["body"] * vol_scale

        if mode not in ("dual_split", "dual_zone_split", "split_beat", "dual_split_beat",
                        "dual_pingpong", "dual_zone_pingpong", "dual_bounce", "pingpong_beat", "dual_ping_pong"):
            self.zone1_rgb = rendered.copy()
            self.zone2_rgb = rendered.copy()

        return rendered * self.master_brightness

    def _render_ambient(self, mode: str):
        """Renders ambient lighting effects independent of music."""
        t = time.monotonic()
        if mode in ("flow", "liquid_flow"):
            fluid_s = (
                0.52 * np.sin(t * 0.45 * self.speed_multiplier) +
                0.32 * np.sin(t * 0.28 * self.speed_multiplier + 1.047) +
                0.16 * np.sin(t * 0.72 * self.speed_multiplier + 2.094)
            )
            sample_phase = (fluid_s + 1.0) * np.pi
            base_color = self.sample_palette_cyclic(self.palette, sample_phase, gamma=1.6)
            rendered = base_color * 0.82
        elif mode == "solid":
            rendered = self.custom_color.copy()
        elif mode == "candle":
            flicker = 0.84 + 0.16 * (np.sin(t * 5.7) * np.sin(t * 11.2) * np.sin(t * 2.3))
            rendered = np.array([255.0, 85.0, 10.0]) * flicker
        elif mode == "breathe":
            b = 0.12 + 0.88 * (0.5 + 0.5 * np.sin(t * 0.85 * self.speed_multiplier))
            rendered = self.palette["body"] * (b ** 1.5)
        elif mode == "ambient_silk":
            silk_phase = (t * 0.45 * self.speed_multiplier) % (2.0 * np.pi)
            rendered = self.sample_palette_cyclic(self.palette, silk_phase, gamma=1.5)
        elif mode in ("aurora", "ambient_aurora"):
            phase = 0.5 + 0.5 * np.sin(t * 0.35 * self.speed_multiplier)
            c1 = np.array([20.0, 255.0, 120.0])
            c2 = np.array([0.0, 185.0, 255.0])
            rendered = c1 * (1.0 - phase) + c2 * phase
        elif mode in ("sunset", "ambient_sunset"):
            phase = 0.5 + 0.5 * np.sin(t * 0.30 * self.speed_multiplier)
            c1 = np.array([255.0, 80.0, 15.0])
            c2 = np.array([255.0, 25.0, 95.0])
            rendered = c1 * (1.0 - phase) + c2 * phase
        elif mode == "ambient_nebula":
            phase = 0.5 + 0.5 * np.sin(t * 0.28 * self.speed_multiplier)
            c1 = np.array([15.0, 5.0, 60.0])
            c2 = np.array([140.0, 0.0, 220.0])
            rendered = c1 * (1.0 - phase) + c2 * phase
        elif mode == "ambient_waterfall":
            phase = 0.5 + 0.5 * np.sin(t * 0.40 * self.speed_multiplier)
            c1 = np.array([0.0, 50.0, 25.0])
            c2 = np.array([0.0, 180.0, 80.0])
            rendered = c1 * (1.0 - phase) + c2 * phase
        elif mode == "rainbow_drift":
            self.hue_phase = (self.hue_phase + 0.003 * self.speed_multiplier) % 1.0
            r, g, b = colorsys.hsv_to_rgb(self.hue_phase, 1.0, 1.0)
            rendered = np.array([r * 255.0, g * 255.0, b * 255.0])
        elif mode.startswith("hw_pattern_") or self.hardware_pattern_idx is not None:
            pid = self.hardware_pattern_idx or 1
            colors = HARDWARE_PATTERNS_RGB.get(pid, [])
            if not colors:
                colors = [self.palette["body"]]
            num_colors = len(colors)
            if num_colors == 1:
                rendered = colors[0].copy()
            else:
                p_phase = (t * 0.7 * self.speed_multiplier) % (2.0 * np.pi)
                norm_pos = (p_phase / (2.0 * np.pi)) * len(colors)
                idx0 = int(norm_pos) % len(colors)
                idx1 = (idx0 + 1) % len(colors)
                frac = norm_pos - int(norm_pos)
                ease = 0.5 * (1.0 - np.cos(np.pi * frac))
                rendered = colors[idx0] * (1.0 - ease) + colors[idx1] * ease
        else:
            rendered = self.palette["body"]

        rendered *= self.master_brightness
        sm = max(0.4, self.smoothness)
        alpha = float(np.clip(0.14 / sm, 0.04, 0.40))
        filtered = self.output_rgb * (1.0 - alpha) + rendered * alpha
        safe = self.safety.enforce_safety(filtered, is_flash_event=False, now=t)
        self.output_rgb = np.power(np.clip(safe / 255.0, 0.0, 1.0), 1.7) * 255.0

        if self.hardware_pattern_idx is not None:
            base_speed = float(self.hardware_manual_speed)
            target_speed = int(np.clip(base_speed * self.speed_multiplier, 1, 100))
            self.hardware_speed = max(1, int(self.hardware_speed * 0.85 + target_speed * 0.15))


# =============================================================================
# Module 1: Zero-Mic Audio Capture (Linux PulseAudio & Windows WASAPI Loopback)
# =============================================================================
class PulseAudioMonitorCapture:
    """
    Zero-microphone digital loopback audio capture:
      - Linux: Native PulseAudio/PipeWire monitor source via parec
      - Windows: WASAPI Loopback via soundcard or pyaudiowpatch
    """
    def __init__(self, engine: MusicEngine):
        self.engine = engine
        self.running = False
        self.thread = None

    def start(self):
        self.running = True
        target_worker = self._capture_worker_windows if sys.platform == "win32" else self._capture_worker_linux
        self.thread = threading.Thread(target=target_worker, daemon=True)
        self.thread.start()

    def stop(self):
        self.running = False

    def _get_monitor_source(self) -> Optional[str]:
        # 1. Try pulsectl library
        try:
            import pulsectl
            with pulsectl.Pulse("lumina-monitor-query") as pulse:
                server_info = pulse.server_info()
                default_sink_name = server_info.default_sink_name
                for sink in pulse.sink_list():
                    if sink.name == default_sink_name:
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

    def _capture_worker_windows(self):
        read_chunk = 1024
        history_buffer = np.zeros(CHUNK_SIZE, dtype=np.float32)

        # 1. Try soundcard library
        try:
            import soundcard as sc
            speaker = sc.default_speaker()
            loopback = sc.get_microphone(id=str(speaker.name), include_loopback=True)
            print(f"✓ Windows WASAPI Loopback active: {speaker.name}")
            with loopback.recorder(samplerate=SAMPLE_RATE, channels=1) as recorder:
                while self.running:
                    data = recorder.record(numframes=read_chunk)
                    samples = data[:, 0].astype(np.float32)
                    history_buffer = np.roll(history_buffer, -read_chunk)
                    history_buffer[-read_chunk:] = samples
                    self.engine.process_frame(history_buffer)
            return
        except ImportError:
            pass
        except Exception as e:
            print(f"⚠️ soundcard loopback note: {e}")

        # 2. Try pyaudiowpatch library
        try:
            import pyaudiowpatch as pyaudio
            p = pyaudio.PyAudio()
            wasapi_info = p.get_host_api_info_by_type(pyaudio.paWASAPI)
            default_spk = p.get_device_info_by_index(wasapi_info["defaultOutputDevice"])
            loopback = None
            if default_spk.get("isLoopbackDevice"):
                loopback = default_spk
            else:
                for dev in p.get_loopback_device_info_generator():
                    if default_spk["name"] in dev["name"]:
                        loopback = dev
                        break
            if loopback:
                print(f"✓ Windows pyaudiowpatch Loopback active: {loopback['name']}")
                stream = p.open(
                    format=pyaudio.paInt16,
                    channels=1,
                    rate=SAMPLE_RATE,
                    input=True,
                    input_device_index=loopback["index"],
                    frames_per_buffer=read_chunk
                )
                while self.running:
                    raw_bytes = stream.read(read_chunk, exception_on_overflow=False)
                    new_samples = np.frombuffer(raw_bytes, dtype=np.int16).astype(np.float32) / 32768.0
                    history_buffer = np.roll(history_buffer, -read_chunk)
                    history_buffer[-read_chunk:] = new_samples
                    self.engine.process_frame(history_buffer)
                stream.stop_stream()
                stream.close()
                p.terminate()
                return
        except ImportError:
            pass
        except Exception as e:
            print(f"⚠️ pyaudiowpatch loopback note: {e}")

        print("⚠️ Windows Audio Loopback: Please run 'pip install soundcard' for zero-mic desktop audio capture.")
        while self.running:
            time.sleep(2.0)

    def _capture_worker_linux(self):
        while self.running:
            monitor_source = self._get_monitor_source()
            if not monitor_source:
                # Do NOT run parec without -d: that defaults to the user's physical microphone!
                time.sleep(1.0)
                continue

            cmd = ["parec", "--latency-msec=15", "--format=s16le", f"--rate={SAMPLE_RATE}", "--channels=1", "-d", monitor_source]

            bytes_per_sample = 2
            # 1024 samples hop size = 23.2ms update cycle (doubles DSP temporal resolution)
            read_chunk = 1024
            bytes_to_read = read_chunk * bytes_per_sample
            history_buffer = np.zeros(CHUNK_SIZE, dtype=np.float32)

            try:
                proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                while self.running:
                    raw_bytes = proc.stdout.read(bytes_to_read)
                    if not raw_bytes or len(raw_bytes) < bytes_to_read:
                        break
                    new_samples = np.frombuffer(raw_bytes, dtype=np.int16).astype(np.float32) / 32768.0
                    history_buffer = np.roll(history_buffer, -read_chunk)
                    history_buffer[-read_chunk:] = new_samples
                    self.engine.process_frame(history_buffer)
            except Exception:
                time.sleep(1.0)
            finally:
                try:
                    proc.terminate()
                except Exception:
                    pass
            time.sleep(0.5)

    _capture_worker = _capture_worker_linux


# =============================================================================
# Module 5: Bluetooth Low Energy BLEController
# =============================================================================
class BLEController:
    def __init__(self, engine: MusicEngine, address: str = STRIP_MAC):
        self.engine = engine
        self.address = address
        self.client: Optional["BleakClient"] = None
        self.is_connected = False
        self.power_off_sent = False
        self.force_wake_requested = False
        self.last_hardware_pattern: Optional[int] = None
        self.last_hardware_speed: Optional[int] = None
        self.last_speed_sent_time = 0.0
        self.last_sent_rgb = (-999, -999, -999)
        self.last_sent_time = 0.0

    def request_power_on(self):
        """Forces an immediate wake-up sequence and cache invalidation over BLE."""
        self.engine.power_on = True
        self.force_wake_requested = True
        self.power_off_sent = False

    def request_power_off(self):
        self.power_off_sent = False

    def _on_disconnect(self, client: "BleakClient"):
        print("⚠ Bluetooth disconnected! Auto-reconnecting in background...")
        self.is_connected = False

    async def run(self):
        backoff = 1.0
        # 25 FPS maximum BLE packet rate (40ms interval) to match physical PHY throughput
        frame_interval = 1.0 / 25.0

        while True:
            try:
                device = await self._get_device()
                if not device:
                    await asyncio.sleep(backoff)
                    backoff = min(3.0, backoff * 1.2)
                    continue

                print(f"Connecting to {device.name or self.address}...")
                from bleak import BleakClient
                async with BleakClient(device, disconnected_callback=self._on_disconnect, timeout=10.0) as client:
                    self.client = client
                    self.is_connected = True
                    self.power_off_sent = False
                    self.force_wake_requested = False
                    self.last_sent_rgb = (-999, -999, -999)
                    self.last_sent_time = 0.0
                    backoff = 1.0
                    print(f"✓ Connected to LED strip ({device.name or self.address})!")

                    # Wake strip with full power ON frame sequence
                    for f in LEDProtocol.power_on_frames():
                        await client.write_gatt_char(CHARACTERISTIC_UUID, f, response=False)
                        await asyncio.sleep(0.015)
                    br_pct = int(np.clip(self.engine.master_brightness * 100, 10, 100))
                    await client.write_gatt_char(CHARACTERISTIC_UUID, LEDProtocol.brightness_frame(br_pct), response=False)
                    await asyncio.sleep(0.03)

                    consecutive_errors = 0

                    while True:
                        if not self.is_connected or not client.is_connected:
                            break

                        t0 = time.monotonic()
                        try:
                            if not self.engine.power_on:
                                if not self.power_off_sent:
                                    print("▶ BLE: Powering OFF LED strip...")
                                    try:
                                        await client.write_gatt_char(CHARACTERISTIC_UUID, LEDProtocol.color_frame(0, 0, 0), response=False)
                                        for f in LEDProtocol.power_off_frames():
                                            await client.write_gatt_char(CHARACTERISTIC_UUID, f, response=False)
                                            await asyncio.sleep(0.01)
                                    except Exception as e:
                                        print(f"⚠ Power off write error: {e}")
                                    self.power_off_sent = True
                                    self.last_sent_rgb = (0, 0, 0)
                                await asyncio.sleep(0.05)
                                continue
                            else:
                                if self.power_off_sent or self.force_wake_requested:
                                    print("▶ BLE: Force-waking & powering ON LED strip (remote recovery)...")
                                    try:
                                        for f in LEDProtocol.power_on_frames():
                                            await client.write_gatt_char(CHARACTERISTIC_UUID, f, response=False)
                                            await asyncio.sleep(0.015)
                                        br_pct = int(np.clip(self.engine.master_brightness * 100, 10, 100))
                                        await client.write_gatt_char(CHARACTERISTIC_UUID, LEDProtocol.brightness_frame(br_pct), response=False)
                                        await asyncio.sleep(0.015)
                                    except Exception as e:
                                        print(f"⚠ Power on write error: {e}")

                                    self.power_off_sent = False
                                    self.force_wake_requested = False

                                    # Invalidate cached pattern and color to force immediate re-transmission!
                                    self.last_hardware_pattern = None
                                    self.last_hardware_speed = None
                                    self.last_sent_rgb = (-999, -999, -999)
                                    self.last_sent_time = 0.0

                            if self.engine.hardware_pattern_idx is not None:
                                if self.engine.hardware_pattern_idx != self.last_hardware_pattern:
                                    print(f"▶ BLE: Activating IC Pattern #{self.engine.hardware_pattern_idx} on strip...")
                                    await client.write_gatt_char(
                                        CHARACTERISTIC_UUID,
                                        LEDProtocol.pattern_frame(self.engine.hardware_pattern_idx),
                                        response=False,
                                    )
                                    self.last_hardware_pattern = self.engine.hardware_pattern_idx
                                    await asyncio.sleep(0.08)  # Allow MCU firmware to load pattern routine from ROM
                                    await client.write_gatt_char(
                                        CHARACTERISTIC_UUID,
                                        LEDProtocol.speed_frame(self.engine.hardware_speed),
                                        response=False,
                                    )
                                    self.last_hardware_speed = self.engine.hardware_speed
                                    self.last_speed_sent_time = t0

                                else:
                                    target_sp = self.engine.hardware_speed
                                    last_sp = self.last_hardware_speed if self.last_hardware_speed is not None else -999
                                    speed_delta = abs(target_sp - last_sp)

                                    if not self.engine.hardware_music_reactive:
                                        # Fixed manual speed mode: send immediately whenever speed differs
                                        if speed_delta >= 1 and (t0 - self.last_speed_sent_time) >= 0.05:
                                            await client.write_gatt_char(
                                                CHARACTERISTIC_UUID,
                                                LEDProtocol.speed_frame(target_sp),
                                                response=False,
                                            )
                                            self.last_hardware_speed = target_sp
                                            self.last_speed_sent_time = t0
                                    else:
                                        # Music reactive mode:
                                        # High burst sprint: ultra-fast low-latency transmission on kick beat (>= 35ms interval)
                                        # Decay into dip: smooth descent into resting valley (>= 50ms interval)
                                        # Valley lock: 100ms interval fallback (ensures strip reaches lowest crawl speed)
                                        is_surge = target_sp > (last_sp + 2)
                                        min_interval = 0.035 if is_surge else 0.050
                                        threshold = 2

                                        should_send = (speed_delta >= threshold and (t0 - self.last_speed_sent_time) >= min_interval) or \
                                                      (speed_delta >= 1 and (t0 - self.last_speed_sent_time) >= 0.10)

                                        if should_send:
                                            await client.write_gatt_char(
                                                CHARACTERISTIC_UUID,
                                                LEDProtocol.speed_frame(target_sp),
                                                response=False,
                                            )
                                            self.last_hardware_speed = target_sp
                                            self.last_speed_sent_time = t0
                            else:
                                if self.last_hardware_pattern is not None:
                                    # Exiting hardware IC mode: send pattern 0 (off) so the strip cancels IC mode
                                    # and yields control back to software whole-strip RGB streaming
                                    print("▶ BLE: Exiting IC pattern mode -> restoring software RGB stream")
                                    await client.write_gatt_char(CHARACTERISTIC_UUID, LEDProtocol.pattern_frame(0), response=False)
                                    await asyncio.sleep(0.06)
                                    self.last_hardware_pattern = None
                                    self.last_sent_rgb = (-999, -999, -999)  # Force immediate color write

                                r, g, b = [int(c) for c in self.engine.output_rgb]
                                dr = abs(r - self.last_sent_rgb[0])
                                dg = abs(g - self.last_sent_rgb[1])
                                db = abs(b - self.last_sent_rgb[2])

                                # Adaptive Delta Thresholding:
                                # Only transmit if color changed by >= 2 in any channel, or keepalive (0.35s).
                                if max(dr, dg, db) >= 2 or (t0 - self.last_sent_time) >= 0.35:
                                    frame = LEDProtocol.color_frame(r, g, b, order=self.engine.color_order)
                                    await client.write_gatt_char(CHARACTERISTIC_UUID, frame, response=False)
                                    self.last_sent_rgb = (r, g, b)
                                    self.last_sent_time = t0

                            consecutive_errors = 0
                        except Exception as write_err:
                            consecutive_errors += 1
                            if consecutive_errors >= 2 or not client.is_connected:
                                print(f"⚠ Communication lost ({write_err}). Reconnecting...")
                                self.is_connected = False
                                break

                        elapsed = time.monotonic() - t0
                        await asyncio.sleep(max(0.002, frame_interval - elapsed))

            except asyncio.CancelledError:
                break
            except Exception:
                self.is_connected = False
                await asyncio.sleep(backoff)
                backoff = min(4.0, backoff * 1.3)
            finally:
                self.is_connected = False
                self.client = None

    async def _get_device(self) -> Optional["BLEDevice"]:
        from bleak import BleakScanner
        from bleak.backends.device import BLEDevice
        # 1. Direct BlueZ DBus lookup on Linux (instantaneous)
        if sys.platform != "win32":
            try:
                from bleak.backends.bluezdbus.manager import get_global_bluez_manager
                manager = await get_global_bluez_manager()
                for path, props in manager._properties.items():
                    if "org.bluez.Device1" in props:
                        p = props["org.bluez.Device1"]
                        if p.get("Address", "").upper() == self.address.upper():
                            name = p.get("Name", "LED Controller")
                            return BLEDevice(address=self.address, name=name, details={"path": path, "props": p})
            except Exception:
                pass

        # 2. Over-the-air BLE advertisement scan discovery fallback (Windows & Linux)
        try:
            device = await BleakScanner.find_device_by_address(self.address, timeout=2.5)
            if device:
                return device
        except Exception:
            pass

        # 3. Scan by filter fallback (matches address or LEDDMX name)
        try:
            def filter_func(d, adv):
                addr_match = bool(d.address and (d.address.upper() == self.address.upper()))
                name_match = bool((d.name and "LEDDMX" in d.name.upper()) or (adv.local_name and "LEDDMX" in adv.local_name.upper()))
                return addr_match or name_match

            device = await BleakScanner.find_device_by_filter(filter_func, timeout=3.0)
            if device:
                return device
        except Exception:
            pass

        return None


# =============================================================================
# Module 5b: WLED ESP32 Real-Time DDP Controller
# =============================================================================
# Windows streams through engine.runtime.LuminaRuntime; this loop only serves non-Windows WLED output.
class WLEDController:
    """
    Sub-millisecond Real-Time UDP DDP (Distributed Display Protocol) Streamer
    for WLED on ESP32. Streams 60 FPS audio-reactive frames with zero lag.
    """
    def __init__(self, engine: MusicEngine, host: str = WLED_HOST, port: int = WLED_PORT, num_leds: int = WLED_NUM_LEDS):
        self.engine = engine
        self.host = host
        self.port = port
        self.num_leds = num_leds
        self.client = None
        self.is_connected = True
        self.power_off_sent = False
        self.force_wake_requested = False
        self.last_hardware_pattern: Optional[int] = None
        self.last_hardware_speed: Optional[int] = None
        self.pattern_phase: float = 0.0
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._seq = 0
        # WLED Native On-Chip Effects state tracking
        self.active_wled_fx: Optional[int] = None
        self.active_wled_sx: Optional[int] = None
        self.active_wled_ix: Optional[int] = None
        self.active_wled_pal: Optional[int] = None

    def request_power_on(self):
        self.engine.power_on = True
        self.force_wake_requested = True
        self.power_off_sent = False
        try:
            req = urllib.request.Request(
                f"http://{self.host}/json/state",
                data=json.dumps({"on": True, "lor": 0, "bri": int(np.clip(self.engine.master_brightness * 255, 10, 255))}).encode(),
                headers={"Content-Type": "application/json"}
            )
            urllib.request.urlopen(req, timeout=0.8)
        except Exception:
            pass

    def request_power_off(self):
        self.power_off_sent = False

    def send_ddp(self, rgb_data: List[int]):
        """Transmits DDP frame over UDP to WLED."""
        self._last_colors = rgb_data
        data_len = len(rgb_data)
        header = bytearray([
            0x41, (self._seq & 0x0F), 0x01, 0x01,
            0x00, 0x00, 0x00, 0x00,
            (data_len >> 8) & 0xFF, data_len & 0xFF
        ])
        self._seq = (self._seq + 1) & 0x0F
        try:
            self.sock.sendto(header + bytes(rgb_data), (self.host, self.port))
            self.is_connected = True
        except Exception:
            self.is_connected = False

    async def run(self):
        fps = 40
        frame_interval = 1.0 / fps
        print(f"✓ WLED ESP32 Controller active: Streaming {fps} FPS DDP to {self.host}:{self.port} ({self.num_leds} LEDs)")

        while True:
            t0 = time.monotonic()
            try:
                if not self.engine.power_on:
                    if not self.power_off_sent:
                        # 300 ms cosine fade-out to black
                        if hasattr(self, "_last_colors") and self._last_colors:
                            for step in range(12):
                                fade = 0.5 * (1.0 + math.cos(math.pi * step / 12.0))
                                faded = [int(np.clip(v * fade, 0, 255)) for v in self._last_colors]
                                self.send_ddp(faded)
                                await asyncio.sleep(0.025)
                        self.send_ddp([0, 0, 0] * self.num_leds)
                        try:
                            req = urllib.request.Request(
                                f"http://{self.host}/json/state",
                                data=json.dumps({"on": False, "transition": 3}).encode(),
                                headers={"Content-Type": "application/json"}
                            )
                            urllib.request.urlopen(req, timeout=1.0)
                        except Exception:
                            pass
                        self.power_off_sent = True
                    await asyncio.sleep(0.05)
                    continue

                if self.power_off_sent or self.force_wake_requested:
                    try:
                        req = urllib.request.Request(
                            f"http://{self.host}/json/state",
                            data=json.dumps({
                                "on": True,
                                "lor": 0,
                                "live": True,
                                "transition": 3,
                                "bri": int(np.clip(self.engine.master_brightness * 255, 10, 255))
                            }).encode(),
                            headers={"Content-Type": "application/json"}
                        )
                        urllib.request.urlopen(req, timeout=1.0)
                    except Exception:
                        pass
                    self.power_off_sent = False
                    self.force_wake_requested = False

                # -------------------------------------------------------------
                # 1. WLED Native On-Chip Effects Mode (ESP32 Hardware Animation)
                # -------------------------------------------------------------
                if self.engine.wled_native_fx is not None:
                    target_fx = self.engine.wled_native_fx
                    target_sx = self.engine.wled_native_speed
                    target_ix = self.engine.wled_native_intensity
                    target_pal = self.engine.wled_native_pal
                    bri = int(np.clip(self.engine.master_brightness * 255, 10, 255))

                    if (self.active_wled_fx != target_fx or 
                        self.active_wled_sx != target_sx or 
                        self.active_wled_ix != target_ix or 
                        self.active_wled_pal != target_pal):
                        try:
                            payload = {
                                "on": True,
                                "live": False,
                                "bri": bri,
                                "seg": [{
                                    "id": 0,
                                    "fx": target_fx,
                                    "sx": target_sx,
                                    "ix": target_ix,
                                    "pal": target_pal
                                }]
                            }
                            req = urllib.request.Request(
                                f"http://{self.host}/json/state",
                                data=json.dumps(payload).encode(),
                                headers={"Content-Type": "application/json"}
                            )
                            urllib.request.urlopen(req, timeout=1.0)
                            self.active_wled_fx = target_fx
                            self.active_wled_sx = target_sx
                            self.active_wled_ix = target_ix
                            self.active_wled_pal = target_pal
                        except Exception:
                            pass

                    # Crucial: Pause UDP DDP transmission while running native WLED on-chip effect
                    # so the ESP32 effect engine renders at full 60 FPS without being overridden.
                    await asyncio.sleep(0.05)
                    continue

                # When exiting WLED native effect mode, signal WLED to resume real-time live DDP
                if self.active_wled_fx is not None:
                    self.active_wled_fx = None
                    try:
                        req = urllib.request.Request(
                            f"http://{self.host}/json/state",
                            data=json.dumps({"lor": 0, "live": True}).encode(),
                            headers={"Content-Type": "application/json"}
                        )
                        urllib.request.urlopen(req, timeout=1.0)
                    except Exception:
                        pass

                # -------------------------------------------------------------
                # 2. 210-IC Factory Patterns Mode (Category-Aware High-Precision DSP)
                # -------------------------------------------------------------
                if self.engine.hardware_pattern_idx is not None:
                    pid = self.engine.hardware_pattern_idx
                    pattern_colors = HARDWARE_PATTERNS_RGB.get(pid, [])
                    if not pattern_colors:
                        pattern_colors = [np.array([255.0, 0.0, 80.0]), np.array([0.0, 200.0, 255.0])]

                    p_info = HARDWARE_PATTERNS_MAP.get(pid, {})
                    category = p_info.get("category", "")
                    name = p_info.get("name", "")
                    direction = p_info.get("direction", "forward")
                    is_backward = (direction == "backward")
                    n_c = len(pattern_colors)

                    # Dynamic speed step with beat envelope acceleration
                    speed_boost = 1.0 + (self.engine.beat_envelope * 1.5 if self.engine.hardware_music_reactive else 0.0)
                    step = (0.012 * (self.engine.hardware_speed / 50.0) * speed_boost) * (-1 if is_backward else 1)
                    self.pattern_phase = (self.pattern_phase + step) % 1.0

                    # Decoupled brightness: rock-solid steady illumination locked to master slider
                    master_bri = self.engine.master_brightness

                    has_bg = (" ON " in name.upper())
                    bg_color = (pattern_colors[0] * master_bri * 0.35) if has_bg else np.array([0.0, 0.0, 0.0])
                    eff_colors = pattern_colors[1:] if (has_bg and len(pattern_colors) > 1) else pattern_colors
                    n_eff = len(eff_colors)

                    colors = []

                    # CATEGORY: Horse Race (Distinct Galloping Dots with True LED OFF Gaps)
                    if category == "Horse Race":
                        runner_len = 5
                        gap_len = 16
                        stride = runner_len + gap_len
                        offset = int(self.pattern_phase * self.num_leds)
                        for i in range(self.num_leds):
                            idx_shifted = (i - offset) if not is_backward else (i + offset)
                            local_pos = idx_shifted % stride
                            runner_idx = (idx_shifted // stride) % n_eff
                            if local_pos < runner_len:
                                c = eff_colors[runner_idx] * master_bri
                                # Crisp white-hot leading head
                                if local_pos == (runner_len - 1 if not is_backward else 0):
                                    c = np.clip(c * 1.25 + 30.0, 0, 255)
                                colors.extend([int(c[0]), int(c[1]), int(c[2])])
                            else:
                                colors.extend([int(bg_color[0]), int(bg_color[1]), int(bg_color[2])])

                    # CATEGORY: Color Runs & Chases (Chasing Segments with Clean Dark Spacing)
                    elif category == "Color Runs & Chases":
                        runner_len = 6
                        gap_len = 12
                        stride = runner_len + gap_len
                        offset = int(self.pattern_phase * self.num_leds)
                        for i in range(self.num_leds):
                            idx_shifted = (i - offset) if not is_backward else (i + offset)
                            local_pos = idx_shifted % stride
                            runner_idx = (idx_shifted // stride) % n_eff
                            if local_pos < runner_len:
                                c = eff_colors[runner_idx] * master_bri
                                colors.extend([int(c[0]), int(c[1]), int(c[2])])
                            else:
                                colors.extend([int(bg_color[0]), int(bg_color[1]), int(bg_color[2])])

                    # CATEGORY: Trailing (Shooting Comets with Exponential Fading Tails)
                    elif category == "Trailing":
                        tail_len = 18
                        num_comets = min(3, max(1, n_eff))
                        spacing = self.num_leds / float(num_comets)
                        head_base = (self.pattern_phase * self.num_leds) if not is_backward else ((1.0 - self.pattern_phase) * self.num_leds)

                        for i in range(self.num_leds):
                            best_c = bg_color.copy()
                            max_val = 0.0
                            for k in range(num_comets):
                                head = (head_base + k * spacing) % self.num_leds
                                dist = (head - i) % self.num_leds if not is_backward else (i - head) % self.num_leds
                                if dist < tail_len:
                                    decay = ((tail_len - dist) / tail_len) ** 2.2
                                    c_cur = eff_colors[k % n_eff] * decay * master_bri
                                    if dist <= 1:
                                        # White-hot comet head
                                        c_cur = np.clip(c_cur * 0.7 + np.array([255.0, 255.0, 255.0]) * master_bri * 0.3, 0, 255)
                                    val = c_cur.sum()
                                    if val > max_val:
                                        max_val = val
                                        best_c = c_cur
                            colors.extend([int(np.clip(best_c[0], 0, 255)), int(np.clip(best_c[1], 0, 255)), int(np.clip(best_c[2], 0, 255))])

                    # CATEGORY: Follow Spot & Flutter (Moving Spotlight with Cosine Edge)
                    elif category == "Follow Spot & Flutter":
                        spot_center = (self.pattern_phase * self.num_leds) if not is_backward else ((1.0 - self.pattern_phase) * self.num_leds)
                        spot_radius = 8.0
                        is_flutter = "FLUTTER" in name.upper()
                        flutter_mod = (0.65 + 0.35 * math.sin(self.pattern_phase * 30.0 * math.pi)) if is_flutter else 1.0

                        for i in range(self.num_leds):
                            d = abs(i - spot_center)
                            d = min(d, self.num_leds - d)
                            if d <= spot_radius:
                                ease = 0.5 * (1.0 + math.cos(math.pi * d / spot_radius))
                                c_idx = int(self.pattern_phase * n_eff) % n_eff
                                c = eff_colors[c_idx] * ease * flutter_mod * master_bri
                                colors.extend([int(np.clip(c[0], 0, 255)), int(np.clip(c[1], 0, 255)), int(np.clip(c[2], 0, 255))])
                            else:
                                colors.extend([int(bg_color[0]), int(bg_color[1]), int(bg_color[2])])

                    # CATEGORY: Curtains & Splits (Theatrical Center Expansion & Retraction)
                    elif category == "Curtains & Splits":
                        half = self.num_leds // 2
                        is_open = "OPEN" in name.upper()
                        curtain_progress = (math.sin(self.pattern_phase * 2.0 * math.pi) * 0.5 + 0.5)
                        span = int(curtain_progress * half)

                        for i in range(self.num_leds):
                            d_center = abs(i - half)
                            is_lit = (d_center <= span) if is_open else (d_center >= (half - span))
                            if is_lit:
                                c_idx = int((d_center / max(1, half)) * n_eff) % n_eff
                                c = eff_colors[c_idx] * master_bri
                                colors.extend([int(np.clip(c[0], 0, 255)), int(np.clip(c[1], 0, 255)), int(np.clip(c[2], 0, 255))])
                            else:
                                colors.extend([int(bg_color[0]), int(bg_color[1]), int(bg_color[2])])

                    # CATEGORY: Swabs (Wipe Fill & Black Void Clear)
                    elif category == "Swabs":
                        swab_phase = (self.pattern_phase * 2.0) % 2.0
                        fill_progress = swab_phase if swab_phase < 1.0 else (2.0 - swab_phase)
                        head = int(fill_progress * self.num_leds)
                        c_idx = int(self.pattern_phase * n_eff) % n_eff

                        for i in range(self.num_leds):
                            is_lit = (i <= head) if not is_backward else (i >= (self.num_leds - head))
                            if is_lit:
                                c = eff_colors[c_idx] * master_bri
                                colors.extend([int(np.clip(c[0], 0, 255)), int(np.clip(c[1], 0, 255)), int(np.clip(c[2], 0, 255))])
                            else:
                                colors.extend([int(bg_color[0]), int(bg_color[1]), int(bg_color[2])])

                    # CATEGORY: Strobe, Hop & Gradual (Position Hop with Dark Void)
                    elif category == "Strobe, Hop & Gradual":
                        hop_block = 8
                        num_slots = max(1, self.num_leds // hop_block)
                        current_slot = int(self.pattern_phase * num_slots) % num_slots
                        slot_start = current_slot * hop_block

                        for i in range(self.num_leds):
                            if slot_start <= i < (slot_start + hop_block):
                                c_idx = current_slot % n_eff
                                c = eff_colors[c_idx] * master_bri
                                colors.extend([int(np.clip(c[0], 0, 255)), int(np.clip(c[1], 0, 255)), int(np.clip(c[2], 0, 255))])
                            else:
                                colors.extend([int(bg_color[0]), int(bg_color[1]), int(bg_color[2])])

                    # DEFAULT: CONTINUOUS FLOW (Dreaming, Multi-Color, Streaming, Flows & Waves)
                    else:
                        for i in range(self.num_leds):
                            pos = (i / self.num_leds * (n_eff / 2.0) + self.pattern_phase) % 1.0
                            val = pos * n_eff
                            idx0 = int(val) % n_eff
                            idx1 = (idx0 + 1) % n_eff
                            frac = val - int(val)
                            ease = 0.5 * (1.0 - math.cos(math.pi * frac))
                            c = eff_colors[idx0] * (1.0 - ease) + eff_colors[idx1] * ease
                            c = c * master_bri
                            colors.extend([int(np.clip(c[0], 0, 255)), int(np.clip(c[1], 0, 255)), int(np.clip(c[2], 0, 255))])

                    self.send_ddp(colors)
                    elapsed = time.monotonic() - t0
                    await asyncio.sleep(max(0.005, frame_interval - elapsed))
                    continue

                # -------------------------------------------------------------
                # 3. Physical Dual-Zone Split Mode:
                # Left Half (LEDs 0 to 73) = Zone 1 (Kick Drum & Sub-Bass Punch)
                # Right Half (LEDs 74 to 147) = Zone 2 (Vocal Formants, Snares & Highs)
                # Center Bridge (16 LEDs) = Smooth organic acoustic cosine crossfade
                # -------------------------------------------------------------
                r1, g1, b1 = [int(np.clip(c, 0, 255)) for c in self.engine.zone1_rgb]
                r2, g2, b2 = [int(np.clip(c, 0, 255)) for c in self.engine.zone2_rgb]

                half = self.num_leds // 2
                blend_width = 16
                blend_start = max(0, half - blend_width // 2)
                blend_end = min(self.num_leds, half + blend_width // 2)

                colors = []
                for i in range(self.num_leds):
                    if i < blend_start:
                        w1 = 1.0
                    elif i >= blend_end:
                        w1 = 0.0
                    else:
                        t = (i - blend_start) / max(1, blend_end - blend_start)
                        w1 = 0.5 * (1.0 + math.cos(math.pi * t))

                    w2 = 1.0 - w1
                    r = int(r1 * w1 + r2 * w2)
                    g = int(g1 * w1 + g2 * w2)
                    b = int(b1 * w1 + b2 * w2)
                    colors.extend([r, g, b])

                self.send_ddp(colors)

            except asyncio.CancelledError:
                break
            except Exception:
                pass

            elapsed = time.monotonic() - t0
            await asyncio.sleep(max(0.005, frame_interval - elapsed))


# =============================================================================
# Module 5: Web Control Station & WebSocket Server (aiohttp)
# =============================================================================
class WebStation:
    _strip_cache = (None, None)     # ((seq, kind), base64): one frame is encoded once
    _slow_cache = None
    def __init__(self, engine: MusicEngine, mpris: MPRISTracker, ble: Any, db: TrackDatabase):
        self.engine = engine
        self.mpris = mpris
        self.ble = ble
        self.db = db
        self.app = web.Application(middlewares=[security_middleware])
        self.websockets = set()
        self.ws_state = {}                # ws -> {"visible": bool, "full": bool, "last": float}
        self._slow_json = None            # last serialized slow part
        self._slow_at = -1e9
        if engine is not None:
            engine.ui_visible = self.any_visible      # the runtime idles the live-view socket when hidden
        self._setup_routes()

    def _setup_routes(self):
        static_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
        self.app.router.add_get("/", self.index_handler)
        self.app.router.add_get("/ws", self.websocket_handler)
        self.app.router.add_get("/api/palettes", self.palettes_handler)
        self.app.router.add_get("/api/patterns", self.patterns_handler)
        self.app.router.add_get("/api/wled-effects", self.wled_effects_handler)
        self.app.router.add_get("/api/album-art", self.album_art_handler)
        self.app.router.add_get("/api/config", self.config_get_handler)
        self.app.router.add_post("/api/config", self.config_post_handler)
        self.app.router.add_static("/static/", static_dir, name="static")
        self.app.on_response_prepare.append(self._no_cache_ui)

    @staticmethod
    async def _no_cache_ui(request, response):
        # The WebView2 profile outlives upgrades: without this it may reuse an old index/app.js/style.css.
        if request.path == "/" or request.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache, must-revalidate"

    async def index_handler(self, request):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "index.html")
        return web.FileResponse(path)

    async def wled_effects_handler(self, request):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "wled_effects.json")
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                return web.json_response(data)
            except Exception:
                pass
        return web.json_response({"effects": [], "palettes": []})

    async def config_get_handler(self, request):
        from engine.config_manager import get_config_manager
        return web.json_response(get_config_manager().get_dict())

    async def config_post_handler(self, request):
        from engine.config_manager import get_config_manager, validate_update
        try:
            data = await request.json()
            if isinstance(data, dict):
                get_config_manager().update(**validate_update(data))
                return web.json_response(get_config_manager().get_dict())
        except ValueError as e:
            return web.json_response({"error": str(e)}, status=400)
        except Exception:
            return web.json_response({"error": "invalid request"}, status=400)
        return web.json_response(get_config_manager().get_dict())

    async def palettes_handler(self, request):
        from engine.palettes import get_palettes_api_dict
        return web.json_response(get_palettes_api_dict())

    async def patterns_handler(self, request):
        return web.json_response(HARDWARE_PATTERNS)

    async def album_art_handler(self, request):
        meta = self.mpris.get_metadata()
        art_url = meta.get("art_url", "")

        # 1. Check in-memory cached image from MPRISTracker
        if self.mpris.cached_art_bytes:
            return web.Response(
                body=self.mpris.cached_art_bytes,
                content_type=self.mpris.cached_art_mime or "image/jpeg",
                headers={
                    "Cache-Control": "no-cache, must-revalidate",
                }
            )

        # 2. Only http(s) art is fetched; file:// URLs from media metadata are never read from disk.
        # 3. Remote URL (e.g. Spotify or Web)
        if art_url.startswith("http://") or art_url.startswith("https://"):
            try:
                import aiohttp
                async with aiohttp.ClientSession() as session:
                    async with session.get(art_url, timeout=aiohttp.ClientTimeout(total=2.5)) as resp:
                        if resp.status == 200:
                            data = await resp.read()
                            mime = resp.headers.get("Content-Type", "image/jpeg").split(";")[0]
                            return web.Response(
                                body=data,
                                content_type=mime,
                                headers={
                                    "Cache-Control": "no-cache, must-revalidate",
                                }
                            )
            except Exception as e:
                print(f"Error fetching remote album art: {e}")

        # 4. Fallback generated SVG
        title = meta.get("title", "No Music Detected")
        artist = meta.get("artist", "LUMINA Music Station")
        accent_hex = self.mpris.album_dominant_hex or "#0e50ff"
        svg_markup = generate_fallback_album_svg(title, artist, accent_hex)
        return web.Response(
            body=svg_markup.encode("utf-8"),
            content_type="image/svg+xml",
            headers={
                "Cache-Control": "no-cache, must-revalidate",
            }
        )

    async def websocket_handler(self, request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        self.websockets.add(ws)
        self.ws_state[ws] = {"visible": True, "full": True, "last": 0.0}

        try:
            async for msg in ws:
                if msg.type == web.WSMsgType.TEXT:
                    data = json.loads(msg.data)
                    action = data.get("action")
                    if action == "visibility":
                        state = self.ws_state.get(ws)
                        if state is not None:
                            state["visible"] = bool(data.get("visible", True))
                            state["last"] = 0.0         # a page coming back gets a frame now
                        continue
                    if action == "set_mode":
                        m = data.get("mode", "kinetic_shockwave")
                        self.engine.set_mode(m)
                        self.engine.power_on = True
                        self.ble.request_power_on()
                        try:
                            from engine.config_manager import get_config_manager
                            get_config_manager().update(mode=m, effect_id=m, effect_name=m, power_on=True)
                        except Exception:
                            pass
                    elif action == "set_wled_effect":
                        fx = int(data.get("fx", 0))
                        name = data.get("name", "")
                        speed = int(data.get("speed", 128))
                        intensity = int(data.get("intensity", 128))
                        palette = int(data.get("palette", 0))
                        self.engine.set_wled_effect(fx, name, speed, intensity, palette)
                        self.engine.power_on = True
                        self.ble.request_power_on()
                        try:
                            from engine.config_manager import get_config_manager
                            get_config_manager().update(mode=f"wled_{fx}", effect_id=str(fx), wled_fx=fx, wled_fx_name=name, power_on=True)
                        except Exception:
                            pass
                    elif action == "set_wled_speed":
                        val = int(np.clip(data.get("value", 128), 0, 255))
                        self.engine.wled_native_speed = val
                    elif action == "set_wled_intensity":
                        val = int(np.clip(data.get("value", 128), 0, 255))
                        self.engine.wled_native_intensity = val
                    elif action == "set_wled_palette":
                        val = int(np.clip(data.get("palette", 0), 0, 71))
                        self.engine.wled_native_pal = val
                    elif action == "set_hardware_pattern":
                        pid = int(data.get("id", 1))
                        music_reactive = data.get("music_reactive", None)
                        manual_speed = data.get("speed", None)
                        self.engine.set_hardware_pattern(pid, music_reactive=music_reactive, manual_speed=manual_speed)
                        self.engine.power_on = True
                        self.ble.request_power_on()
                        try:
                            from engine.config_manager import get_config_manager
                            get_config_manager().update(mode=f"hw_pattern_{pid}", effect_id=str(pid), power_on=True)
                        except Exception:
                            pass
                    elif action == "set_hardware_music_reactive":
                        self.engine.hardware_music_reactive = bool(data.get("enabled", True))
                    elif action == "set_hardware_speed_mode":
                        mode_val = str(data.get("mode", "auto")).lower().strip()
                        if mode_val in ("auto", "beat", "vocal"):
                            self.engine.hardware_speed_mode = mode_val
                            if mode_val == "beat":
                                self.engine.hw_texture_mode = "beat"
                            elif mode_val == "vocal":
                                self.engine.hw_texture_mode = "vocal"
                            print(f"🎵 Hardware speed mode set to: '{self.engine.hardware_speed_mode}' (live texture: '{self.engine.hw_texture_mode}')")
                    elif action == "set_hardware_speed":
                        val = int(np.clip(data.get("speed", 50), 1, 100))
                        self.engine.hardware_manual_speed = val
                        self.engine.hardware_speed = val
                    elif action == "set_color_order":
                        ord_val = data.get("order", "rgb")
                        self.engine.set_color_order(ord_val)
                    elif action == "test_color":
                        c_name = data.get("color", "green")
                        test_map = {
                            "red": [255, 0, 0],
                            "green": [0, 255, 0],
                            "blue": [0, 0, 255],
                            "white": [255, 255, 255],
                        }
                        if c_name in test_map:
                            self.engine.enter_solid(test_map[c_name], transient=True)
                            self.ble.request_power_on()
                            print(f"🧪 Testing Pure Color '{c_name.upper()}': {test_map[c_name]} with order '{self.engine.color_order}'")
                    elif action == "set_palette":
                        p_key = data.get("palette", "tokyo_midnight")
                        tab_name = data.get("tab", "")
                        self.engine.set_palette(p_key)
                        try:
                            from engine.config_manager import get_config_manager
                            cm = get_config_manager()
                            if tab_name:
                                cm.set_in_tab_palette(tab_name, p_key)
                            else:
                                cm.update(active_palette=p_key)
                        except Exception:
                            pass
                    elif action == "set_album_sync":
                        enabled = bool(data.get("enabled", True))
                        self.engine.album_sync_enabled = enabled
                        if enabled:
                            self.engine.set_palette("album")
                    elif action == "set_custom_color":
                        c = data.get("color", [255, 0, 80])
                        self.engine.enter_solid(c)
                        self.ble.request_power_on()
                        try:
                            from engine.config_manager import get_config_manager
                            from engine.palettes import rgb255_to_hex
                            r, g, b = [int(x) for x in c[:3]]
                            get_config_manager().update(solid_rgb=[r, g, b], solid_hex=rgb255_to_hex(r, g, b), mode="solid", power_on=True)
                        except Exception:
                            pass
                    elif action == "set_cct":
                        try:
                            kelvin = float(data.get("kelvin", 2700))
                        except (TypeError, ValueError):
                            kelvin = None
                        if kelvin is not None and np.isfinite(kelvin):
                            from engine.color import kelvin_to_rgb
                            rgb = list(kelvin_to_rgb(kelvin))
                            self.engine.enter_solid(rgb)
                            self.ble.request_power_on()
                            try:
                                from engine.config_manager import get_config_manager
                                from engine.palettes import rgb255_to_hex
                                get_config_manager().update(solid_rgb=rgb, solid_hex=rgb255_to_hex(*rgb), cct_kelvin=int(kelvin), mode="solid", power_on=True)
                            except Exception:
                                pass
                    elif action == "set_brightness":
                        val = float(data.get("value", 100))
                        self.engine.master_brightness = val / 100.0
                        try:
                            from engine.config_manager import get_config_manager
                            get_config_manager().update(master_brightness=int(val))
                        except Exception:
                            pass
                        if self.ble.client and self.ble.is_connected:
                            try:
                                asyncio.create_task(
                                    self.ble.client.write_gatt_char(
                                        CHARACTERISTIC_UUID,
                                        LEDProtocol.brightness_frame(int(val)),
                                        response=False,
                                    )
                                )
                            except Exception:
                                pass
                    elif action == "set_sensitivity":
                        val = float(data.get("value", 1.0))
                        self.engine.sensitivity = val
                        try:
                            from engine.config_manager import get_config_manager
                            get_config_manager().update(sensitivity=val)
                        except Exception:
                            pass
                    elif action == "set_speed":
                        try:
                            speed = float(data.get("value", 1.0))
                        except (TypeError, ValueError):
                            speed = None
                        if speed is not None and np.isfinite(speed):
                            self.engine.speed_multiplier = float(np.clip(speed, 0.5, 2.5))
                            try:
                                from engine.config_manager import get_config_manager
                                get_config_manager().update(speed=self.engine.speed_multiplier)
                            except Exception:
                                pass
                    elif action == "set_smoothness":
                        self.engine.smoothness = float(data.get("value", 1.0))
                    elif action == "set_drop_strobe":
                        self.engine.drop_strobe_enabled = bool(data.get("enabled", True))
                    elif action == "set_idle":
                        self.engine.idle_behavior = data.get("behavior", "off")
                    elif action == "set_power":
                        power_val = bool(data.get("power", True))
                        self.engine.power_on = power_val
                        try:
                            from engine.config_manager import get_config_manager
                            get_config_manager().update(power_on=power_val)
                        except Exception:
                            pass
                        if power_val:
                            self.ble.request_power_on()
                            print("⚡ Master power turned ON via Web UI -> wake & restore sequence transmitted!")
                        else:
                            self.ble.request_power_off()
                            print("⚡ Master power turned OFF via Web UI.")
                    elif action == "set_wled_host":
                        set_host = getattr(self.ble, "set_host", None)
                        if set_host is not None:
                            set_host(data.get("host"))
                    elif action == "reconnect_wled":
                        reconnect = getattr(self.ble, "reconnect", None)
                        if reconnect is not None:
                            reconnect()
                    elif action == "wake_strip":
                        self.engine.power_on = True
                        self.ble.request_power_on()
                        print("⚡ Manual strip wake triggered via Web UI -> wake sequence sent!")
                    elif action in ("save_track_preset", "teach_song_vibe"):
                        meta = self.mpris.get_metadata()
                        title, artist = meta.get("title"), meta.get("artist")
                        if title and title != "No music detected":
                            vibe_id = data.get("vibe_id") or self.engine.vibe_curator.current_vibe_id
                            hw_pat = data.get("hw_pattern") or self.engine.hardware_pattern_idx or self.engine.vibe_curator.current_hw_pattern
                            effective_mode = self.engine.get_effective_mode()
                            self.db.set_profile(
                                title=title,
                                artist=artist,
                                mode=effective_mode,
                                palette=self.engine.palette_key,
                                sensitivity=self.engine.sensitivity,
                                speed=self.engine.speed_multiplier,
                                vibe=vibe_id,
                                hw_pattern=hw_pat,
                            )
                            self.engine.vibe_curator.is_trained_profile = True
                            self.engine.vibe_curator.current_confidence = 100
                            pat_name = self.engine.hardware_pattern_name or f"Pattern #{hw_pat}"
                            self.engine.vibe_curator.current_rationale = f"Trained Model Memory: Stored 210 App Effect #{hw_pat} ({pat_name}) for '{title}'."
                            await ws.send_json({"type": "preset_saved", "title": title, "artist": artist, "vibe": vibe_id, "hw_pattern": hw_pat})
                            print(f"🧠 Model Trained: Saved 210 App Effect #{hw_pat} ({pat_name}) for '{artist} - {title}'")
        finally:
            self.websockets.discard(ws)
            self.ws_state.pop(ws, None)
        return ws

    def any_visible(self) -> bool:
        return any(st["visible"] for st in self.ws_state.values())

    def _strip_state(self):
        """(base64 RGB or None, kind, seq, age_ms). kind 'duty' is the frame sent over DDP;
        'wled' is the strip's own live view (approximate)."""
        state = getattr(self.engine, "strip_state", None)
        if state:
            frame, kind, seq, age = state()
        else:
            pair = getattr(self.engine, "strip_frame_and_kind", None)
            if pair:
                frame, kind = pair()
            else:
                source = self.engine.strip_source
                frame, kind = (source() if source else None), "duty"
            seq = age = None
        if not frame:
            return None, kind, seq, None
        cached_seq, cached = self._strip_cache
        if seq is None or (seq, kind) != cached_seq:
            cached = base64.b64encode(frame).decode("ascii")
            self._strip_cache = ((seq, kind), cached)
        return cached, kind, seq, (None if age is None else int(age * 1000))

    def _strip_and_kind(self):
        strip, kind = self._strip_state()[:2]
        return strip, kind

    def telemetry(self) -> dict:
        """The full JSON-able snapshot: the fast part plus the slow part."""
        return {**self._hot(), **self._slow()}

    def _slow(self) -> dict:
        """Fields that change rarely: sent when they change, not every frame."""
        return {
            "album_palette": {
                "name": PALETTES["album"]["name"],
                "colors": {
                    k: [int(x) for x in PALETTES["album"][k]]
                    for k in ("dark", "body", "beat", "peak", "drop", "zone2_beat", "zone2_peak")
                },
                "swatches": self.mpris.album_swatches,
                "dominant_hex": self.mpris.album_dominant_hex,
            },
            "now_playing": self.mpris.get_metadata(),
            "vibe_info": self._vibe_info(),
        }

    def _vibe_info(self) -> dict:
        vc = self.engine.vibe_curator
        return {
            "active": bool(self.engine.mode in ("vibe_match", "vibe_curator", "song_vibe", "ai_vibe")),
            "vibe_id": vc.current_vibe_id,
            "vibe_name": vc.current_vibe_name,
            "vibe_icon": vc.current_vibe_icon,
            "confidence": int(vc.current_confidence),
            "curated_mode": vc.current_curated_mode,
            "curated_palette": vc.current_curated_palette_key,
            "curated_hw_pattern": vc.current_hw_pattern,
            "curated_pattern_name": vc.current_hw_pattern_name,
            "curated_pattern_category": vc.current_hw_pattern_category,
            "rationale": vc.current_rationale,
            "is_trained": bool(vc.is_trained_profile),
        }

    def _hot(self) -> dict:
        r, g, b = [int(c) for c in self.engine.output_rgb]
        z1_r, z1_g, z1_b = [int(c) for c in self.engine.zone1_rgb]
        z2_r, z2_g, z2_b = [int(c) for c in self.engine.zone2_rgb]
        effective_mode = self.engine.get_effective_mode()
        is_dual = effective_mode in ("dual_split", "dual_zone_split", "split_beat", "dual_split_beat",
                                     "dual_pingpong", "dual_zone_pingpong", "dual_bounce", "pingpong_beat", "dual_ping_pong")
        dual_type = "split" if "split" in effective_mode else ("pingpong" if ("pingpong" in effective_mode or "bounce" in effective_mode) else None)
        strip, strip_kind, strip_seq, strip_age_ms = self._strip_state()
        return {
            "rgb": [r, g, b],
            "dual_mode": is_dual,
            "dual_type": dual_type,
            "z1_rgb": [z1_r, z1_g, z1_b],
            "z2_rgb": [z2_r, z2_g, z2_b],
            "z1_level": round(float(self.engine.zone1_envelope), 3),
            "z2_level": round(float(self.engine.zone2_envelope), 3),
            "active_zone": int(self.engine.pingpong_active_zone),
            "spectrum": self.engine.spectrum_bins,
            "rms": float(self.engine.current_rms),
            "is_playing": self.engine.is_playing,
            "beat": bool(self.engine.beat_envelope > 0.40),
            "vocal": bool(self.engine.is_vocal_active),
            "vocal_pitch": float(self.engine.vocal_pitch_ratio),
            "tension": float(self.engine.tension_level),
            "is_drop": bool(self.engine.is_drop),
            "mode": self.engine.mode,
            "custom_color": [int(c) for c in self.engine.custom_color],
            "effective_mode": effective_mode,
            "palette": self.engine.palette_key,
            "brightness": int(self.engine.master_brightness * 100),
            "sensitivity": round(self.engine.sensitivity, 2),
            "speed": round(self.engine.speed_multiplier, 2),
            "smoothness": round(self.engine.smoothness, 2),
            "connected": self.ble.is_connected,
            "output_mode": OUTPUT_MODE,
            "target_host": getattr(self.ble, "host", WLED_HOST) if OUTPUT_MODE == "wled" else STRIP_MAC,
            "num_leds": WLED_NUM_LEDS,
            "strip": strip,
            "strip_kind": strip_kind,
            "strip_seq": strip_seq,
            "strip_age_ms": strip_age_ms,
            "power": self.engine.power_on,
            "album_sync": self.engine.album_sync_enabled,
            # Module 2 & 6 Telemetry
            "valence": round(float(self.engine.mer.valence), 3),
            "arousal": round(float(self.engine.mer.arousal), 3),
            "affect_quadrant": self.engine.mer.affect_quadrant,
            "affect_magnitude": round(float(self.engine.mer.affect_magnitude), 3),
            "anti_strobe_active": self.engine.safety.anti_strobe_active,
            "circadian_active": self.engine.safety.circadian_active,
            "melanopic_attenuation": round(float(self.engine.safety.melanopic_attenuation), 2),
            "color_order": self.engine.color_order,
            "wave_phase": round(float(self.engine.wave_phase), 4),
            "wave_speed": round(float(self.engine.wave_speed), 4),
            # WLED Native 220 Effects Telemetry
            "wled_native_fx": self.engine.wled_native_fx,
            "wled_native_fx_name": self.engine.wled_native_fx_name,
            "wled_native_speed": self.engine.wled_native_speed,
            "wled_native_intensity": self.engine.wled_native_intensity,
            "wled_native_pal": self.engine.wled_native_pal,
            # Hardware 210 patterns telemetry
            "hardware_pattern_idx": self.engine.hardware_pattern_idx,
            "hardware_pattern_name": self.engine.hardware_pattern_name,
            "hardware_music_reactive": self.engine.hardware_music_reactive,
            "hardware_speed_mode": self.engine.hardware_speed_mode,
            "hw_texture_mode": self.engine.hw_texture_mode,
            "hw_ramp_phase": self.engine.hw_ramp_phase,
            "texture_balance": round(float(self.engine.texture_balance), 2),
            "hardware_speed": self.engine.hardware_speed,
            "hardware_manual_speed": self.engine.hardware_manual_speed,
        }

    async def _send(self, ws, payload: str) -> None:
        """One bounded send: a client that cannot keep up is dropped, never waited for."""
        try:
            await asyncio.wait_for(ws.send_str(payload), SEND_TIMEOUT_S)
        except Exception:
            self.websockets.discard(ws)
            self.ws_state.pop(ws, None)
            try:
                ws.force_close()
            except Exception:
                pass

    async def broadcast_once(self, now: float) -> float:
        """Send one telemetry round; returns the seconds of work it took.

        Visible clients get the fast part every round, hidden ones once a second. The slow
        part is rebuilt twice a second and goes out only when it changed or a client is new.
        """
        t0 = time.monotonic()
        due = [ws for ws in list(self.websockets)
               if (st := self.ws_state.get(ws)) is not None
               and (st["visible"] or now - st["last"] >= HIDDEN_INTERVAL_S)]
        if not due:
            return 0.0
        if now - self._slow_at >= SLOW_REFRESH_S:
            self._slow_at = now
            slow = self._slow()
            slow_json = json.dumps(slow)
            if slow_json != self._slow_json:
                self._slow_json = slow_json
                self._slow_cache = slow
                for st in self.ws_state.values():
                    st["full"] = True
        hot = self._hot()
        lean = full = None
        sends = []
        for ws in due:
            st = self.ws_state[ws]
            st["last"] = now
            if st["full"] and self._slow_cache is not None:
                st["full"] = False
                full = full or json.dumps({**hot, **self._slow_cache})
                sends.append(self._send(ws, full))
            else:
                lean = lean or json.dumps(hot)
                sends.append(self._send(ws, lean))
        await asyncio.gather(*sends)
        return time.monotonic() - t0

    async def broadcast_loop(self):
        """Streams telemetry at up to FPS Hz, backing off when a round is slow."""
        base = 1.0 / FPS
        interval = base
        while True:
            work = 0.0
            if self.websockets:
                start = time.monotonic()
                work = await self.broadcast_once(start)
            interval = next_telemetry_interval(interval, work, base)
            await asyncio.sleep(interval)


def next_telemetry_interval(current: float, work: float, base: float) -> float:
    """Slow down (to 10 Hz at most) while a round uses over half its period, speed back up after."""
    if work > current * 0.5:
        return min(current * 1.5, MIN_TELEMETRY_HZ_INTERVAL_S)
    return max(base, current * 0.9)


# =============================================================================
# Main Program Lifecycle
# =============================================================================
async def main():
    print("===========================================================================")
    print("🚀  LAUNCHING LUMINA // INTELLIGENT AFFECTIVE LED VISUALIZER SUITE")
    print("===========================================================================")

    if sys.platform == "win32" and OUTPUT_MODE == "wled":
        from engine.runtime import LuminaRuntime
        from engine.settings import Settings
        from engine.winapi import LUMINA_MUTEX, acquire_single_instance

        # Two streams would fight over the strip, so share the tray app's mutex.
        if not acquire_single_instance(LUMINA_MUTEX):
            print("⚠️ LUMINA is already running (see the tray icon). Exit it first to run from here.")
            return

        # Passing this module keeps `python app.py` from importing itself a second time.
        runtime = LuminaRuntime(Settings.load(), app_module=sys.modules[__name__])
        try:
            runtime.start()
            if runtime.web_ok:
                print("✓ Web Station live at: http://localhost:8080")
            else:
                print("⚠️ Web Station unavailable (port 8080 busy); the lights keep running.")
            print("✓ Windows WASAPI loopback and 40 FPS DDP stream to WLED active")
            from engine.window import DesktopWindowManager, is_webview_available
            if runtime.web_ok and is_webview_available():
                # The runtime streams on its own threads; pywebview needs this (main) thread.
                window = DesktopWindowManager()
                window.create_window(f"http://localhost:{runtime.web_port}")
                print("✓ Native LUMINA window open (close it to exit)")
                window.start_loop()      # blocks until the window is closed
                return
            if runtime.web_ok:
                print("⚠️ pywebview unavailable (pip install pywebview): running headless.")
            while True:
                await asyncio.sleep(3600)
        finally:
            runtime.shutdown()

    db = TrackDatabase()
    engine = MusicEngine(db)

    def on_cover_sync(new_palette):
        if engine.album_sync_enabled or engine.palette_key == "album":
            engine.palette = new_palette
            engine.palette_key = "album"

    mpris = MPRISTracker(db, on_cover_extracted=on_cover_sync)

    if OUTPUT_MODE == "wled":
        led_ctrl = WLEDController(engine, host=WLED_HOST, port=WLED_PORT, num_leds=WLED_NUM_LEDS)
    else:
        led_ctrl = BLEController(engine, address=STRIP_MAC)

    station = WebStation(engine, mpris, led_ctrl, db)

    # Launch Zero-Mic PulseAudio capture thread
    audio_capture = PulseAudioMonitorCapture(engine)
    audio_capture.start()
    if sys.platform == "win32":
        print("✓ Windows WASAPI loopback audio active (Zero microphone interference)")
    else:
        print("✓ PulseAudio output monitor active (Zero microphone interference)")

    # Launch Web Server on port 8080
    runner = web.AppRunner(station.app)
    await runner.setup()
    site = web.TCPSite(runner, bind_host(), 8080)
    await site.start()
    print("✓ Web Station live at: http://localhost:8080")
    print("✓ Affective Computing & WCAG Anti-Strobe Safety active")

    # MPRIS track change monitor task
    async def track_monitor_task():
        last_id = ""
        while True:
            meta = mpris.get_metadata()
            curr_id = f"{meta.get('artist')} - {meta.get('title')}"
            if curr_id != last_id and meta.get("title") != "No music detected":
                engine.on_track_change(meta.get("title", ""), meta.get("artist", ""), meta.get("album", ""), meta.get("profile"))
                last_id = curr_id
            await asyncio.sleep(1.0)

    # Run background async tasks
    await asyncio.gather(
        led_ctrl.run(),
        station.broadcast_loop(),
        track_monitor_task(),
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        print("\n👋 LUMINA Visualizer shut down cleanly.")
