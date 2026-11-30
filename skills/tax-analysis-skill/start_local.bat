@echo off
REM ============================================================
REM ASCII-only launcher: cmd mis-parses multi-byte text under LF line endings,
REM so this file stays pure ASCII (run_tests.bat, which does carry Chinese, is
REM pinned to CRLF in .gitattributes; ASCII batch files work with either).
REM ============================================================
cd /d "%~dp0"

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

REM Address and port follow scripts/taxapi/app.py: TAX_BIND default 127.0.0.1,
REM TAX_PORT default 5080. A wildcard bind is not a browsable address,
REM so the probe and the browser still go to loopback in that case.
set HOST=127.0.0.1
if not "%TAX_BIND%"=="" set HOST=%TAX_BIND%
if "%TAX_BIND%"=="0.0.0.0" set HOST=127.0.0.1
if "%TAX_BIND%"=="::" set HOST=127.0.0.1
if "%TAX_BIND%"=="*" set HOST=127.0.0.1
set PORT=5080
if not "%TAX_PORT%"=="" set PORT=%TAX_PORT%

echo.
echo Starting server on http://%HOST%:%PORT% ...

REM If already running, open the browser without starting a second server.
REM ProgressPreference suppresses Invoke-WebRequest progress output.
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue'; try{ if((Invoke-WebRequest -Uri 'http://%HOST%:%PORT%/api/health' -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200){exit 0} }catch{}; exit 1"
if %ERRORLEVEL% equ 0 (
    echo Server is already running. Opening browser.
    start "" http://%HOST%:%PORT%
    goto :done
)

REM Start the server in a separate window; closing that window stops it.
REM taxapi/app.py sets its own console code page, so no nested cmd /k is needed.
REM Set TAX_BIND to listen on another interface; the browser URL below follows it.
start "tax-analysis-skill server" python scripts\taxapi\app.py

REM Wait for the port before opening the browser.
REM Each failed probe can take about 1.5 seconds; 40 probes allow about 1 minute.
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue'; $ok=$false; for($i=0;$i -lt 40;$i++){ try{ if((Invoke-WebRequest -Uri 'http://%HOST%:%PORT%/api/health' -UseBasicParsing -TimeoutSec 1).StatusCode -eq 200){$ok=$true; break} }catch{}; Start-Sleep -Milliseconds 500 }; if($ok){exit 0}else{exit 1}"
if %ERRORLEVEL% neq 0 (
    echo.
    echo [WARNING] Server did not become ready within about 1 minute. Opening browser anyway.
    echo         Check the "tax-analysis-skill server" window for errors.
    echo.
)

start "" http://%HOST%:%PORT%

:done
echo.
echo Server is running in the separate "tax-analysis-skill server" window.
echo To stop it, close that window.
echo.
pause
