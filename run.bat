@echo off
title Action 1 Wi-Fi Webcam
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [Setup] Creating Python virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo ERROR: Python 3.10+ is required. Download from https://www.python.org/downloads/
        pause
        exit /b 1
    )
    echo [Setup] Installing dependencies...
    ".venv\Scripts\pip.exe" install -r requirements.txt
)

powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" -ErrorAction SilentlyContinue | Where-Object { $_.CommandLine -match 'action1_webcam\.py' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
".venv\Scripts\python.exe" -u action1_webcam.py --wait %*
echo.
pause
