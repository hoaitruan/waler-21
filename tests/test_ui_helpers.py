import pytest

from snaptext.ui.capture import map_logical_rect_to_physical
from snaptext.ui.hotkey import MOD_CONTROL, MOD_SHIFT, parse_hotkey


def test_parse_hotkey_printscreen_and_combos():
    mods, vk = parse_hotkey("PrintScreen")
    assert mods == 0
    assert vk == 0x2C

    mods2, vk2 = parse_hotkey("PRTS")
    assert (mods2, vk2) == (0, 0x2C)

    mods3, vk3 = parse_hotkey("Ctrl+Shift+T")
    assert mods3 == (MOD_CONTROL | MOD_SHIFT)
    assert vk3 == ord("T")

    with pytest.raises(ValueError):
        parse_hotkey("Ctrl+Shift")


@pytest.mark.parametrize("dpr", [1.0, 1.25, 1.5, 2.0])
def test_hidpi_multimonitor_coordinate_mapping(dpr: float):
    # Secondary monitor placed to the left of primary: virtual origin (-1920, 0)
    x1, y1, x2, y2 = map_logical_rect_to_physical(
        logical_rect=(-1820, 100, 200, 80),
        virtual_origin=(-1920, 0),
        dpr=dpr,
        image_size=(int(3840 * dpr), int(1080 * dpr)),
    )
    assert x1 == int(round(100 * dpr))
    assert y1 == int(round(100 * dpr))
    assert x2 == int(round(300 * dpr))
    assert y2 == int(round(180 * dpr))
