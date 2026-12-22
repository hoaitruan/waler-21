"""Multi-monitor HiDPI frozen-screen capture and dimmed selection overlay."""

from __future__ import annotations

from dataclasses import dataclass

import mss
from PIL import Image
from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QImage, QKeyEvent, QMouseEvent, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

from snaptext.core.models import CaptureMode


@dataclass(frozen=True)
class PhysicalBounds:
    left: int
    top: int
    width: int
    height: int


def map_logical_rect_to_physical(
    logical_rect: tuple[int, int, int, int],
    virtual_origin: tuple[int, int],
    dpr: float,
    image_size: tuple[int, int],
) -> tuple[int, int, int, int]:
    """Map a logical Qt selection rect (x, y, w, h) to physical pixel crop (x1, y1, x2, y2)."""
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
        mon = sct.monitors[0]  # Combined virtual desktop across all monitors
        raw = sct.grab(mon)
        img = Image.frombytes("RGB", raw.size, raw.rgb)
        bounds = PhysicalBounds(
            left=int(mon["left"]),
            top=int(mon["top"]),
            width=int(mon["width"]),
            height=int(mon["height"]),
        )
        return img, bounds


def _pil_to_qpixmap(img: Image.Image) -> QPixmap:
    rgb = img if img.mode == "RGB" else img.convert("RGB")
    data = rgb.tobytes("raw", "RGB")
    qimg = QImage(data, rgb.width, rgb.height, rgb.width * 3, QImage.Format.Format_RGB888)
    return QPixmap.fromImage(qimg)


class SelectionOverlay(QWidget):
    """Full-screen dimmed overlay over frozen desktop for region selection."""

    region_selected = Signal(object, object)  # (PIL.Image, CaptureMode | None)
    cancelled = Signal()

    def __init__(self, default_mode: CaptureMode = CaptureMode.TEXT) -> None:
        super().__init__(None)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)

        self._default_mode = default_mode
        self._frozen_pil: Image.Image | None = None
        self._frozen_pixmap: QPixmap | None = None
        self._bounds: PhysicalBounds | None = None
        self._origin_pt: QPoint | None = None
        self._current_pt: QPoint | None = None
        self._dragging = False

    def start_capture(self) -> None:
        img, bounds = capture_virtual_desktop()
        self._frozen_pil = img
        self._bounds = bounds
        self._frozen_pixmap = _pil_to_qpixmap(img)
        self._origin_pt = None
        self._current_pt = None
        self._dragging = False

        # Cover combined logical geometry across all screens
        screens = QGuiApplication.screens()
        if screens:
            vgeom = screens[0].geometry()
            for scr in screens[1:]:
                vgeom = vgeom.united(scr.geometry())
        else:
            vgeom = QRect(0, 0, bounds.width, bounds.height)

        self.setGeometry(vgeom)
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus()

    def _selection_rect(self) -> QRect:
        if self._origin_pt is None or self._current_pt is None:
            return QRect()
        return QRect(self._origin_pt, self._current_pt).normalized()

    def _mode_from_modifiers(self, mods: Qt.KeyboardModifier) -> CaptureMode:
        if mods & Qt.KeyboardModifier.ControlModifier:
            return CaptureMode.TABLE_MD
        if mods & Qt.KeyboardModifier.AltModifier:
            return CaptureMode.CODE
        if mods & Qt.KeyboardModifier.ShiftModifier:
            return CaptureMode.JOIN
        return self._default_mode

    def _release_frozen_buffers(self) -> None:
        """Free full-desktop PIL & QPixmap buffers (50-100+ MB) as soon as overlay hides."""
        self._frozen_pil = None
        self._frozen_pixmap = None
        self._bounds = None

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.RightButton:
            self._dragging = False
            self.hide()
            self._release_frozen_buffers()
            self.cancelled.emit()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._origin_pt = event.position().toPoint()
            self._current_pt = self._origin_pt
            self._dragging = True
            self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._dragging:
            self._current_pt = event.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or not self._dragging:
            return
        self._dragging = False
        self._current_pt = event.position().toPoint()
        rect = self._selection_rect()
        mode = self._mode_from_modifiers(event.modifiers())
        self.hide()

        frozen = self._frozen_pil
        w_geom = self.geometry()
        self._release_frozen_buffers()

        if rect.width() < 6 or rect.height() < 6 or frozen is None:
            self.cancelled.emit()
            return

        # Map widget-local coordinates to physical pixels on the frozen mss capture
        scale_x = frozen.width / max(1, w_geom.width())
        scale_y = frozen.height / max(1, w_geom.height())
        x1 = max(0, int(round(rect.left() * scale_x)))
        y1 = max(0, int(round(rect.top() * scale_y)))
        x2 = min(frozen.width, int(round((rect.left() + rect.width()) * scale_x)))
        y2 = min(frozen.height, int(round((rect.top() + rect.height()) * scale_y)))

        if x2 - x1 < 4 or y2 - y1 < 4:
            self.cancelled.emit()
            return

        crop = frozen.crop((x1, y1, x2, y2))
        self.region_selected.emit(crop, mode)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self._dragging = False
            self.hide()
            self._release_frozen_buffers()
            self.cancelled.emit()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802, ARG002
        if self._frozen_pixmap is None:
            return
        painter = QPainter(self)
        painter.drawPixmap(self.rect(), self._frozen_pixmap)
        # Dimmed overlay
        painter.fillRect(self.rect(), QColor(0, 0, 0, 115))

        rect = self._selection_rect()
        if rect.width() > 2 and rect.height() > 2:
            # Draw un-dimmed frozen region inside selection
            sx = self._frozen_pixmap.width() / max(1, self.width())
            sy = self._frozen_pixmap.height() / max(1, self.height())
            src = QRect(
                int(round(rect.left() * sx)),
                int(round(rect.top() * sy)),
                int(round(rect.width() * sx)),
                int(round(rect.height() * sy)),
            )
            painter.drawPixmap(rect, self._frozen_pixmap, src)

            pen = QPen(QColor(56, 189, 248), 2)
            painter.setPen(pen)
            painter.drawRect(rect)

            mods = QApplication.keyboardModifiers()
            mode = self._mode_from_modifiers(mods)
            badge = f"{rect.width()}x{rect.height()}  [{mode.value}]  (Esc: cancel | Shift: join | Ctrl: table | Alt: code)"
            bx = rect.left()
            by = max(22, rect.top() - 8)
            painter.setPen(QColor(255, 255, 255))
            painter.fillRect(bx, by - 18, min(520, len(badge) * 7 + 16), 22, QColor(15, 23, 42, 210))
            painter.drawText(bx + 8, by - 3, badge)
        else:
            painter.setPen(QColor(241, 245, 249))
            painter.fillRect(20, 20, 440, 28, QColor(15, 23, 42, 200))
            painter.drawText(30, 39, f"SnapText [{self._default_mode.value}] — Drag to select region, Esc to cancel")
