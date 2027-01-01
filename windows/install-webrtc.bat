@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Run install.bat first to create the WiCam environment.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
if errorlevel 1 (
    echo Local WebRTC requires Python 3.11 or newer. Recreate the WiCam environment with a supported Python version.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m pip install -r requirements-webrtc.txt
if errorlevel 1 (
    echo Could not install the optional WebRTC components.
    pause
    exit /b 1
)
echo Optional Local WebRTC components installed. Restart WiCam to use them.
pause
