"""Settings dialog for waler.21 portable screen capture & OCR configuration (Tkinter)."""

from __future__ import annotations

import sys
import tkinter as tk
from pathlib import Path
from tkinter import ttk
from typing import Callable

from waler21.config import AppConfig, CloudLLMConfig
from waler21.core.models import CaptureMode
from waler21.core.recorder import AudioSource


def set_windows_autostart(enabled: bool, project_root: Path) -> None:
    """Toggle reversible HKCU Run registry entry for waler.21 on Windows."""
    if sys.platform != "win32":
        return
    import winreg

    key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
        # Clean up legacy SnapText key if present
        try:
            winreg.DeleteValue(key, "SnapText")
        except FileNotFoundError:
            pass

        if enabled:
            pyw = project_root / ".venv" / "Scripts" / "pythonw.exe"
            exe = pyw if pyw.exists() else Path(sys.executable)
            cmd = f'"{exe}" -m waler21'
            winreg.SetValueEx(key, "waler.21", 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(key, "waler.21")
            except FileNotFoundError:
                pass


class SettingsWindow:
    """Configures hotkeys, PrintScreen takeover, capture toolbar, engine/mode, and autostart."""

    def __init__(
        self,
        master: tk.Misc,
        config: AppConfig,
        engine_names: list[str],
        *,
        on_save: Callable[[AppConfig], None],
    ) -> None:
        self._master = master
        self._config = config
        self._engine_names = engine_names
        self._on_save = on_save
        self._win: tk.Toplevel | None = None

    def show(self, current_config: AppConfig) -> None:
        self._config = current_config
        if self._win is not None and self._win.winfo_exists():
            self._win.destroy()

        win = tk.Toplevel(self._master)
        win.title("waler.21 — Settings")
        win.geometry("540x640")
        win.configure(bg="#0f172a", padx=16, pady=12)

        form = tk.Frame(win, bg="#0f172a")
        form.pack(fill="both", expand=True)
        form.columnconfigure(1, weight=1)

        row_i = 0

        def add_entry(label: str, initial: str) -> tk.StringVar:
            nonlocal row_i
            tk.Label(form, text=label, bg="#0f172a", fg="#cbd5e1", font=("Segoe UI", 9), anchor="w").grid(
                row=row_i, column=0, sticky="w", pady=3, padx=(0, 10)
            )
            var = tk.StringVar(master=win, value=initial)
            tk.Entry(
                form,
                textvariable=var,
                bg="#1e293b",
                fg="#f8fafc",
                insertbackground="#38bdf8",
                relief="flat",
            ).grid(row=row_i, column=1, sticky="ew", pady=3, ipady=3)
            row_i += 1
            return var

        def add_combo(label: str, values: list[str], initial: str) -> tk.StringVar:
            nonlocal row_i
            tk.Label(form, text=label, bg="#0f172a", fg="#cbd5e1", font=("Segoe UI", 9), anchor="w").grid(
                row=row_i, column=0, sticky="w", pady=3, padx=(0, 10)
            )
            var = tk.StringVar(master=win, value=initial)
            ttk.Combobox(form, textvariable=var, values=values, state="readonly").grid(
                row=row_i, column=1, sticky="ew", pady=3
            )
            row_i += 1
            return var

        def add_check(label: str, initial: bool) -> tk.BooleanVar:
            nonlocal row_i
            var = tk.BooleanVar(master=win, value=initial)
            tk.Checkbutton(
                form,
                text=label,
                variable=var,
                bg="#0f172a",
                fg="#e2e8f0",
                selectcolor="#1e293b",
                activebackground="#0f172a",
                activeforeground="#ffffff",
                anchor="w",
            ).grid(row=row_i, column=0, columnspan=2, sticky="w", pady=2)
            row_i += 1
            return var

        cfg = current_config
        hk_var = add_entry("Capture Hotkey:", cfg.hotkey)
        img_hk_var = add_entry("Quick Screenshot Hotkey:", cfg.image_hotkey)
        pin_hk_var = add_entry("Pin-to-Screen Hotkey:", cfg.pin_hotkey)
        rec_hk_var = add_entry("Screen Record Start/Stop Hotkey:", cfg.record_hotkey)
        fb_hk_var = add_entry("Fallback Hotkey:", cfg.fallback_hotkey)
        takeover_var = add_check(
            "Replace Windows PrintScreen Snipping Tool (full PrintScreen takeover)",
            cfg.takeover_printscreen,
        )
        action_var = add_combo(
            "On Mouse Release:",
            ["toolbar", "instant_ocr", "instant_image", "instant_pin"],
            cfg.capture_action,
        )
        rec_aud_var = add_combo(
            "Recording Audio Source (system=trong máy, mic=bên ngoài):",
            [a.value for a in AudioSource],
            cfg.record_audio_source,
        )
        rec_fps_var = add_entry("Recording FPS (10–60):", str(cfg.record_fps))
        eng_var = add_combo("Default OCR Engine:", self._engine_names, cfg.default_engine)
        mode_var = add_combo("Default OCR Mode:", [m.value for m in CaptureMode], cfg.default_mode)
        idle_var = add_entry("Auto-unload idle models (sec, 0=keep):", str(cfg.idle_unload_sec))
        low_conf_var = add_entry("Low-confidence threshold (0.1–0.99):", f"{cfg.low_confidence_threshold:.2f}")

        join_var = add_check("Join wrapped lines into paragraphs", cfg.join_lines)
        nfc_var = add_check("Unicode NFC normalization (recommended for Vietnamese)", cfg.normalize_nfc)
        prep_var = add_check("Auto image preprocessing (upscale, contrast, deskew)", cfg.auto_preprocess)
        gpu_var = add_check("Use GPU if available (ONNX Runtime)", cfg.use_gpu)
        autorev_var = add_check("Auto-open Review window on low confidence", cfg.auto_open_review_on_low_conf)
        autostart_var = add_check("Start waler.21 automatically with Windows", cfg.autostart)
        cloud_var = add_check("Enable Cloud Vision LLM (opt-in, off by default)", cfg.cloud_llm.enabled)
        cloud_url_var = add_entry("Cloud API Base URL:", cfg.cloud_llm.base_url)
        cloud_model_var = add_entry("Cloud Model:", cfg.cloud_llm.model)

        def save_clicked() -> None:
            try:
                idle_sec = max(0, min(3600, int(idle_var.get().strip() or "300")))
            except ValueError:
                idle_sec = 300
            try:
                low_c = max(0.10, min(0.99, float(low_conf_var.get().strip() or "0.80")))
            except ValueError:
                low_c = 0.80

            try:
                rec_fps = max(10, min(60, int(rec_fps_var.get().strip() or "24")))
            except ValueError:
                rec_fps = 24

            new_cfg = AppConfig(
                hotkey=hk_var.get().strip() or "PrintScreen",
                image_hotkey=img_hk_var.get().strip() or "Shift+PrintScreen",
                pin_hotkey=pin_hk_var.get().strip() or "Ctrl+PrintScreen",
                record_hotkey=rec_hk_var.get().strip() or "Ctrl+Shift+R",
                fallback_hotkey=fb_hk_var.get().strip() or "Ctrl+Shift+T",
                takeover_printscreen=bool(takeover_var.get()),
                capture_action=action_var.get().strip() or "toolbar",
                record_audio_source=rec_aud_var.get().strip() or "system",
                record_fps=rec_fps,
                default_engine=eng_var.get().strip() or "ppocr_vi",
                fast_engine=cfg.fast_engine,
                fallback_engine=cfg.fallback_engine,
                default_mode=mode_var.get().strip() or "text",
                join_lines=bool(join_var.get()),
                normalize_nfc=bool(nfc_var.get()),
                auto_preprocess=bool(prep_var.get()),
                use_gpu=bool(gpu_var.get()),
                low_confidence_threshold=low_c,
                auto_open_review_on_low_conf=bool(autorev_var.get()),
                show_toast=cfg.show_toast,
                toast_duration_ms=cfg.toast_duration_ms,
                history_limit=cfg.history_limit,
                idle_unload_sec=idle_sec,
                save_captures_dir=cfg.save_captures_dir,
                save_recordings_dir=cfg.save_recordings_dir,
                tesseract_cmd=cfg.tesseract_cmd,
                tesseract_lang=cfg.tesseract_lang,
                autostart=bool(autostart_var.get()),
                cloud_llm=CloudLLMConfig(
                    enabled=bool(cloud_var.get()),
                    base_url=cloud_url_var.get().strip() or "https://api.openai.com/v1",
                    model=cloud_model_var.get().strip() or "gpt-4o-mini",
                    api_key_env=cfg.cloud_llm.api_key_env,
                    timeout_sec=cfg.cloud_llm.timeout_sec,
                ),
            )
            win.destroy()
            self._on_save(new_cfg)

        btns = tk.Frame(win, bg="#0f172a", pady=8)
        btns.pack(fill="x")
        tk.Button(
            btns,
            text="Cancel",
            command=win.destroy,
            bg="#1e293b",
            fg="#f8fafc",
            relief="flat",
            padx=12,
            pady=4,
            cursor="hand2",
        ).pack(side="right")
        tk.Button(
            btns,
            text="Save Settings",
            command=save_clicked,
            bg="#0284c7",
            fg="#ffffff",
            relief="flat",
            padx=14,
            pady=4,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        ).pack(side="right", padx=(0, 8))

        self._win = win
        win.lift()
        win.focus_force()
