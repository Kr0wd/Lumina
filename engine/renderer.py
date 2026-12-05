"""Chooses what to draw each frame, crossfades between choices and paces the 40 FPS stream.

Path priority per tick: a WLED native effect (nothing to send), then a hardware pattern,
then a software effect (or ZoneBridge for modes without one). Output of `Renderer.tick`
is the finished uint8 (NUM_LEDS, 3) frame. Master brightness is never applied here.
"""
from __future__ import annotations

import dataclasses
import logging
import math
import re
import threading
import time
from collections import deque

import numpy as np

from engine.color import GradientPalette
from engine.config import FPS, GAMMA, NUM_LEDS
from engine.dsp import AudioFeatures, DspEngine
from engine.effects import EFFECTS, Effect, FlowingRiver, Scene
from engine import fx_audio, fx_motion  # noqa: F401  (registers Custom Effects into EFFECTS)
from engine.fx_ambient import CUSTOM_EFFECTS as _AMBIENT_FX
from engine.palettes import CINEMA_PALETTES
from engine.motion import ease_in_out_cubic
from engine.patterns import PatternRenderer
from engine.pipeline import FrameFinisher

log = logging.getLogger(__name__)

MODE_PRESETS: dict[str, list[str]] = {
    "beat": ["beat_comets", "horse_race", "acoustic_fountain"],
    "affective": ["vibe_match"],
    "rivers": ["emerald_wave", "flowing_river", "flowing_river:ocean", "flowing_river:lava"],
}

NATIVE_PRESETS: list[tuple[int, str]] = [
    (9, "Rainbow"), (63, "Pride 2015"), (67, "Colorwaves"), (38, "Aurora"),
    (66, "Fire 2012"), (76, "Meteor"), (79, "Ripple"), (80, "Twinklefox"),
    (75, "Lake"), (70, "Noise 1"),
]

LEGACY_MODE_MAP: dict[str, str] = {
    "beat": "beat_comets",
}

ZONE_BRIDGE = "zone_bridge"

# The 40 panel mode ids (spec section 4). Each gets its own effect class in EFFECTS.
MODE_EFFECTS: frozenset[str] = frozenset({
    "liquid_flow", "ocean_swell", "aurora_river", "lava_flow", "cyber_stream", "prism_river",
    "vocal_stream", "hardware_river", "hardware_meteor", "ambient_silk", "ambient_nebula",
    "ambient_waterfall",
    "vibe_match", "emerald_wave", "beat_comets", "horse_race", "acoustic_fountain",
    "dual_split", "dual_pingpong", "pulse", "vocal", "flow", "earthquake", "drop_storm",
    "spectrum", "strobe", "heartbeat", "lofi", "chase", "autopilot",
    "solid", "candle", "breathe", "sunset", "aurora", "rainbow_drift", "ocean", "cyberpunk",
    "party_rainbow", "meteor_rain",
})

# Colours of the legacy `ocean` and `lava_flow` shaders (app.py _render_mode), as ramps.
OCEAN_PALETTE = GradientPalette(
    [(0.0, (0, 10, 45)), (0.4, (0, 60, 190)), (0.7, (0, 220, 255)), (1.0, (220, 250, 255))],
    cyclic=False)
LAVA_PALETTE = GradientPalette(
    [(0.0, (40, 5, 0)), (0.6, (210, 15, 0)), (1.0, (255, 190, 20))], cyclic=False)

_HW_PATTERN = re.compile(r"^hw_pattern_(\d+)$")
_CROSSFADE_S = 0.4
_STALE_S = 0.3
_SILENCE_BLOCK = 1024
# Legacy modes that app.py renders even with nothing playing (its ambient_modes list and the
# aliases that share their shader). They stay lit on a calm floor instead of fading out.
AMBIENT_MODES = frozenset({
    "liquid_flow", "solid", "candle", "breathe", "sunset", "aurora", "rainbow_drift", "ocean", "cyberpunk",
    "party_rainbow", "meteor_rain", "ambient_silk", "ambient_nebula", "ambient_waterfall",
    "ocean_swell", "aurora_river",
}) | frozenset(fx_motion.EFFECTS) | frozenset(_AMBIENT_FX)   # motion and ambient never go dark

# Normalised LED index, pos = i / (NUM_LEDS - 1): sampling a palette here spans its full gradient.
LED_POS = np.arange(NUM_LEDS, dtype=np.float64) / (NUM_LEDS - 1)
_AMBIENT_ENERGY = 0.3
_GATE_ATTACK_TAU = 0.10
_GATE_RELEASE_TAU = 0.35
_GATE_FLOOR = 1.0 / 255.0
_IDLE_PERIOD_S = 5.0


_EFFECT_KEYS = set(EFFECTS) | {"flowing_river:ocean", "flowing_river:lava"}

_ROLE_KEYS = ("dark", "body", "beat", "peak")
_DEFAULT_ROLES = {"dark": (10, 0, 20), "body": (120, 0, 160), "beat": (255, 0, 120),
                  "peak": (255, 220, 255)}


def _legacy_roles(raw) -> dict[str, np.ndarray]:
    """The four roles from_legacy reads, with fallbacks so a missing key never crashes a tick.

    Accepts flat role dicts and cinema `to_dict()` output (roles nested under "colors").
    A missing role falls back to "primary", then "body", then a built-in default.
    """
    if not isinstance(raw, dict):
        raw = {}
    nested = raw.get("colors")
    if isinstance(nested, dict):
        raw = {**nested, **raw}
    out = {}
    for k in _ROLE_KEYS:
        v = raw.get(k, raw.get("primary", raw.get("body", _DEFAULT_ROLES[k])))
        rgb = np.asarray(v, dtype=np.float64).ravel()[:3]
        if rgb.size < 3 or not np.all(np.isfinite(rgb)):
            rgb = np.asarray(_DEFAULT_ROLES[k], dtype=np.float64)
        out[k] = rgb
    return out


def _loop_gradient(hex_stops) -> GradientPalette:
    """Every stop of a palette, evenly spaced, closing back to the first one at pos 1.

    palettes.CinemaPalette.gradient puts its last stop at 1.0, so wrapping effects show a hard
    seam there; this ramp is seamless, and pos = i / (NUM_LEDS - 1) still crosses every stop.
    """
    n = len(hex_stops)
    stops = [(i / n, tuple(int(h.lstrip("#")[k:k + 2], 16) for k in (0, 2, 4)))
             for i, h in enumerate(hex_stops)]
    return GradientPalette(stops, cyclic=True)


def resolve_preset(mode: str) -> str:
    """Effect key for a UI mode name: preset head, legacy alias, or ZoneBridge."""
    mode = str(mode).lower().strip()
    if mode in EFFECTS:
        return mode
    if mode in MODE_PRESETS:
        return MODE_PRESETS[mode][0]
    if mode in LEGACY_MODE_MAP:
        return LEGACY_MODE_MAP[mode]
    if mode in _EFFECT_KEYS:
        return mode
    return ZONE_BRIDGE


# 16-LED cosine bridge (LEDs 66-81) exactly as the legacy dual-zone loop in app.py draws it.
# effects._BRIDGE_W is the fountain's own 15-LED crossfade with a different reference, so it
# is deliberately not shared: reusing it would shift this bridge by one LED.
_HALF = NUM_LEDS // 2
_BRIDGE_START = _HALF - 8
_BRIDGE_END = _HALF + 8
_idx = np.arange(NUM_LEDS, dtype=np.float64)
_BRIDGE_T = np.clip((_idx - _BRIDGE_START) / (_BRIDGE_END - _BRIDGE_START), 0.0, 1.0)
_BRIDGE_W1 = np.where(_idx >= _BRIDGE_END, 0.0, 0.5 * (1.0 + np.cos(math.pi * _BRIDGE_T)))
_BRIDGE_W1 = _BRIDGE_W1.astype(np.float64)[:, None]


class ZoneBridge(Effect):
    """Zone 1 on the bass half and zone 2 on the treble half with a cosine bridge.

    Zone colours are already gamma-corrected 0-255 duty values, so the frame is `encoded`.
    """

    name = "zone_bridge"
    encoded = True

    def __init__(self, engine_view):
        self._view = engine_view

    def render(self, scene: Scene) -> np.ndarray:
        z1 = np.asarray(self._view.zone1_rgb, dtype=np.float64).reshape(1, 3)
        z2 = np.asarray(self._view.zone2_rgb, dtype=np.float64).reshape(1, 3)
        out = (z1 * _BRIDGE_W1 + z2 * (1.0 - _BRIDGE_W1)) / 255.0
        return np.clip(out, 0.0, 1.0).astype(np.float32)


class Renderer:
    def __init__(self, engine_view, dsp: DspEngine, patterns: PatternRenderer,
                 finisher: FrameFinisher):
        self.view = engine_view
        self.dsp = dsp
        self.patterns = patterns
        self.finisher = finisher

        self._effects: dict[str, Effect] = {}
        self._t = 0.0
        self._features: AudioFeatures = dsp.latest
        self._seen = dsp.latest
        self._since_block = 0.0

        self._palette: GradientPalette | None = None
        self._palette_sig = None

        self._gate = 0.0          # idle until sound arrives, so a start in silence never flashes
        self._key = None
        self._last_out: np.ndarray | None = None
        self._snap: np.ndarray | None = None
        self._fade_t = 0.0
        self._fade_id = None      # what the crossfade last saw: the mode and its palette
        self._reset_pending = False
        self.last_scene: Scene | None = None

    def reset_transition(self) -> None:
        """Forget the last frame, on wake: it is from before the strip went off.

        Any thread may ask; the render thread does it on its next tick.
        """
        self._reset_pending = True

    # -- helpers --------------------------------------------------------------
    def _effect(self, key: str) -> Effect:
        e = self._effects.get(key)
        if e is None:
            if key == ZONE_BRIDGE:
                e = ZoneBridge(self.view)
            elif key == "flowing_river:ocean":
                e = FlowingRiver(palette_override=OCEAN_PALETTE)
            elif key == "flowing_river:lava":
                e = FlowingRiver(palette_override=LAVA_PALETTE)
            else:
                e = EFFECTS[key]()
            self._effects[key] = e
        return e

    def _solid_rgb(self) -> tuple[float, float, float]:
        c = getattr(self.view, "custom_color", None)
        if c is None:
            return (1.0, 0.0, 0.3)
        r, g, b = (float(v) / 255.0 for v in np.asarray(c, dtype=np.float64).reshape(3))
        return (r, g, b)

    def _current_palette(self) -> GradientPalette:
        # A cinema palette is used as its own multi-stop gradient, not rebuilt from 4 roles.
        key = getattr(self.view, "palette_key", None)
        cinema = CINEMA_PALETTES.get(key) if isinstance(key, str) else None
        if cinema is not None:
            sig = ("cinema", key)
            if sig != self._palette_sig or self._palette is None:
                self._palette = _loop_gradient(cinema.hex_stops)
                self._palette_sig = sig
            return self._palette
        try:
            roles = _legacy_roles(self.view.palette)
        except Exception:
            log.exception("Unusable palette %r; keeping the last one", self.view.palette_key)
            if self._palette is None:
                self._palette = GradientPalette.from_legacy(_DEFAULT_ROLES)
            return self._palette
        sig = (self.view.palette_key, tuple(roles[k].tobytes() for k in _ROLE_KEYS))
        if sig != self._palette_sig or self._palette is None:
            self._palette = GradientPalette.from_legacy(roles)
            self._palette_sig = sig
        return self._palette

    def _update_features(self, dt: float) -> AudioFeatures:
        dsp = self.dsp
        dsp.sensitivity = self.view.sensitivity
        latest = dsp.latest
        if latest is not self._seen:
            self._seen = latest
            self._since_block = 0.0
        else:
            self._since_block += dt
            if self._since_block > _STALE_S:
                # Capture stalled or paused: feed silence so levels decay instead of freezing.
                blocks = min(8, max(1, round(dt * dsp.sample_rate / _SILENCE_BLOCK)))
                fed = dsp.feed_silence(blocks, _SILENCE_BLOCK, if_latest=self._seen)
                if fed is not None:
                    self._seen = fed
                elif dsp.latest is not self._seen:      # a real block won the race
                    self._seen = dsp.latest
                    self._since_block = 0.0
        self._features = dsp.latest
        return self._features

    @property
    def stale(self) -> bool:
        return self._since_block > _STALE_S

    def _idle_frame(self, palette: GradientPalette) -> np.ndarray:
        if self.view.idle_behavior == "off":
            return np.zeros((NUM_LEDS, 3), dtype=np.float32)
        # Per-LED gradient, each colour scaled to full value so dark stops still glow.
        c = palette.sample(LED_POS).astype(np.float64)
        c /= np.maximum(c.max(axis=1, keepdims=True), 1e-6)
        level = 0.26 + 0.08 * math.sin(2.0 * math.pi * self._t / _IDLE_PERIOD_S)
        return (c * level).astype(np.float32)

    # -- tick -----------------------------------------------------------------
    @property
    def reverse_direction(self) -> bool:
        """Flip strip orientation (persisted in config.json, read live each frame)."""
        try:
            from engine.config_manager import get_config_manager
            return bool(get_config_manager().config.reverse_direction)
        except Exception:
            return False

    def tick(self, dt: float) -> np.ndarray | None:
        view = self.view
        self._t += dt
        if self._reset_pending:
            self._reset_pending = False
            self._last_out = None
            self._snap = None
        if view.wled_native_fx is not None:
            self._key = None
            self._fade_id = None
            self._last_out = None
            self._snap = None
            return None

        features = self._update_features(dt)
        palette = self._current_palette()
        mode = view.get_effective_mode()
        m = _HW_PATTERN.match(mode)
        pid = int(m.group(1)) if m else view.hardware_pattern_idx

        encoded = False
        if pid is not None:
            key = ("pattern", int(pid))
            # Brightness stays steady; music couples to motion via hardware_speed.
            frame = self.patterns.render(int(pid), dt, int(view.hardware_speed), 1.0)
        else:
            ekey = resolve_preset(mode)
            key = ("effect", ekey)
            effect = self._effect(ekey)
            if key != self._key:
                effect.on_activate()
            encoded = effect.encoded
            ambient = mode in AMBIENT_MODES
            if ambient and features.energy < _AMBIENT_ENERGY:
                features = dataclasses.replace(features, energy=_AMBIENT_ENERGY)
            scene = Scene(dt=dt, t=self._t, features=features, palette=palette,
                          valence=float(view.mer.valence), arousal=float(view.mer.arousal),
                          speed=float(view.speed_multiplier), solid_rgb=self._solid_rgb())
            self.last_scene = scene
            frame = effect.render(scene)
            if encoded:
                if mode != "solid":      # solid and test colours are static by design
                    frame = self._gated(frame, 0.0 if self.stale else 1.0, dt, palette, True)
            elif mode != "solid":        # solid and test colours are static by design
                target = 1.0 if ambient or not features.is_silent else 0.0
                frame = self._gated(frame, target, dt, palette, False)

        out = self.finisher.finish(frame, dt, encoded=encoded)
        return self._crossfade(key, out, dt)

    def _gated(self, frame: np.ndarray, target: float, dt: float,
               palette: GradientPalette, encoded: bool) -> np.ndarray:
        """Fade toward the idle look (black or a dim breathe) when target is 0."""
        tau = _GATE_ATTACK_TAU if target > self._gate else _GATE_RELEASE_TAU
        self._gate += (target - self._gate) * (1.0 - math.exp(-dt / tau))
        if self._gate < _GATE_FLOOR and target == 0.0:
            self._gate = 0.0
        elif self._gate > 1.0 - _GATE_FLOOR and target == 1.0:
            self._gate = 1.0
        if self._gate >= 1.0:
            return frame
        idle = self._idle_frame(palette)
        if encoded:
            idle = idle ** np.float32(GAMMA)     # encoded frames hold duty, not perceptual
        if self._gate <= 0.0:
            return idle
        g = np.float32(self._gate)
        return frame * g + idle * (1.0 - g)

    def _crossfade(self, key, out: np.ndarray, dt: float) -> np.ndarray:
        # Patterns carry their own colours, so a palette change is no change to them.
        fade_id = (key, None if key[0] == "pattern" else self._palette_sig)
        if fade_id != self._fade_id:
            if self._fade_id is not None and self._last_out is not None:
                self._snap = self._last_out.copy()
                self._fade_t = 0.0
            self._fade_id = fade_id
        self._key = key
        if self._snap is not None:
            self._fade_t += dt
            p = self._fade_t / _CROSSFADE_S
            if p >= 1.0:
                self._snap = None
            else:
                e = ease_in_out_cubic(p)
                blend = out.astype(np.float32) * np.float32(e) + self._snap.astype(np.float32) * np.float32(1.0 - e)
                out = np.rint(blend).astype(np.uint8)
        self._last_out = out
        return out


STALE_S = 0.5      # a published frame older than this is never shown as current


class StreamLoop:
    """Calls renderer.tick at 40 FPS against absolute deadlines and sends each frame."""

    def __init__(self, renderer, sender, clock=time.perf_counter):
        self._renderer = renderer
        self._sender = sender
        self._clock = clock
        self._interval = 1.0 / FPS
        self._stop = threading.Event()
        self._run = threading.Event()
        self._run.set()
        self._thread: threading.Thread | None = None
        self._late = 0
        self._sent_at: deque[float] = deque(maxlen=FPS + 1)
        self._tick_ms: deque[float] = deque(maxlen=400)
        self._logged: set[str] = set()
        self._pub: tuple | None = None      # (rgb bytes, seq, clock time): one atomic reference
        self._seq = 0

    @property
    def paused(self) -> bool:
        return not self._run.is_set()

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="lumina-stream", daemon=True)
        self._thread.start()

    def pause(self) -> None:
        self._run.clear()

    def resume(self) -> None:
        self._run.set()

    def stop(self) -> None:
        self._stop.set()
        self._run.set()
        t = self._thread
        if t is not None and t is not threading.current_thread():
            t.join(2.0)
        self._thread = None

    def latest_info(self):
        """(rgb bytes, sequence, age in seconds) of the frame last sent, or None when nothing is
        streaming or the loop has stalled past STALE_S."""
        pub = self._pub
        if pub is None or not self._run.is_set():
            return None
        age = self._clock() - pub[2]
        return None if age > STALE_S else (pub[0], pub[1], age)

    def latest_frame(self) -> bytes | None:
        """RGB bytes of the frame last sent, or None when nothing is streaming."""
        info = self.latest_info()
        return None if info is None else info[0]

    def stats(self) -> dict:
        sent = list(self._sent_at)
        fps = (len(sent) - 1) / (sent[-1] - sent[0]) if len(sent) >= 2 and sent[-1] > sent[0] else 0.0
        ms = sorted(self._tick_ms)
        p99 = ms[min(len(ms) - 1, int(math.ceil(0.99 * len(ms))) - 1)] if ms else 0.0
        return {"fps": fps, "p99_ms": p99, "late_frames": self._late}

    def _log_once(self, exc: Exception) -> None:
        msg = f"{type(exc).__name__}: {exc}"
        if msg not in self._logged and len(self._logged) < 50:
            self._logged.add(msg)
            log.error("render failed: %s", msg, exc_info=exc)

    def _loop(self) -> None:
        clock = self._clock
        interval = self._interval
        last = clock()
        next_t = last
        while not self._stop.is_set():
            if not self._run.is_set():
                self._run.wait(0.05)
                last = next_t = clock()
                continue
            t0 = clock()
            dt = min(max(t0 - last, 0.0), 0.25)
            last = t0
            frame = None
            try:
                frame = self._renderer.tick(dt)
            except Exception as exc:  # keep streaming; the next frame may be fine
                self._log_once(exc)
            if frame is not None and getattr(self._renderer, "reverse_direction", False):
                frame = frame[::-1]
            t1 = clock()
            self._tick_ms.append((t1 - t0) * 1000.0)
            if frame is None:
                self._pub = None
            else:
                self._seq += 1
                self._pub = (frame.tobytes(), self._seq, t1)
            if frame is not None and self._run.is_set():
                try:
                    ok = self._sender.send(frame)
                except Exception as exc:
                    self._log_once(exc)
                    ok = False
                if ok:
                    self._sent_at.append(clock())

            next_t += interval
            now = clock()
            if now - next_t > interval:       # more than one frame late: no burst catch-up
                self._late += 1
                next_t = now + interval
            delay = next_t - now
            if delay > 0:
                time.sleep(delay)
