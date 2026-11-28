@echo off
setlocal
cd /d "%~dp0"
title TelecomTrace - CDR & IPDR Intelligence Demo

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python was not found in PATH. Please install Python 3.10 or newer.
    pause
    exit /b 1
)

echo [TelecomTrace] Checking and installing dependencies...
python -m pip install -r requirements.txt --quiet
if errorlevel 1 (
    echo [ERROR] Failed to install dependencies from requirements.txt.
    pause
    exit /b 1
)

echo [TelecomTrace] Launching Streamlit workbench at http://localhost:8501 ...
python -m streamlit run app.py
pause
