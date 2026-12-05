# LUMINA Engine, Tray & Packaging Overhaul Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace LUMINA's single-colour render path with a true per-LED engine, and ship it as a Windows tray app with a fail-safe power switch, global hotkeys and a double-click executable.

**Architecture:** A new `engine/` package of pure, tested modules (colour, DSP, effects, patterns, frame finishing, transport, capture, power) replaces `WLEDController` and the Windows capture path. Rendering moves from the asyncio loop to its own 40 FPS thread, and blocking HTTP moves to a worker thread. `MusicEngine` stays the source of truth for mode, palette and emotion, so the web panel keeps working, and `tray_app.py` becomes the new entry point.

**Tech Stack:** Python 3.11, NumPy, `soundcard` (WASAPI loopback), aiohttp, pystray + Pillow, ctypes (Win32 hotkeys and suspend notifications), pytest, PyInstaller.

**Spec:** `docs/superpowers/specs/2026-11-05-lumina-overhaul-spec.md`

## Root Causes (from reading the code and querying the device)

Each of these has a task that fixes it and a test that pins the fix.

| Symptom | Cause | Evidence | Fixed in |
|---|---|---|---|
| Rivers and waves don't flow | Software modes render **one colour per frame**. The strip only ever gets `zone1_rgb` and `zone2_rgb`, so every "river" is a solid colour changing over time | `app.py:2276-2277`, `3094-3118` | Tasks 4, 9 |
| "Flowing green" is flat | 79 of 210 patterns have one colour. In the flow path `idx0` and `idx1` then hold the same colour, so #11 "Forward 6 Colors GN" renders solid green | `app.py:3073-3079`, `patterns_data.json` | Task 5 |
| Colour jumps as patterns loop | Phase wraps at 1.0 while runners have stride 21 or 18. `148 % 21 = 1` and `148 % 18 = 4` LEDs, so there's a visible seam every loop | `app.py:2950-2954` | Task 5 |
| Speed varies, motion jitters | Fixed per-frame phase steps with no `dt`, offsets truncated to whole LEDs, and blocking `urlopen` (up to 1 s) on the event loop. The device reported 34 FPS, not 40 | `app.py:2932`, `2950`, `2831-2836`; `/json/info` | Tasks 5, 9, 7 |
| Washed out or inconsistent colour | Gamma is applied 0, 1.7 or about 2.7 times depending on path, on top of RGB lerp. WLED's realtime gamma is off (`no-gc: true`), so LUMINA alone owns it | `app.py:2008-2012`, `2075`; `/cfg.json` | Tasks 1, 6 |
| Harsh cuts, and safety never reaches the strip | Zones copy `rendered` **before** the smoothing filter and the anti-strobe and circadian stage, so those only reach the web preview | `app.py:1998-2003` vs `2276` | Task 6 |
| Drops become a flat bar | Whole-strip white `drop` colour, plus WLED's power limiter: `maxpwr` is 2500 mA, full white is about 8.1 A at 55 mA per LED, and `pwr` read 2500 during a live snapshot. The limiter dims the entire strip | `app.py:1976`; `/json/info`, `/cfg.json` | Tasks 3, 4, 6 |
| Pattern modes too dim | Brightness applied twice: in the pixels and via WLED `bri` (`maxbri: false`, so `bri` applies to live data) | `app.py:2936`, `2847` | Tasks 5, 10 |
| Quiet music goes flat | One peak follower, and `vol_scale` is tied to rolling RMS | `app.py:1937` | Task 3 |

Not a cause: colour order. WLED is set to GRB (`order: 0`) and DDP takes RGB, so LUMINA must not reorder channels.

## Decisions Where This Plan Departs From the Spec

Please confirm these when you review the plan.

1. **Code lives in execution, not in this plan.** The plan pins signatures, tests and algorithms. Task implementers write the complete modules the spec asks for.
2. **`{"live": false}` is added after turn-off.** WLED's docs say `live: true` blanks the LEDs, ignores the realtime timeout, and that `{"live":false}` is "expected" when sending ends. Without it the strip stays locked in realtime mode.
3. **Tray "sliders" are stepped radio items.** pystray menus can't hold sliders. Continuous sliders stay in the web panel, which the tray opens. This also drops PySide6 and its large dependency footprint. The spec allows quick actions. In the same way, the tray's WLED mode cycles 10 curated native effects, and the full 220 stay in the web panel.
4. **"Sleep" means Windows suspend.** The spec names the state but doesn't define it. Suspend runs the off sequence and resume restores the previous state.
5. **Exit turns the lights off, then quits.** Exit releases the strip dark instead of leaving it on an old WLED effect.
6. **Anti-strobe is reimplemented.** The existing 70% brightness floor would erase the required black gaps. The new limiter scales the frame gain, so black stays exactly black.
7. **`app.py` is not fully dismantled.** Emotion, vibe, album art and the web station stay in place and only the output and Windows capture paths move. Splitting the rest adds risk with no visible gain, and can be a later plan.
8. **`soundcard` stays.** Loopback was tested on this PC with NumPy 2.4.6 and works. PyAudioWPatch would add a dependency and need native sample rates.

## Global Constraints

- 148 LEDs at `192.168.1.100`, DDP on UDP port 4048, 40 FPS. Frames go out as RGB; WLED converts to GRB.
- Gamma LUT uses γ = 2.4. Smoothing uses τ_att = 15 ms and τ_dec = 250 ms. Bands: Low 20-150 Hz, Mid 150-2500 Hz, High 2500-16000 Hz. Zones: Bass LEDs 0-73, Treble LEDs 74-147.
- Frame preparation stays under 3 ms for 148 LEDs. No per-pixel Python loops in any per-frame path.
- All motion integrates `dt` in seconds. Never advance by a fixed amount per frame.
- Pixels meant to be off are exactly `[0, 0, 0]` on the wire.
- Exact payloads: off `{"on": false, "transition": 7}`; on `{"on": true, "bri": saved_brightness, "transition": 5}`; resume `{"lor": 0, "live": true}`.
- `bri` stays in 1-255. WLED `bri` is the only master brightness; never multiply it into pixels.
- Don't change WLED's saved config, including `maxpwr`.
- Never block the audio or render thread on network I/O.
- Use `from engine.x import y`. `app.py` has local variables named `engine`, so never write `import engine`.
- Install only into the project `.venv`, never into global Python.
- Keep Linux and BLE paths working as they are. Only the Windows and WLED paths change. Win32-only imports stay inside functions or `sys.platform` guards.

## Review Focus

Inputs the spec implies but doesn't spell out. Each has a test in the task that owns the code.

1. **Default audio output changes while running** (the current default, a Bluetooth EMBERTON III, can sleep or disconnect): capture moves to the new device within about 2 s and doesn't die. Task 8.
2. **The ESP32 reboots or drops off Wi-Fi:** it boots at `bri` 128 and not live. LUMINA detects this and restores brightness and streaming, and the app never crashes or stalls. Task 10.
3. **Power toggled rapidly** (held hotkey, double clicks): the last request wins, with no stuck or half-open state. Task 10.
4. **Music pauses or capture stalls mid-song:** the strip decays to its idle look instead of freezing on the last frame. Task 9.
5. **A hotkey is already taken by another app:** LUMINA falls back to `Ctrl+Alt`, tells the user, and keeps running. Task 12.

---

### Task 1: Project scaffold and colour science

**Files:**
- Create: `requirements-windows.txt`, `pytest.ini`, `engine/__init__.py`, `engine/config.py`, `engine/color.py`
- Modify: `.gitignore` (add `.venv/`, `dist/`, `build/`, `*.log`; keep `*.spec` tracked if ignored)
- Test: `tests/test_color.py`

**Interfaces:**
- Produces `engine.config`: `NUM_LEDS=148`, `FPS=40`, `WLED_HOST="192.168.1.100"`, `DDP_PORT=4048`, `GAMMA=2.4`, `TAU_ATTACK_S=0.015`, `TAU_DECAY_S=0.250`, `BASS_LEDS=(0,73)`, `TREBLE_LEDS=(74,147)`, `LED_MA_FULL=55`, `POWER_BUDGET_MA=2300`
- Produces `engine.color`:
  - `GAMMA_LUT: np.ndarray` (uint8, shape 256), `apply_gamma(rgb_u8) -> np.ndarray`
  - `srgb_to_oklab(rgb)`, `oklab_to_srgb(lab)`, `oklab_to_oklch(lab)`, `oklch_to_oklab(lch)`, `oklch_to_srgb(L, C, h_rad) -> np.ndarray` (floats in `[0,1]`, shape `(...,3)`)
  - `hsv_to_rgb(h, s, v) -> np.ndarray`
  - `class GradientPalette(stops: list[tuple[float, tuple[int,int,int]]], cyclic: bool = True, size: int = 512)` with `sample(t: np.ndarray) -> np.ndarray` returning float32 `(n,3)` in perceptual `[0,1]`, and classmethod `from_legacy(palette: dict) -> GradientPalette`
  - `EMERALD: GradientPalette`, stops `(0,18,8)`, `(0,110,45)`, `(0,220,90)`, `(90,255,170)`

**Terms used throughout:** "perceptual" means sRGB-encoded float in `[0,1]`. Effects output perceptual values. The LUT then converts them to LED duty cycle. Never apply the LUT to values in linear light.

- [ ] **Step 1: Set up the repo and environment**

Update `.gitignore` first, so `.venv` is never committed.

```bash
git init
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt pystray pytest pyinstaller
.venv\Scripts\python -m pip freeze > requirements-windows.txt
```

`pytest.ini` sets `testpaths = tests`, `pythonpath = .`, and a `perf` marker. Commit the existing code first as the baseline: `git add -A && git commit -m "chore: baseline before overhaul"`.

Expected: `.venv\Scripts\python -m pytest --version` prints a version.

- [ ] **Step 2: Write the failing tests** in `tests/test_color.py`

```python
def test_gamma_lut_goldens():
    assert GAMMA_LUT.dtype == np.uint8 and GAMMA_LUT.shape == (256,)
    assert (GAMMA_LUT[0], GAMMA_LUT[1], GAMMA_LUT[128], GAMMA_LUT[255]) == (0, 0, 49, 255)
    assert np.all(np.diff(GAMMA_LUT.astype(int)) >= 0)

def test_oklab_reference_red_and_round_trip():
    assert np.allclose(srgb_to_oklab(np.array([1., 0., 0.])), [0.62796, 0.22486, 0.12585], atol=1e-3)
    rgb = np.random.default_rng(0).random((500, 3))
    assert np.allclose(oklab_to_srgb(srgb_to_oklab(rgb)), rgb, atol=1e-3)

def test_red_to_blue_takes_short_path_without_gray():
    p = GradientPalette([(0, (255,0,0)), (1, (0,0,255))], cyclic=False)
    r, g, b = p.sample(np.array([0.5]))[0]
    assert r > g and b > g                       # through magenta, not green
    assert oklab_to_oklch(srgb_to_oklab(np.array([r,g,b])))[1] >= 0.8 * 0.2577

def test_fade_to_black_keeps_hue():
    p = GradientPalette([(0, (0,220,90)), (1, (0,0,0))], cyclic=False)
    r, g, b = p.sample(np.array([0.5]))[0]
    assert g > 2 * r and g > 2 * b

def test_cyclic_palette_has_no_seam():
    s = EMERALD.sample(np.array([0.0, 0.9999]))
    assert np.abs(s[0] - s[1]).max() < 0.02
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `.venv\Scripts\python -m pytest tests/test_color.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'engine'`

- [ ] **Step 4: Implement `engine/config.py` and `engine/color.py`**

Use Björn Ottosson's published Oklab matrices. `GradientPalette` builds its table once at construction, interpolating in OKLCh along the shorter hue arc. When a stop has chroma below 0.01, use the other stop's hue. Keep colours in gamut by reducing chroma (8 bisection steps at build time only). `sample` is a vectorized table lookup with linear interpolation; cyclic palettes wrap and non-cyclic ones clamp. `from_legacy` builds a cyclic palette from the keys `dark, body, beat, peak, beat, body`.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `.venv\Scripts\python -m pytest tests/test_color.py -v`
Expected: all PASS

- [ ] **Step 6: Commit**

```bash
git add .gitignore pytest.ini requirements-windows.txt engine tests
git commit -m "feat(engine): add gamma LUT, Oklab/OKLCh and gradient palettes"
```

---

### Task 2: Motion primitives and gradient noise

**Files:**
- Create: `engine/motion.py`
- Test: `tests/test_motion.py`

**Interfaces:**
- Produces:
  - `class PhaseAccumulator(period: float = 2*math.pi, phase: float = 0.0)` with `advance(omega: float, dt: float) -> float` and attribute `phase`
  - `class AsymmetricSmoother(tau_attack=TAU_ATTACK_S, tau_decay=TAU_DECAY_S, value=0.0)` with `update(target: float, dt: float) -> float`
  - `ease_in_out_cubic(t) -> float | np.ndarray`
  - `noise1d(x: np.ndarray, seed: int = 0, period: int = 256) -> np.ndarray` in `[-1, 1]`

- [ ] **Step 1: Write the failing tests**

```python
def test_phase_is_frame_rate_independent():
    a, b = PhaseAccumulator(), PhaseAccumulator()
    for _ in range(40): a.advance(3.0, 1/40)
    for _ in range(20): b.advance(3.0, 1/20)
    assert a.phase == pytest.approx(b.phase, abs=1e-9)
    assert 0 <= a.phase < 2 * math.pi

def test_smoother_time_constants():
    s = AsymmetricSmoother()
    assert s.update(1.0, 0.015) == pytest.approx(1 - math.exp(-1), abs=1e-6)
    d = AsymmetricSmoother(value=1.0)
    assert d.update(0.0, 0.250) == pytest.approx(math.exp(-1), abs=1e-6)

def test_smoother_settles_same_at_any_hop():
    a, b = AsymmetricSmoother(), AsymmetricSmoother()
    for _ in range(40): a.update(1.0, 0.0025)
    for _ in range(2): b.update(1.0, 0.05)
    assert a.value == pytest.approx(b.value, abs=1e-6)

def test_noise_is_bounded_continuous_and_periodic():
    x = np.linspace(0, 512, 20001)
    n = noise1d(x)
    assert n.min() >= -1 and n.max() <= 1 and abs(n.mean()) < 0.1
    assert np.abs(np.diff(n)).max() < 0.05
    assert noise1d(np.array([3.3]))[0] == pytest.approx(noise1d(np.array([3.3 + 256]))[0])

def test_ease_endpoints():
    assert ease_in_out_cubic(0.0) == 0 and ease_in_out_cubic(1.0) == 1 and ease_in_out_cubic(0.5) == 0.5
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv\Scripts\python -m pytest tests/test_motion.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `engine/motion.py`**

Smoother: `alpha = 1 - exp(-dt / tau)`, where tau is attack when `target > value`. `noise1d` is Perlin gradient noise: a seeded gradient table of `period` entries, quintic fade `6t⁵-15t⁴+10t³`, and output scaled to fill `[-1,1]`. It's fully vectorized.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv\Scripts\python -m pytest tests/test_motion.py -v`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add engine/motion.py tests/test_motion.py
git commit -m "feat(engine): add dt-based phase, asymmetric smoothing and Perlin noise"
```

---

### Task 3: DSP with multi-band AGC

**Files:**
- Create: `engine/dsp.py`
- Test: `tests/test_dsp.py` (with synthetic signal helpers `tone()` and `kicks(rate_hz, dbfs)`)

**Interfaces:**
- Consumes: `AsymmetricSmoother`
- Produces:
  - `@dataclass(frozen=True) class AudioFeatures`: `low, mid, high, energy, centroid, flux, crest, beat_strength: float`, `beat_count: int`, `is_silent: bool`, with class attribute `AudioFeatures.SILENT`
  - `class DspEngine(sample_rate: int = 44100, fft_size: int = 2048)`: `process(samples: np.ndarray) -> AudioFeatures` (mono float32 hop of any length, `dt = len(samples)/sample_rate`), `sensitivity: float` attribute (default 1.0), `latest: AudioFeatures`
- `beat_count` only ever increases. The renderer counts beats by difference, so a beat between two frames can't be lost.

- [ ] **Step 1: Write the failing tests**

Run each case hop by hop with 1024-sample hops.

```python
def test_kicks_keep_contrast_at_full_scale():            # no whiteout on drops
    lows = run(kicks(rate_hz=2, dbfs=0), seconds=10).low[-200:]
    assert lows.mean() < 0.75 and lows.min() < 0.35 and lows.max() > 0.8

def test_quiet_and_loud_music_look_the_same():           # -40 dB holds contrast
    q = run(kicks(2, -40), 10).low[-200:]
    l = run(kicks(2, 0), 10).low[-200:]
    assert abs(q.mean() - l.mean()) < 0.10 and q.max() > 0.8

def test_sustained_drone_neither_whites_out_nor_dies():
    assert 0.35 < run(tone(80, -30), 60).low[-1] < 0.65

def test_silence_decays_and_flags():
    f = run_then_silence(kicks(2, 0), 5, silence=1.0)
    assert max(f.low, f.mid, f.high) < 0.02 and f.is_silent

def test_below_gate_reads_as_silence():
    assert run(tone(80, -75), 5).low[-1] < 0.02

def test_band_routing():
    assert run(tone(80, -20), 2).low[-1] > 3 * max_of(run(tone(80, -20), 2), "high")
    assert run(tone(6000, -20), 2).high[-1] > 3 * max_of(run(tone(6000, -20), 2), "low")

def test_centroid_maps_log():
    assert run(tone(200, -20), 1).centroid[-1] < 0.2
    assert run(tone(6000, -20), 1).centroid[-1] > 0.8

def test_beats_counted_at_any_level():
    for db in (0, -40):
        assert 18 <= run(kicks(2, db), 10).beat_count[-1] <= 22

def test_sensitivity_monotonic_and_keeps_silence():
    # Same kicks at 0.6 / 1.0 / 2.2: mean low strictly increases; silence stays below 0.02 at 2.2.

@pytest.mark.parametrize("sr", [44100, 48000])
def test_bands_follow_sample_rate(sr): ...               # 80 Hz tone lands in low at both rates
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv\Scripts\python -m pytest tests/test_dsp.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `engine/dsp.py`**

Hann-windowed `rfft` over a preallocated ring of `fft_size` samples. Per band, working in dBFS so level is independent of loudness:

```text
db     = 20*log10(band_rms + 1e-9)
peak   = db if db > peak else peak - 3.0*dt              # dB per second
floor += (db - floor) * (1 - exp(-dt / (0.5 if db < floor else 8.0)))
floor  = min(floor, peak - 6.0)
span   = max(peak - floor, 12.0)
raw    = clip((db - floor) / span, 0, 1)
raw    = 0 if peak < -70 else raw                        # noise gate
crest_norm = clip((crest_db - 3) / 15, 0, 1)             # crest_db = peak_fast - slow_rms
level  = raw ** (1 + 1.5*(1 - crest_norm))               # compressed masters get more contrast
level  = level ** (1 / sensitivity)
```

Smooth the result with `AsymmetricSmoother`. `energy = 0.5*low + 0.3*mid + 0.2*high`. `flux` is the positive magnitude-spectrum change divided by total magnitude, the same formula as `app.py` uses. `crest` is `crest_norm`. `centroid = clip(log2(c/150) / log2(8000/150), 0, 1)`, holding the last value during silence. Count a beat when the rise in low-band `raw` exceeds 0.25 and at least 120 ms has passed since the last beat. `is_silent` means RMS has stayed below 1e-4 for 0.5 s. The constants are starting values; the tests are the contract.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv\Scripts\python -m pytest tests/test_dsp.py -v`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add engine/dsp.py tests/test_dsp.py
git commit -m "feat(engine): add multi-band AGC with noise floor, crest and beat tracking"
```

---

### Task 4: Spatial effects

**Files:**
- Create: `engine/effects.py`
- Test: `tests/test_effects.py`

**Interfaces:**
- Consumes: `GradientPalette`, `EMERALD`, `oklch_to_srgb`, `PhaseAccumulator`, `noise1d`, `AudioFeatures`
- Produces:
  - `@dataclass class Scene`: `dt: float, t: float, features: AudioFeatures, palette: GradientPalette, valence: float = 0.0, arousal: float = 0.0, speed: float = 1.0`
  - `class Effect` with `name: str`, `encoded: bool = False`, `render(scene: Scene) -> np.ndarray` (float32 `(148,3)`, perceptual `[0,1]`)
  - Effects: `EmeraldWave`, `FlowingRiver(palette_override: GradientPalette | None = None)`, `BeatComets`, `HorseRace`, `AcousticFountain`, `AffectiveField`
  - Registry `EFFECTS: dict[str, Callable[[], Effect]]`, with keys `emerald_wave, flowing_river, beat_comets, horse_race, acoustic_fountain, affective_field`

- [ ] **Step 1: Write the failing tests**

```python
def test_emerald_looks_green():
    f = frames(EmeraldWave(), centroid=0.5, energy=0.7, n=80)[-1]
    r, g, b = f.mean(axis=0)
    assert g >= 2 * max(r, b)

def test_emerald_flows_with_speed_tied_to_centroid():
    slow = mean_lag(EmeraldWave(), centroid=0.2)   # cross-correlation, frames 0.1 s apart
    fast = mean_lag(EmeraldWave(), centroid=0.9)
    assert slow > 0 and fast >= 1.5 * slow

def test_emerald_motion_is_frame_rate_independent():
    a = render_at(EmeraldWave(), seconds=2, fps=40)
    b = render_at(EmeraldWave(), seconds=2, fps=20)
    assert np.abs(a - b).max() < 0.02

def test_comets_keep_black_gaps_under_constant_beats():
    for f in comets_with_a_beat_every_frame(n=100, energy=1.0):
        assert (f.max(axis=1) == 0).mean() >= 0.30

def test_comet_tails_end_in_exact_black():
    assert frames_after_last_beat(BeatComets(), seconds=5)[-1].max() == 0

def test_comet_head_is_brightest_and_unsmeared():
    # One comet: head is the maximum, tail decreases monotonically behind it,
    # and tail hue stays within 10 degrees of head hue.

def test_horse_race_gaps_are_exact_black():
    for f in frames(HorseRace(), low=1.0, n=200):
        assert (f.max(axis=1) == 0).mean() >= 0.55

def test_horse_race_has_no_seam():
    e = HorseRace(); e.phase.phase = 10.0; a = e.draw()
    e.phase.phase = 10.0 + NUM_LEDS; b = e.draw()
    assert np.allclose(a, b)

def test_fountain_zones_follow_their_bands():
    f = frame(AcousticFountain(), low=1.0, high=0.0)
    assert f[0:30].max() > 0.5 and f[120:148].max() == 0
    g = frame(AcousticFountain(), low=0.0, high=1.0)
    assert g[118:148].max() > 0.5 and g[0:30].max() == 0

def test_fountain_crossover_is_smooth():
    f = frame(AcousticFountain(), low=1.0, high=1.0)
    assert np.abs(np.diff(f[60:88], axis=0)).max() < 0.2

def test_fountain_stays_dark_at_rest():
    assert frame(AcousticFountain(), low=0.0, high=0.0).max() == 0

def test_affective_hue_is_continuous_across_valence_zero():
    a = frame(AffectiveField(), valence=-0.01, arousal=0.5)
    b = frame(AffectiveField(), valence=+0.01, arousal=0.5)
    assert np.abs(a - b).max() < 0.05

def test_affective_quadrants_read_warm_and_cool():
    warm = frame(AffectiveField(), valence=0.8, arousal=0.8).mean(axis=0)
    cool = frame(AffectiveField(), valence=-0.8, arousal=-0.8).mean(axis=0)
    assert warm[0] > warm[2] and cool[2] > cool[0]

@pytest.mark.parametrize("name", sorted(EFFECTS))
def test_effect_contract(name):
    f = frame(EFFECTS[name]())
    assert f.shape == (148, 3) and f.dtype == np.float32
    assert np.isfinite(f).all() and f.min() >= 0 and f.max() <= 1
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv\Scripts\python -m pytest tests/test_effects.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `engine/effects.py`**

Precompute index arrays at module level and reuse them each frame. Effect parameters the tests don't determine:

- **EmeraldWave / FlowingRiver:** advection of a noise field: `u(x,t) = noise1d(x/18 - φ) + 0.5*noise1d(x/7 - 1.7φ + 40)`, where `φ` comes from a `PhaseAccumulator(period=256)` driven by `v = (4 + 28*centroid + 16*energy) * speed` LEDs per second, divided by 18 to get cells per second. Colour comes from the palette at `0.5 + 0.5*u`. Brightness is `smoothstep(-0.2, 0.5, u) * (0.25 + 0.75*energy)`, so troughs reach true dark. EmeraldWave always uses `EMERALD`.
- **BeatComets:** at most 6 comets, spawned for each new `beat_count`, starting at a random end and travelling inward at `(60 + 120*strength)*speed` LEDs per second. Each comet keeps one palette colour. The tail is `exp(-d/5)`, cut to exact 0 below `1/64` or beyond 15 LEDs. The head is antialiased across 2 LEDs. Overlaps combine with `np.maximum`, never by adding.
- **HorseRace:** 7 runners with stride `148/7`, each 5 LEDs long, with fractional-LED antialiased edges. `PhaseAccumulator(period=148)` driven by `(18 + 60*low)*speed` LEDs per second. Colour for runner `i` is `palette.sample(i/7)`. Expose `.phase` and `.draw()`.
- **AcousticFountain:** bass rises from LED 0 toward 73 with height `low`; treble rises from LED 147 toward 74 with height `high`. Jet tips use a cosine falloff. The bridge is LEDs 66-81 with `w = 0.5*(1+cos(π*t))`. Bass uses `palette.sample(0.25)`, treble `palette.sample(0.75)`.
- **AffectiveField:** hue comes from the circumplex angle `atan2(arousal, valence)` by circular interpolation between anchors: 45°→80° (gold), 135°→330° (magenta), 225°→260° (blue), 315°→170° (teal). `C = 0.06 + 0.11*magnitude`. Add aurora motion from `noise1d`, and render per pixel with `oklch_to_srgb`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv\Scripts\python -m pytest tests/test_effects.py -v`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add engine/effects.py tests/test_effects.py
git commit -m "feat(engine): add emerald wave, comets, horse race, fountain and affective field"
```

---

### Task 5: Vectorized 210-pattern renderer

**Files:**
- Create: `engine/patterns.py`
- Test: `tests/test_patterns.py`

**Interfaces:**
- Consumes: `PhaseAccumulator`, `GradientPalette`, `noise1d`
- Produces: `class PatternRenderer(patterns: list[dict])`, with classmethod `default()` that loads `static/patterns_data.json` relative to the project root, and `render(pid: int, dt: float, speed: int, swell: float) -> np.ndarray` (float32 `(148,3)` perceptual). `speed` is the existing 1-100 scale, where 50 means 71 LEDs per second (the old `0.012` per frame × 40 FPS × 148). Pixels never include master brightness.

- [ ] **Step 1: Write the failing tests**

```python
ALL_IDS = [p["id"] for p in json.load(open("static/patterns_data.json", encoding="utf-8"))]

def test_single_colour_flow_visibly_moves():              # the #11 flat green bug
    r = PatternRenderer.default()
    frames = [r.render(11, 0.025, 50, 1.0) for _ in range(40)]
    f = frames[-1]
    assert f[:, 1].max() > 2 * max(f[:, 0].max(), f[:, 2].max())    # green
    assert f[:, 1].std() > 0.1                                       # not a flat bar
    assert np.abs(frames[0] - frames[-1]).max() > 0.1                # moving

def test_no_seam_at_loop_boundary():
    # For every chase and horse-race pid: stepping across the loop wrap changes
    # no pixel more than a normal step of the same size does.

def test_speed_is_frame_rate_independent():
    a = run(pid=123, seconds=2, fps=40); b = run(pid=123, seconds=2, fps=20)
    assert np.abs(a - b).max() < 0.03

def test_horse_race_gaps_are_black_without_background():
    # For a Horse Race pid whose name has no " ON ": at least 50% of pixels exactly 0.

def test_background_patterns_keep_their_background():
    # For a pid whose name has " ON ": no pixel is exactly 0.

@pytest.mark.parametrize("pid", ALL_IDS)
def test_every_pattern_renders(pid):
    f = PatternRenderer.default().render(pid, 0.025, 50, 1.0)
    assert f.shape == (148, 3) and np.isfinite(f).all() and 0 <= f.min() and f.max() <= 1
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv\Scripts\python -m pytest tests/test_patterns.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `engine/patterns.py`**

Port the eleven categories in `app.py:2945-3081` to array operations, keeping each category's look and direction: Horse Race and Color Runs & Chases, Trailing, Follow Spot & Flutter, Curtains & Splits, Swabs, Strobe/Hop/Gradual, and the flow default (Dreaming, Multi-Color, Streaming, Flows & Waves). Track phase in LEDs. Each chase wraps at `stride × n_colours` instead of 1.0, which removes the seam. Use fractional positions, not truncation. Flow colours are sampled from a cached cyclic `GradientPalette`, so stops blend in OKLCh. A single-colour flow gets a moving brightness wave `0.15 + 0.85*(0.5+0.5*cos(2π*(x/37 - phase)))`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv\Scripts\python -m pytest tests/test_patterns.py -v`
Expected: all PASS (210 parametrized plus behaviours)

- [ ] **Step 5: Commit**

```bash
git add engine/patterns.py tests/test_patterns.py
git commit -m "feat(engine): vectorize 210 patterns, fix single-colour flow and loop seams"
```

---

### Task 6: Frame finisher (safety, dithering, gamma, power budget)

**Files:**
- Create: `engine/pipeline.py`
- Test: `tests/test_pipeline.py`

**Interfaces:**
- Consumes: `GAMMA_LUT`, `ease_in_out_cubic`, config constants
- Produces: `class FrameFinisher(dither: bool = True, circadian: bool = True)`:
  - `finish(frame: np.ndarray, dt: float, hour: int | None = None, encoded: bool = False) -> np.ndarray` (uint8 `(148,3)`)
  - `start_fade_in(seconds: float = 0.5)`, `fade_gain: float`
  - Status attributes with the names the web telemetry reads: `anti_strobe_active: bool`, `circadian_active: bool`, `melanopic_attenuation: float`
  - `estimate_ma(frame_u8) -> float`, staticmethod: `sum(channels)/255 * 55/3 + 148`

Order in `finish`: fade gain → flash limiter → circadian → gamma with dither (both skipped when `encoded`) → power budget.

- [ ] **Step 1: Write the failing tests**

```python
def test_black_stays_exact_black():
    f = np.zeros((148, 3), np.float32); f[:10] = 0.8
    out = FrameFinisher().finish(f, 0.025, hour=12)
    assert (out[10:] == 0).all()

def test_gamma_matches_lut_without_dither():
    f = np.full((148, 3), 128/255, np.float32)
    assert (FrameFinisher(dither=False).finish(f, 0.025, hour=12) == 49).all()

def test_dither_averages_to_target_and_leaves_darks_alone():
    # Value mapping to duty 48.5: the mean over 64 frames is within 0.5 of 48.5.
    # Value mapping below duty 2.0: output never toggles between frames.

def test_power_budget_scales_white_and_keeps_contrast():
    f = np.ones((148, 3), np.float32); f[::2] = 0
    out = FrameFinisher(dither=False).finish(f, 0.025, hour=12)
    assert FrameFinisher.estimate_ma(out) <= POWER_BUDGET_MA
    assert (out[::2] == 0).all()
    full = np.ones((148, 3), np.float32)
    assert FrameFinisher.estimate_ma(FrameFinisher(dither=False).finish(full, 0.025, hour=12)) <= POWER_BUDGET_MA

def test_small_frames_are_not_scaled():
    # A frame under budget passes through at full LUT value.

def test_flash_limiter_caps_full_strip_strobe():
    # 8 Hz full-strip square wave for 3 s at 40 FPS. After the first second, opposing
    # mean-luminance swings over 10% number at most 3 per second, and anti_strobe_active is True.

def test_flash_limiter_ignores_moving_comets_and_keeps_black():
    # A 15-LED comet moving at 8 Hz never triggers the limiter. Off pixels stay exactly 0 while limiting.

def test_circadian_shifts_at_night_only():
    # hour=22: blue x0.45, green x0.92, red x1.08 applied, circadian_active True. hour=12: unchanged.
    # hour=20 and hour=5 active; hour=6 inactive (matches existing behaviour).

def test_fade_in_rises_smoothly_from_black():
    # start_fade_in(0.5): gains over 20 frames rise monotonically from 0 to 1 with cubic easing.

def test_encoded_frames_skip_gamma():
    # encoded=True keeps values except for power budget and circadian.

@pytest.mark.perf
def test_full_pipeline_under_3ms():
    # Every effect, and pattern ids from each category, plus finish(), for 400 frames:
    # the 99th percentile of (render + finish) is below 3.0 ms.
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv\Scripts\python -m pytest tests/test_pipeline.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `engine/pipeline.py`**

- **Flash limiter:** Track mean luminance per frame. Record a flash on each opposing swing over 10%. When more than 3 flashes fall in a 1 s window, scale the frame's gain so its mean moves at most 10% from the previous output. Gain scaling keeps black at exactly 0.
- **Dither:** Interpolate a 256-entry float gamma table, add per-pixel carried error, and round. Pixels with target duty below 2.0 bypass dither and take the rounded LUT value, because 40 Hz flicker shows most in dark scenes.
- **Power budget:** If `estimate_ma > POWER_BUDGET_MA`, scale all channels linearly to fit. This stays below WLED's 2500 mA limit, so the device limiter doesn't engage on its own timing.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv\Scripts\python -m pytest tests/test_pipeline.py -v`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add engine/pipeline.py tests/test_pipeline.py
git commit -m "feat(engine): add frame finisher with safety, dithering, LUT and power budget"
```

---

### Task 7: DDP transport and WLED client

**Files:**
- Create: `engine/transport.py`
- Test: `tests/test_transport.py` (real UDP socket and `http.server` on localhost)

**Interfaces:**
- Produces:
  - `class DdpSender(host=WLED_HOST, port=DDP_PORT)`: `send(frame_u8: np.ndarray) -> bool`, `send_black() -> bool`, `errors: int`, `close()`
  - `class WledClient(host=WLED_HOST, timeout=1.0)`: `post_state(payload: dict) -> bool` and `get_info() -> dict | None`, which never raise; `post_async(key: str, payload: dict)`, a queued send where a newer payload with the same key replaces an unsent older one; `stop()`

- [ ] **Step 1: Write the failing tests**

```python
def test_ddp_golden_header_and_length():
    data = send_and_capture(np.zeros((148, 3), np.uint8))
    assert len(data) == 454
    assert data[:10] == bytes([0x41, 0x01, 0x0B, 0x01, 0, 0, 0, 0, 0x01, 0xBC])

def test_ddp_pixels_are_rgb_not_reordered():
    f = np.zeros((148, 3), np.uint8); f[0] = (10, 20, 30)
    assert send_and_capture(f)[10:13] == bytes([10, 20, 30])

def test_sequence_cycles_1_to_15_and_skips_zero():
    assert [capture_seq() for _ in range(16)][:16] == [*range(1, 16), 1]

def test_send_survives_network_errors():
    s = DdpSender(host="256.256.256.256")
    assert s.send(np.zeros((148, 3), np.uint8)) is False and s.errors == 1

def test_post_state_sends_exact_json(fake_wled):
    assert WledClient(fake_wled.host).post_state({"on": False, "transition": 7}) is True
    assert fake_wled.requests == [("/json/state", {"on": False, "transition": 7})]

def test_client_returns_false_on_timeout_and_refusal(): ...

def test_post_async_coalesces_and_never_blocks(slow_wled):
    # Against a device that takes 500 ms, 50 post_async("bri", ...) calls return within 5 ms in total.
    # The device receives at most 3 requests, and the last has the final value.
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv\Scripts\python -m pytest tests/test_transport.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `engine/transport.py`**

The header is flags `0x41`, seq 1-15, type `0x0B` (RGB24), dest `0x01`, offset 0, length big-endian. Use a preallocated `bytearray` so the send path doesn't allocate per frame. Use a non-blocking socket and catch `OSError`. `WledClient` uses `urllib` with one daemon worker thread for async posts.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv\Scripts\python -m pytest tests/test_transport.py -v`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add engine/transport.py tests/test_transport.py
git commit -m "feat(engine): add DDP sender and non-blocking WLED client"
```

---

### Task 8: WASAPI loopback capture

**Files:**
- Create: `engine/audio.py`
- Test: `tests/test_audio.py` (fake backend, no sound hardware)

**Interfaces:**
- Produces:
  - `class SoundcardBackend`: `default_device_name() -> str`, `open(name, rate, block) -> ContextManager[Recorder]`, where `Recorder.record(n) -> np.ndarray` (imports `soundcard` lazily)
  - `class LoopbackCapture(on_block: Callable[[np.ndarray], None], backend=None, rate=44100, block=1024, device_check_s=2.0)`: `start()`, `stop(timeout=1.0) -> bool`, `running: bool`, `device_name: str | None`, `underruns: int`, `restarts: int`

- [ ] **Step 1: Write the failing tests**

```python
def test_delivers_mono_float32_blocks(): ...

def test_stop_detaches_and_ends_callbacks():
    c = start_with(FakeBackend()); assert c.stop() is True
    n = delivered(); time.sleep(0.1); assert delivered() == n and not c.running

def test_stop_survives_a_wedged_driver():
    c = start_with(FakeBackend(record_blocks_forever=True))
    t = time.monotonic(); assert c.stop(timeout=0.2) is False
    assert time.monotonic() - t < 0.5
    release_the_driver()
    assert no_more_callbacks()                      # abandoned thread can't deliver

def test_restart_uses_current_default_device():
    b = FakeBackend(device="A"); c = start_with(b); c.stop()
    b.device = "B"; c.start()
    assert_soon(lambda: c.device_name == "B")

def test_follows_default_device_change_while_running():      # Review Focus 1
    b = FakeBackend(device="EMBERTON"); c = start_with(b, device_check_s=0.05)
    b.device = "Laptop"
    assert_soon(lambda: c.device_name == "Laptop" and delivered_since_change() > 0)

def test_recovers_when_device_disappears():
    b = FakeBackend(raise_on_record=OSError("device invalidated"))
    c = start_with(b, device_check_s=0.05); b.heal()
    assert_soon(lambda: delivered() > 0 and c.restarts >= 1)

def test_no_device_at_startup_does_not_crash(): ...

def test_callback_exception_does_not_kill_capture(): ...

def test_discontinuity_warning_counts_as_underrun():
    # Emitting soundcard's SoundcardRuntimeWarning increments underruns.
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv\Scripts\python -m pytest tests/test_audio.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `engine/audio.py`**

Each `start()` creates a new generation token, and a thread delivers only while its token is current, so an abandoned thread can't deliver. Check the default device every `device_check_s`. Retry failures every 2 s. Count discontinuities by wrapping `warnings.showwarning` once, for `SoundcardRuntimeWarning` only. Pass `blocksize=block` to the recorder. Set the thread to `THREAD_PRIORITY_ABOVE_NORMAL` on Windows via ctypes.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv\Scripts\python -m pytest tests/test_audio.py -v`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add engine/audio.py tests/test_audio.py
git commit -m "feat(engine): add detachable WASAPI capture that follows device changes"
```

---

### Task 9: Renderer, presets and the 40 FPS stream loop

**Files:**
- Create: `engine/renderer.py`
- Test: `tests/test_renderer.py`

**Interfaces:**
- Consumes: everything from Tasks 3-7. Reads a `MusicEngine`-shaped object through these attributes only: `mode`, `get_effective_mode()`, `palette`, `palette_key`, `speed_multiplier`, `sensitivity`, `master_brightness`, `idle_behavior`, `hardware_pattern_idx`, `hardware_speed`, `hardware_music_reactive`, `beat_envelope`, `wled_native_fx`, `wled_native_speed`, `wled_native_intensity`, `wled_native_pal`, `mer.valence`, `mer.arousal`, `zone1_rgb`, `zone2_rgb`
- Produces:
  - `MODE_PRESETS: dict[str, list[str]]`: `"beat": ["beat_comets","horse_race","acoustic_fountain"]`, `"affective": ["affective_field"]`, `"rivers": ["emerald_wave","flowing_river","flowing_river:ocean","flowing_river:lava"]`
  - `NATIVE_PRESETS: list[tuple[int, str]]`: `(9,"Rainbow"),(63,"Pride 2015"),(67,"Colorwaves"),(38,"Aurora"),(66,"Fire 2012"),(76,"Meteor"),(79,"Ripple"),(80,"Twinklefox"),(75,"Lake"),(70,"Noise 1")`
  - `LEGACY_MODE_MAP: dict[str, str]`: `flow, liquid_flow, prism_river, vocal_stream, ambient_silk → flowing_river`; `ocean, ocean_swell → flowing_river:ocean`; `lava_flow → flowing_river:lava`; `ambient_waterfall → emerald_wave`; `aurora, aurora_river, ambient_nebula → affective_field`; `dual_split → acoustic_fountain`; `pulse, beat, meteor_rain → beat_comets`. Modes not listed, including `solid`, use `ZoneBridge`.
  - `class ZoneBridge(Effect)` with `encoded = True`: draws `zone1_rgb` and `zone2_rgb` with the cosine bridge, so solid, test-colour and remaining legacy modes still work
  - `class Renderer(engine_view, dsp: DspEngine, patterns: PatternRenderer, finisher: FrameFinisher)`: `tick(dt: float) -> np.ndarray | None`, which returns uint8 `(148,3)`, or `None` when a native WLED effect is active
  - `class StreamLoop(renderer, sender, clock=time.perf_counter)`: `start()`, `pause()`, `resume()`, `stop()`, `paused: bool`, `stats() -> dict` with `fps, p99_ms, late_frames`

- [ ] **Step 1: Write the failing tests**

```python
def test_path_priority_native_then_pattern_then_effect(): ...

def test_every_ui_mode_resolves():
    modes = re.findall(r'data-mode="([a-z_0-9]+)"', open("static/index.html", encoding="utf-8").read())
    for m in modes:
        assert tick_with(mode=m) is not None or is_native(m)

def test_native_presets_exist_in_effect_list():
    names = {e["id"]: e["name"] for e in json.load(open("static/wled_effects.json", encoding="utf-8"))["effects"]}
    for fx, name in NATIVE_PRESETS:
        assert names[fx] == name

def test_preset_switch_crossfades():
    # Over 400 ms after a preset change, max per-frame pixel change is under half the hard-cut change.

def test_no_beat_lost_between_frames():
    # beat_count jumping by 2 between ticks spawns 2 comets.

def test_pattern_frames_do_not_include_master_brightness():
    # Same output at master_brightness 0.2 and 1.0.

def test_paused_or_silent_music_decays_instead_of_freezing():    # Review Focus 4
    # After loud frames, dsp output goes SILENT with idle_behavior="off":
    # the frame is exactly black within 3 s and there is no sudden cut.

def test_stalled_capture_counts_as_silence():                    # Review Focus 4
    # No on_block calls for 300 ms: tick feeds silence to the features anyway.

def test_idle_breathe_is_dim_and_alive():
    # idle_behavior="breathe": max below 0.2, nonzero, changes over time.

def test_palette_rebuilds_only_when_contents_change():
    # Same contents: same GradientPalette object. Album colours changed: new palette.

def test_sensitivity_flows_to_dsp(): ...

def test_stream_loop_holds_40fps():
    # Real 1 s run with fake sender: 38 to 42 frames sent.

def test_stream_loop_pause_stops_sends_within_one_frame(): ...

def test_slow_frame_does_not_cause_burst_catchup():
    # One 200 ms render: next frames resume at normal spacing, late_frames increments.

def test_render_exception_keeps_loop_alive(): ...
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv\Scripts\python -m pytest tests/test_renderer.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `engine/renderer.py`**

`flowing_river:ocean` and `flowing_river:lava` use palettes built from the colours in the existing `ocean` and `lava_flow` modes (`app.py:2082-2085` and the lava block). A crossfade takes a snapshot of the last frame and fades it out with cubic easing over 400 ms, so nothing renders twice. `StreamLoop` paces against absolute deadlines (`next += 1/40`), resets the deadline when more than one frame late, and sleeps with `time.sleep`, which measured 10.3 ms for a 10 ms request on this PC. When `tick` returns `None`, it sends nothing for that frame.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv\Scripts\python -m pytest tests/test_renderer.py -v`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add engine/renderer.py tests/test_renderer.py
git commit -m "feat(engine): add renderer, presets, crossfades and paced stream loop"
```

---

### Task 10: Fail-safe power state machine and settings

**Files:**
- Create: `engine/power.py`, `engine/settings.py`
- Test: `tests/test_power.py`, `tests/test_settings.py`

**Interfaces:**
- Consumes: `WledClient`, `DdpSender`, `LoopbackCapture`, `StreamLoop`, `FrameFinisher`
- Produces:
  - `@dataclass class Settings`: `power_on=True, brightness_pct=100, sensitivity=1.0, mode_group="beat", preset_index: dict, palette_key="album", autostart=False`, with `Settings.load(path=None)` and `save(path=None)`. Default path is `%LOCALAPPDATA%\LUMINA\settings.json`
  - `class PowerController(wled, sender, capture, stream, finisher, settings, is_native: Callable[[], bool], on_change=None)`: `request(on: bool)`, `toggle()`, `on_suspend()`, `on_resume()`, `poll_device()`, `set_brightness(pct: int)`, `shutdown(timeout=2.0)`, `state: str` (`"off"|"waking"|"on"|"fading"|"sleep"`), `device_online: bool`, `stop()`

All requests return immediately. One worker thread moves the actual state toward the latest requested state.

- [ ] **Step 1: Write the failing tests**

Fakes record calls into one shared ordered list.

```python
def test_turn_off_sequence_is_exact():
    p = on_controller(); p.request(False); wait_for(p, "off")
    assert calls[:3] == ["stream.pause", ("post", {"on": False, "transition": 7}), "capture.stop"]
    assert calls[-1] == ("post", {"live": False})            # after the 700 ms fade

def test_turn_on_sequence_is_exact():
    p = off_controller(brightness_pct=50); p.request(True); wait_for(p, "on")
    assert calls == [("post", {"on": True, "bri": 128, "transition": 5}), "capture.start",
                     ("post", {"lor": 0, "live": True}), "finisher.start_fade_in", "stream.resume"]

def test_bri_is_clamped_to_valid_range():
    # brightness_pct=0 sends bri 1; 100 sends 255.

def test_native_mode_on_skips_live_handshake():
    # is_native True: no {"live": True}, because it would blank the on-chip effect.

def test_off_with_device_unreachable_still_goes_dark_and_retries():      # Review Focus 2
    wled.fail = True; p.request(False); wait_for(p, "off")
    assert sender_calls.count("send_black") >= 3 and not capture.running
    wled.fail = False; advance_retry(p)
    assert ("post", {"on": False, "transition": 7}) in calls_after_heal()

def test_on_with_device_unreachable_reaches_on_and_flags_offline():
    # state "on", device_online False, audio and stream running; recovers when reachable.

def test_rapid_toggle_last_request_wins():                               # Review Focus 3
    for i in range(41): p.toggle()
    wait_settled(p)
    assert p.state == "off" and capture.running is False and stream.paused is True
    assert capture.starts - capture.stops in (0, 1)

def test_device_reboot_is_detected_and_restored():                       # Review Focus 2
    # get_info returns uptime lower than the last poll: resend on + saved bri + live handshake once.

def test_device_returning_after_outage_is_restored(): ...

def test_suspend_then_resume_restores_previous_state():
    # on -> on_suspend -> state "sleep", capture stopped -> on_resume -> on.
    # off -> on_suspend -> on_resume -> still off.

def test_startup_while_off_releases_a_stuck_strip():
    # Starting with power_on False sends {"live": False}, recovering from a previous crash.

def test_shutdown_is_bounded_and_ends_dark():
    # shutdown(2.0) returns within 2.5 s against a hung device, after sending black.

def test_set_brightness_saves_and_posts_without_blocking(): ...
```

`tests/test_settings.py`: round trip; missing file gives defaults; corrupt file gives defaults and is renamed `.bad`; unknown keys are ignored; writes are atomic (temp file then `os.replace`).

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv\Scripts\python -m pytest tests/test_power.py tests/test_settings.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `engine/power.py` and `engine/settings.py`**

After posting off, wait 800 ms for the 700 ms fade, then post `{"live": false}`. If the off post fails, send three black frames 50 ms apart and retry the post every 5 s. `poll_device()` runs every 5 s from the worker and compares `uptime` from `get_info()`. Master brightness is sent only through `post_async("bri", {"bri": n})`. `bri = max(1, round(pct * 2.55))`.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv\Scripts\python -m pytest tests/test_power.py tests/test_settings.py -v`
Expected: all PASS

- [ ] **Step 5: Commit**

```bash
git add engine/power.py engine/settings.py tests/test_power.py tests/test_settings.py
git commit -m "feat(engine): add fail-safe power state machine and persistent settings"
```

---

### Task 11: Wire the new engine into `app.py`

**Files:**
- Create: `engine/runtime.py`
- Modify: `app.py:3531-3570` (`main`), `app.py:3365-3373` (`set_power`), `app.py:2765-3126` (remove `WLEDController` body), `static/index.html` (mode cards, following the card at line 504)
- Test: `tests/test_runtime.py`

**Interfaces:**
- Consumes: Tasks 3-10; `MusicEngine`, `MPRISTracker`, `TrackDatabase`, `WebStation` from `app.py`
- Produces: `class LuminaRuntime(settings: Settings, start_web: bool = True)`:
  - `start()`, `shutdown()`, `power: PowerController`, `engine`, `stats() -> dict`, `web_ok: bool`
  - `set_mode_group(group: str)`, `next_preset()`, `set_palette(key: str)`, `set_sensitivity(value: float)`
  - `WledFacade`, passed to `WebStation` in the old `ble` argument's place, with `is_connected`, `client = None`, `power_off_sent` and `request_power_on()`
  - Threads: audio, render, power worker, and one `lumina-asyncio` thread for web, telemetry and track monitor

- [ ] **Step 1: Write the failing tests**

```python
def test_audio_block_feeds_dsp_and_legacy_engine(): ...

def test_mode_group_switch_and_next_preset_cycle():
    r.set_mode_group("rivers"); assert r.engine.mode == "emerald_wave"
    r.next_preset(); assert r.engine.mode == "flowing_river"

def test_next_preset_in_native_group_sets_wled_effect():
    r.set_mode_group("native"); r.next_preset()
    assert r.engine.wled_native_fx == NATIVE_PRESETS[1][0]

def test_leaving_native_resumes_live_stream():
    # native -> rivers: posts {"lor": 0, "live": True} and frames flow again.

def test_entering_native_sends_seg_payload_once():
    # Payload includes "live": False and seg fields; repeated ticks don't resend it.

def test_web_set_power_routes_to_power_controller():
    # A set_power WebSocket message with power False ends in PowerController state "off".

def test_web_brightness_change_reaches_wled_bri_debounced(): ...

def test_port_8080_in_use_does_not_stop_the_lights():
    # With the port occupied, start() succeeds, web_ok is False and frames still flow.

def test_settings_restore_at_startup(): ...

def test_linux_path_unchanged():
    # On non-win32, app.main still selects PulseAudioMonitorCapture (monkeypatched sys.platform).
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv\Scripts\python -m pytest tests/test_runtime.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `engine/runtime.py` and the `app.py` changes**

The audio callback writes each block to the `DspEngine` and a preallocated 2048-sample history, then calls `engine.process_frame(history)` for emotion and telemetry. Bridge the status attributes to `engine.safety` once per tick, so the web telemetry shows the real limiter state. The runtime also checks `engine.master_brightness` once per tick and, when it changes, calls `power.set_brightness`, so web panel changes reach WLED `bri`. Remove `master_brightness` from pixel paths only; `app.py` telemetry values are unchanged. `python app.py` keeps working as a console launch using `LuminaRuntime` when `OUTPUT_MODE == "wled"` on Windows. BLE and Linux branches stay as they are. Remove `WLEDController`'s loop once nothing references it, and add web mode cards for `emerald_wave`, `beat_comets`, `horse_race` and `acoustic_fountain`.

- [ ] **Step 4: Run all tests**

Run: `.venv\Scripts\python -m pytest -v`
Expected: all PASS

- [ ] **Step 5: Check it for real on the strip**

Close any other LUMINA first (`netstat -ano | findstr :8080`), then from a normal terminal run `.venv\Scripts\python app.py` and play music. Open `http://localhost:8080` and try each new card.
Expected: visible motion on all four, `/json/info` reports `lm: DDP`, and `leds.fps` is at least 38.

- [ ] **Step 6: Commit**

```bash
git add app.py engine/runtime.py static/index.html tests/test_runtime.py
git commit -m "refactor: route WLED output and Windows capture through the new engine"
```

---

### Task 12: Tray app, hotkeys and Windows integration

**Files:**
- Create: `tray_app.py`, `engine/winapi.py`
- Test: `tests/test_tray.py`, `tests/test_winapi.py`

**Interfaces:**
- Consumes: `LuminaRuntime`, `PowerController`, `Settings`
- Produces:
  - `engine.winapi`: constants `MOD_ALT=1`, `MOD_CONTROL=2`, `MOD_WIN=8`; `@dataclass class Binding(mods: int, vk: int, action: Callable[[], None])`; `DEFAULT_BINDINGS: list[Binding]` (`VK_L=0x4C`, `VK_RIGHT=0x27`); `register_with_fallback(register: Callable[[int, int], bool], bindings) -> list[Binding]`; `class GlobalHotkeys(bindings, on_fail)` with `start()`, `stop()`, `active`; `watch_suspend(on_suspend, on_resume)` via `PowerRegisterSuspendResumeNotification`; `acquire_single_instance(name) -> bool` (named mutex); `set_autostart(enabled: bool, command: str)` under `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`
  - `tray_app`: `build_menu_model(runtime) -> list[MenuNode]`, a plain data model, plus `to_pystray(model)`; `make_icon(state: str, online: bool) -> PIL.Image`; `main(argv=None) -> int`
- Menu: **Power** (checkbox, default left-click action); **Mode** (Beat Reactive, Affective Emotion, Flowing Rivers, WLED Native Effects); **Next Preset**; **Brightness** (10/25/50/75/100%); **Sensitivity** (Low 0.6, Normal 1.0, High 1.5, Max 2.2); **Palette** (radio, from `PALETTES`); **Open Control Panel**; **Start with Windows**; **Exit**.
- Hotkeys: `Win+Alt+L` toggle, `Win+Alt+Right` next preset. Fallbacks: `Ctrl+Alt+L`, `Ctrl+Alt+Right`.

- [ ] **Step 1: Write the failing tests**

```python
def test_menu_shape_and_labels():
    labels = [n.label for n in build_menu_model(fake_runtime())]
    assert labels == ["Power", "Mode", "Next Preset", "Brightness", "Sensitivity",
                      "Palette", "Open Control Panel", "Start with Windows", "Exit"]

def test_power_item_toggles_and_reflects_state(): ...

def test_mode_items_route_and_show_selected(): ...

def test_brightness_item_goes_through_power_controller(): ...

def test_sensitivity_and_palette_items_route(): ...

def test_control_panel_disabled_when_web_failed():
    assert node("Open Control Panel", web_ok=False).enabled is False

def test_exit_shuts_down_then_stops_icon():
    # shutdown is called before icon.stop, even if shutdown raises.

def test_icon_states_differ():
    assert make_icon("on", True).tobytes() != make_icon("off", True).tobytes()
    assert make_icon("on", False).tobytes() != make_icon("on", True).tobytes()

def test_hotkey_fallback_when_taken():                                  # Review Focus 5
    def register(mod, vk): return not (mod & MOD_WIN)
    active = register_with_fallback(register, DEFAULT_BINDINGS)
    assert all(b.mods & MOD_CONTROL and not b.mods & MOD_WIN for b in active)

def test_hotkey_failure_reports_and_continues():
    # All registrations fail: empty list, on_fail called, no exception.

def test_second_instance_exits_cleanly():
    # acquire_single_instance False: main returns 0 without starting the runtime.

def test_logging_handles_missing_console():
    # With sys.stdout and sys.stderr None, printing emoji doesn't raise and reaches the log.
```

Skip `test_winapi` Win32 cases when `sys.platform != "win32"`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv\Scripts\python -m pytest tests/test_tray.py tests/test_winapi.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `tray_app.py` and `engine/winapi.py`**

`main()` acquires the mutex, redirects stdout and stderr to a UTF-8 rotating log at `%LOCALAPPDATA%\LUMINA\lumina.log`, starts the runtime, and runs `pystray.Icon.run()` on the main thread. Refresh the menu through `on_change`. `GlobalHotkeys` runs `RegisterHotKey` with `MOD_NOREPEAT` (`0x4000`) and a `GetMessageW` loop on its own thread, and stops with `PostThreadMessageW(WM_QUIT)`. Hotkey callbacks only call the non-blocking runtime methods. Show a tray notification on hotkey fallback and on web port failure.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv\Scripts\python -m pytest tests/test_tray.py tests/test_winapi.py -v`
Expected: all PASS

- [ ] **Step 5: Check it for real**

From a normal terminal, run `.venv\Scripts\pythonw tray_app.py`.
Expected: the icon appears with no console window; every menu item works; `Win+Alt+L` toggles power; `Win+Alt+Right` changes preset; a second launch exits without a second icon. If `Win+Alt+L` is intercepted by the Windows lock shortcut, keep the `Ctrl+Alt` binding as the primary and record that in the commit message.

- [ ] **Step 6: Commit**

```bash
git add tray_app.py engine/winapi.py tests/test_tray.py tests/test_winapi.py
git commit -m "feat: add system tray app, global hotkeys and suspend handling"
```

---

### Task 13: Windows executable and setup docs

**Files:**
- Create: `lumina.spec`, `scripts/build_windows.bat`, `assets/lumina.ico` (generated from `make_icon`)
- Modify: `tray_app.py` (`--selftest`), `WINDOWS_SETUP.md`, `AGENTS.md` (file map), `requirements.txt` (add `pystray; sys_platform == 'win32'`)
- Test: `tests/test_selftest.py`

**Interfaces:**
- Produces: `tray_app.selftest(out_path: str) -> int`, writing JSON with `patterns_loaded`, `static_ok`, `frame_ms_p99`, `capture_opened`, `device_name`, `underruns`, `numpy_version`. It makes no network or LED output. Exit 0 only when `patterns_loaded == 210`, `static_ok` is true and `frame_ms_p99 < 3.0`.

- [ ] **Step 1: Write the failing test**

```python
def test_selftest_writes_passing_report(tmp_path):
    out = tmp_path / "r.json"
    assert tray_app.selftest(str(out)) == 0
    r = json.loads(out.read_text())
    assert r["patterns_loaded"] == 210 and r["static_ok"] and r["frame_ms_p99"] < 3.0
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv\Scripts\python -m pytest tests/test_selftest.py -v`
Expected: FAIL with `AttributeError: module 'tray_app' has no attribute 'selftest'`

- [ ] **Step 3: Implement `selftest`, `lumina.spec` and the build script**

Build one-folder and windowed, with `static/` as data so the existing `__file__`-based paths at `app.py:68` and `3143` resolve. Use `collect_all("soundcard")` for its CFFI headers, plus `_cffi_backend`, `pystray._win32` and `winsdk` hidden imports. `build_windows.bat` runs the tests first and stops if they fail.

- [ ] **Step 4: Run the test and build**

```bash
.venv\Scripts\python -m pytest tests/test_selftest.py -v
scripts\build_windows.bat
```

Expected: test PASS; `dist\LUMINA\LUMINA.exe` exists.

- [ ] **Step 5: Verify the built executable from a normal terminal**

```bash
cmd /c "start /wait dist\LUMINA\LUMINA.exe --selftest %TEMP%\lumina-selftest.json & echo exit=%ERRORLEVEL%"
```

Expected: `exit=0`; the JSON shows `capture_opened: true`. Double-clicking `LUMINA.exe` shows the tray icon with no console window.

- [ ] **Step 6: Update the docs and commit**

`WINDOWS_SETUP.md` covers build, run, hotkeys, autostart and logs. `AGENTS.md` adds `engine/` and `tray_app.py` to the file map, and notes that WLED has replaced BLE as the default output.

```bash
git add lumina.spec scripts assets tray_app.py WINDOWS_SETUP.md AGENTS.md requirements.txt tests/test_selftest.py
git commit -m "build: package LUMINA as a Windows executable with self-test"
```

---

### Task 14: Hardware acceptance on the real strip

**Files:**
- Create: `docs/acceptance/2026-lumina-hardware.md` (results table)
- Modify: only what a failed check requires

Automated tests can't see the strip. Run these from `LUMINA.exe` with the tray log open, and record pass or fail with any numbers.

**Interfaces:** Consumes the finished executable. Produces the signed-off results table.

- [ ] **Step 1: Check performance over a 10-minute music session**

Expected: tray log stats show `underruns = 0`, render p99 below 3 ms, `/json/info` `leds.fps` at least 38, and `pwr` staying at or below 2500 mA.

- [ ] **Step 2: Check the visuals against each complaint in the spec**

Expected, judged by eye:

| Check | Pass condition |
|---|---|
| Emerald Wave | Visibly green and flowing in one direction, faster on bright music |
| Pattern #11 | Moving green bands, not a solid bar |
| Heavy EDM or rock drop | Dark gaps stay visible, no solid bar, no whole-strip dimming |
| Quiet jazz or ambient | Clear separated runners, not flat noise or darkness |
| Comets and Horse Race | Crisp heads, truly black gaps |
| Fountain | Bass from LED 0, treble from LED 147, soft meeting in the middle |
| Colour | Deep saturated primaries, no pastel wash; compare day and after 20:00 |
| Effect or palette switch | Smooth crossfade, no hard cut |

- [ ] **Step 3: Check the power behaviour**

Expected: Off fades smoothly and the strip stays dark. Task Manager shows no audio activity and near-zero CPU while off. On wakes at the saved brightness and fades in. If the strip jumps to black instead of fading, firmware isn't animating brightness during realtime mode: change Task 10's off sequence to ramp `fade_gain` to 0 over 300 ms in software before pausing, and record it here.

- [ ] **Step 4: Check the failure cases**

Expected for each:

- **Switch the default output** between the EMBERTON and laptop speakers during playback: capture follows within about 2 s.
- **Power-cycle the ESP32:** streaming returns at the saved brightness within about 10 s.
- **Unplug the ESP32, press Off, then plug it in:** the strip ends up off.
- **Hold the hotkey for 5 s:** the app stays responsive and ends in a consistent state.
- **Sleep and wake the PC:** the previous state is restored.
- **Use a native WLED effect for 2 minutes, then return to Rivers:** the native effect runs with no DDP interference and streaming resumes.

- [ ] **Step 5: Commit the results**

```bash
git add docs/acceptance
git commit -m "docs: record hardware acceptance results"
```

---

## Out of Scope

Noted while planning, deliberately not done here:

- **Bluetooth speaker delay.** Loopback captures audio before it reaches the EMBERTON, so lights may run ahead of the sound. A configurable visual delay would fix it.
- **Web panel access.** The server binds `0.0.0.0` with no authentication, so anyone on the network can control the lights. This behaviour is unchanged.
- **Effect list gap.** `static/wled_effects.json` lists 217 effects and the device reports 220. Native effects still work by ID.
- **Remaining `app.py` modules.** Emotion, vibe, album art and web station stay in the monolith.
- **Crash while live.** If the process is killed while `live: true` is active, the strip stays in realtime mode until LUMINA restarts or a state change arrives. Startup recovery is covered in Task 10.
