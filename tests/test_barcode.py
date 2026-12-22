from PIL import Image
import zxingcpp

from waler21.core.models import CaptureMode
from waler21.engines.barcode_engine import BarcodeEngine


def test_barcode_roundtrip_qr():
    qr = zxingcpp.create_barcode("https://waler21.local/vi", zxingcpp.BarcodeFormat.QRCode)
    arr = zxingcpp.write_barcode_to_image(qr, scale=4)
    img = Image.fromarray(arr).convert("RGB")

    eng = BarcodeEngine()
    ok, _ = eng.is_available()
    assert ok is True
    res = eng.recognize(img)
    assert res.mode == CaptureMode.BARCODE
    assert res.text == "https://waler21.local/vi"
