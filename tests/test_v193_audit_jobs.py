import tempfile
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from app.audit_jobs import AuditJobs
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

    def test_concurrent_claim_is_exclusive(self):
        self.q.enqueue(self.target)
        with ThreadPoolExecutor(max_workers=8) as pool:
            claims=list(pool.map(lambda _:self.q.claim(self.target),range(8)))
        self.assertEqual(sum(c is not None for c in claims),1)

    def test_bounded_failure_retries(self):
        jid=self.q.enqueue(self.target)
        def fail(t):
            raise RuntimeError("secret must not persist")
        for _ in range(3):
            self.q.run_one(self.target,fail)
        result=self.q.get(jid)
        self.assertEqual((result["state"],result["attempts"]),("FAILED",3))
        self.assertNotIn("secret",str(result))
        self.assertIsNone(self.q.claim(self.target))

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
