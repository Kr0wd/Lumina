# LUMINA Windows Operations, Build & Setup Guide

LUMINA is an intelligent, affective audio-reactive LED visualizer suite running 24/7 on Windows with zero-microphone digital loopback audio (WASAPI) and DDP streaming over Wi-Fi to WLED (ESP32). WLED is the default output on Windows; Bluetooth Low Energy (BLE) remains available by changing `OUTPUT_MODE` in `app.py`.

---

## 1. Fast Start & Running Options

### Option A: System Tray App (Recommended)
Double-click `run_windows_background.vbs` (it runs `dist\LUMINA\LUMINA.exe` unless that build is older than the source, in which case it runs the source, or warns if there is no `.venv`) or run:
```powershell
.\.venv\Scripts\pythonw.exe tray_app.py
```
- App runs completely in the background with a system tray icon.
- Left-click the tray icon to toggle Power. Right-click it for the menu: Power, Mode, Next Preset, Brightness, Sensitivity, Palette, Open Control Panel, Start with Windows and Exit.
- The icon shows the state: bright when on, amber when on but WLED is unreachable, dark when off or asleep.
- Logs rotate automatically at `%LOCALAPPDATA%\LUMINA\lumina.log`.

### Option B: Standalone Windows Executable
Build or run the standalone package without needing Python installed:
```powershell
dist\LUMINA\LUMINA.exe
```

### Option C: Interactive Debug Console
```powershell
.\.venv\Scripts\python.exe app.py
```
Prints to your terminal. Web Station is accessible at `http://localhost:8080`. Only one LUMINA can stream at a time: if the tray app is running, this exits with a message instead of starting a second stream.

---

## 2. Global Hotkeys

LUMINA includes system-wide global hotkeys that work from inside any full-screen game, player, or desktop application:

| Action | Primary Hotkey | Fallback Hotkey |
| :--- | :--- | :--- |
| **Toggle Power (On / Off)** | `Win + Alt + L` | `Ctrl + Alt + L` |
| **Next Preset** | `Win + Alt + Right Arrow` | `Ctrl + Alt + Right Arrow` |

> [!NOTE]
> If `RegisterHotKey` refuses the `Win + Alt` combination, LUMINA activates the `Ctrl + Alt` fallback and notifies you in the tray. A combination that Windows intercepts without refusing it cannot be detected this way.

---

## 3. Windows Boot Auto-Start

To have LUMINA start silently on Windows login:
- **From Tray Icon:** Right-click the LUMINA tray icon and check **Start with Windows**.
- This saves the choice in `settings.json` and registers LUMINA in `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`. The saved choice decides: each start rewrites or removes the entry to match it.

---

## 4. Diagnostics & Self-Test

Run the automated self-test at any time:
```powershell
.\.venv\Scripts\python.exe tray_app.py --selftest report.json
```
or via the built executable:
```powershell
dist\LUMINA\LUMINA.exe --selftest report.json
```
The report verifies:
- 210 hardware IC patterns loaded
- Web Station static assets integrity
- P99 render time across every effect and all 210 patterns, including mode switches (`frame_ms_p99`, must be under 3 ms)
- WASAPI loopback: the capture really opens and receives audio (`capture_opened`, `device_name`), with `underruns` counted over one second of recording. `underruns` is `null` if capture never delivered.

---

## 5. Building the Windows Executable

To compile a clean Windows distribution:
```cmd
scripts\build_windows.bat
```
This stops a running LUMINA, runs the full test suite and invokes PyInstaller to produce `dist\LUMINA\LUMINA.exe` bundled with CFFI headers, `soundcard`, `winsdk`, `pystray`, and Web Station static assets.

---

## 6. Logs & Troubleshooting

- **Log File**: `%LOCALAPPDATA%\LUMINA\lumina.log` (UTF-8, rotates at 5 MB and keeps 3 older files). It also holds everything printed to the console, uncaught thread errors, and a `stats` line about once a minute with fps, p99, underruns and DDP errors.
- **Settings File**: `%LOCALAPPDATA%\LUMINA\settings.json`.
- **WLED IP**: Configured in `app.py` (`192.168.1.100:4048`).
- **Stop LUMINA**: Use **Exit** in the tray menu, run `stop_windows.bat`, or run `LUMINA.exe --stop` / `.\.venv\Scripts\python.exe tray_app.py --stop`. These ask it to exit so the strip goes dark and settings are saved. `stop_windows.bat` closes `LUMINA.exe` by force only if it is still there after 15 seconds. It leaves other Python programs alone.
