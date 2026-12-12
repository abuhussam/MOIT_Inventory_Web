import tempfile
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from app.audit_jobs import AuditJobs, PermanentAuditError, RETRY_BASE_SECONDS
from app.reconciliation import audit_cursor, CHECKS, REVIEW


class DurableAuditJobs(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"jobs.sqlite3"
        self.now=1000
        self.clock=lambda:self.now
        self.q=AuditJobs(self.path,self.clock)
        self.target="ERP_AUDIT_test"

    def test_restart_persists_queue_and_result(self):
        jid=self.q.enqueue(self.target)
        fresh=AuditJobs(self.path,self.clock)
        self.assertEqual(fresh.get(jid)["state"],"QUEUED")
        result=fresh.run_one(self.target,lambda t:{"status":"CHECKS_PASSED","target":t})
        self.assertEqual(result["state"],"DONE")
        self.assertEqual(AuditJobs(self.path,self.clock).get(jid),result)

    def test_expired_worker_cannot_publish(self):
        jid=self.q.enqueue(self.target)
        _,token=self.q.claim(self.target,lease_seconds=10)
        self.now+=11
        fresh=AuditJobs(self.path,self.clock)
        _,new_token=fresh.claim(self.target)
        self.assertFalse(self.q.finish(jid,token,{"old":True}))
        self.assertTrue(fresh.finish(jid,new_token,{"new":True}))
        self.assertEqual(fresh.get(jid)["result"],{"new":True})

    def test_finish_samples_clock_after_lock_acquisition(self):
        jid=self.q.enqueue(self.target)
        _,token=self.q.claim(self.target,lease_seconds=10)
        original=self.q.connect
        # Deterministic lock-delay simulation: the clock advances while the
        # connection's BEGIN IMMEDIATE is executing.
        owner=self
        class DelayedConnection:
            def __init__(self,db): self.db=db
            def __enter__(self): return self.db.__enter__()
            def __exit__(self,*args): return self.db.__exit__(*args)
            def close(self): self.db.close()
            def execute(self,sql,*args):
                result=self.db.execute(sql,*args)
                if sql=="BEGIN IMMEDIATE": owner.now+=11
                return result
        self.q.connect=lambda:DelayedConnection(original())
        try:
            self.assertFalse(self.q.finish(jid,token,{"status":"CHECKS_PASSED"}))
        finally:
            self.q.connect=original
        self.assertEqual(self.q.get(jid)["state"],"RUNNING")

    def test_claim_samples_clock_after_lock_acquisition(self):
        jid=self.q.enqueue(self.target)
        original=self.q.connect
        def delayed_connection():
            self.now+=11
            return original()
        self.q.connect=delayed_connection
        try:
            _,token=self.q.claim(self.target,lease_seconds=10)
        finally:
            self.q.connect=original
        self.assertTrue(self.q.finish(jid,token,{"status":"CHECKS_PASSED"}))

    def test_run_one_rejects_unpublished_result(self):
        jid=self.q.enqueue(self.target)
        def late_audit(target):
            self.now+=11
            return {"status":"CHECKS_PASSED"}
        with self.assertRaisesRegex(RuntimeError,"not published"):
            self.q.run_one(self.target,late_audit,lease_seconds=10)
        self.assertEqual(self.q.get(jid)["state"],"RUNNING")
        self.assertIsNone(self.q.get(jid)["result"])

    def test_concurrent_claim_is_exclusive(self):
        self.q.enqueue(self.target)
        with ThreadPoolExecutor(max_workers=8) as pool:
            claims=list(pool.map(lambda _:self.q.claim(self.target),range(8)))
        self.assertEqual(sum(c is not None for c in claims),1)

    def test_bounded_failure_retries(self):
        jid=self.q.enqueue(self.target)
        def fail(t):
            raise RuntimeError("secret must not persist")
        for attempt in range(3):
            self.assertIsNotNone(self.q.run_one(self.target,fail))
            if attempt < 2:
                self.assertIsNone(self.q.claim(self.target))
                self.now += RETRY_BASE_SECONDS * (attempt+1)-1
                self.assertIsNone(AuditJobs(self.path,self.clock).claim(self.target))
                self.now += 1
        result=self.q.get(jid)
        self.assertEqual((result["state"],result["attempts"]),("FAILED",3))
        self.assertNotIn("secret",str(result))
        self.assertIsNone(self.q.claim(self.target))

    def test_permanent_failure_does_not_retry(self):
        jid=self.q.enqueue(self.target)
        def fail(t):
            raise PermanentAuditError("private identity must not persist")
        self.q.run_one(self.target,fail)
        result=self.q.get(jid)
        self.assertEqual((result["state"],result["attempts"]),("FAILED",1))
        self.assertNotIn("private identity",str(result))
        self.now += 1000
        self.assertIsNone(self.q.claim(self.target))

    def test_delayed_job_does_not_block_other_work(self):
        jid=self.q.enqueue(self.target)
        _,token=self.q.claim(self.target)
        self.assertTrue(self.q.finish(jid,token,{"status":"FAILED"},failed=True))
        other=self.q.enqueue(self.target)
        self.assertEqual(self.q.run_one(self.target,lambda t:{"status":"CHECKS_PASSED"})["id"],other)
        self.assertEqual(self.q.get(jid)["state"],"QUEUED")
        self.now += RETRY_BASE_SECONDS
        self.assertEqual(self.q.run_one(self.target,lambda t:{"status":"CHECKS_PASSED"})["state"],"DONE")

    def test_target_isolation(self):
        with self.assertRaises(ValueError):
            self.q.enqueue("LocalInventoryDB")
        self.q.enqueue(self.target)
        self.assertIsNone(self.q.claim("ERP_AUDIT_other"))

    def test_expired_last_attempt_fails_without_replay(self):
        jid=self.q.enqueue(self.target)
        for _ in range(3):
            self.assertIsNotNone(self.q.claim(self.target,lease_seconds=1))
            self.now+=2
        self.assertIsNone(self.q.claim(self.target))
        self.assertEqual(self.q.get(jid)["state"],"FAILED")


class AuditEvidence(unittest.TestCase):
    def test_counts_not_missing_or_guessed(self):
        class Cursor:
            def execute(self,sql):
                self.value=1 if sql==REVIEW["purchase_return_cost_snapshot_missing"] else 0
                return self
            def fetchone(self):
                return (self.value,)
        r=audit_cursor(Cursor())
        self.assertEqual(r["status"],"REVIEW_REQUIRED")
        self.assertEqual(len(r["checks"]),len(CHECKS)+len(REVIEW))

    def test_missing_result_never_passes(self):
        class Cursor:
            def execute(self,sql):return self
            def fetchone(self):return None
        with self.assertRaises(RuntimeError):
            audit_cursor(Cursor())
