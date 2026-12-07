@echo off
title Install Unity Video Capture Driver (Open Source - MIT)
echo ====================================================================
echo   Unity Video Capture Virtual Webcam Driver Installer (Windows)
echo   Upstream: https://github.com/schellingb/UnityCapture (MIT License)
echo ====================================================================
echo.

net session >nul 2>&1
if errorlevel 1 (
    echo [!] Administrator privileges are required to register the DirectShow driver.
    echo     Right-click this file and choose "Run as administrator".
    echo.
    pause
    exit /b 1
)

set "DEST=%LOCALAPPDATA%\Action1Webcam\UnityCapture"
set "ZIP=%TEMP%\UnityCapture.zip"

echo [1/3] Downloading official schellingb/UnityCapture archive from GitHub...
powershell -NoProfile -Command "Invoke-WebRequest -Uri 'https://github.com/schellingb/UnityCapture/archive/refs/heads/master.zip' -OutFile '%ZIP%' -UseBasicParsing"
if errorlevel 1 (
    echo ERROR: Download failed. Check your internet connection.
    pause
    exit /b 1
)

echo [2/3] Extracting to %DEST% ...
if exist "%DEST%" rmdir /s /q "%DEST%"
mkdir "%DEST%"
powershell -NoProfile -Command "Expand-Archive -Path '%ZIP%' -DestinationPath '%DEST%' -Force"
del /f /q "%ZIP%" >nul 2>&1

echo [3/3] Registering 64-bit and 32-bit DirectShow filters...
regsvr32 /s "%DEST%\UnityCapture-master\Install\UnityCaptureFilter64.dll"
regsvr32 /s "%DEST%\UnityCapture-master\Install\UnityCaptureFilter32.dll"

echo.
echo [OK] "Unity Video Capture" is now installed!
echo      You can select "Unity Video Capture" in NVIDIA Broadcast, Zoom, Discord,
echo      Google Meet, Teams, Chrome, or OBS Studio.
echo.
pause
