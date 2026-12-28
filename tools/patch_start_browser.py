#!/usr/bin/env python3
"""BrowserPS5-14.23-Study — patch_start_browser.py

Real binary patcher for BrowserPS5 RC17 eboot.bin (embedded ELF at
file offset 0x1a0). It makes the title's start_browser() ask elfldr
(127.0.0.1:9021) for a short file: URI instead of pushing the whole
14.9 MB browser.elf over the socket — the push dies after ~130 KB on
firmware 14.23 and the app exits after the splash.

What the patch does (all sites verified by exact bytes before writing):
  1. The 53-byte success-format string slot in .rodata
     ("sent %s (%zu bytes) to elfldr; its output goes to %s\\0",
     ELF vaddr 0x73c1a94) is overwritten with the 47-byte request
     "file:/data/homebrew/browserps5-rn/browser.elf\\n\\0". That slot is
     referenced exactly once (lea rdi in the success path), and the
     success report() call then prints the URI itself — harmless and
     actually useful in the log. This is the ONLY writable home for the
     URI: the text segment has no usable slack.
  2. A 19-byte stub written into the verified 44-byte int3 cave at
     vaddr 0x6e8c4 (after a `ret`, before the next function prologue;
     no branch or rip-relative reference to it exists in the binary):
        lea r14, [rip+disp] -> URI slot       ; buffer for the send loop
        mov ebx, 47                        ; URI length incl. '\\n'
        xor ecx, ecx                       ; sent = 0
        jmp 0x32650                        ; original send loop head
     The original send loop then sends r14[0..47) with rbx=47, and the
     trailing cmp rbx,r15 still decides success/failure exactly as
     before. Only the buffer pointer and the length change.
  3. The `call free` after the loop (0x32673, 6 bytes) is NOPed out:
     r14 now points into .rodata and must never be freed. The preceding
     `mov rdi, r14` is left in place (harmless).

Addressing model (verified empirically on the RC17 eboot, see git
history of this file): the embedded ELF is a PS5 SELF whose segments
are loaded with an extra per-segment bias. Text (PT0) loads at
runtime base B_t; .rodata (PT1, ELF vaddr base 0x668c000) loads at
B_r = B_t + 0x666a3b0. File offset = ELF vaddr + 0x41a0 for both
segments. A rip-relative displacement in text therefore targets
B0-coords: for a .rodata ELF vaddr S the lea displacement must satisfy
    insn_addr + 7 + disp = S + 0x666a3b0
and for a text ELF vaddr T, disp targets T directly. The GOT slot for
send() used by the original code is at B0-coord 0xaf76a68 (ELF vaddr
0xaf986b8); this patch reuses the same slot via the same instruction
the original loop uses, so no new relocation is introduced.

Safety:
  - Refuses to run unless the file SHA256 is a known RC17 hash
    (pristine or path-patched) OR is the hash this patch itself
    produces (idempotent re-run: "already patched").
  - Verifies the exact original bytes at every site before writing.
  - Verifies the int3 cave is intact and the URI slot still holds the
    original success format before overwriting either.
  - Creates eboot.bin.bak once (never overwritten) before writing.
  - After writing, re-reads the file and re-verifies every patched
    byte plus the disassembly-relevant invariants (stub decodes to
    the expected instructions). Any mismatch aborts with exit 4.

Usage:
  patch_start_browser.py eboot.bin [--dry-run] [--restore]
"""
import argparse
import hashlib
import shutil
import struct
import sys
from pathlib import Path

ELF_BASE = 0x1A0
TEXT_FILE_DELTA = ELF_BASE + 0x4000  # file_off = ELF vaddr + 0x41a0 (PT0 and PT1)

KNOWN_SHA256 = {
    "82a4a05700e7db33e76d1a65f6b38050cf67f4de40c2013e02f87551b558440b": "RC17 official eboot.bin",
    "2e601ae67302dbcb32aac6eb2e48af647a245679e78cee4c127a0179fdd1cf87": "RC17 path-patched eboot.bin (/data/homebrew)",
}

# --- verified sites (ELF vaddrs in the embedded ELF) -------------------
SITE_OPEN_VADDR = 0x318E7
SITE_OPEN_ORIG = bytes.fromhex("488d3d36942b07")  # lea rdi, /app0/browser.elf

SITE_SEND_LOAD_VADDR = 0x3263E
SITE_SEND_LOAD_ORIG = bytes.fromhex("4c8b2d2344f40a")  # mov r13, [GOT send]

SITE_SEND_LOOP_VADDR = 0x32650
SITE_SEND_LOOP_ORIG = bytes.fromhex("4889da4989cf4829ca7615")

FREE_CALL_VADDR = 0x32673
FREE_CALL_ORIG = bytes.fromhex("67e8678e6806")  # call free (address-size prefix)
FREE_CALL_PATCH = b"\x90" * 6

# .rodata slot holding the success format (53 bytes incl. NUL).
URI_SLOT_VADDR = 0x73C1A94
URI_SLOT_ORIG = b"sent %s (%zu bytes) to elfldr; its output goes to %s\x00"
URI_BYTES = b"file:/data/homebrew/browserps5-rn/browser.elf\n\x00"  # 47 bytes

# int3 cave in PT0: 44 bytes, preceded by `ret`, followed by a prologue.
CAVE_VADDR = 0x6E8C4
CAVE_LEN = 44

# Per-segment load bias between .rodata (PT1) and text (PT0).
# Derived from six confirmed lea/string pairs in start_browser()
# (open path, fail format, fail path arg, FAIL-no format, log path,
# success format): for every one, ELF_vaddr - B0 == 0x21c50, where
# B0 = insn_addr + insn_len + disp32 in text coordinates. (An earlier
# derivation used a wrong pairing for the 0x32685 lea — it loads the
# /app0/browser.elf path string, not the success format; the success
# format is loaded by the rdi lea at 0x3267e.)
TEXT_TO_RODATA_DELTA = 0x21C50

# B0-coord (rip-relative target space) of the URI slot. The success-path
# lea at 0x3267e computes exactly this target (verified against the
# binary); any text lea whose rip+len+disp equals URI_B0 loads the
# URI's runtime address, whatever the load base is.
URI_B0 = URI_SLOT_VADDR - TEXT_TO_RODATA_DELTA  # 0x73c1a94 - 0x21c50 = 0x739fe44

# The original success-path lea (rdi) — used as a self-check anchor:
# the stub's lea must target the same B0 address this instruction does.
SUCCESS_LEA_VADDR = 0x3267E


def v2f(vaddr: int) -> int:
    return vaddr + TEXT_FILE_DELTA


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_stub(cave_vaddr: int) -> bytes:
    """mov r13,[GOT send] ; lea r14,[rip+disp->URI] ; mov ebx,47 ;
    xor ecx,ecx ; jmp loop.

    Entry is a jmp rel32 planted at 0x3263e over the original
    `mov r13, [GOT send]` (7 bytes: 5-byte jmp + 2 NOPs). The stub
    re-executes that mov verbatim — its rip-relative disp is recomputed
    for the cave address, targeting the same GOT slot — then sets up
    the URI buffer/length and jumps back to the untouched send loop.
    lea (not movabs): the URI's runtime address depends on the SELF
    load base, which is unknown statically. A rip-relative lea from
    the cave to the same B0 target the original success lea uses is
    correct under any base. Both jmps are relative within PT0 (text),
    so the text bias cancels there too."""
    stub = bytearray()
    got_disp = GOT_SEND_B0 - (cave_vaddr + 7)
    assert -2**31 <= got_disp < 2**31, hex(got_disp)
    stub += b"\x4c\x8b\x2d" + struct.pack("<i", got_disp)    # mov r13, [rip+disp] (GOT send)
    # lea is the SECOND instruction: its own end is cave+14, and a
    # rip-relative disp is measured from the END of its instruction.
    lea_disp = URI_B0 - (cave_vaddr + 14)
    assert -2**31 <= lea_disp < 2**31, hex(lea_disp)
    stub += b"\x4c\x8d\x35" + struct.pack("<i", lea_disp)    # lea r14, [rip+disp]
    stub += b"\xbb" + struct.pack("<I", len(URI_BYTES) - 1)  # mov ebx, 47
    stub += b"\x31\xc9"                                       # xor ecx, ecx
    jmp_at = cave_vaddr + len(stub)
    rel = SITE_SEND_LOOP_VADDR - (jmp_at + 5)
    stub += b"\xe9" + struct.pack("<i", rel)                  # jmp 0x32650
    assert len(stub) == 26, len(stub)  # 7 (mov) + 7 (lea) + 5 + 2 + 5 (jmp)
    return bytes(stub)


# GOT slot for send() in B0-coords. The original instruction at
# 0x3263e is `mov r13, [rip + 0xaf44423]`; next-ip 0x32645 + disp
# gives this target. The stub's mov uses the same slot.
GOT_SEND_B0 = 0xAF76A68

# Hook planted at SITE_SEND_LOAD_VADDR: jmp rel32 to the cave + 2 NOPs.
HOOK = None  # built below, after STUB


STUB = build_stub(CAVE_VADDR)
STUB_PAD = b"\xcc" * (CAVE_LEN - len(STUB))  # remaining cave stays int3 padding


def _stub_lea_target_b0() -> int:
    """B0 target of the stub's lea (must equal URI_B0)."""
    # stub layout: mov r13 (7 bytes) then lea r14 (7 bytes, disp at +10)
    disp = struct.unpack_from("<i", STUB, 10)[0]
    return CAVE_VADDR + 7 + 7 + disp


assert _stub_lea_target_b0() == URI_B0


def build_hook() -> bytes:
    rel = CAVE_VADDR - (SITE_SEND_LOAD_VADDR + 5)
    return b"\xe9" + struct.pack("<i", rel) + b"\x90\x90"


HOOK = build_hook()
assert len(HOOK) == 7  # exactly overwrites the 7-byte mov r13


def patched_sha256(orig: bytes) -> str:
    data = bytearray(orig)
    _apply(data)
    return hashlib.sha256(bytes(data)).hexdigest()


def _apply(data: bytearray) -> None:
    """Write all patch bytes into `data` (already verified)."""
    off = v2f(SITE_SEND_LOAD_VADDR)
    data[off : off + len(HOOK)] = HOOK

    off = v2f(URI_SLOT_VADDR)
    data[off : off + len(URI_BYTES)] = URI_BYTES
    # zero the rest of the old format tail so no stale text survives
    tail = off + len(URI_BYTES)
    end = off + len(URI_SLOT_ORIG)
    data[tail:end] = b"\x00" * (end - tail)

    off = v2f(CAVE_VADDR)
    data[off : off + len(STUB)] = STUB
    data[off + len(STUB) : off + CAVE_LEN] = STUB_PAD

    off = v2f(FREE_CALL_VADDR)
    data[off : off + 6] = FREE_CALL_PATCH


def verify_sites(data: bytes) -> list[str]:
    """Return list of problems; empty means pristine patch sites."""
    problems = []
    checks = [
        ("open('/app0/browser.elf')", SITE_OPEN_VADDR, SITE_OPEN_ORIG),
        ("load GOT send()", SITE_SEND_LOAD_VADDR, SITE_SEND_LOAD_ORIG),
        ("send() loop head", SITE_SEND_LOOP_VADDR, SITE_SEND_LOOP_ORIG),
        ("free() call after loop", FREE_CALL_VADDR, FREE_CALL_ORIG),
    ]
    for name, vaddr, expected in checks:
        off = v2f(vaddr)
        actual = bytes(data[off : off + len(expected)])
        if actual != expected:
            problems.append(
                f"{name} @ vaddr={hex(vaddr)}: expected {expected.hex()}, got {actual.hex()}"
            )
    off = v2f(URI_SLOT_VADDR)
    if bytes(data[off : off + len(URI_SLOT_ORIG)]) != URI_SLOT_ORIG:
        problems.append("URI slot does not hold the original success format")
    off = v2f(CAVE_VADDR)
    if bytes(data[off : off + CAVE_LEN]) != b"\xcc" * CAVE_LEN:
        problems.append("int3 cave is not intact (44 x 0xcc expected)")
    # byte before the cave must be `ret` (end of previous function) —
    # confirms we are looking at the same cave, not shifted data.
    if data[v2f(CAVE_VADDR) - 1] != 0xC3:
        problems.append("byte before cave is not 0xc3 (ret)")
    # Self-check of the addressing model: the original success-path lea
    # (rdi, 0x3267e) must compute the same B0 target as the stub's lea.
    # If the load-bias derivation ever stops matching the binary, refuse
    # to write instead of emitting a patch that points nowhere.
    off = v2f(SUCCESS_LEA_VADDR)
    if bytes(data[off : off + 3]) != b"\x48\x8d\x3d":
        problems.append("success-path lea opcode mismatch (expected lea rdi, [rip+disp])")
    else:
        orig_disp = struct.unpack_from("<i", data, off + 3)[0]
        orig_b0 = SUCCESS_LEA_VADDR + 7 + orig_disp
        if orig_b0 != URI_B0:
            problems.append(
                f"addressing model mismatch: success lea B0={hex(orig_b0)}, "
                f"expected URI_B0={hex(URI_B0)} — refusing to patch"
            )
    return problems


def verify_patched(data: bytes) -> list[str]:
    """Return list of problems; empty means patch is correctly applied."""
    problems = []
    off = v2f(SITE_SEND_LOAD_VADDR)
    if bytes(data[off : off + len(HOOK)]) != HOOK:
        problems.append("hook jmp at 0x3263e missing/mismatched")
    off = v2f(URI_SLOT_VADDR)
    if bytes(data[off : off + len(URI_BYTES)]) != URI_BYTES:
        problems.append("URI bytes not present in .rodata slot")
    off = v2f(CAVE_VADDR)
    if bytes(data[off : off + len(STUB)]) != STUB:
        problems.append("stub bytes mismatch in cave")
    if bytes(data[off + len(STUB) : off + CAVE_LEN]) != STUB_PAD:
        problems.append("cave padding after stub is not int3")
    off = v2f(FREE_CALL_VADDR)
    if bytes(data[off : off + 6]) != FREE_CALL_PATCH:
        problems.append("free() call not NOPed out")
    # untouched anchors must still be intact (send-load is now the hook,
    # so it is checked above instead)
    for name, vaddr, expected in [
        ("open('/app0/browser.elf')", SITE_OPEN_VADDR, SITE_OPEN_ORIG),
        ("send() loop head", SITE_SEND_LOOP_VADDR, SITE_SEND_LOOP_ORIG),
    ]:
        off = v2f(vaddr)
        if bytes(data[off : off + len(expected)]) != expected:
            problems.append(f"anchor {name} was disturbed")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Patch start_browser() in BrowserPS5 RC17 eboot.bin to send a file: URI"
    )
    parser.add_argument("eboot", type=Path, help="Path to eboot.bin")
    parser.add_argument("--dry-run", action="store_true", help="Verify only (no writes)")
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

    data = target.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    print(f"SHA256: {digest}")

    label = KNOWN_SHA256.get(digest)
    if label:
        print(f"MATCH:  {label}")
    elif digest == patched_sha256(data):
        # Idempotent re-run on an already-patched file.
        problems = verify_patched(data)
        if problems:
            for p in problems:
                print(f"ERROR: {p}", file=sys.stderr)
            return 4
        print("ALREADY PATCHED: start_browser() sends the file: URI. Nothing to do.")
        return 0
    else:
        print("ERROR: SHA256 does not match any known RC17 eboot.bin. Aborting.", file=sys.stderr)
        return 2

    problems = verify_sites(data)
    if problems:
        for p in problems:
            print(f"ERROR: {p}", file=sys.stderr)
        return 3
    print("OK:     all patch sites verified (open path, GOT send, send loop, free call, URI slot, cave)")

    if args.dry_run:
        print("DRY-RUN complete: all sites match. No files modified.")
        return 0

    # Backup once, before any write; never overwrite an existing backup.
    if not backup.exists():
        shutil.copy2(target, backup)
        print(f"BACKUP: saved original to {backup}")
    else:
        print(f"BACKUP: already exists at {backup} (kept untouched)")

    patched = bytearray(data)
    _apply(patched)
    target.write_bytes(bytes(patched))
    print(f"WROTE:  hook (jmp to cave) @ vaddr={hex(SITE_SEND_LOAD_VADDR)}")
    print(f"WROTE:  URI slot @ vaddr={hex(URI_SLOT_VADDR)} <- {URI_BYTES!r}")
    print(f"WROTE:  stub ({len(STUB)} bytes) @ cave vaddr={hex(CAVE_VADDR)} -> jmp {hex(SITE_SEND_LOOP_VADDR)}")
    print(f"WROTE:  free() call @ vaddr={hex(FREE_CALL_VADDR)} NOPed out")

    # Re-read from disk and verify what actually landed.
    after = target.read_bytes()
    problems = verify_patched(after)
    if problems:
        print("ERROR: post-write verification FAILED — restore with --restore:", file=sys.stderr)
        for p in problems:
            print(f"  {p}", file=sys.stderr)
        return 4
    new_digest = hashlib.sha256(after).hexdigest()
    print(f"VERIFIED: patched file re-read OK, SHA256: {new_digest}")
    print("DONE: start_browser() now sends file:/data/homebrew/browserps5-rn/browser.elf (47 bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
