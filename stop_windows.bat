@echo off
title Stop LUMINA
echo Stopping LUMINA background visualizer...
call "%~dp0scripts\stop_lumina.bat"
echo Done!
timeout /t 2 >nul
