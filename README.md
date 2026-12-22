# SnapText

A portable, offline-first screen-to-text (OCR) desktop tool built for **maximum Vietnamese diacritic accuracy**, English, and mixed Vietnamese/English text.

Press a hotkey (`PrintScreen` or `Ctrl+Shift+T`), drag a box over any part of your screen (images, videos, PDFs, blocked-copy apps, remote desktops), and get Unicode NFC text copied to your clipboard in **< 150 ms** on a laptop CPU.

---

## Benchmark Results (44 Screenshots, Laptop CPU)

Measured on **AMD Ryzen 7 7735HS (CPU-only)** across 44 screenshots (`bench/dataset/`): Vietnamese light/dark across 8 fonts, English, mixed Vietnamese/English, tiny 11–13 px UI text, low-contrast text, tables, code, math expressions, and compressed video frames.

| Engine / Pipeline | Overall CER (%) | Overall WER (%) | p50 Latency (ms) | p95 Latency (ms) |
|---|---:|---:|---:|---:|
| **`ppocr_vi` (Default)** | **0.05%** | **0.52%** | **84.3** | **141.1** |
| `tesseract_vie_eng` (Baseline) | 1.45% | 6.76% | 1178.0 | 1618.2 |
| `tesseract_vie` | 1.47% | 7.41% | 968.5 | 1435.0 |
| `vietocr` | 3.38% | 10.66% | 777.7 | 1125.7 |
| `winrt` (OS-native `en-GB` pack) | 15.50% | 63.85% | 11.4 | 25.5 |

### CER (%) by Category

| Category | `ppocr_vi` | `vietocr` | `tesseract_vie` | `tesseract_vie_eng` | `winrt` |
|---|---:|---:|---:|---:|---:|
| `vi_light` | **0.00%** | 1.41% | 1.41% | 1.64% | 22.74% |
| `vi_dark` | **0.00%** | 0.94% | 0.47% | 0.31% | 24.18% |
| `english` | **0.00%** | 3.00% | 0.71% | 0.18% | 0.35% |
| `mixed` | **0.00%** | 4.42% | 0.14% | 0.14% | 11.88% |
| `tiny_ui` | **0.92%** | 3.23% | 2.30% | 2.30% | 19.35% |
| `low_contrast` | **0.00%** | **0.00%** | 0.43% | 0.43% | 16.17% |
| `table` | **0.00%** | 3.20% | 3.20% | 4.57% | 15.07% |
| `code` | **0.00%** | 8.78% | 2.93% | 2.93% | 5.37% |
| `math` | **0.00%** | 40.30% | 22.39% | 20.90% | 14.93% |
| `video_frame` | **0.00%** | 3.36% | 2.01% | 1.34% | 20.13% |

Reproduce anytime with:
```powershell
.\.venv\Scripts\python.exe bench\run.py
```

---

## Features

- **Multi-monitor & HiDPI aware:** Freezes all monitors via `mss` before dimming, so video frames and hover menus stay still. Tested for 100%, 125%, 150%, and 200% scaling.
- **Ultra-lightweight & Warm-on-Demand:**
  - **12.3 MB total required models** (`ppocrv5_det` 4.6 MB + `ppocrv5_vi_rec` 7.7 MB); heavier optional engines (`vietocr`, `tesseract`, `math_latex`) download only on demand.
  - **Lazy engine loading & pre-warm while dragging:** Starts in the system tray without loading unused OCR backends; pre-warms ONNX models in a background thread the moment you press `PrintScreen` (while you drag the selection box) and auto-unloads after 5 minutes of idle to minimize background RAM, while shrinking ONNX Runtime CPU memory arenas and immediately releasing full-desktop capture buffers.
- **Pluggable OCR engines (`src/snaptext/engines/`):**
  - `ppocr_vi` (Default): PP-OCRv5 DBNet ONNX detector + 926-char Vietnamese+Latin ONNX recognizer (Apache-2.0).
  - `vietocr`: PP-OCRv5 DBNet + VietOCR `vgg_transformer` ONNX (Apache-2.0).
  - `winrt`: Windows `Windows.Media.Ocr` fast mode (~11 ms).
  - `tesseract`: Tesseract 5 fallback with portable `./models/tessdata/`.
  - `barcode`: Offline QR & 1D/2D barcode decoder (`zxing-cpp`, Apache-2.0).
  - `math_latex`: Optional offline ONNX Math-to-LaTeX (`snaptext download-models math_latex_onnx`).
  - `cloud_llm`: Optional, **off by default** OpenAI-compatible Vision LLM (reads key from `SNAPTEXT_LLM_API_KEY` or gitignored `./data/secrets.json`).
- **Image-adaptive preprocessing:** Auto dark-mode inversion, small-text upscaling (2x–3x), CLAHE contrast boost, Immerkaer noise-gated denoise, and deskew.
- **Unicode NFC normalization:** Vietnamese diacritics are always emitted as composed NFC characters.
- **Extra capture modes** (hold modifier while releasing mouse, or switch in tray menu):
  - **Normal (`Text`):** Preserves line breaks and paragraph spacing.
  - **Hold `Shift` (`Join`):** Merges wrapped lines into clean paragraphs.
  - **Hold `Ctrl` (`Table`):** Reconstructs Markdown table (or TSV via tray menu).
  - **Hold `Alt` (`Code`):** Preserves leading indentation, disables autocorrect.
- **Review, History & Settings:** Confidence-highlighted Review window (edit, copy, or re-run with another engine) and searchable SQLite history in `./data/history.db`.

---

## Quick Start (Windows 11)

```powershell
git clone https://github.com/hoaitruan/snaptext.git
cd snaptext

# 1. Create lean .venv from uv.lock & download 12.3 MB required ONNX models (pass -Dev for pytest/ruff/bench)
.\scripts\setup.ps1

# 2. Launch the tray & hotkey app
.\.venv\Scripts\snaptext.exe
```

### CLI Commands

```powershell
.\.venv\Scripts\snaptext.exe status
.\.venv\Scripts\snaptext.exe ocr path\to\image.png
.\.venv\Scripts\snaptext.exe ocr path\to\table.png --mode table_md
.\.venv\Scripts\snaptext.exe verify-models
.\.venv\Scripts\snaptext.exe download-models vietocr_vgg_transformer
.\.venv\Scripts\snaptext.exe download-models tesseract_tessdata
.\.venv\Scripts\snaptext.exe download-models math_latex_onnx
```

---

## Hotkeys & Windows 11 Print Screen Note

- **Primary Hotkey:** `PrintScreen` (`VK_SNAPSHOT` / PRTS)
- **Fallback Hotkey:** `Ctrl+Shift+T` (also active if Windows Snipping Tool owns `PrintScreen`)
- **Cancel Selection:** `Esc` or Right-click

If Windows 11 intercepts `PrintScreen` for Snipping Tool, disable it once at:
`Settings -> Accessibility -> Keyboard -> Use the Print screen key to open screen capture -> Off`
(Or run `.\scripts\doctor.ps1` to check.)

---

## Portability: Backup to SSD & Offline Rebuild

Everything lives inside this single folder (`./data`, `./models`, `./wheelhouse`). Nothing is written to `%APPDATA%` or `~/Library` (except optional autostart, which `uninstall.ps1` removes).

### 1. Back up to an external SSD
```powershell
.\scripts\backup.ps1 -To E:\Backups\SnapText
```
This exports all locked Python wheels into `./wheelhouse/` and mirrors the portable folder to `E:\Backups\SnapText` (excluding `.venv`, caches, and `secrets.json`).

### 2. Rebuild on a new machine with NO internet
Plug in the SSD, copy the folder (or run directly from it), and run:
```powershell
.\scripts\rebuild.ps1
```

### 3. Diagnostics & Uninstall
```powershell
.\scripts\doctor.ps1
.\scripts\uninstall.ps1
```

*(POSIX bash equivalents are in `scripts/posix/`.)*

---

## Architecture & Decisions

See `docs/PLAN.md` and `docs/DECISIONS.md`.
