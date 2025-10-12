#!/usr/bin/env python3
"""
client_gbn.py — UDP file receiver for Go-Back-N.

Usage:
    python3 client_gbn.py <server_ip> <port> <filename>

Implements cumulative ACKs as expected by a GBN sender.
"""
from __future__ import annotations
import argparse
import hashlib
import os
import socket

from shared.proto import (
    verify_and_unpack,
    pack_packet,
    T_DATA,
    T_ACK,
    T_REQ,
    T_EOF,
    T_ERR,
)


def sha256sum(path: str) -> str:
    """Return SHA-256 hex digest of a file."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def run_client(server_ip: str, port: int, filename: str) -> int:
    outname = f"recv_{os.path.basename(filename)}"
    tmpname = f"{outname}.part"

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(2.0)

    # Initial request (idempotent)
    req = pack_packet(T_REQ, payload=filename.encode("utf-8"))
    sock.sendto(req, (server_ip, port))

    expected = 0          # next in-order sequence number
    total_bytes = 0

    with open(tmpname, "wb") as out:
        while True:
            try:
                data, addr = sock.recvfrom(4096 + 1500)
            except socket.timeout:
                # No progress: re-send REQ to poke sender
                sock.sendto(req, (server_ip, port))
                continue

            pkt = verify_and_unpack(data)
            if not pkt:
                # Corrupted packet: re-ACK last in-order if any
                if expected > 0:
                    sock.sendto(pack_packet(T_ACK, ack=expected - 1), addr)
                continue

            if pkt["type"] == T_ERR:
                print("[ERROR] server reported error")
                try:
                    os.remove(tmpname)
                except FileNotFoundError:
                    pass
                return 2

            if pkt["type"] == T_DATA:
                seq = pkt["seq"]
                if seq == expected:
                    # In-order: write and cumulatively ACK
                    out.write(pkt["payload"])
                    total_bytes += len(pkt["payload"])
                    sock.sendto(pack_packet(T_ACK, ack=seq), addr)
                    expected += 1
                    if expected % 100 == 0:
                        print(f"[RECV] seq={seq} written, expected={expected}")
                elif seq < expected:
                    # Duplicate: re-ACK that seq (still cumulative)
                    sock.sendto(pack_packet(T_ACK, ack=seq), addr)
                else:
                    # Out-of-order: discard and ACK last in-order
                    if expected > 0:
                        sock.sendto(pack_packet(T_ACK, ack=expected - 1), addr)

            elif pkt["type"] == T_EOF:
                # EOF seq == number of data chunks (N).
                # Only ACK EOF when we have all data (expected == N).
                eof_seq = pkt["seq"]
                if expected == eof_seq:
                    sock.sendto(pack_packet(T_ACK, ack=eof_seq), addr)
                    print("[RECV] EOF received, ACK sent")
                    break
                else:
                    # Still missing data: ACK last in-order to trigger retransmission.
                    if expected > 0:
                        sock.sendto(pack_packet(T_ACK, ack=expected - 1), addr)
                    # keep waiting for missing data; do NOT break

    os.replace(tmpname, outname)
    print(f"[DONE] saved to {outname} ({total_bytes} bytes)")
    print(f"[SHA-256] {outname}: {sha256sum(outname)}")
    return 0


def main() -> None:
    ap = argparse.ArgumentParser(description="GBN UDP file client")
    ap.add_argument("server_ip")
    ap.add_argument("port", type=int)
    ap.add_argument("filename")
    args = ap.parse_args()
    raise SystemExit(run_client(args.server_ip, args.port, args.filename))


if __name__ == "__main__":
    main()