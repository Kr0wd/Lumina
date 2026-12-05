#!/usr/bin/env python3
"""
LUMINA // Windows Hardware & Subsystem Diagnostic Tool
Validates Python environment, Windows WASAPI Loopback, BLE Bluetooth stack, and port availability.
Can be executed by users or Antigravity CLI to immediately verify system readiness on Windows.
"""

import asyncio
import platform
import socket
import sys
import time

GREEN = "\033[92m"
YELLOW = "\033[93m"
RED = "\033[91m"
CYAN = "\033[96m"
BOLD = "\033[1m"
RESET = "\033[0m"

def print_header(title):
    print(f"\n{BOLD}{CYAN}=== {title} ==={RESET}")

def report(status, title, details=""):
    if status == "OK":
        badge = f"{GREEN}[PASS]{RESET}"
    elif status == "WARN":
        badge = f"{YELLOW}[WARN]{RESET}"
    else:
        badge = f"{RED}[FAIL]{RESET}"
    print(f" {badge} {BOLD}{title}{RESET}")
    if details:
        for line in details.strip().splitlines():
            print(f"       {line}")

def check_os():
    print_header("1. Operating System & Python Environment")
    os_name = platform.system()
    os_release = platform.release()
    os_ver = platform.version()
    py_ver = sys.version.split()[0]
    
    print(f"   OS: {os_name} {os_release} (Build {os_ver})")
    print(f"   Python: {py_ver} ({sys.executable})")

    if os_name == "Windows":
        report("OK", "Windows Platform Detected")
    else:
        report("WARN", f"Non-Windows Host Detected ({os_name})", "Running in cross-platform compatibility test mode.")

    if sys.version_info >= (3, 9):
        report("OK", f"Python version is compatible ({py_ver} >= 3.9)")
    else:
        report("FAIL", f"Python {py_ver} is too old", "LUMINA requires Python 3.9+ (Python 3.10 or 3.11 recommended).")

def check_dependencies():
    print_header("2. Core & Windows Dependencies")
    core_pkgs = ["numpy", "scipy", "bleak", "aiohttp", "PIL"]
    win_pkgs = ["soundcard", "winsdk"]
    
    all_ok = True
    for pkg in core_pkgs:
        try:
            __import__(pkg)
            report("OK", f"Core package '{pkg}' installed")
        except ImportError:
            all_ok = False
            report("FAIL", f"Core package '{pkg}' missing", f"Install via: pip install {pkg}")

    for pkg in win_pkgs:
        try:
            __import__(pkg)
            report("OK", f"Windows-specific package '{pkg}' installed")
        except ImportError:
            report("WARN", f"Windows package '{pkg}' missing", 
                   f"Recommended for zero-mic loopback / media tracking on Windows.\nInstall via: pip install {pkg}")

def check_audio():
    print_header("3. Windows Audio Loopback Subsystem (WASAPI)")
    try:
        import soundcard as sc
        default_speaker = sc.default_speaker()
        if not default_speaker:
            report("FAIL", "No default audio playback device found", "Ensure speakers or headphones are connected and set as default.")
            return

        report("OK", f"Default Speaker Found: {default_speaker.name}")

        try:
            loopback = sc.get_microphone(id=str(default_speaker.name), include_loopback=True)
            report("OK", f"WASAPI Loopback device initialized for: {default_speaker.name}")
            
            # Quick 200ms capture test
            with loopback.recorder(samplerate=44100, channels=1) as rec:
                data = rec.record(numframes=1024)
                report("OK", f"Loopback test capture successful (Captured {len(data)} samples)")
        except Exception as e:
            report("FAIL", "WASAPI loopback capture failed", str(e))
    except ImportError:
        # Fallback check for pyaudiowpatch
        try:
            import pyaudiowpatch as pyaudio
            p = pyaudio.PyAudio()
            wasapi = p.get_host_api_info_by_type(pyaudio.paWASAPI)
            spk = p.get_device_info_by_index(wasapi["defaultOutputDevice"])
            report("OK", f"pyaudiowpatch detected default output: {spk['name']}")
        except ImportError:
            report("WARN", "Neither 'soundcard' nor 'pyaudiowpatch' is installed", 
                   "Please run: pip install soundcard\nThis enables capturing desktop sound with zero microphone interference.")

async def check_bluetooth():
    print_header("4. Bluetooth Low Energy (BLE) Subsystem")
    target_mac = "AA:BB:CC:DD:EE:FF"
    try:
        from bleak import BleakScanner
        print("   Scanning for Bluetooth LE devices (3 seconds)...")
        devices = await BleakScanner.discover(timeout=3.0)
        report("OK", f"Bluetooth adapter is active (Found {len(devices)} BLE devices nearby)")

        found_strip = None
        for d in devices:
            addr = getattr(d, "address", "") or ""
            name = getattr(d, "name", "") or ""
            if addr.upper() == target_mac.upper() or "LEDDMX" in name.upper():
                found_strip = d
                break

        if found_strip:
            report("OK", f"Target LED Strip Found: {found_strip.name or 'Unknown'} ({found_strip.address})")
        else:
            report("WARN", f"LED Strip ({target_mac} or 'LEDDMX') not seen in advertisement scan", 
                   "Tips:\n"
                   "1. Ensure the LED strip is plugged into power.\n"
                   "2. Ensure the strip is not currently connected to a phone app.\n"
                   "3. In Windows Settings -> Bluetooth & Devices, ensure Bluetooth is ON.")
    except Exception as e:
        report("FAIL", "Bluetooth scan failed or BLE adapter missing", 
               f"Error: {e}\n"
               "Tips:\n"
               "1. Make sure your Windows PC has Bluetooth turned ON in Windows Settings.\n"
               "2. If using a USB Bluetooth dongle, ensure driver is installed.")

def check_port():
    print_header("5. Web Station Port Availability (8080)")
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("0.0.0.0", 8080))
        s.close()
        report("OK", "Port 8080 is free and ready for Web Station")
    except OSError:
        report("WARN", "Port 8080 is currently in use", 
               "LUMINA may already be running, or another app is using port 8080.")

def main():
    print(f"\n{BOLD}==================================================================={RESET}")
    print(f"{BOLD}  LUMINA // Cross-Platform Windows & Subsystem Diagnostics{RESET}")
    print(f"{BOLD}==================================================================={RESET}")
    check_os()
    check_dependencies()
    check_audio()
    asyncio.run(check_bluetooth())
    check_port()
    print(f"\n{BOLD}==================================================================={RESET}")
    print(f"Diagnostic completed at {time.strftime('%Y-%m-%d %H:%M:%S')}\n")

if __name__ == "__main__":
    main()
