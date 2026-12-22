"""Settings dialog for SnapText portable configuration."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from snaptext.config import AppConfig, CloudLLMConfig
from snaptext.core.models import CaptureMode


def set_windows_autostart(enabled: bool, project_root: Path) -> None:
    """Toggle reversible HKCU Run registry entry for SnapText on Windows."""
    if sys.platform != "win32":
        return
    import winreg

    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            pyw = project_root / ".venv" / "Scripts" / "pythonw.exe"
            exe = pyw if pyw.exists() else Path(sys.executable)
            cmd = f'"{exe}" -m snaptext'
            winreg.SetValueEx(key, "SnapText", 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(key, "SnapText")
            except FileNotFoundError:
                pass


class SettingsWindow(QDialog):
    """Configures hotkeys, default engine/mode, preprocessing, autostart, and opt-in cloud LLM."""

    settings_saved = Signal(object)  # AppConfig

    def __init__(self, config: AppConfig, engine_names: list[str]) -> None:
        super().__init__()
        self.setWindowTitle("SnapText — Settings")
        self.resize(480, 440)
        self._config = config

        root = QVBoxLayout(self)
        form = QFormLayout()

        self._hotkey = QLineEdit(config.hotkey)
        form.addRow("Primary Hotkey:", self._hotkey)

        self._fallback_hotkey = QLineEdit(config.fallback_hotkey)
        form.addRow("Fallback Hotkey:", self._fallback_hotkey)

        self._engine = QComboBox()
        self._engine.addItems(engine_names)
        idx = self._engine.findText(config.default_engine)
        if idx >= 0:
            self._engine.setCurrentIndex(idx)
        form.addRow("Default Engine:", self._engine)

        self._mode = QComboBox()
        for m in CaptureMode:
            self._mode.addItem(m.value, m.value)
        m_idx = self._mode.findData(config.default_mode)
        if m_idx >= 0:
            self._mode.setCurrentIndex(m_idx)
        form.addRow("Default Mode:", self._mode)

        self._join_lines = QCheckBox("Join wrapped lines into paragraphs")
        self._join_lines.setChecked(config.join_lines)
        form.addRow("", self._join_lines)

        self._nfc = QCheckBox("Unicode NFC normalization (recommended for Vietnamese)")
        self._nfc.setChecked(config.normalize_nfc)
        form.addRow("", self._nfc)

        self._preprocess = QCheckBox("Auto image preprocessing (upscale, contrast, deskew)")
        self._preprocess.setChecked(config.auto_preprocess)
        form.addRow("", self._preprocess)

        self._gpu = QCheckBox("Use GPU if available (ONNX Runtime)")
        self._gpu.setChecked(config.use_gpu)
        form.addRow("", self._gpu)

        self._idle_unload = QSpinBox()
        self._idle_unload.setRange(0, 3600)
        self._idle_unload.setSingleStep(60)
        self._idle_unload.setSuffix(" s (0 = keep warm)")
        self._idle_unload.setValue(config.idle_unload_sec)
        form.addRow("Auto-unload idle models:", self._idle_unload)

        self._low_conf = QDoubleSpinBox()
        self._low_conf.setRange(0.1, 0.99)
        self._low_conf.setSingleStep(0.05)
        self._low_conf.setValue(config.low_confidence_threshold)
        form.addRow("Low-confidence threshold:", self._low_conf)

        self._auto_review = QCheckBox("Auto-open Review window on low confidence")
        self._auto_review.setChecked(config.auto_open_review_on_low_conf)
        form.addRow("", self._auto_review)

        self._autostart = QCheckBox("Start SnapText automatically with Windows")
        self._autostart.setChecked(config.autostart)
        form.addRow("", self._autostart)

        self._cloud_enabled = QCheckBox("Enable Cloud Vision LLM (opt-in, off by default)")
        self._cloud_enabled.setChecked(config.cloud_llm.enabled)
        form.addRow("", self._cloud_enabled)

        self._cloud_url = QLineEdit(config.cloud_llm.base_url)
        form.addRow("Cloud API Base URL:", self._cloud_url)

        self._cloud_model = QLineEdit(config.cloud_llm.model)
        form.addRow("Cloud Model:", self._cloud_model)

        root.addLayout(form)

        btns = QHBoxLayout()
        btns.addStretch(1)
        save_btn = QPushButton("Save")
        save_btn.clicked.connect(self._on_save)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btns.addWidget(save_btn)
        btns.addWidget(cancel_btn)
        root.addLayout(btns)

    def _on_save(self) -> None:
        new_cfg = AppConfig(
            hotkey=self._hotkey.text().strip() or "PrintScreen",
            fallback_hotkey=self._fallback_hotkey.text().strip() or "Ctrl+Shift+T",
            default_engine=self._engine.currentText(),
            fast_engine=self._config.fast_engine,
            fallback_engine=self._config.fallback_engine,
            default_mode=str(self._mode.currentData()),
            join_lines=self._join_lines.isChecked(),
            normalize_nfc=self._nfc.isChecked(),
            auto_preprocess=self._preprocess.isChecked(),
            use_gpu=self._gpu.isChecked(),
            low_confidence_threshold=float(self._low_conf.value()),
            auto_open_review_on_low_conf=self._auto_review.isChecked(),
            show_toast=self._config.show_toast,
            toast_duration_ms=self._config.toast_duration_ms,
            history_limit=self._config.history_limit,
            idle_unload_sec=int(self._idle_unload.value()),
            tesseract_cmd=self._config.tesseract_cmd,
            tesseract_lang=self._config.tesseract_lang,
            autostart=self._autostart.isChecked(),
            cloud_llm=CloudLLMConfig(
                enabled=self._cloud_enabled.isChecked(),
                base_url=self._cloud_url.text().strip() or "https://api.openai.com/v1",
                model=self._cloud_model.text().strip() or "gpt-4o-mini",
                api_key_env=self._config.cloud_llm.api_key_env,
                timeout_sec=self._config.cloud_llm.timeout_sec,
            ),
        )
        self.settings_saved.emit(new_cfg)
        self.accept()
