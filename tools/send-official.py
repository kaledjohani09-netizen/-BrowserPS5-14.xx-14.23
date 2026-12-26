#!/usr/bin/env python3
"""Send a payload to elfldr exactly like the official prospero-deploy:
raw TCP write of the whole file, connection kept OPEN (no shutdown,
no early close). socat -t 9999999 semantics replicated in pure Python
so it works on Windows too (no socat/nc needed).

Usage: python3 send-official.py <ip> <payload.elf> [port] [hold_seconds]
"""
import socket, sys, time

def main():
    if len(sys.argv) < 3:
        print("usage: send-official.py <ip> <payload.elf> [port] [hold_seconds]")
        return 1
    ip = sys.argv[1]
    path = sys.argv[2]
    port = int(sys.argv[3]) if len(sys.argv) > 3 else 9021
    hold = float(sys.argv[4]) if len(sys.argv) > 4 else 5.0
    data = open(path, "rb").read()
    print(f"send-official: {path}: {len(data)} bytes -> {ip}:{port}")
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(30)
    t0 = time.time()
    try:
        s.connect((ip, port))
    except OSError as e:
        print(f"send-official: FAIL cannot connect to {ip}:{port}: {e}")
        return 1
    print(f"send-official: connected in {int((time.time()-t0)*1000)} ms")
    s.sendall(data)
    print(f"send-official: sent all {len(data)} bytes; holding connection open "
          f"{hold:.0f}s like socat -t 9999999 (NO shutdown/close) ...")
    # Hold the connection open WITHOUT shutdown(SHUT_WR) — this is the
    # exact prospero-deploy/socat behavior. Closing early can make some
    # elfldr builds on 14.23 abort the transfer.
    time.sleep(hold)
    s.close()
    print("send-official: done. Watch the console now.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
