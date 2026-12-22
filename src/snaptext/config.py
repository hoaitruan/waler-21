"""Portable relative-path configuration management for SnapText."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


def get_project_root() -> Path:
    """Return the self-contained SnapText project root directory."""
    env_root = os.environ.get("SNAPTEXT_HOME")
    if env_root:
        return Path(env_root).resolve()
    # src/snaptext/config.py -> parents[2] == project root
    return Path(__file__).resolve().parents[2]


@dataclass
class CloudLLMConfig:
    enabled: bool = False
    base_url: str = "https://api.openai.com/v1"
    model: str = "gpt-4o-mini"
    api_key_env: str = "SNAPTEXT_LLM_API_KEY"
    timeout_sec: float = 30.0


@dataclass
class AppConfig:
    """User configuration stored inside ./data/config.json (relative to project root)."""

    hotkey: str = "PrintScreen"
    fallback_hotkey: str = "Ctrl+Shift+T"
    default_engine: str = "ppocr_vi"
    fast_engine: str = "winrt"
    fallback_engine: str = "tesseract"
    default_mode: str = "text"  # text | join | table_md | table_tsv | code | math | barcode
    join_lines: bool = False
    normalize_nfc: bool = True
    auto_preprocess: bool = True
    use_gpu: bool = True
    low_confidence_threshold: float = 0.80
    auto_open_review_on_low_conf: bool = False
    show_toast: bool = True
    toast_duration_ms: int = 3500
    history_limit: int = 200
    idle_unload_sec: int = 300
    tesseract_cmd: str = ""
    tesseract_lang: str = "vie"
    autostart: bool = False
    cloud_llm: CloudLLMConfig = field(default_factory=CloudLLMConfig)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AppConfig:
        cloud_raw = data.get("cloud_llm") or {}
        cloud_cfg = CloudLLMConfig(
            **{k: v for k, v in cloud_raw.items() if k in CloudLLMConfig.__dataclass_fields__}
        )
        valid_keys = set(cls.__dataclass_fields__.keys()) - {"cloud_llm"}
        filtered = {k: v for k, v in data.items() if k in valid_keys}
        return cls(**filtered, cloud_llm=cloud_cfg)


class ConfigManager:
    """Loads and saves AppConfig strictly inside <project_root>/data/."""

    def __init__(self, root: Path | None = None) -> None:
        self.root = (root or get_project_root()).resolve()
        self.data_dir = self.root / "data"
        self.models_dir = self.root / "models"
        self.config_path = self.data_dir / "config.json"
        self.history_db_path = self.data_dir / "history.db"
        self.secrets_path = self.data_dir / "secrets.json"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.models_dir.mkdir(parents=True, exist_ok=True)

    def load(self) -> AppConfig:
        if not self.config_path.exists():
            return AppConfig()
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                return AppConfig()
            return AppConfig.from_dict(raw)
        except (OSError, json.JSONDecodeError):
            return AppConfig()

    def save(self, config: AppConfig) -> Path:
        self.ensure_dirs()
        tmp = self.config_path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(config.to_dict(), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        tmp.replace(self.config_path)
        return self.config_path

    def get_cloud_api_key(self, config: AppConfig) -> str:
        """Read cloud LLM API key from env var or gitignored ./data/secrets.json."""
        env_val = os.environ.get(config.cloud_llm.api_key_env, "").strip()
        if env_val:
            return env_val
        if self.secrets_path.exists():
            try:
                secrets = json.loads(self.secrets_path.read_text(encoding="utf-8"))
                if isinstance(secrets, dict):
                    return str(secrets.get("cloud_llm_api_key", "")).strip()
            except (OSError, json.JSONDecodeError):
                return ""
        return ""
