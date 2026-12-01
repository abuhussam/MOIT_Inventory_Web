# ==============================================================================
# Inventory_Archive_Web v19.0.1-rc2 — Windows SQL Server 2014 (Compat 120) Lab
# Never run against production! Target an isolated Lab DB only.
# ==============================================================================
$ErrorActionPreference = "Stop"
$env:LIVE_SQLSERVER_LAB = "1"

Write-Host "=== 1. Recording SQL Server Version & Compat Level ===" -ForegroundColor Cyan
python -c "import pyodbc; from app.config import load_settings; c=pyodbc.connect(load_settings().sql.build_connection_string()); r=c.cursor().execute('SELECT @@VERSION, DB_NAME(), compatibility_level FROM sys.databases WHERE name=DB_NAME()').fetchone(); print(r)"

Write-Host "=== 2. Running Explicit Idempotent Upgrade (001-024) Twice ===" -ForegroundColor Cyan
python -m app.db_bootstrap --upgrade
python -m app.db_bootstrap --upgrade

Write-Host "=== 3. Running Live SQL Server 2014 Lab Verification ===" -ForegroundColor Cyan
python -W error::ResourceWarning -m unittest tests/test_sqlserver2014_lab.py -v

Write-Host "=== 4. Running Full Regression Suite ===" -ForegroundColor Cyan
python -W error::ResourceWarning -m unittest discover -s tests -v
