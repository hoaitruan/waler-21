"""Main PySide6 desktop application wiring hotkey, overlay, warm worker, and windows."""

from __future__ import annotations

import ctypes
import sys

from PIL import Image
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from snaptext.config import AppConfig, ConfigManager
from snaptext.core.models import CaptureMode, OCROptions, OCRResult
from snaptext.core.normalize import normalize_unicode
from snaptext.ui.capture import SelectionOverlay
from snaptext.ui.history_win import HistoryWindow
from snaptext.ui.hotkey import GlobalHotkeyManager
from snaptext.ui.review import ReviewWindow
from snaptext.ui.settings_win import SettingsWindow, set_windows_autostart
from snaptext.ui.toast import PreviewToast
from snaptext.ui.tray import SnapTextTray
from snaptext.worker.service import OCRWorker


def _enable_per_monitor_v2_dpi() -> None:
    if sys.platform != "win32":
        return
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass


class SnapTextController(QObject):
    """Coordinates UI events, background OCR worker, clipboard, and history."""

    _ocr_done = Signal(object, object)  # (OCRResult | None, Exception | None)

    def __init__(self, app: QApplication, config_manager: ConfigManager | None = None) -> None:
        super().__init__()
        self.app = app
        self.cm = config_manager or ConfigManager()
        self.config: AppConfig = self.cm.load()
        self.current_mode = CaptureMode(self.config.default_mode)

        self.worker = OCRWorker(self.config, self.cm)
        self.worker.start(warmup_default=False)

        self._overlay: SelectionOverlay | None = None
        self.toast = PreviewToast()
        self.tray = SnapTextTray(active_mode=self.current_mode)
        self.hotkey_mgr = GlobalHotkeyManager(self.app)

        self._last_image: Image.Image | None = None
        self._last_result: OCRResult | None = None
        self._review_win: ReviewWindow | None = None
        self._history_win: HistoryWindow | None = None
        self._settings_win: SettingsWindow | None = None

        self._ocr_done.connect(self._handle_ocr_result)
        self.toast.review_requested.connect(self.open_review)
        self.hotkey_mgr.triggered.connect(self.start_capture)

        self.tray.capture_requested.connect(self.start_capture)
        self.tray.mode_changed.connect(self._on_mode_changed)
        self.tray.review_requested.connect(self.open_review)
        self.tray.history_requested.connect(self.open_history)
        self.tray.settings_requested.connect(self.open_settings)
        self.tray.quit_requested.connect(self.quit)

        active_hk, warn = self.hotkey_mgr.register(self.config.hotkey, self.config.fallback_hotkey)
        self.tray.show()
        if warn:
            self.toast.show_message("SnapText Hotkey Notice", warn, duration_ms=5000)
        elif self.config.show_toast:
            self.toast.show_message(
                "SnapText Ready",
                f"Press {active_hk or self.config.hotkey} to capture text ({self.config.default_engine}).",
                duration_ms=2500,
            )

    def start_capture(self) -> None:
        if self._overlay is None:
            self._overlay = SelectionOverlay(default_mode=self.current_mode)
            self._overlay.region_selected.connect(self._on_region_selected)
        if self._overlay.isVisible():
            return
        # Pre-warm ONNX models in background while user drags the selection rectangle!
        self.worker.prepare()
        self._overlay._default_mode = self.current_mode
        self._overlay.start_capture()

    def _on_mode_changed(self, mode: CaptureMode) -> None:
        self.current_mode = mode
        self.tray.set_mode(mode)

    def _on_region_selected(self, crop: Image.Image, mode: CaptureMode) -> None:
        self._last_image = crop
        opts = OCROptions(
            mode=mode,
            join_lines=self.config.join_lines or mode == CaptureMode.JOIN,
            normalize_nfc=self.config.normalize_nfc,
            preprocess=self.config.auto_preprocess,
        )
        self.worker.submit(
            crop,
            options=opts,
            callback=lambda res, err: self._ocr_done.emit(res, err),
        )

    def _handle_ocr_result(self, result: OCRResult | None, err: Exception | None) -> None:
        if err is not None or result is None:
            self.toast.show_message("SnapText Error", str(err or "OCR failed"), duration_ms=4500)
            return
        self._last_result = result
        self._copy_to_clipboard(result.text)

        if self.config.auto_open_review_on_low_conf and result.low_confidence_words(
            self.config.low_confidence_threshold
        ):
            self.open_review()
        elif self.config.show_toast:
            self.toast.show_result(result, duration_ms=self.config.toast_duration_ms)

    def _copy_to_clipboard(self, text: str) -> None:
        clean = normalize_unicode(text, nfc=self.config.normalize_nfc)
        cb = self.app.clipboard()
        if cb is not None:
            cb.setText(clean)

    def open_review(self) -> None:
        if self._review_win is None:
            self._review_win = ReviewWindow(
                self.worker.registry.names(),
                low_conf_threshold=self.config.low_confidence_threshold,
            )
            self._review_win.copy_requested.connect(self._copy_to_clipboard)
            self._review_win.rerun_requested.connect(self._on_rerun)
        if self._last_result is not None:
            self._review_win.load_result(self._last_result)
        self._review_win.show()
        self._review_win.raise_()
        self._review_win.activateWindow()

    def _on_rerun(self, engine_name: str, mode: CaptureMode) -> None:
        if self._last_image is None:
            return
        opts = OCROptions(
            mode=mode,
            join_lines=self.config.join_lines or mode == CaptureMode.JOIN,
            normalize_nfc=self.config.normalize_nfc,
            preprocess=self.config.auto_preprocess,
        )
        self.worker.submit(
            self._last_image,
            engine_name=engine_name,
            options=opts,
            callback=lambda res, err: self._ocr_done.emit(res, err),
            save_history=False,
        )

    def open_history(self) -> None:
        if self._history_win is None:
            self._history_win = HistoryWindow(self.worker.history)
            self._history_win.copy_requested.connect(self._copy_to_clipboard)
        self._history_win.refresh()
        self._history_win.show()
        self._history_win.raise_()
        self._history_win.activateWindow()

    def open_settings(self) -> None:
        if self._settings_win is None:
            self._settings_win = SettingsWindow(self.config, self.worker.registry.names())
            self._settings_win.settings_saved.connect(self._on_settings_saved)
        self._settings_win.show()
        self._settings_win.raise_()
        self._settings_win.activateWindow()

    def _on_settings_saved(self, new_cfg: AppConfig) -> None:
        self.config = new_cfg
        self.cm.save(new_cfg)
        self.current_mode = CaptureMode(new_cfg.default_mode)
        self.tray.set_mode(self.current_mode)
        self.worker.reload_config(new_cfg)
        set_windows_autostart(new_cfg.autostart, self.cm.root)
        active_hk, warn = self.hotkey_mgr.register(new_cfg.hotkey, new_cfg.fallback_hotkey)
        if warn:
            self.toast.show_message("SnapText Settings", warn, duration_ms=4500)
        else:
            self.toast.show_message(
                "SnapText Settings Saved",
                f"Hotkey: {active_hk} | Engine: {new_cfg.default_engine}",
                duration_ms=2500,
            )

    def quit(self) -> None:
        self.hotkey_mgr.unregister_all()
        self.tray.hide()
        self.worker.stop()
        self.app.quit()


def run_gui() -> int:
    _enable_per_monitor_v2_dpi()
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    controller = SnapTextController(app)
    # Keep reference on app to prevent GC
    app._snaptext_controller = controller  # type: ignore[attr-defined]
    return app.exec()
