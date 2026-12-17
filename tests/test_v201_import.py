"""Real Excel import fixture and stock/catalog regressions."""
import unittest
from io import BytesIO
from unittest.mock import patch,Mock
from openpyxl import Workbook
from app.import_store import BulkImportService
from app.search_engine import InvertedPrefixIndex
from app.approvals_store import ApprovalsAndGuideService
import test_phase23_acceptance as fixture


class ImportIntegrity(unittest.TestCase):
    def setUp(self):
        self.case=fixture.IntegratedFinancialAcceptance()
        self.case.setUp()
        f=self.case.f
        self.svc=BulkImportService(f.store,f.master,f.acct,f.gl)
        a,b=[a["account_code"] for a in f.acct.list_accounts()
             if a['is_posting'] and a['is_active'] and not a['require_cost_center']][:2]
        self.headers=["voucher_ref","journal_date","description","account_code","debit","credit","currency_code","exchange_rate"]
        self.rows=[["0001","2026-01-10","اختبار",a,10,0,"",""],["0001","2026-01-10","اختبار",b,0,10,"",""]]

    def excel(self):
        book=Workbook()
        book.active.append(self.headers)
        for row in self.rows:
            book.active.append(row)
        out=BytesIO()
        book.save(out)
        book.close()
        return out.getvalue()

    def test_precision_and_conflicts(self):
        for idx,value in ((5,9.9999),(5,True),(1,"2026-01-11"),(2,"بيان آخر"),(7,-1)):
            with self.subTest(col=idx,value=value):
                old=self.rows[1][idx]
                self.rows[1][idx]=value
                self.assertFalse(self.svc.preview_import("journals",self.excel())["can_commit"])
                self.rows[1][idx]=old

    def test_missing_effective_rate(self):
        for r in self.rows:
            r[6]="USD"
        with patch.object(self.svc.acct,"get_effective_rate",side_effect=ValueError("missing")):
            self.assertFalse(self.svc.preview_import("journals",self.excel())["can_commit"])

    def test_ambiguous_columns(self):
        self.headers.append("مدين")
        with self.assertRaises(ValueError):
            self.svc.preview_import("journals",self.excel())

    def test_atomic_batch(self):
        self.rows += [["0002",*r[1:]] for r in self.rows]
        data=self.excel()
        before=self.case.snapshot()
        original=self.svc.gl.create_journal
        def fail(**kwargs):
            if "0002" in kwargs["description"]:
                raise RuntimeError("second journal")
            return original(**kwargs)
        with patch.object(self.svc.gl,"create_journal",side_effect=fail):
            with self.assertRaisesRegex(RuntimeError,"second journal"):
                self.svc.commit_import("journals",data,"skip",1)
        self.assertEqual(self.case.snapshot(),before)

    def test_identical_concurrent_retry(self):
        from concurrent.futures import ThreadPoolExecutor
        data=self.excel()
        before=len(self.svc.store.journal_headers)
        with ThreadPoolExecutor(5) as pool:
            results=list(pool.map(lambda _:self.svc.commit_import("journals",data,"skip",1),range(5)))
        self.assertEqual(len(self.svc.store.journal_headers),before+1)
        self.assertTrue(all(r==results[0] for r in results))

    def test_approval(self):
        policies=Mock()
        policies.get_effective_policies.return_value={"values":{"mod_maker_checker":True,"maker_checker_threshold":"10"}}
        self.svc.approvals=ApprovalsAndGuideService(self.svc.store,self.svc.gl,policies)
        response=self.svc.commit_import("journals",self.excel(),"skip",1)
        self.assertEqual(self.svc.store.journal_headers[-1]["status"],"DRAFT")
        self.assertEqual(self.svc.store.approval_requests[-1]["status"],"PENDING")
        self.assertEqual(response["pending_approval"],1)

    def test_long_codes(self):
        index=InvertedPrefixIndex()
        index.rebuild(["0001234567891","0001234567892"],lambda v:v)
        self.assertEqual(index.search("0001234567892",limit=1),["0001234567892"])
