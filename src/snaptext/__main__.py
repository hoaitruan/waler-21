"""CLI & GUI entrypoint for SnapText."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from snaptext.config import ConfigManager
from snaptext.core.model_manager import ModelManager
from snaptext.core.models import CaptureMode, OCROptions


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(prog="snaptext", description="SnapText portable OCR tool")
    sub = parser.add_subparsers(dest="command")

    ocr_p = sub.add_parser("ocr", help="Run OCR on an image file and print text")
    ocr_p.add_argument("image", type=Path, help="Path to image file")
    ocr_p.add_argument("--engine", default=None, help="Engine name (ppocr_vi, vietocr, winrt, tesseract, barcode, math_latex, cloud_llm)")
    ocr_p.add_argument("--mode", default="text", choices=[m.value for m in CaptureMode])
    ocr_p.add_argument("--join-lines", action="store_true")
    ocr_p.add_argument("--no-preprocess", action="store_true")

    dl_p = sub.add_parser("download-models", help="Download & verify models from ./models/manifest.json")
    dl_p.add_argument("names", nargs="*", help="Specific model names (default: all required)")

    sub.add_parser("verify-models", help="Verify checksums of downloaded models")
    sub.add_parser("status", help="Print engine availability & config status")
    sub.add_parser("gui", help="Launch SnapText desktop tray & hotkey app (default)")

    args = parser.parse_args(argv)
    cm = ConfigManager()
    cfg = cm.load()
    mm = ModelManager(root=cm.root)

    if args.command == "ocr":
        from PIL import Image

        from snaptext.engines.factory import build_default_registry

        reg = build_default_registry(cfg, cm, mm)
        eng_name = args.engine or cfg.default_engine
        eng = reg.get(eng_name)
        ok, reason = eng.is_available()
        if not ok:
            print(f"Engine '{eng_name}' unavailable: {reason}", file=sys.stderr)
            return 2
        img = Image.open(args.image).convert("RGB")
        opts = OCROptions(
            mode=CaptureMode(args.mode),
            join_lines=args.join_lines,
            normalize_nfc=cfg.normalize_nfc,
            preprocess=not args.no_preprocess,
        )
        res = eng.recognize(img, opts)
        print(res.text)
        return 0

    if args.command == "download-models":
        entries = mm.load_manifest()
        targets = args.names or [n for n, e in entries.items() if e.required]
        for name in targets:
            print(f"Downloading {name}...")
            files = mm.download_model(name)
            print(f"  -> {len(files)} file(s) ready")
        return 0

    if args.command == "verify-models":
        results = mm.verify_all(required_only=False)
        failed = False
        for name, (ok, issues) in results.items():
            tag = "OK" if ok else "MISSING/FAIL"
            print(f"{name:26s} {tag}  {'; '.join(issues)}")
            if not ok and mm.load_manifest()[name].required:
                failed = True
        return 1 if failed else 0

    if args.command == "status":
        from snaptext.engines.factory import build_default_registry

        reg = build_default_registry(cfg, cm, mm)
        print(f"Project root : {cm.root}")
        print(f"Hotkey       : {cfg.hotkey} (fallback: {cfg.fallback_hotkey})")
        print(f"Default eng  : {cfg.default_engine}")
        for name, (ok, reason) in reg.list_status().items():
            print(f"  - {name:12s}: {'OK' if ok else 'NO'} ({reason})")
        return 0

    from snaptext.ui.app import run_gui

    return run_gui()


if __name__ == "__main__":
    raise SystemExit(main())
