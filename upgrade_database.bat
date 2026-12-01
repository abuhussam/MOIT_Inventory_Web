@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -m app.db_bootstrap upgrade
set "setup_result=%errorlevel%"
pause
exit /b %setup_result%
