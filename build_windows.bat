@echo off
cd /d "%~dp0"
python -m PyInstaller --noconfirm --clean --onefile --windowed --noupx --name R2_Tool r2gui.py
exit /b %errorlevel%
