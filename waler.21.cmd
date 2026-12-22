@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup.ps1"
)
start "" "%~dp0.venv\Scripts\pythonw.exe" -m waler21
