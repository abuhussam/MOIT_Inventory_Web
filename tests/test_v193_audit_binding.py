import tempfile
import unittest
from pathlib import Path
from app.audit_jobs import AuditJobs
from acceptance.run_historical_audit import clone_identity
from app.routes_accounting import ExchangeRatePayload,QuickFxUpdatePayload
from app.routes_assets import AssetDisposalPayload
from pydantic import ValidationError


class AuditBinding(unittest.TestCase):
    def test_queue_server_binding(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"q.sqlite3"
            jobs=AuditJobs(p,binding="server-A")
            jid=jobs.enqueue("ERP_AUDIT_copy")
            self.assertEqual(AuditJobs(p,binding="server-A").get(jid)["state"],"QUEUED")
            for binding in ("server-B",None):
                with self.assertRaises(ValueError):
                    AuditJobs(p,binding=binding)

    def test_existing_unbound_jobs_not_silently_adopted(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"q.sqlite3"
            AuditJobs(p).enqueue("ERP_AUDIT_copy")
            with self.assertRaises(ValueError):
                AuditJobs(p,binding="server-A")

    def test_reject_read_write_database(self):
        class Cursor:
            def execute(self,sql):return self
            def fetchone(self):return ("ERP_AUDIT_copy","READ_WRITE","12.0","host","date")
        with self.assertRaises(RuntimeError):
            clone_identity(Cursor(),"ERP_AUDIT_copy")

    def test_reject_precision_lost_rates_and_disposal(self):
        for cls,kwargs in (
            (ExchangeRatePayload,dict(currency_id=1,rate_date="2026-01-01",exchange_rate="999999999999.999999")),
            (QuickFxUpdatePayload,dict(currency_id=1,exchange_rate="999999999999.999999")),
            (AssetDisposalPayload,dict(disposal_date="2026-01-01",proceeds_base="99999999999999.9999")),
        ):
            with self.assertRaises(ValidationError):
                cls(**kwargs)
