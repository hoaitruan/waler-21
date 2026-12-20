"""System tray icon and menu for SnapText."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QAction, QActionGroup, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from snaptext.core.models import CaptureMode


def _make_tray_icon() -> QIcon:
    pix = QPixmap(64, 64)
    pix.fill(QColor(0, 0, 0, 0))
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(14, 165, 233))
    p.setPen(QColor(2, 132, 199))
    p.drawRoundedRect(4, 4, 56, 56, 12, 12)
    p.setPen(QColor(255, 255, 255))
    font = p.font()
    font.setBold(True)
    font.setPointSize(24)
    p.setFont(font)
    p.drawText(pix.rect(), 0x0084, "ST")  # AlignCenter
    p.end()
    return QIcon(pix)


class SnapTextTray(QSystemTrayIcon):
    """Tray icon with quick capture, mode switcher, recent history, settings, and quit."""

    capture_requested = Signal()
    mode_changed = Signal(object)  # CaptureMode
    history_requested = Signal()
    review_requested = Signal()
    settings_requested = Signal()
    quit_requested = Signal()

    def __init__(self, active_mode: CaptureMode = CaptureMode.TEXT) -> None:
        super().__init__(_make_tray_icon())
        self.setToolTip("SnapText — Offline Vietnamese & English OCR")

        menu = QMenu()
        cap_act = QAction("Capture Region", menu)
        cap_act.triggered.connect(self.capture_requested.emit)
        menu.addAction(cap_act)

        mode_menu = menu.addMenu("Capture Mode")
        mode_group = QActionGroup(mode_menu)
        mode_group.setExclusive(True)
        self._mode_actions: dict[CaptureMode, QAction] = {}
        labels = {
            CaptureMode.TEXT: "Text (Preserve Paragraphs)",
            CaptureMode.JOIN: "Join Lines",
            CaptureMode.TABLE_MD: "Table -> Markdown",
            CaptureMode.TABLE_TSV: "Table -> TSV",
            CaptureMode.CODE: "Code (Keep Indentation)",
            CaptureMode.MATH: "Math -> LaTeX",
            CaptureMode.BARCODE: "QR / Barcode",
        }
        for mode in CaptureMode:
            act = QAction(labels.get(mode, mode.value), mode_menu, checkable=True)
            if mode == active_mode:
                act.setChecked(True)
            act.triggered.connect(lambda checked=False, m=mode: self.mode_changed.emit(m))
            mode_group.addAction(act)
            mode_menu.addAction(act)
            self._mode_actions[mode] = act

        menu.addSeparator()
        rev_act = QAction("Review Last Capture...", menu)
        rev_act.triggered.connect(self.review_requested.emit)
        menu.addAction(rev_act)

        hist_act = QAction("History...", menu)
        hist_act.triggered.connect(self.history_requested.emit)
        menu.addAction(hist_act)

        set_act = QAction("Settings...", menu)
        set_act.triggered.connect(self.settings_requested.emit)
        menu.addAction(set_act)

        menu.addSeparator()
        quit_act = QAction("Quit", menu)
        quit_act.triggered.connect(self.quit_requested.emit)
        menu.addAction(quit_act)

        self.setContextMenu(menu)
        self.activated.connect(self._on_activated)

    def set_mode(self, mode: CaptureMode) -> None:
        if mode in self._mode_actions:
            self._mode_actions[mode].setChecked(True)

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.capture_requested.emit()
