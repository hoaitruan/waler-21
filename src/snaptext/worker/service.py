"""Background warm-model OCR worker so captures complete in <1 s."""

from __future__ import annotations

import queue
import threading
from dataclasses import dataclass
from typing import Callable

from PIL import Image

from snaptext.config import AppConfig, ConfigManager
from snaptext.core.history import HistoryStore
from snaptext.core.models import CaptureMode, OCROptions, OCRResult
from snaptext.engines.base import EngineRegistry
from snaptext.engines.factory import build_default_registry


@dataclass
class _OCRJob:
    image: Image.Image
    engine_name: str
    options: OCROptions
    callback: Callable[[OCRResult | None, Exception | None], None]
    save_history: bool = True


_WARMUP_SENTINEL = "_WARMUP_"
_STOP_SENTINEL = None


class OCRWorker:
    """Dedicated background thread that keeps ONNX models warm and runs OCR off the UI thread."""

    def __init__(self, config: AppConfig, config_manager: ConfigManager) -> None:
        self.config = config
        self.config_manager = config_manager
        self.registry: EngineRegistry = build_default_registry(config, config_manager)
        self.history = HistoryStore(config_manager.history_db_path, limit=config.history_limit)
        self._queue: queue.Queue[_OCRJob | str | None] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._started = threading.Event()
        self._is_warm = False

    def start(self, *, warmup_default: bool = True) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._started.clear()
        self._thread = threading.Thread(
            target=self._run_loop,
            args=(warmup_default,),
            name="snaptext-ocr-worker",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            self._queue.put(_STOP_SENTINEL)
            self._thread.join(timeout=3.0)
        self.registry.unload_all()
        self._is_warm = False

    def prepare(self) -> None:
        """Asynchronously re-warm the default engine (e.g. while user drags selection box)."""
        if not self._is_warm and self._thread is not None and self._thread.is_alive():
            self._queue.put(_WARMUP_SENTINEL)

    def reload_config(self, new_config: AppConfig) -> None:
        self.config = new_config
        self.registry.unload_all()
        self._is_warm = False
        self.registry = build_default_registry(new_config, self.config_manager)
        self.history.limit = max(1, new_config.history_limit)

    def submit(
        self,
        image: Image.Image,
        *,
        engine_name: str | None = None,
        options: OCROptions | None = None,
        callback: Callable[[OCRResult | None, Exception | None], None],
        save_history: bool = True,
    ) -> None:
        mode = options.mode if options else CaptureMode(self.config.default_mode)
        eng = engine_name or self._pick_engine_for_mode(mode)
        opts = options or OCROptions(
            mode=mode,
            join_lines=self.config.join_lines or mode == CaptureMode.JOIN,
            normalize_nfc=self.config.normalize_nfc,
            preprocess=self.config.auto_preprocess,
        )
        self._queue.put(
            _OCRJob(
                image=image,
                engine_name=eng,
                options=opts,
                callback=callback,
                save_history=save_history,
            )
        )

    def _pick_engine_for_mode(self, mode: CaptureMode) -> str:
        if mode == CaptureMode.BARCODE:
            return "barcode"
        if mode == CaptureMode.MATH:
            eng = self.registry.get("math_latex")
            ok, _ = eng.is_available()
            if ok:
                return "math_latex"
        return self.config.default_engine

    def _warmup_default_safe(self) -> None:
        try:
            eng = self.registry.get(self.config.default_engine)
            ok, _ = eng.is_available()
            if ok:
                eng.warmup()
                self._is_warm = True
        except Exception:
            pass

    def _run_loop(self, warmup_default: bool) -> None:
        if warmup_default:
            self._warmup_default_safe()
        self._started.set()

        while True:
            idle_timeout = (
                float(self.config.idle_unload_sec)
                if (self._is_warm and self.config.idle_unload_sec > 0)
                else None
            )
            try:
                job = self._queue.get(timeout=idle_timeout)
            except queue.Empty:
                # Auto-unload models when idle in tray to minimize background RAM
                if self._queue.empty() and self._is_warm:
                    self.registry.unload_all()
                    self._is_warm = False
                continue

            if job is _STOP_SENTINEL:
                break
            if job == _WARMUP_SENTINEL:
                if not self._is_warm:
                    self._warmup_default_safe()
                continue
            assert isinstance(job, _OCRJob)
            try:
                result = self._execute_with_fallback(job.image, job.engine_name, job.options)
                self._is_warm = True
                if job.save_history and result.text.strip():
                    self.history.add(
                        text=result.text,
                        engine=result.engine,
                        mode=result.mode.value,
                        confidence=result.mean_confidence,
                        elapsed_ms=result.elapsed_ms,
                    )
                job.callback(result, None)
            except Exception as exc:
                job.callback(None, exc)

    def _execute_with_fallback(
        self, image: Image.Image, engine_name: str, options: OCROptions
    ) -> OCRResult:
        candidates = [engine_name]
        if options.mode not in (CaptureMode.BARCODE, CaptureMode.MATH):
            for fb in (self.config.fallback_engine, self.config.fast_engine):
                if fb and fb not in candidates:
                    candidates.append(fb)

        last_err: Exception | None = None
        for name in candidates:
            try:
                eng = self.registry.get(name)
                ok, reason = eng.is_available()
                if not ok:
                    last_err = RuntimeError(f"{name}: {reason}")
                    continue
                return eng.recognize(image, options)
            except Exception as exc:
                last_err = exc
        raise RuntimeError(f"All OCR engines failed. Last error: {last_err}")
