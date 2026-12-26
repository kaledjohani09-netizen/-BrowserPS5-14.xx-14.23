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
# Usage:
#   ./start-all.sh 192.168.1.50 [path-to-boot.elf]
# boot.elf defaults to ../dist/boot.elf next to this script's repo.
set -euo pipefail

ip="${1:?usage: $0 <console-ip> [boot.elf]}"
here="$(cd "$(dirname "$0")/.." && pwd)"
boot_elf="${2:-$here/dist/boot.elf}"
port="${PORT:-9021}"

[ -f "$boot_elf" ] || { echo "error: boot payload not found: $boot_elf (build first: bash tools/build-all.sh)" >&2; exit 1; }

echo "start-all: sending boot payload ($boot_elf) to $ip:$port ..."
nc -w 60 "$ip" "$port" < "$boot_elf" >/dev/null || true
echo "start-all: payload sent. First boot copies ~230 MB to /data/homebrew (watch the notification)."
echo "start-all: wait for 'browser starting', then open BrowserPS5 RN from the home screen."
