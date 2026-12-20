# SnapText — Architecture Decision Records (ADRs)

This document records every significant technical choice made while building SnapText, along with the alternatives considered and the rationale.

---

## ADR-001: Pure ONNX Runtime Inference (No PyTorch / PaddlePaddle Runtime)
- **Decision:** Run all neural OCR models (PP-OCRv5 detector, PP-OCRv5-vi recognizer, VietOCR `vgg_transformer`, optional Math-to-LaTeX) through `onnxruntime`.
- **Alternatives considered:** PaddlePaddle (`paddleocr`), PyTorch (`vietocr`, `easyocr`), llama.cpp/vLLM (`surya-ocr`).
- **Rationale:**
  - Keeps the offline `wheelhouse/` under ~250 MB instead of 2–4 GB.
  - Fast cold start and <1 s warm CPU latency on laptop CPUs.
  - Works identically on CPU (`CPUExecutionProvider`) and automatically accelerates when CUDA (`onnxruntime-gpu`) or DirectML (`onnxruntime-directml`) is installed, without ever requiring a GPU.
  - Eliminates fragile framework version conflicts during offline SSD rebuilds.

## ADR-002: Vietnamese Recognition Models & Avoiding Stock PP-OCRv5/v6 Latin Dict Bug
- **Decision:** Pair the stock Apache-2.0 **PP-OCRv5 mobile DBNet detector** (`ppocrv5_det.onnx`) with two pluggable Apache-2.0 Vietnamese ONNX recognizers, and choose the default strictly from benchmark results:
  1. **`ppocr_vi_onnx`:** `dekthedev/PP-OCRv5-mobile-rec-vi-synth-RK3588` (`ppocrv5_vi_rec.onnx`, 8.1 MB, 926-char dictionary covering all 134 accented Vietnamese letters `U+1EA0–U+1EF9` + English/digits/punctuation).
  2. **`vietocr_onnx`:** `lawrnsfeng/vietocr-onnx` (`encoder.onnx` + `decoder.onnx` + `vocab.json`, 154 MB, ONNX export of `pbcquoc/vietocr` `vgg_transformer`, Apache-2.0).
- **Alternatives rejected:**
  - *Stock PP-OCRv5 `latin_PP-OCRv5_mobile_rec` and stock PP-OCRv6 (`ppocrv6_dict.txt`):* Verified in Dec 2026 (PaddleOCR issues #18254, #18395, #18403) that their dictionaries omit 88–92 precomposed Vietnamese tone-marked vowels (`U+1EA0–U+1EF9`), causing ~25%+ CER on Vietnamese.
  - *Surya 2.5:* Model weights use a modified OpenRAIL-M license (commercial restriction >$5M, non-compete, share-alike), require `llama-server`/Docker+vLLM (1.4 GB), take 3–10 s/page on CPU, and scored only 63.6% on Vietnamese in Datalab's internal eval.
  - *EasyOCR:* Pulls in ~2 GB PyTorch and underperforms VietOCR/PP-OCRv5-vi on Vietnamese diacritics.
  - *VNCV:* Uses a custom non-OSI license (`LicenseRef-DevHubSolutions`) and wraps VietOCR.

## ADR-003: Fast Mode & Fallback Engines
- **Decision:**
  - **Fast mode (`winrt`):** `Windows.Media.Ocr` via `winrt-Windows.Media.Ocr` (MIT). Zero model footprint, ~30–60 ms latency, ideal for English or any installed Windows OCR language pack.
  - **Fallback (`tesseract`):** Tesseract 5 (`Apache-2.0`) using local `./models/tessdata/vie.traineddata` and `eng.traineddata` (`tessdata_best` / standard) so language packs are portable and checksummed inside the project folder.

## ADR-004: Global Hotkey Default = `PrintScreen` (`VK_SNAPSHOT`)
- **Decision:** Use `PrintScreen` (PRTS, Win32 `VK_SNAPSHOT = 0x2C`) as the default global capture hotkey per user preference, with `Ctrl+Shift+T` as a configurable alternative/fallback.
- **Rationale:** Matches user's muscle memory. On Windows 11, if "Use the Print screen key to open screen capture" is enabled in Windows Accessibility settings, `RegisterHotKey(VK_SNAPSHOT)` may fail with `ERROR_HOTKEY_ALREADY_REGISTERED`; SnapText detects this immediately, falls back cleanly or notifies the user, and `scripts/doctor.ps1` prints the exact toggle to disable it.

## ADR-005: Desktop UI Framework = PySide6 + `mss`
- **Decision:** Use `PySide6` (Qt 6, LGPLv3) for the dimmed selection overlay, tray icon, preview toast, confidence-highlighted Review window, searchable History window, and Settings dialog; use `mss` (MIT) for multi-monitor physical pixel capture.
- **Rationale:** Qt 6 natively supports Windows Per-Monitor V2 DPI scaling (100%/125%/150%/200%), negative virtual screen coordinates, translucent frameless windows, and rich text editing for low-confidence word highlighting. Capturing via `mss` before showing the overlay freezes the screen so video frames, hover menus, and animations stay still while dragging.

## ADR-006: QR/Barcode & Optional Math-to-LaTeX
- **Decision:**
  - **QR/Barcode:** `zxing-cpp` (Apache-2.0, 1.2 MB self-contained wheel with native C++ bindings; no external system DLLs unlike `pyzbar`).
  - **Math → LaTeX:** Optional ONNX download (`rapid-latex-ocr` / `pix2tex` ONNX weights, MIT) managed via `models/manifest.json`.
  - **Table → TSV/Markdown:** Deterministic geometric row/column clustering from detector bounding boxes (fast, offline, works on Vietnamese & English tables without an extra model).

## ADR-007: Portable Folder Layout & `uv` Lockfile
- **Decision:** Store all runtime state in `./data/`, all models in `./models/` (verified against `./models/manifest.json`), and offline wheels in `./wheelhouse/`. Pin Python 3.12 and dependencies via `pyproject.toml` + `uv.lock`.
- **Rationale:** Copying the folder to an external SSD and running `scripts/rebuild.ps1` (or `scripts/posix/rebuild.sh`) reproduces the exact environment with zero internet access and zero writes to `%APPDATA%` or `~/Library`.

## ADR-008: Unicode NFC Normalization
- **Decision:** Apply `unicodedata.normalize("NFC", text)` to all OCR outputs by default.
- **Rationale:** Ensures Vietnamese diacritics are always single precomposed code points (e.g. `ệ` = U+1EC7) rather than decomposed combining sequences (e.g. `e` + U+0302 + U+0323), preventing broken rendering, search mismatches, and broken copy-paste across apps.

## ADR-009: Benchmark-Selected Default Pipeline (`ppocr_vi`)
- **Decision:** Set `ppocr_vi` (PP-OCRv5 DBNet ONNX detector + 926-char `PP-OCRv5-vi-rec` ONNX recognizer) as the default OCR pipeline.
- **Measured CPU Benchmark (44 screenshots, Ryzen 7 7735HS):**
  - `ppocr_vi`: **0.05% CER, 0.52% WER, p50 84.3 ms, p95 141.1 ms** (0.00% CER on Vietnamese light/dark, English, mixed, tables, code, low-contrast, math, video frames).
  - `tesseract_vie_eng` (baseline): 1.45% CER, 6.76% WER, p50 1178.0 ms, p95 1618.2 ms.
  - `tesseract_vie`: 1.47% CER, 7.41% WER, p50 968.5 ms, p95 1435.0 ms.
  - `vietocr`: 3.38% CER, 10.66% WER, p50 777.7 ms, p95 1125.7 ms (kept as selectable alternative engine).
  - `winrt` (OS-native `en-GB` pack): 15.50% CER overall (0.35% on English), p50 11.4 ms (kept as Fast Mode).
