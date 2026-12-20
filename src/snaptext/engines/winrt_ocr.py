"""Windows 10/11 OS-native fast OCR engine using Windows.Media.Ocr (WinRT)."""

from __future__ import annotations

import asyncio
import sys
import time

from PIL import Image

from snaptext.core.models import BBox, CaptureMode, OCRLine, OCROptions, OCRResult, OCRWord
from snaptext.core.normalize import assemble_text, normalize_unicode
from snaptext.core.preprocess import preprocess_image
from snaptext.core.table import format_table
from snaptext.engines.base import OCREngine


class WinRTOCREngine(OCREngine):
    """Fast OS-native OCR on Windows using Windows.Media.Ocr."""

    name = "winrt"
    display_name = "Windows Native OCR (Fast)"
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

    def __init__(self, preferred_lang: str | None = None) -> None:
        self.preferred_lang = preferred_lang
        self._engine = None
        self._lang_tag: str = ""

    def is_available(self) -> tuple[bool, str]:
        if sys.platform != "win32":
            return False, "Windows.Media.Ocr is only available on Windows"
        try:
            from winrt.windows.media.ocr import OcrEngine as WinOcrEngine

            langs = list(WinOcrEngine.available_recognizer_languages)
            if not langs:
                return False, "No Windows OCR language packs installed"
            tags = [lang.language_tag for lang in langs]
            return True, f"installed packs: {', '.join(tags)}"
        except Exception as exc:
            return False, f"winrt-Windows.Media.Ocr unavailable: {exc}"

    def _ensure_engine(self):
        if self._engine is not None:
            return self._engine
        from winrt.windows.globalization import Language
        from winrt.windows.media.ocr import OcrEngine as WinOcrEngine

        if self.preferred_lang:
            lang = Language(self.preferred_lang)
            if WinOcrEngine.is_language_supported(lang):
                self._engine = WinOcrEngine.try_create_from_language(lang)
                if self._engine is not None:
                    self._lang_tag = lang.language_tag
                    return self._engine

        # Prefer vi if installed, else user profile language, else first available
        for tag in ("vi-VN", "vi", "en-US", "en-GB"):
            lang = Language(tag)
            if WinOcrEngine.is_language_supported(lang):
                self._engine = WinOcrEngine.try_create_from_language(lang)
                if self._engine is not None:
                    self._lang_tag = tag
                    return self._engine

        self._engine = WinOcrEngine.try_create_from_user_profile_languages()
        if self._engine is None:
            langs = list(WinOcrEngine.available_recognizer_languages)
            if not langs:
                raise RuntimeError("No Windows OCR language packs are installed")
            self._engine = WinOcrEngine.try_create_from_language(langs[0])
            self._lang_tag = langs[0].language_tag
        else:
            self._lang_tag = self._engine.recognizer_language.language_tag
        return self._engine

    def warmup(self) -> None:
        self._ensure_engine()

    async def _recognize_async(self, rgba_bytes: bytes, width: int, height: int):
        from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.storage.streams import DataWriter

        engine = self._ensure_engine()
        writer = DataWriter()
        writer.write_bytes(rgba_bytes)
        buf = writer.detach_buffer()
        bitmap = SoftwareBitmap.create_copy_from_buffer(
            buf, BitmapPixelFormat.RGBA8, width, height
        )
        return await engine.recognize_async(bitmap)

    def recognize(self, image: Image.Image, options: OCROptions | None = None) -> OCRResult:
        opts = options or OCROptions()
        t0 = time.perf_counter()

        steps: list[str] = []
        work_img = image.convert("RGB")
        if opts.preprocess:
            work_img, steps = preprocess_image(
                work_img,
                invert_dark=True,
                upscale_small=True,
                enhance_contrast=True,
                denoise=False,
                deskew=False,
                add_border=True,
            )

        rgba = work_img.convert("RGBA")
        raw_res = asyncio.run(self._recognize_async(rgba.tobytes(), rgba.width, rgba.height))

        lines: list[OCRLine] = []
        for line in raw_res.lines:
            words: list[OCRWord] = []
            xs1, ys1, xs2, ys2 = [], [], [], []
            for w in line.words:
                r = w.bounding_rect
                wb = BBox(r.x, r.y, r.x + r.width, r.y + r.height)
                xs1.append(wb.x1)
                ys1.append(wb.y1)
                xs2.append(wb.x2)
                ys2.append(wb.y2)
                words.append(
                    OCRWord(
                        text=normalize_unicode(w.text, nfc=opts.normalize_nfc),
                        confidence=0.90,  # WinRT does not expose per-word probabilities
                        bbox=wb,
                    )
                )
            line_box = BBox(min(xs1), min(ys1), max(xs2), max(ys2)) if xs1 else None
            line_text = normalize_unicode(line.text, nfc=opts.normalize_nfc).strip()
            if line_text:
                lines.append(
                    OCRLine(text=line_text, confidence=0.90, bbox=line_box, words=words)
                )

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
        return OCRResult(
            text=full_text,
            engine=self.name,
            mode=opts.mode,
            lines=lines,
            elapsed_ms=elapsed_ms,
            mean_confidence=0.90 if lines else 0.0,
            preprocessing_applied=steps,
            metadata={"winrt_lang": self._lang_tag},
        )
