import json
from pathlib import Path

import numpy as np
import pytest

from engine.patterns import PatternRenderer

DATA = json.loads(
    (Path(__file__).resolve().parent.parent / "static" / "patterns_data.json").read_text(encoding="utf-8")
)
ALL_IDS = [p["id"] for p in DATA]
LEDS_PER_S_AT_50 = 0.012 * 40 * 148


def _pids(pred):
    return [p["id"] for p in DATA if pred(p)]


def run(pid, seconds, fps, speed=50):
    r = PatternRenderer.default()
    f = None
    for _ in range(int(round(seconds * fps))):
        f = r.render(pid, 1.0 / fps, speed, 1.0)
    return f


def test_single_colour_flow_visibly_moves():  # the #11 flat green bug
    r = PatternRenderer.default()
    frames = [r.render(11, 0.025, 50, 1.0) for _ in range(40)]
    f = frames[-1]
    # 1.8 not 2: the data colour #00E676 has G/B = 230/118 = 1.95, so 2x is unreachable
    assert f[:, 1].max() > 1.8 * max(f[:, 0].max(), f[:, 2].max())  # green
    assert f[:, 1].std() > 0.1  # not a flat bar
    assert np.abs(frames[0] - frames[-1]).max() > 0.1  # moving


def _expected_loop(p):
    stride = 21 if p["category"] == "Horse Race" else 18
    n = len(p["colors"])
    return stride * (n - 1 if " ON " in p["name"].upper() and n > 1 else n)


@pytest.mark.parametrize("p", [p for p in DATA if p["category"] in ("Horse Race", "Color Runs & Chases")],
                         ids=lambda p: str(p["id"]))
def test_no_seam_at_loop_boundary(p):
    pid = p["id"]
    r = PatternRenderer.default()
    loop = r.loop_length(pid)
    assert loop == _expected_loop(p)  # stride x effective colours, from the data
    one_led = 1.0 / LEDS_PER_S_AT_50  # dt that moves exactly one LED at speed 50

    def step(start):
        r.render(pid, 0.0, 50, 1.0)  # adopt pid and its loop
        r.phase_leds = start
        before = r.render(pid, 0.0, 50, 1.0)
        after = r.render(pid, one_led, 50, 1.0)
        return before, after, r.phase_leds

    def shift_error(before, after):
        # a one-LED step must translate the whole pattern by exactly one LED
        if p["direction"] == "backward":
            return np.abs(after[:-1] - before[1:]).max()
        return np.abs(after[1:] - before[:-1]).max()

    for q in (3.0, 17.25, 40.5):  # sanity: ordinary steps are clean translations
        assert shift_error(*step(q)[:2]) < 1e-4
    for off in (0.0, 0.25, 0.5, 0.75):
        before, after, end_phase = step(loop - 1.0 + off)  # real render through the wrap
        assert end_phase == pytest.approx(off, abs=1e-6)  # the phase really wrapped
        assert shift_error(before, after) < 1e-4  # no seam: still a clean translation


def test_speed_is_frame_rate_independent():
    a = run(pid=123, seconds=2, fps=40)
    b = run(pid=123, seconds=2, fps=20)
    assert np.abs(a - b).max() < 0.03


def test_horse_race_gaps_are_black_without_background():
    pid = _pids(lambda p: p["category"] == "Horse Race" and " ON " not in p["name"].upper())[0]
    f = PatternRenderer.default().render(pid, 0.025, 50, 1.0)
    assert np.all(f == 0, axis=1).mean() >= 0.5


@pytest.mark.parametrize("category", ["Color Runs & Chases", "Curtains & Splits"])
def test_background_patterns_keep_their_background(category):
    pid = _pids(lambda p: p["category"] == category and " ON " in p["name"].upper())[0]
    r = PatternRenderer.default()
    for _ in range(30):
        f = r.render(pid, 0.025, 50, 1.0)
        assert not np.any(np.all(f == 0, axis=1))


def test_unknown_pid_falls_back_to_default_colours():
    f = PatternRenderer.default().render(99999, 0.025, 50, 1.0)
    assert f.shape == (148, 3) and f.max() > 0


def test_swell_scales_brightness():
    a = PatternRenderer.default().render(11, 0.025, 50, 1.0)
    b = PatternRenderer.default().render(11, 0.025, 50, 0.5)
    assert np.allclose(b, a * 0.5, atol=1e-5)


@pytest.mark.parametrize("pid", ALL_IDS)
def test_every_pattern_renders(pid):
    f = PatternRenderer.default().render(pid, 0.025, 50, 1.0)
    assert f.shape == (148, 3) and f.dtype == np.float32
    assert np.isfinite(f).all() and 0 <= f.min() and f.max() <= 1
