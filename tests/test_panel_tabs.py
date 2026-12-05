"""Switching panel tabs only changes the view; WLED's own frames skip the duty LUT."""
from pathlib import Path

import pytest

JS = (Path(__file__).resolve().parent.parent / "static" / "app.js").read_text(encoding="utf-8")


def _tab_handler(js, dom_key):
    start = js.index(f"this.dom.{dom_key}?.addEventListener('click'")
    return js[start:js.index("});", start)]


@pytest.mark.parametrize("key", ["tabAppEffects", "tabCustom", "tabWledEffects",
                                 "tabColors", "tabDynamics"])
def test_tab_clicks_only_switch_the_view(key):
    body = _tab_handler(JS, key)
    assert "setTab(" in body
    for forbidden in ("sendAction", "activateHardwarePattern", "activateWledEffect"):
        assert forbidden not in body


def test_wled_frames_skip_the_duty_lut():
    fn = JS[JS.index("updateStripFrame("):][:1500]
    assert "strip_kind" in fn and "'wled'" in fn


def test_strip_note_only_when_strip_is_null():
    fn = JS[JS.index("updateStripFrame("):][:2500]
    assert "data.strip === null" in fn


# -- Colors tab: wheel, whites, swatches ---------------------------------------------------
import re

from tests.test_panel_a11y import STATIC, parsed


def test_colors_tab_controls_exist_and_are_named():
    c = parsed()
    ids = {a.get("id") for a in c.controls}
    assert {"hsvValue", "hexInput", "rgbR", "rgbG", "rgbB"} <= ids
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert re.search(r'<canvas id="hsvWheel"[^>]*role="slider"[^>]*aria-label="Hue and saturation"', html)
    assert sorted(map(int, re.findall(r'data-kelvin="(\d+)"', html))) in (
        [2400, 2700, 3500, 4000, 6500],
        [1800, 2200, 2700, 3500, 4000, 6500],
    )
    assert len(re.findall(r'class="swatch-btn"', html)) == 5
    for gone in ("nativeColorPicker", "customColorHex", "customColorSwatch"):
        assert f'id="{gone}"' not in html
    assert 'id="copyHexBadge"' in html


def test_swatch_colours_are_the_specified_ones():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    hexes = re.findall(r'class="swatch-btn"[^>]*data-hex="(#[0-9A-Fa-f]{6})"', html)
    assert [h.upper() for h in hexes] == ["#FF2E88", "#00E5FF", "#3EB489", "#FFBF00", "#7A3CFF"]


def test_wheel_keyboard_and_throttle_are_wired():
    assert "ArrowLeft" in JS and "ArrowUp" in JS
    assert re.search(r"COLOR_SEND_MS\s*=\s*50", JS)
    assert "action: 'set_cct'" in JS
    assert "aria-invalid" in JS


def test_telemetry_never_repaints_a_colour_being_edited():
    fn = JS[JS.index("this.paintColorStudio = "):][:700]
    for guard in ("dragging", "own.held", "OWN_MS", "own.sentKey", "SERVER_WAIT_MS"):
        assert guard in fn
    start = JS.index("  initColorStudio() {")
    body = JS[start:JS.index("  markPowerOn() {", start)]
    for ev in ("'pointerdown'", "'input'", "'keydown'", "'change'", "'pointerup'"):
        assert ev in body
    assert "own.sentKey = " in body            # set when a send happens


def test_unchanged_telemetry_colour_keeps_float_hsv():
    body = JS[JS.index("const paint = "):][:400]
    assert "same" in body and "!keepHsv && !same" in body


def test_invalid_hex_reverts_on_blur_and_value_slider_label():
    body = JS[JS.index("d.hexInput.addEventListener('blur'"):][:250]
    assert "toHex(this.colorState.rgb)" in body and "removeAttribute('aria-invalid')" in body
    assert "hasAttribute" not in body
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert ">Color value<" in html and "Brightness of color" not in html


def test_skipped_telemetry_colour_is_not_remembered_as_applied():
    # A frame skipped while the user owns the studio must be painted by a later frame.
    assert "lastCustomColor" not in JS


# -- WLED effect cards: active only while a native effect runs -----------------------------
def test_wled_card_is_active_only_while_telemetry_reports_a_native_effect():
    render = JS[JS.index("filtered.forEach(fx => {"):][:600]
    line = next(l for l in render.splitlines() if "const isActive" in l)
    # currentWledFx starts at 0, so on its own it would light card #0 with no WLED effect running
    assert "wled_native_fx != null" in line or "wled_native_fx !== null" in line, line
    assert not re.search(r"this\.currentWledFx === fx\.id\)\s*\|\|", line), line


def test_wled_cards_are_cleared_when_the_native_effect_stops():
    sync = JS[JS.index("// 7b. WLED Native 220 Effects Telemetry Sync"):][:2500]
    tail = sync[sync.index("} else"):] if "} else" in sync else ""
    assert "#wledEffectsGrid .hw-card" in tail and "remove('active')" in tail
