"""Geometric table reconstruction from OCR bounding boxes into TSV or Markdown."""

from __future__ import annotations

from statistics import median

from snaptext.core.models import CaptureMode, OCRLine
from snaptext.core.normalize import normalize_unicode


def _cluster_rows(lines: list[OCRLine]) -> list[list[OCRLine]]:
    with_box = [ln for ln in lines if ln.bbox is not None and ln.text.strip()]
    if not with_box:
        return [[ln] for ln in lines if ln.text.strip()]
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


def _cluster_columns(rows: list[list[OCRLine]]) -> list[list[str]]:
    """Align row items into column slots using x1 clustering."""
    all_items = [ln for row in rows for ln in row if ln.bbox is not None]
    if not all_items:
        return [[ln.text.strip() for ln in row] for row in rows]

    heights = [ln.bbox.height for ln in all_items if ln.bbox and ln.bbox.height > 0]
    col_tol = max(18.0, (median(heights) if heights else 20.0) * 1.4)

    # Find column anchor x1 positions
    x1s = sorted(ln.bbox.x1 for ln in all_items if ln.bbox is not None)
    anchors: list[float] = []
    for x in x1s:
        if not anchors or abs(x - anchors[-1]) > col_tol:
            anchors.append(x)
        else:
            anchors[-1] = (anchors[-1] + x) / 2.0

    grid: list[list[str]] = []
    num_cols = max(1, len(anchors))
    for row in rows:
        cells = [""] * num_cols
        for ln in row:
            if ln.bbox is None:
                continue
            col_idx = min(range(num_cols), key=lambda i: abs(ln.bbox.x1 - anchors[i]))
            txt = ln.text.strip()
            if cells[col_idx]:
                cells[col_idx] = f"{cells[col_idx]} {txt}"
            else:
                cells[col_idx] = txt
        grid.append(cells)

    # Drop completely empty columns
    non_empty_cols = [
        c for c in range(num_cols) if any(row[c].strip() for row in grid)
    ]
    if not non_empty_cols:
        return []
    return [[row[c] for c in non_empty_cols] for row in grid]


def format_table(
    lines: list[OCRLine],
    *,
    mode: CaptureMode = CaptureMode.TABLE_MD,
    nfc: bool = True,
) -> str:
    """Convert OCR lines with bounding boxes into Markdown table or TSV."""
    if not lines:
        return ""
    rows = _cluster_rows(lines)
    grid = _cluster_columns(rows)
    if not grid:
        return ""

    clean_grid = [
        [normalize_unicode(cell, nfc=nfc).strip() for cell in row]
        for row in grid
    ]

    if mode == CaptureMode.TABLE_TSV:
        return "\n".join("\t".join(row) for row in clean_grid)

    # Markdown table
    def esc(val: str) -> str:
        return val.replace("|", "\\|").replace("\n", " ")

    header = clean_grid[0]
    body = clean_grid[1:] if len(clean_grid) > 1 else []
    out = [
        "| " + " | ".join(esc(c) for c in header) + " |",
        "| " + " | ".join("---" for _ in header) + " |",
    ]
    for row in body:
        out.append("| " + " | ".join(esc(c) for c in row) + " |")
    return "\n".join(out)
