@echo off
setlocal
cd /d "%~dp0\.."

call "%~dp0stop_lumina.bat"

echo =======================================================
echo [1/3] Running pytest test suite...
echo =======================================================
.venv\Scripts\python -m pytest -q
if errorlevel 1 (
    echo [ERROR] Tests failed! Aborting build.
    exit /b 1
)

echo.
echo =======================================================
echo [2/3] Building LUMINA Windows distribution...
echo =======================================================
.venv\Scripts\python -m PyInstaller --clean -y lumina.spec
if errorlevel 1 (
    echo [ERROR] PyInstaller build failed!
    exit /b 1
)

echo.
echo =======================================================
echo [3/3] LUMINA build succeeded: dist\LUMINA\LUMINA.exe
echo =======================================================
exit /b 0

