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


    def test_http_export_permissions_and_historical_coverage(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        from types import SimpleNamespace
        from unittest.mock import patch
        from app.routes_audit import build_audit_router
        target=self.identity["database"]
        self.queue.enqueue(target)
        self.queue.run_one(target,lambda _:{"clone_identity":self.identity,"status":"CHECKS_PASSED",
                        "checks":{"old_check":{"count":0,"status":"PASS"}}})
        result=read_center(self.root,self.name)
        self.assertEqual(result["jobs"][0]["coverage"],"MISSING_CURRENT_CHECK_NAMES")
        self.assertTrue(result["jobs"][0]["missing_current_checks"])
        self.assertFalse(result["jobs"][0]["query_revision_verified"])
        session=SimpleNamespace(permissions={"AuditLog":{"can_view":True,"can_print":False}})
        app=FastAPI()
        app.include_router(build_audit_router(None,lambda:session))
        with TestClient(app) as client, patch("app.audit_center.configured_center",return_value=result):
            endpoint="/api/audit/financial-integrity/export"
            self.assertEqual(client.get(endpoint).status_code,403)
            session.permissions["AuditLog"]["can_print"]=True
            response=client.get(endpoint)
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.headers["cache-control"],"no-store")
            self.assertIn("attachment",response.headers["content-disposition"])
            self.assertEqual(response.json()["report"],result)
            self.assertNotIn("PRIVATE",response.text)
            session.permissions["AuditLog"]["can_view"]=False
            self.assertEqual(client.get(endpoint).status_code,403)
        session.permissions["AuditLog"]["can_view"]=True
        with TestClient(app) as client, patch("app.audit_center.configured_center",return_value={"status":"NOT_CONFIGURED","jobs":[]}):
            self.assertEqual(client.get(endpoint).status_code,409)
