@echo off
chcp 65001 >nul
title MT5 Live Price Stream - Launcher

set "PROJECT_DIR=%~dp0.."
if exist "%~dp0..\run.py" (
    for %%I in ("%~dp0..") do set "PROJECT_DIR=%%~fI"
)
set "MT5_EXE=C:\Program Files\MetaTrader 5\terminal64.exe"
set "CHROME_EXE=C:\Program Files\Google\Chrome\Application\chrome.exe"
set "DASHBOARD_URL=http://localhost:8000/dashboard"
set "DOCS_URL=http://localhost:8000/docs"

echo ============================================================
echo   MT5 Live Price Stream API - Full System Launcher
echo ============================================================

:: 1. Start MetaTrader 5 if not already running
tasklist /FI "IMAGENAME eq terminal64.exe" 2>nul | find /I "terminal64.exe" >nul
if errorlevel 1 (
    echo [1/3] Starting MetaTrader 5...
    start "" "%MT5_EXE%"
    timeout /t 6 /nobreak >nul
) else (
    echo [1/3] MetaTrader 5 is already running.
)

:: 2. Start Python FastAPI Server in a dedicated window
echo [2/3] Starting Python MT5 Live Price Stream API (port 8000)...
start "MT5 Live Price Stream API" cmd /k "cd /d "%PROJECT_DIR%" && set MOCK_MT5=false && set STREAM_MODE=realtime && python run.py --host 0.0.0.0 --port 8000"

:: 3. Wait for API /health to respond
echo [3/3] Waiting for API server to become ready...
powershell -NoProfile -Command "for ($i=0; $i -lt 30; $i++) { try { $r = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8000/health' -TimeoutSec 2; if ($r.StatusCode -eq 200) { exit 0 } } catch {}; Start-Sleep -Seconds 1 }; exit 1"

:: 4. Open Google Chrome to Dashboard and Swagger Docs
if exist "%CHROME_EXE%" (
    echo Opening Google Chrome...
    start "" "%CHROME_EXE%" "%DASHBOARD_URL%" "%DOCS_URL%"
) else (
    echo Chrome not found at default path, opening default browser...
    start "" "%DASHBOARD_URL%"
)

echo Done! Reports are saved automatically in: %PROJECT_DIR%\reports\
timeout /t 3 >nul
