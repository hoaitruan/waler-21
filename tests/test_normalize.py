import unicodedata

from snaptext.core.models import BBox, CaptureMode, OCRLine
from snaptext.core.normalize import assemble_text, normalize_unicode


def test_vietnamese_nfc_normalization():
    # Decomposed NFD string for "Tiếng Việt đẹp tuyệt vời"
    original = "Tiếng Việt đẹp tuyệt vời"
    nfd = unicodedata.normalize("NFD", original)
    assert nfd != original
    out = normalize_unicode(nfd, nfc=True)
    assert out == original
    assert unicodedata.is_normalized("NFC", out)


def test_paragraph_preservation_and_join_lines():
    lines = [
        OCRLine(text="Dòng đầu tiên của", bbox=BBox(10, 10, 200, 30)),
        OCRLine(text="đoạn văn thứ nhất.", bbox=BBox(10, 36, 200, 56)),
        # Large gap -> new paragraph
        OCRLine(text="Đoạn văn thứ hai.", bbox=BBox(10, 95, 200, 115)),
    ]
    preserved = assemble_text(lines, mode=CaptureMode.TEXT, join_lines=False)
    assert preserved == "Dòng đầu tiên của\nđoạn văn thứ nhất.\n\nĐoạn văn thứ hai."

    joined = assemble_text(lines, mode=CaptureMode.JOIN, join_lines=True)
    assert joined == "Dòng đầu tiên của đoạn văn thứ nhất.\n\nĐoạn văn thứ hai."


def test_same_row_segments_merge_left_to_right():
    lines = [
        OCRLine(text="phải", bbox=BBox(120, 12, 180, 32)),
        OCRLine(text="Bên", bbox=BBox(10, 10, 60, 30)),
    ]
    assert assemble_text(lines) == "Bên phải"


def test_code_mode_preserves_indentation():
    lines = [
        OCRLine(text="def hello():", bbox=BBox(10, 10, 130, 28)),
        OCRLine(text="return 42", bbox=BBox(50, 35, 140, 53)),
    ]
    code = assemble_text(lines, mode=CaptureMode.CODE)
    out_lines = code.splitlines()
    assert out_lines[0] == "def hello():"
    assert out_lines[1].startswith("    return 42")
