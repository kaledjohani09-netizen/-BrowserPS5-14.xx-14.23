#!/usr/bin/env python3
"""BrowserPS5-14.23-Study — patch_runtime_paths.py

Self-contained 14.23 package: rewrite the hard-coded runtime prefix
``/user/homebrew`` (14 bytes) to ``/data/homebrew`` (14 bytes) IN PLACE in
every binary that references it, so the browser runs entirely from the
real filesystem under /data/homebrew and never needs /user/homebrew
populated by hand.

Same-length replacement only: file sizes, ELF/SELF segment tables and
offsets are untouched, so no re-signing/repacking is needed.

Files patched (verified against the official rc17 payload):
  title/eboot.bin            (PS5 SELF, unencrypted — strings live in the
                              embedded ELF's read-only LOAD segment)
  title/browser.elf          (UIProcess payload)
  runtime/lib/libWebKitFull.so.SOVERSION
  runtime/browserps5-rn/full/WebProcess.elf
  runtime/browserps5-rn/full/NetworkProcess.elf
  runtime/etc/fonts/fonts.conf   (plain text config)

Usage:
  patch_runtime_paths.py <file> [<file> ...]

Each file is patched only if it still contains /user/homebrew; files
already patched (/data/homebrew, no /user/homebrew left) are reported as
ALREADY and left untouched, so the tool is idempotent. Exit status is
non-zero if a listed file contains neither prefix (unexpected input).
"""
import sys
from pathlib import Path

OLD = b"/user/homebrew"
NEW = b"/data/homebrew"
assert len(OLD) == len(NEW)


def patch(path: Path) -> int:
    data = path.read_bytes()
    n_old = data.count(OLD)
    if n_old == 0:
        if data.count(NEW) == 0:
            print(f"error: {path}: contains neither {OLD.decode()} nor {NEW.decode()}",
                  file=sys.stderr)
            return 1
        print(f"ALREADY  {path} ({data.count(NEW)}x {NEW.decode()})")
        return 0
    patched = data.replace(OLD, NEW)
    assert len(patched) == len(data)
    assert patched.count(OLD) == 0
    assert patched.count(NEW) == data.count(NEW) + n_old
    path.write_bytes(patched)
    print(f"PATCHED  {path} ({n_old}x {OLD.decode()} -> {NEW.decode()})")
    return 0


def main(argv):
    if len(argv) < 2:
        print("usage: patch_runtime_paths.py <file> [<file> ...]", file=sys.stderr)
        return 2
    rc = 0
    for name in argv[1:]:
        p = Path(name)
        if not p.is_file():
            print(f"error: {p}: not a file", file=sys.stderr)
            rc = 1
            continue
        rc |= patch(p)
    return rc


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
