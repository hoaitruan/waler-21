"""Tesseract 5 OCR engine using portable ./models/tessdata and word-level TSV output."""

from __future__ import annotations

import csv
import io
import os
import shutil
import subprocess
import time
from pathlib import Path

from PIL import Image

from snaptext.core.model_manager import ModelManager
from snaptext.core.models import BBox, CaptureMode, OCRLine, OCROptions, OCRResult, OCRWord
from snaptext.core.normalize import assemble_text, normalize_unicode
from snaptext.core.preprocess import preprocess_image
from snaptext.core.table import format_table
from snaptext.engines.base import OCREngine


def find_tesseract_binary(configured_cmd: str = "") -> str | None:
    if configured_cmd and Path(configured_cmd).exists():
        return configured_cmd
    found = shutil.which("tesseract")
    if found:
        return found
    for candidate in (
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ):
        if Path(candidate).exists():
            return candidate
    return None


class TesseractOCREngine(OCREngine):
    """Tesseract 5 fallback & baseline engine with portable tessdata."""

    name = "tesseract"
    display_name = "Tesseract 5 (Fallback)"
    supports_modes = frozenset(
        {
            CaptureMode.TEXT,
            CaptureMode.JOIN,
            CaptureMode.TABLE_MD,
            CaptureMode.TABLE_TSV,
            CaptureMode.CODE,
        }
    )
    is_offline = True

    def __init__(
        self,
        model_manager: ModelManager,
        *,
        tesseract_cmd: str = "",
        lang: str = "vie",
    ) -> None:
        self.model_manager = model_manager
        self.tesseract_cmd = tesseract_cmd
        self.lang = lang
        self.tessdata_dir = model_manager.resolve_file("tessdata")

    def is_available(self) -> tuple[bool, str]:
        exe = find_tesseract_binary(self.tesseract_cmd)
        if not exe:
            return False, "tesseract executable not found in PATH or Program Files"
        vie_file = self.tessdata_dir / "vie.traineddata"
        if self.tessdata_dir.exists() and vie_file.exists():
            return True, f"ready ({exe}, portable tessdata)"
        return True, f"ready ({exe}, system tessdata; run setup to fetch portable vie.traineddata)"

    def recognize(self, image: Image.Image, options: OCROptions | None = None) -> OCRResult:
        opts = options or OCROptions()
        t0 = time.perf_counter()
        exe = find_tesseract_binary(self.tesseract_cmd)
        if not exe:
            raise RuntimeError("Tesseract executable not found")

        steps: list[str] = []
        work_img = image.convert("RGB")
        if opts.preprocess:
            work_img, steps = preprocess_image(
                work_img,
                invert_dark=True,
                upscale_small=True,
                enhance_contrast=True,
                denoise=True,
                deskew=True,
                add_border=True,
            )

        buf = io.BytesIO()
        work_img.save(buf, format="PNG")
        png_bytes = buf.getvalue()

        lang = str(opts.extra.get("tesseract_lang", self.lang))
        psm = "6" if opts.mode != CaptureMode.CODE else "6"
        cmd = [exe, "stdin", "stdout", "-l", lang, "--oem", "1", "--psm", psm]
        if self.tessdata_dir.exists() and any(self.tessdata_dir.glob("*.traineddata")):
            cmd.extend(["--tessdata-dir", str(self.tessdata_dir)])
        cmd.extend(["-c", "tessedit_create_tsv=1"])
        env = os.environ.copy()

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            cmd,
            input=png_bytes,
            capture_output=True,
            env=env,
            creationflags=creationflags,
            timeout=30,
        )
        if proc.returncode != 0:
            err = proc.stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError(f"Tesseract failed (rc={proc.returncode}): {err}")

        tsv_text = proc.stdout.decode("utf-8", errors="replace")
        lines = self._parse_tsv(tsv_text, nfc=opts.normalize_nfc)

        if opts.mode in (CaptureMode.TABLE_MD, CaptureMode.TABLE_TSV):
            full_text = format_table(lines, mode=opts.mode, nfc=opts.normalize_nfc)
        else:
            full_text = assemble_text(
                lines,
                mode=opts.mode,
                join_lines=opts.join_lines or opts.mode == CaptureMode.JOIN,
                nfc=opts.normalize_nfc,
            )

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        confs = [ln.confidence for ln in lines if ln.text.strip()]
        mean_conf = sum(confs) / len(confs) if confs else 0.0
        return OCRResult(
            text=full_text,
            engine=self.name,
            mode=opts.mode,
            lines=lines,
            elapsed_ms=elapsed_ms,
            mean_confidence=mean_conf,
            preprocessing_applied=steps,
            metadata={"tesseract_lang": lang},
        )

    @staticmethod
    def _parse_tsv(tsv_text: str, *, nfc: bool) -> list[OCRLine]:
        reader = csv.DictReader(io.StringIO(tsv_text), delimiter="\t")
        grouped: dict[tuple[str, str, str], list[OCRWord]] = {}
        for row in reader:
            txt = (row.get("text") or "").strip()
            if not txt:
                continue
            try:
                conf = max(0.0, min(1.0, float(row.get("conf", "-1")) / 100.0))
                x = float(row.get("left", "0"))
                y = float(row.get("top", "0"))
                w = float(row.get("width", "0"))
                h = float(row.get("height", "0"))
            except ValueError:
                continue
            key = (
                row.get("block_num", "0"),
                row.get("par_num", "0"),
                row.get("line_num", "0"),
            )
            grouped.setdefault(key, []).append(
                OCRWord(
                    text=normalize_unicode(txt, nfc=nfc),
                    confidence=conf,
                    bbox=BBox(x, y, x + w, y + h),
                )
            )

        lines: list[OCRLine] = []
        for words in grouped.values():
            if not words:
                continue
            text = " ".join(w.text for w in words)
            conf = sum(w.confidence for w in words) / len(words)
            xs1 = [w.bbox.x1 for w in words if w.bbox]
            ys1 = [w.bbox.y1 for w in words if w.bbox]
            xs2 = [w.bbox.x2 for w in words if w.bbox]
            ys2 = [w.bbox.y2 for w in words if w.bbox]
            bbox = BBox(min(xs1), min(ys1), max(xs2), max(ys2)) if xs1 else None
            lines.append(OCRLine(text=text, confidence=conf, bbox=bbox, words=words))
        return lines
