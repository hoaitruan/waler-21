# waler.21

An ultra-lightweight, portable, offline-first **screen capture & Vietnamese/English OCR desktop replacement** for Windows (with Linux/macOS CLI & IPC hotkey support).

**waler.21** completely replaces your default `PrintScreen` snipping & recording tool: press `PrintScreen` to freeze all monitors at physical HiDPI resolution, draw boxes/highlights if needed, and instantly **OCR Vietnamese/English text (`0.05% CER`)**, **Copy Screenshot Image (`CF_DIB`)**, **Pin Screenshot to Screen**, **Save PNG**, or **Record Screen Video (`.mp4` H.264 + AAC) for a Selected Region or Full Screen** with **Internal System Audio ONLY** or **External Microphone Audio ONLY** — powered by a **6.26 MB** FP16 ONNX model bundle and **zero Qt/PySide6/FFmpeg bloat**.

---

## Why waler.21 is Ultra-Light

| Metric | Value |
|---|---|
| **Required ONNX Model Bundle** | **6.26 MB total** (`ppocrv5_det_fp16.onnx` 2.38 MB + `ppocrv5_vi_rec_fp16.onnx` 3.88 MB) |
| **UI Runtime Dependency Footprint** | **0 MB extra wheel** (Native Win32 `Shell_NotifyIconW` + `CF_DIB` + `WH_KEYBOARD_LL` + built-in `tkinter`; dropped 207 MB `PySide6`) |
| **Tray Cold Idle RAM** | **~28 MB** (lazy engine imports; auto-unloads ONNX models after 5 min idle, pre-warms while you drag selection!) |
| **Vietnamese + English OCR Accuracy** | **0.05% CER / 0.52% WER** across 44 benchmark screenshots |
| **CPU Latency (Ryzen 7 7735HS, no GPU)** | **~85–128 ms p50** / **~145 ms p95** |

---

## Full Screen-Capture Replacement (`PrintScreen` Takeover)

By default, **waler.21** automatically takes over `PrintScreen` from Windows 11 Snipping Tool (both via `HKCU\Control Panel\Keyboard\PrintScreenKeyForSnippingEnabled = 0` and an automatic low-level `VK_SNAPSHOT` hook so it works immediately without rebooting or opening Windows Settings; cleanly restored by `scripts/uninstall.ps1`).

### Global Hotkeys
- **`PrintScreen`** — Freeze screen & open interactive Capture Selection + Floating Toolbar:
  - **`Enter` or `T`**: **OCR Text → Clipboard** (Unicode `NFC`; hold `Shift` = Join lines, `Ctrl` = Markdown Table, `Alt` = Code indentation)
  - **`C` or `Ctrl+C`**: **Copy Screenshot Image → Clipboard** (paste directly into Zalo, Messenger, Discord, Word, Docs, Teams, Chrome)
  - **`P` or `Ctrl+P`**: **Pin to Screen** (floating always-on-top window: drag to move, mouse wheel to zoom `25%–300%`, `Ctrl+Wheel` for opacity, right-click to OCR / Copy / Save / Close)
  - **`S` or `Ctrl+S`**: **Save PNG** to `./data/captures/` + copy image to clipboard
  - **`V`**: **Record Selected Region → `.mp4`** (H.264 + AAC into `./data/recordings/`)
  - **`F`**: **Record Full Screen → `.mp4`**
  - **`A`**: Cycle Recording Audio Source (**`Trong máy / System Loopback Only`** · **`Mic ngoài / External Mic Only`** · **`Cả hai / Both`** · **`Tắt tiếng / Mute`**)
  - **`R` / `H` / `Z`**: Draw **Red Callout Box**, **Yellow Highlighter**, or **Undo** directly on the capture
  - **`Esc` / Right-click**: Reset selection or cancel
- **`Shift+PrintScreen`** — 1-drag **Instant Copy Screenshot Image** to clipboard
- **`Ctrl+PrintScreen`** — 1-drag **Instant Pin Region to Screen**
- **`Ctrl+Shift+R`** — **Start Full-Screen Recording / Stop & Save Active Recording** (while recording, a floating timer pill with `[⏸ Pause]` and `[■ Stop & Save]` stays visible on your screen while automatically excluded from the recorded video via Windows `WDA_EXCLUDEFROMCAPTURE`!)
- **`Ctrl+Shift+T`** — Fallback hotkey

*(Prefer 1-drag instant OCR without the toolbar? Switch **"On Mouse Release"** to `instant_ocr` in Settings!)*

---

## Benchmark Results (44 Screenshots, Laptop CPU)

Measured on **AMD Ryzen 7 7735HS (CPU-only)** across 44 screenshots (`bench/dataset/`): Vietnamese light/dark across 8 fonts, English, mixed Vietnamese/English, tiny 11–13 px UI text, low-contrast text, tables, code, math expressions, and compressed video frames.

| Engine / Pipeline | Model Size | Overall CER (%) | Overall WER (%) | p50 Latency (ms) | p95 Latency (ms) |
|---|---:|---:|---:|---:|---:|
| **`ppocr_vi` (FP16 Default)** | **6.26 MB** | **0.05%** | **0.52%** | **128.4** | **151.4** |
| `ppocr_vi` (FP32 Optional) | 12.30 MB | 0.05% | 0.52% | 84.3 | 141.1 |
| `tesseract_vie_eng` (Baseline) | 26.55 MB | 1.45% | 6.76% | 1178.0 | 1618.2 |
| `vietocr` (Optional) | 147.01 MB | 3.38% | 10.66% | 777.7 | 1125.7 |
| `winrt` (OS-native `en-GB` pack) | 0 MB | 15.50% | 63.85% | 11.4 | 25.5 |

---

## Quick Start (Windows 10 / 11)

```powershell
git clone https://github.com/hoaitruan/waler-21.git
cd waler-21

# 1. Create lean .venv, download 6.26 MB FP16 ONNX models, and activate PrintScreen takeover
.\scripts\setup.ps1

# 2. Launch waler.21 in the system tray (or double-click waler.21.cmd)
.\waler.21.cmd
```

*(Or download `waler.21-v0.2.0-win64-portable.zip` directly from **GitHub Releases** — models are pre-bundled inside!)*

### CLI Commands

```powershell
.\.venv\Scripts\waler.21.exe status
.\.venv\Scripts\waler.21.exe trigger capture          # Wake running daemon (<2 ms UDP IPC)
.\.venv\Scripts\waler.21.exe trigger capture_image    # Trigger instant image snip
.\.venv\Scripts\waler.21.exe trigger capture_pin      # Trigger pin-to-screen snip
.\.venv\Scripts\waler.21.exe trigger record_region    # Select region & record MP4
.\.venv\Scripts\waler.21.exe trigger record_fullscreen
.\.venv\Scripts\waler.21.exe trigger record_stop
.\.venv\Scripts\waler.21.exe record --audio system --duration 10          # Record 10s fullscreen with PC audio only
.\.venv\Scripts\waler.21.exe record --audio mic --region 100,100,1280,720 # Record region with external mic only
.\.venv\Scripts\waler.21.exe ocr path\to\image.png
.\.venv\Scripts\waler.21.exe ocr path\to\table.png --mode table_md
.\.venv\Scripts\waler.21.exe takeover-printscreen     # Claim PrintScreen (--restore to revert)
.\.venv\Scripts\waler.21.exe verify-models
.\.venv\Scripts\waler.21.exe download-models vietocr_vgg_transformer
```

### Linux (X11 / Wayland) & macOS Shortcut Binding
Bind `PrintScreen` in GNOME / KDE / Sway / macOS System Shortcuts to:
```bash
/path/to/waler-21/.venv/bin/waler21 trigger
```
`waler21 trigger` communicates over localhost UDP IPC (`./data/ipc_port`) to wake the running daemon in `<2 ms` without root privileges.

---

## Portability: SSD Backup, Offline Rebuild & Release Packaging

Everything lives inside this single folder (`./data`, `./models`, `./wheelhouse`).

```powershell
# Build a distributable portable .zip (pre-bundled with 6.26 MB FP16 models)
.\scripts\build_release.ps1

# Back up with offline Python wheelhouse to an external SSD
.\scripts\backup.ps1 -To E:\Backups\waler.21

# Rebuild on a new machine with NO internet
.\scripts\rebuild.ps1

# Diagnostics & clean uninstall (restores default Windows PrintScreen)
.\scripts\doctor.ps1
.\scripts\uninstall.ps1
```

---

## License

Apache-2.0 (see [LICENSE](LICENSE)).
