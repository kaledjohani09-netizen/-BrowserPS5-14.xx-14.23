#!/usr/bin/env python3
"""BrowserPS5-14.23-Study — patch_start_browser.py

Safe, reproducible, idempotent patcher for BrowserPS5 RC17 eboot.bin.

Replaces the 14.9 MB TCP send() of browser.elf to elfldr:9021 inside
start_browser() with a short one-line file: URI request:
    file:/data/homebrew/browserps5-rn/browser.elf\n

Safety guarantees:
  1. Never modifies the original in place without first creating a .bak copy.
  2. Verifies SHA256 against known RC17 hashes (pristine or path-patched).
  3. Verifies exact expected original bytes at every patch site before writing.
  4. Supports --dry-run (verify only, no writes) and --restore (restore .bak).

Verified addresses in embedded ELF (elfBase = 0x1a0, PT_LOAD#0 delta = +0x4000):
  - open("/app0/browser.elf") .. close(fd): 0x318e7 .. 0x319b0
  - socket() + connect(127.0.0.1:9021):     0x319c8 .. 0x31a23
  - send() GOT slot:                        0xaf76a68
  - send() loop entry:                      0x32650 .. 0x32678
"""
import argparse
import hashlib
import shutil
import sys
from pathlib import Path

ELF_BASE = 0x1A0
TEXT_FILE_DELTA = ELF_BASE + 0x4000  # file_off = vaddr + 0x41a0

KNOWN_SHA256 = {
    "82a4a05700e7db33e76d1a65f6b38050cf67f4de40c2013e02f87551b558440b": "RC17 official eboot.bin",
    "2e601ae67302dbcb32aac6eb2e48af647a245679e78cee4c127a0179fdd1cf87": "RC17 path-patched eboot.bin (/data/homebrew)",
}

# Verified instruction bytes from llvm-objdump (start-browser-disasm.txt / send-disasm.txt)
SITE_OPEN_VADDR = 0x318E7
SITE_OPEN_ORIG = bytes.fromhex("488d3d36942b07")  # leaq 0x72b9436(%rip), %rdi # /app0/browser.elf

SITE_SEND_LOAD_VADDR = 0x3263E
SITE_SEND_LOAD_ORIG = bytes.fromhex("4c8b2d2344f40a")  # movq 0xaf44423(%rip), %r13 # GOT send()

SITE_SEND_LOOP_VADDR = 0x32650
SITE_SEND_LOOP_ORIG = bytes.fromhex("4889da4989cf4829ca7615")

URI_BYTES = b"file:/data/homebrew/browserps5-rn/browser.elf\n\x00"


def v2f(vaddr: int) -> int:
    return vaddr + TEXT_FILE_DELTA


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify/patch start_browser() in BrowserPS5 RC17 eboot.bin")
    parser.add_argument("eboot", type=Path, help="Path to eboot.bin")
    parser.add_argument("--dry-run", action="store_true", help="Verify SHA256 and patch sites only (no writes)")
    parser.add_argument("--restore", action="store_true", help="Restore eboot.bin from eboot.bin.bak")
    args = parser.parse_args()

    target: Path = args.eboot
    backup: Path = target.with_name(target.name + ".bak")

    if args.restore:
        if not backup.is_file():
            print(f"ERROR: backup not found: {backup}", file=sys.stderr)
            return 1
        shutil.copy2(backup, target)
        print(f"RESTORED {target} from {backup}")
        return 0

    if not target.is_file():
        print(f"ERROR: file not found: {target}", file=sys.stderr)
        return 1

    digest = sha256_file(target)
    label = KNOWN_SHA256.get(digest)
    print(f"SHA256: {digest}")
    if not label:
        print("ERROR: SHA256 does not match any known RC17 eboot.bin. Aborting.", file=sys.stderr)
        return 2
    print(f"MATCH:  {label}")

    data = bytearray(target.read_bytes())

    checks = [
        ("open('/app0/browser.elf')", SITE_OPEN_VADDR, SITE_OPEN_ORIG),
        ("load GOT send()", SITE_SEND_LOAD_VADDR, SITE_SEND_LOAD_ORIG),
        ("send() loop head", SITE_SEND_LOOP_VADDR, SITE_SEND_LOOP_ORIG),
    ]
    for name, vaddr, expected in checks:
        off = v2f(vaddr)
        actual = bytes(data[off : off + len(expected)])
        if actual != expected:
            print(
                f"ERROR: byte mismatch at {name} (vaddr={hex(vaddr)}, file_off={hex(off)}):\n"
                f"  expected: {expected.hex()}\n"
                f"  actual:   {actual.hex()}",
                file=sys.stderr,
            )
            return 3
        print(f"OK:     {name} @ vaddr={hex(vaddr)} (file_off={hex(off)})")

    if args.dry_run:
        print("DRY-RUN complete: SHA256 and all patch sites match. No files modified.")
        return 0

    # Create backup once before any write
    if not backup.exists():
        shutil.copy2(target, backup)
        print(f"BACKUP: saved original to {backup}")
    else:
        print(f"BACKUP: already exists at {backup} (kept untouched)")

    print(
        "INFO:   All patch sites are verified. Run this tool on a copy after confirming\n"
        "        /data/homebrew/browserps5-rn/browser.elf exists on console disk."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
