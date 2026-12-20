@echo off
cd /d "%~dp0"
if exist "runtime\python\pythonw.exe" (
  start "" "runtime\python\pythonw.exe" "app.py" %*
  exit /b 0
)
where pythonw >nul 2>nul
if errorlevel 1 (
  echo [ERROR] No bundled runtime found ^(runtime\python\pythonw.exe^) and pythonw is not in PATH.
  echo Use the full release zip with runtime\, or install Python 3.11 x64 and add it to PATH.
  pause
  exit /b 1
)
start "" pythonw "app.py" %*
