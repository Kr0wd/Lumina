"""Task 23 phase 5: motion (mo_) effects meet the brightness standard in tests/fxmusic.py.

Calibrated in batches of ~16 (sorted by key) with per-effect (ceiling, curve) in fx_motion._CALIBRATION; a batch
joins DONE only once reviewed. Audio, ambient and isolation configs are separate and stay as they are.
"""
import numpy as np
import pytest

from engine import fx_ambient, fx_audio, fx_motion
from engine.effects import EFFECTS
from tests import fxmusic as F
from tests.test_audio_brightness import PALETTES, _final_ma

MOTION = sorted(k for k in EFFECTS if k.startswith("mo_"))
BATCHES = [MOTION[0:16], MOTION[16:32], MOTION[32:48], MOTION[48:65]]
DONE = BATCHES[0] + BATCHES[1]                                       # batches reviewed so far; add the next batch when approved
POWER_LIMITED = ("mo_chromatic_wavefront", "mo_ginzburg_landau", "mo_gradient_scroll")             # already far over budget on hot palettes at baseline: not calibrated
B2 = {"mo_fokker_planck": (0.9, 1.0), "mo_kdv_overtake": (0.65, 1.0)}
OVER_BUDGET = ("mo_ginzburg_landau", "mo_gradient_scroll")      # whole-strip washes: raw frame already over 2.3 A
B1 = {"mo_burgers_shocks": (0.4, 0.85), "mo_chaplygin_gas": (0.6, 1.0), "mo_dam_break": (0.8, 0.9),
      "mo_diffusion_bloom": (0.9, 1.0), "mo_directed_percolation": (1.0, 0.95)}


def test_there_are_65_motion_effects_in_four_batches():
    assert len(MOTION) == 65 and sum(map(len, BATCHES)) == 65 and DONE == MOTION[:32]


@pytest.mark.parametrize("palette_id", PALETTES)
@pytest.mark.parametrize("key", [k for k in DONE if k not in OVER_BUDGET])
def test_motion_effect_meets_the_brightness_standard(key, palette_id):
    m = F.measure(key, palette_id)
    assert F.standard_ok(m, key), (F.why(m, key), {k: round(v, 2) for k, v in m.items() if k != "series"})


@pytest.mark.parametrize("key", [k for k in DONE if k in fx_motion._CALIBRATION])
def test_calibration_keeps_animation_identity(key):
    for palette_id in PALETTES:
        before, after = F.measure(key, palette_id, 1.0, 1.0), F.measure(key, palette_id)
        assert np.corrcoef(before["series"], after["series"])[0, 1] >= 0.97          # same motion and fades
        assert after["ma_max"] <= F.MA_MAX


def test_batch1_decisions_and_bounds():
    assert fx_motion._CALIBRATION == {**B1, **B2} and set(fx_motion._CALIBRATION) <= set(DONE)
    for key, (ceiling, curve) in fx_motion._CALIBRATION.items():
        assert 0.4 <= ceiling <= 1.0 and 0.6 <= curve <= 1.0
        assert (EFFECTS[key].ceiling, EFFECTS[key].curve) == (ceiling, curve)
    for key in POWER_LIMITED:
        assert key not in fx_motion._CALIBRATION and (EFFECTS[key].ceiling, EFFECTS[key].curve) == (1.0, 1.0)
    assert F.RELAXED["mo_dam_break"] == {"top1_med": 0.55} and F.RELAXED["mo_chromatic_wavefront"] == {"peak_lv": 0.85}


@pytest.mark.parametrize("key", list(B1) + list(B2))
def test_calibrated_motion_effects_stay_inside_the_power_budget_on_all_36_palettes(key):
    from engine.palettes import CINEMA_PALETTES
    for palette_id in CINEMA_PALETTES:
        peak, raw, limited = _final_ma(key, palette_id, 120)
        assert peak <= F.MA_MAX and raw <= F.MA_MAX and limited == 0, (key, palette_id, peak, raw, limited)


def test_other_calibration_tables_are_untouched():
    assert len(fx_ambient._CALIBRATION) == 47 and all(k.startswith("am_") for k in fx_ambient._CALIBRATION)
    assert len(fx_audio._CALIBRATION) == 16 and all(k.startswith("au_") for k in fx_audio._CALIBRATION)
    assert not any(k.startswith("mo_") for k in list(fx_audio._CALIBRATION) + list(fx_ambient._CALIBRATION))


@pytest.mark.parametrize("key", OVER_BUDGET)
def test_over_budget_washes_fail_only_on_raw_power(key):
    bad = {n for palette_id in PALETTES for n in F.why(F.measure(key, palette_id), key)}
    assert bad == {"power"}                                         # bright enough already, never too dim
