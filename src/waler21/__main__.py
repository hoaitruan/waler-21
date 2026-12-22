"""CLI & GUI entrypoint for waler.21."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from waler21 import APP_NAME, __version__
from waler21.config import ConfigManager
from waler21.core.model_manager import ModelManager
from waler21.core.models import CaptureMode, OCROptions


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        prog="waler.21",
        description=f"{APP_NAME} v{__version__} — Ultra-lightweight screen capture & Vietnamese OCR tool",
    )
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    sub = parser.add_subparsers(dest="command")

    ocr_p = sub.add_parser("ocr", help="Run OCR on an image file and print text")
    ocr_p.add_argument("image", type=Path, help="Path to image file")
    ocr_p.add_argument(
        "--engine",
        default=None,
        help="Engine name (ppocr_vi, vietocr, winrt, tesseract, barcode, math_latex, cloud_llm)",
    )
    ocr_p.add_argument("--mode", default="text", choices=[m.value for m in CaptureMode])
    ocr_p.add_argument("--join-lines", action="store_true")
    ocr_p.add_argument("--no-preprocess", action="store_true")

    trig_p = sub.add_parser(
        "trigger",
        help="Trigger screen capture on a running waler.21 daemon (or launch GUI capture if none running)",
    )
    trig_p.add_argument(
        "action",
        nargs="?",
        default="capture",
        choices=["capture", "capture_toolbar", "capture_image", "capture_pin", "capture_ocr"],
    )

    tk_p = sub.add_parser(
        "takeover-printscreen",
        help="Replace (or --restore) Windows 11 Snipping Tool on the PrintScreen key",
    )
    tk_p.add_argument("--restore", action="store_true", help="Restore Windows Snipping Tool PrintScreen")

    sub.add_parser(
        "optimize-models",
        help="Compress downloaded ONNX models to FP16 (~50%% smaller disk footprint, 0.05%% CER)",
    )

    dl_p = sub.add_parser("download-models", help="Download & verify models from ./models/manifest.json")
    dl_p.add_argument("names", nargs="*", help="Specific model names (default: all required)")

    sub.add_parser("verify-models", help="Verify checksums of downloaded models")
    sub.add_parser("status", help="Print engine availability, PrintScreen takeover & config status")
    sub.add_parser("gui", help="Launch waler.21 system tray, screen capture & OCR app (default)")

    args = parser.parse_args(argv)
    cm = ConfigManager()
    cfg = cm.load()
    mm = ModelManager(root=cm.root)

    if args.command == "ocr":
        from PIL import Image

        from waler21.engines.factory import build_default_registry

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

    if args.command == "trigger":
        from waler21.ui.hotkey import send_ipc_trigger

        if send_ipc_trigger(cm.data_dir, args.action):
            return 0
        from waler21.ui.app import run_gui

        return run_gui(initial_capture=args.action)

    if args.command == "takeover-printscreen":
        from waler21.ui.hotkey import set_windows_printscreen_takeover

        ok, msg = set_windows_printscreen_takeover(not args.restore)
        print(msg)
        return 0 if ok else 1

    if args.command == "optimize-models":
        from waler21.core.quantize import compress_onnx_fp16

        pairs = [
            (mm.resolve_file("det/ppocrv5_det.onnx"), mm.resolve_file("det/ppocrv5_det_fp16.onnx")),
            (mm.resolve_file("ppocr_vi/ppocrv5_vi_rec.onnx"), mm.resolve_file("ppocr_vi/ppocrv5_vi_rec_fp16.onnx")),
        ]
        compressed_any = False
        for src, dst in pairs:
            target_src = src if src.exists() else dst
            if not target_src.exists():
                continue
            old_b, new_b = compress_onnx_fp16(target_src, dst)
            print(f"  {dst.name}: {old_b / 1048576:.2f} MB -> {new_b / 1048576:.2f} MB")
            compressed_any = True
        if not compressed_any:
            print("No local ONNX models found to compress.", file=sys.stderr)
            return 1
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
        from waler21.engines.factory import build_default_registry

        reg = build_default_registry(cfg, cm, mm)
        print(f"Application     : {APP_NAME} v{__version__}")
        print(f"Project root    : {cm.root}")
        print(f"Capture hotkey  : {cfg.hotkey} (Image: {cfg.image_hotkey}, Pin: {cfg.pin_hotkey}, Fallback: {cfg.fallback_hotkey})")
        print(f"PrintScreen own : {'YES (replaces Windows Snipping Tool)' if cfg.takeover_printscreen else 'NO'}")
        print(f"Release action  : {cfg.capture_action}")
        print(f"Default engine  : {cfg.default_engine}")
        for name, (ok, reason) in reg.list_status().items():
            print(f"  - {name:12s}: {'OK' if ok else 'NO'} ({reason})")
        return 0

    from waler21.ui.hotkey import send_ipc_trigger

    # Prevent duplicate background tray instances: if already running, trigger capture!
    if send_ipc_trigger(cm.data_dir, "capture"):
        return 0

    from waler21.ui.app import run_gui

    return run_gui()


if __name__ == "__main__":
    raise SystemExit(main())
