"""Pure 64-bit-safe Win32 System Tray Icon, Native Menu, Global Hotkeys & PrintScreen Hook."""

from __future__ import annotations

import ctypes
import struct
import sys
import threading
import time
from ctypes import wintypes
from typing import Callable

from waler21.core.models import CaptureMode
from waler21.core.recorder import AudioSource
from waler21.ui.hotkey import (
    MOD_NOREPEAT,
    VK_SNAPSHOT,
    WM_HOTKEY,
    parse_hotkey,
)

WM_DESTROY = 0x0002
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205
WM_APP = 0x8000
WM_TRAYICON = WM_APP + 1
WM_RELOAD_HOTKEYS = WM_APP + 2

NIM_ADD = 0x00000000
NIM_DELETE = 0x00000002
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004

MF_STRING = 0x0000
MF_SEPARATOR = 0x0800
MF_CHECKED = 0x0008
MF_POPUP = 0x0010
TPM_RIGHTBUTTON = 0x0002
TPM_RETURNCMD = 0x0100
TPM_NONOTIFY = 0x0080

WH_KEYBOARD_LL = 13
HC_ACTION = 0

ID_CAPTURE_TOOLBAR = 1001
ID_CAPTURE_IMAGE = 1002
ID_CAPTURE_PIN = 1003
ID_CAPTURE_OCR = 1004
ID_OPEN_FOLDER = 1005
ID_REVIEW = 1006
ID_HISTORY = 1007
ID_SETTINGS = 1008
ID_QUIT = 1009
ID_REC_REGION = 1010
ID_REC_FULLSCREEN = 1011
ID_REC_STOP = 1012
ID_OPEN_REC_FOLDER = 1013
ID_MODE_BASE = 1100
ID_AUDIO_BASE = 1200

MODE_ORDER: list[tuple[CaptureMode, str]] = [
    (CaptureMode.TEXT, "Text (Preserve Paragraphs)"),
    (CaptureMode.JOIN, "Join Wrapped Lines"),
    (CaptureMode.TABLE_MD, "Table -> Markdown"),
    (CaptureMode.TABLE_TSV, "Table -> TSV"),
    (CaptureMode.CODE, "Code (Keep Indentation)"),
    (CaptureMode.MATH, "Math -> LaTeX"),
    (CaptureMode.BARCODE, "QR / Barcode"),
]

AUDIO_ORDER: list[tuple[AudioSource, str]] = [
    (AudioSource.SYSTEM, "Chỉ Audio Trong Máy (System Loopback)"),
    (AudioSource.MIC, "Chỉ Audio Bên Ngoài (Microphone)"),
    (AudioSource.BOTH, "Cả Hai (System + Microphone)"),
    (AudioSource.NONE, "Không Thu Âm (Mute)"),
]

LRESULT = ctypes.c_ssize_t
WPARAM = ctypes.c_size_t
LPARAM = ctypes.c_ssize_t
HANDLE_P = ctypes.c_void_p

WNDPROC = ctypes.WINFUNCTYPE(LRESULT, HANDLE_P, wintypes.UINT, WPARAM, LPARAM)
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, WPARAM, LPARAM)


class _WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", HANDLE_P),
        ("hIcon", HANDLE_P),
        ("hCursor", HANDLE_P),
        ("hbrBackground", HANDLE_P),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", HANDLE_P),
    ]


class _NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("hWnd", HANDLE_P),
        ("uID", wintypes.UINT),
        ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT),
        ("hIcon", HANDLE_P),
        ("szTip", wintypes.WCHAR * 128),
    ]


class _ICONINFO(ctypes.Structure):
    _fields_ = [
        ("fIcon", wintypes.BOOL),
        ("xHotspot", wintypes.DWORD),
        ("yHotspot", wintypes.DWORD),
        ("hbmMask", HANDLE_P),
        ("hbmColor", HANDLE_P),
    ]


class _KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


def _configure_win32_signatures() -> tuple:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)

    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = HANDLE_P

    gdi32.CreateDIBSection.argtypes = [
        HANDLE_P,
        ctypes.c_char_p,
        wintypes.UINT,
        ctypes.POINTER(ctypes.c_void_p),
        HANDLE_P,
        wintypes.DWORD,
    ]
    gdi32.CreateDIBSection.restype = HANDLE_P
    gdi32.CreateBitmap.argtypes = [ctypes.c_int, ctypes.c_int, wintypes.UINT, wintypes.UINT, ctypes.c_void_p]
    gdi32.CreateBitmap.restype = HANDLE_P
    gdi32.DeleteObject.argtypes = [HANDLE_P]
    gdi32.DeleteObject.restype = wintypes.BOOL

    user32.CreateIconIndirect.argtypes = [ctypes.POINTER(_ICONINFO)]
    user32.CreateIconIndirect.restype = HANDLE_P
    user32.DestroyIcon.argtypes = [HANDLE_P]
    user32.DestroyIcon.restype = wintypes.BOOL

    user32.RegisterClassExW.argtypes = [ctypes.POINTER(_WNDCLASSEXW)]
    user32.RegisterClassExW.restype = wintypes.ATOM
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        HANDLE_P,
        HANDLE_P,
        HANDLE_P,
        ctypes.c_void_p,
    ]
    user32.CreateWindowExW.restype = HANDLE_P
    user32.DefWindowProcW.argtypes = [HANDLE_P, wintypes.UINT, WPARAM, LPARAM]
    user32.DefWindowProcW.restype = LRESULT
    user32.PostMessageW.argtypes = [HANDLE_P, wintypes.UINT, WPARAM, LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    user32.PostQuitMessage.argtypes = [ctypes.c_int]
    user32.PostQuitMessage.restype = None

    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), HANDLE_P, wintypes.UINT, wintypes.UINT]
    user32.GetMessageW.restype = wintypes.BOOL
    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.TranslateMessage.restype = wintypes.BOOL
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.restype = LRESULT

    user32.RegisterHotKey.argtypes = [HANDLE_P, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.RegisterHotKey.restype = wintypes.BOOL
    user32.UnregisterHotKey.argtypes = [HANDLE_P, ctypes.c_int]
    user32.UnregisterHotKey.restype = wintypes.BOOL

    user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, HANDLE_P, wintypes.DWORD]
    user32.SetWindowsHookExW.restype = HANDLE_P
    user32.CallNextHookEx.argtypes = [HANDLE_P, ctypes.c_int, WPARAM, LPARAM]
    user32.CallNextHookEx.restype = LRESULT
    user32.UnhookWindowsHookEx.argtypes = [HANDLE_P]
    user32.UnhookWindowsHookEx.restype = wintypes.BOOL
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = wintypes.SHORT

    user32.CreatePopupMenu.argtypes = []
    user32.CreatePopupMenu.restype = HANDLE_P
    user32.AppendMenuW.argtypes = [HANDLE_P, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
    user32.AppendMenuW.restype = wintypes.BOOL
    user32.TrackPopupMenu.argtypes = [
        HANDLE_P,
        wintypes.UINT,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        HANDLE_P,
        ctypes.c_void_p,
    ]
    user32.TrackPopupMenu.restype = wintypes.UINT
    user32.DestroyMenu.argtypes = [HANDLE_P]
    user32.DestroyMenu.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [HANDLE_P]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.GetCursorPos.restype = wintypes.BOOL

    shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(_NOTIFYICONDATAW)]
    shell32.Shell_NotifyIconW.restype = wintypes.BOOL

    return kernel32, user32, gdi32, shell32


def _create_w21_hicon(user32, gdi32) -> HANDLE_P:
    """Render a crisp 32x32 cyan rounded badge icon in memory (64-bit handle safe)."""
    size = 32
    bmi = struct.pack("<IiiHHIIiiII", 40, size, -size, 1, 32, 0, size * size * 4, 0, 0, 0, 0)
    bits = ctypes.c_void_p()
    hbm_color = gdi32.CreateDIBSection(None, bmi, 0, ctypes.byref(bits), None, 0)
    hbm_mask = gdi32.CreateBitmap(size, size, 1, 1, None)

    buf = (ctypes.c_uint8 * (size * size * 4))()
    w_rows = [
        "##.......##",
        "##.......##",
        "##.......##",
        "##...#...##",
        "##..###..##",
        ".##.###.##.",
        ".##.##..##.",
        ".####.####.",
        "..###.###..",
        "..##...##..",
        "..#.....#..",
    ]
    for y in range(size):
        for x in range(size):
            idx = (y * size + x) * 4
            in_box = 2 <= x < 30 and 2 <= y < 30
            if in_box:
                for cx, cy in ((8, 8), (23, 8), (8, 23), (23, 23)):
                    if (x < 8 or x > 23) and (y < 8 or y > 23):
                        if (x - cx) ** 2 + (y - cy) ** 2 > 36:
                            in_box = False
            if not in_box:
                continue
            buf[idx + 0] = 233 if y < 16 else 205  # B
            buf[idx + 1] = 165 if y < 16 else 132  # G
            buf[idx + 2] = 14 if y < 16 else 2     # R
            buf[idx + 3] = 255                     # A

    ox, oy = 6, 10
    for ry, row in enumerate(w_rows):
        for rx, ch in enumerate(row):
            if ch == "#":
                for sx in range(2):
                    px, py = ox + rx * 2 - sx, oy + ry
                    if 0 <= px < size and 0 <= py < size:
                        idx = (py * size + px) * 4
                        buf[idx : idx + 4] = (255, 255, 255, 255)

    if bits.value:
        ctypes.memmove(bits.value, buf, len(buf))

    ii = _ICONINFO(True, 0, 0, hbm_mask, hbm_color)
    hicon = user32.CreateIconIndirect(ctypes.byref(ii))
    if hbm_color:
        gdi32.DeleteObject(hbm_color)
    if hbm_mask:
        gdi32.DeleteObject(hbm_mask)
    return hicon


class Win32TrayBridge:
    """Dedicated Win32 thread managing tray icon, context menu, hotkeys, and PrintScreen hook."""

    def __init__(
        self,
        *,
        on_action: Callable[[str], None],
        on_mode_selected: Callable[[CaptureMode], None],
        on_audio_selected: Callable[[AudioSource], None] | None = None,
        active_mode: CaptureMode = CaptureMode.TEXT,
        active_audio: AudioSource = AudioSource.SYSTEM,
    ) -> None:
        self._on_action = on_action
        self._on_mode_selected = on_mode_selected
        self._on_audio_selected = on_audio_selected
        self.active_mode = active_mode
        self.active_audio = active_audio
        self.is_recording = False

        self._hwnd: int | None = None
        self._hicon: int | None = None
        self._hook_handle: int | None = None
        self._last_snapshot_ts = 0.0
        self._registered_hk_ids: dict[int, str] = {}
        self._hotkey_spec: tuple[str, str, str, str, str, bool] = (
            "PrintScreen",
            "Shift+PrintScreen",
            "Ctrl+PrintScreen",
            "Ctrl+Shift+R",
            "Ctrl+Shift+T",
            True,
        )
        self.active_hotkey_label: str = "PrintScreen"
        self.hotkey_warning: str | None = None

        self._ready = threading.Event()
        self._thread: threading.Thread | None = None
        self._wndproc_ref: WNDPROC | None = None
        self._hookproc_ref: HOOKPROC | None = None
        self._apis: tuple | None = None

    def start(
        self,
        *,
        hotkey: str,
        image_hotkey: str,
        pin_hotkey: str,
        record_hotkey: str = "Ctrl+Shift+R",
        fallback_hotkey: str,
        takeover_printscreen: bool,
    ) -> tuple[str, str | None]:
        if sys.platform != "win32":
            return "", "Win32 tray requires Windows"
        self._hotkey_spec = (hotkey, image_hotkey, pin_hotkey, record_hotkey, fallback_hotkey, takeover_printscreen)
        self._ready.clear()
        self._thread = threading.Thread(target=self._win32_loop, name="waler21-win32-tray", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=4.0)
        return self.active_hotkey_label, self.hotkey_warning

    def update_hotkeys(
        self,
        *,
        hotkey: str,
        image_hotkey: str,
        pin_hotkey: str,
        record_hotkey: str = "Ctrl+Shift+R",
        fallback_hotkey: str,
        takeover_printscreen: bool,
    ) -> tuple[str, str | None]:
        self._hotkey_spec = (hotkey, image_hotkey, pin_hotkey, record_hotkey, fallback_hotkey, takeover_printscreen)
        if sys.platform == "win32" and self._hwnd and self._apis:
            user32 = self._apis[1]
            self._ready.clear()
            user32.PostMessageW(self._hwnd, WM_RELOAD_HOTKEYS, 0, 0)
            self._ready.wait(timeout=2.0)
        return self.active_hotkey_label, self.hotkey_warning

    def set_mode(self, mode: CaptureMode) -> None:
        self.active_mode = mode

    def stop(self) -> None:
        if sys.platform == "win32" and self._hwnd and self._apis:
            user32 = self._apis[1]
            user32.PostMessageW(self._hwnd, WM_DESTROY, 0, 0)
            if self._thread is not None:
                self._thread.join(timeout=2.0)

    def _win32_loop(self) -> None:
        kernel32, user32, gdi32, shell32 = _configure_win32_signatures()
        self._apis = (kernel32, user32, gdi32, shell32)

        hinst = kernel32.GetModuleHandleW(None)
        cls_name = f"Waler21TrayWnd_{threading.get_ident()}"

        def wndproc(hwnd, msg, wparam, lparam) -> int:
            if msg == WM_HOTKEY:
                action = self._registered_hk_ids.get(int(wparam))
                if action:
                    self._last_snapshot_ts = time.monotonic()
                    self._on_action(action)
                return 0
            if msg == WM_TRAYICON:
                ev = int(lparam) & 0xFFFF
                if ev == WM_LBUTTONUP:
                    self._on_action("capture")
                elif ev == WM_RBUTTONUP:
                    self._show_popup_menu(user32, hwnd)
                return 0
            if msg == WM_RELOAD_HOTKEYS:
                self._apply_hotkeys(user32, hinst, hwnd)
                self._ready.set()
                return 0
            if msg == WM_DESTROY:
                self._teardown_hotkeys(user32, hwnd)
                nid = _NOTIFYICONDATAW(
                    cbSize=ctypes.sizeof(_NOTIFYICONDATAW),
                    hWnd=hwnd,
                    uID=1,
                )
                shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
                if self._hicon:
                    user32.DestroyIcon(self._hicon)
                    self._hicon = None
                user32.PostQuitMessage(0)
                return 0
            return int(user32.DefWindowProcW(hwnd, msg, wparam, lparam))

        self._wndproc_ref = WNDPROC(wndproc)
        wc = _WNDCLASSEXW(
            cbSize=ctypes.sizeof(_WNDCLASSEXW),
            style=0,
            lpfnWndProc=self._wndproc_ref,
            cbClsExtra=0,
            cbWndExtra=0,
            hInstance=hinst,
            hIcon=None,
            hCursor=None,
            hbrBackground=None,
            lpszMenuName=None,
            lpszClassName=cls_name,
            hIconSm=None,
        )
        user32.RegisterClassExW(ctypes.byref(wc))

        hwnd = user32.CreateWindowExW(0, cls_name, "waler.21", 0, 0, 0, 0, 0, None, None, hinst, None)
        self._hwnd = hwnd

        self._hicon = _create_w21_hicon(user32, gdi32)
        nid = _NOTIFYICONDATAW(
            cbSize=ctypes.sizeof(_NOTIFYICONDATAW),
            hWnd=hwnd,
            uID=1,
            uFlags=NIF_MESSAGE | NIF_ICON | NIF_TIP,
            uCallbackMessage=WM_TRAYICON,
            hIcon=self._hicon,
            szTip="waler.21 — Screen Capture, Recorder & Vietnamese OCR (PrintScreen)",
        )
        shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))

        self._apply_hotkeys(user32, hinst, hwnd)
        self._ready.set()

        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    def _apply_hotkeys(self, user32, hinst, hwnd) -> None:
        self._teardown_hotkeys(user32, hwnd)

        primary, img_hk, pin_hk, rec_hk, fallback, takeover = self._hotkey_spec
        self.hotkey_warning = None
        self.active_hotkey_label = ""
        uses_printscreen = False

        bindings = [
            (1, primary, "capture"),
            (2, img_hk, "capture_image"),
            (3, pin_hk, "capture_pin"),
            (4, fallback, "capture"),
            (5, rec_hk, "record_toggle"),
        ]
        for hid, hk_str, action in bindings:
            if not hk_str:
                continue
            try:
                mods, vk = parse_hotkey(hk_str)
            except ValueError as exc:
                if hid == 1:
                    self.hotkey_warning = str(exc)
                continue
            if vk == VK_SNAPSHOT:
                uses_printscreen = True
            ok = bool(user32.RegisterHotKey(hwnd, hid, mods | MOD_NOREPEAT, vk))
            if ok:
                self._registered_hk_ids[hid] = action
                if not self.active_hotkey_label:
                    self.active_hotkey_label = hk_str
            elif hid == 1 and not takeover:
                self.hotkey_warning = f"Could not bind '{hk_str}'; using '{fallback}'."

        # Always attach low-level VK_SNAPSHOT hook when takeover is enabled:
        # handles BOTH SnippingTool/OneDrive conflicts AND laptop drivers that only emit WM_KEYUP for PrtSc!
        if takeover and uses_printscreen:
            self._install_snapshot_ll_hook(user32, hinst)
            if self._hook_handle and not self.active_hotkey_label:
                self.active_hotkey_label = primary

    def _install_snapshot_ll_hook(self, user32, hinst) -> None:
        """Intercept physical PrtSc (both KEYDOWN and KEYUP-only drivers) reliably."""

        def ll_keyboard_proc(n_code: int, wparam: int, lparam: int) -> int:
            if n_code == HC_ACTION and wparam in (WM_KEYDOWN, WM_SYSKEYDOWN, WM_KEYUP, WM_SYSKEYUP):
                kb = ctypes.cast(lparam, ctypes.POINTER(_KBDLLHOOKSTRUCT)).contents
                if kb.vkCode == VK_SNAPSHOT:
                    is_down = wparam in (WM_KEYDOWN, WM_SYSKEYDOWN)
                    now = time.monotonic()
                    alt = bool(user32.GetAsyncKeyState(0x12) & 0x8000)
                    if not alt:
                        # Debounce 250ms so KEYDOWN + KEYUP (or RegisterHotKey + Hook) never double-fires
                        if is_down or (now - self._last_snapshot_ts) > 0.28:
                            self._last_snapshot_ts = now
                            shift = bool(user32.GetAsyncKeyState(0x10) & 0x8000)
                            ctrl = bool(user32.GetAsyncKeyState(0x11) & 0x8000)
                            if ctrl and not shift:
                                self._on_action("capture_pin")
                            elif shift and not ctrl:
                                self._on_action("capture_image")
                            else:
                                self._on_action("capture")
                        return 1  # Swallow key so Windows Snipping Tool never steals PrtSc
            return int(user32.CallNextHookEx(self._hook_handle, n_code, wparam, lparam))

        self._hookproc_ref = HOOKPROC(ll_keyboard_proc)
        self._hook_handle = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._hookproc_ref, hinst, 0)

    def _teardown_hotkeys(self, user32, hwnd) -> None:
        for hid in list(self._registered_hk_ids):
            user32.UnregisterHotKey(hwnd, hid)
        self._registered_hk_ids.clear()
        if self._hook_handle:
            user32.UnhookWindowsHookEx(self._hook_handle)
            self._hook_handle = None
            self._hookproc_ref = None

    def _show_popup_menu(self, user32, hwnd) -> None:
        hmenu = user32.CreatePopupMenu()
        mode_menu = user32.CreatePopupMenu()
        audio_menu = user32.CreatePopupMenu()

        for idx, (mode, label) in enumerate(MODE_ORDER):
            flags = MF_STRING | (MF_CHECKED if mode == self.active_mode else 0)
            user32.AppendMenuW(mode_menu, flags, ID_MODE_BASE + idx, label)

        for idx, (aud, label) in enumerate(AUDIO_ORDER):
            flags = MF_STRING | (MF_CHECKED if aud == self.active_audio else 0)
            user32.AppendMenuW(audio_menu, flags, ID_AUDIO_BASE + idx, label)

        if self.is_recording:
            user32.AppendMenuW(hmenu, MF_STRING, ID_REC_STOP, "■ Stop Recording & Save MP4\tCtrl+Shift+R")
            user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)

        user32.AppendMenuW(hmenu, MF_STRING, ID_CAPTURE_TOOLBAR, "Capture Screen (Toolbar + OCR)\tPrintScreen")
        user32.AppendMenuW(hmenu, MF_STRING, ID_CAPTURE_IMAGE, "Quick Screenshot -> Clipboard\tShift+PrintScreen")
        user32.AppendMenuW(hmenu, MF_STRING, ID_CAPTURE_PIN, "Pin Region to Screen\tCtrl+PrintScreen")
        user32.AppendMenuW(hmenu, MF_STRING, ID_CAPTURE_OCR, "Quick OCR -> Clipboard")
        user32.AppendMenuW(hmenu, MF_POPUP, mode_menu, "OCR Mode")
        user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(hmenu, MF_STRING, ID_REC_REGION, "● Record Region -> MP4")
        user32.AppendMenuW(hmenu, MF_STRING, ID_REC_FULLSCREEN, "● Record Full Screen -> MP4\tCtrl+Shift+R")
        user32.AppendMenuW(hmenu, MF_POPUP, audio_menu, "Recording Audio Source")
        user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(hmenu, MF_STRING, ID_OPEN_FOLDER, "Open Saved Captures Folder")
        user32.AppendMenuW(hmenu, MF_STRING, ID_OPEN_REC_FOLDER, "Open Saved Recordings Folder")
        user32.AppendMenuW(hmenu, MF_STRING, ID_REVIEW, "Review Last OCR...")
        user32.AppendMenuW(hmenu, MF_STRING, ID_HISTORY, "Capture History...")
        user32.AppendMenuW(hmenu, MF_STRING, ID_SETTINGS, "Settings...")
        user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
        user32.AppendMenuW(hmenu, MF_STRING, ID_QUIT, "Quit waler.21")

        pt = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(pt))
        user32.SetForegroundWindow(hwnd)
        cmd = int(
            user32.TrackPopupMenu(
                hmenu,
                TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY,
                pt.x,
                pt.y,
                0,
                hwnd,
                None,
            )
        )
        user32.DestroyMenu(hmenu)

        if cmd == ID_CAPTURE_TOOLBAR:
            self._on_action("capture_toolbar")
        elif cmd == ID_CAPTURE_IMAGE:
            self._on_action("capture_image")
        elif cmd == ID_CAPTURE_PIN:
            self._on_action("capture_pin")
        elif cmd == ID_CAPTURE_OCR:
            self._on_action("capture_ocr")
        elif cmd == ID_OPEN_FOLDER:
            self._on_action("open_folder")
        elif cmd == ID_OPEN_REC_FOLDER:
            self._on_action("open_recordings_folder")
        elif cmd == ID_REC_REGION:
            self._on_action("record_region")
        elif cmd == ID_REC_FULLSCREEN:
            self._on_action("record_fullscreen")
        elif cmd == ID_REC_STOP:
            self._on_action("record_stop")
        elif cmd == ID_REVIEW:
            self._on_action("review")
        elif cmd == ID_HISTORY:
            self._on_action("history")
        elif cmd == ID_SETTINGS:
            self._on_action("settings")
        elif cmd == ID_QUIT:
            self._on_action("quit")
        elif ID_MODE_BASE <= cmd < ID_MODE_BASE + len(MODE_ORDER):
            chosen_mode = MODE_ORDER[cmd - ID_MODE_BASE][0]
            self.active_mode = chosen_mode
            self._on_mode_selected(chosen_mode)
        elif ID_AUDIO_BASE <= cmd < ID_AUDIO_BASE + len(AUDIO_ORDER):
            chosen_aud = AUDIO_ORDER[cmd - ID_AUDIO_BASE][0]
            self.active_audio = chosen_aud
            if self._on_audio_selected is not None:
                self._on_audio_selected(chosen_aud)
