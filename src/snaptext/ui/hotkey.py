"""Global hotkey registration using native Win32 RegisterHotKey via ctypes."""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from typing import Callable

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312

VK_MAP: dict[str, int] = {
    "PRINTSCREEN": 0x2C,
    "PRTSC": 0x2C,
    "PRTS": 0x2C,
    "PRINT": 0x2C,
    "SNAPSHOT": 0x2C,
    "SPACE": 0x20,
    "TAB": 0x09,
    "ENTER": 0x0D,
    "ESC": 0x1B,
    "F1": 0x70,
    "F2": 0x71,
    "F3": 0x72,
    "F4": 0x73,
    "F5": 0x74,
    "F6": 0x75,
    "F7": 0x76,
    "F8": 0x77,
    "F9": 0x78,
    "F10": 0x79,
    "F11": 0x7A,
    "F12": 0x7B,
}


def parse_hotkey(hotkey_str: str) -> tuple[int, int]:
    """Parse a hotkey string like 'PrintScreen' or 'Ctrl+Shift+T' into (modifiers, vk)."""
    parts = [p.strip().upper() for p in hotkey_str.split("+") if p.strip()]
    if not parts:
        raise ValueError("Empty hotkey string")
    mods = 0
    vk: int | None = None
    for part in parts:
        if part in ("CTRL", "CONTROL"):
            mods |= MOD_CONTROL
        elif part == "SHIFT":
            mods |= MOD_SHIFT
        elif part == "ALT":
            mods |= MOD_ALT
        elif part in ("WIN", "META", "SUPER", "CMD"):
            mods |= MOD_WIN
        elif part in VK_MAP:
            vk = VK_MAP[part]
        elif len(part) == 1 and ("A" <= part <= "Z" or "0" <= part <= "9"):
            vk = ord(part)
        else:
            raise ValueError(f"Unsupported key token in hotkey: '{part}'")
    if vk is None:
        raise ValueError(f"No main key specified in hotkey: '{hotkey_str}'")
    return mods, vk


def check_hotkey_available(hotkey_str: str) -> tuple[bool, str]:
    """Test whether RegisterHotKey succeeds for the given hotkey on Windows."""
    if sys.platform != "win32":
        return False, "Global Win32 RegisterHotKey only supported on Windows"
    try:
        mods, vk = parse_hotkey(hotkey_str)
    except ValueError as exc:
        return False, str(exc)
    user32 = ctypes.windll.user32
    test_id = 0x5A11
    ok = bool(user32.RegisterHotKey(None, test_id, mods | MOD_NOREPEAT, vk))
    if ok:
        user32.UnregisterHotKey(None, test_id)
        return True, "available"
    err = ctypes.get_last_error() or ctypes.windll.kernel32.GetLastError()
    if err == 1409 or hotkey_str.upper() in ("PRINTSCREEN", "PRTS", "PRTSC"):
        return (
            False,
            f"'{hotkey_str}' is already registered by another app (e.g. Windows Snipping Tool). "
            "Disable Settings -> Accessibility -> Keyboard -> 'Use the Print screen key to open screen capture' or use Ctrl+Shift+T.",
        )
    return False, f"RegisterHotKey failed with Win32 error {err}"


class _MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", wintypes.POINT),
    ]


class _WinHotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, callback: Callable[[int], None]) -> None:
        super().__init__()
        self._callback = callback

    def nativeEventFilter(self, eventType, message):  # noqa: N802, N803
        if eventType in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            msg = ctypes.cast(int(message), ctypes.POINTER(_MSG)).contents
            if msg.message == WM_HOTKEY:
                self._callback(int(msg.wParam))
                return True, 0
        return False, 0


class GlobalHotkeyManager(QObject):
    """Manages global Win32 hotkeys inside the Qt event loop."""

    triggered = Signal()

    def __init__(self, app, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._app = app
        self._registered_ids: list[int] = []
        self._filter = _WinHotkeyFilter(self._on_hotkey_id)
        self._app.installNativeEventFilter(self._filter)

    def _on_hotkey_id(self, hotkey_id: int) -> None:
        if hotkey_id in self._registered_ids:
            self.triggered.emit()

    def register(self, primary: str, fallback: str = "Ctrl+Shift+T") -> tuple[str, str | None]:
        """Register primary hotkey (and fallback if primary is taken). Returns (active_hotkey, warning)."""
        self.unregister_all()
        if sys.platform != "win32":
            return "", "Global hotkey requires Windows"

        user32 = ctypes.windll.user32
        warning: str | None = None
        active = ""

        for idx, hk in enumerate((primary, fallback), start=1):
            if not hk:
                continue
            try:
                mods, vk = parse_hotkey(hk)
            except ValueError as exc:
                warning = str(exc)
                continue
            ok = bool(user32.RegisterHotKey(None, idx, mods | MOD_NOREPEAT, vk))
            if ok:
                self._registered_ids.append(idx)
                if not active:
                    active = hk
                if idx == 1:
                    # Also register fallback quietly if distinct so both work
                    continue
            else:
                if idx == 1:
                    warning = (
                        f"Could not register '{hk}' (often claimed by Windows Snipping Tool). "
                        f"Using fallback '{fallback}'."
                    )

        return active, warning

    def unregister_all(self) -> None:
        if sys.platform == "win32":
            user32 = ctypes.windll.user32
            for hid in self._registered_ids:
                user32.UnregisterHotKey(None, hid)
        self._registered_ids.clear()
