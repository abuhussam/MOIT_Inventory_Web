@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -m app.db_bootstrap install
set "setup_result=%errorlevel%"
pause
exit /b %setup_result%
