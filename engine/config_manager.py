"""Thread-safe JSON configuration persistence for LUMINA.

Manages persistent user settings, active modes, contextual in-tab palettes,
solid colors, and hardware parameters in config.json.
"""
from __future__ import annotations

import ipaddress
import itertools
import json
import logging
import os
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from threading import RLock
from typing import Any, Dict, List, Optional

log = logging.getLogger(__name__)


_HOSTNAME_LOCAL = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*\.local$")
_COLOR_ORDERS = {"".join(p) for p in itertools.permutations("rgb")}


def _num(v, lo, hi, kind):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
        raise ValueError(f"must be a number from {lo} to {hi}")
    return kind(v)


def _text(v, limit=64):
    if not isinstance(v, str) or len(v) > limit:
        raise ValueError(f"must be a string of at most {limit} characters")
    return v


def _wled_host(v):
    v = _text(v, 253).strip()
    try:
        return str(ipaddress.IPv4Address(v))
    except ValueError:
        if _HOSTNAME_LOCAL.match(v):
            return v.lower()
    raise ValueError("must be an IPv4 address or a .local hostname")


def _rgb(v):
    if not isinstance(v, list) or len(v) != 3:
        raise ValueError("must be a list of three integers")
    return [_num(c, 0, 255, int) for c in v]


def _hex(v):
    if not isinstance(v, str) or not re.fullmatch(r"#[0-9A-Fa-f]{6}", v):
        raise ValueError("must look like #RRGGBB")
    return v


def _bool(v):
    if not isinstance(v, bool):
        raise ValueError("must be true or false")
    return v


def _palettes(v):
    if not isinstance(v, dict) or len(v) > 16:
        raise ValueError("must be an object of palette names")
    return {_text(k): _text(x) for k, x in v.items()}


def _order(v):
    if v not in _COLOR_ORDERS:
        raise ValueError("must be a permutation of rgb")
    return v


_VALIDATORS = {
    "power_on": _bool, "reverse_direction": _bool,
    "mode": _text, "category": _text, "effect_id": _text, "effect_name": _text,
    "active_palette": _text, "wled_fx_name": _text,
    "in_tab_palettes": _palettes,
    "master_brightness": lambda v: _num(v, 0, 100, int),
    "speed": lambda v: _num(v, 0.5, 2.5, float),
    "sensitivity": lambda v: _num(v, 0.1, 3.0, float),
    "solid_rgb": _rgb, "solid_hex": _hex,
    "cct_kelvin": lambda v: _num(v, 1000, 12000, int),
    "wled_host": _wled_host,
    "wled_port": lambda v: _num(v, 1, 65535, int),
    "wled_fx": lambda v: _num(v, -1, 1000, int),
    "color_order": _order,
}


def validate_update(data: Dict[str, Any]) -> Dict[str, Any]:
    """Check an untrusted /api/config payload. Unknown keys are dropped; a bad value raises ValueError."""
    clean = {}
    for key, value in data.items():
        check = _VALIDATORS.get(key)
        if check is None:
            continue
        try:
            clean[key] = check(value)
        except ValueError as exc:
            raise ValueError(f"{key}: {exc}") from None
    return clean


def _default_config_path() -> Path:
    # First priority: project directory config.json (workspace local)
    project_dir = Path(__file__).resolve().parent.parent
    local_cfg = project_dir / "config.json"
    if getattr(sys, "frozen", False):
        # Installed build: the app folder (e.g. Program Files) is read-only for users.
        base = os.environ.get("LOCALAPPDATA") or str(Path.home())
        return Path(base) / "LUMINA" / "config.json"
    try:
        if local_cfg.exists():
            return local_cfg
    except OSError:
        pass

    # Check %LOCALAPPDATA%/LUMINA/config.json
    base = os.environ.get("LOCALAPPDATA")
    if base:
        try:
            appdata_cfg = Path(base) / "LUMINA" / "config.json"
            if appdata_cfg.exists():
                return appdata_cfg
        except OSError:
            pass

    # Default to project root config.json
    return local_cfg


@dataclass
class LuminaConfig:
    power_on: bool = True
    mode: str = "kinetic_shockwave"
    category: str = "beat"
    effect_id: str = "kinetic_shockwave"
    effect_name: str = "Kinetic Shockwave"
    active_palette: str = "tokyo_midnight"
    in_tab_palettes: Dict[str, str] = field(default_factory=lambda: {
        "beat": "tokyo_midnight",
        "flowing": "emerald_terminal",
        "ambient": "ember_rose",
        "patterns": "obsidian_acid",
    })
    master_brightness: int = 100  # 0 to 100 percent
    speed: float = 1.0            # 0.5 to 2.5
    sensitivity: float = 1.0      # 0.1 to 3.0
    solid_rgb: List[int] = field(default_factory=lambda: [255, 30, 80])
    solid_hex: str = "#FF1E50"
    cct_kelvin: int = 2700
    wled_host: str = "192.168.1.100"
    wled_port: int = 4048
    wled_fx: int = -1
    wled_fx_name: str = ""
    color_order: str = "grb"
    reverse_direction: bool = False


class ConfigManager:
    """Thread-safe manager for Lumina configuration."""

    def __init__(self, path: Optional[Path | str] = None):
        self._path = Path(path) if path is not None else _default_config_path()
        self._lock = RLock()
        self._config: LuminaConfig = self._load()

    @property
    def path(self) -> Path:
        return self._path

    @property
    def config(self) -> LuminaConfig:
        with self._lock:
            return self._config

    def _load(self) -> LuminaConfig:
        with self._lock:
            if not self._path.exists():
                cfg = LuminaConfig()
                self._save_internal(cfg)
                return cfg
            try:
                data = json.loads(self._path.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    raise ValueError("Root JSON is not an object")
                
                # Filter only valid fields
                valid_fields = LuminaConfig.__dataclass_fields__.keys()
                filtered = {k: v for k, v in data.items() if k in valid_fields}
                
                # Validate in_tab_palettes
                if "in_tab_palettes" not in filtered or not isinstance(filtered["in_tab_palettes"], dict):
                    filtered["in_tab_palettes"] = LuminaConfig().in_tab_palettes
                    
                cfg = LuminaConfig(**filtered)
                return cfg
            except Exception as exc:
                log.warning("Could not read config at %s (%s); falling back to defaults", self._path, exc)
                return LuminaConfig()

    def _save_internal(self, cfg: LuminaConfig) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_name(self._path.name + ".tmp")
            payload = asdict(cfg)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self._path)
        except Exception as exc:
            log.error("Failed to write config to %s: %s", self._path, exc)

    def save(self) -> None:
        with self._lock:
            self._save_internal(self._config)

    def update(self, **kwargs) -> LuminaConfig:
        with self._lock:
            valid_fields = LuminaConfig.__dataclass_fields__.keys()
            changed = False
            for k, v in kwargs.items():
                if k in valid_fields:
                    setattr(self._config, k, v)
                    changed = True
            if changed:
                self._save_internal(self._config)
            return self._config

    def get_dict(self) -> Dict[str, Any]:
        with self._lock:
            return asdict(self._config)

    def set_in_tab_palette(self, tab: str, palette_key: str) -> None:
        with self._lock:
            self._config.in_tab_palettes[tab] = palette_key
            self._config.active_palette = palette_key
            self._save_internal(self._config)


_GLOBAL_CONFIG_MANAGER: Optional[ConfigManager] = None


def get_config_manager() -> ConfigManager:
    global _GLOBAL_CONFIG_MANAGER
    if _GLOBAL_CONFIG_MANAGER is None:
        _GLOBAL_CONFIG_MANAGER = ConfigManager()
    return _GLOBAL_CONFIG_MANAGER
