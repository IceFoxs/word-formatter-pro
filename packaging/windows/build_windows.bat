@echo off
rem Build Windows installer and portable zip. Requires Python 3.10+.
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_windows.ps1"
if errorlevel 1 (
  echo Build failed.
  exit /b 1
)
endlocal
