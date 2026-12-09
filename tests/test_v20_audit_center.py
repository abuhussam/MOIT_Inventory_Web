import json
import tempfile
import unittest
from pathlib import Path
from app.audit_jobs import AuditJobs
from app.audit_center import read_center


class AuditCenterTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.identity={"database":"ERP_AUDIT_FIXTURE","engine":"12.0","server":"PRIVATE-SERVER","created":"2026-01-01"}
        self.name="bound.sqlite3"
        self.queue=AuditJobs(self.root/self.name,binding=json.dumps(self.identity,sort_keys=True))

    def test_disabled_does_not_create_file(self):
        self.assertEqual(read_center(self.root,"")["status"],"NOT_CONFIGURED")
        before=list(self.root.iterdir())
        with self.assertRaises(ValueError):
            read_center(self.root,"missing.sqlite3")
        self.assertEqual(list(self.root.iterdir()),before)

    def test_reject_path_traversal(self):
        with self.assertRaises(ValueError):
            read_center(self.root,"../bound.sqlite3")

    def test_only_verified_bound_counts_no_raw_server_or_error(self):
        target=self.identity["database"]
        jid=self.queue.enqueue(target)
        self.queue.run_one(target,lambda _:{"clone_identity":self.identity,"status":"REVIEW_REQUIRED",
            "checks":{"opening_review":{"count":3,"status":"REVIEW_REQUIRED"},"journal_balance":{"count":0,"status":"PASS"}},
            "raw_error":"PRIVATE_ERROR"})
        self.queue.enqueue(target)
        result=read_center(self.root,self.name)
        done=next(j for j in result["jobs"] if j["id"]==jid)
        self.assertEqual(done["outcome"],"REVIEW_REQUIRED")
        self.assertEqual(done["checks"][0]["count"],3)
        self.assertNotIn("PRIVATE",json.dumps(result))
        self.assertEqual(result["scope"],"ISOLATED_READ_ONLY_COPY_NOT_LIVE")

    def test_wrong_identity_or_inconsistent_status_not_pass(self):
        target=self.identity["database"]
        self.queue.enqueue(target)
        self.queue.run_one(target,lambda _:{"clone_identity":dict(self.identity,engine="15.0"),"status":"CHECKS_PASSED","checks":{"test":{"count":0,"status":"PASS"}}})
        self.queue.enqueue(target)
        self.queue.run_one(target,lambda _:{"clone_identity":self.identity,"status":"CHECKS_PASSED","checks":{"test":{"count":1,"status":"DIFFERENCE"}}})
        self.assertTrue(all(j["outcome"]=="EVIDENCE_UNAVAILABLE" for j in read_center(self.root,self.name)["jobs"]))
