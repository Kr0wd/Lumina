"""WLED audio sync packets: format from WLED's audioSyncPacket v2. Localhost only."""
import json
import socket
import struct
from dataclasses import replace

import pytest

from engine.audiosync import MULTICAST_HOST, SYNC_PORT, AudioSyncSender, build_packet
from engine.dsp import AudioFeatures

LAYOUT = "<6s2xffBx16s2xff"


def unpack(data):
    header, raw, smooth, peak, fft, magnitude, major = struct.unpack(LAYOUT, data)
    return header, raw, smooth, peak, list(fft), magnitude, major


def loud(**kw):
    d = dict(low=0.9, mid=0.5, high=0.2, energy=0.75, centroid=0.5, is_silent=False)
    d.update(kw)
    return replace(AudioFeatures.SILENT, **d)


def test_defaults_match_wled():
    assert (MULTICAST_HOST, SYNC_PORT) == ("239.0.0.1", 11988)


def test_packet_is_44_bytes_with_v2_header():
    data = build_packet(loud(), [0.5] * 32, peak=False)
    assert len(data) == 44
    assert data[:6] == b"00002\x00"


def test_levels_use_wled_scales():
    _, raw, smooth, _, _, magnitude, major = unpack(build_packet(loud(), [0.5] * 32, peak=False))
    assert raw == pytest.approx(0.75 * 255)
    assert smooth == pytest.approx(0.75 * 255)
    assert magnitude == pytest.approx(0.75 * 1024)
    assert major == pytest.approx(150 * (8000 / 150) ** 0.5, rel=1e-5)


def test_dominant_peak_hz_sets_major_peak():
    data = build_packet(loud(peak_hz=440.0), [0.5] * 32, peak=False)
    assert unpack(data)[6] == pytest.approx(440.0)


def test_live_note_uses_active_band_volume():
    feat = loud(low=0.1, mid=0.9, high=0.2, energy=0.35, peak_hz=440.0)
    _, raw, smooth, _, _, magnitude, major = unpack(build_packet(feat, [0.5] * 32, peak=False))
    assert raw == pytest.approx(0.9 * 255)
    assert smooth == pytest.approx(0.9 * 255)
    assert magnitude == pytest.approx(0.9 * 1024)
    assert major == pytest.approx(440.0)


def test_32_spectrum_bins_become_16_bands_and_clamp():
    bins = [0.0, 1.0] + [0.5] * 28 + [2.0, 2.0]
    fft = unpack(build_packet(loud(), bins, peak=False))[4]
    assert len(fft) == 16
    assert fft[0] == 128 and fft[1] == 128 and fft[-1] == 255


def test_silence_is_zero_and_major_peak_stays_in_wled_range():
    _, raw, smooth, peak, fft, magnitude, major = unpack(
        build_packet(AudioFeatures.SILENT, [0.0] * 32, peak=False))
    assert raw == smooth == magnitude == 0 and peak == 0 and not any(fft)
    assert 1.0 <= major <= 11025.0


def test_short_spectrum_does_not_raise():
    assert len(build_packet(loud(), [], peak=False)) == 44


@pytest.fixture
def receiver():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        s.settimeout(1.0)
        yield s


def test_sender_flags_a_peak_once_per_new_beat(receiver):
    sender = AudioSyncSender(host="127.0.0.1", port=receiver.getsockname()[1])
    try:
        peaks = []
        for count in (0, 0, 1, 1, 3, 3):
            assert sender.send(loud(beat_count=count), [0.5] * 32) is True
            peaks.append(unpack(receiver.recv(64))[3])
    finally:
        sender.close()
    assert peaks == [0, 0, 1, 0, 1, 0]


def test_send_survives_a_bad_host():
    sender = AudioSyncSender(host="256.256.256.256")
    assert sender.send(loud(), [0.5] * 32) is False
    assert sender.errors == 1
    sender.close()


def test_audio_category_comes_from_firmware_flags():
    effects = json.load(open("static/wled_effects.json", encoding="utf-8"))["effects"]
    sound = {e["name"] for e in effects if e.get("sound")}
    assert {"Freqmap", "Juggles", "Puddles", "Gravfreq", "Waterfall"} <= sound
    assert not {"Juggle", "Bpm", "Heartbeat"} & sound
    assert not {"GEQ", "Swirl"} & sound      # WLED draws these for 2D matrices only
    assert len(sound) == 28
