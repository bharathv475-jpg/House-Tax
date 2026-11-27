@echo off
title HouseTax - Digital Property Tax Management System
cd /d "%~dp0"

echo ===================================================================
echo   HouseTax - Digital Property Tax Management System
echo   Universal One-Click Launcher for Any Laptop
echo ===================================================================
echo.

:: Detect Python executable
set "PY_CMD="

where python >nul 2>&1
if %ERRORLEVEL% equ 0 (
    set "PY_CMD=python"
    goto :PYTHON_FOUND
)

where py >nul 2>&1
if %ERRORLEVEL% equ 0 (
    set "PY_CMD=py"
    goto :PYTHON_FOUND
)

:: Check common Windows Python install locations
for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python*") do (
    if exist "%%D\python.exe" (
        set "PY_CMD=%%D\python.exe"
        goto :PYTHON_FOUND
    )
)

for /d %%D in ("C:\Python*") do (
    if exist "%%D\python.exe" (
        set "PY_CMD=%%D\python.exe"
        goto :PYTHON_FOUND
    )
)

:PYTHON_NOT_FOUND
echo [ERROR] Python is not installed or not found on this laptop!
echo.
echo Please install Python (version 3.8 or newer) from:
echo   https://www.python.org/downloads/
echo (Make sure to check "Add Python to PATH" during installation)
echo.
pause
exit /b 1

:PYTHON_FOUND
echo [1/3] Python detected: %PY_CMD%
echo.

echo [2/3] Checking required libraries (Flask, Jinja2, Werkzeug)...
%PY_CMD% -m pip install -r requirements.txt --quiet
if %ERRORLEVEL% neq 0 (
    echo [Notice] pip install had an alert, attempting with user flag...
    %PY_CMD% -m pip install -r requirements.txt --user --quiet
)

echo.
echo [3/3] Starting HouseTax Server...
echo The website will automatically open in your default browser.
echo.
echo ===================================================================
echo  Access URLs:
echo   * This Laptop:     http://127.0.0.1:5000
echo   * Any Other Device: Connected on same Wi-Fi / Hotspot
echo ===================================================================
echo.
echo (Press CTRL+C anytime in this window to stop the server)
echo.

start "" http://127.0.0.1:5000
%PY_CMD% app.py

pause
