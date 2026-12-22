"""Floating always-on-top Pin-to-Screen window (Snipaste-style reference pin)."""

from __future__ import annotations

import tkinter as tk
from typing import Callable

from PIL import Image, ImageTk


class PinWindow(tk.Toplevel):
    """Borderless floating pinned screenshot with drag, wheel-zoom, opacity, copy, OCR, and save."""

    def __init__(
        self,
        master: tk.Misc,
        image: Image.Image,
        *,
        x: int = 120,
        y: int = 120,
        on_copy_image: Callable[[Image.Image], None],
        on_ocr_image: Callable[[Image.Image], None],
        on_save_image: Callable[[Image.Image], None],
    ) -> None:
        super().__init__(master)
        self._orig = image.convert("RGB")
        self._zoom = 1.0
        self._opacity = 1.0
        self._drag_dx = 0
        self._drag_dy = 0
        self._on_copy_image = on_copy_image
        self._on_ocr_image = on_ocr_image
        self._on_save_image = on_save_image
        self._photo: ImageTk.PhotoImage | None = None

        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg="#38bdf8", padx=2, pady=2)

        self._lbl = tk.Label(self, bd=0, highlightthickness=0, bg="#0f172a", cursor="fleur")
        self._lbl.pack()

        self._menu = tk.Menu(
            self,
            tearoff=0,
            bg="#0f172a",
            fg="#f8fafc",
            activebackground="#0284c7",
            activeforeground="#ffffff",
        )
        self._menu.add_command(label="Copy Image (Ctrl+C)", command=lambda: self._on_copy_image(self._orig))
        self._menu.add_command(label="OCR Copy Text (T)", command=lambda: self._on_ocr_image(self._orig))
        self._menu.add_command(label="Save PNG (Ctrl+S)", command=lambda: self._on_save_image(self._orig))
        self._menu.add_separator()
        self._menu.add_command(label="Reset Zoom 100% (1)", command=self._reset_zoom)
        self._menu.add_command(label="Close Pin (Esc / Double-Click)", command=self.close_pin)

        self._lbl.bind("<ButtonPress-1>", self._start_drag)
        self._lbl.bind("<B1-Motion>", self._on_drag)
        self._lbl.bind("<Double-Button-1>", lambda _e: self.close_pin())
        self._lbl.bind("<ButtonRelease-3>", self._show_menu)
        self.bind("<MouseWheel>", self._on_wheel)
        self.bind("<Escape>", lambda _e: self.close_pin())
        self.bind("<Control-c>", lambda _e: self._on_copy_image(self._orig))
        self.bind("<Control-s>", lambda _e: self._on_save_image(self._orig))
        self.bind("t", lambda _e: self._on_ocr_image(self._orig))
        self.bind("1", lambda _e: self._reset_zoom())

        self._render()
        self.geometry(f"+{max(0, int(x))}+{max(0, int(y))}")
        self.focus_force()

    def _render(self) -> None:
        w = max(24, int(round(self._orig.width * self._zoom)))
        h = max(24, int(round(self._orig.height * self._zoom)))
        img = (
            self._orig
            if (w == self._orig.width and h == self._orig.height)
            else self._orig.resize((w, h), Image.Resampling.BICUBIC)
        )
        self._photo = ImageTk.PhotoImage(img)
        self._lbl.configure(image=self._photo)

    def _start_drag(self, event: tk.Event) -> None:
        self.focus_set()
        self._drag_dx = event.x_root - self.winfo_x()
        self._drag_dy = event.y_root - self.winfo_y()

    def _on_drag(self, event: tk.Event) -> None:
        nx = event.x_root - self._drag_dx
        ny = event.y_root - self._drag_dy
        self.geometry(f"+{nx}+{ny}")

    def _on_wheel(self, event: tk.Event) -> None:
        ctrl_held = bool(int(getattr(event, "state", 0)) & 0x0004)
        step = 1 if event.delta > 0 else -1
        if ctrl_held:
            self._opacity = max(0.30, min(1.0, self._opacity + step * 0.08))
            try:
                self.attributes("-alpha", self._opacity)
            except tk.TclError:
                pass
        else:
            self._zoom = max(0.25, min(3.0, self._zoom * (1.12 if step > 0 else 0.89)))
            self._render()

    def _reset_zoom(self) -> None:
        self._zoom = 1.0
        self._opacity = 1.0
        try:
            self.attributes("-alpha", 1.0)
        except tk.TclError:
            pass
        self._render()

    def _show_menu(self, event: tk.Event) -> None:
        self._menu.tk_popup(event.x_root, event.y_root)

    def close_pin(self) -> None:
        self._photo = None
        self.destroy()
