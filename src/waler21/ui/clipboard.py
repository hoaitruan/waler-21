"""Zero-dependency native Win32 & cross-platform clipboard (Unicode NFC text + CF_DIB images)."""

from __future__ import annotations

import ctypes
import io
import shutil
import struct
import subprocess
import sys
import time
from ctypes import wintypes

import numpy as np
from PIL import Image

CF_DIB = 8
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002


def _win32_set_clipboard(fmt: int, payload: bytes) -> bool:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)

    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    kernel32.GlobalFree.restype = ctypes.c_void_p

    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL

    opened = False
    for _ in range(6):
        if user32.OpenClipboard(None):
            opened = True
            break
        time.sleep(0.015)
    if not opened:
        return False

    try:
        user32.EmptyClipboard()
        h_mem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(payload))
        if not h_mem:
            return False
        ptr = kernel32.GlobalLock(h_mem)
        if not ptr:
            kernel32.GlobalFree(h_mem)
            return False
        try:
            ctypes.memmove(ptr, payload, len(payload))
        finally:
            kernel32.GlobalUnlock(h_mem)
        if not user32.SetClipboardData(fmt, h_mem):
            kernel32.GlobalFree(h_mem)
            return False
        return True
    finally:
        user32.CloseClipboard()


def copy_text_to_clipboard(text: str, tk_root=None) -> bool:
    """Copy Unicode text to the system clipboard."""
    if sys.platform == "win32":
        encoded = (text + "\x00").encode("utf-16-le")
        if _win32_set_clipboard(CF_UNICODETEXT, encoded):
            return True

    if sys.platform == "darwin" and shutil.which("pbcopy"):
        subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=False, timeout=3)
        return True

    for cmd in (["wl-copy"], ["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"]):
        if shutil.which(cmd[0]):
            subprocess.run(cmd, input=text.encode("utf-8"), check=False, timeout=3)
            return True

    if tk_root is not None:
        try:
            tk_root.clipboard_clear()
            tk_root.clipboard_append(text)
            tk_root.update_idletasks()
            return True
        except Exception:
            return False
    return False


def build_cf_dib_bytes(image: Image.Image) -> bytes:
    """Encode a PIL image as a Windows CF_DIB (32-bit bottom-up BGRA BITMAPINFOHEADER + pixels)."""
    rgba = np.asarray(image.convert("RGBA"), dtype=np.uint8)
    h, w = rgba.shape[:2]
    if h <= 0 or w <= 0:
        return b""
    bgra_bottom_up = np.ascontiguousarray(np.flipud(rgba)[:, :, [2, 1, 0, 3]])
    pixel_bytes = bgra_bottom_up.tobytes()
    bmi_header = struct.pack(
        "<IiiHHIIiiII",
        40,  # biSize
        w,  # biWidth
        h,  # biHeight (positive = bottom-up DIB)
        1,  # biPlanes
        32,  # biBitCount
        0,  # biCompression = BI_RGB
        len(pixel_bytes),  # biSizeImage
        3780,  # biXPelsPerMeter (~96 DPI)
        3780,  # biYPelsPerMeter
        0,  # biClrUsed
        0,  # biClrImportant
    )
    return bmi_header + pixel_bytes


def copy_image_to_clipboard(image: Image.Image) -> bool:
    """Copy a PIL RGB/RGBA image directly to the OS clipboard as a pasteable bitmap."""
    if sys.platform == "win32":
        dib = build_cf_dib_bytes(image)
        return bool(dib) and _win32_set_clipboard(CF_DIB, dib)

    buf = io.BytesIO()
    image.save(buf, format="PNG")
    png_bytes = buf.getvalue()

    for cmd in (
        ["wl-copy", "--type", "image/png"],
        ["xclip", "-selection", "clipboard", "-t", "image/png", "-i"],
    ):
        if shutil.which(cmd[0]):
            subprocess.run(cmd, input=png_bytes, check=False, timeout=5)
            return True
    return False
