"""Operator-run historical reconciliation queue; only read-only isolated SQL clones.

Example: python -m acceptance.run_historical_audit --server .\\SQLEXPRESS
 --database ERP_AUDIT_COPY --enqueue --drain --confirm-isolated-copy
Never point at the live database. Restart the same command without --enqueue.
"""
import argparse
import json
from contextlib import closing
from pathlib import Path
from app.audit_jobs import AuditJobs, CLONE_NAME
from app.config import SqlServerConfig
from app.reconciliation import audit_cursor


def audit_clone(server, target):
    if not CLONE_NAME.fullmatch(target):
        raise ValueError("Expected dedicated audit clone name.")
    import pyodbc
    # Trusted local login only; no passwords persisted in queue.
    cfg=SqlServerConfig(server=server,database=target)
    with closing(pyodbc.connect(cfg.build_connection_string(),autocommit=True)) as db:
        db.timeout=120
        cur=db.cursor()
        try:
            row=cur.execute("SELECT DB_NAME(),DATABASEPROPERTYEX(DB_NAME(),'Updateability'),CAST(SERVERPROPERTY('ProductVersion') AS nvarchar(128))").fetchone()
            if not row or str(row[0]).casefold()!=target.casefold() or str(row[1]).upper()!="READ_ONLY":
                raise RuntimeError("Target must be an explicitly read-only clone.")
            result=audit_cursor(cur)
            result["engine"]=str(row[2])
            return result
        finally:
            cur.close()


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--server",required=True)
    p.add_argument("--database",required=True)
    p.add_argument("--queue",default="audit-jobs/jobs.sqlite3")
    p.add_argument("--confirm-isolated-copy",action="store_true")
    p.add_argument("--enqueue",action="store_true")
    p.add_argument("--drain",action="store_true")
    p.add_argument("--status")
    a=p.parse_args()
    if not a.confirm_isolated_copy or not CLONE_NAME.fullmatch(a.database):
        p.error("Use a confirmed isolated read-only ERP_AUDIT_* copy.")
    if not (a.enqueue or a.drain or a.status):
        p.error("Select an operation.")
    jobs=AuditJobs(Path(a.queue))
    if a.enqueue:
        print(json.dumps({"job_id":jobs.enqueue(a.database)},ensure_ascii=False),flush=True)
    if a.status:
        result=jobs.get(a.status)
        if result["target"]!=a.database:
            p.error("Job target mismatch.")
        print(json.dumps(result,ensure_ascii=False),flush=True)
    if a.drain:
        failed=False
        while True:
            result=jobs.run_one(a.database,lambda target:audit_clone(a.server,target))
            if result is None:
                break
            print(json.dumps(result,ensure_ascii=False),flush=True)
            failed |= result["state"]=="FAILED" or (result["state"]=="DONE" and result["result"]["status"]!="CHECKS_PASSED")
        if failed:
            raise SystemExit(2)


if __name__=="__main__":
    main()
