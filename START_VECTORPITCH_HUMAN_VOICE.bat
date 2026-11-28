@echo off
setlocal EnableDelayedExpansion
title VectorPitch 2027 - Human Broadcast Commentary Launcher

echo ========================================================================
echo   VECTORPITCH 2027 - ONE-CLICK HUMAN BROADCAST COMMENTARY LAUNCHER
echo ========================================================================
echo.

cd /d "%~dp0"

set "PY="
where python >nul 2>nul && set "PY=python"
if not defined PY (
    where py >nul 2>nul && set "PY=py"
)
if not defined PY (
    echo [ERROR] Python was not found in PATH. Please install Python 3.11+ from python.org.
    pause
    exit /b 1
)

echo [1/3] Installing / upgrading FastAPI, Uvicorn, and fixed edge-tts (^>=7.3.1)...
"%PY%" -m pip install --upgrade --quiet fastapi "uvicorn[standard]" "edge-tts>=7.3.1"
if errorlevel 1 (
    echo [WARN] Quiet install returned an error, retrying with full output...
    "%PY%" -m pip install --upgrade fastapi "uvicorn[standard]" "edge-tts>=7.3.1"
    if errorlevel 1 (
        echo [ERROR] Package installation failed. Check your internet connection and retry.
        pause
        exit /b 1
    )
)

echo.
echo [2/3] Verifying UK Human Neural Voice engine...
"%PY%" -c "import edge_tts; print('      edge-tts version:', edge_tts.__version__)"

echo.
echo [3/3] Starting VectorPitch 2027 Backend and opening http://127.0.0.1:8000/play ...
echo       Keep this window open while playing. Press CTRL+C to stop the server.
echo.

start "" cmd /c "timeout /t 3 /nobreak >nul && start http://127.0.0.1:8000/play"

cd /d "%~dp0match-microservice"
"%PY%" -m uvicorn matchmaker:app --host 127.0.0.1 --port 8000

echo.
echo Server stopped.
pause