"""Optional offline Math-to-LaTeX ONNX recognizer (pix2tex / RapidLaTeXOCR, MIT)."""

from __future__ import annotations

import json
import time

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image

from snaptext.core.model_manager import ModelManager
from snaptext.core.models import CaptureMode, OCRLine, OCROptions, OCRResult
from snaptext.engines.base import OCREngine
from snaptext.engines.detector_onnx import make_ort_session


class MathLatexOnnxEngine(OCREngine):
    """Converts cropped math formula images into LaTeX using optional ONNX weights."""

    name = "math_latex"
    display_name = "Math to LaTeX (ONNX, Optional)"
    supports_modes = frozenset({CaptureMode.MATH})
    is_offline = True

    BOS_TOKEN = 1
    EOS_TOKEN = 2
    MAX_SEQ_LEN = 256

    def __init__(self, model_manager: ModelManager, *, use_gpu: bool = True) -> None:
        self.model_manager = model_manager
        self.use_gpu = use_gpu
        self.enc_path = model_manager.resolve_file("math/encoder.onnx")
        self.dec_path = model_manager.resolve_file("math/decoder.onnx")
        self.tok_path = model_manager.resolve_file("math/tokenizer.json")
        self._enc_sess: ort.InferenceSession | None = None
        self._dec_sess: ort.InferenceSession | None = None
        self._id_to_tok: dict[int, str] = {}

    def is_available(self) -> tuple[bool, str]:
        missing = [p.name for p in (self.enc_path, self.dec_path, self.tok_path) if not p.exists()]
        if missing:
            return False, "Optional math model not downloaded (run: snaptext download-models math_latex_onnx)"
        return True, "ready"

    def warmup(self) -> None:
        if self._enc_sess is None:
            self._enc_sess = make_ort_session(self.enc_path, use_gpu=self.use_gpu)
        if self._dec_sess is None:
            self._dec_sess = make_ort_session(self.dec_path, use_gpu=self.use_gpu)
        if not self._id_to_tok:
            raw = json.loads(self.tok_path.read_text(encoding="utf-8"))
            vocab = raw.get("model", {}).get("vocab", {})
            self._id_to_tok = {int(v): str(k) for k, v in vocab.items()}

    def unload(self) -> None:
        self._enc_sess = None
        self._dec_sess = None

    def recognize(self, image: Image.Image, options: OCROptions | None = None) -> OCRResult:
        t0 = time.perf_counter()
        ok, reason = self.is_available()
        if not ok:
            raise RuntimeError(reason)
        self.warmup()
        assert self._enc_sess is not None and self._dec_sess is not None

        gray = np.array(image.convert("L"))
        h, w = gray.shape[:2]
        # Pad to multiple of 32 within pix2tex bounds (max 672x192)
        scale = min(672.0 / max(1, w), 192.0 / max(1, h), 2.0)
        nw = max(32, int(round(w * scale / 32.0)) * 32)
        nh = max(32, int(round(h * scale / 32.0)) * 32)
        resized = cv2.resize(gray, (nw, nh), interpolation=cv2.INTER_CUBIC)
        inp = ((resized.astype(np.float32) / 255.0) - 0.7931) / 0.1738
        inp = inp[None, None, :, :].astype(np.float32)

        enc_in = self._enc_sess.get_inputs()[0].name
        context = self._enc_sess.run(None, {enc_in: inp})[0]

        dec_inputs = [i.name for i in self._dec_sess.get_inputs()]
        tokens = [self.BOS_TOKEN]
        for _ in range(self.MAX_SEQ_LEN):
            tgt = np.array([tokens], dtype=np.int64)
            feed = {dec_inputs[0]: tgt, dec_inputs[1]: context}
            if len(dec_inputs) >= 3:
                feed[dec_inputs[2]] = np.ones_like(tgt, dtype=np.bool_)
            logits = self._dec_sess.run(None, feed)[0]
            next_tok = int(np.argmax(logits[0, -1]))
            if next_tok == self.EOS_TOKEN:
                break
            tokens.append(next_tok)

        pieces = [self._id_to_tok.get(t, "") for t in tokens[1:]]
        latex = "".join(pieces).replace("\u0120", " ").strip()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        lines = [OCRLine(text=latex, confidence=0.85)] if latex else []
        return OCRResult(
            text=latex,
            engine=self.name,
            mode=CaptureMode.MATH,
            lines=lines,
            elapsed_ms=elapsed_ms,
            mean_confidence=0.85 if latex else 0.0,
        )
