@echo off
setlocal
cd /d "%~dp0\.."

echo =======================================================
echo [1/2] Building and verifying LUMINA executable...
echo =======================================================
call "%~dp0build_windows.bat"
if errorlevel 1 (
    echo [ERROR] Build failed! Aborting installer generation.
    exit /b 1
)

echo.
echo =======================================================
echo [2/2] Compiling Inno Setup installer...
echo =======================================================

set "ISCC="
where iscc.exe >nul 2>&1
if not errorlevel 1 (
    set "ISCC=iscc.exe"
) else if exist "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" (
    set "ISCC=C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
) else if exist "C:\Program Files\Inno Setup 6\ISCC.exe" (
    set "ISCC=C:\Program Files\Inno Setup 6\ISCC.exe"
) else if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" (
    set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
)

if "%ISCC%"=="" (
    echo [NOTICE] Inno Setup compiler ^(ISCC.exe^) was not found on PATH.
    echo To build release\LUMINA_Setup.exe, install Inno Setup via:
    echo     winget install JRSoftware.InnoSetup
    echo or download from: https://jrsoftware.org/isdl.php
    echo The standalone distribution is ready in: dist\LUMINA\
    exit /b 0
)

echo Using Inno Setup compiler: "%ISCC%"
"%ISCC%" "scripts\installer.iss"
if errorlevel 1 (
    echo [ERROR] Inno Setup compilation failed!
    exit /b 1
)

echo.
echo =======================================================
echo LUMINA Installer created: release\LUMINA_Setup.exe
echo =======================================================
exit /b 0

