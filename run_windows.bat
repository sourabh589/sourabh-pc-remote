@echo off
title Sourabh PC Remote v3.0.1
cd /d "%~dp0"
if not exist .venv (
    echo Creating Python virtual environment...
    py -3 -m venv .venv
)
call .venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt

if "%REMOTE_PIN%"=="" (
    set /p REMOTE_PIN=Enter a private numeric PIN (leave blank to use/generate saved PIN): 
)

echo.
echo ========================================================
echo   SOURABH PC REMOTE - v3.0.1
echo ========================================================
echo   Starting server on http://0.0.0.0:8765
echo   Make sure your phone and PC are on the same Wi-Fi.
echo ========================================================
echo.
python -m uvicorn main:app --host 0.0.0.0 --port 8765
pause
