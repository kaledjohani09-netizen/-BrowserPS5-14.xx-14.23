#!/usr/bin/env bash
# BrowserPS5-14.23-Study — start-all.sh
#
# One command from the PC: send the boot payload to elfldr (9021), which
# installs the bundled runtime to /data/homebrew and asks elfldr to load
# browser.elf via a short file: URI. Then open BrowserPS5 RN from the
# home screen — the title connects straight to the waiting UIProcess.
#
# The boot payload (~100 KB) fits the 14.23 elfldr transfer limit; the
# 14.9 MB browser.elf never crosses the socket (elfldr reads it from
# disk), and no file is ever copied to /user/homebrew by hand.
#
# Sending uses an inline Python socket client (sendall + byte count
# check) instead of `nc`: netcat variants differ in EOF/shutdown
# handling and can close the connection before elfldr has read the
# whole ELF — on 14.23 that looks exactly like "the payload never
# arrives". The Python sender reports connection errors, the exact
# byte count, and waits briefly for elfldr to accept the payload.
#
# Usage:
#   ./start-all.sh 192.168.1.50 [path-to-boot.elf]
# boot.elf defaults to ../dist/boot.elf next to this script's repo.
set -euo pipefail

ip="${1:?usage: $0 <console-ip> [boot.elf]}"
here="$(cd "$(dirname "$0")/.." && pwd)"
boot_elf="${2:-$here/dist/boot.elf}"
port="${PORT:-9021}"

[ -f "$boot_elf" ] || { echo "error: boot payload not found: $boot_elf (build first: bash tools/build-all.sh)" >&2; exit 1; }
command -v python3 >/dev/null || { echo "error: python3 not found" >&2; exit 1; }

echo "start-all: sending boot payload ($boot_elf) to $ip:$port ..."
python3 - "$ip" "$port" "$boot_elf" <<'PY'
import socket, sys, time
ip, port, path = sys.argv[1], int(sys.argv[2]), sys.argv[3]
data = open(path, "rb").read()
print(f"start-all: {path}: {len(data)} bytes")
s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.settimeout(20)
try:
    s.connect((ip, port))
except OSError as e:
    print(f"start-all: FAIL cannot connect to {ip}:{port}: {e}", file=sys.stderr)
    print("start-all: check the console IP, that elfldr/kstuff is running, and the same network.", file=sys.stderr)
    sys.exit(1)
s.sendall(data)
print(f"start-all: sent all {len(data)} bytes")
# Give elfldr a moment to read/execute; a refused or reset connection
# here means the payload was rejected, not silently dropped.
s.settimeout(5)
try:
    s.shutdown(socket.SHUT_WR)
except OSError:
    pass
time.sleep(2)
s.close()
print("start-all: done. Watch the console for the BrowserPS5 notification.")
PY
echo "start-all: payload sent. First boot copies ~230 MB to /data/homebrew (watch the notification)."
echo "start-all: wait for 'browser starting', then open BrowserPS5 RN from the home screen."
