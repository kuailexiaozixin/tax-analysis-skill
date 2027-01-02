@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
if exist "%~dp0.venv\Scripts\python.exe" (
  "%~dp0.venv\Scripts\python.exe" "%~dp0launcher.py" %*
) else (
  where python >nul 2>nul || (echo Python 3.11+ not found. Install: https://www.python.org/downloads/ & exit /b 1)
  python "%~dp0launcher.py" %*
)
