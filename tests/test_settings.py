import json
import os

import pytest

from engine import settings as settings_mod
from engine.settings import Settings


def test_defaults():
    s = Settings()
    assert (s.power_on, s.brightness_pct, s.sensitivity) == (True, 100, 1.0)
    assert (s.mode_group, s.palette_key, s.autostart) == ("beat", "album", False)
    assert s.preset_index == {}


def test_round_trip(tmp_path):
    p = tmp_path / "sub" / "settings.json"
    s = Settings(power_on=False, brightness_pct=40, sensitivity=1.5,
                 mode_group="flow", preset_index={"beat": 2}, palette_key="fire",
                 autostart=True)
    s.save(p)
    assert Settings.load(p) == s


def test_missing_file_gives_defaults(tmp_path):
    assert Settings.load(tmp_path / "nope.json") == Settings()


def test_corrupt_file_gives_defaults_and_is_renamed_bad(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text("{not json", encoding="utf-8")
    assert Settings.load(p) == Settings()
    assert not p.exists()
    assert (tmp_path / "settings.json.bad").read_text(encoding="utf-8") == "{not json"


def test_unknown_keys_and_wrong_types_are_ignored(tmp_path):
    p = tmp_path / "settings.json"
    p.write_text(json.dumps({"brightness_pct": 30, "bogus": 1, "power_on": "yes"}),
                 encoding="utf-8")
    s = Settings.load(p)
    assert s.brightness_pct == 30
    assert s.power_on is True          # wrong type ignored, default kept
    assert not hasattr(s, "bogus")


def test_save_is_atomic_temp_then_replace(tmp_path, monkeypatch):
    p = tmp_path / "settings.json"
    Settings(brightness_pct=10).save(p)
    seen = []
    real = os.replace

    def spy(src, dst):
        seen.append((str(src), str(dst), os.path.exists(src)))
        return real(src, dst)

    monkeypatch.setattr(settings_mod.os, "replace", spy)
    Settings(brightness_pct=20).save(p)
    assert len(seen) == 1
    src, dst, existed = seen[0]
    assert dst == str(p) and src != dst and existed
    assert os.path.dirname(src) == str(tmp_path)
    assert Settings.load(p).brightness_pct == 20
    assert [f.name for f in tmp_path.iterdir()] == ["settings.json"]


def test_failed_replace_keeps_old_file(tmp_path, monkeypatch):
    p = tmp_path / "settings.json"
    Settings(brightness_pct=10).save(p)

    def boom(src, dst):
        raise OSError("disk")

    monkeypatch.setattr(settings_mod.os, "replace", boom)
    with pytest.raises(OSError):
        Settings(brightness_pct=99).save(p)
    monkeypatch.undo()
    assert Settings.load(p).brightness_pct == 10


def test_default_path_uses_localappdata(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert settings_mod.default_path() == tmp_path / "LUMINA" / "settings.json"
    Settings(brightness_pct=33).save()
    assert Settings.load().brightness_pct == 33


def test_binary_file_gives_defaults_and_is_renamed_bad(tmp_path):
    p = tmp_path / "settings.json"
    p.write_bytes(bytes([0xFF, 0xFE, 0x00, 0x80]) + b"garbage")
    assert Settings.load(p) == Settings()
    assert not p.exists()
    assert (tmp_path / "settings.json.bad").exists()


@pytest.mark.parametrize("raw", ["NaN", "Infinity", "-Infinity", "-0.5"])
def test_bad_sensitivity_is_rejected(tmp_path, raw):
    p = tmp_path / "settings.json"
    p.write_text('{"sensitivity": %s, "brightness_pct": 20}' % raw, encoding="utf-8")
    s = Settings.load(p)
    assert s.sensitivity == 1.0 and s.brightness_pct == 20


def test_new_fields_round_trip(tmp_path):
    p = tmp_path / "s.json"
    Settings(speed=1.8, solid_rgb=[10, 20, 30], wled_fx=212).save(p)
    s = Settings.load(p)
    assert (s.speed, s.solid_rgb, s.wled_fx) == (1.8, [10, 20, 30], 212)


def test_bad_new_fields_fall_back(tmp_path):
    p = tmp_path / "s.json"
    p.write_text('{"speed": 99, "solid_rgb": [1, 2], "wled_fx": "x", "brightness_pct": 40}')
    s = Settings.load(p)
    assert (s.speed, s.solid_rgb, s.wled_fx, s.brightness_pct) == (1.0, [255, 30, 80], -1, 40)
    p.write_text('{"solid_rgb": [0, 300, 5], "speed": 0}')
    s = Settings.load(p)
    assert s.solid_rgb == [255, 30, 80] and s.speed == 1.0
