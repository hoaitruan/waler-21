"""PP-OCRv5 DBNet Detector + PP-OCRv5-vi ONNX Recognizer (926-char Vietnamese+Latin dict)."""

from __future__ import annotations

import time
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image

from snaptext.core.model_manager import ModelManager
from snaptext.core.models import BBox, CaptureMode, OCRLine, OCROptions, OCRResult
from snaptext.core.normalize import assemble_text, normalize_unicode
from snaptext.core.preprocess import preprocess_image
from snaptext.core.table import format_table
from snaptext.engines.base import OCREngine
from snaptext.engines.detector_onnx import DBNetDetector, make_ort_session


class PPOCRViOnnxEngine(OCREngine):
    """High-speed, pure-ONNX Vietnamese + English OCR engine (Apache-2.0)."""

    name = "ppocr_vi"
    display_name = "PP-OCRv5 Vietnamese (ONNX)"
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

    REC_HEIGHT = 48
    MAX_REC_WIDTH = 1280

    def __init__(
        self,
        model_manager: ModelManager,
        *,
        use_gpu: bool = True,
        shared_detector: DBNetDetector | None = None,
    ) -> None:
        self.model_manager = model_manager
        self.use_gpu = use_gpu
        self.det_path = model_manager.resolve_file("det/ppocrv5_det.onnx")
        self.rec_path = model_manager.resolve_file("ppocr_vi/ppocrv5_vi_rec.onnx")
        self.dict_path = model_manager.resolve_file("ppocr_vi/vi_dict.txt")
        self._detector = shared_detector
        self._rec_session: ort.InferenceSession | None = None
        self._rec_input_name: str = "x"
        self._chars: list[str] = []

    def is_available(self) -> tuple[bool, str]:
        missing = [p.name for p in (self.det_path, self.rec_path, self.dict_path) if not p.exists()]
        if missing:
            return False, f"Missing model files: {', '.join(missing)}"
        return True, "ready"

    def warmup(self) -> None:
        if self._detector is None:
            self._detector = DBNetDetector(self.det_path, use_gpu=self.use_gpu)
        self._detector.warmup()
        if self._rec_session is None:
            self._rec_session = make_ort_session(self.rec_path, use_gpu=self.use_gpu)
            self._rec_input_name = self._rec_session.get_inputs()[0].name
            raw_lines = self.dict_path.read_text(encoding="utf-8").splitlines()
            # Class 0 = blank, classes 1..N = vi_dict.txt lines, class N+1 = space
            self._chars = [""] + raw_lines + [" "]

    def unload(self) -> None:
        self._rec_session = None
        if self._detector is not None:
            self._detector.unload()

    def _recognize_crop(self, crop_bgr: np.ndarray) -> tuple[str, float]:
        assert self._rec_session is not None
        h, w = crop_bgr.shape[:2]
        if h == 0 or w == 0:
            return "", 0.0
        ratio = w / float(h)
        resized_w = min(self.MAX_REC_WIDTH, max(16, int(round(self.REC_HEIGHT * ratio))))
        # Pad width to next multiple of 32 (matching bucketed widths up to 1280)
        if resized_w <= 320:
            pad_w = 320
        elif resized_w <= 640:
            pad_w = 640
        else:
            pad_w = self.MAX_REC_WIDTH
        resized = cv2.resize(crop_bgr, (resized_w, self.REC_HEIGHT), interpolation=cv2.INTER_CUBIC)
        canvas = np.zeros((self.REC_HEIGHT, pad_w, 3), dtype=np.float32)
        canvas[:, :resized_w, :] = (resized.astype(np.float32) / 255.0 - 0.5) / 0.5
        inp = canvas.transpose(2, 0, 1)[None, :, :, :].astype(np.float32)

        out = self._rec_session.run(None, {self._rec_input_name: inp})[0][0]  # (T, C)
        indices = np.argmax(out, axis=1)
        probs = np.max(out, axis=1)

        chars: list[str] = []
        confs: list[float] = []
        prev_idx = 0
        num_chars = len(self._chars)
        for idx, prob in zip(indices, probs):
            idx_i = int(idx)
            if idx_i != 0 and idx_i != prev_idx:
                if idx_i < num_chars:
                    chars.append(self._chars[idx_i])
                    confs.append(float(prob))
            prev_idx = idx_i
        text = "".join(chars).strip()
        conf = float(np.mean(confs)) if confs else 0.0
        return text, conf

    def recognize(self, image: Image.Image, options: OCROptions | None = None) -> OCRResult:
        opts = options or OCROptions()
        t0 = time.perf_counter()
        self.warmup()
        assert self._detector is not None

        steps: list[str] = []
        work_img = image.convert("RGB")
        if opts.preprocess:
            work_img, steps = preprocess_image(
                work_img,
                invert_dark=False,  # Neural detector & rec handle dark mode natively
                upscale_small=True,
                enhance_contrast=True,
                denoise=True,
                deskew=True,
                add_border=True,
            )

        bgr = cv2.cvtColor(np.array(work_img), cv2.COLOR_RGB2BGR)
        boxes = self._detector.detect(bgr)

        lines: list[OCRLine] = []
        if not boxes:
            # Fallback for very tight single-line crops where DBNet misses
            txt, conf = self._recognize_crop(bgr)
            txt = normalize_unicode(txt, nfc=opts.normalize_nfc)
            if txt:
                lines.append(
                    OCRLine(
                        text=txt,
                        confidence=conf,
                        bbox=BBox(0, 0, float(bgr.shape[1]), float(bgr.shape[0])),
                    )
                )
        else:
            for det in boxes:
                txt, conf = self._recognize_crop(det.crop_bgr)
                txt = normalize_unicode(txt, nfc=opts.normalize_nfc)
                if txt:
                    lines.append(OCRLine(text=txt, confidence=conf, bbox=det.bbox))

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
        mean_conf = float(np.mean([ln.confidence for ln in lines])) if lines else 0.0
        return OCRResult(
            text=full_text,
            engine=self.name,
            mode=opts.mode,
            lines=lines,
            elapsed_ms=elapsed_ms,
            mean_confidence=mean_conf,
            preprocessing_applied=steps,
        )
