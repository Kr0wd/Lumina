#!/usr/bin/env python3
"""
Diagnostic & Testing Utility for LED Controller (LEDDMX-03 / AA:BB:CC:DD:EE:FF)
Investigates whether per-pixel / individual LED addressing or multi-zone control
is supported by the firmware protocol.

NOTE: Before running this script, ensure app.py and visualizer.py are STOPPED (Ctrl+C),
as the BLE controller only accepts a single active Bluetooth connection.
"""

import asyncio
import sys
from bleak import BleakClient, BleakScanner

MAC_ADDRESS = "AA:BB:CC:DD:EE:FF"
CHAR_UUID = "0000ffe1-0000-1000-8000-00805f9b34fb"


async def main():
    print("=" * 70)
    print("🔍 LUMINA LED Controller — Individual LED / Zone Capability Test")
    print("=" * 70)
    print(f"Scanning for controller at {MAC_ADDRESS}...")

    device = await BleakScanner.find_device_by_address(MAC_ADDRESS, timeout=8.0)
    if not device:
        print(f"❌ Device {MAC_ADDRESS} not found!")
        print("   Make sure:")
        print("   1. app.py or visualizer.py is closed (press Ctrl+C in that terminal).")
        print("   2. The mobile phone 'LED LAMP' app is closed.")
        print("   3. The LED strip power supply is plugged in.")
        return 1

    print(f"✓ Found {device.name or 'LED Controller'} ({device.address})")
    print("Connecting over BLE...")

    async with BleakClient(device, timeout=15.0) as client:
        print("✓ Connected!\n")

        # 1. Power On
        print("▶ Step 1: Sending Hardware Power ON frame...")
        power_on = bytes([0x7B, 0xFF, 0x04, 0x03, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF])
        await client.write_gatt_char(CHAR_UUID, power_on, response=False)
        await asyncio.sleep(0.5)

        # 2. Whole Strip Red & Blue baseline
        print("\n▶ Step 2: Baseline Whole-Strip Color Test")
        print("  - Setting entire strip to RED...")
        red_frame = bytes([0x7B, 0xFF, 0x07, 255, 0, 0, 0x00, 0xFF, 0xBF])  # RBG order
        await client.write_gatt_char(CHAR_UUID, red_frame, response=False)
        await asyncio.sleep(1.5)

        print("  - Setting entire strip to BLUE...")
        blue_frame = bytes([0x7B, 0xFF, 0x07, 0, 255, 0, 0x00, 0xFF, 0xBF])  # RBG order (blue in middle)
        await client.write_gatt_char(CHAR_UUID, blue_frame, response=False)
        await asyncio.sleep(1.5)

        # 3. Test Candidate 1: Byte 1 as LED Index (7B <idx> 07 R B G 00 FF BF)
        print("\n▶ Step 3: Candidate Protocol 1 — Byte 1 as Target LED Index")
        print("  Testing if Byte 1 specifies LED #1, #2, #3, etc.")
        for led_idx in [1, 2, 5, 10]:
            print(f"  - Sending GREEN to LED #{led_idx} (payload: 7B {led_idx:02X} 07 00 00 FF 00 FF BF)...")
            cmd = bytes([0x7B, led_idx, 0x07, 0, 0, 255, 0x00, 0xFF, 0xBF])
            await client.write_gatt_char(CHAR_UUID, cmd, response=False)
            await asyncio.sleep(1.0)
            print("    -> Did a single LED turn Green, or did the whole strip change, or nothing?")

        # 4. Test Candidate 2: Byte 6 as Target LED Index (7B FF 07 R B G <idx> FF BF)
        print("\n▶ Step 4: Candidate Protocol 2 — Byte 6 as Target LED Index")
        for led_idx in [1, 2, 5]:
            print(f"  - Sending RED with Byte 6 = {led_idx} (payload: 7B FF 07 FF 00 00 {led_idx:02X} FF BF)...")
            cmd = bytes([0x7B, 0xFF, 0x07, 255, 0, 0, led_idx, 0xFF, 0xBF])
            await client.write_gatt_char(CHAR_UUID, cmd, response=False)
            await asyncio.sleep(1.0)

        # 5. Test Candidate 3: Byte 7 as Channel / Zone Selector (LEDBLE-02 multi-zone style)
        print("\n▶ Step 5: Candidate Protocol 3 — Byte 7 Channel Selector (0=All, 1=Zone1, 2=Zone2)")
        print("  - Zone 1 -> RED (Byte 7 = 0x01)")
        cmd_z1 = bytes([0x7B, 0xFF, 0x07, 255, 0, 0, 0x00, 0x01, 0xBF])
        await client.write_gatt_char(CHAR_UUID, cmd_z1, response=False)
        await asyncio.sleep(1.5)

        print("  - Zone 2 -> BLUE (Byte 7 = 0x02)")
        cmd_z2 = bytes([0x7B, 0xFF, 0x07, 0, 255, 0, 0x00, 0x02, 0xBF])
        await client.write_gatt_char(CHAR_UUID, cmd_z2, response=False)
        await asyncio.sleep(1.5)

        # 6. Test Candidate 4: Custom Pattern Color / Segment Upload (0x0E opcode)
        print("\n▶ Step 6: Testing Custom Pattern Color Slot (0x0E opcode)")
        print("  Setting Slot 1 = RED, Slot 2 = BLUE in a 2-color table:")
        p1 = bytes([0x7B, 0x01, 0x0E, 0xFD, 255, 0, 0, 0x02, 0xBF])
        p2 = bytes([0x7B, 0x02, 0x0E, 0xFD, 0, 0, 255, 0x02, 0xBF])
        await client.write_gatt_char(CHAR_UUID, p1, response=False)
        await asyncio.sleep(0.1)
        await client.write_gatt_char(CHAR_UUID, p2, response=False)
        await asyncio.sleep(0.1)
        # Trigger DIY pattern mode
        diy_mode = bytes([0x7B, 0xFF, 0x13, 0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF])
        await client.write_gatt_char(CHAR_UUID, diy_mode, response=False)
        await asyncio.sleep(2.0)

        # 7. Built-in IC Addressable Running Water / Rainbow Pattern (0x03 opcode)
        print("\n▶ Step 7: Built-in IC Addressable Pattern (Demonstrating Internal Addressable ICs)")
        print("  Activating Pattern #1 (Built-in chasing/flowing rainbow on IC)...")
        pattern_cmd = bytes([0x7B, 0xFF, 0x03, 1, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF])
        await client.write_gatt_char(CHAR_UUID, pattern_cmd, response=False)
        await asyncio.sleep(3.0)
        print("  Notice: The strip hardware CAN run multi-colored flowing water via built-in IC routines!")

        # Restore solid soft white
        print("\nRestoring neutral soft white...")
        white_frame = bytes([0x7B, 0xFF, 0x07, 100, 100, 100, 0x00, 0xFF, 0xBF])
        await client.write_gatt_char(CHAR_UUID, white_frame, response=False)
        await asyncio.sleep(0.5)

        print("\n" + "=" * 70)
        print("🏁 Test Completed!")
        print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
