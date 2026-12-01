@echo off
chcp 65001 >nul
echo Removing Inventory & Archive Background Auto-Start...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$p = Join-Path ([Environment]::GetFolderPath('Startup')) 'MOIT_Inventory_Server.lnk'; if (Test-Path $p) { Remove-Item $p -Force }"
echo Auto-Start removed cleanly.
timeout /t 2 >nul
