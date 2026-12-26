#!/usr/bin/env bash
# BrowserPS5-14.23-Study — build-all.sh
#
# Builds ONE self-contained deliverable from the official BrowserPS5
# v1.0.0-rc17 release (ramalhoboss/BrowserPS5):
#
#   BrowserPS5.exfat   — Overdrive-style image (64K clusters, image root =
#                        title folder contents, ShadowMount+ mounts it and
#                        the title appears on the home screen):
#                          eboot.bin, browser.elf, no-sysime, sce_sys/, …
#                          runtime/homebrew/…   (the full WebKit runtime:
#                            lib/, browserps5-rn/full/, etc/, share/, …)
#                        No separate user-homebrew.zip, nothing to copy
#                        into /user/homebrew by hand.
#   boot.elf           — automatic boot payload (payload/boot.c, open
#                        ps5-payload-sdk). Sent once per boot to elfldr
#                        9021 via tools/start-all.sh: it copies the
#                        bundled runtime to /data/homebrew and asks
#                        elfldr for browser.elf with a short file: URI.
#
# 14.23 fixes baked in (no console-side manual step):
#   1. /user/homebrew -> /data/homebrew, same-length in-place patch of
#      eboot.bin, browser.elf, libWebKitFull, WebProcess, NetworkProcess
#      and etc/fonts/fonts.conf (tools/patch_runtime_paths.py). Sizes and
#      SELF/ELF layout are unchanged — no re-signing needed.
#   2. browser.elf is loaded by elfldr from disk (file: URI), never
#      pushed over the socket (14.23 kills large 9021 transfers after
#      ~130-147 KB — BreadJS/elnino#53).
#   3. "no-sysime" marker in the title folder disables the system
#      keyboard library that SIGSEGVs on 14.23 (libSceCommonDialog).
#
# The release ELF is never sent to the console (116 MB does not fit
# through elfldr on 14.23). Its embedded xz tar is extracted locally by
# tools/extract-release-pack.py instead.
#
# usage: build-all.sh [stage-dir] [out-dir]
#   defaults: ./stage ./dist
#
# Requirements: python3, unzip, curl, nc (netcat, only for start-all),
# fsck.exfat (optional, verification). The boot payload build needs the
# ps5-payload-sdk: set PS5_PAYLOAD_SDK to a local checkout, or the
# script downloads the official v0.50 release zip (~9 MB) into the
# stage dir. Set SKIP_BOOT_PAYLOAD=1 to skip it (image still builds;
# boot.elf will be missing and start-all.sh will refuse to run).
set -euo pipefail

here="$(cd "$(dirname "$0")/.." && pwd)"
stage="${1:-$here/stage}"
out="${2:-$here/dist}"
release_url="https://github.com/ramalhoboss/BrowserPS5/releases/download/v1.0.0-rc17/BrowserPS5-1.0.0-rc17.zip"
sdk_url="https://github.com/ps5-payload-dev/sdk/releases/download/v0.50/ps5-payload-sdk.zip"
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

# --- Self-contained runtime: /user/homebrew -> /data/homebrew ----------
# Work on copies so a re-run always starts from the pristine stage.
app_dir="$tmp/app"
mkdir -p "$app_dir/runtime"
cp -a "$title_dir/." "$app_dir/"
cp -a "$user_dir" "$app_dir/runtime/homebrew"

echo "build-all: patching /user/homebrew -> /data/homebrew (same length, in place)"
python3 "$here/tools/patch_runtime_paths.py" \
    "$app_dir/eboot.bin" \
    "$app_dir/browser.elf" \
    "$app_dir/runtime/homebrew/lib/libWebKitFull.so.SOVERSION" \
    "$app_dir/runtime/homebrew/browserps5-rn/full/WebProcess.elf" \
    "$app_dir/runtime/homebrew/browserps5-rn/full/NetworkProcess.elf" \
    "$app_dir/runtime/homebrew/etc/fonts/fonts.conf"
# Fail loudly if anything still references the old prefix.
if grep -rl "/user/homebrew" "$app_dir" >/dev/null 2>&1; then
    die "unpatched /user/homebrew reference remains in the app folder"
fi
echo "build-all: no /user/homebrew reference left in the package"

echo "build-all: app folder (title + runtime) -> $out/BrowserPS5.exfat"
python3 "$here/tools/exfat_image.py" "$app_dir" "$out/BrowserPS5.exfat" BROWSERPS5 65536
if command -v fsck.exfat >/dev/null; then
    fsck.exfat -n "$out/BrowserPS5.exfat"
fi

# --- Boot payload (payload/boot.c) --------------------------------------
if [ "${SKIP_BOOT_PAYLOAD:-0}" != "1" ]; then
    sdk="${PS5_PAYLOAD_SDK:-}"
    if [ -z "$sdk" ] || [ ! -x "$sdk/bin/prospero-clang" ]; then
        sdk="$stage/ps5-payload-sdk"
        if [ ! -x "$sdk/bin/prospero-clang" ]; then
            echo "build-all: downloading ps5-payload-sdk v0.50 (for payload/boot.c)"
            curl --fail --location --retry 3 "$sdk_url" --output "$tmp/sdk.zip"
            unzip -q "$tmp/sdk.zip" -d "$tmp/sdkx"
            # The official archive nests as ps5-payload-sdk/bin/prospero-clang
            # (depth 3 below the extraction dir) — search the whole tree.
            sdk_found="$(find "$tmp/sdkx" -type f -name prospero-clang -printf '%h\n' -quit)"
            [ -n "$sdk_found" ] || die "prospero-clang not found in the SDK archive"
            # $sdk_found is <sdk>/bin; the SDK root is its parent.
            sdk_root="$(dirname "$sdk_found")"
            rm -rf "$sdk"
            mkdir -p "$(dirname "$sdk")"
            cp -a "$sdk_root" "$sdk"
        fi
    fi
    echo "build-all: building boot payload with $sdk/bin/prospero-clang"
    "$sdk/bin/prospero-clang" -O2 -Wall -o "$out/boot.elf" "$here/payload/boot.c"
    "$sdk/bin/prospero-strip" "$out/boot.elf"
    ls -lh "$out/boot.elf"
    # The 14.23 elfldr limit kills transfers after ~130-147 KB; the
    # payload must stay comfortably below it or start-all.sh cannot
    # deliver it. Fail the build instead of shipping a dead payload.
    boot_bytes="$(stat -c%s "$out/boot.elf")"
    [ "$boot_bytes" -lt 120000 ] || die "boot.elf is $boot_bytes bytes — too large for the 14.23 elfldr limit"
    echo "build-all: boot.elf is $boot_bytes bytes (< 120000 limit)"
else
    echo "build-all: SKIP_BOOT_PAYLOAD=1 — boot.elf not built"
fi

(cd "$out" && sha256sum BrowserPS5.exfat boot.elf > SHA256SUMS.txt 2>/dev/null || sha256sum BrowserPS5.exfat > SHA256SUMS.txt)

echo "build-all: done"
ls -lh "$out"
