#!/usr/bin/env bash
# BrowserPS5-14.23-Study — test-sdk-hello.sh (Linux/macOS)
#
# Sends the OFFICIAL ps5-payload-sdk hello_world.elf (built by the SDK
# authors, not by us) to elfldr 9021 with a plain Python socket write and
# a full diagnostic printout. Purpose: isolate whether the console/elfldr
# setup itself accepts ANY payload on 14.23.
#
# Expected on a healthy setup: notification "Hello, world!" on screen.
# If even this official sample powers off the console or does nothing,
# the problem is the elfldr/exploit setup on the console — not our code.
#
# Usage: bash tools/test-sdk-hello.sh <console-ip> [path/to/payload.elf]
set -euo pipefail

IP="${1:?usage: bash tools/test-sdk-hello.sh <console-ip> [payload.elf]}"
PAYLOAD="${2:-}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
if [ -z "$PAYLOAD" ]; then
    PAYLOAD="$HERE/payload/diag/sdk_hello_world.elf"
fi
[ -f "$PAYLOAD" ] || { echo "test-sdk-hello: official sample not found: $PAYLOAD" >&2; exit 1; }

echo "test-sdk-hello: payload = $PAYLOAD"
echo "test-sdk-hello: size = $(stat -c%s "$PAYLOAD") bytes"
echo "test-sdk-hello: first 4 bytes = $(head -c4 "$PAYLOAD" | od -An -tx1 | tr -d ' \n') (expect 7f 45 4c 46 = ELF)"
echo "test-sdk-hello: connecting to $IP:9021 ..."
python3 - "$IP" "$PAYLOAD" <<'PY'
import socket, sys, time
ip, path = sys.argv[1], sys.argv[2]
data = open(path, "rb").read()
s = socket.socket()
s.settimeout(10)
t0 = time.time()
try:
    s.connect((ip, 9021))
except OSError as e:
    print(f"FAIL cannot connect to {ip}:9021 : {e}")
    print("test-sdk-hello: elfldr is NOT listening on 9021 (or wrong IP). Re-run the jailbreak so elfldr starts.")
    sys.exit(1)
print(f"test-sdk-hello: connected in {int((time.time()-t0)*1000)} ms")
s.sendall(data)
print(f"test-sdk-hello: sent all {len(data)} bytes. Waiting 3s — watch the console screen NOW.")
time.sleep(3)
s.close()
print("test-sdk-hello: done. Did 'Hello, world!' appear on the console?")
PY
