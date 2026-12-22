import sys
from pathlib import Path

from PIL import Image
import pytest

from waler21.ui.capture import map_logical_rect_to_physical
from waler21.ui.clipboard import build_cf_dib_bytes, copy_image_to_clipboard, copy_text_to_clipboard
from waler21.ui.hotkey import (
    LocalIPCTriggerServer,
    MOD_CONTROL,
    MOD_SHIFT,
    parse_hotkey,
    send_ipc_trigger,
)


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


def test_local_ipc_trigger_roundtrip(tmp_path: Path):
    received: list[str] = []
    srv = LocalIPCTriggerServer(tmp_path, on_command=received.append)
    port = srv.start()
    assert port > 0
    try:
        assert send_ipc_trigger(tmp_path, "capture_pin") is True
        import time

        for _ in range(20):
            if received:
                break
            time.sleep(0.02)
        assert received == ["capture_pin"]
    finally:
        srv.stop()


def test_native_clipboard_dib_encoding_and_copy():
    img = Image.new("RGB", (64, 32), color=(14, 165, 233))
    dib = build_cf_dib_bytes(img)
    # 40-byte BITMAPINFOHEADER + 64 * 32 * 4 BGRA bytes
    assert len(dib) == 40 + (64 * 32 * 4)
    # First pixel (BGRA for RGB 14, 165, 233)
    assert list(dib[40:44]) == [233, 165, 14, 255]
    if sys.platform == "win32":
        import ctypes

        ok_img = copy_image_to_clipboard(img)
        if not ok_img and ctypes.get_last_error() == 5:
            pytest.skip("Sandbox blocks SetClipboardData write access (ERROR_ACCESS_DENIED)")
        assert ok_img is True
        assert copy_text_to_clipboard("waler.21 Tiếng Việt NFC") is True
