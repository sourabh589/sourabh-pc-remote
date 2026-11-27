@echo off
title Build Sourabh PC Remote v3.0.1 (.exe)
cd /d "%~dp0"
if not exist .venv (
    py -3 -m venv .venv
)
call .venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install pyinstaller

echo.
echo Building SourabhPCRemote.exe ...
pyinstaller --noconfirm --onefile --windowed ^
    --name "SourabhPCRemote" ^
    --add-data "static;static" ^
    pc_app.py

echo.
echo Build complete! Find your Windows executable at:
echo   %CD%\dist\SourabhPCRemote.exe
pause
