#!/usr/bin/env python3
"""Patch RC17's embedded firmware check from 14.10 to 14.23."""
import os
import sys

OLD = bytes.fromhex("81fb00000014740c81fb000010140f85")
NEW = bytes.fromhex("81fb00000014740c81fb000023140f85")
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
        old_count = data.count(OLD)
        new_count = data.count(NEW)
        if old_count:
            patched = data.replace(OLD, NEW)
            with open(path, "wb") as f:
                f.write(patched)
        sites = old_count + new_count
        if sites:
            total += sites
            print(f"patch_fw: {path}: {sites} site(s), {old_count} patched now")

if total != EXPECTED_SITES:
    sys.exit(f"patch_fw: expected {EXPECTED_SITES} sites, found {total}")
print(f"patch_fw: verified all {EXPECTED_SITES} firmware-check sites")
