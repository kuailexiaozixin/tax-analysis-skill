@echo off
REM ============================================================
REM ASCII-only launcher: cmd mis-parses multi-byte text under LF line endings,
REM so this file stays pure ASCII (run_tests.bat, which does carry Chinese, is
REM pinned to CRLF in .gitattributes; ASCII batch files work with either).
REM
REM 3.64.0: moved here from the repo root (scripts/taxweb/start_local.bat) per
REM the merge request. It lives in the package but still runs from the repo root
REM (cd below), so requirements.txt and scripts/taxweb/shell.py resolve exactly
REM as they did when the file sat at the root. It only does the dependency
REM preflight and dispatch; starting the server and opening the pywebview native
REM window are all in shell.py (TAX_BIND/TAX_PORT, wildcard fold, port retry,
REM readiness probe, reuse-if-running) so there is one code path, not two.
REM ============================================================
cd /d "%~dp0..\.."

echo ============================================
echo  Tax Policy Search Engine - Local
echo ============================================
echo.

echo Checking Python...
where python >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo [ERROR] Python not found. Install Python 3 first.
    pause
    exit /b 1
)

echo Checking dependencies...
python -c "import fastapi,fasthtml,typer,fastmcp,webview,requests" >nul 2>&1
if %ERRORLEVEL% equ 0 goto :deps_ready
echo Installing dependencies (first run only)...
python -m pip install -r requirements.txt -q
if %ERRORLEVEL% neq 0 (
    echo [ERROR] Dependency install failed - offline or pip broken?
    echo         Fix it manually:  python -m pip install -r requirements.txt
    pause
    exit /b 1
)
python -c "import fastapi,fasthtml,typer,fastmcp,webview,requests" >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo [ERROR] pip reported success but dependencies are still not importable.
    echo         Probably multiple Python installs; check: where python
    pause
    exit /b 1
)
:deps_ready

echo.
echo Starting server + native window (shell.py opens pywebview on loopback)...
REM shell.py picks host and port (TAX_BIND default 127.0.0.1, TAX_PORT default
REM 5080; a wildcard bind is folded back to loopback for the window; if the port
REM is busy it moves to the next free one), starts uvicorn in a daemon thread,
REM waits for /api/health, then opens the pywebview window. If a server is
REM already answering it reuses it instead of starting a second one.
REM Set SERVER_ONLY=1 (or pass --no-window) to run the service without a window.
python scripts\taxweb\shell.py
if %ERRORLEVEL% neq 0 (
    echo.
    echo [WARNING] The shell exited with an error. For the real message run it directly:
    echo           python scripts\taxweb\shell.py
    echo.
    pause
    exit /b 1
)
