# BrowserPS5 on 14.23: Does ps5-react Work, and How to Build It the Overdrive Way?

## Direct Answer

ps5-react is **not suitable** for running BrowserPS5. It is a UI framework that renders React/JSX directly onto the PS5 screen. It contains no HTML/CSS/JavaScript engine for web pages and no WebKit whatsoever. An application built with it would be a custom interface similar to Overdrive — not a browser.

What *is* useful from Overdrive is only the packaging and installation method: the application folder is placed inside an exFAT image (64 KB clusters) whose root is the contents of that folder. ShadowMount+ picks it up and shows the title on the home screen. The image is built via GitHub Actions.

The build packages the WebKit runtime inside `BrowserPS5.exfat` and patches runtime paths to `/data/homebrew`; a small boot payload copies the runtime there and asks elfldr to load `browser.elf` from disk. This avoids sending the 14.9 MB browser binary over port 9021, where large transfers fail on 14.23.

The build also applies the verified USB-mouse wheel patch to the RC17 `eboot.bin` after the `start_browser()` patch. It changes only the wheel event's pressed field and scale; the patcher checks the expected SHA-256 and bytes and fails closed on any other binary. USB keyboard input has not been proven or patched; the `no-sysime` marker only skips the crashing system keyboard library.

This repository contains the build, packaging and launch scripts, plus a clean source patch for the file-URI boot path.

---

## How to Use It on 14.23

### What You Need on the Console

- PS5 on firmware 14.23 with ElNino (or any elfldr on port 9021 that supports `file:` URIs).
- kstuff + ShadowMountPlus.
- Local network: PC and console on the same network.

### Step 1: Build or Download the Self-Contained Image

The build includes shared runtime files (libraries, fonts, SSL certificates, adblock, pdfjs) inside the exFAT image. No manual `/user/homebrew` installation is required.

Build the package or download it from the workflow artifacts:

```bash
bash tools/build-all.sh
