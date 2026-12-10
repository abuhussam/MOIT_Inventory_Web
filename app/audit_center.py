"""Read-only view of an explicitly selected historical audit queue.
No SQLite creation, job scheduling, SQL execution, or correction from HTTP.
"""
import json
import os
import sqlite3
from pathlib import Path
from contextlib import closing
from .audit_jobs import CLONE_NAME
from .config import BASE_DIR

MAX_RESULT_BYTES = 512 * 1024
STATES = {"QUEUED","RUNNING","DONE","FAILED"}
OUTCOMES = {"CHECKS_PASSED","DIFFERENCES","REVIEW_REQUIRED"}


def read_center(root, queue_name):
    if not queue_name:
        return {"status":"NOT_CONFIGURED","jobs":[]}
    # Deployment operator selects one queue basename; clients cannot choose a path.
    if Path(queue_name).name != queue_name or not queue_name.endswith(".sqlite3"):
        raise ValueError("Invalid audit queue selection")
    root=Path(root).resolve()
    path=root/queue_name
    if path.is_symlink() or not path.is_file() or path.resolve().parent!=root:
        raise ValueError("Audit queue unavailable")
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=2)) as db:
        db.execute("PRAGMA query_only=ON")
        bound=db.execute("SELECT binding FROM queue_binding WHERE id=1").fetchone()
        if not bound or len(bound[0])>16384:
            raise ValueError("Unbound audit queue")
        identity=json.loads(bound[0])
        target=identity.get("database")
        if not isinstance(target,str) or not CLONE_NAME.fullmatch(target):
            raise ValueError("Invalid audit identity")
        # Do not expose server, filesystem path, raw errors, or arbitrary result JSON.
        rows=db.execute("""SELECT id,state,attempts,created,
                           CASE WHEN length(CAST(result AS BLOB))<=? THEN result ELSE NULL END
                           FROM jobs WHERE target=? ORDER BY created DESC,id DESC LIMIT 50""",
                        (MAX_RESULT_BYTES,target)).fetchall()
    from .reconciliation import CHECKS, REVIEW
    expected=set(CHECKS)|set(REVIEW)
    jobs=[]
    for job_id,state,attempts,created,raw in rows:
        if state not in STATES:
            raise ValueError("Invalid job state")
        item={"id":job_id,"state":state,"attempts":attempts,"created":created,
              "outcome":None,"checks":[],"coverage":"NOT_VERIFIED","missing_current_checks":[]}
        if state=="DONE":
            result=json.loads(raw or "{}")
            if result.get("clone_identity")!=identity or result.get("status") not in OUTCOMES:
                item["outcome"]="EVIDENCE_UNAVAILABLE"
            else:
                checks=result.get("checks")
                if not isinstance(checks,dict) or not checks or len(checks)>500:
                    item["outcome"]="EVIDENCE_UNAVAILABLE"
                else:
                    for name,value in checks.items():
                        if (not isinstance(name,str) or not name.isascii() or not name.replace("_","").isalnum()
                            or not isinstance(value,dict) or type(value.get("count")) is not int or value["count"]<0
                            or value.get("status") not in {"PASS","DIFFERENCE","REVIEW_REQUIRED"}
                            or (value["status"]=="PASS")!=(value["count"]==0)):
                            raise ValueError("Invalid audit check")
                        item["checks"].append({"name":name,"count":value["count"],"status":value["status"]})
                    derived=("DIFFERENCES" if any(x["status"]=="DIFFERENCE" for x in item["checks"]) else
                             "REVIEW_REQUIRED" if any(x["status"]=="REVIEW_REQUIRED" for x in item["checks"]) else "CHECKS_PASSED")
                    item["outcome"]=derived if derived==result["status"] else "EVIDENCE_UNAVAILABLE"
                    if item["outcome"]!="EVIDENCE_UNAVAILABLE":
                        missing=sorted(expected-set(checks))
                        item["missing_current_checks"]=missing
                        item["coverage"]="MISSING_CURRENT_CHECK_NAMES" if missing else "ALL_CURRENT_CHECK_NAMES_PRESENT"
                        # Names alone are not proof of identical query revisions.
                        item["query_revision_verified"]=False
        jobs.append(item)
    return {"status":"AVAILABLE","target":target,"engine":str(identity.get("engine") or "")[:64],
            "jobs":jobs,"current_check_count":len(expected),"scope":"ISOLATED_READ_ONLY_COPY_NOT_LIVE",
            "limitations":["historical opening evidence required","not a production or external balance certification"]}


def configured_center():
    try:
        return read_center(BASE_DIR/"audit-jobs",os.environ.get("MOIT_AUDIT_CENTER_QUEUE",""))
    except (OSError,ValueError,TypeError,AttributeError,sqlite3.Error):
        return {"status":"EVIDENCE_UNAVAILABLE","jobs":[]}
