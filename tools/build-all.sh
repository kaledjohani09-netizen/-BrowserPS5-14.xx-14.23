#!/usr/bin/env bash
# BrowserPS5-14.23-Study — build-all.sh
#
# Builds the two deliverables from the official BrowserPS5 v1.0.0-rc17
# release (ramalhoboss/BrowserPS5):
#
#   1. BrowserPS5.exfat        — the PPSA97024 title folder contents at the
#                                image root (Overdrive-style). ShadowMount+
#                                mounts it; the title appears on the home
#                                screen. Copy to USB:/homebrew or
#                                /data/homebrew.
#   2. user-homebrew.zip       — the shared runtime (lib/, browserps5-rn/,
#                                etc/ssl, fonts, adblock, pdfjs) that must
#                                live at /user/homebrew on the console.
#                                Extract it once over FTP.
#
# The release ELF is never sent to the console (116 MB does not fit through
# elfldr on 14.23 — BreadJS/elnino#53). Its embedded xz tar is extracted
# locally by tools/extract-release-pack.py instead.
#
# usage: build-all.sh [stage-dir] [out-dir]
#   defaults: ./stage ./dist
#
# Requirements: python3, unzip/zip, curl (fsck.exfat optional, for verification).
set -euo pipefail

here="$(cd "$(dirname "$0")/.." && pwd)"
stage="${1:-$here/stage}"
out="${2:-$here/dist}"
release_url="https://github.com/ramalhoboss/BrowserPS5/releases/download/v1.0.0-rc17/BrowserPS5-1.0.0-rc17.zip"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

die() { echo "error: $*" >&2; exit 1; }
command -v python3 >/dev/null || die "python3 not found"
# No mount/mtools needed: tools/exfat_image.py writes the exFAT image
# directly in pure Python (verified with fsck.exfat).

mkdir -p "$out" "$stage"

if [ ! -f "$stage/data/homebrew/PPSA97024/eboot.bin" ]; then
    echo "build-all: downloading official rc17 release"
    curl --fail --location --retry 3 "$release_url" --output "$tmp/rc17.zip"
    unzip -q "$tmp/rc17.zip" -d "$tmp/official"
    release_dir="$(find "$tmp/official" -type f -name BrowserPS5.elf -printf '%h\n' -quit)"
    [ -n "$release_dir" ] || die "BrowserPS5.elf not found in the release archive"
    (cd "$release_dir" && sha256sum --ignore-missing --check SHA256SUMS.txt)
    echo "build-all: extracting embedded filesystem payload"
    python3 "$here/tools/extract-release-pack.py" "$release_dir/BrowserPS5.elf" "$stage"
fi

title_dir="$stage/data/homebrew/PPSA97024"
user_dir="$stage/user/homebrew"
[ -f "$title_dir/eboot.bin" ] || die "title folder incomplete: $title_dir"
[ -f "$title_dir/browser.elf" ] || die "browser.elf missing in $title_dir"
[ -d "$user_dir" ] || die "shared runtime missing: $user_dir"

# 14.23 fix (verified on console 2026-12-26): the system keyboard library
# (libSceCommonDialog, bound by the title via ime_load()) crashes the title
# with SIGSEGV on 14.23 right after binding. The title checks for an empty
# marker file "no-sysime" in /app0 and, when present, skips loading the
# system keyboard entirely (title.cpp: if (access("/app0/no-sysime", F_OK))).
# Ship it inside every build so no manual step is needed on the console.
touch "$title_dir/no-sysime"
[ -f "$title_dir/no-sysime" ] || die "no-sysime marker missing in $title_dir"
echo "build-all: no-sysime marker included (system keyboard disabled on 14.23)"

echo "build-all: title folder -> $out/BrowserPS5.exfat"
python3 "$here/tools/exfat_image.py" "$title_dir" "$out/BrowserPS5.exfat" BROWSERPS5 65536
if command -v fsck.exfat >/dev/null; then
    fsck.exfat -n "$out/BrowserPS5.exfat"
fi

echo "build-all: shared runtime -> $out/user-homebrew.zip"
(cd "$stage/user" && zip -qr "$out/user-homebrew.zip" homebrew)
(cd "$out" && sha256sum BrowserPS5.exfat user-homebrew.zip > SHA256SUMS.txt)

echo "build-all: done"
ls -lh "$out"
