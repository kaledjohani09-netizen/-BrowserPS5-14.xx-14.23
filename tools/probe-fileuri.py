#!/usr/bin/env python3
"""Probe elfldr's file: URI path and print its response.

Usage: python3 tools/probe-fileuri.py <console-ip> <absolute-console-path> [--port 9021]

Use a known non-ELF file first (for example boot-payload.log). If elfldr
returns "Error spawning payload", it parsed the URI and read the file; the
file is simply not a loadable ELF. "Error reading URI payload" means the
request parser or file read failed.
"""
import argparse
import socket
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("console_ip", help="PS5 IP address")
    parser.add_argument("console_path", help="absolute path on the PS5, e.g. /data/homebrew/browserps5-rn/boot-payload.log")
    parser.add_argument("--port", type=int, default=9021, help="elfldr port (default: 9021)")
    parser.add_argument("--timeout", type=float, default=5.0, help="socket timeout in seconds (default: 5)")
    args = parser.parse_args()

    if not args.console_path.startswith("/"):
        parser.error("console_path must be absolute (start with '/')")
    try:
        request = f"file:{args.console_path}\n".encode("ascii")
    except UnicodeEncodeError:
        parser.error("console_path must contain ASCII characters only")

    print(f"Connecting to {args.console_ip}:{args.port}")
    print(f"Request: {request[:-1].decode('ascii')}")
    response = bytearray()
    try:
        with socket.create_connection((args.console_ip, args.port), timeout=args.timeout) as sock:
            sock.settimeout(args.timeout)
            sock.sendall(request)
            sock.shutdown(socket.SHUT_WR)
            while True:
                try:
                    chunk = sock.recv(4096)
                except socket.timeout:
                    print(f"Timed out waiting for response after {args.timeout:g}s")
                    break
                if not chunk:
                    break
                response.extend(chunk)
    except OSError as exc:
        print(f"Connection failed: {exc}", file=sys.stderr)
        return 2

    text = response.decode("utf-8", errors="replace").replace("\x00", "").strip()
    if text:
        print(f"Loader response: {text}")
        if "Error reading URI payload" in text:
            print("Diagnosis: URI parsing or file read failed.")
        elif "Error spawning payload" in text:
            print("Diagnosis: URI was parsed and file content read; loader could not spawn it (expected for a non-ELF probe file).")
        else:
            print("Diagnosis: inspect the loader response and device logs.")
    else:
        print("No text error response. The loader may have accepted the request; check the console and title logs.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
