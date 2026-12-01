@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Stopping Inventory & Archive Web Server on port 8090...
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-NetTCPConnection -LocalPort 8090 -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }"
echo Server stopped cleanly.
timeout /t 2 >nul
