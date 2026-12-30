#!/usr/bin/env python3
"""Patch RC17's embedded firmware check to accept 14.00 and 14.10+."""
import os
import sys

# Upstream accepts 14.00 or exactly 14.10. The previous 14.23 patch changed
# the compared version and rejected 14.10. Keep 14.10 as the lower bound and
# change JNE to JB, so 14.10 and later pass while versions between 14.00 and
# 14.10 remain rejected. Also recognize the previous 14.23 patch for reruns.
ORIGINAL = bytes.fromhex("81fb00000014740c81fb000010140f85")
LEGACY_14_23 = bytes.fromhex("81fb00000014740c81fb000023140f85")
PATCHED = bytes.fromhex("81fb00000014740c81fb000010140f82")
EXPECTED_SITES = 6

if len(sys.argv) != 2 or not os.path.isdir(sys.argv[1]):
    sys.exit(f"usage: {sys.argv[0]} <app-directory>")

root = sys.argv[1]
total = 0
for current_root, _, files in os.walk(root):
    for name in files:
        path = os.path.join(current_root, name)
        with open(path, "rb") as f:
            data = f.read()
        original_count = data.count(ORIGINAL)
        legacy_count = data.count(LEGACY_14_23)
        patched_count = data.count(PATCHED)
        if original_count or legacy_count:
            data = data.replace(ORIGINAL, PATCHED)
            data = data.replace(LEGACY_14_23, PATCHED)
            with open(path, "wb") as f:
                f.write(data)
        sites = original_count + legacy_count + patched_count
        if sites:
            total += sites
            print(
                f"patch_fw: {path}: {sites} site(s), "
                f"{original_count + legacy_count} patched now"
            )

if total != EXPECTED_SITES:
    sys.exit(f"patch_fw: expected {EXPECTED_SITES} sites, found {total}")
print(f"patch_fw: verified all {EXPECTED_SITES} firmware-check sites (14.00 and 14.10+)")
