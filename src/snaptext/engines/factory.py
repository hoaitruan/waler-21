"""Builds a pluggable EngineRegistry from portable AppConfig."""

from __future__ import annotations

from snaptext.config import AppConfig, ConfigManager
from snaptext.core.model_manager import ModelManager
from snaptext.engines.barcode_engine import BarcodeEngine
from snaptext.engines.base import EngineRegistry
from snaptext.engines.cloud_llm import CloudVisionLLMEngine
from snaptext.engines.detector_onnx import DBNetDetector
from snaptext.engines.math_latex import MathLatexOnnxEngine
from snaptext.engines.ppocr_vi_onnx import PPOCRViOnnxEngine
from snaptext.engines.tesseract_ocr import TesseractOCREngine
from snaptext.engines.vietocr_onnx import VietOCROnnxEngine
from snaptext.engines.winrt_ocr import WinRTOCREngine


def build_default_registry(
    config: AppConfig,
    config_manager: ConfigManager,
    model_manager: ModelManager | None = None,
) -> EngineRegistry:
    """Register all OCR and specialized engines using a shared ONNX detector."""
    mm = model_manager or ModelManager(root=config_manager.root)
    shared_det_path = mm.resolve_file("det/ppocrv5_det.onnx")
    shared_det = DBNetDetector(shared_det_path, use_gpu=config.use_gpu)

    reg = EngineRegistry()
    reg.register(
        "ppocr_vi",
        lambda: PPOCRViOnnxEngine(mm, use_gpu=config.use_gpu, shared_detector=shared_det),
    )
    reg.register(
        "vietocr",
        lambda: VietOCROnnxEngine(mm, use_gpu=config.use_gpu, shared_detector=shared_det),
    )
    reg.register("winrt", lambda: WinRTOCREngine())
    reg.register(
        "tesseract",
        lambda: TesseractOCREngine(
            mm, tesseract_cmd=config.tesseract_cmd, lang=config.tesseract_lang
        ),
    )
    reg.register("barcode", lambda: BarcodeEngine())
    reg.register("math_latex", lambda: MathLatexOnnxEngine(mm, use_gpu=config.use_gpu))
    reg.register("cloud_llm", lambda: CloudVisionLLMEngine(config, config_manager))
    return reg
