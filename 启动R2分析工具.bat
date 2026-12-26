@echo off
cd /d "%~dp0"
start "" ".venv\Scripts\pythonw.exe" r2gui.py %*
