@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ================================================================
echo  Inventory ^& Archive Web System (v11.0 LAN HTTPS for Mobile Camera)
echo ================================================================
python -m app.ssl_local
if errorlevel 1 (
  echo Failed to generate local SSL certificate. Run install_deps.bat first.
  pause
  exit /b 1
)
echo Starting HTTPS server on https://0.0.0.0:8443 ...
python -m uvicorn app.main:app --host 0.0.0.0 --port 8443 --ssl-certfile "%~dp0certs\local_lan_cert.pem" --ssl-keyfile "%~dp0certs\local_lan_key.pem"
pause
