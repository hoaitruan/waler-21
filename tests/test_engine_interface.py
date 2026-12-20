from PIL import Image

from snaptext.core.models import CaptureMode, OCRLine, OCROptions, OCRResult, OCRWord
from snaptext.engines.base import EngineRegistry, OCREngine


class DummyEngine(OCREngine):
    name = "dummy"
    display_name = "Dummy Test Engine"
    supports_modes = frozenset({CaptureMode.TEXT, CaptureMode.CODE})

    def is_available(self) -> tuple[bool, str]:
        return True, "ok"

    def recognize(self, image: Image.Image, options: OCROptions | None = None) -> OCRResult:
        return OCRResult(
            text="Xin chào",
            engine=self.name,
            mode=(options.mode if options else CaptureMode.TEXT),
            lines=[
                OCRLine(
                    text="Xin chào",
                    confidence=0.75,
                    words=[
                        OCRWord(text="Xin", confidence=0.95),
                        OCRWord(text="chào", confidence=0.60),
                    ],
                )
            ],
            mean_confidence=0.775,
        )


def test_registry_register_get_and_low_confidence():
    reg = EngineRegistry()
    reg.register("dummy", DummyEngine)
    assert reg.names() == ["dummy"]
    assert reg.list_status() == {"dummy": (True, "ok")}

    eng = reg.get("dummy")
    img = Image.new("RGB", (100, 40), color="white")
    res = eng.recognize(img)
    assert res.text == "Xin chào"
    low = res.low_confidence_words(threshold=0.80)
    assert [w.text for w in low] == ["chào"]
