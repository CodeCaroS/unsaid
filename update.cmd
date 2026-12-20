@echo off
rem Double-click: pull, rebuild and restart unsaid. The queue is kept. See scripts\update.ps1.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\update.ps1" %*
echo.
pause
