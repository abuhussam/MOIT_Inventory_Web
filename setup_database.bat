@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -m app.db_bootstrap install
set "setup_result=%errorlevel%"
if "%setup_result%"=="0" (
  python -m app.provision_admin
  if errorlevel 1 set "setup_result=1"
)
pause
exit /b %setup_result%
