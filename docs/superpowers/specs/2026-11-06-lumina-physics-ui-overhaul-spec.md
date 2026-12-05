# LUMINA: Physics Effects, Fixes and Colors Tab — Spec

Source: the brief the user pasted on 2026-11-06 ("Complete Architecture Refactor, Custom
Physics DSP & UI/UX Overhaul for LUMINA"). Sections 1–5 restate it; section 6 records how
it maps onto the code as it stands after commit de52434, and the calls made where the brief
and the code disagree.

## 1. System

- Controller: ESP32-WROOM-32, WLED 16.0.1, static IP `192.168.1.100`.
- Strip: 148 RGBIC LEDs, colour order GRB (WLED order `0`), GPIO 2.
- Custom modes stream DDP over UDP port 4048 at 40 FPS. Native WLED effects are switched
  through the JSON HTTP API.
- Audio: Windows WASAPI speaker loopback only.
- App surface: `app.py`, `engine/`, `static/index.html`, `static/app.js`, `static/style.css`.

## 2. What makes a LUMINA effect

LUMINA effects must do what WLED's on-chip effects cannot:

1. Sub-pixel particle kinetics: mass, inertia, friction, gravity, elastic boundaries.
2. Acoustic fluid advection: a 1D advected field and noise fields driven by spectral flux,
   centroid and band levels.
3. High-contrast negative space: pixels meant to be off are exactly `[0, 0, 0]`.
4. Affective interpolation: Russell circumplex valence and arousal, each in [-1, 1], set
   colour warmth, tension and kinetic chaos.

## 3. Fixes

1. **WLED preview:** in native WLED mode the panel's strip canvas goes black with "WLED is
   drawing X itself, so there is no frame to show". Poll WLED's `/json/live` and show its
   pixels on the 148-LED canvas.
2. **Tab clicks change the effect:** clicking a tab must only switch the view. The lighting
   changes only when an effect card is clicked.
3. **Pattern library flashing:** the 210 IC patterns keep steady brightness. Audio may
   change only their motion speed (phase rate), never their light level.
4. **Session persistence:** save the active mode, effect (including any native WLED effect),
   palette, brightness, speed, audio sensitivity and solid colour. Restore them on boot
   without a default white frame.
5. **Power:** Off fades to black over 300 ms, sends `{"on": false}`, stops DDP and idles
   the WASAPI capture. On sends `{"on": true}`, restarts capture, resumes the live handshake
   `{"lor": 0, "live": true}` and fades in.

## 4. Effects (40) and the Colors tab

Panel mode ids are in brackets.

### A. Flowing Rivers (12)
1. Liquid Mercury River [liquid_flow]: viscous fluid, chrome highlights, surface-tension ripples.
2. Tidal Ocean Wave [ocean_swell]: swell between midnight cobalt and electric cyan; crest foam from transients.
3. Aurora River Flow [aurora_river]: two advected noise layers sheared against each other; emerald, teal, soft violet.
4. Molten Magma Flow [lava_flow]: dark obsidian crust floating on glowing crimson/gold cracks.
5. Cyberpunk River [cyber_stream]: magenta flowing left, cyan flowing right, turbulence where they meet.
6. Prismatic Rainbow River [prism_river]: continuous hue integration with sub-pixel interpolation, calibrated saturation.
7. Vocal Harmonic Stream [vocal_stream]: mid-band voice tracker driving an elastic ribbon with mass and damping.
8. Water Flow [hardware_river]: multi-octave laminar stream with caustic sparkles on percussive highs.
9. Meteor Rain [hardware_meteor]: sub-pixel meteors with mass and drag; tails `c·(1 − d/L)^2.4` over black.
10. Silk Palette Drift [ambient_silk]: Oklab gradient drift, flux-driven micro-ripples, no stepping.
11. Deep Space Nebula [ambient_nebula]: slow indigo/violet dust with brief star ignitions on transients.
12. Forest Waterfall [ambient_waterfall]: gravity cascade with impact spray at the bottom; pine, emerald, spearmint.

### B. Beat Reactive (18)
1. Vibe Match [vibe_match]: valence/arousal set palette, inertia and chaos continuously.
2. Emerald Wave [emerald_wave]: advected wave whose speed follows the spectral centroid.
3. Beat Comets [beat_comets]: comets launched on kicks, slowed by air drag, over black.
4. Horse Race [horse_race]: 5-LED runners with white-hot heads, 16 off LEDs between runners, galloping to the tempo.
5. Acoustic Fountain [acoustic_fountain]: two jets from the strip centre with gravity and splashback.
6. Dual-Zone Split [dual_split]: LEDs 0–73 follow sub-bass, LEDs 74–147 follow vocal/snare sparkle, 16-LED cosine crossfade.
7. Beat Ping-Pong [dual_pingpong]: an energy packet bouncing between the ends on alternating kicks.
8. Beat Pulse [pulse]: flash on bass hits, attack τ = 8 ms, decay τ = 190 ms.
9. Vocal Aura [vocal]: centred Gaussian bell breathing with vocal presence.
10. Tempo Flow [flow]: wave whose spatial frequency and speed lock to the detected BPM.
11. 808 Earthquake [earthquake]: sub-bass compression shockwaves across the strip.
12. Drop Storm [drop_storm]: dims during build-ups, strobe ripples on the drop.
13. Spectrum Morph [spectrum]: bass → red, mid → green, treble → blue, rolling auto-gain.
14. Rave Strobe [strobe]: percussion strobe with WCAG-compliant flash-rate clamping.
15. Cardiac Pulse [heartbeat]: "lub-dub" double-thump wave on kicks.
16. Lofi Ambient [lofi]: low-passed warm swells, no high-frequency jitter.
17. Comet Chase [chase]: two comets; the second speeds up while drafting in the first one's tail.
18. Auto-Pilot [autopilot]: state machine on flux and dynamic range that blends between reactive effects.

### C. Ambient (10)
1. Solid Color [solid]: steady calibrated colour, no drift.
2. Cozy Candle & Fire [candle]: several flickering flame emitters, 2200–2700 K.
3. Deep Sleep Breathe [breathe]: deep red, 0.1 Hz sinusoidal breathing, zero green and blue.
4. Sunset Mirage [sunset]: embers to dusk plum to rose.
5. Northern Lights [aurora]: jade and violet curtains.
6. Rainbow Drift [rainbow_drift]: perceptually even hue drift.
7. Deep Ocean Calm [ocean]: slow swell through cobalt, navy, marine cyan.
8. Cyberpunk Neon [cyberpunk]: damped oscillation between hot pink and laser cyan.
9. Dreaming Rainbow [party_rainbow]: gentle running spectrum, no sharp edges.
10. Meteor Shower [meteor_rain]: random star falls with random speeds and natural tails.

### D. Colors tab
- HSV colour wheel on a canvas with a draggable thumb, a hex input and R/G/B sliders.
- White buttons: 2400 K Candle, 2700 K Warm, 3500 K Soft, 4000 K Neutral, 6500 K Daylight.
- Swatches: Cyberpunk Pink, Electric Cyan, Emerald Mint, Golden Amber, Tokyo Violet.

## 5. Deliverables named in the brief

`engine/effects.py` (renderers, γ = 2.4 LUT, Oklab/HSV, rolling AGC), `engine/config_manager.py`
(thread-safe JSON persistence), `engine/wled_bridge.py` (DDP, HTTP power/effect, `/json/live`
scraping), `static/app.js` and `static/index.html`.

## 6. Reconciliation with the current code

What already exists (from the November overhaul) and is kept:

- γ = 2.4 LUT, dithering and brightness live in `engine/pipeline.py` (`FrameFinisher`).
  Effects output perceptual values in [0, 1]; they must not apply gamma themselves.
- Oklab/OKLCh conversion and `GradientPalette` are in `engine/color.py`.
- Rolling AGC per band is in `engine/dsp.py` (`DspEngine`).
- DDP streaming and the WLED JSON client are in `engine/transport.py`.
- Thread-safe atomic JSON settings with debounced saves are in `engine/settings.py`
  (`%LOCALAPPDATA%/LUMINA/settings.json`), restored by `LuminaRuntime._restore`.
- The power state machine is `engine/power.py`; it already posts `{"lor": 0, "live": true}`.

Calls made (builder's, not the user's):

1. **No `config_manager.py`.** `engine/settings.py` already is the thread-safe JSON store; a
   second store would split the source of truth. It gains the missing fields. The file
   stays `settings.json`.
2. **`engine/wled_bridge.py` holds only the new live-preview poller.** DDP and HTTP stay in
   `engine/transport.py`, which the runtime, power controller and tests already depend on.
3. **Effects are split across files.** 40 effects in one file would pass 2,000 lines.
   `engine/effects.py` keeps `Scene`, `Effect` and the merged `EFFECTS` registry; shared
   physics goes in `engine/fx_physics.py`; effects go in `engine/fx_rivers.py`,
   `engine/fx_beat.py` and `engine/fx_ambient.py`.
4. **Panel mode ids stay as they are** (`liquid_flow`, `hardware_river`, ...) so saved settings
   and the panel keep working. Each id gets its own effect class, replacing the alias table
   and the legacy `app.py` shader (`ZoneBridge`) for these 40 modes.
5. **"Simplex noise"** is served by the existing gradient noise `engine.motion.noise1d`,
   which is smooth, periodic and already tested. True simplex adds nothing in 1D.
6. **Fix 2's real cause** is not event bubbling: the tab buttons' own click handlers send
   `set_mode` (`static/app.js`, the `tabMusic`/`tabFlowing`/`tabAmbient`/`tabAppEffects`/
   `tabWledEffects` handlers). Those calls are removed.
7. **Fix 3's real cause** is `swell` in `Renderer.tick`, which scales pattern colour by the
   beat envelope. Swell is fixed at 1.0; the beat-driven `hardware_speed` ramp in `app.py`
   stays as the only audio coupling.
8. **Vibe Match and Auto-Pilot** currently resolve to a hardware pattern and to
   `AutoPilotDirector`'s pick in `MusicEngine.get_effective_mode`. Both become engine
   effects and `get_effective_mode` returns their ids unchanged.
9. **WCAG flash limit** for Rave Strobe and Drop Storm: at most 3 flashes in any 1 s
   window (WCAG 2.3.1).
10. **`/json/live` colour space:** treated as display values (not DDP duty values). To be
    checked on the strip in the hardware pass.
