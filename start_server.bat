@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Starting Inventory & Archive Web System (v10.0 White-Label) on http://0.0.0.0:8090 ...
python -m uvicorn app.main:app --host 0.0.0.0 --port 8090
pause
