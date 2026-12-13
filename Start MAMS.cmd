@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo MAMS Python environment is missing. See DEVELOPMENT_SETUP.md.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" "infrastructure\start_local.py" %*
if errorlevel 1 (
  pause
  exit /b 1
)
