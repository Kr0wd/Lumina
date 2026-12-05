#!/usr/bin/env python3
"""
Interactive Pattern & Multi-Color Explorer for LEDDMX-03
Allows you to test different built-in multi-color, streaming, and center-split patterns,
and control their speed live.
"""

import asyncio
import sys
from bleak import BleakClient, BleakScanner

MAC_ADDRESS = "AA:BB:CC:DD:EE:FF"
CHAR_UUID = "0000ffe1-0000-1000-8000-00805f9b34fb"

FEATURED_PATTERNS = {
    "1": ("Forward Dreaming", 1, "Smooth multi-color flowing rainbow (proven to work)"),
    "2": ("Forward RD/GN/BU", 5, "Multi-color flow: Red, Green, Blue"),
    "3": ("Forward YE/CN/VT", 7, "Multi-color flow: Yellow, Cyan, Violet"),
    "4": ("Streaming Red & Green", 45, "Dual streaming: Red and Green"),
    "5": ("Streaming Yellow & Blue", 49, "Dual streaming: Yellow and Blue"),
    "6": ("Open Curtain 7 Colors", 57, "Spatial Center Split: spreads from center outward"),
    "7": ("Open Curtain RD/GN/BU", 59, "Spatial Center Split: Red, Green, Blue"),
    "8": ("Red Running on Blue", 184, "Dual-color overlay: Red pulses over Blue base"),
}


async def main():
    print("=" * 70)
    print("✨ LUMINA Interactive Multi-Color & Split Pattern Explorer")
    print("=" * 70)
    print(f"Connecting to {MAC_ADDRESS}...")

    device = await BleakScanner.find_device_by_address(MAC_ADDRESS, timeout=8.0)
    if not device:
        print(f"❌ Controller {MAC_ADDRESS} not found! Is it plugged in?")
        return 1

    async with BleakClient(device, timeout=20.0) as client:
        print("✓ Connected to LED strip!\n")

        # 1. Always Power ON first
        power_on = bytes([0x7B, 0xFF, 0x04, 0x03, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF])
        await client.write_gatt_char(CHAR_UUID, power_on, response=False)
        await asyncio.sleep(0.3)

        current_speed = 50

        while True:
            print("\n--- Available Patterns ---")
            for key, (name, pid, desc) in FEATURED_PATTERNS.items():
                print(f"  [{key}] Pattern #{pid:3d}: {name:<26} ({desc})")
            print("  [s] Test Audio Speed Modulation (Simulates music beat speeds)")
            print("  [q] Quit")

            choice = input("\nEnter choice (1-8, s, q): ").strip().lower()

            if choice == "q":
                print("Exiting...")
                break

            elif choice == "s":
                print("\n🎵 Simulating music audio reaction (modulating speed)...")
                print("   - Low energy music: Slow flow (Speed = 15)...")
                await client.write_gatt_char(CHAR_UUID, bytes([0x7B, 0xFF, 0x02, 15, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF]), response=False)
                await asyncio.sleep(3.0)

                print("   - Beat drop / Kick surge: Fast flow (Speed = 95)...")
                await client.write_gatt_char(CHAR_UUID, bytes([0x7B, 0xFF, 0x02, 95, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF]), response=False)
                await asyncio.sleep(3.0)

                print("   - Steady rhythm: Medium flow (Speed = 50)...")
                await client.write_gatt_char(CHAR_UUID, bytes([0x7B, 0xFF, 0x02, 50, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF]), response=False)
                await asyncio.sleep(2.0)
                print("✓ Speed modulation test complete.")

            elif choice in FEATURED_PATTERNS:
                name, pid, desc = FEATURED_PATTERNS[choice]
                print(f"\n▶ Sending Pattern #{pid} ('{name}')...")
                frame = bytes([0x7B, 0xFF, 0x03, pid, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF])
                await client.write_gatt_char(CHAR_UUID, frame, response=False)
                await asyncio.sleep(0.2)
                # Ensure speed is set
                speed_frame = bytes([0x7B, 0xFF, 0x02, current_speed, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF])
                await client.write_gatt_char(CHAR_UUID, speed_frame, response=False)
                print(f"✓ Pattern #{pid} is now ACTIVE on your strip! Check your LEDs.")
            else:
                try:
                    custom_id = int(choice)
                    if 1 <= custom_id <= 210:
                        print(f"\n▶ Sending Custom Pattern ID #{custom_id}...")
                        frame = bytes([0x7B, 0xFF, 0x03, custom_id, 0xFF, 0xFF, 0xFF, 0xFF, 0xBF])
                        await client.write_gatt_char(CHAR_UUID, frame, response=False)
                        print(f"✓ Pattern #{custom_id} sent!")
                except ValueError:
                    print("Invalid option. Please choose 1-8, s, or q.")

    return 0


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except KeyboardInterrupt:
        print("\nProgram stopped.")
        sys.exit(0)
