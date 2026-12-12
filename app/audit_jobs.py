"""Durable local queue for repeatable read-only reconciliation jobs.

No automatic financial posting, backup, restore, or retry of side effects.
SQLite is a separate operational job ledger, not the accounting database.
"""
import json
import re
import sqlite3
import time
from pathlib import Path
from uuid import uuid4
from contextlib import closing

MAX_ATTEMPTS = 3
RETRY_BASE_SECONDS = 30


class PermanentAuditError(RuntimeError):
    """An invalid audit target or identity cannot be repaired by retrying."""
CLONE_NAME = re.compile(r"ERP_AUDIT_[A-Za-z0-9_]{1,64}\Z")


class AuditJobs:
    def __init__(self, path, clock=time.time, *, binding=None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.clock = clock
        with closing(self.connect()) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS jobs(
                id TEXT PRIMARY KEY, target TEXT NOT NULL,
                state TEXT NOT NULL CHECK(state IN ('QUEUED','RUNNING','DONE','FAILED')),
                attempts INTEGER NOT NULL DEFAULT 0, lease_until REAL, token TEXT,
                result TEXT, created REAL NOT NULL)""")
            db.execute("CREATE TABLE IF NOT EXISTS queue_binding (id INTEGER PRIMARY KEY CHECK(id=1), binding TEXT NOT NULL)")
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT binding FROM queue_binding WHERE id=1").fetchone()
            if binding is not None:
                if row is None:
                    if db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]:
                        raise ValueError("Existing unbound queue; use a new queue file.")
                    db.execute("INSERT INTO queue_binding VALUES(1,?)",(binding,))
                elif row[0] != binding:
                    raise ValueError("Queue belongs to another SQL audit copy.")
            elif row is not None:
                raise ValueError("Bound queue requires its original identity.")
            db.commit()

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA synchronous=FULL")
            return db
        except BaseException:
            db.close()
            raise

    def enqueue(self, target):
        if not CLONE_NAME.fullmatch(target):
            raise ValueError("Use an isolated ERP_AUDIT_* read-only clone.")
        job_id = str(uuid4())
        with closing(self.connect()) as db, db:
            db.execute("INSERT INTO jobs(id,target,state,created) VALUES (?,?,'QUEUED',?)",
                       (job_id,target,self.clock()))
        return job_id

    def get(self, job_id):
        with closing(self.connect()) as db:
            row = db.execute("SELECT id,target,state,attempts,result FROM jobs WHERE id=?", (job_id,)).fetchone()
        if row is None:
            raise KeyError(job_id)
        result = dict(row)
        if result["result"] is not None:
            result["result"] = json.loads(result["result"])
        return result

    def list_target(self, target):
        with closing(self.connect()) as db:
            ids=[row[0] for row in db.execute("SELECT id FROM jobs WHERE target=? ORDER BY created,id",(target,))]
        return [self.get(i) for i in ids]

    def claim(self, target, lease_seconds=900):
        # QUEUED lease_until is the persisted not-before time for retries;
        # RUNNING lease_until remains the existing fencing deadline.
        if not CLONE_NAME.fullmatch(target) or not 1 <= lease_seconds <= 86400:
            raise ValueError("Invalid job target or lease.")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            # Sample time only after acquiring the write lock; lock waits consume lease time.
            now = self.clock()
            db.execute("""UPDATE jobs SET state='FAILED',token=NULL,lease_until=NULL,result=?
                          WHERE target=? AND state='RUNNING' AND lease_until<=? AND attempts>=?""",
                       (json.dumps({"status":"FAILED","reason":"lease expired; attempts exhausted"}),target,now,MAX_ATTEMPTS))
            row = db.execute("""SELECT id FROM jobs WHERE target=? AND attempts<? AND
                ((state='QUEUED' AND (lease_until IS NULL OR lease_until<=?))
                 OR (state='RUNNING' AND lease_until<=?)) ORDER BY created,id LIMIT 1""",
                (target,MAX_ATTEMPTS,now,now)).fetchone()
            if row is None:
                return None
            token = str(uuid4())
            db.execute("UPDATE jobs SET state='RUNNING',attempts=attempts+1,token=?,lease_until=? WHERE id=?",
                       (token,now+lease_seconds,row["id"]))
            return row["id"],token

    def finish(self, job_id, token, result, *, failed=False, permanent=False):
        # Fencing prevents expired or superseded workers from publishing results.
        if permanent and not failed:
            raise ValueError("Permanent failure requires failed=True.")
        encoded = json.dumps(result,ensure_ascii=False,allow_nan=False)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            now = self.clock()
            cur = db.execute("""UPDATE jobs SET
                state=CASE WHEN ?=0 THEN 'DONE' WHEN ?=1 OR attempts>=? THEN 'FAILED' ELSE 'QUEUED' END,
                result=?,token=NULL,
                lease_until=CASE WHEN ?=1 AND ?=0 AND attempts<?
                    THEN ? + ? * (CASE WHEN attempts=1 THEN 1 ELSE 2 END) ELSE NULL END
                WHERE id=? AND token=? AND state='RUNNING' AND lease_until>?""",
                (int(failed),int(permanent),MAX_ATTEMPTS,encoded,int(failed),int(permanent),
                 MAX_ATTEMPTS,now,RETRY_BASE_SECONDS,job_id,token,now))
            return cur.rowcount == 1

    def run_one(self, target, audit, lease_seconds=900):
        claim = self.claim(target, lease_seconds)
        if claim is None:
            return None
        job_id,token = claim
        try:
            result = audit(target)
        except Exception as exc:
            # Do not persist credentials, SQL errors, or personal records.
            published = self.finish(job_id,token,{"status":"FAILED","error_type":type(exc).__name__},
                                    failed=True,permanent=isinstance(exc,PermanentAuditError))
        else:
            published = self.finish(job_id,token,result)
        if not published:
            raise RuntimeError("Audit job lease expired or superseded; result not published.")
        return self.get(job_id)
