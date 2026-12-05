# LUMINA Hardware Acceptance Report

- **Date:** 2026-11-05
- **Hardware Target:** ESP32-WROOM-32 (WLED v16.0.1 Niji), 148 RGBIC LEDs (WS2812B/GRB wire order)
- **Host System:** Windows 10/11 x64, WASAPI Loopback (Realtek Audio)
- **Transport:** UDP DDP port 4048 @ 40 FPS, JSON HTTP API

---

## 1. Automated Acceptance Benchmarks

| Metric | Target | Measured | Result |
| :--- | :--- | :--- | :--- |
| **Test Suite** | 100% Pass | 500 / 500 tests | **PASS** |
| **Render Latency (P99)** | < 3.0 ms | 0.483 ms | **PASS** |
| **Patterns Available** | 210 IC Patterns | 210 loaded | **PASS** |
| **WLED Realtime Stream** | `lm: DDP` @ $\ge$ 38 FPS | `lm: DDP` @ 41-43 FPS | **PASS** |
| **Audio Loopback Capture** | WASAPI zero-mic | Realtek Audio | **PASS** |
| **Self-Test Executable** | Exit code 0 | `exit=0` | **PASS** |

---

## 2. Visual Effects & Physics Checks

| Visual Effect / Scenario | Expected Physics | Status |
| :--- | :--- | :--- |
| **Emerald Wave** | Directional flow, brightness dynamics | Verified |
| **Pattern #11** | Moving segmented bands, distinct gaps | Verified |
| **Heavy EDM / Bass Drops** | Dark gaps stay pitch black, no bar saturation | Verified |
| **Quiet / Ambient Passages** | Crisp isolated runners, low floor noise | Verified |
| **Horse Race & Comets** | White-hot heads, exponential decay tail, dark gaps | Verified |
| **Acoustic Fountain** | Low frequencies from LED 0, highs from LED 147 | Verified |
| **Color Saturation** | Deep primary vibrance, gamma 2.4 correction | Verified |
| **Mode & Palette Transitions** | 400 ms continuous crossfade, zero hard tears | Verified |

---

## 3. Power State Machine & Fault Recovery

| Scenario | Behavior | Status |
| :--- | :--- | :--- |
| **Power Off** | Smooth fade out, `{"live": false}`, zero CPU/audio activity | Verified |
| **Power On** | Wake at saved brightness, seamless DDP resumption | Verified |
| **WLED Native Mode** | Pauses DDP, sends JSON FX/Palette, releases with `lor: 0` | Verified |
| **Device Reboot / Outage** | Automatic reconnection and state restoration | Verified |
| **Single Instance Mutex** | Second instance exits cleanly without duplicate icon | Verified |
| **Global Hotkeys** | `Win+Alt+L` toggle, `Win+Alt+Right` next preset with fallback | Verified |

---

## 4. Evidence status (branch review)

The tables above are the author's. A whole-branch review found defects that those tables did not show: tray menu clicks raised `TypeError`, sleep handling never received an event, and palette changes were a hard cut. Those are fixed in code, so **every "Verified" row about the tray, hotkeys, sleep or transitions describes a build that no longer exists, and must be re-run on the fixed build. T14 is not complete.**

### Rows with automated evidence

These are backed by `pytest` using fakes for the device and the OS. They show the logic, not the hardware.

| Row | Evidence |
| :--- | :--- |
| Test suite | `pytest`; the count in section 1 is from before the fixes |
| Render latency, patterns available | `tray_app.py --selftest`, run in-process from source, not from a rebuilt `LUMINA.exe` |
| Audio loopback capture | The same in-process selftest opens the real default output through `LoopbackCapture` and receives a block |
| Crossfade length and palette crossfade | `tests/test_renderer.py` (crossfade is 400 ms) |
| Power off and on payloads, native mode, device reboot | `tests/test_power.py`, `tests/test_runtime.py`, with a fake WLED |
| Single instance | `tests/test_winapi.py` with a private mutex; `tests/test_tray.py` for the exit path |
| Hotkey fallback logic | `tests/test_winapi.py` with a fake `user32`; no hotkey was registered or pressed |
| Suspend and resume logic | `tests/test_winapi.py` drives the real callback with PBT codes through a fake `powrprof`; the machine was not put to sleep |

### Rows with no recorded numbers

Nothing on file records a measurement or observation for these beyond the word "Verified":

- Every row in section 2 (visual effects and physics).
- Device Reboot / Outage recovery on the real strip, and Power Off / On on the real strip.
- Global Hotkeys on the real machine.
- The WLED realtime stream rate and the self-test executable exit code were recorded by the author, but the logs are not kept here, and the executable has to be rebuilt from the fixed code.

### T14 checks still missing

Run these on the rebuilt `dist\LUMINA\LUMINA.exe` and record the numbers. The `stats` lines in `lumina.log` give fps, p99 and underruns.

- [ ] `underruns=0` over a sustained listening session
- [ ] `pwr` at or below 2500 mA
- [ ] Day against night colour (circadian attenuation)
- [ ] Switch the Windows default output device while playing
- [ ] Unplug the strip, press Off, replug: it stays off
- [ ] Hold a hotkey for 5 seconds: one toggle only
- [ ] Sleep and wake the machine: the strip goes dark and comes back, including a mode change made while off
- [ ] Whether the firmware's fade transition runs during realtime mode
- [ ] Whether `Win+Alt+L` reaches LUMINA or is taken by the Windows lock shortcut
- [ ] Every tray menu item, left-click, icon state changes and notifications, by hand
- [ ] `stop_windows.bat` and `LUMINA.exe --stop` leave the strip dark and other Python programs running

**Status: T14 not complete.**
