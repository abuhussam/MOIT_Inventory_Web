#!/usr/bin/env bash
set -euo pipefail
# Run only on an ephemeral Linux GitHub-hosted runner, never on an internal host.
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
export MOIT_SQL_LAB_KIND=container2022 MOIT_INV_MODE=demo
export MOIT_SQL_LAB_PASSWORD="Aa1_$(python -c 'import secrets; print(secrets.token_hex(24))')"
echo "::add-mask::$MOIT_SQL_LAB_PASSWORD"
export MSSQL_SA_PASSWORD="$MOIT_SQL_LAB_PASSWORD"
name="moit-ci-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}"
mkdir -p backups sql-evidence
python acceptance/build_candidate_zip.py --output release-package
package_root="$PWD/package-work"
mkdir -p "$package_root"
python -m zipfile -e "$(find release-package -name 'MOIT_ERP_v19.3_candidate_*.zip' -print -quit)" "$package_root"
mkdir -p "$package_root/backups"
chmod 0700 "$package_root/backups"
cp release-package/package-evidence.json sql-evidence/package-evidence.json
printf '%s\n' "$GITHUB_SHA" > sql-evidence/source-sha.txt
python -c 'import json,os,platform,sys,pyodbc; print(json.dumps({"python":sys.version,"os":platform.platform(),"cpu_count":os.cpu_count(),"odbc_drivers":pyodbc.drivers()}))' > sql-evidence/runtime-environment.json
chmod 0700 backups
# SQL backup files must remain readable by the lab application identity without
# world-readable media or bypassing SHA-256. Use the runner UID for this isolated
# container only, with an owned data directory and the image root group.
sql_data=$(mktemp -d "${RUNNER_TEMP:?}/moit-sql-data.XXXXXX")
chmod 0700 "$sql_data"
cleanup() { docker rm -f "$name" >/dev/null 2>&1 || true; rm -rf -- "$sql_data"; unset MSSQL_SA_PASSWORD MOIT_SQL_LAB_PASSWORD; }
trap cleanup EXIT
# Resolve the official image to an immutable digest for this run; record it for replay.
docker pull mcr.microsoft.com/mssql/server:2022-latest
image=$(docker image inspect mcr.microsoft.com/mssql/server:2022-latest --format '{{index .RepoDigests 0}}')
case "$image" in mcr.microsoft.com/mssql/server@sha256:*) ;; *) exit 1;; esac
printf '%s\n' "$image" > sql-evidence/image.txt
docker run -d --name "$name" --user "$(id -u):0" -e ACCEPT_EULA=Y -e MSSQL_PID=Developer -e MSSQL_SA_PASSWORD \
  -p 127.0.0.1:14333:1433 -v "$sql_data:/var/opt/mssql" -v "$PWD/backups:$PWD/backups" -v "$package_root/backups:$package_root/backups" "$image" >/dev/null
python - <<'PY'
import os,time,pyodbc
from dataclasses import replace
from acceptance.lab_settings import lab_config,verify_engine
cfg=lab_config('tcp:127.0.0.1,14333','ERP_P1_LAB_abcdef012345_Fresh')
for _ in range(60):
    try:
        conn=pyodbc.connect(replace(cfg.sql,database='master',timeout_seconds=2).build_connection_string(),autocommit=True)
    except pyodbc.Error:
        time.sleep(2)
        continue
    try:
        verify_engine(conn)
    finally:
        conn.close()
    break
else:
    raise RuntimeError('SQL readiness timeout')
PY
# All functional SQL acceptance runs from the verified extracted package.
# Evidence paths stay outside the package, so tests don't alter source.
evidence_root="$PWD/sql-evidence"
cd "$package_root"
python acceptance/sql_archive_lab.py --server tcp:127.0.0.1,14333 2>&1 | tee "$evidence_root/archive-preflight.log"
python acceptance/sql_lab.py --server tcp:127.0.0.1,14333 2>&1 | tee "$evidence_root/install-upgrade-restore.log"
python acceptance/sql_financial_lab.py --server tcp:127.0.0.1,14333 --evidence "$evidence_root/v191-mixed-restore.json" 2>&1 | tee "$evidence_root/financial.log"
python acceptance/sql_archive_lab.py --server tcp:127.0.0.1,14333 2>&1 | tee "$evidence_root/archive.log"
for cycle in 1 2; do
  python acceptance/sql_business_lab.py --server tcp:127.0.0.1,14333 --evidence "$evidence_root/business-cycle-${cycle}.json" 2>&1 | tee "$evidence_root/business-cycle-${cycle}.log"
done
python acceptance/sql_vat_report_lab.py --server tcp:127.0.0.1,14333 2>&1 | tee "$evidence_root/vat-report.log"
python acceptance/sql_browser_operations.py --server tcp:127.0.0.1,14333 --output "$evidence_root/browser-operations.json" 2>&1 | tee "$evidence_root/browser-operations.log"

# Four matched workloads on the same engine, alternating order, fresh databases.
# The comparison runner is identical. Only the app and schema under test vary.
reference="$GITHUB_WORKSPACE/comparison-source"
test "$(git -C "$reference" rev-parse HEAD)" = 1573cba53859cfe45ae1fe72a325e727a69908cb
cp "$package_root/acceptance/sql_financial_lab.py" "$reference/acceptance/matched_runner.py"
for sample in base1 candidate1 candidate2 base2; do
  (
    if [[ "$sample" == base* ]]; then
      cd "$reference"
      runner=acceptance.matched_runner
    else
      cd "$package_root"
      runner=acceptance.sql_financial_lab
    fi
    python -c 'import importlib,sys; importlib.import_module(sys.argv[1]).run("tcp:127.0.0.1,14333",sys.argv[2],comparison=True)' "$runner" "$evidence_root/$sample.json"
  ) 2>&1 | tee "$evidence_root/$sample.log"
done
