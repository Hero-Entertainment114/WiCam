@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (echo Please run install.bat first.& pause & exit /b 1)
".venv\Scripts\python.exe" -c "import cryptography" >nul 2>nul
if errorlevel 1 (
    echo Missing TLS dependency detected. Repairing WiCam dependencies...
    ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
    if errorlevel 1 goto :deps_error
)
".venv\Scripts\python.exe" sender.py %*
pause
exit /b %errorlevel%
:deps_error
echo Could not install cryptography. Run install.bat manually.
pause
exit /b 1
