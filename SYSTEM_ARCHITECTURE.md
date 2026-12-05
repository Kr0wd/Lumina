# LUMINA System Architecture

LUMINA turns the audio a Windows PC is playing into LED frames and streams them to a WLED strip. This document describes the code as it is in this repository. Constants quoted here live in `engine/config.py`.

## 1. Data flow

```mermaid
flowchart TD
    A["Any application playing audio"] -->|"WASAPI loopback"| B["LoopbackCapture / BlockWorker<br/>engine/audio.py"]
    B --> C["DspEngine<br/>engine/dsp.py"]
    C -->|"features: band energy, beat, tempo,<br/>vocal envelope, spectral shape"| D["Effects<br/>fx_physics, fx_rivers, fx_beat,<br/>fx_ambient, fx_audio, fx_motion,<br/>patterns"]
    D --> E["Renderer + StreamLoop<br/>engine/renderer.py"]
    E --> F["FrameFinisher<br/>engine/pipeline.py"]
    F --> G["DdpSender / WledClient<br/>engine/transport.py"]
    G -->|"UDP 4048, 40 FPS"| H["WLED on ESP32, 148 LEDs"]
    G -->|"HTTP JSON API"| H
    P["Power state machine<br/>engine/power.py"] --- E
    P --- G
    RT["LuminaRuntime<br/>engine/runtime.py"] --- P
    ST["Settings and ConfigManager<br/>engine/settings.py, config_manager.py"] --- RT
    TR["tray_app.py<br/>tray, hotkeys, suspend"] --> RT
    WIN["engine/winapi.py<br/>ctypes: hotkeys, mutex, power events"] --> TR
    WEB["WebStation (app.py)<br/>aiohttp, /ws, /api/*"] <--> RT
    SEC["engine/security.py<br/>host and origin checks"] --> WEB
    UI["static/ panel<br/>browser or pywebview window"] <--> WEB
    MEDIA["Windows media session<br/>(GSMTC via winsdk)"] --> WEB
```

## 2. Stages

### Capture (`engine/audio.py`)
Records the default output device through WASAPI loopback (`soundcard`). Capture is detachable and follows default-device changes. Blocks are counted so discontinuities (underruns) show up in the logged statistics.

### DSP (`engine/dsp.py`)
Runs an FFT (2048 samples at 44.1 kHz) and reduces it to three bands (20-150 Hz, 150-2500 Hz, 2500-16000 Hz). Each band has its own automatic gain control and noise floor and an asymmetric smoother (attack 15 ms, decay 250 ms). The engine also tracks beats and tempo, a vocal envelope and spectral features. Energy fades out on silence instead of cutting to black.

### Effects (`engine/fx_*.py`, `engine/patterns.py`)
Effects take DSP features and a time step and return an `(148, 3)` frame. Families: fluid and particle rivers (`fx_rivers`, `fx_physics` kernels), beat-reactive (`fx_beat`), ambient (`fx_ambient`), audio-affective and drop/strobe/autopilot (`fx_audio`), plus 210 vectorised addressable-IC patterns (`static/patterns_data.json`). `tests/test_fx_contract.py` applies one contract to every registered panel effect. WLED's own native effects can be selected instead; in that case DDP streaming pauses and the effect runs on the device.

### Renderer (`engine/renderer.py`)
Maps panel modes to effects and presets, crossfades between modes and palettes (400 ms), and runs a paced loop at 40 FPS (`StreamLoop`).

### Frame finisher (`engine/pipeline.py`)
Final stage before the network:
- Gamma 2.4 lookup table and dithering; palettes are built in Oklab.
- Photosensitivity limiter: luminance is measured in linear light and flashes are counted per WCAG 2.3.1, with a backstop on the output.
- Power budget: 55 mA per LED at full white against a 2300 mA budget scales the frame down when needed.

### Transport (`engine/transport.py`)
`DdpSender` sends frames over UDP port 4048 without blocking the render loop. `WledClient` talks to the WLED JSON API on a worker thread (power, native effects, release of realtime mode). Frames are sent as RGB and WLED applies the strip's colour order.

### Power and runtime (`engine/power.py`, `engine/runtime.py`)
A state machine fades the strip off over 300 ms, wakes it at the saved brightness, re-sends the native effect after a device reboot, and handles outages by reconnecting and restoring state. `LuminaRuntime` owns capture, DSP, rendering, transport, settings, WLED discovery by address or mDNS name, and the web server. Each tick step is isolated so one failing step does not stop the others.

### Desktop shell (`tray_app.py`, `engine/winapi.py`, `engine/window.py`)
A tray icon with a menu, global hotkeys (`Win+Alt+L`, `Win+Alt+Right`, falling back to `Ctrl`), a single-instance mutex, system suspend and resume handling, and a pywebview window hosting the panel. `--stop` signals a running instance through a named event.

### Web panel (`app.py`, `static/`, `engine/security.py`)
`WebStation` serves the panel and a WebSocket (`/ws`) that streams telemetry (including the strip frame) and receives actions. REST endpoints under `/api/` expose palettes, patterns, WLED effects, album art and `config`.

Access control (`engine/security.py`):
- Binds to `127.0.0.1` unless `--lan` or `LUMINA_LAN=1` is given.
- Outside LAN mode the `Host` header must be loopback (blocks DNS rebinding).
- `/ws` and every non-GET request must be same-origin: a differing `Origin` header gets HTTP 403.
- In LAN mode, `LUMINA_TOKEN` (when set) is required as `Authorization: Bearer <token>` or `?token=`.
- `POST /api/config` payloads are validated field by field in `engine.config_manager.validate_update`; `wled_host` must be an IPv4 address or a `.local` name.
- Album art is fetched only from `http://` and `https://` URLs.

## 3. Constants

| Name | Value | Where |
| --- | --- | --- |
| `NUM_LEDS` | 148 | `engine/config.py` |
| `FPS` | 40 | `engine/config.py` |
| `DDP_PORT` | 4048 | `engine/config.py` |
| `GAMMA` | 2.4 | `engine/config.py` |
| `TAU_ATTACK_S` / `TAU_DECAY_S` | 0.015 / 0.250 | `engine/config.py` |
| `LED_MA_FULL` / `POWER_BUDGET_MA` | 55 / 2300 | `engine/config.py` |
| Web port | 8080 | `engine/runtime.py` |

## 4. Persistence

`engine/config_manager.py` stores `config.json` (project root when running from source, `%LOCALAPPDATA%\LUMINA\config.json` in an installed build) under a lock. `engine/settings.py` holds runtime settings. Neither contains credentials.

## 5. Legacy Bluetooth output

`app.py` still contains the original Bluetooth Low Energy controller for a different type of LED strip, and `tools/` has bench scripts for it. `OUTPUT_MODE` defaults to `"wled"`, `bleak` is imported only when that path runs, and the strip address comes from `LUMINA_BLE_MAC`. The Bluetooth path is not part of the tested or documented workflow.

## 6. Verification status

The pytest suite runs with fakes for the device and the OS (`tests/`). A hardware acceptance record and its open items are in [docs/acceptance/2026-lumina-hardware.md](docs/acceptance/2026-lumina-hardware.md). Design history is in `docs/superpowers/`.
