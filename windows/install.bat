@echo off
setlocal
cd /d "%~dp0"
python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)"
if errorlevel 1 (
    echo Python 3.10 or newer is required. Install a supported Python version and try again.
    pause
    exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv
    if errorlevel 1 goto :error
)
call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip
if errorlevel 1 goto :error
python -m pip install -r requirements.txt
if errorlevel 1 goto :error
echo.
echo WiCam dependencies installed.
where adb >nul 2>nul
if errorlevel 1 (
    echo Optional USB mode: install Android SDK Platform-Tools and add platform-tools to PATH.
    echo Download: https://developer.android.com/tools/releases/platform-tools
) else (
    echo ADB detected. USB Direct mode is available when the phone authorizes this PC.
)
echo Run run.bat to launch the PC receiver.
pause
exit /b 0
:error
echo.
echo Installation failed. Check the Python installation and Internet connection.
pause
exit /b 1
