@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Installing Inventory & Archive Background Auto-Start on Windows Login...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$q = [char]34; $dir = (Get-Location).Path; $ws = New-Object -ComObject WScript.Shell; $lnk = $ws.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Startup')) 'MOIT_Inventory_Server.lnk')); $lnk.TargetPath = 'wscript.exe'; $lnk.Arguments = $q + (Join-Path $dir 'start_background.vbs') + $q + ' nobrowser'; $lnk.WorkingDirectory = $dir; $lnk.Save()"
echo Auto-Start installed! Starting server in background now...
wscript.exe "%~dp0start_background.vbs"
timeout /t 2 >nul
