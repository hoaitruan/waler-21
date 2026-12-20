"""Automatic image-adaptive preprocessing for screen-captured OCR."""

from __future__ import annotations

import cv2
import numpy as np
from PIL import Image


def is_dark_mode(rgb: np.ndarray) -> bool:
    """Estimate whether the image has a dark background with light text."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    h, w = gray.shape
    # Sample border pixels (background is overwhelmingly on the border)
    border = np.concatenate(
        [
            gray[0, :],
            gray[h - 1, :],
            gray[:, 0],
            gray[:, w - 1],
        ]
    )
    bg_med = float(np.median(border))
    overall_med = float(np.median(gray))
    return bg_med < 115.0 and overall_med < 125.0


def estimate_skew_angle(gray: np.ndarray) -> float:
    """Estimate small skew angle in degrees (-15..15) using foreground minAreaRect."""
    # Threshold to isolate dark ink on light background
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    coords = np.column_stack(np.where(bw > 0))
    if len(coords) < 200:
        return 0.0
    # Downsample if very large for speed
    if len(coords) > 20000:
        step = len(coords) // 20000
        coords = coords[::step]
    # cv2.minAreaRect expects (x, y)
    pts = coords[:, ::-1].astype(np.float32)
    rect = cv2.minAreaRect(pts)
    angle = float(rect[-1])
    if angle < -45.0:
        angle = -(90.0 + angle)
    elif angle > 45.0:
        angle = 90.0 - angle
    else:
        angle = -angle
    if abs(angle) < 0.7 or abs(angle) > 15.0:
        return 0.0
    return angle


def _rotate_bound(rgb: np.ndarray, angle_deg: float) -> np.ndarray:
    h, w = rgb.shape[:2]
    center = (w / 2.0, h / 2.0)
    mat = cv2.getRotationMatrix2D(center, angle_deg, 1.0)
    cos_v = abs(mat[0, 0])
    sin_v = abs(mat[0, 1])
    new_w = int(round((h * sin_v) + (w * cos_v)))
    new_h = int(round((h * cos_v) + (w * sin_v)))
    mat[0, 2] += (new_w / 2.0) - center[0]
    mat[1, 2] += (new_h / 2.0) - center[1]
    border_val = tuple(int(x) for x in np.median(rgb[0, :, :], axis=0))
    return cv2.warpAffine(
        rgb,
        mat,
        (new_w, new_h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=border_val,
    )


def preprocess_image(
    image: Image.Image,
    *,
    invert_dark: bool = True,
    upscale_small: bool = True,
    enhance_contrast: bool = True,
    denoise: bool = True,
    deskew: bool = True,
    add_border: bool = True,
) -> tuple[Image.Image, list[str]]:
    """Analyze image characteristics and apply only the preprocessing steps needed.

    Returns (processed_pil_rgb, list_of_step_names).
    """
    rgb = np.array(image.convert("RGB"))
    steps: list[str] = []
    h, w = rgb.shape[:2]

    # 1. Dark mode inversion
    if invert_dark and is_dark_mode(rgb):
        rgb = 255 - rgb
        steps.append("invert_dark")

    # 2. Auto-upscale small crops / tiny UI text
    if upscale_small:
        min_dim = min(h, w)
        if min_dim < 48:
            scale = 3.0
        elif min_dim < 110 or (h < 160 and w < 600):
            scale = 2.0
        else:
            scale = 1.0
        if scale > 1.0:
            new_w = int(round(w * scale))
            new_h = int(round(h * scale))
            rgb = cv2.resize(rgb, (new_w, new_h), interpolation=cv2.INTER_CUBIC)
            steps.append(f"upscale_{int(scale)}x")
            h, w = rgb.shape[:2]

    # 3. Low-contrast boost via CLAHE on luminance channel
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    contrast_std = float(np.std(gray))
    if enhance_contrast and contrast_std < 38.0:
        lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
        l_ch, a_ch, b_ch = cv2.split(lab)
        clahe = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8))
        l_ch = clahe.apply(l_ch)
        rgb = cv2.cvtColor(cv2.merge([l_ch, a_ch, b_ch]), cv2.COLOR_LAB2RGB)
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        steps.append("clahe_contrast")

    # 4. Gentle denoise only when background has actual grain/compression noise (Immerkaer sigma)
    if denoise and h >= 20 and w >= 20:
        kernel = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], dtype=np.float32)
        conv = cv2.filter2D(gray.astype(np.float32), -1, kernel)
        noise_sigma = float(np.median(np.abs(conv))) * 1.4826 / 6.0
        if noise_sigma > 3.5:
            rgb = cv2.bilateralFilter(rgb, d=5, sigmaColor=35, sigmaSpace=35)
            gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
            steps.append("bilateral_denoise")

    # 5. Deskew if visibly tilted (only for larger multi-line regions)
    if deskew and h >= 80 and w >= 160:
        angle = estimate_skew_angle(gray)
        if angle != 0.0:
            rgb = _rotate_bound(rgb, angle)
            steps.append(f"deskew_{angle:.1f}deg")

    # 6. Pad a small border so edge characters aren't clipped by detectors
    if add_border:
        pad = 12
        bg = tuple(int(x) for x in np.median(rgb[0, :, :], axis=0))
        rgb = cv2.copyMakeBorder(
            rgb, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=bg
        )
        steps.append("pad_12px")

    return Image.fromarray(rgb, mode="RGB"), steps
