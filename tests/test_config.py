from pathlib import Path

from waler21.config import AppConfig, ConfigManager


def test_default_config_values():
    cfg = AppConfig()
    assert cfg.hotkey == "PrintScreen"
    assert cfg.image_hotkey == "Shift+PrintScreen"
    assert cfg.pin_hotkey == "Ctrl+PrintScreen"
    assert cfg.takeover_printscreen is True
    assert cfg.capture_action == "toolbar"
    assert cfg.fallback_hotkey == "Ctrl+Shift+T"
    assert cfg.normalize_nfc is True
    assert cfg.cloud_llm.enabled is False


def test_config_roundtrip_portable_relative(tmp_path: Path):
    mgr = ConfigManager(root=tmp_path)
    cfg = AppConfig(hotkey="Ctrl+Shift+S", join_lines=True, default_engine="vietocr")
    saved = mgr.save(cfg)
    assert saved == tmp_path / "data" / "config.json"

    loaded = mgr.load()
    assert loaded.hotkey == "Ctrl+Shift+S"
    assert loaded.join_lines is True
    assert loaded.default_engine == "vietocr"
    assert loaded.cloud_llm.enabled is False


def test_config_corrupt_json_falls_back_to_defaults(tmp_path: Path):
    mgr = ConfigManager(root=tmp_path)
    mgr.ensure_dirs()
    mgr.config_path.write_text("{broken json", encoding="utf-8")
    loaded = mgr.load()
    assert loaded.hotkey == "PrintScreen"


def test_cloud_api_key_from_env_and_secrets(tmp_path: Path, monkeypatch):
    mgr = ConfigManager(root=tmp_path)
    cfg = AppConfig()
    monkeypatch.delenv("WALER21_LLM_API_KEY", raising=False)
    monkeypatch.delenv("SNAPTEXT_LLM_API_KEY", raising=False)
    assert mgr.get_cloud_api_key(cfg) == ""

    mgr.ensure_dirs()
    mgr.secrets_path.write_text('{"cloud_llm_api_key": "secret-file-key"}', encoding="utf-8")
    assert mgr.get_cloud_api_key(cfg) == "secret-file-key"

    monkeypatch.setenv("WALER21_LLM_API_KEY", "env-key-wins")
    assert mgr.get_cloud_api_key(cfg) == "env-key-wins"
