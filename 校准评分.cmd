@echo off
chcp 65001 >nul
title Daily Paper Scout Score Calibration
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\calibrate.ps1"
echo.
pause
