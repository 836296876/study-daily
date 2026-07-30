@echo off
chcp 65001 >nul
title Daily Paper Scout Notification Test
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\test-notification.ps1"
echo.
pause
