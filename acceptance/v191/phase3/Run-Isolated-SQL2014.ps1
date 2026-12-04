# Isolated Windows SQL Server 2014 Express acceptance runner. No production DB.
[CmdletBinding()]
param(
  [Parameter(Mandatory=$true)][string]$Server,
  [Parameter(Mandatory=$true)][switch]$ConfirmIsolatedLab,
  [string]$Python = 'python'
)
$ErrorActionPreference = 'Stop'
if (-not $ConfirmIsolatedLab) { throw 'Explicit confirmation of isolated test instance required.' }
if (-not $IsWindows -and $env:OS -ne 'Windows_NT') { throw 'Windows lab required.' }
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..\..\..')).Path
Push-Location $Root
$oldKind = $env:MOIT_SQL_LAB_KIND
$oldServer = $env:MOIT_LAB_SERVER
$oldMode = $env:MOIT_INV_MODE
try {
  $sha = (& git rev-parse HEAD).Trim()
  if ($LASTEXITCODE -ne 0 -or $sha -notmatch '^[a-f0-9]{40}$') { throw 'Exact source SHA required.' }
  $dirty = & git status --porcelain --untracked-files=no
  if ($LASTEXITCODE -ne 0 -or $dirty) { throw 'Tracked files must match the candidate commit.' }
  $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
  $out = Join-Path $Root "local-acceptance-v191-$stamp"
  New-Item -ItemType Directory -Path $out | Out-Null
  Set-Content -Path (Join-Path $out 'source-sha.txt') -Value $sha -Encoding ASCII
  $env:MOIT_SQL_LAB_KIND = 'windows2014'
  $env:MOIT_LAB_SERVER = $Server
  $env:MOIT_INV_MODE = 'demo'
  function Invoke-Checked([string]$Name,[string[]]$Arguments) {
    & $Python @Arguments 2>&1 | Tee-Object -FilePath (Join-Path $out "$Name.log") | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "$Name failed; no release authorization." }
  }
  Invoke-Checked 'engine-preflight' @('-c',"import os, pyodbc; from dataclasses import replace; from acceptance.lab_settings import lab_config,verify_engine; c=lab_config(os.environ['MOIT_LAB_SERVER'],'ERP_P1_LAB_0123456789ab_Fresh'); db=pyodbc.connect(replace(c.sql,database='master').build_connection_string(),autocommit=True); verify_engine(db); db.close()")
  Invoke-Checked 'compile' @('-m','compileall','-q','app','tests','acceptance')
  Invoke-Checked 'regression' @('-m','unittest','discover','-s','tests','-v')
  Invoke-Checked 'install-upgrade-restore' @('acceptance/sql_lab.py','--server',$Server)
  Invoke-Checked 'financial-mixed-restore' @('acceptance/sql_financial_lab.py','--server',$Server,'--evidence',(Join-Path $out 'mixed-restore.json'))
  Invoke-Checked 'archive' @('acceptance/sql_archive_lab.py','--server',$Server)
  foreach ($cycle in 1,2) {
    Invoke-Checked "business-$cycle" @('acceptance/sql_business_lab.py','--server',$Server,'--evidence',(Join-Path $out "business-$cycle.json"))
  }
  Invoke-Checked 'vat' @('acceptance/sql_vat_report_lab.py','--server',$Server)
  Invoke-Checked 'sql-browser' @('acceptance/sql_browser_operations.py','--server',$Server,'--output',(Join-Path $out 'sql-browser.json'))
  Get-ChildItem -Path $out -File | Get-FileHash -Algorithm SHA256 | Select-Object Path,Hash | ConvertTo-Json -Depth 3 | Set-Content -Path (Join-Path $out 'sha256.json') -Encoding UTF8
  Write-Host "Scoped laboratory checks completed. Evidence: $out"
  Write-Host 'Not GoldMaster: independent review and all remaining mandatory gates are still required.'
} finally {
  $env:MOIT_SQL_LAB_KIND = $oldKind
  $env:MOIT_LAB_SERVER = $oldServer
  $env:MOIT_INV_MODE = $oldMode
  Pop-Location
}
