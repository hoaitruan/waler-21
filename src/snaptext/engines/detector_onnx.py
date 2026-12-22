"""Shared PP-OCRv5 DBNet ONNX text-line detector."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
import pyclipper

from snaptext.core.models import BBox


@dataclass
class DetectedBox:
    bbox: BBox
    polygon: np.ndarray  # shape (4, 2) float32
    score: float
    crop_bgr: np.ndarray


def select_ort_providers(*, use_gpu: bool = True) -> list[str]:
    """Pick best available ONNX Runtime execution providers, always falling back to CPU."""
    avail = ort.get_available_providers()
    providers: list[str] = []
    if use_gpu:
        for ep in ("CUDAExecutionProvider", "DmlExecutionProvider", "CoreMLExecutionProvider"):
            if ep in avail:
                providers.append(ep)
    if "CPUExecutionProvider" in avail:
        providers.append("CPUExecutionProvider")
    return providers or avail


def make_ort_session(model_path: Path, *, use_gpu: bool = True) -> ort.InferenceSession:
    opts = ort.SessionOptions()
    opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
    opts.add_session_config_entry("session.inter_op.allow_spinning", "0")
    cpu_count = os.cpu_count() or 4
    opts.intra_op_num_threads = max(1, min(cpu_count // 2, 6))
    opts.inter_op_num_threads = 1
    opts.log_severity_level = 3
    providers = select_ort_providers(use_gpu=use_gpu)
    return ort.InferenceSession(str(model_path), sess_options=opts, providers=providers)


def make_ort_run_options() -> ort.RunOptions:
    """Return RunOptions that shrink CPU BFCArena memory after each inference call."""
    ro = ort.RunOptions()
    ro.add_run_config_entry("memory.enable_memory_arena_shrinkage", "cpu:0")
    return ro


class DBNetDetector:
    """PP-OCRv5 mobile DBNet text-line detector running on ONNX Runtime."""

    MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
    STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)

    def __init__(
        self,
        model_path: Path,
        *,
        use_gpu: bool = True,
        max_side_len: int = 960,
        thresh: float = 0.3,
        box_thresh: float = 0.55,
        unclip_ratio: float = 1.6,
    ) -> None:
        self.model_path = model_path
        self.use_gpu = use_gpu
        self.max_side_len = max_side_len
        self.thresh = thresh
        self.box_thresh = box_thresh
        self.unclip_ratio = unclip_ratio
        self._session: ort.InferenceSession | None = None
        self._run_opts: ort.RunOptions | None = None
        self._input_name: str = "x"

    def warmup(self) -> None:
        if self._session is None:
            self._session = make_ort_session(self.model_path, use_gpu=self.use_gpu)
            self._run_opts = make_ort_run_options()
            self._input_name = self._session.get_inputs()[0].name

    def unload(self) -> None:
        self._session = None
        self._run_opts = None

    def detect(self, bgr: np.ndarray) -> list[DetectedBox]:
        """Detect text-line boxes and return cropped BGR line images."""
        self.warmup()
        assert self._session is not None

        src_h, src_w = bgr.shape[:2]
        if src_h == 0 or src_w == 0:
            return []

        # Resize keeping aspect ratio, dimensions rounded to multiples of 32
        ratio = 1.0
        if max(src_h, src_w) > self.max_side_len:
            ratio = self.max_side_len / float(max(src_h, src_w))
        resize_h = max(32, int(round(src_h * ratio / 32.0)) * 32)
        resize_w = max(32, int(round(src_w * ratio / 32.0)) * 32)

        resized = cv2.resize(bgr, (resize_w, resize_h), interpolation=cv2.INTER_LINEAR)
        # BGR -> float32 normalized with ImageNet stats
        inp = resized.astype(np.float32) / 255.0
        inp = (inp - self.MEAN) / self.STD
        inp = inp.transpose(2, 0, 1)[None, :, :, :].astype(np.float32)

        pred = self._session.run(None, {self._input_name: inp}, run_options=self._run_opts)[0]
        prob_map = pred[0, 0]
        bitmap = (prob_map > self.thresh).astype(np.uint8)

        contours, _ = cv2.findContours(bitmap, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        scale_x = src_w / float(resize_w)
        scale_y = src_h / float(resize_h)

        results: list[DetectedBox] = []
        for contour in contours[:1000]:
            if len(contour) < 4:
                continue
            pts, sside = self._get_mini_boxes(contour)
            if sside < 3.0:
                continue
            score = self._box_score_fast(prob_map, pts)
            if score < self.box_thresh:
                continue
            unclipped = self._unclip(pts, self.unclip_ratio)
            if unclipped is None or len(unclipped) == 0:
                continue
            box, sside2 = self._get_mini_boxes(unclipped)
            if sside2 < 5.0:
                continue

            box[:, 0] = np.clip(box[:, 0] * scale_x, 0, src_w)
            box[:, 1] = np.clip(box[:, 1] * scale_y, 0, src_h)
            box = self._order_points_clockwise(box)

            crop = self._crop_quad(bgr, box)
            if crop.size == 0 or crop.shape[0] < 4 or crop.shape[1] < 4:
                continue

            x1, y1 = float(np.min(box[:, 0])), float(np.min(box[:, 1]))
            x2, y2 = float(np.max(box[:, 0])), float(np.max(box[:, 1]))
            results.append(
                DetectedBox(
                    bbox=BBox(x1=x1, y1=y1, x2=x2, y2=y2),
                    polygon=box,
                    score=score,
                    crop_bgr=crop,
                )
            )

        # Sort top-to-bottom, left-to-right
        results.sort(key=lambda b: (b.bbox.y1, b.bbox.x1))
        return results

    @staticmethod
    def _get_mini_boxes(contour: np.ndarray) -> tuple[np.ndarray, float]:
        rect = cv2.minAreaRect(contour)
        points = cv2.boxPoints(rect)
        points = sorted(points.tolist(), key=lambda x: x[0])
        if points[1][1] > points[0][1]:
            idx1, idx4 = 0, 1
        else:
            idx1, idx4 = 1, 0
        if points[3][1] > points[2][1]:
            idx2, idx3 = 2, 3
        else:
            idx2, idx3 = 3, 2
        box = np.array([points[idx1], points[idx2], points[idx3], points[idx4]], dtype=np.float32)
        return box, float(min(rect[1]))

    @staticmethod
    def _box_score_fast(prob_map: np.ndarray, box: np.ndarray) -> float:
        h, w = prob_map.shape[:2]
        pts = box.copy()
        xmin = int(np.clip(np.floor(pts[:, 0].min()), 0, w - 1))
        xmax = int(np.clip(np.ceil(pts[:, 0].max()), 0, w - 1))
        ymin = int(np.clip(np.floor(pts[:, 1].min()), 0, h - 1))
        ymax = int(np.clip(np.ceil(pts[:, 1].max()), 0, h - 1))
        mask = np.zeros((ymax - ymin + 1, xmax - xmin + 1), dtype=np.uint8)
        pts[:, 0] -= xmin
        pts[:, 1] -= ymin
        cv2.fillPoly(mask, [pts.astype(np.int32)], 1)
        return float(cv2.mean(prob_map[ymin : ymax + 1, xmin : xmax + 1], mask)[0])

    @staticmethod
    def _unclip(box: np.ndarray, ratio: float) -> np.ndarray | None:
        pts = box.astype(np.float32)
        area = float(cv2.contourArea(pts))
        length = float(cv2.arcLength(pts, True))
        if area <= 0.0 or length <= 0.0:
            return None
        distance = area * ratio / length
        offset = pyclipper.PyclipperOffset()
        offset.AddPath(box.astype(np.int32).tolist(), pyclipper.JT_ROUND, pyclipper.ET_CLOSEDPOLYGON)
        expanded = offset.Execute(distance)
        if not expanded:
            return None
        return np.array(expanded[0], dtype=np.float32).reshape(-1, 1, 2)

    @staticmethod
    def _order_points_clockwise(pts: np.ndarray) -> np.ndarray:
        rect = np.zeros((4, 2), dtype=np.float32)
        s = pts.sum(axis=1)
        rect[0] = pts[np.argmin(s)]
        rect[2] = pts[np.argmax(s)]
        diff = np.diff(pts, axis=1)
        rect[1] = pts[np.argmin(diff)]
        rect[3] = pts[np.argmax(diff)]
        return rect

    @staticmethod
    def _crop_quad(bgr: np.ndarray, pts: np.ndarray) -> np.ndarray:
        w1 = float(np.linalg.norm(pts[0] - pts[1]))
        w2 = float(np.linalg.norm(pts[2] - pts[3]))
        h1 = float(np.linalg.norm(pts[0] - pts[3]))
        h2 = float(np.linalg.norm(pts[1] - pts[2]))
        crop_w = max(1, int(round(max(w1, w2))))
        crop_h = max(1, int(round(max(h1, h2))))
        dst = np.array(
            [[0, 0], [crop_w, 0], [crop_w, crop_h], [0, crop_h]],
            dtype=np.float32,
        )
        mat = cv2.getPerspectiveTransform(pts.astype(np.float32), dst)
        crop = cv2.warpPerspective(
            bgr,
            mat,
            (crop_w, crop_h),
            borderMode=cv2.BORDER_REPLICATE,
            flags=cv2.INTER_CUBIC,
        )
        if crop.shape[0] / max(1.0, float(crop.shape[1])) >= 1.5:
            crop = np.rot90(crop)
        return crop
