"""The web panel must be usable with a keyboard and a screen reader."""
import re
from html.parser import HTMLParser
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "static"


class Collect(HTMLParser):
    def __init__(self):
        super().__init__()
        self.controls = []
        self.label_for = set()
        self.cards = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "label" and a.get("for"):
            self.label_for.add(a["for"])
        if tag in ("input", "select", "textarea"):
            self.controls.append(a)
        if "mode-card" in (a.get("class") or "").split():
            self.cards.append(a)


def parsed():
    c = Collect()
    c.feed((STATIC / "index.html").read_text(encoding="utf-8"))
    return c


def test_every_form_control_has_an_accessible_name():
    c = parsed()
    unnamed = [a.get("id") for a in c.controls if not a.get("aria-label") and a.get("id") not in c.label_for]
    assert unnamed == []


def test_icon_only_buttons_have_names():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    for button_id in ("closeShortcutsBtn", "clearSearchBtn", "clearWledSearchBtn"):
        tag = re.search(r'<button id="%s"[^>]*>' % button_id, html).group(0)
        assert "aria-label=" in tag


def test_mode_cards_are_focusable_buttons():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert len(re.findall(r'\["(?:au|mo|am)_[a-z_]+", ', js)) == 195     # Custom Effects catalog
    build = js[js.index("renderCustomEffects() {"):][:1500]
    for attr in ("setAttribute('role', 'button')", "setAttribute('tabindex', '0')",
                 "setAttribute('aria-pressed', 'false')"):
        assert attr in build


def test_cards_built_in_script_are_focusable_buttons():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert js.count("this.makeSelectable(card)") == 2       # pattern and WLED effect cards
    assert re.search(r'<select id="customPaletteSelect"[^>]*aria-label=',      # palettes
                     (STATIC / "index.html").read_text(encoding="utf-8"))
    assert "initKeyboardSelection()" in js


def test_space_only_toggles_power_when_nothing_is_focused():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    space = js[js.index("if (e.key === ' ')"):][:200]
    assert "document.body" in space


def test_tabs_point_at_their_panels():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    tabs = re.findall(r'<button id="(\w+)" aria-controls="(\w+)" class="tab-btn', html)
    assert len(tabs) == 5
    for tab, panel in tabs:
        assert re.search(r'<div id="%s" class="[^"]*" role="tabpanel" aria-labelledby="%s">' % (panel, tab), html)


def test_live_canvases_are_described():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    canvases = re.findall(r"<canvas[^>]*>", html)
    assert canvases
    for c in canvases:
        assert "aria-label=" in c
        if 'role="slider"' in c:
            assert "tabindex=" in c and all(f"aria-value{k}=" in c for k in ("now", "min", "max"))
        else:
            assert 'role="img"' in c


def test_muted_text_meets_contrast_on_raised_surface():
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    def lum(hex_):
        rgb = [int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    muted = re.search(r"--text-3:\s*(#[0-9a-fA-F]{6})", css).group(1)
    assert (lum(muted) + 0.05) / (lum("#232325") + 0.05) >= 4.5


def test_strip_hides_wled_effects_it_cannot_show():
    import json
    effects = json.loads((STATIC / "wled_effects.json").read_text(encoding="utf-8"))["effects"]
    assert len(effects) == 220                                   # mirrors the firmware's ids
    hidden = {e["name"] for e in effects if e.get("matrix") or e.get("reserved")}
    assert len(hidden) == 54 and {"PS Fire", "Matrix", "Black Hole", "GEQ", "RSVD"} <= hidden  # 4 RSVD share a name
    assert not hidden & {"Rainbow", "Aurora", "Fire 2012", "Meteor", "Juggles", "Gravfreq"}
    shown = [e for e in effects if not (e.get("matrix") or e.get("reserved"))]
    assert len(shown) == 163
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert '<span id="wledTabCount" class="tab-count-chip ">163</span>' in html
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    assert "filter(fx => !fx.matrix && !fx.reserved)" in js
    assert js.count("this.stepWledEffect(") == 2
