"""Main zero-Qt native Win32 + Tkinter desktop controller for waler.21."""

from __future__ import annotations

import ctypes
import os
import queue
import subprocess
import sys
import tkinter as tk
from datetime import datetime
from typing import Callable

from PIL import Image

from waler21.config import AppConfig, ConfigManager
from waler21.core.models import CaptureMode, OCROptions, OCRResult
from waler21.core.normalize import normalize_unicode
from waler21.core.recorder import AudioSource, RecordRegion, ScreenRecorder, get_fullscreen_region
from waler21.ui.capture import SelectionOverlay
from waler21.ui.clipboard import copy_image_to_clipboard, copy_text_to_clipboard
from waler21.ui.history_win import HistoryWindow
from waler21.ui.hotkey import LocalIPCTriggerServer, set_windows_printscreen_takeover
from waler21.ui.pin_win import PinWindow
from waler21.ui.recorder_hud import AUDIO_LABELS, RecorderHUD
from waler21.ui.review import ReviewWindow
from waler21.ui.settings_win import SettingsWindow, set_windows_autostart
from waler21.ui.toast import PreviewToast
from waler21.ui.tray import Win32TrayBridge
from waler21.worker.service import OCRWorker


def _enable_per_monitor_v2_dpi() -> None:
    if sys.platform != "win32":
        return
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass


class Waler21Controller:
    """Coordinates native screen capture, PrintScreen takeover, pin windows, OCR worker, and tray."""

    def __init__(self, root: tk.Tk, config_manager: ConfigManager | None = None) -> None:
        self.root = root
        self.cm = config_manager or ConfigManager()
        self.cm.ensure_dirs()
        self.config: AppConfig = self.cm.load()
        self.current_mode = CaptureMode(self.config.default_mode)
        self.current_audio = AudioSource(
            self.config.record_audio_source
            if self.config.record_audio_source in {a.value for a in AudioSource}
            else AudioSource.SYSTEM.value
        )
        self._ui_queue: queue.Queue[Callable[[], None]] = queue.Queue()

        if sys.platform == "win32" and self.config.takeover_printscreen:
            set_windows_printscreen_takeover(True)

        self.worker = OCRWorker(self.config, self.cm)
        self.worker.start(warmup_default=False)
        self.recorder = ScreenRecorder()

        self._overlay: SelectionOverlay | None = None
        self.toast = PreviewToast(self.root, on_review=self.open_review)
        self.recorder_hud = RecorderHUD(self.root, self.recorder, on_stop=self.stop_recording)
        self._pins: list[PinWindow] = []
        self._last_image: Image.Image | None = None
        self._last_result: OCRResult | None = None
        self._review_win: ReviewWindow | None = None
        self._history_win: HistoryWindow | None = None
        self._settings_win: SettingsWindow | None = None

        self.ipc_server = LocalIPCTriggerServer(
            self.cm.data_dir,
            on_command=lambda cmd: self.post_ui(lambda: self._dispatch_action(cmd)),
        )
        self.ipc_server.start()

        self.tray = Win32TrayBridge(
            on_action=lambda act: self.post_ui(lambda: self._dispatch_action(act)),
            on_mode_selected=lambda m: self.post_ui(lambda: self._on_mode_changed(m)),
            on_audio_selected=lambda a: self.post_ui(lambda: self._on_audio_changed(a)),
            active_mode=self.current_mode,
            active_audio=self.current_audio,
        )
        active_hk, warn = self.tray.start(
            hotkey=self.config.hotkey,
            image_hotkey=self.config.image_hotkey,
            pin_hotkey=self.config.pin_hotkey,
            record_hotkey=self.config.record_hotkey,
            fallback_hotkey=self.config.fallback_hotkey,
            takeover_printscreen=self.config.takeover_printscreen,
        )

        self.root.after(20, self._drain_ui_queue)

        if warn:
            self.toast.show_message("waler.21 Hotkey Notice", warn, duration_ms=4500)
        elif self.config.show_toast:
            self.toast.show_message(
                "waler.21 Ready",
                f"{active_hk or self.config.hotkey}: Capture + OCR  |  "
                f"{self.config.image_hotkey}: Copy Image  |  {self.config.pin_hotkey}: Pin",
                duration_ms=3000,
            )

    def post_ui(self, fn: Callable[[], None]) -> None:
        self._ui_queue.put(fn)

    def _drain_ui_queue(self) -> None:
        while True:
            try:
                fn = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                fn()
            except Exception as exc:
                self.toast.show_message("waler.21 Error", str(exc), duration_ms=4000)
        self.root.after(20, self._drain_ui_queue)

    def _dispatch_action(self, action: str) -> None:
        if action == "capture":
            self.start_capture(action_behavior=self.config.capture_action)
        elif action == "capture_toolbar":
            self.start_capture(action_behavior="toolbar")
        elif action in ("capture_image", "image"):
            self.start_capture(action_behavior="instant_image")
        elif action in ("capture_pin", "pin"):
            self.start_capture(action_behavior="instant_pin")
        elif action in ("capture_ocr", "ocr"):
            self.start_capture(action_behavior="instant_ocr")
        elif action == "record_region":
            self.start_capture(action_behavior="instant_record")
        elif action == "record_fullscreen":
            self.start_fullscreen_recording(self.current_audio)
        elif action == "record_stop":
            self.stop_recording()
        elif action == "record_toggle":
            if self.recorder.is_recording:
                self.stop_recording()
            else:
                self.start_fullscreen_recording(self.current_audio)
        elif action == "open_folder":
            self.open_captures_folder()
        elif action == "open_recordings_folder":
            self.open_recordings_folder()
        elif action == "review":
            self.open_review()
        elif action == "history":
            self.open_history()
        elif action == "settings":
            self.open_settings()
        elif action == "quit":
            self.quit()

    def start_capture(self, *, action_behavior: str | None = None) -> None:
        if self._overlay is None:
            self._overlay = SelectionOverlay(
                self.root,
                on_ocr=self._on_ocr_crop,
                on_copy_image=self._on_copy_image,
                on_save_image=self._on_save_image,
                on_pin_image=self._on_pin_image,
                on_record_region=self._schedule_region_recording,
                on_record_fullscreen=self._schedule_fullscreen_recording,
                default_mode=self.current_mode,
                default_audio=self.current_audio,
            )
        if self._overlay.is_visible():
            return
        behavior = action_behavior or self.config.capture_action
        if behavior not in ("instant_image", "instant_record"):
            # Pre-warm ONNX models in background while user drags selection box
            self.worker.prepare()
        self._overlay.start_capture(
            default_mode=self.current_mode,
            default_audio=self.current_audio,
            action_behavior=behavior,
        )

    def _on_mode_changed(self, mode: CaptureMode) -> None:
        self.current_mode = mode
        self.tray.set_mode(mode)

    def _on_audio_changed(self, audio: AudioSource) -> None:
        self.current_audio = audio
        self.tray.active_audio = audio
        self.config.record_audio_source = audio.value
        self.cm.save(self.config)

    def _schedule_region_recording(self, region: RecordRegion, audio: AudioSource) -> None:
        self._on_audio_changed(audio)
        # Wait 70ms after overlay closes so dimmed screen is never in frame 1
        self.root.after(70, lambda: self.start_region_recording(region, audio))

    def _schedule_fullscreen_recording(self, audio: AudioSource) -> None:
        self._on_audio_changed(audio)
        self.root.after(70, lambda: self.start_fullscreen_recording(audio))

    def start_region_recording(self, region: RecordRegion, audio: AudioSource | None = None) -> None:
        if self.recorder.is_recording:
            self.stop_recording()
        aud = audio or self.current_audio
        out_dir = self.cm.resolve_recordings_dir(self.config)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = out_dir / f"waler21_rec_{stamp}.mp4"
        self.recorder.start(out_path, region=region, audio_source=aud, fps=self.config.record_fps)
        self.tray.is_recording = True
        self.recorder_hud.show(region, aud, is_fullscreen=False)

    def start_fullscreen_recording(self, audio: AudioSource | None = None) -> None:
        if self.recorder.is_recording:
            self.stop_recording()
        aud = audio or self.current_audio
        reg = get_fullscreen_region(1)
        out_dir = self.cm.resolve_recordings_dir(self.config)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = out_dir / f"waler21_rec_{stamp}.mp4"
        self.recorder.start(out_path, region=reg, audio_source=aud, fps=self.config.record_fps)
        self.tray.is_recording = True
        self.recorder_hud.show(reg, aud, is_fullscreen=True)

    def stop_recording(self) -> None:
        if not self.recorder.is_recording:
            return
        self.recorder_hud.close()
        self.tray.is_recording = False
        res = self.recorder.stop()
        copy_text_to_clipboard(str(res.output_path), tk_root=self.root)
        if self.config.show_toast:
            rel = (
                res.output_path.relative_to(self.cm.root)
                if res.output_path.is_relative_to(self.cm.root)
                else res.output_path
            )
            self.toast.show_message(
                f"waler.21 — Saved Video ({res.duration_sec:.1f}s · {AUDIO_LABELS[res.audio_source]})",
                f"{rel} ({res.width}×{res.height}, {res.frames_written} frames — path copied to clipboard)",
                duration_ms=4200,
            )

    def _on_ocr_crop(self, crop: Image.Image, mode: CaptureMode) -> None:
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
            callback=lambda res, err: self.post_ui(lambda: self._handle_ocr_result(res, err)),
        )

    def _on_copy_image(self, crop: Image.Image) -> None:
        self._last_image = crop
        ok = copy_image_to_clipboard(crop)
        if self.config.show_toast:
            if ok:
                self.toast.show_message(
                    "waler.21 — Screenshot Copied",
                    f"Copied {crop.width}×{crop.height} px image to clipboard (Ctrl+V anywhere).",
                    duration_ms=2600,
                )
            else:
                self.toast.show_message("waler.21 Error", "Failed to write image to clipboard.", duration_ms=3500)

    def _on_save_image(self, crop: Image.Image) -> None:
        self._last_image = crop
        out_dir = self.cm.resolve_captures_dir(self.config)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        out_path = out_dir / f"waler21_{stamp}.png"
        crop.save(out_path, format="PNG", optimize=True)
        copy_image_to_clipboard(crop)
        if self.config.show_toast:
            self.toast.show_message(
                "waler.21 — Saved PNG & Copied",
                f"Saved to {out_path.relative_to(self.cm.root) if out_path.is_relative_to(self.cm.root) else out_path}",
                duration_ms=3200,
            )

    def _on_pin_image(self, crop: Image.Image, sx: int, sy: int) -> None:
        self._last_image = crop
        pin = PinWindow(
            self.root,
            crop,
            x=sx,
            y=sy,
            on_copy_image=self._on_copy_image,
            on_ocr_image=lambda img: self._on_ocr_crop(img, self.current_mode),
            on_save_image=self._on_save_image,
        )
        self._pins = [p for p in self._pins if p.winfo_exists()] + [pin]

    def open_captures_folder(self) -> None:
        folder = self.cm.resolve_captures_dir(self.config)
        self._open_dir(folder)

    def open_recordings_folder(self) -> None:
        folder = self.cm.resolve_recordings_dir(self.config)
        self._open_dir(folder)

    @staticmethod
    def _open_dir(folder) -> None:
        if sys.platform == "win32":
            os.startfile(str(folder))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(folder)])
        else:
            subprocess.Popen(["xdg-open", str(folder)])

    def _handle_ocr_result(self, result: OCRResult | None, err: Exception | None) -> None:
        if err is not None or result is None:
            self.toast.show_message("waler.21 OCR Error", str(err or "OCR failed"), duration_ms=4500)
            return
        self._last_result = result
        self._copy_text(result.text)
        if self._review_win is not None and self._review_win._win is not None and self._review_win._win.winfo_exists():
            self._review_win.load_result(result)

        if self.config.auto_open_review_on_low_conf and result.low_confidence_words(
            self.config.low_confidence_threshold
        ):
            self.open_review()
        elif self.config.show_toast:
            self.toast.show_result(result, duration_ms=self.config.toast_duration_ms)

    def _copy_text(self, text: str) -> None:
        clean = normalize_unicode(text, nfc=self.config.normalize_nfc)
        copy_text_to_clipboard(clean, tk_root=self.root)

    def open_review(self) -> None:
        if self._review_win is None:
            self._review_win = ReviewWindow(
                self.root,
                self.worker.registry.names(),
                low_conf_threshold=self.config.low_confidence_threshold,
                on_copy=self._copy_text,
                on_rerun=self._on_rerun,
            )
        if self._last_result is not None:
            self._review_win.load_result(self._last_result)
        self._review_win.show()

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
            callback=lambda res, err: self.post_ui(lambda: self._handle_ocr_result(res, err)),
            save_history=False,
        )

    def open_history(self) -> None:
        if self._history_win is None:
            self._history_win = HistoryWindow(
                self.root,
                self.worker.history,
                on_copy=self._copy_text,
            )
        self._history_win.show()

    def open_settings(self) -> None:
        if self._settings_win is None:
            self._settings_win = SettingsWindow(
                self.root,
                self.config,
                self.worker.registry.names(),
                on_save=self._on_settings_saved,
            )
        self._settings_win.show(self.config)

    def _on_settings_saved(self, new_cfg: AppConfig) -> None:
        self.config = new_cfg
        self.cm.save(new_cfg)
        self.current_mode = CaptureMode(new_cfg.default_mode)
        self.current_audio = AudioSource(
            new_cfg.record_audio_source
            if new_cfg.record_audio_source in {a.value for a in AudioSource}
            else AudioSource.SYSTEM.value
        )
        self.tray.set_mode(self.current_mode)
        self.tray.active_audio = self.current_audio
        self.worker.reload_config(new_cfg)
        set_windows_autostart(new_cfg.autostart, self.cm.root)
        if sys.platform == "win32":
            set_windows_printscreen_takeover(new_cfg.takeover_printscreen)
        active_hk, warn = self.tray.update_hotkeys(
            hotkey=new_cfg.hotkey,
            image_hotkey=new_cfg.image_hotkey,
            pin_hotkey=new_cfg.pin_hotkey,
            record_hotkey=new_cfg.record_hotkey,
            fallback_hotkey=new_cfg.fallback_hotkey,
            takeover_printscreen=new_cfg.takeover_printscreen,
        )
        if warn:
            self.toast.show_message("waler.21 Settings", warn, duration_ms=4500)
        else:
            self.toast.show_message(
                "waler.21 Settings Saved",
                f"Hotkey: {active_hk}  |  Release: {new_cfg.capture_action}  |  Engine: {new_cfg.default_engine}",
                duration_ms=2800,
            )

    def quit(self) -> None:
        if self.recorder.is_recording:
            try:
                self.recorder_hud.close()
                self.recorder.stop()
            except Exception:
                pass
        self.ipc_server.stop()
        self.tray.stop()
        self.worker.stop()
        self.root.quit()
        self.root.destroy()


def run_gui(*, initial_capture: str | None = None) -> int:
    _enable_per_monitor_v2_dpi()
    root = tk.Tk()
    root.withdraw()
    root.title("waler.21")
    controller = Waler21Controller(root)
    if initial_capture:
        root.after(80, lambda: controller._dispatch_action(initial_capture))
    root.mainloop()
    return 0
