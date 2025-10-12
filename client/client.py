from __future__ import annotations
import argparse
import hashlib
import os
import socket
from typing import Optional

from shared.proto import (
    T_DATA,
    T_ACK,
    T_REQ,
    T_EOF,
    T_ERR,
    pack_packet,
    verify_and_unpack,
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

    # Send idempotent request
    req = pack_packet(T_REQ, payload=filename.encode("utf-8"))
    sock.sendto(req, (server_ip, port))

    expected = 0  # next in-order sequence number
    total_bytes = 0

    with open(tmpname, "wb") as out:
        while True:
            try:
                data, addr = sock.recvfrom(4096 + 1500)
            except socket.timeout:
                # No progress -> re-send REQ to poke the sender
                sock.sendto(req, (server_ip, port))
                continue

            pkt = verify_and_unpack(data)
            if not pkt:
                # Bad checksum/malformed -> ignore (sender will retransmit)
                continue

            if pkt["type"] == T_ERR:
                print("[ERROR] server reported error (file not found)")
                try:
                    os.remove(tmpname)
                except FileNotFoundError:
                    pass
                return 2

            if pkt["type"] == T_DATA:
                if pkt["seq"] == expected:
                    out.write(pkt["payload"])
                    total_bytes += len(pkt["payload"])
                    sock.sendto(pack_packet(T_ACK, ack=expected), addr)
                    expected += 1
                elif pkt["seq"] < expected:
                    # Duplicate -> re-ACK last seen seq
                    sock.sendto(pack_packet(T_ACK, ack=pkt["seq"]), addr)
                # If seq > expected: out-of-order for stop-and-wait -> ignore

            elif pkt["type"] == T_EOF:
                # ACK EOF with current expected (EOF seq == N)
                sock.sendto(pack_packet(T_ACK, ack=expected), addr)
                break

    os.replace(tmpname, outname)
    print(f"[DONE] saved to {outname} ({total_bytes} bytes)")
    print(f"[SHA-256] {outname}: {sha256sum(outname)}")
    return 0


def main() -> None:
    ap = argparse.ArgumentParser(description="Reliable File Transfer over UDP — Client (Stop-and-Wait)")
    ap.add_argument("server_ip", help="server IP/hostname")
    ap.add_argument("port", type=int, help="server UDP port")
    ap.add_argument("filename", help="remote filename to request")
    args = ap.parse_args()
    raise SystemExit(run_client(args.server_ip, args.port, args.filename))


if __name__ == "__main__":
    main()