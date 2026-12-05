@echo off
title LUMINA Native Desktop App
cd /d "%~dp0"

if exist ".venv\Scripts\activate.bat" (
    call .venv\Scripts\activate.bat
    python tray_app.py %*
) else if exist "venv\Scripts\activate.bat" (
    call venv\Scripts\activate.bat
    python tray_app.py %*
) else if exist "dist\LUMINA\LUMINA.exe" (
    start "" "dist\LUMINA\LUMINA.exe" %*
) else (
    python tray_app.py %*
)
pause
