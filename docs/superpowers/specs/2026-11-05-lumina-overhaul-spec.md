# TASK: Full Architectural Refactor, Windows Packaging & Rendering Engine Overhaul for LUMINA

### Context & System Architecture
LUMINA is an intelligent, zero-microphone, closed-loop audio-reactive LED visualizer:
- **Audio Capture:** Windows WASAPI digital speaker loopback (zero ambient noise).
- **Processing:** Real-time FFT, Spectral Flux/Centroid/Energy, and 2D Affective Emotion tracking (Russell Circumplex Model).
- **Physical Hardware:** ESP32-WROOM-32 (WLED 16.0.1) at `192.168.1.100`, controlling a 148-LED GRB One94Store RGBIC strip on GPIO 2 (D2).
- **Transmission:** 40 FPS real-time UDP DDP packets (Port 4048) with live WLED JSON API overrides (`{"lor": 0, "live": true}`).

### Current Bottlenecks & Problems
1. **Lacks Windows Native Integration:** Currently a loose set of scripts (`app.py`, `static/index.html`) requiring a terminal to launch. There is no simple physical On/Off power switch, no background system tray persistence, and no global hotkeys.
2. **Visual Fidelity is "Lame" & Broken:**
   - Colors look washed out, clip easily, or lack punch.
   - Built-in effects are mathematically flawed (e.g., "flowing green" does not flow or look green; color indexing wraps abruptly; transitions are harsh).
   - Effects lack dynamic range: during heavy bass drops, the strip turns into a blown-out solid color bar instead of maintaining contrast, and quiet passages fade into flat noise.

---

### Engineering Directives & Open-Source Benchmark Implementation

Study and implement best practices established by industry-standard open-source projects: **LedFx** (audio pipeline, temporal smoothing, AGC, dynamic color palettes), **WLED MoonModules/AudioReactive** (frequency-to-spatial mapping), and **FastLED** (temporal dithering, cubic ease-in/out, gamma correction):

#### 1. Windows Native Software Layer (`pystray` + Desktop Window / Tray Control)
- **Turn-Key Windows Executable & Tray App:**
  - Create a Windows System Tray service using `pystray` and PySide6/PyQt (or a dedicated webview window).
  - Include an interactive tray menu:
    - **Power:** Toggle On / Off.
    - **Mode Selector:** Beat Reactive, Affective Emotion, Flowing Rivers, WLED Native Effects (220 FX).
    - **Sliders / Quick Actions:** Master Brightness, Audio Input Sensitivity (AGC), Palette Selector.
    - **Exit / Disconnect**.
  - Add Global Hotkeys (e.g., `Win + Alt + L` to toggle On/Off, `Win + Alt + Right` for next preset).
- **Fail-Safe Power State Machine (On / Off / Sleep):**
  - **Turn Off:**
    1. Immediately pause the 40 FPS DDP UDP stream.
    2. Dispatch an active zero-frame (`[0, 0, 0] * 148`) or invoke WLED JSON API `{"on": false, "transition": 7}` for a smooth optical fade to black.
    3. Detach the WASAPI loopback thread to eliminate background CPU/audio endpoint consumption.
  - **Turn On:**
    1. Wake the ESP32 (`{"on": true, "bri": saved_brightness, "transition": 5}`).
    2. Re-initialize the WASAPI loopback cleanly (handling cases where the default audio output device changed).
    3. Transmit the DDP resume handshake (`{"lor": 0, "live": true}`) and smoothly fade the visuals back in.

#### 2. Deep Root-Cause Analysis & Fix for "Lame" Lighting & Broken Effects
- **Perceptual Color Space & Gamma Correction ($\gamma = 2.4 - 2.8$):**
  - Raw linear RGB LEDs emit disproportionately high low-end luminance. Implement a vectorized, hardware-accurate gamma lookup table (`LUT[256]`) to prevent washed-out pastels and restore deep, saturated blacks and punchy primary colors.
  - Switch color generation from naive RGB lerp to **HSV or Oklab color space**, interpolating hue along the shortest polar path without passing through muddy gray midpoints.
- **Mathematical Physics for Dynamic Motion:**
  - Fix spatial phase drift: implement continuous phase accumulators ($\phi(t) = (\phi(t-\Delta t) + \omega \cdot \Delta t) \pmod{2\pi}$) instead of frame-rate-dependent integer increments (which cause jitter and static pooling in effects like "Flowing Green").
  - Replace abrupt cuts with **Asymmetric Exponential Smoothing** (Fast Attack for kick/transients $\tau_{att} \approx 15\text{ ms}$, Slow Decay for lingering color wash $\tau_{dec} \approx 250\text{ ms}$).
  - Implement 1D Perlin / Simplex gradient noise to simulate organic fluid advection, smoke currents, and auroras instead of crude linear math.
- **Dynamic Crest Factor & Multi-Band Adaptive Gain Control (AGC):**
  - Implement LedFx-style rolling energy normalization across Low (20-150 Hz), Mid (150-2500 Hz), and High (2.5k-16k Hz) bands.
  - Compute dynamic signal-to-noise floor tracking so the strip maintains high-contrast, dark-gap-segmented runners during quiet jazz or ambient music, while preventing saturation/whiteout during aggressive EDM/rock drops.

#### 3. Core Engine Architecture & Drop-in Python Code
Provide production-ready, clean, and modular Python code:
1. `engine/color.py`: Vectorized Gamma LUT ($\gamma = 2.4$), Oklab/HSV conversions, and dynamic gradient palette sampler.
2. `engine/dsp.py`: Multi-band energy extractor with rolling AGC and peak-decay tracking.
3. `engine/effects.py`: Vectorized NumPy implementations for:
   - **True Fluid "Flowing Green" / Emerald Wave:** Advection wave equation with velocity tied to spectral centroid.
   - **High-Contrast Beat Comets & Horse Races:** Pure black off-gaps (`[0, 0, 0]`) preserving crisp leading heads without color smearing.
   - **Acoustic Fountain / Frequency Split:** Dual-zone organic cosine crossover between Bass (LEDs 0-73) and Treble (LEDs 74-147).
4. `tray_app.py`: Complete Windows system tray integration with fail-safe power toggles and background threading.

### Execution Standards
- Vectorized NumPy frame calculations: frame preparation time must remain under **3 ms** across all 148 LEDs.
- Zero audio buffer underruns / starvation in WASAPI.
- Direct, fully implemented code blocks—no incomplete pseudo-code or missing definitions.
