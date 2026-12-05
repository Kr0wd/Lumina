# LUMINA

[![CI](https://github.com/Kr0wd/Lumina/actions/workflows/ci.yml/badge.svg)](https://github.com/Kr0wd/Lumina/actions/workflows/ci.yml)
![Platform: Windows](https://img.shields.io/badge/platform-Windows%2010%2F11-blue)
![Python 3.11](https://img.shields.io/badge/python-3.11-green)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

LUMINA is a real-time, audio-reactive LED controller for Windows. It captures whatever your PC is playing through WASAPI loopback (no microphone), analyses it with a multi-band DSP engine with automatic gain control and beat tracking, renders one of 40+ physics and audio-driven effects or 210 IC patterns, and streams the frames at 40 FPS over DDP/UDP to a [WLED](https://kno.wled.ge/) strip on an ESP32. A system tray app, global hotkeys and a local web control panel drive it.

## What it does

- **Loopback capture.** WASAPI loopback of the default output device; it follows device changes.
- **DSP.** Three-band energy with per-band AGC and a noise floor, beat and tempo tracking, vocal envelope, spectral features.
- **Effects.** More than 40 effects (fluid rivers, beat-reactive, ambient, affective, strobe, autopilot) plus 210 addressable-IC patterns and WLED's own native effects.
- **Colour pipeline.** Gradient palettes in Oklab, gamma 2.4 lookup table, dithering, crossfades between modes and palettes.
- **Safety.** A flash limiter that measures luminance in linear light and counts WCAG 2.3.1 flashes, plus a power budget (2300 mA at 55 mA per LED at full white) so the strip and its supply are not overdriven.
- **Fail-safe power state machine.** Smooth fade off, wake at the saved brightness, re-sends native effects after a WLED reboot, and goes dark on system suspend.
- **Control surfaces.** Tray menu, global hotkeys, a desktop window and a browser panel at `http://localhost:8080`.

## Architecture

```mermaid
flowchart LR
    subgraph PC["Windows PC"]
        A["Audio output<br/>(any app)"] -->|WASAPI loopback| B["engine/audio.py<br/>capture"]
        B --> C["engine/dsp.py<br/>bands, AGC, beat, tempo"]
        C --> D["Effects<br/>fx_physics, fx_rivers,<br/>fx_beat, fx_ambient,<br/>fx_audio, patterns"]
        D --> E["engine/renderer.py<br/>presets, crossfades,<br/>40 FPS paced loop"]
        E --> F["engine/pipeline.py<br/>Oklab and gamma LUT,<br/>flash limiter,<br/>power budget"]
        F --> G["engine/transport.py<br/>DDP sender and<br/>WLED JSON client"]
        R["engine/runtime.py<br/>power state machine,<br/>settings, WLED discovery"] --- E
        R --- G
        T["tray_app.py<br/>tray, hotkeys,<br/>suspend handling"] --> R
        W["app.py web panel<br/>127.0.0.1:8080<br/>HTTP and WebSocket"] <--> R
        U["Desktop window<br/>(pywebview)"] --- W
        M["Media tracking<br/>(Windows GSMTC)"] --> W
    end
    G -->|"UDP :4048 frames"| S["WLED on ESP32<br/>148 LEDs"]
    G -->|"HTTP JSON API"| S
```

More detail is in [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md).

## Requirements

- Windows 10 or 11 and Python 3.11
- A WLED device (ESP32) on the same network, set to the DDP realtime protocol on UDP port 4048. The defaults assume 148 LEDs; see `engine/config.py`.

## Install

```powershell
git clone https://github.com/Kr0wd/Lumina.git
cd Lumina
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
copy config.example.json config.json
```

Edit `config.json` and set `wled_host` to your strip's IPv4 address or `.local` name. The panel can also change it at runtime.

## Run

```powershell
python tray_app.py     # tray app with hotkeys, opens the control panel window
python app.py          # console mode, prints logs to the terminal
```

Only one LUMINA streams at a time; a second instance exits with a message. Other launch options:

| Command | Effect |
| --- | --- |
| `python tray_app.py --silent` | Start hidden in the tray |
| `python tray_app.py --stop` | Ask a running instance to exit cleanly |
| `python tray_app.py --selftest` | Capture, render and timing self-test, then exit |
| `run_windows_background.vbs` | Start with no console window |
| `stop_windows.bat` | Stop the background instance |
| `python tools/windows_diagnostics.py` | Check audio, network and port readiness |

Logs rotate at `%LOCALAPPDATA%\LUMINA\lumina.log`.

### Hotkeys

| Keys | Action |
| --- | --- |
| `Win+Alt+L` | Toggle power |
| `Win+Alt+Right` | Next preset |

If Windows refuses a `Win` combination, LUMINA registers the same key with `Ctrl` in place of `Win`.

## Configuration

`config.json` holds the persisted settings: power, mode, palette, brightness, speed, sensitivity, solid colour, `wled_host`, `wled_port`, colour order and strip direction. `config.example.json` shows every key with a placeholder host (`192.168.1.100`). `config.json` is git-ignored. In an installed build the file lives in `%LOCALAPPDATA%\LUMINA\config.json`.

## Web panel security

The panel binds to `127.0.0.1` by default and refuses requests whose `Host` is not loopback or whose `Origin` differs from the page that is talking to it (HTTP 403). Values posted to `/api/config` are validated for type and range, and `wled_host` must be an IPv4 address or a `.local` name.

To reach the panel from another device on your network, opt in explicitly:

```powershell
$env:LUMINA_TOKEN = "choose-a-long-random-string"   # optional but recommended
python tray_app.py --lan                             # or set LUMINA_LAN=1
```

With a token set, open `http://<pc-address>:8080/?token=<your token>`. There is no TLS, so use LAN mode on trusted networks only.

## Tests and linting

```powershell
pip install -r requirements-dev.txt
python -m pytest -m "not perf"     # 2,775 passed, 36 skipped in the last full run
ruff check .
```

The last full run on the development machine finished with 2,775 passed and 36 skipped (`pytest -m "not perf"`). Tests use fakes for the device and the OS, so they verify logic rather than behaviour on real hardware. `docs/acceptance/2026-lumina-hardware.md` records what has and has not been checked on a physical strip. GitHub Actions runs `ruff check` and `pytest -m "not perf"` on Windows for every push and pull request.

## Packaging

Build the standalone folder with PyInstaller and, optionally, an installer with Inno Setup 6:

```powershell
pip install -r requirements-dev.txt
scripts\build_windows.bat      # runs the tests, then builds dist\LUMINA\LUMINA.exe
scripts\build_installer.bat    # wraps dist\LUMINA into release\LUMINA_Setup.exe
```

Build outputs (`dist/`, `build/`, `release/`) are not committed; publish the installer as a GitHub release asset.

## Project layout

| Path | Contents |
| --- | --- |
| `engine/` | DSP, effects, renderer, frame pipeline, DDP transport, power state machine, runtime, settings, Windows API wrappers |
| `app.py` | Web panel server, media tracking, legacy Bluetooth output |
| `tray_app.py` | Tray icon, hotkeys, suspend handling, self-test entry point |
| `static/` | Web panel (HTML, JS, CSS) and effect and pattern lists |
| `tests/` | pytest suite |
| `scripts/` | PyInstaller and Inno Setup build scripts |
| `tools/` | Diagnostics and bench utilities |
| `docs/` | Design specs, plans and the hardware acceptance report |

The original Bluetooth strip output still exists in `app.py` and `tools/` for reference. It is off by default, needs `bleak` (installed from `requirements.txt`), and reads the strip address from the `LUMINA_BLE_MAC` environment variable.

## License

MIT. See [LICENSE](LICENSE).
