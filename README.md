# BrowserPS5 on 14.23: Does ps5-react Work, and How to Build It the Overdrive Way?

## Direct Answer

ps5-react is **not suitable** for running BrowserPS5. It is a UI framework that renders React/JSX directly onto the PS5 screen. It contains no HTML/CSS/JavaScript engine for web pages and no WebKit whatsoever. An application built with it would be a custom interface similar to Overdrive — not a browser.

What *is* useful from Overdrive is only the packaging and installation method: the application folder is placed inside an exFAT image (64 KB clusters) whose root is the contents of that folder. ShadowMount+ picks it up and shows the title on the home screen. The image is built via GitHub Actions.

Using this method you can produce `BrowserPS5.exfat`, but the image alone is not enough. BrowserPS5 requires runtime files in `/user/homebrew` (approximately 400 MB) that the exFAT does not carry, and every launch requires sending `browser.elf` (14.9 MB) to elfldr on port 9021. On 14.23 this transfer is the most likely point of failure and the reason the application stops after the loading screen.

The practical fix is to leave WebKit completely unchanged and modify only the boot line so that it asks elfldr to load `browser.elf` from disk with a short `file:` message instead of sending the entire file. The title folder is then packaged as an exFAT image exactly like Overdrive.

This repository contains the complete practical implementation: build, packaging and launch scripts, a clean source patch that fixes the boot path in `title.cpp`, and the rest of this file is the technical report itself.

---

## How to Use It on 14.23

### What You Need on the Console

- PS5 on firmware 14.23 with ElNino (or any elfldr on port 9021 that supports `file:` URIs).
- kstuff + ShadowMountPlus.
- Local network: PC and console on the same network.

### Step 1: Install `/user/homebrew` Once

The browser needs shared runtime files (libraries, fonts, SSL certificates, adblock, pdfjs) in `/user/homebrew`. These are not included in the exFAT image because ShadowMount+ only mounts the title folder.

Build the package or download it from the workflow artifacts:

```bash
bash tools/build-all.sh
