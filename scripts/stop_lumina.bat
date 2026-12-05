@echo off
rem Asks the running LUMINA to exit, so the strip goes dark and the settings are saved.
rem The request waits up to 15 seconds. Only then is LUMINA.exe closed by force.
setlocal
cd /d "%~dp0\.."

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" tray_app.py --stop
) else if exist "dist\LUMINA\LUMINA.exe" (
    start "" /wait "dist\LUMINA\LUMINA.exe" --stop
) else (
    goto force
)
if not errorlevel 1 exit /b 0

:force
echo LUMINA did not stop on request. Forcing LUMINA.exe to close; the strip may stay lit.
taskkill /f /im LUMINA.exe 2>nul
exit /b 0
