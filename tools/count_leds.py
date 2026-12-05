import socket
import time
import sys

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TARGET_IP = "192.168.1.100"
TARGET_PORT = 4048
MAX_LEDS = 300
DELAY_PER_LED = 0.12  # seconds per LED (~8 LEDs per second, comfortable to follow)

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
target = (TARGET_IP, TARGET_PORT)

def send_frame(colors):
    data_len = len(colors)
    header = bytearray([
        0x41, 0x01, 0x01, 0x01,
        0x00, 0x00, 0x00, 0x00,
        (data_len >> 8) & 0xFF, data_len & 0xFF
    ])
    sock.sendto(header + bytes(colors), target)

def main():
    print("=" * 60)
    print("📏 LUMINA // Interactive LED Counter & Milestone Ruler")
    print("=" * 60)
    print(f"Target: {TARGET_IP}:{TARGET_PORT}")
    print(f"Lighting up LEDs 1 by 1 from LED 1 up to {MAX_LEDS}...")
    print("Color Legend:")
    print("  * Current LED:        BRIGHT WHITE")
    print("  * Standard LEDs:      CYAN / ICE BLUE")
    print("  * Every 10th LED:     RED (10, 20, 30, 40, ...)")
    print("  * Every 50th LED:     GOLD / GREEN (50, 100, 150, 200, ...)")
    print("-" * 60)
    print("Watch your physical strip! When the light reaches the very last LED,")
    print("note the LED number printed on your screen!\n")

    # Clear to black first
    send_frame([0, 0, 0] * MAX_LEDS)
    time.sleep(0.5)

    buffer = [[0, 0, 0] for _ in range(MAX_LEDS)]

    try:
        for idx in range(MAX_LEDS):
            led_num = idx + 1

            # Decide color for previously lit LEDs
            if idx > 0:
                prev = idx - 1
                p_num = prev + 1
                if p_num % 50 == 0:
                    buffer[prev] = [0, 255, 0]        # Milestone 50: Green
                elif p_num % 10 == 0:
                    buffer[prev] = [255, 0, 0]        # Milestone 10: Red
                else:
                    buffer[prev] = [0, 120, 255]      # Standard: Cyan Blue

            # Current active tip is Bright White
            buffer[idx] = [255, 255, 255]

            # Flatten and send
            flat = [c for led in buffer for c in led]
            send_frame(flat)

            # Print status
            if led_num % 50 == 0:
                print(f"🌟 >>> MILESTONE: LED #{led_num:3d} (GREEN MARKER)")
            elif led_num % 10 == 0:
                print(f"📍 >>> MARKER:    LED #{led_num:3d} (RED MARKER)")
            else:
                sys.stdout.write(f"\rCounting: LED #{led_num:3d} ...")
                sys.stdout.flush()

            time.sleep(DELAY_PER_LED)

    except KeyboardInterrupt:
        print(f"\nPaused at LED #{led_num}!")

    print("\n" + "=" * 60)
    print("Counting run complete! Keeping the milestone markers lit.")
    print("=" * 60)

    # Keep markers lit for 10 seconds so user can inspect
    t_end = time.time() + 15
    while time.time() < t_end:
        send_frame(flat)
        time.sleep(0.5)

if __name__ == "__main__":
    main()
