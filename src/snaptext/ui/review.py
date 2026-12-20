"""Review window with low-confidence word highlighting, editing, and engine re-run."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from snaptext.core.models import CaptureMode, OCRResult


class ReviewWindow(QDialog):
    """Allows inspecting low-confidence words, editing text, copying, or re-running OCR."""

    copy_requested = Signal(str)
    rerun_requested = Signal(str, object)  # (engine_name, CaptureMode)

    def __init__(self, engine_names: list[str], low_conf_threshold: float = 0.80) -> None:
        super().__init__()
        self.setWindowTitle("SnapText — Review & Edit OCR")
        self.resize(640, 420)
        self._low_conf_threshold = low_conf_threshold

        layout = QVBoxLayout(self)

        self._status_lbl = QLabel("Ready")
        layout.addWidget(self._status_lbl)

        self._editor = QTextEdit()
        self._editor.setAcceptRichText(False)
        layout.addWidget(self._editor, 1)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("Engine:"))
        self._engine_combo = QComboBox()
        self._engine_combo.addItems(engine_names)
        controls.addWidget(self._engine_combo)

        self._mode_combo = QComboBox()
        for m in CaptureMode:
            self._mode_combo.addItem(m.value, m)
        controls.addWidget(self._mode_combo)

        self._rerun_btn = QPushButton("Re-run OCR")
        self._rerun_btn.clicked.connect(self._on_rerun)
        controls.addWidget(self._rerun_btn)

        controls.addStretch(1)

        self._copy_btn = QPushButton("Copy Text")
        self._copy_btn.clicked.connect(self._on_copy)
        controls.addWidget(self._copy_btn)

        layout.addLayout(controls)

    def load_result(self, result: OCRResult) -> None:
        self._editor.setPlainText(result.text)
        idx = self._engine_combo.findText(result.engine)
        if idx >= 0:
            self._engine_combo.setCurrentIndex(idx)
        m_idx = self._mode_combo.findData(result.mode)
        if m_idx >= 0:
            self._mode_combo.setCurrentIndex(m_idx)

        low_words = result.low_confidence_words(self._low_conf_threshold)
        self._highlight_words([w.text for w in low_words])
        conf_pct = int(round(result.mean_confidence * 100))
        self._status_lbl.setText(
            f"Engine: {result.engine} | Mode: {result.mode.value} | "
            f"Mean confidence: {conf_pct}% | Low-confidence words highlighted: {len(low_words)}"
        )

    def _highlight_words(self, words: list[str]) -> None:
        if not words:
            return
        doc = self._editor.document()
        fmt = QTextCharFormat()
        fmt.setBackground(QColor(254, 240, 138))
        fmt.setForeground(QColor(153, 27, 27))
        for word in set(words):
            if not word.strip():
                continue
            cursor = doc.find(word, 0)
            while not cursor.isNull():
                cursor.mergeCharFormat(fmt)
                cursor = doc.find(word, cursor.selectionEnd())

    def _on_copy(self) -> None:
        self.copy_requested.emit(self._editor.toPlainText())
        self._status_lbl.setText("Copied edited text to clipboard!")

    def _on_rerun(self) -> None:
        eng = self._engine_combo.currentText()
        mode = self._mode_combo.currentData()
        self._status_lbl.setText(f"Re-running with {eng}...")
        self.rerun_requested.emit(eng, mode)
