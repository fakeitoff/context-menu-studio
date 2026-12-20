@echo off
cd /d "%~dp0"

:: ---- 提权：确保以管理员身份运行 ----
net session >nul 2>nul
if %errorlevel% neq 0 (
  echo Requesting administrator privileges...
  if "%~1"=="" (
    powershell -NoProfile -Command "Start-Process '%~f0' -Verb RunAs"
  ) else (
    powershell -NoProfile -Command "Start-Process '%~f0' -ArgumentList '%*' -Verb RunAs"
  )
  exit /b 0
)

:: ---- 管理员模式下查找 Python 并启动 ----
if exist "runtime\python\pythonw.exe" (
  start "" "runtime\python\pythonw.exe" "app.py" %*
  exit /b 0
)

where pythonw >nul 2>nul
if errorlevel 1 (
  echo [ERROR] No bundled runtime found and pythonw is not in PATH.
  echo Use the full release zip with runtime\, or install Python 3.11 x64.
  pause
  exit /b 1
)
start "" pythonw "app.py" %*
