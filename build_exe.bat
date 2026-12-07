@echo off
title Build Action1Webcam.exe
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv
    ".venv\Scripts\pip.exe" install -r requirements.txt
)

".venv\Scripts\pip.exe" install pyinstaller
".venv\Scripts\pyinstaller.exe" --noconfirm --onefile --console --name Action1Webcam --collect-all pyvirtualcam action1_webcam.py

echo.
if exist "dist\Action1Webcam.exe" (
    echo [OK] Built dist\Action1Webcam.exe successfully!
) else (
    echo [ERROR] Build failed.
)
pause
