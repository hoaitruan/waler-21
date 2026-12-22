"""Optional, off-by-default Cloud Vision-LLM engine for hard OCR cases."""

from __future__ import annotations

import base64
import io
import json
import time
import urllib.error
import urllib.request

from PIL import Image

from snaptext.config import AppConfig, ConfigManager
from snaptext.core.models import CaptureMode, OCRLine, OCROptions, OCRResult
from snaptext.core.normalize import normalize_unicode
from snaptext.engines.base import OCREngine


class CloudVisionLLMEngine(OCREngine):
    """OpenAI-compatible Vision-LLM engine. Disabled by default; strictly opt-in."""

    name = "cloud_llm"
    display_name = "Cloud Vision LLM (Opt-in)"
    supports_modes = frozenset(
        {
            CaptureMode.TEXT,
            CaptureMode.JOIN,
            CaptureMode.TABLE_MD,
            CaptureMode.TABLE_TSV,
            CaptureMode.CODE,
            CaptureMode.MATH,
        }
    )
    is_offline = False

    def __init__(self, config: AppConfig, config_manager: ConfigManager) -> None:
        self.config = config
        self.config_manager = config_manager

    def is_available(self) -> tuple[bool, str]:
        if not self.config.cloud_llm.enabled:
            return False, "Disabled by default (enable cloud_llm in Settings)"
        api_key = self.config_manager.get_cloud_api_key(self.config)
        if not api_key:
            return (
                False,
                f"API key not set (set env var {self.config.cloud_llm.api_key_env} or ./data/secrets.json)",
            )
        return True, f"enabled ({self.config.cloud_llm.model})"

    def recognize(self, image: Image.Image, options: OCROptions | None = None) -> OCRResult:
        opts = options or OCROptions()
        ok, reason = self.is_available()
        if not ok:
            raise RuntimeError(reason)

        t0 = time.perf_counter()
        api_key = self.config_manager.get_cloud_api_key(self.config)
        buf = io.BytesIO()
        image.convert("RGB").save(buf, format="PNG")
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")

        prompt = self._prompt_for_mode(opts.mode, opts.join_lines)
        url = self.config.cloud_llm.base_url.rstrip("/") + "/chat/completions"
        payload = {
            "model": self.config.cloud_llm.model,
            "temperature": 0.0,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{b64}"},
                        },
                    ],
                }
            ],
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": "SnapText/0.1",
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.config.cloud_llm.timeout_sec) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
            raise RuntimeError(f"Cloud LLM HTTP {exc.code}: {detail}") from exc

        raw_text = str(data["choices"][0]["message"]["content"]).strip()
        text = normalize_unicode(raw_text, nfc=opts.normalize_nfc)
        lines = [OCRLine(text=ln, confidence=0.95) for ln in text.splitlines() if ln.strip()]
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return OCRResult(
            text=text,
            engine=self.name,
            mode=opts.mode,
            lines=lines,
            elapsed_ms=elapsed_ms,
            mean_confidence=0.95 if text else 0.0,
            metadata={"model": self.config.cloud_llm.model},
        )

    @staticmethod
    def _prompt_for_mode(mode: CaptureMode, join_lines: bool) -> str:
        if mode == CaptureMode.MATH:
            return "Transcribe the mathematical formula in this image as pure LaTeX only. No explanation or delimiters."
        if mode == CaptureMode.TABLE_MD:
            return "Transcribe the table in this image as a Markdown table only. Preserve Vietnamese diacritics accurately."
        if mode == CaptureMode.TABLE_TSV:
            return "Transcribe the table in this image as tab-separated values (TSV) only. Preserve Vietnamese diacritics accurately."
        if mode == CaptureMode.CODE:
            return "Transcribe the source code in this image verbatim, preserving exact indentation and symbols. Output code only."
        if join_lines or mode == CaptureMode.JOIN:
            return "Transcribe all text in this image accurately (especially Vietnamese diacritics), joining wrapped lines within each paragraph. Output text only."
        return "Transcribe all text in this image verbatim, preserving line breaks, paragraphs, and exact Vietnamese diacritics. Output text only."
