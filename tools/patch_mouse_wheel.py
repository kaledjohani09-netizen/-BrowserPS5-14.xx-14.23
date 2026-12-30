#!/usr/bin/env python3
"""Patch the BrowserPS5 14.23 USB-mouse wheel event safely.

This patch is intentionally narrow: it changes only the wheel event's
pressed field and its private [120,-120,0,0] scale vector. USB mouse motion,
buttons, keyboard, boot, network, and no-sysime are untouched.
"""
from __future__ import annotations

import argparse
import hashlib
import struct
from pathlib import Path

# Existing eboot mapping used by patch_start_browser.py:
# eboot file offset = embedded ELF vaddr + 0x41a0.
FILE_DELTA = 0x41A0

# Evidence from the attached 14.23 eboot.bin.
ATTACHED_SHA256 = "a45a733423c2bd2681079f55febb8cf71eb37cbb247721888b28b320772f58f6"
PRESSED_VADDR = 0x3F6ED
PRESSED_OLD = bytes.fromhex("c7 45 a4 01 00 00 00")
PRESSED_NEW = bytes.fromhex("c7 45 a4 00 00 00 00")
# The RIP target resolves to B0 0x71c7fa0. After the ELF/data mapping used
# here, the observed bytes are at this outer eboot file offset directly.
VECTOR_FILE_OFFSET = 0x71EDD90
VECTOR_OLD = struct.pack("<4f", 120.0, -120.0, 0.0, 0.0)
VECTOR_NEW = struct.pack("<4f", 80.0, -80.0, 0.0, 0.0)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def patch(src: Path, dst: Path, allow_any_sha: bool = False) -> None:
    data = bytearray(src.read_bytes())
    digest = sha256(data)
    if not allow_any_sha and digest != ATTACHED_SHA256:
        raise SystemExit(
            f"REFUSE: SHA-256 not allowlisted: {digest}\n"
            f"Expected attached 14.23 eboot: {ATTACHED_SHA256}\n"
            "Use --allow-any-sha only after independently verifying the target build."
        )

    pressed_off = PRESSED_VADDR + FILE_DELTA
    vector_off = VECTOR_FILE_OFFSET
    if data[pressed_off : pressed_off + len(PRESSED_OLD)] != PRESSED_OLD:
        raise SystemExit(
            f"REFUSE: pressed bytes mismatch at file offset 0x{pressed_off:x}: "
            f"{data[pressed_off:pressed_off+len(PRESSED_OLD)].hex(' ')}"
        )
    if data[vector_off : vector_off + len(VECTOR_OLD)] != VECTOR_OLD:
        raise SystemExit(
            f"REFUSE: wheel vector mismatch at file offset 0x{vector_off:x}: "
            f"{data[vector_off:vector_off+len(VECTOR_OLD)].hex(' ')}"
        )

    data[pressed_off : pressed_off + len(PRESSED_OLD)] = PRESSED_NEW
    data[vector_off : vector_off + len(VECTOR_OLD)] = VECTOR_NEW

    if data[pressed_off : pressed_off + len(PRESSED_NEW)] != PRESSED_NEW:
        raise SystemExit("REFUSE: post-write pressed verification failed")
    if data[vector_off : vector_off + len(VECTOR_NEW)] != VECTOR_NEW:
        raise SystemExit("REFUSE: post-write wheel vector verification failed")

    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(data)
    print(f"patched: {src} -> {dst}")
    print(f"input sha256:  {digest}")
    print(f"output sha256: {sha256(data)}")
    print(f"pressed: file 0x{pressed_off:x}, 1 -> 0")
    print(f"vector:  file 0x{vector_off:x}, [120,-120,0,0] -> [80,-80,0,0]")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("input", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument(
        "--allow-any-sha",
        action="store_true",
        help="disable the attached-eboot SHA allowlist; exact bytes are still required",
    )
    args = ap.parse_args()
    if args.input.resolve() == args.output.resolve():
        raise SystemExit("REFUSE: input and output must be different files")
    patch(args.input, args.output, args.allow_any_sha)


if __name__ == "__main__":
    main()
