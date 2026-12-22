"""Review window with low-confidence word highlighting, editing, and engine re-run (Tkinter)."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable

from waler21.core.models import CaptureMode, OCRResult


class ReviewWindow:
    """Allows inspecting low-confidence words, editing text, copying, or re-running OCR."""

    def __init__(
        self,
        master: tk.Misc,
        engine_names: list[str],
        *,
        low_conf_threshold: float = 0.80,
        on_copy: Callable[[str], None],
        on_rerun: Callable[[str, CaptureMode], None],
    ) -> None:
        self._master = master
        self._engine_names = engine_names
        self._low_conf_threshold = low_conf_threshold
        self._on_copy = on_copy
        self._on_rerun = on_rerun

        self._win: tk.Toplevel | None = None
        self._status_var = tk.StringVar(master=master, value="Ready")
        self._engine_var = tk.StringVar(master=master, value=engine_names[0] if engine_names else "ppocr_vi")
        self._mode_var = tk.StringVar(master=master, value=CaptureMode.TEXT.value)
        self._editor: tk.Text | None = None

    def _ensure_window(self) -> tk.Toplevel:
        if self._win is not None and self._win.winfo_exists():
            return self._win

        win = tk.Toplevel(self._master)
        win.title("waler.21 — Review & Edit OCR")
        win.geometry("660x440")
        win.configure(bg="#0f172a", padx=12, pady=10)
        win.protocol("WM_DELETE_WINDOW", win.withdraw)

        lbl = tk.Label(
            win,
            textvariable=self._status_var,
            bg="#0f172a",
            fg="#38bdf8",
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        )
        lbl.pack(fill="x", pady=(0, 8))

        editor = tk.Text(
            win,
            bg="#1e293b",
            fg="#f8fafc",
            insertbackground="#38bdf8",
            selectbackground="#0284c7",
            relief="flat",
            padx=10,
            pady=10,
            font=("Segoe UI", 10),
            wrap="word",
        )
        editor.tag_configure("low_conf", background="#fef08a", foreground="#991b1b")
        editor.pack(fill="both", expand=True)
        self._editor = editor

        bar = tk.Frame(win, bg="#0f172a", pady=8)
        bar.pack(fill="x")

        tk.Label(bar, text="Engine:", bg="#0f172a", fg="#cbd5e1", font=("Segoe UI", 9)).pack(side="left")
        eng_cb = ttk.Combobox(bar, textvariable=self._engine_var, values=self._engine_names, state="readonly", width=14)
        eng_cb.pack(side="left", padx=(6, 10))

        mode_cb = ttk.Combobox(
            bar,
            textvariable=self._mode_var,
            values=[m.value for m in CaptureMode],
            state="readonly",
            width=12,
        )
        mode_cb.pack(side="left", padx=(0, 10))

        tk.Button(
            bar,
            text="Re-run OCR",
            command=self._handle_rerun,
            bg="#1e293b",
            fg="#f8fafc",
            activebackground="#334155",
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side="left")

        tk.Button(
            bar,
            text="Copy Text",
            command=self._handle_copy,
            bg="#0284c7",
            fg="#ffffff",
            activebackground="#0369a1",
            relief="flat",
            padx=14,
            pady=4,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side="right")

        self._win = win
        return win

    def load_result(self, result: OCRResult) -> None:
        self._ensure_window()
        assert self._editor is not None
        self._editor.delete("1.0", "end")
        self._editor.insert("1.0", result.text)
        self._engine_var.set(result.engine)
        self._mode_var.set(result.mode.value)

        low_words = result.low_confidence_words(self._low_conf_threshold)
        self._highlight_words([w.text for w in low_words])
        conf_pct = int(round(result.mean_confidence * 100))
        self._status_var.set(
            f"Engine: {result.engine}  |  Mode: {result.mode.value}  |  "
            f"Confidence: {conf_pct}%  |  Low-confidence words: {len(low_words)}"
        )

    def _highlight_words(self, words: list[str]) -> None:
        if self._editor is None or not words:
            return
        self._editor.tag_remove("low_conf", "1.0", "end")
        for word in set(words):
            w = word.strip()
            if not w:
                continue
            start = "1.0"
            while True:
                pos = self._editor.search(w, start, stopindex="end")
                if not pos:
                    break
                end = f"{pos}+{len(w)}c"
                self._editor.tag_add("low_conf", pos, end)
                start = end

    def show(self) -> None:
        win = self._ensure_window()
        win.deiconify()
        win.lift()
        win.focus_force()

    def _handle_copy(self) -> None:
        if self._editor is not None:
            txt = self._editor.get("1.0", "end-1c")
            self._on_copy(txt)
            self._status_var.set("Copied edited text to clipboard!")

    def _handle_rerun(self) -> None:
        eng = self._engine_var.get()
        mode = CaptureMode(self._mode_var.get())
        self._status_var.set(f"Re-running with {eng}...")
        self._on_rerun(eng, mode)
