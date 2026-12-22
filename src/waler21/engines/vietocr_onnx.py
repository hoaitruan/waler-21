"""PP-OCRv5 DBNet Detector + VietOCR vgg_transformer ONNX Recognizer."""

from __future__ import annotations

import json
import time

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image

from typing import Callable

from waler21.core.model_manager import ModelManager
from waler21.core.models import BBox, CaptureMode, OCRLine, OCROptions, OCRResult
from waler21.core.normalize import assemble_text, normalize_unicode
from waler21.core.preprocess import preprocess_image
from waler21.core.table import format_table
from waler21.engines.base import OCREngine
from waler21.engines.detector_onnx import DBNetDetector, make_ort_session


def _softmax(x: np.ndarray) -> np.ndarray:
    e = np.exp(x - np.max(x, axis=-1, keepdims=True))
    return e / np.sum(e, axis=-1, keepdims=True)


class VietOCROnnxEngine(OCREngine):
    """VietOCR vgg_transformer running purely on ONNX Runtime (no PyTorch required)."""

    name = "vietocr"
    display_name = "VietOCR Transformer (ONNX)"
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

    IMG_HEIGHT = 32
    MIN_WIDTH = 32
    MAX_WIDTH = 512
    MAX_SEQ_LEN = 128
    PAD_TOKEN = 0
    GO_TOKEN = 1
    EOS_TOKEN = 2
    MASK_TOKEN = 3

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
        self.enc_path = model_manager.resolve_file("vietocr/encoder.onnx")
        self.dec_path = model_manager.resolve_file("vietocr/decoder.onnx")
        self.vocab_path = model_manager.resolve_file("vietocr/vocab.json")
        self._detector_factory = shared_detector if callable(shared_detector) else None
        self._detector = None if callable(shared_detector) else shared_detector
        self._enc_sess: ort.InferenceSession | None = None
        self._dec_sess: ort.InferenceSession | None = None
        self._enc_in: str = "img"
        self._dec_tgt_in: str = "tgt"
        self._dec_mem_in: str = "memory"
        self._vocab: list[str] = []

    def is_available(self) -> tuple[bool, str]:
        missing = [
            p.name
            for p in (self.det_path, self.enc_path, self.dec_path, self.vocab_path)
            if not p.exists()
        ]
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
        if self._enc_sess is None:
            self._enc_sess = make_ort_session(self.enc_path, use_gpu=self.use_gpu)
            self._enc_in = self._enc_sess.get_inputs()[0].name
        if self._dec_sess is None:
            self._dec_sess = make_ort_session(self.dec_path, use_gpu=self.use_gpu)
            dec_inputs = [i.name for i in self._dec_sess.get_inputs()]
            if len(dec_inputs) >= 2:
                self._dec_tgt_in, self._dec_mem_in = dec_inputs[0], dec_inputs[1]
        if not self._vocab:
            raw = json.loads(self.vocab_path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                self._vocab = [str(c) for c in raw]
            elif isinstance(raw, dict) and "chars" in raw:
                self._vocab = list(str(raw["chars"]))
            elif isinstance(raw, str):
                self._vocab = list(raw)
            else:
                self._vocab = [str(v) for v in raw.values()]

    def unload(self) -> None:
        self._enc_sess = None
        self._dec_sess = None
        if self._detector is not None:
            self._detector.unload()

    def _recognize_crop(self, crop_rgb: np.ndarray) -> tuple[str, float]:
        assert self._enc_sess is not None and self._dec_sess is not None
        h, w = crop_rgb.shape[:2]
        if h == 0 or w == 0:
            return "", 0.0
        new_w = int(round(self.IMG_HEIGHT * (w / float(h))))
        new_w = max(self.MIN_WIDTH, min(self.MAX_WIDTH, ((new_w + 9) // 10) * 10))
        resized = cv2.resize(crop_rgb, (new_w, self.IMG_HEIGHT), interpolation=cv2.INTER_CUBIC)
        inp = resized.astype(np.float32) / 255.0
        inp = inp.transpose(2, 0, 1)[None, :, :, :]  # [1, 3, 32, W]

        memory = self._enc_sess.run(None, {self._enc_in: inp})[0]

        tokens: list[int] = [self.GO_TOKEN]
        confs: list[float] = []
        for _ in range(self.MAX_SEQ_LEN):
            tgt = np.array(tokens, dtype=np.int64).reshape(-1, 1)
            logits = self._dec_sess.run(
                None, {self._dec_tgt_in: tgt, self._dec_mem_in: memory}
            )[0]
            step_logits = logits[-1] if logits.ndim == 2 else logits[0, -1]
            probs = _softmax(step_logits)
            next_tok = int(np.argmax(probs))
            if next_tok == self.EOS_TOKEN:
                break
            tokens.append(next_tok)
            confs.append(float(probs[next_tok]))

        chars: list[str] = []
        for tok in tokens[1:]:
            idx = tok - 4
            if 0 <= idx < len(self._vocab):
                chars.append(self._vocab[idx])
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
                invert_dark=True,
                upscale_small=True,
                enhance_contrast=True,
                denoise=True,
                deskew=True,
                add_border=True,
            )

        rgb = np.array(work_img)
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        boxes = self._detector.detect(bgr)

        lines: list[OCRLine] = []
        if not boxes:
            txt, conf = self._recognize_crop(rgb)
            txt = normalize_unicode(txt, nfc=opts.normalize_nfc)
            if txt:
                lines.append(
                    OCRLine(
                        text=txt,
                        confidence=conf,
                        bbox=BBox(0, 0, float(rgb.shape[1]), float(rgb.shape[0])),
                    )
                )
        else:
            for det in boxes:
                crop_rgb = cv2.cvtColor(det.crop_bgr, cv2.COLOR_BGR2RGB)
                txt, conf = self._recognize_crop(crop_rgb)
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
