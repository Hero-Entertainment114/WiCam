@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Please run install.bat first.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -c "import cryptography" >nul 2>nul
if errorlevel 1 (
    echo Missing TLS dependency detected. Repairing WiCam dependencies...
    ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
    if errorlevel 1 goto :deps_error
)
".venv\Scripts\python.exe" pc_client.py
set APP_EXIT=%ERRORLEVEL%
if not "%APP_EXIT%"=="0" pause
exit /b %APP_EXIT%

:deps_error
echo.
echo Could not install WiCam dependencies. Check Internet access and run install.bat manually.
pause
exit /b 1
