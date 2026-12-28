# BrowserPS5 on 14.23 — Practical Solution

> A standalone document that consolidates everything discovered so far: the research, the root cause of the failure, the working solution, and what has actually been built and tested.

## Summary

The official BrowserPS5 does **not** fail on 14.23 because WebKit is broken. It fails because the title attempts to send the entire `browser.elf` (14.9 MB) over port 9021 to elfldr. On firmware 14.23 that port dies after transferring only \~130–147 KB (documented in BreadJS/elnino#53).

The practical solution:

1. **Never send the file over the network.** Send a single short text line `file:/data/homebrew/PPSA97024/browser.elf`. elfldr then reads the file from disk itself and launches it.
2. **Package the title as a `BrowserPS5.exfat` image** exactly the way Overdrive does it (exFAT with 64 KB clusters, image root = contents of the `PPSA97024` folder). ShadowMount+ mounts it and shows the title on the home screen.
3. **Install `/user/homebrew` once** (libraries, fonts, SSL certificates, etc.). These files cannot live inside the title image.

WebKit itself is left **completely untouched**. That is the most important constraint: the engine was not replaced by React or any other browser.

---

## Why Overdrive Works on 14.23 While BrowserPS5 Does Not

| | Overdrive | BrowserPS5 |
|---|---|---|
| Engine | React / QuickJS (no WebKit at all) | Full WebKit 627.1.7 |
| What is sent to port 9021 | A small helper | `browser.elf` = 14 933 600 bytes |
| Installation method | `.exfat` image mounted by ShadowMount+ | `BrowserPS5.elf` installer = 116 MB over 9021 |
| On every launch | Nothing large needs to be sent | Title sends `browser.elf` then waits on 9050 |

The fact that Overdrive works proves that elfldr and ShadowMount+ function on 14.23. It does **not** prove that WebKit is compatible — Overdrive never uses WebKit.

BrowserPS5 stops after the loading screen because the sequence collapses before WebKit ever starts:

1. The title connects to `127.0.0.1:9050` — nobody is listening.
2. It reads `/app0/browser.elf` and sends it raw to `127.0.0.1:9021`.
3. The connection is reset after \~130–147 KB (the documented 14.23 behaviour).
4. The title writes `FAIL sending /app0/browser.elf to elfldr: N of M bytes` into `browser-title.txt` and exits after the loading screen.

The official installer (110 MB) fails for the exact same reason; that is why it “is not recognised and does not install” as an ELF.

---

## What Has Actually Been Built and Tested in This Repository

| Item | Status | Evidence |
|---|---|---|
| `BrowserPS5.exfat` image (242 MB) built from official rc17 | ✅ Built | `fsck.exfat -n` → `clean. directories 5, files 25` |
| Pure-Python exFAT writer `tools/exfat_image.py` | ✅ Works without mount or root | Produced a real image that passed a full fsck |
| Instant `file:` launch scripts (no eboot modification) | ✅ Ready | `tools/start-via-fileuri.ps1` and `.sh` |
| Clean source patch for `start_browser()` | ✅ Written and applies cleanly | `patches/0001-title-file-uri-boot.patch` |
| Full build pipeline from official rc17 | ✅ Ready | `tools/build-all.sh` |
| GitHub Actions workflow in the Overdrive style | ✅ Ready | `.github/workflows/build-exfat.yml` |
| Testing on a real 14.23 console | 🔄 In progress — a second crash was encountered and worked around | See “Second Problem” section below |

---

## Second Problem: SIGSEGV Crash and the `no-sysime` Workaround (Verified on Device)

After the 9021 transfer issue was solved, a second crash appeared on a real 14.23 console:
