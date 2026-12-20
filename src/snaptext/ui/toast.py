"""Non-intrusive preview toast shown after text is copied to clipboard."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from snaptext.core.models import OCRResult


class PreviewToast(QWidget):
    """Floating bottom-right toast with OCR preview and a Review/Edit button."""

    review_requested = Signal()

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setStyleSheet(
            """
            QWidget { background: #0f172a; color: #f8fafc; border: 1px solid #334155; border-radius: 8px; }
            QLabel#meta { color: #38bdf8; font-size: 11px; font-weight: bold; }
            QLabel#body { color: #e2e8f0; font-size: 12px; }
            QPushButton { background: #1e293b; color: #f8fafc; border: 1px solid #475569; border-radius: 4px; padding: 4px 10px; }
            QPushButton:hover { background: #334155; }
            """
        )
        self.setFixedWidth(380)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(6)

        top = QHBoxLayout()
        self._meta_lbl = QLabel("Copied")
        self._meta_lbl.setObjectName("meta")
        self._review_btn = QPushButton("Review / Edit")
        self._review_btn.clicked.connect(self._on_review)
        top.addWidget(self._meta_lbl, 1)
        top.addWidget(self._review_btn)
        layout.addLayout(top)

        self._body_lbl = QLabel("")
        self._body_lbl.setObjectName("body")
        self._body_lbl.setWordWrap(True)
        layout.addWidget(self._body_lbl)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def _on_review(self) -> None:
        self._timer.stop()
        self.hide()
        self.review_requested.emit()

    def show_result(self, result: OCRResult, duration_ms: int = 3500) -> None:
        conf_pct = int(round(result.mean_confidence * 100))
        self._meta_lbl.setText(
            f"Copied [{result.engine} | {result.mode.value}] - {result.elapsed_ms:.0f} ms ({conf_pct}% conf)"
        )
        preview = result.text.strip()
        if len(preview) > 180:
            preview = preview[:177] + "..."
        self._body_lbl.setText(preview or "(No text detected)")
        self.adjustSize()

        scr = QGuiApplication.primaryScreen()
        if scr is not None:
            avail = scr.availableGeometry()
            self.move(avail.right() - self.width() - 18, avail.bottom() - self.height() - 18)
        self.show()
        self.raise_()
        self._timer.start(max(1000, duration_ms))

    def show_message(self, title: str, message: str, duration_ms: int = 3500) -> None:
        self._meta_lbl.setText(title)
        self._body_lbl.setText(message)
        self.adjustSize()
        scr = QGuiApplication.primaryScreen()
        if scr is not None:
            avail = scr.availableGeometry()
            self.move(avail.right() - self.width() - 18, avail.bottom() - self.height() - 18)
        self.show()
        self.raise_()
        self._timer.start(max(1000, duration_ms))
