import time

from PIL import Image

from snaptext.config import AppConfig, ConfigManager
from snaptext.core.models import CaptureMode, OCRLine, OCROptions, OCRResult, OCRWord
from snaptext.engines.base import EngineRegistry, OCREngine
from snaptext.worker.service import OCRWorker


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


def test_worker_idle_unload_and_prepare(tmp_path):
    cm = ConfigManager(root=tmp_path)
    cfg = AppConfig(default_engine="dummy", idle_unload_sec=1)
    worker = OCRWorker(cfg, cm)
    worker.registry = EngineRegistry()
    worker.registry.register("dummy", DummyEngine)

    worker.start(warmup_default=True)
    worker._started.wait(timeout=2.0)
    assert worker._is_warm is True

    # Wait past 1s idle timeout -> models auto-unload
    time.sleep(1.3)
    assert worker._is_warm is False
    assert worker.registry._instances == {}

    # Trigger background prepare (like pressing PrintScreen before mouse release)
    worker.prepare()
    time.sleep(0.2)
    assert worker._is_warm is True
    worker.stop()
