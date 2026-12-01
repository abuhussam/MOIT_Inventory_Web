@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Running Inventory & Archive Web System (v10.0 White-Label) verification tests...
python -m unittest discover -s tests -v
pause
