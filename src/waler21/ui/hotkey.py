"""Global hotkey parsing, Windows PrintScreen Snipping Tool takeover, and POSIX IPC trigger."""

from __future__ import annotations

import ctypes
import socket
import sys
import threading
from ctypes import wintypes
from pathlib import Path
from typing import Callable

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
VK_SNAPSHOT = 0x2C

VK_MAP: dict[str, int] = {
    "PRINTSCREEN": VK_SNAPSHOT,
    "PRTSC": VK_SNAPSHOT,
    "PRTS": VK_SNAPSHOT,
    "PRINT": VK_SNAPSHOT,
    "SNAPSHOT": VK_SNAPSHOT,
    "SPACE": 0x20,
    "TAB": 0x09,
    "ENTER": 0x0D,
    "ESC": 0x1B,
    "PAUSE": 0x13,
    "CAPSLOCK": 0x14,
    "PAGEUP": 0x21,
    "PAGEDOWN": 0x22,
    "END": 0x23,
    "HOME": 0x24,
    "INSERT": 0x2D,
    "INS": 0x2D,
    "DELETE": 0x2E,
    "DEL": 0x2E,
    "APPS": 0x5D,
    "MENU": 0x5D,
    "SCROLLLOCK": 0x91,
    "TILDE": 0xC0,
    "`": 0xC0,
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
        return False, "Win32 RegisterHotKey only applies on Windows (use `waler21 trigger` on Linux/macOS)"
    try:
        mods, vk = parse_hotkey(hotkey_str)
    except ValueError as exc:
        return False, str(exc)
    user32 = ctypes.windll.user32
    test_id = 0x5A21
    ok = bool(user32.RegisterHotKey(None, test_id, mods | MOD_NOREPEAT, vk))
    if ok:
        user32.UnregisterHotKey(None, test_id)
        return True, "available"
    err = ctypes.get_last_error() or ctypes.windll.kernel32.GetLastError()
    if err == 1409 or vk == VK_SNAPSHOT:
        return (
            False,
            f"'{hotkey_str}' is currently claimed by Windows Snipping Tool / Explorer "
            "(waler.21 low-level PrintScreen takeover hook will intercept it automatically).",
        )
    return False, f"RegisterHotKey failed with Win32 error {err}"


def set_windows_printscreen_takeover(enabled: bool) -> tuple[bool, str]:
    """Disable (or restore) Windows 11 Snipping Tool interception of the PrintScreen key."""
    if sys.platform != "win32":
        return False, "Windows registry PrintScreen toggle only applies on Windows"
    try:
        import winreg

        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER,
            r"Control Panel\Keyboard",
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            # 0 = release PrintScreen from Windows Snipping Tool; 1 = restore Windows Snipping Tool
            winreg.SetValueEx(
                key,
                "PrintScreenKeyForSnippingEnabled",
                0,
                winreg.REG_DWORD,
                0 if enabled else 1,
            )

        # Broadcast WM_SETTINGCHANGE so Explorer refreshes keyboard accessibility bindings
        HWND_BROADCAST = 0xFFFF
        WM_SETTINGCHANGE = 0x001A
        SMTO_ABORTIFHUNG = 0x0002
        res = wintypes.DWORD(0)
        ctypes.windll.user32.SendMessageTimeoutW(
            HWND_BROADCAST,
            WM_SETTINGCHANGE,
            0,
            ctypes.c_wchar_p("Control Panel\\Keyboard"),
            SMTO_ABORTIFHUNG,
            250,
            ctypes.byref(res),
        )
        state = "waler.21 now owns PrintScreen" if enabled else "Restored Windows Snipping Tool PrintScreen"
        return True, state
    except OSError as exc:
        return False, f"Could not update PrintScreen registry setting: {exc}"


class LocalIPCTriggerServer:
    """Featherweight localhost UDP trigger server so CLI & Linux/macOS shortcuts wake the daemon."""

    def __init__(self, data_dir: Path, on_command: Callable[[str], None]) -> None:
        self.data_dir = data_dir
        self.port_file = data_dir / "ipc_port"
        self._on_command = on_command
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._running = False

    def start(self) -> int:
        if self._running:
            return int(self.port_file.read_text(encoding="utf-8").strip())
        self.data_dir.mkdir(parents=True, exist_ok=True)
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", 0))
        sock.settimeout(0.5)
        port = int(sock.getsockname()[1])
        self.port_file.write_text(str(port), encoding="utf-8")
        self._sock = sock
        self._running = True
        self._thread = threading.Thread(
            target=self._serve, name="waler21-ipc-trigger", daemon=True
        )
        self._thread.start()
        return port

    def _serve(self) -> None:
        assert self._sock is not None
        while self._running:
            try:
                data, addr = self._sock.recvfrom(256)
            except TimeoutError:
                continue
            except OSError:
                break
            try:
                self._sock.sendto(b"OK", addr)
            except OSError:
                pass
            cmd = data.decode("utf-8", errors="ignore").strip().lower()
            if cmd and cmd != "ping":
                self._on_command(cmd)

    def stop(self) -> None:
        self._running = False
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        self.port_file.unlink(missing_ok=True)


def send_ipc_trigger(data_dir: Path, command: str = "capture") -> bool:
    """Send a sub-millisecond capture trigger and verify live ACK (auto-cleans stale port file)."""
    port_file = data_dir / "ipc_port"
    if not port_file.exists():
        return False
    try:
        port = int(port_file.read_text(encoding="utf-8").strip())
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(0.18)
            sock.sendto(command.encode("utf-8"), ("127.0.0.1", port))
            reply, _ = sock.recvfrom(32)
            if reply == b"OK":
                return True
    except (OSError, ValueError):
        pass
    # Stale ipc_port from a previous reboot/terminated process: clean it up
    port_file.unlink(missing_ok=True)
    return False
