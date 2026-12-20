"""Unicode NFC normalization and layout-aware text post-processing."""

from __future__ import annotations

import re
import unicodedata
from statistics import median

from snaptext.core.models import CaptureMode, OCRLine


def normalize_unicode(text: str, *, nfc: bool = True) -> str:
    """Normalize Unicode text to NFC so Vietnamese diacritics are single composed chars."""
    if not text:
        return ""
    # Normalize line endings first
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # Replace non-breaking spaces with regular spaces
    text = text.replace("\u00a0", " ")
    if nfc:
        text = unicodedata.normalize("NFC", text)
    return text


def sort_lines_reading_order(lines: list[OCRLine]) -> list[OCRLine]:
    """Sort OCR lines top-to-bottom, grouping horizontally aligned segments on the same line."""
    if not lines:
        return []
    with_box = [ln for ln in lines if ln.bbox is not None]
    without_box = [ln for ln in lines if ln.bbox is None]
    if not with_box:
        return list(lines)

    heights = [ln.bbox.height for ln in with_box if ln.bbox and ln.bbox.height > 0]
    med_h = median(heights) if heights else 20.0
    row_tol = max(6.0, med_h * 0.55)

    sorted_y = sorted(with_box, key=lambda ln: (ln.bbox.cy, ln.bbox.x1))  # type: ignore[union-attr]
    rows: list[list[OCRLine]] = []
    for ln in sorted_y:
        assert ln.bbox is not None
        if not rows:
            rows.append([ln])
            continue
        last_row_cy = sum(item.bbox.cy for item in rows[-1] if item.bbox) / len(rows[-1])
        if abs(ln.bbox.cy - last_row_cy) <= row_tol:
            rows[-1].append(ln)
        else:
            rows.append([ln])

    ordered: list[OCRLine] = []
    for row in rows:
        row.sort(key=lambda ln: ln.bbox.x1 if ln.bbox else 0.0)
        ordered.extend(row)
    ordered.extend(without_box)
    return ordered


def _merge_same_row_lines(lines: list[OCRLine]) -> list[list[OCRLine]]:
    """Group OCRLine objects that sit on the same visual horizontal row."""
    with_box = [ln for ln in lines if ln.bbox is not None]
    if not with_box:
        return [[ln] for ln in lines]

    heights = [ln.bbox.height for ln in with_box if ln.bbox and ln.bbox.height > 0]
    med_h = median(heights) if heights else 20.0
    row_tol = max(6.0, med_h * 0.55)

    sorted_y = sorted(with_box, key=lambda ln: (ln.bbox.cy, ln.bbox.x1))  # type: ignore[union-attr]
    rows: list[list[OCRLine]] = []
    for ln in sorted_y:
        assert ln.bbox is not None
        if not rows:
            rows.append([ln])
            continue
        last_cy = sum(i.bbox.cy for i in rows[-1] if i.bbox) / len(rows[-1])
        if abs(ln.bbox.cy - last_cy) <= row_tol:
            rows[-1].append(ln)
        else:
            rows.append([ln])
    for row in rows:
        row.sort(key=lambda ln: ln.bbox.x1 if ln.bbox else 0.0)
    return rows


def assemble_text(
    lines: list[OCRLine],
    *,
    mode: CaptureMode = CaptureMode.TEXT,
    join_lines: bool = False,
    nfc: bool = True,
) -> str:
    """Assemble OCR lines into clean text preserving paragraphs, indentation, or joining lines."""
    if not lines:
        return ""

    if mode == CaptureMode.CODE:
        return _assemble_code(lines, nfc=nfc)

    # Check if we have bounding boxes to infer paragraphs & same-row segments
    has_boxes = any(ln.bbox is not None for ln in lines)
    if not has_boxes:
        raw_lines = [normalize_unicode(ln.text, nfc=nfc).strip() for ln in lines if ln.text.strip()]
        if join_lines or mode == CaptureMode.JOIN:
            return _join_wrapped_lines(raw_lines)
        return "\n".join(raw_lines)

    rows = _merge_same_row_lines(lines)
    row_texts: list[str] = []
    row_y1s: list[float] = []
    row_y2s: list[float] = []
    row_heights: list[float] = []

    for row in rows:
        parts = [normalize_unicode(ln.text, nfc=nfc).strip() for ln in row if ln.text.strip()]
        if not parts:
            continue
        row_texts.append(" ".join(parts))
        boxes = [ln.bbox for ln in row if ln.bbox is not None]
        y1 = min(b.y1 for b in boxes)
        y2 = max(b.y2 for b in boxes)
        row_y1s.append(y1)
        row_y2s.append(y2)
        row_heights.append(max(1.0, y2 - y1))

    if not row_texts:
        return ""

    med_h = median(row_heights) if row_heights else 20.0
    # Split into paragraphs when vertical gap between consecutive rows is noticeably larger
    paragraphs: list[list[str]] = [[row_texts[0]]]
    for idx in range(1, len(row_texts)):
        gap = row_y1s[idx] - row_y2s[idx - 1]
        if gap > med_h * 0.85:
            paragraphs.append([row_texts[idx]])
        else:
            paragraphs[-1].append(row_texts[idx])

    if join_lines or mode == CaptureMode.JOIN:
        return "\n\n".join(_join_wrapped_lines(p) for p in paragraphs)
    return "\n\n".join("\n".join(p) for p in paragraphs)


def _join_wrapped_lines(lines: list[str]) -> str:
    """Merge wrapped lines inside a single paragraph, handling trailing hyphens cleanly."""
    if not lines:
        return ""
    out = lines[0]
    for nxt in lines[1:]:
        if out.endswith("-") and not out.endswith(" -") and nxt and nxt[0].islower():
            out = out[:-1] + nxt
        else:
            out = f"{out} {nxt}"
    return re.sub(r"[ \t]{2,}", " ", out).strip()


def _assemble_code(lines: list[OCRLine], *, nfc: bool = True) -> str:
    """Preserve relative leading indentation using bounding-box x1 coordinates; no autocorrect."""
    with_box = [ln for ln in lines if ln.bbox is not None and ln.text.strip()]
    if not with_box:
        return "\n".join(normalize_unicode(ln.text, nfc=nfc).rstrip() for ln in lines if ln.text.strip())

    rows = _merge_same_row_lines(with_box)
    # Estimate character width from average (bbox.width / len(text))
    char_widths: list[float] = []
    for ln in with_box:
        t = ln.text.strip()
        if ln.bbox and len(t) >= 3 and ln.bbox.width > 0:
            char_widths.append(ln.bbox.width / len(t))
    char_w = median(char_widths) if char_widths else 8.0
    min_x = min(row[0].bbox.x1 for row in rows if row and row[0].bbox)

    out_lines: list[str] = []
    for row in rows:
        first_box = row[0].bbox
        assert first_box is not None
        indent_chars = max(0, int(round((first_box.x1 - min_x) / max(char_w, 1.0))))
        # Snap noisy 1-char jitter to 0, otherwise keep exact spaces
        if indent_chars == 1:
            indent_chars = 0
        # Reconstruct horizontal gaps within the same code line
        line_str = " " * indent_chars
        prev_x2: float | None = None
        for seg in row:
            seg_txt = normalize_unicode(seg.text, nfc=nfc).strip()
            if not seg_txt:
                continue
            if prev_x2 is not None and seg.bbox is not None:
                gap_spaces = max(1, int(round((seg.bbox.x1 - prev_x2) / max(char_w, 1.0))))
                line_str += " " * min(gap_spaces, 8)
            line_str += seg_txt
            if seg.bbox is not None:
                prev_x2 = seg.bbox.x2
        out_lines.append(line_str.rstrip())
    return "\n".join(out_lines)
