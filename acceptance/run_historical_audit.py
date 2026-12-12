"""Operator-run historical reconciliation queue; only read-only isolated SQL clones.

Example: python -m acceptance.run_historical_audit --server .\\SQLEXPRESS
 --database ERP_AUDIT_COPY --enqueue --drain --confirm-isolated-copy
Never point at the live database. Restart the same command without --enqueue.
Transient failures are delayed (30/60 seconds); a drain with pending work exits 2.
Permanent target/identity failures require operator review, not automatic replay.
"""
import argparse
import json
import hashlib
from contextlib import closing
from pathlib import Path
from app.audit_jobs import AuditJobs, CLONE_NAME, PermanentAuditError
from app.config import SqlServerConfig
from app.reconciliation import audit_cursor


def clone_identity(cur,target):
    row=cur.execute("""SELECT DB_NAME(),DATABASEPROPERTYEX(DB_NAME(),'Updateability'),
        CAST(SERVERPROPERTY('ProductVersion') AS nvarchar(128)),
        CAST(SERVERPROPERTY('ServerName') AS nvarchar(128)),create_date
        FROM sys.databases WHERE name=DB_NAME()""").fetchone()
    if not row or str(row[0]).casefold()!=target.casefold() or str(row[1]).upper()!="READ_ONLY":
        raise PermanentAuditError("Target must be an explicitly read-only clone.")
    if not row[3] or row[4] is None:
        raise PermanentAuditError("Missing SQL clone identity.")
    return {"database":str(row[0]),"engine":str(row[2]),"server":str(row[3]),"created":str(row[4])}


def audit_clone(server, target, *, identity_only=False, expected=None, config=None):
    if not CLONE_NAME.fullmatch(target):
        raise ValueError("Expected dedicated audit clone name.")
    import pyodbc
    # Trusted local login only; no passwords persisted in queue.
    cfg=config or SqlServerConfig(server=server,database=target)
    if cfg.database.casefold()!=target.casefold():
        raise PermanentAuditError("Configuration target mismatch.")
    with closing(pyodbc.connect(cfg.build_connection_string(),autocommit=True)) as db:
        db.timeout=120
        cur=db.cursor()
        try:
            identity=clone_identity(cur,target)
            if expected is not None and identity!=expected:
                raise PermanentAuditError("SQL clone identity changed.")
            if identity_only:
                return identity
            result=audit_cursor(cur)
            result["engine"]=identity["engine"]
            result["clone_identity"]=identity
            return result
        finally:
            cur.close()


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--server",required=True)
    p.add_argument("--database",required=True)
    p.add_argument("--queue",default=None)
    p.add_argument("--confirm-isolated-copy",action="store_true")
    p.add_argument("--enqueue",action="store_true")
    p.add_argument("--drain",action="store_true")
    p.add_argument("--status")
    a=p.parse_args()
    if not a.confirm_isolated_copy or not CLONE_NAME.fullmatch(a.database):
        p.error("Use a confirmed isolated read-only ERP_AUDIT_* copy.")
    if not (a.enqueue or a.drain or a.status):
        p.error("Select an operation.")
    if any(x in a.server for x in (";","{","}","\r","\n")):
        p.error("Invalid server identifier.")
    identity=audit_clone(a.server,a.database,identity_only=True)
    binding=json.dumps(identity,sort_keys=True)
    digest=hashlib.sha256(binding.encode()).hexdigest()[:24]
    queue=Path(a.queue or f"audit-jobs/{digest}.sqlite3")
    jobs=AuditJobs(queue,binding=binding)
    if a.enqueue:
        print(json.dumps({"job_id":jobs.enqueue(a.database)},ensure_ascii=False),flush=True)
    if a.status:
        result=jobs.get(a.status)
        if result["target"]!=a.database:
            p.error("Job target mismatch.")
        print(json.dumps(result,ensure_ascii=False),flush=True)
    if a.drain:
        while True:
            result=jobs.run_one(a.database,lambda target:audit_clone(a.server,target,expected=identity))
            if result is None:
                break
            print(json.dumps(result,ensure_ascii=False),flush=True)
        summary=jobs.list_target(a.database)
        # Even exhausted leases discovered during claim, or unresolved jobs from
        # a previous process, cannot turn into a successful empty drain.
        print(json.dumps({"queue":str(queue),"states":{j["id"]:j["state"] for j in summary}},ensure_ascii=False),flush=True)
        if not summary or any(j["state"]!="DONE" or j["result"]["status"]!="CHECKS_PASSED" for j in summary):
            raise SystemExit(2)


if __name__=="__main__":
    main()
