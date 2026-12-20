"""Common data models shared across all OCR engines and UI components."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class CaptureMode(str, Enum):
    TEXT = "text"
    JOIN = "join"
    TABLE_MD = "table_md"
    TABLE_TSV = "table_tsv"
    CODE = "code"
    MATH = "math"
    BARCODE = "barcode"


@dataclass(frozen=True) 
class BBox:
    """Axis-aligned bounding box in image pixel coordinates."""

    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def width(self) -> float:
        return max(0.0, self.x2 - self.x1)

    @property
    def height(self) -> float:
        return max(0.0, self.y2 - self.y1)

    @property
    def cx(self) -> float:
        return (self.x1 + self.x2) / 2.0

    @property
    def cy(self) -> float:
        return (self.y1 + self.y2) / 2.0


@dataclass
class OCRWord:
    text: str
    confidence: float = 1.0
    bbox: BBox | None = None


@dataclass
class OCRLine:
    text: str
    confidence: float = 1.0
    bbox: BBox | None = None
    words: list[OCRWord] = field(default_factory=list)

    def ensure_words(self) -> list[OCRWord]:
        """Return word-level tokens; if engine only gave line-level, split by whitespace."""
        if self.words:
            return self.words
        tokens = self.text.split()
        return [OCRWord(text=t, confidence=self.confidence, bbox=self.bbox) for t in tokens]


@dataclass
class OCROptions:
    mode: CaptureMode = CaptureMode.TEXT
    join_lines: bool = False
    normalize_nfc: bool = True
    preprocess: bool = True
    language_hint: str = "vi"
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class OCRResult:
    text: str
    engine: str
    mode: CaptureMode = CaptureMode.TEXT
    lines: list[OCRLine] = field(default_factory=list)
    elapsed_ms: float = 0.0
    mean_confidence: float = 1.0
    preprocessing_applied: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def min_confidence(self) -> float:
        confs = [line.confidence for line in self.lines if line.text.strip()]
        return min(confs) if confs else self.mean_confidence

    def low_confidence_words(self, threshold: float = 0.80) -> list[OCRWord]:
        low: list[OCRWord] = []
        for line in self.lines:
            for w in line.ensure_words():
                if w.confidence < threshold:
                    low.append(w)
        return low
