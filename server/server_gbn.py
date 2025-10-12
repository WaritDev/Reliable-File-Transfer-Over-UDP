"""
server_gbn.py — Reliable File Transfer using Go-Back-N over UDP.

Usage:
    python3 server_gbn.py <port> [--window W] [--timeout S] [--loss P] [--corrupt Q] [--seed S]
"""
from __future__ import annotations
import argparse
import os
import socket
import time
import random
from typing import Dict, Optional

from shared.proto import (
    CHUNK_SIZE,
    pack_packet,
    verify_and_unpack,
    maybe_drop_or_corrupt,
    T_DATA,
    T_ACK,
    T_REQ,
    T_EOF,
    T_ERR,
)

DEFAULT_WINDOW = 8
DEFAULT_TIMEOUT = 0.1  # seconds


def send_with_faults(
    sock: socket.socket,
    data: bytes,
    addr,
    loss: float,
    corrupt: float,
    rnd: random.Random,
) -> None:
    """Send data with simulated loss/corruption if enabled."""
    out = maybe_drop_or_corrupt(data, loss, corrupt, rnd)
    if out is not None:
        sock.sendto(out, addr)


def serve(
    port: int,
    window: int,
    timeout: float,
    loss: float,
    corrupt: float,
    seed: Optional[int],
) -> None:
    """Main GBN loop: accept REQ then transmit file with sliding window."""
    rnd = random.Random(42 if seed is None else seed)

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("0.0.0.0", port))
    sock.settimeout(0.2)

    print(f"[GBN-SERVER] udp://0.0.0.0:{port} W={window} timeout={timeout}s loss={loss} corrupt={corrupt}")

    while True:
        # Wait for a REQ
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

        # Build chunk list
        chunks = []
        with open(filename, "rb") as f:
            while True:
                b = f.read(CHUNK_SIZE)
                if not b:
                    break
                chunks.append(b)

        N = len(chunks)
        eof_seq = N  # EOF packet uses seq=N
        print(f"[INFO] chunks={N} EOF_seq={eof_seq}")

        base = 0               # first unacked seq
        next_seq = 0           # next seq to send
        wnd = window
        timer_start: Optional[float] = None  # single timer for 'base'
        outbox: Dict[int, bytes] = {}        # seq -> raw packet
        finished = False

        while not finished:
            # Send new data while window allows
            while next_seq < base + wnd and next_seq < N:
                pkt = pack_packet(T_DATA, seq=next_seq, payload=chunks[next_seq])
                outbox[next_seq] = pkt
                send_with_faults(sock, pkt, addr, loss, corrupt, rnd)
                print(f"[SENT] seq={next_seq} len={len(chunks[next_seq])}")
                if base == next_seq:
                    timer_start = time.time()
                next_seq += 1

            # Send EOF when all data queued and window allows
            if next_seq < base + wnd and next_seq == N and (eof_seq not in outbox):
                pkt = pack_packet(T_EOF, seq=eof_seq)
                outbox[eof_seq] = pkt
                send_with_faults(sock, pkt, addr, loss, corrupt, rnd)
                print(f"[SENT] EOF seq={eof_seq}")
                if base == eof_seq:
                    timer_start = time.time()
                next_seq = eof_seq + 1  # mark EOF as sent

            # Handle ACKs / timeouts
            try:
                data, _ = sock.recvfrom(4096)
                ackpkt = verify_and_unpack(data)
                if not ackpkt:
                    continue

                if ackpkt["type"] == T_ACK:
                    ack = ackpkt["ack"]
                    print(f"[ACK] {ack}")
                    if ack >= base:
                        base = ack + 1
                        # stop timer if window empty; otherwise restart
                        timer_start = time.time() if base < next_seq else None
                    if ack == eof_seq:
                        print("[DONE] EOF acknowledged")
                        finished = True

                elif ackpkt["type"] == T_REQ:
                    # Treat as keepalive; next timeout will trigger resend
                    print("[INFO] REQ received during transfer (ignored)")

            except socket.timeout:
                # Timeout on 'base' -> resend [base .. next_seq-1]
                if timer_start is not None and (time.time() - timer_start) >= timeout:
                    print(f"[TIMEOUT] base={base} next={next_seq} -> resend window")
                    for s in range(base, next_seq):
                        pkt = outbox.get(s)
                        if pkt:
                            send_with_faults(sock, pkt, addr, loss, corrupt, rnd)
                            print(f"[RESEND] seq={s}")
                    timer_start = time.time()

        print(f"[SESSION] finished {filename} -> {addr}")


def main() -> None:
    ap = argparse.ArgumentParser(description="GBN UDP file server")
    ap.add_argument("port", type=int)
    ap.add_argument("--window", type=int, default=DEFAULT_WINDOW, help="window size")
    ap.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="retransmission timeout (s)")
    ap.add_argument("--loss", type=float, default=0.0, help="drop probability [0..1]")
    ap.add_argument("--corrupt", type=float, default=0.0, help="bit-flip probability [0..1]")
    ap.add_argument("--seed", type=int, default=None, help="random seed")
    args = ap.parse_args()

    serve(args.port, args.window, args.timeout, args.loss, args.corrupt, args.seed)


if __name__ == "__main__":
    main()