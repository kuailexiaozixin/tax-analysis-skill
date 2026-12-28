@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
if exist "%~dp0.venv\Scripts\pythonw.exe" (
  start "" /B "%~dp0.venv\Scripts\pythonw.exe" "%~dp0launcher.py" %*
) else (
  where pythonw >nul 2>nul || (echo Python 3.11+ not found. Install: https://www.python.org/downloads/ & exit /b 1)
  start "" /B pythonw "%~dp0launcher.py" %*
)
