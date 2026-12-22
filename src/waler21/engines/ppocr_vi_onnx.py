"""PP-OCRv5 DBNet Detector + PP-OCRv5-vi ONNX Recognizer (926-char Vietnamese+Latin dict)."""

from __future__ import annotations

import time
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image

from waler21.core.model_manager import ModelManager
from typing import Callable

from waler21.core.models import BBox, CaptureMode, OCRLine, OCROptions, OCRResult
from waler21.core.normalize import assemble_text, normalize_unicode
from waler21.core.preprocess import preprocess_image_array
from waler21.core.table import format_table
from waler21.engines.base import OCREngine
from waler21.engines.detector_onnx import DBNetDetector, make_ort_run_options, make_ort_session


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
    BATCH_SIZE = 6

    def __init__(
        self,
        model_manager: ModelManager,
        *,
        use_gpu: bool = True,
        shared_detector: DBNetDetector | Callable[[], DBNetDetector] | None = None,
    ) -> None:
        self.model_manager = model_manager
        self.use_gpu = use_gpu
        fp16_det = model_manager.resolve_file("det/ppocrv5_det_fp16.onnx")
        self.det_path = fp16_det if fp16_det.exists() else model_manager.resolve_file("det/ppocrv5_det.onnx")
        fp16_rec = model_manager.resolve_file("ppocr_vi/ppocrv5_vi_rec_fp16.onnx")
        self.rec_path = fp16_rec if fp16_rec.exists() else model_manager.resolve_file("ppocr_vi/ppocrv5_vi_rec.onnx")
        self.dict_path = model_manager.resolve_file("ppocr_vi/vi_dict.txt")
        self._detector_factory = shared_detector if callable(shared_detector) else None
        self._detector = None if callable(shared_detector) else shared_detector
        self._rec_session: ort.InferenceSession | None = None
        self._run_opts: ort.RunOptions | None = None
        self._rec_input_name: str = "x"
        self._chars: list[str] = []

    def is_available(self) -> tuple[bool, str]:
        missing = [p.name for p in (self.det_path, self.rec_path, self.dict_path) if not p.exists()]
        if missing:
            return False, f"Missing model files: {', '.join(missing)}"
        return True, "ready"

    def warmup(self) -> None:
        if self._detector is None:
            if self._detector_factory is not None:
                self._detector = self._detector_factory()
            else:
                self._detector = DBNetDetector(self.det_path, use_gpu=self.use_gpu)
        self._detector.warmup()
        if self._rec_session is None:
            self._rec_session = make_ort_session(self.rec_path, use_gpu=self.use_gpu)
            self._run_opts = make_ort_run_options()
            self._rec_input_name = self._rec_session.get_inputs()[0].name
            raw_lines = self.dict_path.read_text(encoding="utf-8").splitlines()
            # Class 0 = blank, classes 1..N = vi_dict.txt lines, class N+1 = space
            self._chars = [""] + raw_lines + [" "]

    def unload(self) -> None:
        self._rec_session = None
        self._run_opts = None
        if self._detector is not None:
            self._detector.unload()

    def _decode_ctc(self, row_logits: np.ndarray) -> tuple[str, float]:
        indices = np.argmax(row_logits, axis=1)
        probs = np.max(row_logits, axis=1)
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

    def _recognize_crops(self, crops_bgr: list[np.ndarray]) -> list[tuple[str, float]]:
        """Recognize line crops grouped into trained width buckets (320 / 640 / 1280) with mini-batching."""
        assert self._rec_session is not None
        if not crops_bgr:
            return []

        results: list[tuple[str, float]] = [("", 0.0)] * len(crops_bgr)
        buckets: dict[int, list[tuple[int, np.ndarray, int]]] = {320: [], 640: [], self.MAX_REC_WIDTH: []}
        for idx, crop in enumerate(crops_bgr):
            h, w = crop.shape[:2]
            if h <= 0 or w <= 0:
                continue
            rw = min(self.MAX_REC_WIDTH, max(16, int(round(self.REC_HEIGHT * (w / float(h))))))
            pad_w = 320 if rw <= 320 else (640 if rw <= 640 else self.MAX_REC_WIDTH)
            buckets[pad_w].append((idx, crop, rw))

        for pad_w, items in buckets.items():
            for start in range(0, len(items), self.BATCH_SIZE):
                chunk = items[start : start + self.BATCH_SIZE]
                batch = np.zeros((len(chunk), 3, self.REC_HEIGHT, pad_w), dtype=np.float32)
                for b_i, (_, crop, rw) in enumerate(chunk):
                    resized = cv2.resize(crop, (rw, self.REC_HEIGHT), interpolation=cv2.INTER_CUBIC)
                    norm = (resized.astype(np.float32) / 255.0 - 0.5) / 0.5
                    batch[b_i, :, :, :rw] = norm.transpose(2, 0, 1)

                outs = self._rec_session.run(
                    None, {self._rec_input_name: batch}, run_options=self._run_opts
                )[0]
                for b_i, (orig_idx, _, _) in enumerate(chunk):
                    results[orig_idx] = self._decode_ctc(outs[b_i])
        return results

    def recognize(self, image: Image.Image, options: OCROptions | None = None) -> OCRResult:
        opts = options or OCROptions()
        t0 = time.perf_counter()
        self.warmup()
        assert self._detector is not None

        steps: list[str] = []
        src = image if image.mode == "RGB" else image.convert("RGB")
        rgb = np.asarray(src)
        if opts.preprocess:
            rgb, steps = preprocess_image_array(
                rgb,
                invert_dark=False,  # Neural detector & rec handle dark mode natively
                upscale_small=True,
                enhance_contrast=True,
                denoise=True,
                deskew=True,
                add_border=True,
            )

        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        boxes = self._detector.detect(bgr)

        lines: list[OCRLine] = []
        if not boxes:
            # Fallback for very tight single-line crops where DBNet misses
            txt, conf = self._recognize_crops([bgr])[0]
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
            decoded = self._recognize_crops([det.crop_bgr for det in boxes])
            for det, (txt, conf) in zip(boxes, decoded):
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
