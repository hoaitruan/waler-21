"""Searchable capture history viewer."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from snaptext.core.history import HistoryItem, HistoryStore


class HistoryWindow(QDialog):
    """Displays searchable recent OCR captures from ./data/history.db."""

    copy_requested = Signal(str)

    def __init__(self, store: HistoryStore) -> None:
        super().__init__()
        self.store = store
        self.setWindowTitle("SnapText — Capture History")
        self.resize(700, 460)

        layout = QVBoxLayout(self)
        search_row = QHBoxLayout()
        search_row.addWidget(QLabel("Search:"))
        self._search = QLineEdit()
        self._search.setPlaceholderText("Filter captured text...")
        self._search.textChanged.connect(self.refresh)
        search_row.addWidget(self._search, 1)
        layout.addLayout(search_row)

        self._list = QListWidget()
        self._list.currentRowChanged.connect(self._on_select)
        layout.addWidget(self._list, 2)

        self._preview = QTextEdit()
        self._preview.setReadOnly(True)
        layout.addWidget(self._preview, 1)

        btns = QHBoxLayout()
        self._copy_btn = QPushButton("Copy Selected")
        self._copy_btn.clicked.connect(self._on_copy)
        self._del_btn = QPushButton("Delete")
        self._del_btn.clicked.connect(self._on_delete)
        self._clear_btn = QPushButton("Clear All")
        self._clear_btn.clicked.connect(self._on_clear)
        btns.addWidget(self._copy_btn)
        btns.addWidget(self._del_btn)
        btns.addStretch(1)
        btns.addWidget(self._clear_btn)
        layout.addLayout(btns)

        self._items: list[HistoryItem] = []

    def refresh(self) -> None:
        q = self._search.text() if hasattr(self, "_search") else ""
        self._items = self.store.search(q, n=100)
        self._list.clear()
        for item in self._items:
            snippet = item.text.replace("\n", " ")[:85]
            label = f"[{item.created_at}] ({item.engine}/{item.mode}, {item.elapsed_ms:.0f}ms) {snippet}"
            self._list.addItem(QListWidgetItem(label))
        if self._items:
            self._list.setCurrentRow(0)
        else:
            self._preview.clear()

    def _on_select(self, row: int) -> None:
        if 0 <= row < len(self._items):
            self._preview.setPlainText(self._items[row].text)
        else:
            self._preview.clear()

    def _on_copy(self) -> None:
        row = self._list.currentRow()
        if 0 <= row < len(self._items):
            self.copy_requested.emit(self._items[row].text)

    def _on_delete(self) -> None:
        row = self._list.currentRow()
        if 0 <= row < len(self._items):
            self.store.delete(self._items[row].id)
            self.refresh()

    def _on_clear(self) -> None:
        self.store.clear()
        self.refresh()
