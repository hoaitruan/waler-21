"""Multi-monitor HiDPI frozen-screen capture, markup tools, and floating action toolbar."""

from __future__ import annotations

import ctypes
import sys
import tkinter as tk
from dataclasses import dataclass
from typing import Callable

import mss
import numpy as np
from PIL import Image, ImageDraw, ImageTk

from waler21.core.models import CaptureMode
from waler21.core.recorder import AudioSource, RecordRegion
from waler21.ui.recorder_hud import AUDIO_LABELS


@dataclass(frozen=True)
class PhysicalBounds:
    left: int
    top: int
    width: int
    height: int


@dataclass
class _MarkupItem:
    kind: str  # "rect" | "highlight"
    x1: int
    y1: int
    x2: int
    y2: int


def map_logical_rect_to_physical(
    logical_rect: tuple[int, int, int, int],
    virtual_origin: tuple[int, int],
    dpr: float,
    image_size: tuple[int, int],
) -> tuple[int, int, int, int]:
    """Map a logical selection rect (x, y, w, h) to physical pixel crop (x1, y1, x2, y2)."""
    lx, ly, lw, lh = logical_rect
    ox, oy = virtual_origin
    img_w, img_h = image_size
    x1 = int(round((lx - ox) * dpr))
    y1 = int(round((ly - oy) * dpr))
    x2 = int(round((lx + lw - ox) * dpr))
    y2 = int(round((ly + lh - oy) * dpr))
    x1 = max(0, min(img_w, x1))
    y1 = max(0, min(img_h, y1))
    x2 = max(0, min(img_w, x2))
    y2 = max(0, min(img_h, y2))
    return x1, y1, x2, y2


def capture_virtual_desktop() -> tuple[Image.Image, PhysicalBounds]:
    """Capture all monitors as a single frozen physical-pixel PIL RGB image."""
    with mss.mss() as sct:
        mon = sct.monitors[0]
        raw = sct.grab(mon)
        img = Image.frombytes("RGB", raw.size, raw.rgb)
        bounds = PhysicalBounds(
            left=int(mon["left"]),
            top=int(mon["top"]),
            width=int(mon["width"]),
            height=int(mon["height"]),
        )
        return img, bounds


class SelectionOverlay:
    """Zero-Qt multi-monitor frozen overlay replacing Windows Snipping Tool + OCR."""

    def __init__(
        self,
        master: tk.Misc,
        *,
        on_ocr: Callable[[Image.Image, CaptureMode], None],
        on_copy_image: Callable[[Image.Image], None],
        on_save_image: Callable[[Image.Image], None],
        on_pin_image: Callable[[Image.Image, int, int], None],
        on_record_region: Callable[[RecordRegion, AudioSource], None] | None = None,
        on_record_fullscreen: Callable[[AudioSource], None] | None = None,
        default_mode: CaptureMode = CaptureMode.TEXT,
        default_audio: AudioSource = AudioSource.SYSTEM,
    ) -> None:
        self._master = master
        self._on_ocr = on_ocr
        self._on_copy_image = on_copy_image
        self._on_save_image = on_save_image
        self._on_pin_image = on_pin_image
        self._on_record_region = on_record_region
        self._on_record_fullscreen = on_record_fullscreen
        self._default_mode = default_mode
        self._audio_source = default_audio

        self._win: tk.Toplevel | None = None
        self._canvas: tk.Canvas | None = None
        self._top_bar: tk.Frame | None = None
        self._audio_btns: list[tk.Button] = []
        self._toolbar: tk.Frame | None = None
        self._toolbar_win_id: int | None = None

        self._frozen_pil: Image.Image | None = None
        self._bounds: PhysicalBounds | None = None
        self._dim_photo: ImageTk.PhotoImage | None = None
        self._crop_photo: ImageTk.PhotoImage | None = None

        self._action_behavior: str = "toolbar"  # toolbar | instant_ocr | instant_image | instant_pin
        self._sel: tuple[int, int, int, int] | None = None
        self._drag_origin: tuple[int, int] | None = None
        self._dragging_selection = False

        self._markup_tool: str = "none"  # none | rect | highlight
        self._markups: list[_MarkupItem] = []
        self._markup_start: tuple[int, int] | None = None
        self._tool_buttons: dict[str, tk.Button] = {}

    def is_visible(self) -> bool:
        return self._win is not None and self._win.winfo_exists()

    def start_capture(
        self,
        *,
        default_mode: CaptureMode | None = None,
        default_audio: AudioSource | None = None,
        action_behavior: str = "toolbar",
    ) -> None:
        if self.is_visible():
            return
        if default_mode is not None:
            self._default_mode = default_mode
        if default_audio is not None:
            self._audio_source = default_audio
        self._action_behavior = action_behavior
        self._audio_btns.clear()
        self._sel = None
        self._drag_origin = None
        self._dragging_selection = False
        self._markup_tool = "none"
        self._markups.clear()
        self._markup_start = None

        img, bounds = capture_virtual_desktop()
        self._frozen_pil = img
        self._bounds = bounds

        # Fast vectorized dim background (45% brightness)
        arr = np.asarray(img, dtype=np.uint8)
        dim_arr = (arr.astype(np.uint16) * 115 >> 8).astype(np.uint8)
        dim_img = Image.fromarray(dim_arr, mode="RGB")

        win = tk.Toplevel(self._master)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg="#000000", cursor="crosshair")
        win.geometry(f"{bounds.width}x{bounds.height}+{bounds.left}+{bounds.top}")

        if sys.platform == "win32":
            win.update_idletasks()
            try:
                u32 = ctypes.WinDLL("user32", use_last_error=True)
                u32.GetParent.argtypes = [ctypes.c_void_p]
                u32.GetParent.restype = ctypes.c_void_p
                u32.SetWindowPos.argtypes = [
                    ctypes.c_void_p,
                    ctypes.c_void_p,
                    ctypes.c_int,
                    ctypes.c_int,
                    ctypes.c_int,
                    ctypes.c_int,
                    ctypes.c_uint,
                ]
                u32.SetWindowPos.restype = ctypes.c_int
                hwnd = u32.GetParent(win.winfo_id()) or win.winfo_id()
                HWND_TOPMOST = ctypes.c_void_p(-1)
                SWP_SHOWWINDOW = 0x0040
                u32.SetWindowPos(
                    hwnd,
                    HWND_TOPMOST,
                    bounds.left,
                    bounds.top,
                    bounds.width,
                    bounds.height,
                    SWP_SHOWWINDOW,
                )
            except Exception:
                pass

        canvas = tk.Canvas(
            win,
            width=bounds.width,
            height=bounds.height,
            highlightthickness=0,
            bd=0,
            bg="#000000",
            cursor="crosshair",
        )
        canvas.pack(fill="both", expand=True)

        self._dim_photo = ImageTk.PhotoImage(dim_img)
        canvas.create_image(0, 0, anchor="nw", image=self._dim_photo, tags="bg")
        self._draw_hud_hint(canvas)

        canvas.bind("<ButtonPress-1>", self._on_mouse_down)
        canvas.bind("<B1-Motion>", self._on_mouse_move)
        canvas.bind("<ButtonRelease-1>", self._on_mouse_up)
        canvas.bind("<ButtonPress-3>", self._on_right_click)

        win.bind("<Escape>", lambda _e: self.cancel())
        win.bind("<Return>", lambda _e: self._commit_ocr())
        win.bind("t", lambda _e: self._commit_ocr())
        win.bind("T", lambda _e: self._commit_ocr(mode_override=CaptureMode.JOIN))
        win.bind("c", lambda _e: self._commit_copy_image())
        win.bind("C", lambda _e: self._commit_copy_image())
        win.bind("<Control-c>", lambda _e: self._commit_copy_image())
        win.bind("p", lambda _e: self._commit_pin())
        win.bind("P", lambda _e: self._commit_pin())
        win.bind("<Control-p>", lambda _e: self._commit_pin())
        win.bind("s", lambda _e: self._commit_save())
        win.bind("S", lambda _e: self._commit_save())
        win.bind("<Control-s>", lambda _e: self._commit_save())
        win.bind("v", lambda _e: self._commit_record_region())
        win.bind("V", lambda _e: self._commit_record_region())
        win.bind("f", lambda _e: self._commit_record_fullscreen())
        win.bind("F", lambda _e: self._commit_record_fullscreen())
        win.bind("a", lambda _e: self._cycle_audio_source())
        win.bind("A", lambda _e: self._cycle_audio_source())
        win.bind("r", lambda _e: self._toggle_tool("rect"))
        win.bind("h", lambda _e: self._toggle_tool("highlight"))
        win.bind("z", lambda _e: self._undo_markup())
        win.bind("<Control-z>", lambda _e: self._undo_markup())

        self._win = win
        self._canvas = canvas
        win.lift()
        win.focus_force()

    def _draw_hud_hint(self, canvas: tk.Canvas) -> None:
        canvas.delete("hint")
        if self._top_bar is not None:
            self._top_bar.destroy()
            self._top_bar = None

        bar = tk.Frame(
            canvas,
            bg="#0f172a",
            highlightbackground="#38bdf8",
            highlightthickness=1,
            padx=10,
            pady=5,
        )
        lbl = tk.Label(
            bar,
            text=f"waler.21 [{self._default_mode.value}] — Drag to select region  |  Enter: OCR · C: Copy Image · P: Pin · V: Record Region",
            bg="#0f172a",
            fg="#f8fafc",
            font=("Segoe UI", 9, "bold"),
        )
        lbl.pack(side="left", padx=(0, 10))

        aud_btn = tk.Button(
            bar,
            text=f"🔊 Audio: {AUDIO_LABELS[self._audio_source]} (A)",
            command=self._cycle_audio_source,
            bg="#1e293b",
            fg="#38bdf8",
            activebackground="#334155",
            activeforeground="#38bdf8",
            relief="flat",
            padx=8,
            pady=2,
            font=("Segoe UI", 8, "bold"),
            cursor="hand2",
        )
        aud_btn.pack(side="left", padx=3)
        self._audio_btns.append(aud_btn)

        tk.Button(
            bar,
            text="● Record Full Screen (F)",
            command=self._commit_record_fullscreen,
            bg="#dc2626",
            fg="#ffffff",
            activebackground="#b91c1c",
            activeforeground="#ffffff",
            relief="flat",
            padx=9,
            pady=2,
            font=("Segoe UI", 8, "bold"),
            cursor="hand2",
        ).pack(side="left", padx=3)

        self._top_bar = bar
        canvas.create_window(20, 18, anchor="nw", window=bar, tags="hint")

    def _cycle_audio_source(self) -> None:
        order = [AudioSource.SYSTEM, AudioSource.MIC, AudioSource.BOTH, AudioSource.NONE]
        nxt = order[(order.index(self._audio_source) + 1) % len(order)]
        self._audio_source = nxt
        for btn in list(self._audio_btns):
            if btn.winfo_exists():
                btn.configure(text=f"🔊 Audio: {AUDIO_LABELS[self._audio_source]} (A)")

    def _mode_from_tk_state(self, state: int) -> CaptureMode:
        # Tk event state bitmask on Windows/X11: Shift=0x0001, Control=0x0004, Alt=0x20000 or 0x0008
        if state & 0x0004:
            return CaptureMode.TABLE_MD
        if state & (0x20000 | 0x0008):
            return CaptureMode.CODE
        if state & 0x0001:
            return CaptureMode.JOIN
        return self._default_mode

    def _inside_sel(self, x: int, y: int) -> bool:
        if self._sel is None:
            return False
        x1, y1, x2, y2 = self._sel
        return x1 <= x <= x2 and y1 <= y <= y2

    def _on_mouse_down(self, event: tk.Event) -> None:
        if self._markup_tool != "none" and self._sel is not None and self._inside_sel(event.x, event.y):
            self._markup_start = (event.x, event.y)
            return

        # Starting a new selection rectangle
        self._hide_toolbar()
        self._markups.clear()
        self._markup_tool = "none"
        self._drag_origin = (event.x, event.y)
        self._sel = (event.x, event.y, event.x, event.y)
        self._dragging_selection = True
        self._redraw_selection(state=int(getattr(event, "state", 0)))

    def _on_mouse_move(self, event: tk.Event) -> None:
        if self._markup_start is not None and self._sel is not None:
            sx1, sy1, sx2, sy2 = self._sel
            cx = max(sx1, min(sx2, event.x))
            cy = max(sy1, min(sy2, event.y))
            mx, my = self._markup_start
            preview = _MarkupItem(
                self._markup_tool,
                min(mx, cx),
                min(my, cy),
                max(mx, cx),
                max(my, cy),
            )
            self._redraw_selection(preview_markup=preview)
            return

        if not self._dragging_selection or self._drag_origin is None or self._bounds is None:
            return
        ox, oy = self._drag_origin
        cx = max(0, min(self._bounds.width, event.x))
        cy = max(0, min(self._bounds.height, event.y))
        self._sel = (min(ox, cx), min(oy, cy), max(ox, cx), max(oy, cy))
        self._redraw_selection(state=int(getattr(event, "state", 0)))

    def _on_mouse_up(self, event: tk.Event) -> None:
        if self._markup_start is not None and self._sel is not None:
            sx1, sy1, sx2, sy2 = self._sel
            cx = max(sx1, min(sx2, event.x))
            cy = max(sy1, min(sy2, event.y))
            mx, my = self._markup_start
            self._markup_start = None
            if abs(cx - mx) >= 4 and abs(cy - my) >= 4:
                self._markups.append(
                    _MarkupItem(self._markup_tool, min(mx, cx), min(my, cy), max(mx, cx), max(my, cy))
                )
            self._redraw_selection()
            return

        if not self._dragging_selection:
            return
        self._dragging_selection = False
        if self._sel is None:
            self.cancel()
            return
        x1, y1, x2, y2 = self._sel
        if (x2 - x1) < 6 or (y2 - y1) < 6:
            self.cancel()
            return

        state = int(getattr(event, "state", 0))
        mode = self._mode_from_tk_state(state)
        if self._action_behavior == "instant_ocr":
            self._commit_ocr(mode_override=mode)
        elif self._action_behavior == "instant_image":
            self._commit_copy_image()
        elif self._action_behavior == "instant_pin":
            self._commit_pin()
        elif self._action_behavior == "instant_record":
            self._commit_record_region()
        else:
            self._redraw_selection(state=state)
            self._show_toolbar()

    def _on_right_click(self, _event: tk.Event) -> None:
        if self._sel is not None and not self._dragging_selection:
            # Reset selection so user can re-drag; second right-click exits
            self._sel = None
            self._markups.clear()
            self._hide_toolbar()
            if self._canvas is not None:
                self._canvas.delete("sel")
            return
        self.cancel()

    def _compose_cropped_image(self) -> Image.Image | None:
        if self._frozen_pil is None or self._sel is None:
            return None
        x1, y1, x2, y2 = self._sel
        if x2 - x1 < 4 or y2 - y1 < 4:
            return None
        crop = self._frozen_pil.crop((x1, y1, x2, y2)).convert("RGBA")
        if self._markups:
            overlay = Image.new("RGBA", crop.size, (0, 0, 0, 0))
            draw = ImageDraw.Draw(overlay)
            for item in self._markups:
                rx1, ry1 = item.x1 - x1, item.y1 - y1
                rx2, ry2 = item.x2 - x1, item.y2 - y1
                if item.kind == "highlight":
                    draw.rectangle([rx1, ry1, rx2, ry2], fill=(250, 204, 21, 95))
                else:
                    draw.rectangle([rx1, ry1, rx2, ry2], outline=(239, 68, 68, 255), width=3)
            crop = Image.alpha_composite(crop, overlay)
        return crop.convert("RGB")

    def _redraw_selection(
        self,
        *,
        state: int = 0,
        preview_markup: _MarkupItem | None = None,
    ) -> None:
        if self._canvas is None or self._frozen_pil is None or self._sel is None:
            return
        canvas = self._canvas
        canvas.delete("sel")
        x1, y1, x2, y2 = self._sel
        if x2 - x1 < 2 or y2 - y1 < 2:
            return

        composed = self._compose_cropped_image()
        if composed is None:
            return
        if preview_markup is not None:
            rgba = composed.convert("RGBA")
            ov = Image.new("RGBA", rgba.size, (0, 0, 0, 0))
            d = ImageDraw.Draw(ov)
            rx1, ry1 = preview_markup.x1 - x1, preview_markup.y1 - y1
            rx2, ry2 = preview_markup.x2 - x1, preview_markup.y2 - y1
            if preview_markup.kind == "highlight":
                d.rectangle([rx1, ry1, rx2, ry2], fill=(250, 204, 21, 95))
            else:
                d.rectangle([rx1, ry1, rx2, ry2], outline=(239, 68, 68, 255), width=3)
            composed = Image.alpha_composite(rgba, ov).convert("RGB")

        self._crop_photo = ImageTk.PhotoImage(composed)
        canvas.create_image(x1, y1, anchor="nw", image=self._crop_photo, tags="sel")
        canvas.create_rectangle(x1, y1, x2, y2, outline="#38bdf8", width=2, tags="sel")

        mode = self._mode_from_tk_state(state)
        badge = f"{x2 - x1}×{y2 - y1}  [{mode.value}]"
        by = y1 - 24 if y1 >= 30 else y1 + 6
        bw = len(badge) * 7 + 18
        canvas.create_rectangle(x1, by, x1 + bw, by + 20, fill="#0f172a", outline="#334155", tags="sel")
        canvas.create_text(
            x1 + 8, by + 10, anchor="w", text=badge, fill="#38bdf8", font=("Segoe UI", 8, "bold"), tags="sel"
        )

    def _show_toolbar(self) -> None:
        if self._canvas is None or self._win is None or self._sel is None or self._bounds is None:
            return
        self._hide_toolbar()
        x1, y1, x2, y2 = self._sel

        bar = tk.Frame(self._canvas, bg="#0f172a", highlightbackground="#38bdf8", highlightthickness=1, padx=4, pady=3)
        self._tool_buttons.clear()

        def mk_btn(label: str, cmd: Callable[[], None], *, accent: bool = False, key: str = "") -> tk.Button:
            bg = "#0284c7" if accent else "#1e293b"
            b = tk.Button(
                bar,
                text=label,
                command=cmd,
                bg=bg,
                fg="#f8fafc",
                activebackground="#0369a1" if accent else "#334155",
                activeforeground="#ffffff",
                relief="flat",
                bd=0,
                padx=8,
                pady=3,
                font=("Segoe UI", 8, "bold" if accent else "normal"),
                cursor="hand2",
            )
            b.pack(side="left", padx=2)
            if key:
                self._tool_buttons[key] = b
            return b

        mk_btn("OCR Text (Enter)", self._commit_ocr, accent=True)
        mk_btn("Copy Image (C)", self._commit_copy_image)
        mk_btn("Pin (P)", self._commit_pin)
        mk_btn("Save PNG (S)", self._commit_save)

        rec_b = tk.Button(
            bar,
            text="● Rec Region (V)",
            command=self._commit_record_region,
            bg="#dc2626",
            fg="#ffffff",
            activebackground="#b91c1c",
            activeforeground="#ffffff",
            relief="flat",
            bd=0,
            padx=8,
            pady=3,
            font=("Segoe UI", 8, "bold"),
            cursor="hand2",
        )
        rec_b.pack(side="left", padx=2)

        aud_b = tk.Button(
            bar,
            text=f"🔊 Audio: {AUDIO_LABELS[self._audio_source]} (A)",
            command=self._cycle_audio_source,
            bg="#1e293b",
            fg="#38bdf8",
            activebackground="#334155",
            activeforeground="#38bdf8",
            relief="flat",
            bd=0,
            padx=7,
            pady=3,
            font=("Segoe UI", 8, "bold"),
            cursor="hand2",
        )
        aud_b.pack(side="left", padx=2)
        self._audio_btns.append(aud_b)

        mk_btn("Box (R)", lambda: self._toggle_tool("rect"), key="rect")
        mk_btn("Highlight (H)", lambda: self._toggle_tool("highlight"), key="highlight")
        mk_btn("Undo (Z)", self._undo_markup)
        mk_btn("✕", self.cancel)

        bar.update_idletasks()
        bw = max(460, bar.winfo_reqwidth())
        bh = max(32, bar.winfo_reqheight())
        tx = max(8, min(self._bounds.width - bw - 8, x2 - bw))
        ty = y2 + 8 if (y2 + bh + 16) <= self._bounds.height else max(8, y1 - bh - 8)
        self._toolbar = bar
        self._toolbar_win_id = self._canvas.create_window(tx, ty, anchor="nw", window=bar, tags="toolbar")

    def _hide_toolbar(self) -> None:
        if self._canvas is not None and self._toolbar_win_id is not None:
            self._canvas.delete("toolbar")
            self._toolbar_win_id = None
        if self._toolbar is not None:
            self._toolbar.destroy()
            self._toolbar = None
        self._tool_buttons.clear()

    def _toggle_tool(self, tool: str) -> None:
        self._markup_tool = "none" if self._markup_tool == tool else tool
        for k, btn in self._tool_buttons.items():
            btn.configure(bg="#0ea5e9" if k == self._markup_tool else "#1e293b")

    def _undo_markup(self) -> None:
        if self._markups:
            self._markups.pop()
            self._redraw_selection()

    def _finish_and_close(self) -> tuple[Image.Image | None, tuple[int, int]]:
        crop = self._compose_cropped_image()
        screen_xy = (100, 100)
        if self._sel is not None and self._bounds is not None:
            screen_xy = (self._bounds.left + self._sel[0], self._bounds.top + self._sel[1])
        self._close_window()
        return crop, screen_xy

    def _commit_ocr(self, mode_override: CaptureMode | None = None) -> None:
        crop, _ = self._finish_and_close()
        if crop is not None:
            self._on_ocr(crop, mode_override or self._default_mode)

    def _commit_copy_image(self) -> None:
        crop, _ = self._finish_and_close()
        if crop is not None:
            self._on_copy_image(crop)

    def _commit_save(self) -> None:
        crop, _ = self._finish_and_close()
        if crop is not None:
            self._on_save_image(crop)

    def _commit_pin(self) -> None:
        crop, (sx, sy) = self._finish_and_close()
        if crop is not None:
            self._on_pin_image(crop, sx, sy)

    def _commit_record_region(self) -> None:
        if self._sel is None or self._bounds is None or self._on_record_region is None:
            return
        x1, y1, x2, y2 = self._sel
        reg = RecordRegion(
            left=self._bounds.left + x1,
            top=self._bounds.top + y1,
            width=max(64, x2 - x1),
            height=max(64, y2 - y1),
        ).aligned_even()
        aud = self._audio_source
        self._close_window()
        self._on_record_region(reg, aud)

    def _commit_record_fullscreen(self) -> None:
        if self._on_record_fullscreen is None:
            return
        aud = self._audio_source
        self._close_window()
        self._on_record_fullscreen(aud)

    def cancel(self) -> None:
        self._close_window()

    def _close_window(self) -> None:
        self._hide_toolbar()
        if self._top_bar is not None:
            try:
                self._top_bar.destroy()
            except tk.TclError:
                pass
            self._top_bar = None
        self._audio_btns.clear()
        if self._win is not None:
            try:
                self._win.destroy()
            except tk.TclError:
                pass
            self._win = None
        self._canvas = None
        # Free all full-desktop buffers immediately (saves 50-115 MB idle RAM)
        self._frozen_pil = None
        self._dim_photo = None
        self._crop_photo = None
        self._bounds = None
        self._sel = None
        self._markups.clear()
