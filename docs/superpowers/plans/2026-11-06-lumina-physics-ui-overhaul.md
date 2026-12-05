# LUMINA Physics Effects, Fixes and Colors Tab Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give each of the 40 Beat Reactive, Flowing Rivers and Ambient modes its own NumPy physics renderer. Fix the WLED preview, tab clicks, pattern-library flashing, persistence and power timing. Rebuild the Colors tab around an HSV wheel.

**Architecture:** Effects stay `Effect.render(Scene) -> float32 (148, 3)` perceptual frames finished by the existing `FrameFinisher` (γ = 2.4 LUT, dither, fades). A new `engine/fx_physics.py` holds shared kernels: particles, tails, advection and splatting. Three effect modules register into `engine/effects.EFFECTS`. `Renderer` maps each panel mode id straight to its effect, with no alias table and no `ZoneBridge`. A new `engine/wled_bridge.py` polls `/json/live` while a native WLED effect runs and feeds the panel's strip canvas.

**Tech Stack:** Python 3.11, NumPy, aiohttp (panel server), vanilla JS/canvas, pytest. Tests run with `.venv/Scripts/python -m pytest` from `D:/vscode/LED_BLE-main/LED_BLE-main`.

**Spec:** `docs/superpowers/specs/2026-11-06-lumina-physics-ui-overhaul-spec.md`. Section 6 records the calls that change the brief's file layout. Read it before starting.

## Global Constraints

- 148 LEDs (`engine.config.NUM_LEDS`), 40 FPS, WLED at `192.168.1.100`, DDP port 4048. WLED does the GRB reorder; LUMINA always produces RGB.
- Effects output perceptual sRGB in [0, 1] as `float32 (148, 3)`; gamma is applied only by `FrameFinisher` (γ = 2.4). An effect never applies gamma or master brightness.
- Pixels meant to be off are exactly `0.0` in all three channels.
- All motion integrates `scene.dt` and scales by `scene.speed` (0.5–2.5); nothing assumes 1/40 s.
- Per-frame work is vectorised over the LEDs; Python loops are allowed only over particles (≤ 32 per effect).
- Each effect renders in ≤ 1.5 ms per frame on average.
- Rave Strobe and Drop Storm: at most 3 flashes in any 1 s window (WCAG 2.3.1). A flash is a rise in mean frame luminance of ≥ 0.1 followed by a fall of ≥ 0.1.
- Deep Sleep Breathe emits zero green and zero blue.
- Panel mode ids (the `data-mode` values in `static/index.html`) do not change.
- Keep `engine.motion.noise1d` as the noise source (spec §6 call 5); keep `engine.color.oklab_*`/`oklch_to_srgb` and `GradientPalette` for colour.
- No new runtime dependencies.

## Review Focus

1. **Silence or a fresh start:** `AudioFeatures.SILENT` from the first frame must give finite output in [0, 1] for every effect, never NaN. Test: the Task 11 contract test, silence case.
2. **A long frame after a stall** (`dt = 1.0` once, e.g. after the PC resumes): particles must not tunnel, explode or leave the array. Velocities stay bounded and the output stays finite. Test: the Task 11 contract test, stall case.
3. **WLED unreachable while a native effect runs:** the live-preview poller must not block the tick or flood the log. The panel shows the "WLED is drawing…" note instead of a frozen frame. Test: Task 14 `test_unreachable_wled_returns_none_and_backs_off`.
4. **Bad saved values,** such as `solid_rgb` of the wrong length or out of range, or `speed` of 0 or 99: settings load falls back per field, never crashes, and never shows white. Test: Task 1 `test_bad_new_fields_fall_back`.
5. **Switching effects quickly mid-song:** a reactivated effect must not fire a burst of beats it missed while inactive. Test: the Task 11 contract test, reactivation case.

---

## File Structure

| File | Responsibility |
| --- | --- |
| `engine/settings.py` (modify) | Adds `speed`, `solid_rgb` and `wled_fx`, with per-field validation |
| `engine/runtime.py` (modify) | Persists and restores the new fields and the solid mode; wires the live-preview poller |
| `engine/dsp.py` (modify) | Adds `bpm` and `vocal` (a mid-band formant envelope) to `AudioFeatures` |
| `engine/fx_physics.py` (create) | `Particles`, `tail_profile`, `splat`, `advect`, `ExpEnvelope`, `FlashLimiter` |
| `engine/effects.py` (modify) | Keeps `Scene`, `Effect` and the helpers; `Scene` gains `solid_rgb`; `EFFECTS` merges the three modules; old classes move out |
| `engine/fx_rivers.py` (create) | The 12 Flowing Rivers effects |
| `engine/fx_beat.py` (create) | The 18 Beat Reactive effects |
| `engine/fx_ambient.py` (create) | The 10 Ambient effects |
| `engine/renderer.py` (modify) | Maps mode ids to effects (`MODE_EFFECTS`), sets pattern swell to 1.0, drops `ZoneBridge` for these modes |
| `app.py` (modify) | `get_effective_mode` passes `vibe_match` and `autopilot` through; adds the `set_cct` action; adds `strip_kind` to telemetry |
| `engine/color.py` (modify) | `kelvin_to_rgb(kelvin) -> tuple[int, int, int]` |
| `engine/power.py` (modify) | 300 ms off fade |
| `engine/wled_bridge.py` (create) | `LivePreview` poller for `/json/live` |
| `static/app.js`, `static/index.html`, `static/style.css` (modify) | Tab handlers, live preview, Colors tab |
| `tests/fxkit.py` (create) | Test helpers: `feat()`, `run()`, `lum()` |
| `tests/test_fx_physics.py`, `tests/test_fx_rivers.py`, `tests/test_fx_beat.py`, `tests/test_fx_ambient.py`, `tests/test_fx_contract.py`, `tests/test_wled_bridge.py`, `tests/test_panel_tabs.py` (create) | Tests |

---

### Task 1: Persist speed, solid colour and any WLED effect

**Files:**
- Modify: `engine/settings.py:18-27` (dataclass fields and load validation)
- Modify: `engine/runtime.py` (`_TRANSIENT_MODES`, `_restore`, `_note_engine_values`, `_adopt_engine_changes`, `_adopt_mode`)
- Test: `tests/test_settings.py`, `tests/test_runtime.py`

**Interfaces:**
- Produces: `Settings.speed: float = 1.0` (valid 0.5–2.5), `Settings.solid_rgb: list = [255, 30, 80]` (3 ints in 0–255), `Settings.wled_fx: int = -1` (−1 means none). The runtime maps them to `engine.speed_multiplier`, `engine.custom_color` and `engine.wled_native_fx`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_settings.py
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

# tests/test_runtime.py (uses the file's existing _build/FakeWled helpers)
def test_solid_colour_and_speed_survive_a_restart(tmp_path):
    r = _build(tmp_path)
    r.engine.custom_color[:] = [10, 200, 30]; r.engine.set_mode("solid"); r.engine.speed_multiplier = 2.0
    r._tick(); r._dirty_at = -1e9; r._tick()          # adopt, then flush the debounced save
    s = Settings.load(r._settings_path)
    assert (s.custom_mode, s.solid_rgb, s.speed) == ("solid", [10, 200, 30], 2.0)

def test_restored_native_effect_outside_the_presets(tmp_path):
    Settings(wled_fx=212, mode_group="native").save(tmp_path / "s.json")
    r = _build(tmp_path, settings=Settings.load(tmp_path / "s.json"))
    assert r.engine.wled_native_fx == 212

def test_first_frame_after_restore_is_the_saved_colour_not_white(tmp_path):
    Settings(custom_mode="solid", solid_rgb=[0, 0, 255]).save(tmp_path / "s.json")
    r = _build(tmp_path, settings=Settings.load(tmp_path / "s.json"))
    frame = r.renderer.tick(1 / 40)
    assert frame is not None and frame[:, 0].max() == 0 and frame[:, 1].max() == 0
```

- [ ] **Step 2: Run them and check they fail**

Run: `.venv/Scripts/python -m pytest tests/test_settings.py tests/test_runtime.py -k "new_fields or bad_new or survive or outside_the_presets or not_white" -v`
Expected: FAIL. `Settings` has no `speed`, and `solid` is in `_TRANSIENT_MODES`.

- [ ] **Step 3: Implement**

`Settings`: add the three fields. In `load`, add per-field validators after the type check: `speed` must be in [0.5, 2.5]; `solid_rgb` must be a list of exactly 3 ints in [0, 255]; `wled_fx` must be an int ≥ −1. A field that fails keeps its default.

Runtime:
- Empty `_TRANSIENT_MODES`, so `solid` is saved like any other custom mode.
- `_restore` applies `speed_multiplier` and `custom_color` *before* `_apply_preset`/`set_mode`, so the first frame is already correct.
- For `mode_group == NATIVE_GROUP` with `wled_fx >= 0`, call the same engine path the `set_wled_effect` action uses.
- `_note_engine_values`/`_adopt_engine_changes` track `speed_multiplier`, `custom_color` (as a list) and `wled_native_fx`.
- `_adopt_mode` stores `wled_fx = native_fx` for any id, keeping the `NATIVE_PRESETS` index update for listed ones. Set `wled_fx = -1` when a non-native mode is adopted.

- [ ] **Step 4: Run them and check they pass**, then run the whole suite: `.venv/Scripts/python -m pytest -q`. Expected: all pass, apart from failures that already existed before this task (note any in the commit message).

- [ ] **Step 5: Commit** `git commit -m "feat(settings): persist speed, solid colour and any WLED effect"`

---

### Task 2: Tempo and vocal envelope in the DSP

**Files:**
- Modify: `engine/dsp.py` (`AudioFeatures`, `DspEngine.process`)
- Test: `tests/test_dsp.py`

**Interfaces:**
- Produces: `AudioFeatures.bpm: float = 0.0` (0 until 4 beats are seen, then within [60, 200]) and `AudioFeatures.vocal: float = 0.0` (0–1, the AGC'd 300–3400 Hz band with 30 ms attack and 150 ms release).

- [ ] **Step 1: Write the failing tests.** Use the file's existing `kicks()` helper (a kick train at a given BPM).

```python
def test_bpm_locks_to_a_steady_kick_train():
    eng = DspEngine(); run(eng, kicks(bpm=120, seconds=8))
    assert eng.latest.bpm == pytest.approx(120, abs=3)

def test_bpm_folds_into_range():
    eng = DspEngine(); run(eng, kicks(bpm=240, seconds=8))
    assert 60 <= eng.latest.bpm <= 200

def test_bpm_is_zero_before_four_beats_and_in_silence():
    assert DspEngine().latest.bpm == 0.0 and AudioFeatures.SILENT.bpm == 0.0

def test_vocal_follows_a_mid_tone_not_a_kick():
    a = DspEngine(); run(a, tone(hz=800, seconds=2))
    b = DspEngine(); run(b, tone(hz=50, seconds=2))
    assert a.latest.vocal > 0.5 and b.latest.vocal < 0.15
```

Add a `tone(hz, seconds)` helper beside `kicks()` if the file has none.

- [ ] **Step 2: Run them and check they fail** (`-k "bpm or vocal"`). Expected: AttributeError on `bpm`.
- [ ] **Step 3: Implement.** BPM comes from the median of the last 8 inter-beat intervals, doubled or halved into [60, 200], then smoothed as `bpm += 0.2·(new − bpm)` per beat. Vocal is the band sum from the existing spectrum over 300–3400 Hz, run through the existing per-band AGC, then an asymmetric smoother (`engine.motion.AsymmetricSmoother`) with 0.03 s attack and 0.15 s release.
- [ ] **Step 4: Run `tests/test_dsp.py` and check it passes.**
- [ ] **Step 5: Commit** `feat(dsp): add tempo and vocal envelope features`

---

### Task 3: Physics kernels and test kit

**Files:**
- Create: `engine/fx_physics.py`, `tests/fxkit.py`
- Test: `tests/test_fx_physics.py`

**Interfaces:**
- Produces in `engine/fx_physics.py`:
  - `tail_profile(d: ndarray, length: float, power: float = 2.4) -> ndarray`: `(1 − d/L)^power` for `0 ≤ d < L`, 0 elsewhere (including `d < 0`).
  - `splat(out: ndarray, pos: float, colour: ndarray, width: float = 1.0) -> None`: adds an anti-aliased (sub-pixel, linear-coverage) blob of the given width at a float position, in place, with max-blending.
  - `class Particles(capacity: int)` holds float64 arrays `pos`, `vel`, `mass`, `life`, `colour (n,3)` and a boolean `alive`, with these methods:
    - `spawn(pos, vel, mass=1.0, colour=..., life=inf) -> None` drops the oldest particle when full.
    - `step(dt, *, gravity=0.0, drag=0.0, bounds="kill"|"bounce"|"wrap", restitution=0.8, vmax=600.0) -> ndarray` returns the indices that hit a wall this step. It sub-steps so no particle moves more than 1 LED per sub-step. Drag is quadratic: `a = −drag·v·|v|/mass`.
  - `advect(field: ndarray, velocity: ndarray | float, dt: float, wrap=True) -> ndarray`: semi-Lagrangian advection with linear interpolation.
  - `class ExpEnvelope(attack_s, release_s)` with `.update(target, dt) -> float`.
  - `class FlashLimiter(max_per_s=3)` with `.allow(now: float) -> bool`. It keeps flash timestamps over a sliding 1 s window.
- Produces in `tests/fxkit.py`:
  - `feat(**kw) -> AudioFeatures` replaces fields on `SILENT` with `is_silent=False` unless given.
  - `run(effect, frames: int, dt=1/40, features=None | AudioFeatures | Callable[[int], AudioFeatures], **scene_kw) -> list[ndarray]`.
  - `lum(frame) -> float` is the mean of `0.2126R + 0.7152G + 0.0722B`.

- [ ] **Step 1: Write the failing tests**

```python
def test_tail_profile_matches_the_spec_curve():
    d = np.array([-1.0, 0.0, 5.0, 10.0, 12.0])
    np.testing.assert_allclose(tail_profile(d, 10.0), [0, 1, 0.5 ** 2.4, 0, 0])

def test_splat_is_subpixel():
    out = np.zeros((148, 3)); splat(out, 10.25, np.array([1.0, 1, 1]))
    assert out[10, 0] == pytest.approx(0.75) and out[11, 0] == pytest.approx(0.25)
    assert out[:10].max() == 0 and out[12:].max() == 0

def test_gravity_and_bounce_conserve_restitution():
    p = Particles(4); p.spawn(pos=5.0, vel=-100.0)
    hits = p.step(0.2, bounds="bounce", restitution=0.5)
    assert len(hits) == 1 and p.vel[0] == pytest.approx(50.0, rel=0.05) and 0 <= p.pos[0] < 148

def test_drag_slows_and_large_dt_does_not_tunnel():
    p = Particles(1); p.spawn(pos=0.0, vel=500.0)
    p.step(1.0, drag=0.02, bounds="bounce")
    assert 0 <= p.pos[0] <= 147 and abs(p.vel[0]) < 500

def test_advect_shifts_a_spike_by_v_dt():
    f = np.zeros(148); f[20] = 1.0
    g = advect(f, 40.0, 0.25)
    assert int(np.argmax(g)) == 30

def test_flash_limiter_allows_three_per_second():
    lim = FlashLimiter(3)
    assert [lim.allow(t) for t in (0.0, 0.1, 0.2, 0.3, 1.05)] == [True, True, True, False, True]

def test_exp_envelope_time_constants():
    env = ExpEnvelope(0.008, 0.190)
    assert env.update(1.0, 0.008) == pytest.approx(1 - math.exp(-1), rel=1e-3)
```

- [ ] **Step 2: Run them and check they fail** (ImportError).
- [ ] **Step 3: Implement** `fx_physics.py` and `fxkit.py` to the signatures above.
- [ ] **Step 4: Run them and check they pass.**
- [ ] **Step 5: Commit** `feat(fx): add physics kernels for particle and fluid effects`

---

### Task 4: Effect registry split and mode routing

**Files:**
- Modify: `engine/effects.py`, `engine/renderer.py:28-160`, `app.py` (`get_effective_mode`)
- Create: `engine/fx_rivers.py`, `engine/fx_beat.py`, `engine/fx_ambient.py`, each with an empty `EFFECTS: dict[str, Callable[[], Effect]] = {}`
- Test: `tests/test_renderer.py`, `tests/test_effects.py`

**Interfaces:**
- Produces:
  - `Scene.solid_rgb: tuple[float, float, float] = (1.0, 0.0, 0.3)` (perceptual 0–1). `Renderer` fills it from `view.custom_color / 255`.
  - `engine.effects.EFFECTS` is the union of the existing six plus the three modules' dicts. Effect keys equal panel mode ids.
  - `engine.renderer.MODE_EFFECTS: frozenset[str]` holds the 40 mode ids from spec §4. `resolve_preset(mode)` returns `mode` itself when `mode in EFFECTS`, otherwise falls back to the `MODE_PRESETS` head, then `LEGACY_MODE_MAP`, then `ZONE_BRIDGE`, as today.
  - `MusicEngine.get_effective_mode()` returns `"vibe_match"` and `"autopilot"` unchanged.
  - `MODE_PRESETS["beat"]`, `["affective"]` and `["rivers"]` stay valid keys. Later tasks may register an existing key under a new class; `MODE_PRESETS` keeps working because it names keys.
- Later tasks add entries to their module's `EFFECTS` and delete the matching key from `LEGACY_MODE_MAP` in the same commit.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_registered_mode_id_resolves_to_itself(monkeypatch):
    monkeypatch.setitem(EFFECTS, "liquid_flow", FlowingRiver)
    assert resolve_preset("liquid_flow") == "liquid_flow"

def test_scene_carries_the_solid_colour():
    view = FakeView(custom_color=np.array([0.0, 255.0, 0.0]), mode="emerald_wave")
    r = make(view); r.tick(1 / 40)
    assert r.last_scene.solid_rgb == (0.0, 1.0, 0.0)

def test_vibe_match_and_autopilot_pass_through(engine):
    for m in ("vibe_match", "autopilot"):
        engine.set_mode(m); assert engine.get_effective_mode() == m
```

`make`, `FakeView` and the `engine` fixture exist in `tests/test_renderer.py`/`tests/test_runtime.py`. Give `FakeView` a `custom_color` attribute, and expose `Renderer.last_scene` for tests.

- [ ] **Step 2: Run them and check they fail.**
- [ ] **Step 3: Implement.** Move nothing yet. Merge the dicts with `EFFECTS.update(fx_rivers.EFFECTS)` and so on at the bottom of `effects.py`, using lazy imports inside a function to avoid an import cycle (the modules import `Scene`/`Effect` from `effects`). `Renderer._effect` keeps its special cases for the `flowing_river:*` keys.
- [ ] **Step 4: Run the whole suite and check it passes.**
- [ ] **Step 5: Commit** `refactor(fx): route panel mode ids straight to registered effects`

---

### Task 5: Flowing Rivers I — fluid fields (6)

**Files:**
- Modify: `engine/fx_rivers.py`, `engine/renderer.py` (delete `liquid_flow`, `ocean_swell`, `aurora_river`, `lava_flow`, `prism_river` from `LEGACY_MODE_MAP`)
- Test: `tests/test_fx_rivers.py`

**Interfaces:**
- Consumes: `fx_physics.advect`, `splat`, `ExpEnvelope`, `engine.motion.noise1d`, `PhaseAccumulator`, `engine.color.oklch_to_srgb`, `GradientPalette`; `Scene`/`Effect` from `engine.effects`; `tests/fxkit`.
- Produces: classes registered under `liquid_flow`, `ocean_swell`, `aurora_river`, `lava_flow`, `cyber_stream` and `prism_river`.

Behaviour (the parts the tests pin; the look is the builder's call within the spec's words):

| Mode | Model | Pinned by test |
| --- | --- | --- |
| `liquid_flow` | Height field advected at `8 + 30·energy` LEDs/s with viscous smoothing (3-tap blur per frame, weight `0.15`). Chrome is the palette colour mixed toward white by `clip(slope·k)` | Max channel spread on the brightest LED ≤ 0.25 (near-white chrome highlight exists when energy ≥ 0.6) |
| `ocean_swell` | Two summed travelling sines in OKLCh between cobalt `#0A1A5C` and cyan `#00E5FF`; white foam splats on crests when `flux ≥ 0.5` | Foam (pixels with min channel ≥ 0.8) appears within 5 frames of a flux spike and is absent with flux 0 |
| `aurora_river` | Two `noise1d` layers advected in opposite directions (shear), hues 160°, 185° and 300° | Correlation between frames 0 and 40 < 0.9 (it moves); no LED's hue falls outside 140–320° when lit |
| `lava_flow` | Slow advection (≤ 6 LEDs/s); crust where noise > 0.15 is near-black (≤ 0.04); cracks run crimson to gold | ≥ 30 % of LEDs ≤ 0.04 (crust); crack LEDs have R ≥ G ≥ B |
| `cyber_stream` | Magenta field advected −x, cyan field advected +x; turbulence (noise amplitude × 2) where both exceed 0.3 | Magenta mass moves left and cyan right over 20 frames (centroid shift sign) |
| `prism_river` | Hue = integrated phase + x/148·360°, OKLCh at fixed L 0.72, C 0.15; sub-pixel by computing at LED centres with a float phase | Adjacent-LED hue step ≤ 4°; chroma variance across LEDs < 0.002 |

- [ ] **Step 1: Write the failing tests**, one test per row above, each named `test_<mode>_<property>`. Example:

```python
def test_lava_flow_has_dark_crust_and_hot_cracks():
    frames = run(EFFECTS["lava_flow"](), 80, features=feat(energy=0.5, low=0.6))
    f = frames[-1]
    assert (f.max(axis=1) <= 0.04).mean() >= 0.30
    hot = f[f.max(axis=1) > 0.2]
    assert len(hot) and np.all(hot[:, 0] >= hot[:, 1]) and np.all(hot[:, 1] >= hot[:, 2])
```

- [ ] **Step 2: Run them and check they fail** (KeyError).
- [ ] **Step 3: Implement the six classes.**
- [ ] **Step 4: Run them and check they pass**, plus `tests/test_renderer.py`.
- [ ] **Step 5: Commit** `feat(fx): fluid-field river effects`

---

### Task 6: Flowing Rivers II — particles and drifts (6)

**Files:** `engine/fx_rivers.py`, `engine/renderer.py` (delete `vocal_stream`, `ambient_silk`, `ambient_nebula`, `ambient_waterfall` from `LEGACY_MODE_MAP`), `app.py` (stop special-casing `hardware_river`/`hardware_meteor` in `_render_mode` and the hardware-speed path), `tests/test_fx_rivers.py`

**Interfaces:** Consumes `Particles`, `tail_profile`, `splat`. Produces `vocal_stream`, `hardware_river`, `hardware_meteor`, `ambient_silk`, `ambient_nebula` and `ambient_waterfall`.

| Mode | Model | Pinned by test |
| --- | --- | --- |
| `vocal_stream` | A ribbon of 148 masses on springs (k = 120, damping = 6) driven at the centre by `features.vocal`; brightness = displacement | Vocal 0 → output max ≤ 0.05 after 2 s; a vocal step makes the bulge reach LED 30 from centre later than LED 5 (it propagates) |
| `hardware_river` | Three `noise1d` octaves advected at 20/33/51 LEDs/s; caustic sparkles spawned at rate `40·high` per second with 80 ms life | Sparkle count over 40 frames with high=1 is ≥ 5× that with high=0 |
| `hardware_meteor` | Up to 8 `Particles` falling toward LED 0 with drag 0.002 and tail `tail_profile(d, 18)` | Behind a lone meteor, intensities follow `(1 − d/18)^2.4` within 0.02; LEDs ahead of the head are exactly 0 |
| `ambient_silk` | Oklab interpolation between 4 palette stops drifting at 3 LEDs/s, ripples amplitude `0.06·flux` | Max ΔE (Oklab distance) between adjacent LEDs ≤ 0.03 |
| `ambient_nebula` | Indigo/violet noise at L ≤ 0.45 drifting ≤ 2 LEDs/s; a 150 ms white-blue star ignites on each new beat | Without beats, no LED's max channel exceeds 0.55; one beat makes one LED exceed 0.8 for 3–8 frames |
| `ambient_waterfall` | Particles spawned at LED 147 with gravity −220 LEDs/s² falling to LED 0, splashing 3–5 slow spray particles on impact; pine `#01796F`, emerald `#2ECC71`, spearmint `#98FF98` | Mean particle velocity is negative; spray appears in LEDs 0–12 within 1 s |

- [ ] Steps 1–5 follow Task 5's pattern. Commit `feat(fx): particle and drift river effects`.

---

### Task 7: Beat Reactive I — kinetic (6)

**Files:** `engine/fx_beat.py` (moves `BeatComets`, `HorseRace` and `AcousticFountain` here and rewrites them; `engine/effects.py` drops them; `MODE_PRESETS["beat"]` keys stay the same), `engine/renderer.py` (delete `dual_pingpong`, `chase`, `heartbeat` aliases if present), `tests/test_fx_beat.py`, `tests/test_effects.py` (move the existing comet/horse/fountain tests to `test_fx_beat.py` and update them where behaviour changes)

**Interfaces:** Produces `beat_comets`, `horse_race`, `acoustic_fountain`, `dual_pingpong`, `chase` and `heartbeat`. Every class baselines `features.beat_count` in `on_activate()`, as `BeatComets` does today.

| Mode | Model | Pinned by test |
| --- | --- | --- |
| `beat_comets` | As today, plus quadratic drag 0.004 (comets slow down) | Comet speed after 0.5 s < 70 % of launch speed; tail and gaps exactly 0 |
| `horse_race` | Runners of 5 LEDs on a stride of 21 (16 off between them), entering at LED 0 and leaving past 147; the lead LED of each runner is white (`min channel ≥ 0.9`); speed = `bpm/60 · 21` LEDs/s (one stride per beat; 18 LEDs/s when bpm = 0) | At integer phase: lit-run lengths are 5 and inner dark-run lengths are 16; at bpm 120 the phase advances 42 ± 1 LEDs in 1 s |
| `acoustic_fountain` | Two jets from LED 74 (one each way), particles launched at `60 + 140·low` LEDs/s against gravity 300 LEDs/s²; on falling back to the centre they splash 2 spray particles | With low=0 the frame is all 0 after 1 s; with low=1 the lit extent reaches ≥ 30 LEDs from centre and is symmetric within 3 LEDs |
| `dual_pingpong` | One packet; each new beat reverses its target end and launches it at `150 + 150·beat_strength` LEDs/s with drag; elastic bounce at the bumpers (restitution 0.6) | Two beats move the packet's centroid to opposite halves in turn |
| `chase` | Two comets on a ring; when comet 2 is within comet 1's tail (≤ 12 LEDs behind), it gains `+40 %` speed (drafting), relaxing with τ = 0.4 s | Starting 10 LEDs behind, the gap shrinks over 1 s; starting 40 behind, the gap is unchanged ± 1 |
| `heartbeat` | On each beat, two Gaussian displacement waves from the centre 180 ms apart (lub, then a dub at 0.6×), decaying with τ = 250 ms; deep red palette | Exactly two luminance peaks within 400 ms of one beat, the second 0.45–0.75 × the first |

- [ ] Steps 1–5 as in Task 5. Commit `feat(fx): kinetic beat effects`.

---

### Task 8: Beat Reactive II — envelopes and fields (6)

**Files:** `engine/fx_beat.py`, `engine/renderer.py` (delete only the `pulse` and `flow` aliases, since this task registers those ids; `dual_split` and `meteor_rain` keep their aliases until Tasks 9 and 10 register them; `beat` keeps routing to `beat_comets`), `tests/test_fx_beat.py`

**Interfaces:** Produces `pulse`, `vocal`, `flow`, `earthquake`, `spectrum` and `lofi`.

| Mode | Model | Pinned by test |
| --- | --- | --- |
| `pulse` | Full-strip palette flash; `ExpEnvelope(0.008, 0.190)` targeting `beat_strength` on each new beat, otherwise 0 | After one beat: frame 1 lum ≥ 0.55; lum at 190 ms ≈ e⁻¹ × peak ± 15 %; < 0.02 after 1 s |
| `vocal` | Gaussian bell at LED 73.5, σ = `10 + 40·vocal`, amplitude = `vocal` | Symmetric within 1e-6; width grows with vocal; all 0 at vocal 0 |
| `flow` | Travelling sine; spatial wavelength = 148 / max(1, round(bpm/30)) LEDs; phase speed = one wavelength per beat; dark troughs | At bpm 120: wavelength 37 LEDs ± 1; the crest moves 74 LEDs in 1 s ± 4 |
| `earthquake` | Compression wave from LED 0: density ρ(x, t) = 1 + A·sin(k(x − ct)) with `A = low`, c = 90 LEDs/s, rendered as brightness `low·ρ/2` | Low = 0 → all 0; with low = 1 a ring buffer of luminance shows motion toward +x |
| `spectrum` | R = AGC'd low, G = mid, B = high across the strip, with a 20-LED spatial ripple; rolling AGC uses the existing `DspEngine` bands, no new AGC | A low-only feature gives G = B = 0; mid-only gives R = B = 0 |
| `lofi` | Warm palette (2700 K–amber), brightness = 2nd-order low-pass (τ = 0.6 s) of energy, slow 0.2 Hz drift | Frame-to-frame lum change ≤ 0.01 under random energy noise; zero-mean input after 3 s has lum variance < 1e-4 |

- [ ] Steps 1–5. Commit `feat(fx): envelope and field beat effects`.

---

### Task 9: Beat Reactive III — affective, split, drops, strobe, autopilot (6)

**Files:** `engine/fx_beat.py` (moves `EmeraldWave` and `AffectiveField` here; `vibe_match` is the affective effect with chaos), `engine/renderer.py` (`MODE_PRESETS["affective"] = ["vibe_match"]`), `tests/test_fx_beat.py`

**Interfaces:** Consumes `FlashLimiter`. Produces `vibe_match`, `emerald_wave`, `dual_split`, `drop_storm`, `strobe` and `autopilot`. `AutoPilot` exposes `.current: str` (the effect key it is mainly showing) for the panel.

| Mode | Model | Pinned by test |
| --- | --- | --- |
| `vibe_match` | `AffectiveField` hue mapping; inertia: hue/L follow targets with τ = `1.5 − 1.0·(a+1)/2` s; chaos: noise amplitude × `(1 + 1.5·max(a, 0))` | Hue at (v=1, a=1) differs from (v=−1, a=−1) by ≥ 90°; mean frame-to-frame change is higher at a = 1 than a = −1 |
| `emerald_wave` | Unchanged class, moved | Existing tests still pass; speed rises with centroid |
| `dual_split` | LEDs 0–73: sub-bass envelope (`low`) on palette 0.25; LEDs 74–147: sparkle (random pixels lit with probability `0.3·max(vocal, high)`) on palette 0.75; 16-LED cosine crossfade over LEDs 66–81 | With low = 1, high = vocal = 0: LEDs 82–147 all 0; with low = 0: LEDs 0–65 all 0; weights at LEDs 66 and 81 are 1 and 0 |
| `drop_storm` | Tension = slow rise of energy over 4 s with flat flux; during tension brightness scales by `1 − 0.7·tension`; a drop (energy jump ≥ 0.35 within 250 ms after tension ≥ 0.5) fires strobe ripples through `FlashLimiter(3)` | A synthetic build then drop: lum during the build ≤ 0.35; ≥ 1 flash after the drop; ≤ 3 flashes in any 1 s window |
| `strobe` | White flash 30 ms on each beat with `beat_strength ≥ 0.3`, gated by `FlashLimiter(3)`; 0 otherwise | 8 beats/s for 2 s → at most 3 flashes in any 1 s window; flash frames are white, others 0 |
| `autopilot` | State machine over `{calm, groove, peak}` using 2 s means of flux and dynamic range (`crest`); calm → `lofi`, groove → `emerald_wave`, peak → `beat_comets`; state changes crossfade the two effects' frames over 1.5 s; at least 8 s dwell | Feeding calm then peak features switches `.current` once, after the dwell; during the switch the frame equals the linear blend within 1e-6 |

- [ ] Steps 1–5. Commit `feat(fx): affective, split, drop, strobe and autopilot effects`.

---

### Task 10: Ambient (10)

**Files:** `engine/fx_ambient.py`, `engine/renderer.py` (delete the `aurora`, `ocean`, `meteor_rain` aliases; set `AMBIENT_MODES` to the 10 ambient ids plus `ambient_silk`, `ambient_nebula` and `ambient_waterfall`), `engine/color.py` (`kelvin_to_rgb`), `tests/test_fx_ambient.py`, `tests/test_color.py`

**Interfaces:** Produces `solid`, `candle`, `breathe`, `sunset`, `aurora`, `rainbow_drift`, `ocean`, `cyberpunk`, `party_rainbow`, `meteor_rain`, and `engine.color.kelvin_to_rgb(kelvin: float) -> tuple[int, int, int]` (Tanner Helland fit, input clamped to 1000–40000 K).

| Mode | Model | Pinned by test |
| --- | --- | --- |
| `solid` | `scene.solid_rgb` on every LED, no audio, no time dependence | 100 frames are identical and equal `solid_rgb` |
| `candle` | 5 flame emitters, each a 1/f-noise intensity (0.55–1.0) and a colour from `kelvin_to_rgb(2200…2700)`; spatial falloff between emitters keeps ≥ 0.25 | All lit LEDs have R ≥ G > B; per-frame lum change ≤ 0.08; colour stays inside the 2200 K / 2700 K bounds |
| `breathe` | `(0.35 + 0.65·(0.5 − 0.5·cos 2π·0.1·t))` × deep red `(0.55, 0, 0)` | G and B exactly 0 on every frame; luminance period 10 s ± 0.2 |
| `sunset` | 60 s cycle through ember `#FF5A1F`, plum `#5B2A86`, rose `#E8628C` in Oklab with a spatial gradient | Adjacent LEDs ΔE ≤ 0.03; the frame at t = 0 differs from t = 30 s |
| `aurora` | Vertical curtains = sum of 3 noise layers, thresholded so ≥ 25 % of LEDs are 0 (negative space); jade `#00A86B`, violet `#8F00FF` | ≥ 25 % of LEDs exactly 0; lit hues within jade–violet |
| `rainbow_drift` | OKLCh hue = `x/148·360 + 6°/s·t`, L 0.7, C 0.14 | Chroma variance < 0.002; hue advances 60° ± 2 in 10 s |
| `ocean` | Abyssal swell, 0.05 Hz, through cobalt `#0047AB`, navy `#000080`, marine `#00B3B3` | Max channel ≤ 0.75; B ≥ R on every LED |
| `cyberpunk` | Damped oscillator (ζ = 0.2, f = 0.25 Hz) re-excited every 8 s, mixing hot pink `#FF1493` and laser cyan `#00FFFF` | The mix value's amplitude decays between kicks (peak 2 < peak 1) |
| `party_rainbow` | Running spectrum at 12 LEDs/s, hue gradient ≤ 2.5° per LED | Adjacent-LED hue step ≤ 2.5° |
| `meteor_rain` | Like `hardware_meteor`, with random speeds 20–90 LEDs/s, a random spawn interval of 0.3–1.5 s and tails `tail_profile(d, 12)` | Speeds of 50 spawned meteors span ≥ 50 LEDs/s; gaps between meteors are exactly 0 |

`kelvin_to_rgb` tests: `kelvin_to_rgb(6600)[0] == 255`; blue rises monotonically from 2000 to 6500 K; `kelvin_to_rgb(2400)[2] < 80`.

- [ ] Steps 1–5. Commit `feat(fx): ambient effects and kelvin colours`.

---

### Task 11: All-effects contract test and the last routing cleanup

**Files:**
- Create: `tests/test_fx_contract.py`
- Modify: `engine/renderer.py` (remove `LEGACY_MODE_MAP` entries left for the 40 ids; keep `ZoneBridge` only for ids outside the 40)
- Modify: `app.py` (remove 40-mode branches of `_render_mode` only if nothing else calls them; otherwise leave them unreachable and add a `# superseded by engine/fx_*` comment)

**Interfaces:** Consumes the panel mode ids parsed from `static/index.html` (as `tests/test_panel_a11y.py` parses them).

- [ ] **Step 1: Write the test.** Parametrise over the `data-mode` ids inside `#musicModesTabContent`, `#flowingModesTabContent` and `#ambientModesTabContent`.

```python
@pytest.mark.parametrize("mode", PANEL_MODES)
def test_every_panel_mode_has_its_own_effect(mode):
    assert mode in EFFECTS and resolve_preset(mode) == mode

@pytest.mark.parametrize("mode", PANEL_MODES)
def test_effect_contract(mode):
    e = EFFECTS[mode]()
    for f in run(e, 3, features=AudioFeatures.SILENT):                     # silence from frame 1
        assert f.shape == (148, 3) and f.dtype == np.float32 and np.isfinite(f).all()
        assert f.min() >= 0.0 and f.max() <= 1.0
    loud = feat(low=1, mid=1, high=1, energy=1, flux=1, beat_strength=1, vocal=1, bpm=128)
    stall = run(e, 1, dt=1.0, features=loud)[0]                              # one long frame
    assert np.isfinite(stall).all() and stall.max() <= 1.0
    e2 = EFFECTS[mode](); run(e2, 5, features=feat(beat_count=0)); e2.on_activate()
    burst = run(e2, 1, features=feat(beat_count=50))[0]                     # reactivation
    assert lum(burst) <= 0.95

@pytest.mark.parametrize("mode", PANEL_MODES)
def test_effect_is_fast_enough(mode):
    e = EFFECTS[mode](); fs = feat(energy=0.7, low=0.7, bpm=120, beat_count=0)
    t0 = time.perf_counter(); run(e, 200, features=lambda i: replace(fs, beat_count=i // 10))
    assert (time.perf_counter() - t0) / 200 < 0.0015
```

- [ ] **Step 2: Run it.** Expected: failures only for whatever Tasks 5–10 missed. Fix those in their modules.
- [ ] **Step 3: Remove the stale alias entries and run the whole suite.** Expected: all pass.
- [ ] **Step 4: Commit** `test(fx): contract test for every panel effect`

---

### Task 12: Pattern library keeps steady brightness

**Files:** `engine/renderer.py:236-240`, `tests/test_renderer.py`

**Interfaces:** `PatternRenderer.render(pid, dt, speed, swell)` keeps its signature; `Renderer` always passes `swell=1.0`.

- [ ] **Step 1: Write the failing test**

```python
def test_music_reactive_patterns_do_not_change_brightness():
    view = FakeView(mode="hw_pattern_12", hardware_music_reactive=True)
    r = make(view); levels = []
    for env in (0.0, 1.0, 0.0, 1.0):
        view.beat_envelope = env; levels.append(r.tick(1 / 40).astype(float).max())
    assert max(levels) - min(levels) <= 2        # dither only
```

- [ ] **Step 2: Run it and check it fails.**
- [ ] **Step 3: Pass `swell=1.0`** and delete the beat-envelope expression. The `hardware_speed` ramp in `app.py` already carries the music coupling.
- [ ] **Step 4: Run the renderer and pattern tests and check they pass.**
- [ ] **Step 5: Commit** `fix(patterns): keep IC patterns at steady brightness`

---

### Task 13: 300 ms power-off fade

**Files:** `engine/power.py:12,25`, `tests/test_power.py`

**Interfaces:** `OFF_PAYLOAD = {"on": False, "transition": 3}` (WLED transition units are 100 ms) and `PowerController(fade_wait=0.35)` by default. The capture stop/start, DDP pause and live handshake already match spec §3.5; check them with the tests below rather than rewriting them.

- [ ] **Step 1: Write the failing tests**

```python
def test_off_asks_wled_for_a_300ms_fade():
    pc, wled, *_ = make(); pc.request_off(); wait_for(lambda: pc.state == "off")
    assert {"on": False, "transition": 3} in wled.posts

def test_off_releases_live_within_half_a_second():
    pc, wled, *_ = make(fade_wait=None)      # use the default
    t0 = time.monotonic(); pc.request_off(); wait_for(lambda: pc.state == "off")
    assert time.monotonic() - t0 < 0.5

def test_off_idles_capture_and_on_restarts_it():
    pc, wled, capture, *_ = make(); pc.request_off(); wait_for(lambda: pc.state == "off")
    assert not capture.running
    pc.request_on(); wait_for(lambda: pc.state == "on")
    assert capture.running and {"lor": 0, "live": True} in wled.posts
```

Adapt `make()` to the helper names in `tests/test_power.py`.

- [ ] **Steps 2–5:** Run the tests and check they fail; change the two constants; run the tests and check they pass; commit `fix(power): fade off over 300 ms`.

---

### Task 14: WLED live preview

**Files:**
- Create: `engine/wled_bridge.py`, `tests/test_wled_bridge.py`
- Modify: `engine/runtime.py` (create `LivePreview`, start/stop it with `start()`/`shutdown()`, and choose the strip source), `app.py` (`WebStation._strip_b64` and the telemetry key `strip_kind`)

**Interfaces:**
- Produces:
  - `class LivePreview(fetch: Callable[[], dict | None], interval: float = 0.1)` runs a daemon thread polling while `active` is set.
  - `set_active(bool)`.
  - `latest() -> bytes | None` gives 444 RGB bytes, or None when stale (> 1 s old) or inactive.
  - `parse_live(payload: dict) -> bytes | None` takes `{"leds": ["RRGGBB", ...], "n": k}`, expands each entry to `k` LEDs, and pads or truncates to 148.
  - `stop()`.
  - Errors back off exponentially from 0.5 s to 5 s, with one warning logged per outage.
- `WledClient.get_live() -> dict | None` is added to `engine/transport.py` (GET `/json/live`, same timeout handling as `get_info`).
- Telemetry: `"strip"` (base64 or null) and a new `"strip_kind": "duty" | "wled"`. The runtime sets `engine.strip_source` to a function that returns `stream.latest_frame()` when streaming, and otherwise `preview.latest()` when a native effect is active and power is on.

- [ ] **Step 1: Write the failing tests**

```python
def test_parse_live_expands_and_pads():
    b = parse_live({"leds": ["FF0000", "00FF00"], "n": 2})
    assert len(b) == 444 and b[:12] == bytes([255,0,0,255,0,0,0,255,0,0,255,0])
    assert b[12:] == bytes(432)

def test_parse_live_rejects_garbage():
    assert parse_live({"leds": ["zz"]}) is None and parse_live({}) is None

def test_poller_serves_fresh_frames_only_while_active():
    lp = LivePreview(lambda: {"leds": ["0000FF"] * 148}, interval=0.01)
    assert lp.latest() is None
    lp.set_active(True); wait_for(lambda: lp.latest() is not None)
    lp.set_active(False); assert lp.latest() is None; lp.stop()

def test_unreachable_wled_returns_none_and_backs_off(caplog):
    calls = []
    lp = LivePreview(lambda: calls.append(1) or None, interval=0.01); lp.set_active(True)
    time.sleep(0.6); lp.stop()
    assert lp.latest() is None and len(calls) <= 3
    assert sum("live preview" in r.message for r in caplog.records) == 1

def test_telemetry_marks_wled_frames(runtime_with_native_fx):
    t = runtime_with_native_fx.station_telemetry()
    assert t["strip_kind"] == "wled" and t["strip"]
```

`runtime_with_native_fx` is a fixture in `tests/test_runtime.py` style: `_build` with a `FakeWled` whose `get_live` returns 148 blue LEDs and `engine.wled_native_fx = 212`, power on. Expose the telemetry dict through a small `WebStation.telemetry()` method if it is currently built inline.

- [ ] **Steps 2–5:** Run the tests and check they fail; implement; run the tests and check they pass; commit `feat(preview): mirror WLED's own effects on the panel strip`.

---

### Task 15: Panel tabs and live strip

**Files:** `static/app.js` (the tab handlers at about lines 444–486, plus `updateStripFrame`), `tests/test_panel_tabs.py`

**Interfaces:**
- Consumes the telemetry keys `strip` and `strip_kind` from Task 14.
- Tab handlers call only `setTab(...)`. When `strip_kind === "wled"`, `updateStripFrame` draws the bytes without the duty-to-display LUT and hides `#stripNote`. The note shows only when `strip` is null.

- [ ] **Step 1: Write the failing tests** (static checks, in the style of `tests/test_panel_a11y.py`)

```python
def _tab_handler(js, dom_key):
    start = js.index(f"this.dom.{dom_key}?.addEventListener('click'")
    return js[start:js.index("});", start)]

@pytest.mark.parametrize("key", ["tabMusic", "tabFlowing", "tabAppEffects", "tabWledEffects",
                                 "tabAmbient", "tabColors", "tabDynamics"])
def test_tab_clicks_only_switch_the_view(key):
    body = _tab_handler(JS, key)
    assert "setTab(" in body
    for forbidden in ("sendAction", "activateHardwarePattern", "activateWledEffect"):
        assert forbidden not in body

def test_wled_frames_skip_the_duty_lut():
    fn = JS[JS.index("updateStripFrame("):][:1500]
    assert "strip_kind" in fn and "'wled'" in fn
```

- [ ] **Step 2: Run them and check they fail.**
- [ ] **Step 3: Implement.** In the preview (`scratchpad`-style server or the real app), check that clicking each tab leaves the strip unchanged and that a native WLED effect shows a moving strip. Note the result in the commit body.
- [ ] **Step 4: Run them and check they pass**, plus `tests/test_panel_a11y.py`.
- [ ] **Step 5: Commit** `fix(panel): tabs only switch views; show WLED's own frames`

---

### Task 16: Colors tab — HSV wheel, CCT whites, swatches

**Files:** `static/index.html` (`#colorsTabContent`), `static/app.js`, `static/style.css`, `app.py` (`set_cct` action), `tests/test_panel_tabs.py`, `tests/test_runtime.py`

**Interfaces:**
- Consumes the existing `set_custom_color` action (`{action, r, g, b}` as `app.py:3365` reads it) and `kelvin_to_rgb` from Task 10.
- Produces:
  - The action `{"action": "set_cct", "kelvin": int}`, which sets `custom_color` to `kelvin_to_rgb(kelvin)` and the mode to `solid`.
  - DOM ids `#hsvWheel` (canvas, `role="slider"`, `aria-label="Hue and saturation"`, arrow keys move hue by 5° and saturation by 5 %), `#hsvValue` (range 0–100, labelled), `#hexInput` (labelled; accepts `#RRGGBB` or `RRGGBB` and rejects anything else with `aria-invalid="true"`), `#rgbR`/`#rgbG`/`#rgbB` (ranges 0–255, labelled), `.cct-btn[data-kelvin]` for 2400, 2700, 3500, 4000 and 6500, and `.swatch-btn[data-hex]`.
  - Swatch hex values (builder's call, matching the names): Cyberpunk Pink `#FF2E88`, Electric Cyan `#00E5FF`, Emerald Mint `#3EB489`, Golden Amber `#FFBF00`, Tokyo Violet `#7A3CFF`.
  - The wheel, hex and sliders stay in sync. Changes are sent at most every 50 ms while dragging, and once on release. The existing `#nativeColorPicker`, `#customColorHex` and `#customColorSwatch` are replaced; keep `#copyHexBadge`.

- [ ] **Step 1: Write the failing tests**

```python
def test_colors_tab_controls_exist_and_are_named():
    c = parsed()   # from test_panel_a11y
    ids = {a.get("id") for a in c.controls}
    assert {"hsvValue", "hexInput", "rgbR", "rgbG", "rgbB"} <= ids
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert re.search(r'<canvas id="hsvWheel"[^>]*role="slider"[^>]*aria-label=', html)
    assert sorted(map(int, re.findall(r'data-kelvin="(\d+)"', html))) == [2400, 2700, 3500, 4000, 6500]
    assert len(re.findall(r'class="swatch-btn"', html)) == 5

def test_set_cct_sets_a_warm_solid(runtime):
    runtime.engine.handle_action({"action": "set_cct", "kelvin": 2700})   # or the station's dispatcher
    assert runtime.engine.mode == "solid"
    r, g, b = runtime.engine.custom_color
    assert r == 255 and b < g < r
```

Use whichever dispatcher `app.py` exposes for websocket actions. If the actions are only inline in `websocket_handler`, first move the `if/elif` chain into a `MusicEngine.handle_action(msg)` method and keep the handler calling it. That move stays in this task.

- [ ] **Steps 2–5:** Run the tests and check they fail; implement; run the tests, the a11y tests and the whole suite and check they pass; commit `feat(panel): colour wheel, calibrated whites and swatches`.

---

### Task 17: Rebuild and hardware acceptance (manual)

- [ ] Run the whole suite: `.venv/Scripts/python -m pytest -q`. Expected: all pass.
- [ ] Rebuild `LUMINA.exe` with the project's existing build script (the one `tests/test_packaging.py` covers), then restart it.
- [ ] Check on the strip, and tick each item:
  - every effect in the three tabs looks distinct and has black gaps where the spec says so;
  - Rave Strobe never exceeds 3 flashes per second;
  - Deep Sleep Breathe shows no green or blue;
  - Off fades in about 0.3 s and On fades back in;
  - a reboot restores the last mode, colour, speed and WLED effect with no white flash;
  - a native WLED effect animates on the panel strip, and its colours match the real strip (this confirms the `/json/live` colour-space call, spec §6 call 10; if the panel looks too bright or washed out, apply the duty LUT to `wled` frames too);
  - tab clicks never change the lights.
- [ ] Commit any fixes found, then run `graphify update .`.
