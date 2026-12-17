# Isolated Windows SQL Server 2014 Express lab ONLY. Never use a production instance.
param([Parameter(Mandatory=$true)][string]$Server,
      [Parameter(Mandatory=$true)][switch]$ConfirmIsolatedLab)
$ErrorActionPreference = 'Stop'
if (!$ConfirmIsolatedLab) { throw 'Dedicated isolated lab confirmation required.' }
if ($env:OS -ne 'Windows_NT') { throw 'Windows required.' }
if ($Server -match '[;{}\r\n]') { throw 'Invalid lab server.' }
Set-Location (Split-Path $PSScriptRoot -Parent)
$sha = (git rev-parse HEAD)
if ($LASTEXITCODE -ne 0 -or $sha -notmatch '^[a-f0-9]{40}$') { throw 'Pinned source checkout required.' }
$changes = @(git status --porcelain --untracked-files=no)
if ($LASTEXITCODE -ne 0 -or $changes.Count) { throw 'Tracked checkout must be clean.' }
$out = Join-Path (Get-Location) ("sql2014-evidence-" + $sha.Substring(0,12) + "-" + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $out | Out-Null
$sha | Set-Content (Join-Path $out 'source-sha.txt') -Encoding ASCII
$env:MOIT_LAB_SERVER = $Server
$env:MOIT_SQL_LAB_KIND = 'windows2014'
$env:MOIT_INV_MODE = 'demo'
function Invoke-LabStep([string]$Name,[string[]]$Arguments) {
    & python @Arguments 2>&1 | Tee-Object -FilePath (Join-Path $out ($Name + '.log'))
    if ($LASTEXITCODE -ne 0) { throw "$Name failed." }
}
try {
    $probe = @'
import os, pyodbc
from app.config import SqlServerConfig
from acceptance.lab_settings import verify_engine
with pyodbc.connect(SqlServerConfig(server=os.environ['MOIT_LAB_SERVER'],database='master').build_connection_string()) as c:
    verify_engine(c)
'@
    Invoke-LabStep 'engine-preflight' @('-c',$probe)
    $packageDir = Join-Path $out 'candidate'
    Invoke-LabStep 'package-build' @('acceptance/build_candidate_zip.py','--output',$packageDir)
    $packageInfo = Get-Content (Join-Path $packageDir 'package-evidence.json') -Raw | ConvertFrom-Json
    if ($packageInfo.sha -ne $sha) { throw 'Candidate package SHA mismatch.' }
    $zipPath = Join-Path $packageDir $packageInfo.file
    if ((Get-FileHash $zipPath -Algorithm SHA256).Hash.ToLowerInvariant() -ne $packageInfo.sha256) { throw 'Candidate package hash mismatch.' }
    $extracted = Join-Path $out 'extracted'
    Expand-Archive -LiteralPath $zipPath -DestinationPath $extracted
    $fileInfo = Get-Content (Join-Path $packageDir 'package-files.json') -Raw | ConvertFrom-Json
    if ($fileInfo.sha -ne $sha) { throw 'Package manifest SHA mismatch.' }
    foreach ($entry in $fileInfo.files.PSObject.Properties) {
        $source = Join-Path $extracted $entry.Name
        if (!(Test-Path -LiteralPath $source -PathType Leaf)) { throw 'Missing extracted file.' }
        if ((Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash.ToLowerInvariant() -ne $entry.Value) { throw 'Extracted file hash mismatch.' }
    }
    $expectedFiles = @($fileInfo.files.PSObject.Properties.Name | Sort-Object)
    $actualFiles = @(Get-ChildItem -LiteralPath $extracted -Recurse -Force -File | ForEach-Object {
        $_.FullName.Substring($extracted.Length + 1).Replace('\','/')
    } | Sort-Object)
    if (Compare-Object -ReferenceObject $expectedFiles -DifferenceObject $actualFiles -CaseSensitive) {
        throw 'Extracted package file set differs from the pinned Git manifest.'
    }
    # Run every functional SQL lab against the extracted candidate, not the
    # development checkout. All evidence/log paths remain outside that package.
    Push-Location $extracted
    try {
        $env:LIVE_SQLSERVER_LAB = '1'
        try {
            Invoke-LabStep 'native-migration-contract' @('-m','unittest','discover','-s','tests','-p','test_sqlserver2014_lab.py','-v')
        } finally { Remove-Item Env:LIVE_SQLSERVER_LAB -ErrorAction SilentlyContinue }
        Invoke-LabStep 'install-upgrade-restore' @('acceptance/sql_lab.py','--server',$Server)
        Invoke-LabStep 'financial' @('acceptance/sql_financial_lab.py','--server',$Server,'--evidence',(Join-Path $out 'financial.json'))
        Invoke-LabStep 'archive' @('acceptance/sql_archive_lab.py','--server',$Server)
        foreach ($cycle in 1,2) {
            Invoke-LabStep "business-cycle-$cycle" @('acceptance/sql_business_lab.py','--server',$Server,'--evidence',(Join-Path $out "business-cycle-$cycle.json"))
        }
        Invoke-LabStep 'vat-report' @('acceptance/sql_vat_report_lab.py','--server',$Server)
        Invoke-LabStep 'browser-operations' @('acceptance/sql_browser_operations.py','--server',$Server,'--output',(Join-Path $out 'browser-operations.json'))
    } finally { Pop-Location }
    @{source_sha=$sha;package_sha256=$packageInfo.sha256;engine='SQL Server 2014 Express';status='LAB_STEPS_PASSED';scope='all listed functional SQL labs from the verified extracted package; not full product certification'} | ConvertTo-Json | Set-Content (Join-Path $out 'lab-result.json') -Encoding UTF8
} catch {
    @{source_sha=$sha;status='FAIL';scope='isolated lab';error=$_.Exception.Message} | ConvertTo-Json | Set-Content (Join-Path $out 'lab-result.json') -Encoding UTF8
    throw
} finally {
    Remove-Item Env:MOIT_LAB_SERVER,Env:MOIT_SQL_LAB_KIND,Env:MOIT_INV_MODE -ErrorAction SilentlyContinue
}
