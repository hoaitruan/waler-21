"""Non-intrusive dark-slate preview toast shown after text or screenshot actions."""

from __future__ import annotations

import tkinter as tk
from typing import Callable

from waler21.core.models import OCRResult


class PreviewToast:
    """Floating bottom-right toast with action feedback and an optional Review/Edit button."""

    def __init__(self, master: tk.Misc, on_review: Callable[[], None]) -> None:
        self._master = master
        self._on_review = on_review
        self._win: tk.Toplevel | None = None
        self._meta_lbl: tk.Label | None = None
        self._body_lbl: tk.Label | None = None
        self._review_btn: tk.Button | None = None
        self._after_id: str | None = None

    def _ensure_window(self) -> tk.Toplevel:
        if self._win is not None and self._win.winfo_exists():
            return self._win

        win = tk.Toplevel(self._master)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg="#334155", padx=1, pady=1)

        inner = tk.Frame(win, bg="#0f172a", padx=12, pady=10)
        inner.pack(fill="both", expand=True)

        top = tk.Frame(inner, bg="#0f172a")
        top.pack(fill="x")

        self._meta_lbl = tk.Label(
            top,
            text="waler.21",
            bg="#0f172a",
            fg="#38bdf8",
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        )
        self._meta_lbl.pack(side="left", fill="x", expand=True)

        self._review_btn = tk.Button(
            top,
            text="Review / Edit",
            command=self._handle_review,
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
        self._review_btn.pack(side="right", padx=(8, 0))

        self._body_lbl = tk.Label(
            inner,
            text="",
            bg="#0f172a",
            fg="#e2e8f0",
            font=("Segoe UI", 9),
            justify="left",
            anchor="w",
            wraplength=350,
        )
        self._body_lbl.pack(fill="x", pady=(6, 0))
        inner.bind("<Button-1>", lambda _e: self.hide())
        self._body_lbl.bind("<Button-1>", lambda _e: self.hide())

        self._win = win
        return win

    def _handle_review(self) -> None:
        self.hide()
        self._on_review()

    def _present(self, duration_ms: int, *, show_review_btn: bool) -> None:
        win = self._ensure_window()
        assert self._review_btn is not None
        if show_review_btn:
            self._review_btn.pack(side="right", padx=(8, 0))
        else:
            self._review_btn.pack_forget()

        win.update_idletasks()
        w = max(340, win.winfo_reqwidth())
        h = max(64, win.winfo_reqheight())
        sw = win.winfo_screenwidth()
        sh = win.winfo_screenheight()
        win.geometry(f"{w}x{h}+{max(10, sw - w - 22)}+{max(10, sh - h - 56)}")
        win.deiconify()
        win.lift()

        if self._after_id is not None:
            try:
                win.after_cancel(self._after_id)
            except tk.TclError:
                pass
        self._after_id = win.after(max(1000, duration_ms), self.hide)

    def show_result(self, result: OCRResult, duration_ms: int = 3500) -> None:
        self._ensure_window()
        assert self._meta_lbl is not None and self._body_lbl is not None
        conf_pct = int(round(result.mean_confidence * 100))
        self._meta_lbl.configure(
            text=f"waler.21 Copied [{result.engine} | {result.mode.value}] · {result.elapsed_ms:.0f} ms ({conf_pct}%)"
        )
        preview = result.text.strip()
        if len(preview) > 180:
            preview = preview[:177] + "..."
        self._body_lbl.configure(text=preview or "(No text detected)")
        self._present(duration_ms, show_review_btn=True)

    def show_message(self, title: str, message: str, duration_ms: int = 3000) -> None:
        self._ensure_window()
        assert self._meta_lbl is not None and self._body_lbl is not None
        self._meta_lbl.configure(text=title)
        self._body_lbl.configure(text=message)
        self._present(duration_ms, show_review_btn=False)

    def hide(self) -> None:
        if self._win is not None and self._win.winfo_exists():
            if self._after_id is not None:
                try:
                    self._win.after_cancel(self._after_id)
                except tk.TclError:
                    pass
                self._after_id = None
            self._win.withdraw()
