@echo off
chcp 65001 >nul
cd /d "%~dp0"

where pythonw >nul 2>&1
if %errorlevel%==0 (
    start "" pythonw "%~dp0run_windows.py"
    exit /b 0
)

where py >nul 2>&1
if %errorlevel%==0 (
    start "" pyw "%~dp0run_windows.py"
    exit /b 0
)

where python >nul 2>&1
if %errorlevel%==0 (
    start "" python "%~dp0run_windows.py"
    exit /b 0
)

echo.
echo ==========================================================
echo   NetPulse - Wi-Fi Doctor (Windows)
echo   Python 3 is required to run from source.
echo   Install Python 3 from https://www.python.org/downloads/
echo   (or run build_windows_exe.ps1 on a PC with Python to build NetPulse.exe)
echo ==========================================================
pause
