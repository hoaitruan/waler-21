"""Abstract OCREngine interface and pluggable EngineRegistry."""

from __future__ import annotations

import gc
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Callable

from snaptext.core.models import CaptureMode, OCROptions, OCRResult

if TYPE_CHECKING:
    from PIL import Image


class OCREngine(ABC):
    """Common interface implemented by every OCR / decode backend."""

    name: str = "base"
    display_name: str = "Base Engine"
    supports_modes: frozenset[CaptureMode] = frozenset({CaptureMode.TEXT})
    is_offline: bool = True

    @abstractmethod
    def is_available(self) -> tuple[bool, str]:
        """Return (available, reason). Must be fast and never raise."""

    def warmup(self) -> None:
        """Pre-load model weights into memory for <1s capture latency."""

    @abstractmethod
    def recognize(self, image: Image.Image, options: OCROptions | None = None) -> OCRResult:
        """Run OCR on a PIL RGB image and return structured OCRResult."""

    def unload(self) -> None:
        """Optional hook to release resources."""


class EngineRegistry:
    """Registry for swapping OCR engines without touching UI code."""

    def __init__(self) -> None:
        self._factories: dict[str, Callable[[], OCREngine]] = {}
        self._instances: dict[str, OCREngine] = {}

    def register(self, name: str, factory: Callable[[], OCREngine]) -> None:
        self._factories[name] = factory

    def names(self) -> list[str]:
        return list(self._factories.keys())

    def get(self, name: str) -> OCREngine:
        if name not in self._instances:
            if name not in self._factories:
                raise KeyError(f"Engine '{name}' is not registered. Available: {self.names()}")
            self._instances[name] = self._factories[name]()
        return self._instances[name]

    def list_status(self) -> dict[str, tuple[bool, str]]:
        status: dict[str, tuple[bool, str]] = {}
        for name in self._factories:
            try:
                eng = self.get(name)
                status[name] = eng.is_available()
            except Exception as exc:  # pragma: no cover - defensive
                status[name] = (False, str(exc))
        return status

    def unload_all(self) -> None:
        for eng in self._instances.values():
            eng.unload()
        self._instances.clear()
        gc.collect()
