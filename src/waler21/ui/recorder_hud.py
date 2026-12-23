"""Floating live screen-recording control pill & region guide (excluded from recorded video)."""

from __future__ import annotations

import ctypes
import sys
import tkinter as tk
from typing import Callable

from waler21.core.recorder import AudioSource, RecordRegion, ScreenRecorder

AUDIO_LABELS: dict[AudioSource, str] = {
    AudioSource.SYSTEM: "Trong máy (System)",
    AudioSource.MIC: "Mic ngoài (Mic)",
    AudioSource.BOTH: "Trong máy + Mic",
    AudioSource.NONE: "Tắt tiếng (Mute)",
}


def _exclude_window_from_capture(win: tk.Toplevel) -> None:
    """Ask Windows 10 2004+ / 11 DWM to hide this HUD window from screen-recording frames."""
    if sys.platform != "win32":
        return
    try:
        win.update_idletasks()
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        u32.GetParent.argtypes = [ctypes.c_void_p]
        u32.GetParent.restype = ctypes.c_void_p
        u32.SetWindowDisplayAffinity.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        u32.SetWindowDisplayAffinity.restype = ctypes.c_int
        hwnd = u32.GetParent(win.winfo_id()) or win.winfo_id()
        WDA_EXCLUDEFROMCAPTURE = 0x00000011
        u32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)
    except Exception:
        pass


class RecorderHUD:
    """Sleek floating timer pill with Pause/Resume and Stop buttons during active recording."""

    def __init__(
        self,
        master: tk.Misc,
        recorder: ScreenRecorder,
        *,
        on_stop: Callable[[], None],
    ) -> None:
        self._master = master
        self._recorder = recorder
        self._on_stop = on_stop
        self._win: tk.Toplevel | None = None
        self._border_wins: list[tk.Toplevel] = []
        self._time_lbl: tk.Label | None = None
        self._dot_lbl: tk.Label | None = None
        self._pause_btn: tk.Button | None = None
        self._after_id: str | None = None
        self._blink_on = True
        self._drag_dx = 0
        self._drag_dy = 0

    def show(self, region: RecordRegion, audio_source: AudioSource, *, is_fullscreen: bool = False) -> None:
        self.close()

        win = tk.Toplevel(self._master)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg="#ef4444", padx=1, pady=1)

        bar = tk.Frame(win, bg="#0f172a", padx=10, pady=5)
        bar.pack(fill="both", expand=True)

        self._dot_lbl = tk.Label(bar, text="●", bg="#0f172a", fg="#ef4444", font=("Segoe UI", 10, "bold"))
        self._dot_lbl.pack(side="left")

        self._time_lbl = tk.Label(
            bar,
            text="REC 00:00",
            bg="#0f172a",
            fg="#f8fafc",
            font=("Consolas", 10, "bold"),
            padx=6,
        )
        self._time_lbl.pack(side="left")

        aud_lbl = tk.Label(
            bar,
            text=f"[{AUDIO_LABELS.get(audio_source, audio_source.value)}]",
            bg="#0f172a",
            fg="#38bdf8",
            font=("Segoe UI", 8, "bold"),
            padx=4,
        )
        aud_lbl.pack(side="left")

        self._pause_btn = tk.Button(
            bar,
            text="⏸ Pause",
            command=self._handle_pause,
            bg="#1e293b",
            fg="#f8fafc",
            activebackground="#334155",
            activeforeground="#ffffff",
            relief="flat",
            padx=8,
            pady=2,
            font=("Segoe UI", 8),
            cursor="hand2",
        )
        self._pause_btn.pack(side="left", padx=(6, 4))

        stop_btn = tk.Button(
            bar,
            text="■ Stop & Save",
            command=self._on_stop,
            bg="#dc2626",
            fg="#ffffff",
            activebackground="#b91c1c",
            activeforeground="#ffffff",
            relief="flat",
            padx=10,
            pady=2,
            font=("Segoe UI", 8, "bold"),
            cursor="hand2",
        )
        stop_btn.pack(side="left")

        for w in (bar, self._dot_lbl, self._time_lbl, aud_lbl):
            w.bind("<ButtonPress-1>", self._start_drag)
            w.bind("<B1-Motion>", self._on_drag)

        win.update_idletasks()
        pw = max(310, win.winfo_reqwidth())
        ph = max(34, win.winfo_reqheight())
        sw = win.winfo_screenwidth()

        if is_fullscreen:
            px = max(12, sw - pw - 24)
            py = 16
        else:
            px = max(8, min(sw - pw - 8, region.left))
            py = region.top - ph - 8 if region.top >= (ph + 12) else (region.top + region.height + 8)

        win.geometry(f"{pw}x{ph}+{px}+{py}")
        _exclude_window_from_capture(win)
        self._win = win

        if not is_fullscreen:
            self._show_region_frame(region)

        self._tick()

    def _show_region_frame(self, r: RecordRegion) -> None:
        """Draw 4 thin red 2px edge bars outside the recorded area so user sees exact bounds."""
        t = 2
        edges = [
            (r.left - t, r.top - t, r.width + 2 * t, t),      # Top
            (r.left - t, r.top + r.height, r.width + 2 * t, t),  # Bottom
            (r.left - t, r.top, t, r.height),                  # Left
            (r.left + r.width, r.top, t, r.height),            # Right
        ]
        for ex, ey, ew, eh in edges:
            edge = tk.Toplevel(self._master)
            edge.overrideredirect(True)
            edge.attributes("-topmost", True)
            edge.configure(bg="#ef4444")
            edge.geometry(f"{max(2, ew)}x{max(2, eh)}+{ex}+{ey}")
            _exclude_window_from_capture(edge)
            self._border_wins.append(edge)

    def _start_drag(self, event: tk.Event) -> None:
        if self._win is not None:
            self._drag_dx = event.x_root - self._win.winfo_x()
            self._drag_dy = event.y_root - self._win.winfo_y()

    def _on_drag(self, event: tk.Event) -> None:
        if self._win is not None:
            nx = event.x_root - self._drag_dx
            ny = event.y_root - self._drag_dy
            self._win.geometry(f"+{nx}+{ny}")

    def _handle_pause(self) -> None:
        paused = self._recorder.toggle_pause()
        if self._pause_btn is not None:
            self._pause_btn.configure(text="▶ Resume" if paused else "⏸ Pause")

    def _tick(self) -> None:
        if self._win is None or not self._win.winfo_exists() or not self._recorder.is_recording:
            return
        sec = int(self._recorder.elapsed_sec)
        mm, ss = divmod(sec, 60)
        if self._time_lbl is not None:
            prefix = "PAUSED" if self._recorder.is_paused else "REC"
            self._time_lbl.configure(text=f"{prefix} {mm:02d}:{ss:02d}")
        if self._dot_lbl is not None:
            self._blink_on = not self._blink_on
            color = "#f59e0b" if self._recorder.is_paused else ("#ef4444" if self._blink_on else "#450a0a")
            self._dot_lbl.configure(fg=color)
        self._after_id = self._win.after(500, self._tick)

    def close(self) -> None:
        if self._win is not None:
            if self._after_id is not None:
                try:
                    self._win.after_cancel(self._after_id)
                except tk.TclError:
                    pass
                self._after_id = None
            try:
                self._win.destroy()
            except tk.TclError:
                pass
            self._win = None
        for bw in self._border_wins:
            try:
                bw.destroy()
            except tk.TclError:
                pass
        self._border_wins.clear()
