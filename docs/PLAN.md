# SnapText — Architecture & Implementation Plan

> Status: **Approved — In Progress**
> Last updated: 2026-12-21

## 1. Detected Target Environment

| Component | Detected Value |
|---|---|
| **OS** | Microsoft Windows 11 Pro 10.0.26300 (Build 26300) |
| **CPU** | AMD Ryzen 7 7735HS (8 cores / 16 threads) |
| **RAM** | 31.2 GB |
| **GPU** | NVIDIA GeForce RTX 4060 Laptop GPU (8 GB VRAM, driver 621.14) + AMD Radeon iGPU |
| **Python** | 3.12.10 (`C:\Users\T21-A15\AppData\Local\Programs\Python\Python312\python.exe`) |
| **Git** | 2.56.1 (folder `C:\Project\copytool` is currently empty, not yet initialized) |
| **`uv`** | Not installed yet (will be installed/bootstrapped in setup) |
| **Tesseract** | Not installed yet (will be installed or bundled as optional/baseline fallback) |
| **WinRT OCR** | `Windows.Media.Ocr` available; installed language pack: `en-GB` |
| **Monitors** | 1x 1920x1080 currently attached (multi-monitor + 100%/125%/150%/200% DPI scaling supported by design) |

---

## 2. State-of-the-Art Research Findings (December 2026)

Before selecting engines, we verified current versions, licenses, and Vietnamese diacritic support:

### Critical Finding: Stock PP-OCRv5 & PP-OCRv6 Drop Vietnamese Diacritics
- **PaddleOCR PP-OCRv5** (`latin_PP-OCRv5_mobile_rec`) and **PP-OCRv6** (`ppocrv6_dict.txt`, `ppocrv6_tiny_dict.txt`) list `vi` as supported, **but their shipped character dictionaries omit 88–92 precomposed Vietnamese tone-marked vowels (`U+1EA0–U+1EF9`: ạ ả ấ ầ ẩ ẫ ậ ắ ằ ẳ ẵ ặ ẹ ... ự ỳ ỵ ỷ ỹ)** — confirmed by PaddlePaddle/PaddleOCR Issues #18254 (Jul 2026), #18395, and #18403 (Oct 2026).
- Independent benchmarks (`nom-vn.nrl.ai`, May 2026) confirm stock `latin_PP-OCRv5_mobile_rec` suffers ~24.7% CER on clean Vietnamese text because those output classes literally do not exist.
- **However, the PP-OCRv5/v6 text *detector* (DBNet) is script-agnostic and best-in-class** for locating tight text lines across UI, dark mode, video frames, and mixed layouts.

### Engine Comparison (Verified Versions & Licenses)

| Candidate | Role | License | Runtime | Vietnamese Diacritics | CPU Latency (1 paragraph) | Verdict |
|---|---|---|---|---|---|---|
| **PP-OCRv5/v6 Det (ONNX)** | Text line detector | Apache-2.0 | ONNX Runtime (CPU / CUDA / DirectML) | N/A (box detector) | ~80–150 ms | **Selected** as shared detector |
| **PP-OCRv5-vi-rec (ONNX)** (`dekthedev/PP-OCRv5-mobile-rec-vi-synth-RK3588`, 8.1 MB) | Vietnamese + Latin recognizer | Apache-2.0 | ONNX Runtime | **Full 926-char dict** (all 134 Vietnamese accented letters + English/digits/punct) | ~50–150 ms | **Candidate #1** (fast, tiny, mixed vi+en) |
| **VietOCR `vgg_transformer` (ONNX)** (`lawrnsfeng/vietocr-onnx`, 154 MB) | Vietnamese + Latin recognizer | Apache-2.0 | ONNX Runtime (no PyTorch needed) | **Full Vietnamese** (trained on 10M images: printed + noisy + handwritten) | ~200–500 ms | **Candidate #2** (strong on noisy/degraded text) |
| **Tesseract 5 (`vie` / `vie+eng`)** | Classic OCR fallback & baseline | Apache-2.0 | Native CLI / `tessdata_best` | Strong on clean crisp scans (~0–1% CER with `vie`), weaker on dark/UI/noisy text; `vie+eng` drops some marks vs `vie` | ~80–250 ms | **Selected** as Fallback + Benchmark Baseline |
| **Windows.Media.Ocr** (`winrt-Windows.Media.Ocr`) | OS-native Fast mode & baseline | MIT (PyWinRT) | Built-in Windows WinRT | Limited to installed Windows OCR packs (currently `en-GB` only; no built-in `vi-VN` on many Windows installs) | ~30–60 ms | **Selected** as Fast Mode (English/installed langs) + Baseline |
| **Surya 2.5** | Document VLM (689M) | Code Apache-2.0, **Weights Modified OpenRAIL-M** | Requires `llama-server` or Docker+vLLM (1.4 GB) | 63.6% on Datalab's own eval | 3–10 s/page on CPU | **Rejected** (restrictive weight license, >1s latency, weak vi score) |
| **EasyOCR** | CRNN OCR | Apache-2.0 | Requires PyTorch (~2+ GB) | Supported, but slower & lower accuracy than VietOCR/PP-OCRv5-vi | ~500–1500 ms | **Rejected** (PyTorch wheelhouse bloat, inferior accuracy) |
| **VNCV** | Wrapper over VietOCR | Custom (`LicenseRef-DevHubSolutions`) | PyTorch + ONNX | Uses VietOCR under the hood | ~200–400 ms | **Rejected** (non-standard license; our direct ONNX pipeline is cleaner) |

### Specialized Mode Engines (All Pure ONNX / Native Wheels — Zero PyTorch)
- **QR / Barcode:** `zxing-cpp` 3.2.2 (Apache-2.0, 1.2 MB self-contained wheel, supports QR, DataMatrix, Aztec, PDF417, EAN/UPC/Code128).
- **Math → LaTeX (optional download):** `rapid-latex-ocr` / Pix2Text MFR 1.5 ONNX (MIT, ONNX Runtime, ~0.4–0.6 s on CPU). Offloaded to `./models/math/` via `manifest.json`.
- **Table → TSV / Markdown:** Geometric row/column clustering on detector bounding boxes (fast, deterministic, offline, works for Vietnamese & English tables).
- **Code mode:** Bounding-box X-offset indentation reconstruction, disables line joining and spell/punctuation normalization.
- **Cloud Vision-LLM (opt-in, off by default):** OpenAI-compatible Vision API (works with OpenAI, Gemini, Anthropic proxy, or local Ollama). API key read from `SNAPTEXT_LLM_API_KEY` env var or gitignored `./data/secrets.json`.

### Default Pipeline Selection Policy
We will implement **all 4 core OCR backends** (PP-OCRv5 Det + PP-OCRv5-vi-rec ONNX, PP-OCRv5 Det + VietOCR ONNX, Tesseract `vie`/`vie+eng`, Windows.Media.Ocr) behind one pluggable interface, benchmark them on our 40+ screenshot Vietnamese/English suite (`bench/run.py`), and **pick the default pipeline strictly from measured CER, WER, and p95 latency (< 1.0 s on CPU)**.

---

## 3. System Architecture

### Core Principle: Pure ONNX Runtime + Modular Layers
Avoiding PyTorch/PaddlePaddle cuts the offline `wheelhouse/` from ~3 GB down to **~150–250 MB**, makes cold starts fast, and enables GPU acceleration automatically when available (`CUDAExecutionProvider` / `DmlExecutionProvider`) while seamlessly running on CPU (`CPUExecutionProvider`) on any machine.

```
C:/Project/copytool/
├── pyproject.toml              # Pinned Python 3.12 + dependencies
├── uv.lock                     # Reproducible lockfile
├── README.md                   # Install, usage, hotkeys, backup/rebuild, benchmarks
├── docs/
│   ├── PLAN.md                 # This plan
│   └── DECISIONS.md            # Architecture Decision Records (ADRs)
├── src/snaptext/
│   ├── __init__.py
│   ├── __main__.py             # CLI & GUI entrypoint
│   ├── config.py               # Relative-path portable config (./data/config.json)
│   ├── core/
│   │   ├── models.py           # OCRResult, OCRLine, OCRWord, BBox, CaptureMode
│   │   ├── normalize.py        # Unicode NFC, line-break / paragraph / join-lines / code indent
│   │   ├── preprocess.py       # Auto-detect dark mode, small text upscale, contrast, deskew, denoise
│   │   ├── table.py            # Geometric table -> TSV / Markdown formatter
│   │   ├── history.py          # SQLite searchable capture history (./data/history.db)
│   │   └── model_manager.py    # manifest.json loader, SHA256 verifier, downloader
│   ├── engines/
│   │   ├── base.py             # Abstract OCREngine protocol + registry
│   │   ├── detector_onnx.py    # Shared PP-OCRv5/v6 DBNet ONNX text-line detector
│   │   ├── ppocr_vi_onnx.py    # PP-OCRv5 Det + PP-OCRv5-vi-rec ONNX recognizer
│   │   ├── vietocr_onnx.py     # PP-OCRv5 Det + VietOCR vgg_transformer ONNX
│   │   ├── winrt_ocr.py        # Windows.Media.Ocr (Fast mode)
│   │   ├── tesseract_ocr.py    # Tesseract 5 fallback (vie / vie+eng)
│   │   ├── barcode_engine.py   # zxing-cpp QR & barcode decoder
│   │   ├── math_latex.py       # Optional ONNX LaTeX formula recognizer
│   │   └── cloud_llm.py        # Optional, off-by-default Vision LLM engine
│   ├── worker/
│   │   └── service.py          # Background warm-model worker thread/process (<1s response)
│   └── ui/
│       ├── app.py              # PySide6 QApplication, Per-Monitor V2 DPI setup
│       ├── hotkey.py           # Windows RegisterHotKey global hotkey listener
│       ├── capture.py          # Multi-monitor HiDPI screenshot (mss + Win32) & dimmed overlay
│       ├── tray.py             # System tray icon, mode selector, recent history, quit
│       ├── toast.py            # Non-intrusive preview toast with "Review / Edit" button
│       ├── review.py           # Confidence-highlighted editor + re-run with another engine
│       ├── history_win.py      # Searchable history viewer
│       └── settings_win.py     # Hotkey, engine, mode, autostart, cloud opt-in settings
├── scripts/
│   ├── setup.ps1               # Windows: venv from uv.lock + wheelhouse, verify models, self-test
│   ├── backup.ps1              # Copy portable project to SSD (exclude .venv, caches, build)
│   ├── rebuild.ps1             # Offline rebuild on new machine from SSD
│   ├── doctor.ps1              # Diagnostics: Python, deps, models, hotkey conflicts, WinRT langs
│   ├── uninstall.ps1           # Remove optional autostart registry entry
│   └── posix/                  # Bash equivalents (setup.sh, backup.sh, rebuild.sh, doctor.sh, uninstall.sh)
├── models/
│   └── manifest.json           # URLs, versions, sizes, SHA256 checksums for every model
├── data/                       # Runtime config.json, history.db (gitignored except .gitkeep)
├── wheelhouse/                 # Offline Python wheels for zero-internet rebuild (gitignored)
├── bench/
│   ├── generate_dataset.py     # Reproducible generator for 40+ realistic screenshot test cases
│   ├── dataset/                # 40+ PNGs + ground-truth .txt files
│   └── run.py                  # CER, WER, latency (p50/p95) benchmark runner
└── tests/                      # pytest unit tests (engines, NFC, preprocess, config, backup dry-run)
```

### UI & Multi-Monitor HiDPI Strategy (Windows 11)
- **Framework:** `PySide6` (Qt 6, LGPLv3) — native Per-Monitor V2 DPI awareness, crisp translucent full-screen overlays spanning virtual desktop coordinates (including negative coordinates when secondary monitors are left/above primary), reliable system tray, and rich text editing for low-confidence word highlighting.
- **Screen Capture:** `mss` (MIT) captures the exact physical pixels across all monitors before showing the dimmed overlay, so dragging freezes the screen (crucial for video frames, hover tooltips, and transient menus).
- **Global Hotkey:** Native Win32 `RegisterHotKey` via `ctypes` (no polling, no elevated privileges required, detects conflicts immediately for `doctor.ps1`). Default hotkey: **`PrintScreen`** (`VK_SNAPSHOT` / PRTS, per user preference; configurable with `Ctrl+Shift+T` as fallback if Windows Snipping Tool owns Print Screen).
- **Clipboard:** Qt `QClipboard` / Win32 clipboard with guaranteed Unicode NFC normalization.

### Preprocessing Pipeline (Automatic, Image-Adaptive)
1. **Dark-mode detection:** Measure border/background luminance; if dark background + light text, invert for engines that prefer dark-on-light (e.g., Tesseract) while keeping native polarity where neural models perform better (verified via benchmark!).
2. **Small-text auto-upscaling:** Estimate text height / crop dimensions; upscale small UI crops (2×–3× cubic/Lanczos) so characters hit optimal ~32–48 px recognition height.
3. **Contrast & denoise:** Gentle CLAHE / unsharp mask only when local contrast is low; bilateral denoise only when high-frequency noise (e.g., video compression artifacts) is detected.
4. **Deskew:** Estimate text angle via minAreaRect / projection profile; deskew only if angle is between 0.5° and 15°.

---

## 4. Portability & Offline Rebuild Design

- **Zero hard-coded paths:** All runtime paths resolve relative to the project root (`Path(__file__).resolve().parents[2]`).
- **Self-contained state:** `./data/config.json`, `./data/history.db`, `./models/`, `./wheelhouse/`.
- **Environment:** Pinned Python `3.12` + `pyproject.toml` + `uv.lock`. `uv` handles fast locked installs and offline wheelhouse installation (`--offline --find-links ./wheelhouse`).
- **Models:** `./models/manifest.json` tracks every file's URL, version, license, byte size, and SHA-256. `setup.ps1` / `rebuild.ps1` verifies checksums offline without hitting the network.
- **Scripts:**
  - `scripts/setup.ps1`: Checks/installs `uv`, creates `.venv` from `uv.lock` (uses `wheelhouse/` if present), verifies/downloads models, runs `doctor` + self-test.
  - `scripts/backup.ps1 -To <SSDPath>`: Populates `wheelhouse/` if requested, then mirrors the portable folder to `<SSDPath>` excluding `.venv`, `__pycache__`, `.pytest_cache`, `build/`, `dist/`, and secrets.
  - `scripts/rebuild.ps1`: Runs completely offline from the SSD copy using `wheelhouse/` + pre-verified `models/`.
  - `scripts/doctor.ps1`: Verifies Python, `.venv`, ONNX Runtime providers (CPU/GPU), model SHA-256s, hotkey availability, WinRT OCR packs, Tesseract availability, and prints concrete fixes.
  - `scripts/uninstall.ps1`: Cleanly removes optional Windows startup registry entry (`HKCU\Software\Microsoft\Windows\CurrentVersion\Run\SnapText`).

---

## 5. Implementation Milestones (Git Commit After Each)

| Milestone | Deliverable | Verification |
|---|---|---|
| **M1: Repo, Tooling & Core Contracts** | `git init`, `pyproject.toml`, `uv.lock`, `docs/DECISIONS.md`, config, Unicode NFC & text normalizer, abstract `OCREngine` interface, `manifest.json` + SHA-256 manager | `pytest` unit tests pass |
| **M2: Preprocessing & OCR Engines** | Image-adaptive preprocessor, PP-OCRv5 ONNX detector, `ppocr_vi_onnx`, `vietocr_onnx`, `winrt_ocr`, `tesseract_ocr`, `zxing-cpp` barcode, `table.py`, `code` mode, optional `math_latex` & `cloud_llm` | Engine smoke tests + unit tests pass |
| **M3: Benchmark Suite (40+ Cases)** | `bench/dataset/` (40+ screenshots: Vietnamese light/dark/fonts/sizes, English, mixed, tiny UI, low-contrast, tables, code, math, video frames + ground truth `.txt`), `bench/run.py` measuring CER, WER, p50/p95 CPU & GPU latency | Real numbers select the default pipeline; results documented |
| **M4: Desktop App & Multi-Monitor UI** | Warm background worker, `Ctrl+Shift+T` global hotkey, frozen-screen HiDPI overlay across monitors, clipboard copy + preview toast, confidence-highlighted Review window (edit/re-run), searchable History, Tray icon, Settings | Interactive + automated UI/DPI tests pass |
| **M5: Portability Scripts & Offline Rebuild** | `setup.ps1`, `backup.ps1`, `rebuild.ps1`, `doctor.ps1`, `uninstall.ps1` + POSIX `.sh` equivalents, `wheelhouse/` export, dry-run backup/rebuild tests, comprehensive `README.md` with benchmark table | `doctor.ps1` green, offline rebuild dry-run passes, all tests pass |

---

## 6. Key Risks & Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| **Vietnamese diacritic errors** (e.g., `ả` vs `à`, `ơ` vs `o`, `ư` vs `u`, small UI fonts) | High — core goal | Benchmark 4 engines on 40+ real-style cases; auto-upscale small text; enforce Unicode NFC; offer 1-click engine re-run in Review window |
| **CPU latency > 1.0 s** on laptop CPU | Medium | Keep ONNX sessions warm in background worker; benchmark PP-OCRv5-vi-rec (8 MB, ~100 ms) vs VietOCR ONNX (154 MB, ~300 ms); auto-use GPU if available |
| **Multi-monitor + mixed HiDPI scaling** (100%/125%/150%/200%) misalignment | High — ruins snip UX | Set `PerMonitorAwareV2`, map logical Qt overlay coords to physical `mss` pixel coords per-screen, unit-test coordinate transforms |
| **Offline rebuild breaks on new PC** (missing system DLLs or wrong Python version) | High — core portability goal | Pin Python 3.12, bundle pure wheels in `wheelhouse/` (no PyTorch/CUDA toolkit required), verify all model SHA-256s in `manifest.json`, test offline install |
| **Tesseract not pre-installed** on target Windows machine | Low–Medium | Treat Tesseract as an optional fallback & benchmark baseline; `doctor.ps1` detects it and gives a one-line `winget install` command (or portable path config) |
| **Hotkey conflict** with another app | Low | `RegisterHotKey` fails fast with clear notification + `doctor.ps1` check + configurable hotkey in Settings |
