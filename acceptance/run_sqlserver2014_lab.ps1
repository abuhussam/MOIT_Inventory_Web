# Run only on a dedicated, isolated SQL Server 2014 Windows lab instance.
param([Parameter(Mandatory=$true)][string]$Server,
      [Parameter(Mandatory=$true)][switch]$ConfirmIsolatedLab)
$ErrorActionPreference = 'Stop'
if (!$ConfirmIsolatedLab) { throw 'Dedicated isolated lab confirmation required.' }
$env:MOIT_LAB_SERVER = $Server
$env:MOIT_SQL_LAB_KIND = "windows2014"
$env:MOIT_INV_MODE = "demo"
try {
    $probe = @'
import os, pyodbc
from app.config import SqlServerConfig
c = pyodbc.connect(SqlServerConfig(server=os.environ['MOIT_LAB_SERVER'], database='master').build_connection_string())
try:
    version = c.cursor().execute("SELECT CAST(SERVERPROPERTY('ProductVersion') AS nvarchar(128))").fetchone()[0]
    print(version)
    if str(version).split('.')[0] != '12':
        raise RuntimeError('SQL Server 2014 engine required')
finally:
    c.close()
'@
    python -c $probe
    if ($LASTEXITCODE -ne 0) { throw 'SQL Server 2014 preflight failed.' }
    python acceptance/sql_lab.py --server $Server
    if ($LASTEXITCODE -ne 0) { throw 'Install/upgrade/restore lab failed.' }
    python acceptance/sql_financial_lab.py --server $Server
    if ($LASTEXITCODE -ne 0) { throw 'Financial transaction lab failed.' }
    python acceptance/sql_archive_lab.py --server $Server
    if ($LASTEXITCODE -ne 0) { throw 'Archive authorization lab failed.' }
    New-Item -ItemType Directory -Force -Path 'sql-evidence' | Out-Null
    foreach ($cycle in 1,2) {
        python acceptance/sql_business_lab.py --server $Server --evidence "sql-evidence/business-cycle-$cycle.json"
        if ($LASTEXITCODE -ne 0) { throw "Business simulation $cycle failed." }
    }
} finally { Remove-Item Env:MOIT_LAB_SERVER,Env:MOIT_SQL_LAB_KIND,Env:MOIT_INV_MODE -ErrorAction SilentlyContinue }
