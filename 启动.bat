@echo off
cd /d "%~dp0"
where pythonw >nul 2>nul
if errorlevel 1 (
  echo [ERROR] pythonw not found. Please install Python 3.11 and add it to PATH.
  pause
  exit /b 1
)
start "" pythonw app.py %*
