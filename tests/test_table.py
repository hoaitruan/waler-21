from snaptext.core.models import BBox, CaptureMode, OCRLine
from snaptext.core.table import format_table


def test_format_table_markdown_and_tsv():
    lines = [
        OCRLine(text="Tên", bbox=BBox(10, 10, 60, 30)),
        OCRLine(text="Điểm", bbox=BBox(150, 10, 210, 30)),
        OCRLine(text="Nguyễn An", bbox=BBox(10, 45, 110, 65)),
        OCRLine(text="9.5", bbox=BBox(152, 45, 190, 65)),
    ]
    md = format_table(lines, mode=CaptureMode.TABLE_MD)
    assert "| Tên | Điểm |" in md
    assert "| --- | --- |" in md
    assert "| Nguyễn An | 9.5 |" in md

    tsv = format_table(lines, mode=CaptureMode.TABLE_TSV)
    assert tsv == "Tên\tĐiểm\nNguyễn An\t9.5"
