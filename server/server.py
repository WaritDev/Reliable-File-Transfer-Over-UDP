"""
server.py — UDP file server with Stop-and-Wait ARQ and fault injection.

Usage:
    python3 server.py <port> [--loss P] [--corrupt Q] [--seed S]
"""
from __future__ import annotations
import argparse
import os
import random
import socket
from typing import Optional

from shared.proto import (
    T_DATA,
    T_ACK,
    T_REQ,
    T_EOF,
    T_ERR,
    CHUNK_SIZE,
    pack_packet,
    verify_and_unpack,
    maybe_drop_or_corrupt,
)

# Stop-and-wait timers (seconds)
TIMEOUT_BASE = 0.30
MAX_BACKOFF = 2.00


def send_with_faults(
    sock: socket.socket,
    data: bytes,
    addr,
    loss: float,
    corrupt: float,
    rnd: random.Random,
) -> None:
    """Send data with optional simulated loss/corruption."""
    out = maybe_drop_or_corrupt(data, loss, corrupt, rnd)
    if out is not None:
        sock.sendto(out, addr)


def serve(port: int, loss: float, corrupt: float, seed: Optional[int]) -> None:
    """Main server loop: wait for REQ, then send file using Stop-and-Wait ARQ."""
    rnd = random.Random(42 if seed is None else seed)

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("0.0.0.0", port))
    sock.settimeout(5.0)

    print(f"[SERVER] udp://0.0.0.0:{port} loss={loss} corrupt={corrupt} seed={seed if seed is not None else 42}")

    while True:
        try:
            data, addr = sock.recvfrom(4096)
        except socket.timeout:
            continue

        req = verify_and_unpack(data)
        if not req or req["type"] != T_REQ:
            continue

        filename = req["payload"].decode("utf-8", errors="ignore")
        print(f"[REQ] {addr} -> {filename}")

        if not (os.path.exists(filename) and os.path.isfile(filename)):
            send_with_faults(sock, pack_packet(T_ERR), addr, loss, corrupt, rnd)
            print("[ERR] file not found")
            continue

        seq = 0
        with open(filename, "rb") as f:
            while True:
                chunk = f.read(CHUNK_SIZE)
                if not chunk:
                    # send EOF and wait for its ACK (with exponential backoff)
                    eof_pkt = pack_packet(T_EOF, seq=seq)
                    backoff = TIMEOUT_BASE
                    while True:
                        send_with_faults(sock, eof_pkt, addr, loss, corrupt, rnd)
                        sock.settimeout(backoff)
                        try:
                            data, _ = sock.recvfrom(4096)
                            ack = verify_and_unpack(data)
                            if ack and ack["type"] == T_ACK and ack["ack"] == seq:
                                print(f"[EOF-ACK] seq={seq}")
                                break
                        except socket.timeout:
                            backoff = min(backoff * 2, MAX_BACKOFF)
                    break

                pkt = pack_packet(T_DATA, seq=seq, payload=chunk)
                backoff = TIMEOUT_BASE
                while True:
                    send_with_faults(sock, pkt, addr, loss, corrupt, rnd)
                    sock.settimeout(backoff)
                    try:
                        data, _ = sock.recvfrom(4096)
                        ack = verify_and_unpack(data)
                        if ack and ack["type"] == T_ACK and ack["ack"] == seq:
                            print(f"[OK] seq={seq} len={len(chunk)}")
                            seq += 1
                            break
                    except socket.timeout:
                        backoff = min(backoff * 2, MAX_BACKOFF)


def main() -> None:
    ap = argparse.ArgumentParser(description="Reliable File Transfer over UDP — Server (Stop-and-Wait)")
    ap.add_argument("port", type=int, help="UDP port to bind")
    ap.add_argument("--loss", type=float, default=0.0, help="drop probability [0..1]")
    ap.add_argument("--corrupt", type=float, default=0.0, help="bit-flip probability [0..1]")
    ap.add_argument("--seed", type=int, default=None, help="random seed for reproducibility")
    args = ap.parse_args()
    serve(args.port, args.loss, args.corrupt, args.seed)


if __name__ == "__main__":
    main()
