@echo off
setlocal
title Atlas Search Launcher
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-atlas.ps1"
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
  echo.
  echo [ERROR] Atlas Search did not start. Read the message above.
  pause
)
exit /b %RC%
