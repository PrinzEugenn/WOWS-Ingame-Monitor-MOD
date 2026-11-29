@echo off
title DownBadBattleStats - Live Sync
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Start-Companion.ps1" %*
if errorlevel 1 (
    echo.
    echo [ERROR] Companion exited with code %errorlevel%.
    pause
)
