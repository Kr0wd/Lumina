"""Task 23 phase 5: audio (au_) effects meet the brightness standard in tests/fxmusic.py.

Calibration is done in batches of ~16 effects (sorted by key) with per-effect (ceiling, curve) values in
fx_audio._CALIBRATION; a batch joins DONE only once reviewed. The ambient calibration (fx_ambient._CALIBRATION)
and the audio-region isolation configs are separate and must stay as they are.
"""
import numpy as np
import pytest

from engine import fx_ambient, fx_audio
from engine.effects import EFFECTS
from tests import fxmusic as F

AUDIO = sorted(k for k in EFFECTS if k.startswith("au_"))
BATCHES = [AUDIO[0:16], AUDIO[16:32], AUDIO[32:48], AUDIO[48:65]]
DONE = BATCHES[0] + BATCHES[1] + BATCHES[2] + BATCHES[3]                      # batches reviewed so far; add the next batch when approved
PALETTES = ("tokyo_midnight", "acid_rain", "emerald_terminal")
ISOLATED = ("au_anderson_localization", "au_quantum_zeno", "au_confetti_drop", "au_axon_spikes",
            "au_beat_comets", "au_gravity_well", "au_acoustic_levitation")
# Wash-style effects whose raw frame already exceeds the 2.3 A budget; the finisher scales them down, so a
# brightness lift would only add current. Measured, reported, not calibrated.
OVER_BUDGET = ("au_feigenbaum_cascade", "au_hopf_cycles", "au_meissner_expulsion")


def test_there_are_65_audio_effects_in_four_batches():
    assert len(AUDIO) == 65 and sum(map(len, BATCHES)) == 65


@pytest.mark.parametrize("palette_id", PALETTES)
@pytest.mark.parametrize("key", [k for k in DONE if k not in OVER_BUDGET])
def test_audio_effect_meets_the_brightness_standard(key, palette_id):
    m = F.measure(key, palette_id)
    assert F.standard_ok(m, key), (F.why(m, key), {k: round(v, 2) for k, v in m.items() if k != "series"})


@pytest.mark.parametrize("key", [k for k in DONE if k in fx_audio._CALIBRATION])
def test_calibration_keeps_animation_identity_and_beat_response(key):
    for palette_id in PALETTES:
        before, after = F.measure(key, palette_id, 1.0, 1.0), F.measure(key, palette_id)
        assert np.corrcoef(before["series"], after["series"])[0, 1] >= 0.97          # same animation timing
        if before["beat_contrast"] >= 1.15:
            assert after["beat_contrast"] >= 0.85 * before["beat_contrast"]          # beats still read
        assert after["ma_max"] <= F.MA_MAX


def test_audio_calibration_table_is_bounded_and_audio_only():
    assert set(fx_audio._CALIBRATION) <= set(AUDIO)
    for ceiling, curve in fx_audio._CALIBRATION.values():
        assert 0.4 <= ceiling <= 1.0 and 0.6 <= curve <= 1.0       # bounded: never an arbitrary boost
    for key, (ceiling, curve) in fx_audio._CALIBRATION.items():
        assert (EFFECTS[key].ceiling, EFFECTS[key].curve) == (ceiling, curve)


def test_calibration_leaves_isolated_and_over_budget_effects_alone():
    for key in ISOLATED + OVER_BUDGET:
        assert key not in fx_audio._CALIBRATION
        assert (EFFECTS[key].ceiling, EFFECTS[key].curve) == (1.0, 1.0)


def test_ambient_calibration_table_is_untouched():
    assert len(fx_ambient._CALIBRATION) == 47 and all(k.startswith("am_") for k in fx_ambient._CALIBRATION)
    assert fx_ambient._CALIBRATION["am_candlelight"] == (0.9, 1.0)
    assert fx_ambient._CALIBRATION["am_biophotons"] == (0.14, 1.0)


@pytest.mark.parametrize("key", [k for k in DONE if k in OVER_BUDGET])
def test_over_budget_washes_fail_only_on_raw_power_and_stay_uncalibrated(key):
    bad = {n for palette_id in PALETTES for n in F.why(F.measure(key, palette_id), key)}
    assert bad == {"power"}                                         # too bright already, never too dim


def test_batch2_decisions():
    assert {k: fx_audio._CALIBRATION[k] for k in ("au_fermi_sea", "au_harmonic_ladder", "au_josephson_slips")} == {
        "au_fermi_sea": (1.0, 0.85), "au_harmonic_ladder": (0.85, 0.95), "au_josephson_slips": (0.6, 0.95)}
    assert "au_fput_recurrence" not in fx_audio._CALIBRATION          # power-limited: relaxed, left as it was
    assert F.RELAXED["au_fput_recurrence"] == {"top1_med": 0.20}


@pytest.mark.parametrize("key", ["au_fermi_sea", "au_harmonic_ladder", "au_josephson_slips", "au_bass_shockwave", "au_crest_lightning"])
def test_other_calibrated_effects_stay_inside_the_power_budget_on_all_36_palettes(key):
    from engine.palettes import CINEMA_PALETTES
    for palette_id in CINEMA_PALETTES:
        peak, raw, limited = _final_ma(key, palette_id, 120)
        assert peak <= F.MA_MAX and raw <= F.MA_MAX and limited == 0, (key, palette_id, peak, raw, limited)


def test_batch3_decisions():
    want = {"au_landau_zener": (0.95, 1.0), "au_langmuir_packets": (0.6, 1.0), "au_onset_sparks": (0.75, 1.0),
            "au_piezo_fracture": (0.55, 0.95), "au_raga_ribbon": (0.9, 0.9), "au_ripple_pool": (0.85, 0.95)}
    assert {k: fx_audio._CALIBRATION[k] for k in want} == want
    for k in ("au_kondo_cloud", "au_resonant_strings", "au_quantum_zeno", "au_meissner_expulsion", "au_lorentz_cyclotron"):
        assert k not in fx_audio._CALIBRATION                        # no fit / power-limited / isolated / already fine


@pytest.mark.parametrize("key", ["au_landau_zener", "au_langmuir_packets", "au_onset_sparks", "au_piezo_fracture",
                                 "au_raga_ribbon", "au_ripple_pool"])
def test_batch3_calibrated_effects_stay_inside_the_power_budget_on_all_36_palettes(key):
    from engine.palettes import CINEMA_PALETTES
    for palette_id in CINEMA_PALETTES:
        peak, raw, limited = _final_ma(key, palette_id, 120)
        assert peak <= F.MA_MAX and raw <= F.MA_MAX and limited == 0, (key, palette_id, peak, raw, limited)


B4 = {"au_sitar_resonance": (0.95, 1.0), "au_sonoluminescence": (0.6, 1.0), "au_stark_splitting": (0.95, 1.0),
      "au_vocal_glow": (0.95, 1.0)}


def test_batch4_decisions():
    assert {k: fx_audio._CALIBRATION[k] for k in B4} == B4
    for k in ("au_soft_flash", "au_stochastic_resonance", "au_vacuum_rabi", "au_ripple_tank", "au_tempo_pendulum"):
        assert k not in fx_audio._CALIBRATION                        # power-limited / already fine / beat target
    assert len(fx_audio._CALIBRATION) == 16 and sorted(DONE) == sorted(AUDIO[:len(DONE)])


@pytest.mark.parametrize("key", list(B4))
def test_batch4_calibrated_effects_stay_inside_the_power_budget_on_all_36_palettes(key):
    from engine.palettes import CINEMA_PALETTES
    for palette_id in CINEMA_PALETTES:
        peak, raw, limited = _final_ma(key, palette_id, 120)
        assert peak <= F.MA_MAX and raw <= F.MA_MAX, (key, palette_id, peak, raw)
        assert limited == 0, (key, palette_id, limited)


def test_bz_clock_batch1_decision():
    assert fx_audio._CALIBRATION["au_bz_clock"] == (0.90, 0.85)
    assert F.RELAXED["au_bz_clock"] == {"top1_med": 0.60}          # a wash of waves: dips are the effect
    assert F.RELAXED["au_crest_lightning"] == {"top1_med": 0.35}
    assert fx_audio._CALIBRATION["au_bass_shockwave"] == (0.75, 1.0)
    assert fx_audio._CALIBRATION["au_crest_lightning"] == (0.90, 0.80)


def _final_ma(key, palette_id, bpm):
    """Peak current of the effect after the real FrameFinisher (power fit + flash limiter), and limiter use."""
    import engine.renderer as R
    from engine.config import NUM_LEDS
    from engine.dsp import DspEngine
    from engine.palettes import CINEMA_PALETTES
    from engine.effects import Scene
    from engine.pipeline import FrameFinisher
    audio, _ = F._music(8.0, bpm=bpm)
    dsp, eff, fin = DspEngine(), EFFECTS[key](), FrameFinisher(dither=False)
    pal = R._loop_gradient(CINEMA_PALETTES[palette_id].hex_stops)
    peak = raw = limited = 0
    for i in range(len(audio) // F.BLK):
        dsp.process(audio[i * F.BLK:(i + 1) * F.BLK])
        fr = eff.render(Scene(dt=F.DT, t=i * F.DT, features=dsp.latest, palette=pal))
        out = fin.finish(fr, F.DT, hour=12, encoded=eff.encoded)
        if i * F.DT > 3.0:
            peak = max(peak, FrameFinisher.estimate_ma(out))
            raw = max(raw, (np.rint(255 * np.clip(fr, 0, 1) ** 2.4).sum() / 255 * 55 / 3 + NUM_LEDS))
            limited += fin._limit_gain < 0.999
    return peak, raw, limited


@pytest.mark.parametrize("bpm", [120, 150, 180])
def test_calibrated_effects_stay_inside_the_power_budget_on_all_36_palettes(bpm):
    from engine.palettes import CINEMA_PALETTES
    from engine.config import POWER_BUDGET_MA
    assert len(CINEMA_PALETTES) == 36
    for palette_id in CINEMA_PALETTES:
        peak, raw, limited = _final_ma("au_bz_clock", palette_id, bpm)
        assert peak <= POWER_BUDGET_MA, (palette_id, bpm, peak)
        assert raw <= POWER_BUDGET_MA, (palette_id, bpm, raw)          # the finisher never has to scale it down
        assert limited == 0                                           # and the flash limiter never engages


def test_beat_target_list_is_the_documented_17_and_reproducible():
    """Re-derives the list from the uncalibrated effects with the documented rule on all three palettes."""
    assert len(F.BEAT_TARGETS) == 17 and set(F.BEAT_TARGETS) <= set(AUDIO)
    derived = {k for k in AUDIO if all(F.no_visible_beat(F.measure(k, p, 1.0, 1.0)) for p in PALETTES)}
    assert derived == set(F.BEAT_TARGETS)


def test_beat_work_never_touches_the_quantum_zeno_gate_or_calibration():
    cls = EFFECTS["au_quantum_zeno"]
    assert cls.isolate == (0.12, 0.3, 5) and (cls.ceiling, cls.curve) == (1.0, 1.0)
    assert "au_quantum_zeno" not in fx_audio._CALIBRATION
