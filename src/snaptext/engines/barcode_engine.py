"""QR code and 1D/2D barcode decoder using zxing-cpp (Apache-2.0)."""

from __future__ import annotations

import time

import numpy as np
import zxingcpp
from PIL import Image

from snaptext.core.models import BBox, CaptureMode, OCRLine, OCROptions, OCRResult
from snaptext.core.normalize import normalize_unicode
from snaptext.engines.base import OCREngine


class BarcodeEngine(OCREngine):
    """Offline QR & barcode decoder backed by zxing-cpp."""

    name = "barcode"
    display_name = "QR & Barcode (ZXing-C++)"
    supports_modes = frozenset({CaptureMode.BARCODE})
    is_offline = True

    def is_available(self) -> tuple[bool, str]:
        return True, "ready (zxing-cpp)"

    def recognize(self, image: Image.Image, options: OCROptions | None = None) -> OCRResult:
        opts = options or OCROptions(mode=CaptureMode.BARCODE)
        t0 = time.perf_counter()
        rgb = np.array(image.convert("RGB"))
        barcodes = zxingcpp.read_barcodes(rgb)

        lines: list[OCRLine] = []
        formats: list[str] = []
        for bc in barcodes:
            txt = normalize_unicode(bc.text, nfc=opts.normalize_nfc).strip()
            if not txt:
                continue
            fmt = str(bc.format)
            formats.append(fmt)
            pos = bc.position
            xs = [pos.top_left.x, pos.top_right.x, pos.bottom_left.x, pos.bottom_right.x]
            ys = [pos.top_left.y, pos.top_right.y, pos.bottom_left.y, pos.bottom_right.y]
            bbox = BBox(float(min(xs)), float(min(ys)), float(max(xs)), float(max(ys)))
            lines.append(OCRLine(text=txt, confidence=1.0, bbox=bbox))

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        full_text = "\n".join(ln.text for ln in lines)
        return OCRResult(
            text=full_text,
            engine=self.name,
            mode=CaptureMode.BARCODE,
            lines=lines,
            elapsed_ms=elapsed_ms,
            mean_confidence=1.0 if lines else 0.0,
            metadata={"formats": formats},
        )
