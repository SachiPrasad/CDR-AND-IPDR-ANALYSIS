@echo off
setlocal
pushd "%~dp0" >nul 2>&1
title TelecomTrace - CDR and IPDR Intelligence Demo

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python was not found in PATH. Please install Python 3.10 or newer.
    pause
    exit /b 1
)

if not exist "%~dp0app.py" (
    echo [ERROR] app.py was not found next to RUN_DEMO.bat.
    echo If you opened a ZIP file directly, please extract the full folder first.
    pause
    exit /b 1
)

echo [TelecomTrace] Checking and installing dependencies...
python -m pip install -r "%~dp0requirements.txt" --quiet
if errorlevel 1 (
    echo [ERROR] Failed to install dependencies from requirements.txt.
    pause
    exit /b 1
)

echo [TelecomTrace] Launching Streamlit workbench at http://localhost:8501 ...
python -m streamlit run "%~dp0app.py"
popd >nul 2>&1
pause
