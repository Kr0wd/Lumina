"""Sends the PC's audio to WLED, so its own sound-reactive effects can follow the music.

WLED's AudioReactive usermod, in sync receive mode, takes these packets as its sound input.
Layout is WLED's audioSyncPacket v2: 44 bytes, little endian, header "00002".
"""
import socket
import struct

from engine.config import WLED_HOST
from engine.dsp import AudioFeatures

MULTICAST_HOST = "239.0.0.1"
SYNC_PORT = 11988

_PACKET = struct.Struct("<6s2xffBx16s2xff")
_HEADER = b"00002\x00"
_BANDS = 16
_MAX_MAGNITUDE = 1024.0     # WLED's sound effects expect roughly this range
_LOW_HZ = 150.0             # the range DspEngine maps its centroid onto
_HIGH_HZ = 8000.0


def build_packet(features: AudioFeatures, spectrum, peak: bool) -> bytes:
    """Build one packet. spectrum holds 32 bins in 0..1, averaged in pairs into WLED's 16 bands."""
    bands = bytearray(_BANDS)
    for i in range(min(_BANDS, len(spectrum) // 2)):
        level = (spectrum[2 * i] + spectrum[2 * i + 1]) / 2.0
        bands[i] = min(255, max(0, int(level * 255.0 + 0.5)))
    if features.peak_hz > 0.0:
        vol_level = max(features.energy, features.low, features.mid, features.high)
        volume = min(255.0, max(0.0, vol_level * 255.0))
        magnitude = vol_level * _MAX_MAGNITUDE
        major_hz = features.peak_hz
    else:
        volume = features.energy * 255.0
        magnitude = features.energy * _MAX_MAGNITUDE
        major_hz = _LOW_HZ * (_HIGH_HZ / _LOW_HZ) ** features.centroid
    return _PACKET.pack(_HEADER, volume, volume, 1 if peak else 0, bytes(bands),
                        magnitude, min(11025.0, max(1.0, major_hz)))


def _lan_address(host: str) -> str | None:
    """The local address that reaches host. Connecting a UDP socket sends nothing."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect((host, 9))
            return s.getsockname()[0]
    except OSError:
        return None


class AudioSyncSender:
    """Non-blocking and safe to call from the audio thread. It never raises on network errors."""

    def __init__(self, host: str = MULTICAST_HOST, port: int = SYNC_PORT, lan_host: str = WLED_HOST):
        self.errors = 0
        self._last_beats: int | None = None
        self._address = None
        self._unicast_address = None
        self._sock = None
        try:
            self._address = (socket.gethostbyname(host), port)
            if lan_host and lan_host != host and lan_host not in ("127.0.0.1", "localhost"):
                try:
                    self._unicast_address = (socket.gethostbyname(lan_host), port)
                except OSError:
                    self._unicast_address = None
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._sock.setblocking(False)
            self._sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
            # Virtual network adapters can capture multicast, so name the one that reaches WLED.
            local = _lan_address(lan_host)
            if local and local != "127.0.0.1":
                self._sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(local))
        except OSError:
            self.close()

    def send(self, features: AudioFeatures, spectrum) -> bool:
        if self._sock is None:
            self.errors += 1
            return False
        beats = features.beat_count
        peak = self._last_beats is not None and beats != self._last_beats
        self._last_beats = beats
        pkt = build_packet(features, spectrum, peak)
        success = False
        try:
            self._sock.sendto(pkt, self._address)
            success = True
        except OSError:
            pass
        if self._unicast_address is not None:
            try:
                self._sock.sendto(pkt, self._unicast_address)
                success = True
            except OSError:
                pass
        if not success:
            self.errors += 1
        return success

    def close(self) -> None:
        if self._sock is not None:
            self._sock.close()
            self._sock = None
