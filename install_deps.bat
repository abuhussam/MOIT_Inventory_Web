@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Installing Inventory & Archive Web System (v10.0 White-Label) dependencies...
python -m pip install --upgrade pip
python -m pip install -r "%~dp0requirements.txt"
echo.
echo Done.
pause
