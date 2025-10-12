# Shared protocol: packet format, checksum, flags, fault injection
from __future__ import annotations
import struct
import random
from typing import Optional

# Protocol constants
MAGIC = b"RF"
VER = 1

# Packet types
T_DATA, T_ACK, T_REQ, T_EOF, T_ERR = 0, 1, 2, 3, 4

# Flags
FLAG_EOF = 0x01

# Header: Magic(2) | Ver(1) | Type(1) | Seq(4) | Ack(4) | Len(2) | Flags(1) | Rsv(1) | Checksum(2)
HDR_FMT = "!2sBBIIHBBH"
HDR_SIZE = struct.calcsize(HDR_FMT)

# Application tuning
CHUNK_SIZE = 1024  # bytes per data packet

def internet_checksum(data: bytes) -> int:
    """
    16-bit one's complement Internet checksum (RFC 1071).
    Covers header+payload; caller should pass header with checksum field zeroed.
    """
    if len(data) & 1:
        data += b"\x00"
    s = 0
    for i in range(0, len(data), 2):
        s += int.from_bytes(data[i : i + 2], "big")
        s = (s & 0xFFFF) + (s >> 16)
    s = (s & 0xFFFF) + (s >> 16)
    return (~s) & 0xFFFF

def pack_packet(ptype: int, seq: int = 0, ack: int = 0, flags: int = 0, payload: bytes = b"") -> bytes:
    """
    Build a packet and fill checksum.
    Returns raw bytes ready to send.
    """
    header_wo_cksum = struct.pack(HDR_FMT, MAGIC, VER, ptype, seq, ack, len(payload), flags, 0, 0)
    raw = header_wo_cksum + payload
    cksum = internet_checksum(raw)
    header = struct.pack(HDR_FMT, MAGIC, VER, ptype, seq, ack, len(payload), flags, 0, cksum)
    return header + payload

def verify_and_unpack(packet: bytes) -> Optional[dict]:
    """
    Verify packet integrity and unpack fields.
    Returns dict with keys: type, seq, ack, len, flags, payload; or None if invalid.
    """
    if len(packet) < HDR_SIZE:
        return None
    try:
        magic, ver, ptype, seq, ack, length, flags, rsv, cksum = struct.unpack(HDR_FMT, packet[:HDR_SIZE])
    except struct.error:
        return None
    if magic != MAGIC or ver != VER or len(packet) != HDR_SIZE + length:
        return None
    # zero checksum field for verification
    tmp = packet[:HDR_SIZE - 2] + b"\x00\x00" + packet[HDR_SIZE:]
    if internet_checksum(tmp) != cksum:
        return None
    return {
        "type": ptype,
        "seq": seq,
        "ack": ack,
        "len": length,
        "flags": flags,
        "payload": packet[HDR_SIZE:],
    }

def maybe_drop_or_corrupt(
    data: bytes, loss_rate: float = 0.0, corrupt_rate: float = 0.0, rnd: Optional[random.Random] = None
) -> Optional[bytes]:
    """
    Fault injection helper.
    Return None to simulate drop, or possibly corrupted bytes to simulate bit-flip.
    """
    rnd = rnd or random
    if loss_rate > 0.0 and rnd.random() < loss_rate:
        return None
    if corrupt_rate > 0.0 and data and rnd.random() < corrupt_rate:
        i = rnd.randrange(len(data))
        data = data[:i] + bytes([data[i] ^ 0xFF]) + data[i + 1 :]
    return data