"""Searchable capture history viewer (Tkinter)."""

from __future__ import annotations

import tkinter as tk
from typing import Callable

from waler21.core.history import HistoryItem, HistoryStore


class HistoryWindow:
    """Displays searchable recent OCR captures from ./data/history.db."""

    def __init__(
        self,
        master: tk.Misc,
        store: HistoryStore,
        *,
        on_copy: Callable[[str], None],
    ) -> None:
        self._master = master
        self.store = store
        self._on_copy = on_copy
        self._win: tk.Toplevel | None = None
        self._search_var = tk.StringVar(master=master, value="")
        self._listbox: tk.Listbox | None = None
        self._preview: tk.Text | None = None
        self._items: list[HistoryItem] = []

    def _ensure_window(self) -> tk.Toplevel:
        if self._win is not None and self._win.winfo_exists():
            return self._win

        win = tk.Toplevel(self._master)
        win.title("waler.21 — Capture History")
        win.geometry("720x480")
        win.configure(bg="#0f172a", padx=12, pady=10)
        win.protocol("WM_DELETE_WINDOW", win.withdraw)

        top = tk.Frame(win, bg="#0f172a")
        top.pack(fill="x", pady=(0, 8))
        tk.Label(top, text="Search:", bg="#0f172a", fg="#cbd5e1", font=("Segoe UI", 9)).pack(side="left")
        ent = tk.Entry(
            top,
            textvariable=self._search_var,
            bg="#1e293b",
            fg="#f8fafc",
            insertbackground="#38bdf8",
            relief="flat",
            font=("Segoe UI", 10),
        )
        ent.pack(side="left", fill="x", expand=True, padx=(8, 0), ipady=4)
        ent.bind("<KeyRelease>", lambda _e: self.refresh())

        lb = tk.Listbox(
            win,
            bg="#1e293b",
            fg="#e2e8f0",
            selectbackground="#0284c7",
            selectforeground="#ffffff",
            relief="flat",
            font=("Consolas", 9),
            height=11,
        )
        lb.pack(fill="both", expand=True, pady=(0, 8))
        lb.bind("<<ListboxSelect>>", self._on_select)
        self._listbox = lb

        prev = tk.Text(
            win,
            bg="#1e293b",
            fg="#f8fafc",
            relief="flat",
            padx=10,
            pady=8,
            font=("Segoe UI", 10),
            height=7,
            wrap="word",
        )
        prev.pack(fill="both", expand=True, pady=(0, 8))
        self._preview = prev

        btns = tk.Frame(win, bg="#0f172a")
        btns.pack(fill="x")
        tk.Button(
            btns,
            text="Copy Selected",
            command=self._handle_copy,
            bg="#0284c7",
            fg="#ffffff",
            relief="flat",
            padx=12,
            pady=4,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side="left")
        tk.Button(
            btns,
            text="Delete",
            command=self._handle_delete,
            bg="#1e293b",
            fg="#f8fafc",
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side="left", padx=(8, 0))
        tk.Button(
            btns,
            text="Clear All",
            command=self._handle_clear,
            bg="#7f1d1d",
            fg="#fecaca",
            relief="flat",
            padx=10,
            pady=4,
            cursor="hand2",
        ).pack(side="right")

        self._win = win
        return win

    def refresh(self) -> None:
        self._ensure_window()
        assert self._listbox is not None and self._preview is not None
        q = self._search_var.get()
        self._items = self.store.search(q, n=100)
        self._listbox.delete(0, "end")
        for item in self._items:
            snippet = item.text.replace("\n", " ")[:80]
            self._listbox.insert(
                "end",
                f"[{item.created_at}] ({item.engine}/{item.mode}, {item.elapsed_ms:.0f}ms) {snippet}",
            )
        if self._items:
            self._listbox.selection_set(0)
            self._show_row(0)
        else:
            self._preview.delete("1.0", "end")

    def show(self) -> None:
        win = self._ensure_window()
        self.refresh()
        win.deiconify()
        win.lift()
        win.focus_force()

    def _current_row(self) -> int:
        if self._listbox is None:
            return -1
        sel = self._listbox.curselection()
        return int(sel[0]) if sel else -1

    def _show_row(self, row: int) -> None:
        if self._preview is None:
            return
        self._preview.delete("1.0", "end")
        if 0 <= row < len(self._items):
            self._preview.insert("1.0", self._items[row].text)

    def _on_select(self, _event: tk.Event) -> None:
        self._show_row(self._current_row())

    def _handle_copy(self) -> None:
        row = self._current_row()
        if 0 <= row < len(self._items):
            self._on_copy(self._items[row].text)

    def _handle_delete(self) -> None:
        row = self._current_row()
        if 0 <= row < len(self._items):
            self.store.delete(self._items[row].id)
            self.refresh()

    def _handle_clear(self) -> None:
        self.store.clear()
        self.refresh()
