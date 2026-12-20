import numpy as np
from PIL import Image

from snaptext.core.preprocess import is_dark_mode, preprocess_image


def test_dark_mode_detection():
    dark = np.full((60, 200, 3), 20, dtype=np.uint8)
    dark[20:40, 20:180] = 240
    assert is_dark_mode(dark) is True

    light = np.full((60, 200, 3), 245, dtype=np.uint8)
    light[20:40, 20:180] = 20
    assert is_dark_mode(light) is False


def test_preprocess_upscales_small_and_inverts_dark():
    img = Image.new("RGB", (100, 30), color=(15, 15, 15))
    out, steps = preprocess_image(img, invert_dark=True, upscale_small=True, add_border=True)
    assert "invert_dark" in steps
    assert "upscale_3x" in steps
    assert "pad_12px" in steps
    assert out.size[0] > 300
    assert out.size[1] > 90
