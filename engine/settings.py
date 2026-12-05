"""Persistent user settings stored as JSON under %LOCALAPPDATA%/LUMINA."""
import json
import logging
import math
import os
from dataclasses import dataclass, field, fields
from pathlib import Path

log = logging.getLogger(__name__)


def default_path() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home() / ".lumina_data"
    return root / "LUMINA" / "settings.json"


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


_VALID = {
    "speed": lambda v: 0.5 <= v <= 2.5,
    "solid_rgb": lambda v: len(v) == 3 and all(_is_int(c) and 0 <= c <= 255 for c in v),
    "wled_fx": lambda v: v >= -1,
}


@dataclass
class Settings:
    power_on: bool = True
    brightness_pct: int = 100
    sensitivity: float = 1.0
    mode_group: str = "beat"
    preset_index: dict = field(default_factory=dict)
    palette_key: str = "album"
    autostart: bool = False
    custom_mode: str = ""       # a panel choice outside the mode groups, such as a hardware pattern
    speed: float = 1.0          # effect speed multiplier, 0.5 to 2.5
    solid_rgb: list = field(default_factory=lambda: [255, 30, 80])
    wled_fx: int = -1           # the WLED effect id in use, -1 for none

    @classmethod
    def load(cls, path=None) -> "Settings":
        p = Path(path) if path is not None else default_path()
        try:
            raw = p.read_bytes()
        except FileNotFoundError:
            return cls()
        except OSError as exc:
            log.warning("settings unreadable (%s); using defaults", exc)
            return cls()
        try:
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict):
                raise ValueError("settings root is not an object")
        except ValueError as exc:
            log.warning("settings corrupt (%s); moving aside to .bad", exc)
            try:
                os.replace(p, p.with_name(p.name + ".bad"))
            except OSError:
                pass
            return cls()
        out = cls()
        for f in fields(cls):
            if f.name not in data:
                continue
            value, default = data[f.name], getattr(out, f.name)
            if isinstance(default, bool):
                ok = isinstance(value, bool)
            elif isinstance(default, int):
                ok = isinstance(value, int) and not isinstance(value, bool)
            elif isinstance(default, float):
                ok = isinstance(value, (int, float)) and not isinstance(value, bool)
                value = float(value) if ok else value
                if ok and not (math.isfinite(value) and value >= 0):
                    ok = False
            else:
                ok = isinstance(value, type(default))
            if ok:
                ok = _VALID.get(f.name, lambda v: True)(value)
            if ok:
                setattr(out, f.name, value)
        return out

    def save(self, path=None) -> None:
        p = Path(path) if path is not None else default_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        payload = {f.name: getattr(self, f.name) for f in fields(self)}
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, p)
