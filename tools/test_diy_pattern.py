#!/usr/bin/env python3
"""
Test script for:
1. Custom Pattern Color Upload (Opcode 0x0E) - setting custom colors (e.g. Red & Blue)
2. Custom Pattern Mode (Opcode 0x13) - FW (flowing water), GD (gradual flow)
3. Dynamic Speed Modulation (Opcode 0x02) - proving speed can be audio-driven
4. Built-in Dual-Color & Curtain Patterns (Opcode 0x03) - split/dual effects
"""

import asyncio
import sys
from bleak import BleakClient, BleakScanner

MAC_ADDRESS = "AA:BB:CC:DD:EE:FF"
CHAR_UUID = "0000ffe1-0000-1000-8000-00805f9b34fb"


async def main():
    print("=" * 70)
    print("🎨 Testing Custom DIY Patterns & Audio-Reactive Speed Modulation")
    print("=" * 70)

    device = await BleakScanner.find_device_by_address(MAC_ADDRESS, timeout=8.0)
    if not device:
        print(f"❌ Device {MAC_ADDRESS} not found!")
        return 1

    print(f"✓ Found {device.name or 'LED Controller'} ({device.address})")

    async with BleakClient(device, timeout=15.0) as client:
        print("✓ Connected over BLE!\n")

        # Power ON
        power_on = bytes([0x7B, 0xFF, 0x04, 0x03, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF])
        await client.write_gatt_char(CHAR_UUID, power_on, response=False)
        await asyncio.sleep(0.5)

        # TEST 1: Custom DIY Pattern (Red & Blue 2-color table)
        print("▶ Test 1: Uploading Custom 2-Color Palette (Red & Blue)")
        # Hardware uses RBG order
        # Slot 1: RED (r=255, b=0, g=0)
        p1 = bytes([0x7B, 0x01, 0x0E, 0xFD, 255, 0, 0, 0x02, 0xBF])
        # Slot 2: BLUE (r=0, b=255, g=0 in RBG)
        p2 = bytes([0x7B, 0x02, 0x0E, 0xFD, 0, 255, 0, 0x02, 0xBF])

        print("  - Sending Color Slot 1 = RED...")
        await client.write_gatt_char(CHAR_UUID, p1, response=False)
        await asyncio.sleep(0.15)

        print("  - Sending Color Slot 2 = BLUE...")
        await client.write_gatt_char(CHAR_UUID, p2, response=False)
        await asyncio.sleep(0.15)

        # Mode: FW (Flowing Water = index 2) or GD (Gradual = index 0)
        # CustomPatternMode: 0=GD, 1=FD, 2=FW, 3=FS, 4=AC, 5=PU
        print("  - Activating DIY Flowing Water mode (FW, mode=2)...")
        diy_mode_fw = bytes([0x7B, 0xFF, 0x13, 0x02, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF])
        await client.write_gatt_char(CHAR_UUID, diy_mode_fw, response=False)
        await asyncio.sleep(0.2)

        # Direction forward
        forward_cmd = bytes([0x7B, 0xFF, 0x0D, 0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF])
        await client.write_gatt_char(CHAR_UUID, forward_cmd, response=False)
        await asyncio.sleep(0.5)

        # TEST 2: Speed modulation on DIY pattern
        print("\n▶ Test 2: Dynamic Speed Modulation (Simulating Audio Reaction)")
        print("  - Setting SLOW speed (speed=15)... [quiet music]")
        await client.write_gatt_char(CHAR_UUID, bytes([0x7B, 0xFF, 0x02, 15, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF]), response=False)
        await asyncio.sleep(2.5)

        print("  - Setting FAST speed (speed=90)... [beat drop / high energy!]")
        await client.write_gatt_char(CHAR_UUID, bytes([0x7B, 0xFF, 0x02, 90, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF]), response=False)
        await asyncio.sleep(2.5)

        print("  - Setting MEDIUM speed (speed=50)... [normal beat]")
        await client.write_gatt_char(CHAR_UUID, bytes([0x7B, 0xFF, 0x02, 50, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF]), response=False)
        await asyncio.sleep(2.0)

        # TEST 3: Testing DIY Gradual mode (GD, mode=0)
        print("\n▶ Test 3: Activating DIY Gradual Flow mode (GD, mode=0)...")
        diy_mode_gd = bytes([0x7B, 0xFF, 0x13, 0x00, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF])
        await client.write_gatt_char(CHAR_UUID, diy_mode_gd, response=False)
        await asyncio.sleep(2.5)

        # TEST 4: Built-in Dual-Color Pattern: Red on Blue (Pattern #184)
        print("\n▶ Test 4: Built-in Dual Pattern #184 ('Forward Run RD ON BU')")
        print("  Red flowing on a Blue background...")
        p184 = bytes([0x7B, 0xFF, 0x03, 184, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF])
        await client.write_gatt_char(CHAR_UUID, p184, response=False)
        await asyncio.sleep(3.0)

        # TEST 5: Built-in Center-Split Pattern: Open Curtain (Pattern #58)
        print("\n▶ Test 5: Built-in Center-Split Pattern #58 ('Open Curtain')")
        print("  Splitting outward from the center...")
        p58 = bytes([0x7B, 0xFF, 0x03, 58, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF])
        await client.write_gatt_char(CHAR_UUID, p58, response=False)
        await asyncio.sleep(3.0)

        # TEST 6: Built-in 2-Color Streaming: Pattern #46 (Forward Streaming RD/GN) or #50 (YE/BU)
        print("\n▶ Test 6: Built-in 2-Color Streaming Pattern #50 ('Streaming Yellow/Blue')")
        p50 = bytes([0x7B, 0xFF, 0x03, 50, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF])
        await client.write_gatt_char(CHAR_UUID, p50, response=False)
        await asyncio.sleep(3.0)

        # Restore solid soft white
        print("\nResetting to neutral soft white...")
        white_frame = bytes([0x7B, 0xFF, 0x07, 100, 100, 100, 0x00, 0xFF, 0xBF])
        await client.write_gatt_char(CHAR_UUID, white_frame, response=False)
        await asyncio.sleep(0.5)

        print("\n" + "=" * 70)
        print("🏁 Test sequence finished!")
        print("=" * 70)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
