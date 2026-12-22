"""Builds a pluggable EngineRegistry from portable AppConfig with lazy imports."""

from __future__ import annotations

from typing import TYPE_CHECKING

from snaptext.config import AppConfig, ConfigManager
from snaptext.core.model_manager import ModelManager
from snaptext.engines.base import EngineRegistry

if TYPE_CHECKING:
    from snaptext.engines.detector_onnx import DBNetDetector


def build_default_registry(
    config: AppConfig,
    config_manager: ConfigManager,
    model_manager: ModelManager | None = None,
) -> EngineRegistry:
    """Register all OCR and specialized engines lazily so unused backends cost zero RAM/startup."""
    mm = model_manager or ModelManager(root=config_manager.root)
    shared_det_holder: list[DBNetDetector] = []

    def get_shared_detector() -> DBNetDetector:
        if not shared_det_holder:
            from snaptext.engines.detector_onnx import DBNetDetector

            shared_det_path = mm.resolve_file("det/ppocrv5_det.onnx")
            shared_det_holder.append(DBNetDetector(shared_det_path, use_gpu=config.use_gpu))
        return shared_det_holder[0]

    def make_ppocr_vi():
        from snaptext.engines.ppocr_vi_onnx import PPOCRViOnnxEngine

        return PPOCRViOnnxEngine(mm, use_gpu=config.use_gpu, shared_detector=get_shared_detector)

    def make_vietocr():
        from snaptext.engines.vietocr_onnx import VietOCROnnxEngine

        return VietOCROnnxEngine(mm, use_gpu=config.use_gpu, shared_detector=get_shared_detector)

    def make_winrt():
        from snaptext.engines.winrt_ocr import WinRTOCREngine

        return WinRTOCREngine()

    def make_tesseract():
        from snaptext.engines.tesseract_ocr import TesseractOCREngine

        return TesseractOCREngine(
            mm, tesseract_cmd=config.tesseract_cmd, lang=config.tesseract_lang
        )

    def make_barcode():
        from snaptext.engines.barcode_engine import BarcodeEngine

        return BarcodeEngine()

    def make_math_latex():
        from snaptext.engines.math_latex import MathLatexOnnxEngine

        return MathLatexOnnxEngine(mm, use_gpu=config.use_gpu)

    def make_cloud_llm():
        from snaptext.engines.cloud_llm import CloudVisionLLMEngine

        return CloudVisionLLMEngine(config, config_manager)

    reg = EngineRegistry()
    reg.register("ppocr_vi", make_ppocr_vi)
    reg.register("vietocr", make_vietocr)
    reg.register("winrt", make_winrt)
    reg.register("tesseract", make_tesseract)
    reg.register("barcode", make_barcode)
    reg.register("math_latex", make_math_latex)
    reg.register("cloud_llm", make_cloud_llm)
    return reg
