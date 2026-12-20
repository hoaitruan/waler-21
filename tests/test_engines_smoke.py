from PIL import Image, ImageDraw, ImageFont
import pytest

from snaptext.config import AppConfig, ConfigManager
from snaptext.engines.factory import build_default_registry


def _render_sample(text: str) -> Image.Image:
    img = Image.new("RGB", (900, 120), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 32)
    except OSError:
        font = ImageFont.load_default()
    draw.text((30, 35), text, fill=(15, 15, 15), font=font)
    return img


def test_live_engines_smoke():
    cfg = AppConfig()
    cm = ConfigManager()
    reg = build_default_registry(cfg, cm)
    sample = "Tiếng Việt có đầy đủ dấu: ă â đ ê ô ơ ư và English 123"
    img = _render_sample(sample)

    for name in ("ppocr_vi", "vietocr", "tesseract", "winrt"):
        eng = reg.get(name)
        ok, reason = eng.is_available()
        if not ok:
            pytest.skip(f"{name} not available: {reason}")
        res = eng.recognize(img)
        assert res.text.strip(), f"{name} returned empty text"
        print(f"[{name}] ({res.elapsed_ms:.0f} ms, conf={res.mean_confidence:.2f}): {res.text}")
