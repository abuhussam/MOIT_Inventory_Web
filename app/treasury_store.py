"""ERP Phase 3 — Treasury, Cash Boxes, Banks, Receipt/Payment Vouchers & Cheques Service (v13.2).

Enforces strict accounting invariants in both SQL Server & Demo Mode:
  - Every Cash Box & Bank Account links to an active posting leaf account in ChartOfAccounts
    (or auto-creates a dedicated sub-account under 1101 / 1102 when account_id is omitted)
  - Every Receipt/Payment Voucher posts a balanced Double-Entry Journal in GeneralLedgerService
  - Voucher Cancellation NEVER deletes records; it posts an immutable Reversal Journal (and blocks if linked cheque is already CLEARED)
  - Cheques follow strict state machine: PENDING -> CLEARED | BOUNCED | CANCELLED (each transition posts automatic balanced GL)
  - Live Cash Box & Bank Account balances are computed directly from posted JournalLines
"""
from __future__ import annotations
from .posting_transaction import financial_operation, catalog_write, finish_sql_cursor
from .amounts import quant, product, stock_quantity, decimal_value, positive_amount, legacy_exact_number, legacy_input_number, add_amount, subtract_amount

import datetime as dt
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional

from .accounting_store import AccountingCoreService
from .db import DataStore, DemoDataStore, SqlServerDataStore
from .gl_store import GeneralLedgerService
from .validators import validate_document_references, document_caption, nvarchar, validate_date_range, validate_finite_number, validate_iso_date

VOUCHER_TYPE_AR = {"RECEIPT": "سند قبض", "PAYMENT": "سند صرف"}
METHOD_AR = {"CASH": "نقدي (صندوق)", "BANK": "تحويل بنكي", "CHEQUE": "شيك مؤجل"}
VOUCHER_STATUS_AR = {"POSTED": "مرحّل", "CANCELLED": "ملغى بقيد عكسي", "PENDING_APPROVAL": "بانتظار الاعتماد", "REJECTED": "مرفوض"}
CHEQUE_TYPE_AR = {"INCOMING": "شيك وارد (تحصيل)", "OUTGOING": "شيك صادر (سداد)"}
CHEQUE_STATUS_AR = {
    "PENDING": "تحت التحصيل / معلق",
    "CLEARED": "محصّل / مصروف",
    "BOUNCED": "مرتجع (مرفوض)",
    "CANCELLED": "ملغى",
}


class TreasuryService:
    """Enterprise Treasury & Post-Dated Cheques Service for SQL Server & Demo Mode."""

    def __init__(self, store: DataStore, acct_svc: AccountingCoreService, gl_svc: GeneralLedgerService):
        self.store = store
        self.acct = acct_svc
        self.gl = gl_svc
        self.is_demo = isinstance(store, DemoDataStore)
        self.approvals = None
        if self.is_demo:
            self._init_demo_treasury()

    def _init_demo_treasury(self) -> None:
        s: DemoDataStore = self.store  # type: ignore
        if hasattr(s, "_treasury_ready"):
            return
        s._treasury_ready = True  # type: ignore

        # Ensure leaf accounts 110101 and 110201 exist in demo COA
        accts = self.acct.list_accounts(include_inactive=True)
        by_code = {a["account_code"]: a for a in accts}
        if "110101" not in by_code and "1101" in by_code:
            res = self.acct.create_account({
                "account_code": "110101",
                "account_name": "الصندوق الرئيسي",
                "parent_account_id": by_code["1101"]["account_id"],
                "is_posting": True,
                "require_cost_center": False,
            }, actor_id=1)
            by_code["110101"] = res
        if "110201" not in by_code and "1102" in by_code:
            res = self.acct.create_account({
                "account_code": "110201",
                "account_name": "الحساب البنكي الرئيسي",
                "parent_account_id": by_code["1102"]["account_id"],
                "is_posting": True,
                "require_cost_center": False,
            }, actor_id=1)
            by_code["110201"] = res

        # Ensure PDC_PAYABLE setting exists
        if "2102" in by_code:
            s.accounting_settings.setdefault("PDC_PAYABLE", by_code["2102"]["account_id"])  # type: ignore

        branches = self.acct.list_branches()
        main_br = next((b for b in branches if b.get("is_main")), branches[0])
        curs = self.acct.list_currencies()
        base_cur = next((c for c in curs if c.get("is_base")), curs[0])
        now_iso = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        s.cash_boxes = [  # type: ignore
            {
                "cash_box_id": 1,
                "box_code": "BOX-01",
                "box_name": "الصندوق الرئيسي",
                "branch_id": int(main_br["branch_id"]),
                "account_id": int(by_code["110101"]["account_id"]),
                "currency_id": int(base_cur["currency_id"]),
                "is_active": True,
                "created_at": now_iso,
            }
        ]
        s.bank_accounts = [  # type: ignore
            {
                "bank_account_id": 1,
                "bank_code": "BNK-01",
                "bank_name": "الحساب البنكي الرئيسي",
                "account_number": "0001-000001",
                "iban": "",
                "branch_id": int(main_br["branch_id"]),
                "account_id": int(by_code["110201"]["account_id"]),
                "currency_id": int(base_cur["currency_id"]),
                "is_active": True,
                "created_at": now_iso,
            }
        ]
        s.treasury_vouchers = []  # type: ignore
        s.cheques = []  # type: ignore
        s.invoice_settlement_allocations = []  # type: ignore

    # ---------------- LIVE ACCOUNT BALANCES FROM GL ----------------
    def _get_account_balances_map(self, account_ids: List[int]) -> Dict[int, float]:
        if not account_ids:
            return {}
        id_set = {int(x) for x in account_ids}
        balances = {aid: 0.0 for aid in id_set}
        if self.is_demo:
            valid_jvs = {
                int(h["journal_id"])
                for h in self.store.journal_headers  # type: ignore
                if h["status"] in ("POSTED", "REVERSED")
            }
            for ln in self.store.journal_lines:  # type: ignore
                aid = int(ln["account_id"])
                if aid in id_set and int(ln["journal_id"]) in valid_jvs:
                    balances[aid] = legacy_exact_number(decimal_value(balances[aid]) + decimal_value(ln["debit_base"]) - decimal_value(ln["credit_base"]))
            return balances

        sql_store: SqlServerDataStore = self.store  # type: ignore
        placeholders = ",".join("?" for _ in id_set)
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                f"""
                SELECT L.AccountId, ISNULL(SUM(L.DebitBase - L.CreditBase), 0)
                FROM dbo.JournalLines L
                INNER JOIN dbo.JournalHeaders H ON H.JournalId = L.JournalId
                WHERE H.Status IN (N'POSTED', N'REVERSED') AND L.AccountId IN ({placeholders})
                GROUP BY L.AccountId;
                """,
                tuple(id_set),
            )
            for r in cur.fetchall():
                balances[int(r[0])] = legacy_exact_number(r[1])
        return balances

    def _resolve_or_create_treasury_account(
        self, account_id: Optional[int], parent_code: str, name: str, actor_id: int
    ) -> int:
        accts = self.acct.list_accounts(include_inactive=True)
        by_id = {int(a["account_id"]): a for a in accts}
        if account_id:
            acc = by_id.get(int(account_id))
            if not acc or not acc["is_active"] or not acc["is_posting"]:
                raise ValueError("الحساب المحاسبي المحدد غير صالح أو غير طرفي أو موقوف.")
            return int(acc["account_id"])
        parent = next((a for a in accts if a["account_code"] == parent_code), None)
        if not parent:
            raise ValueError(f"تعذّر العثور على الحساب الأب ({parent_code}) في شجرة الحسابات.")
        created = self.acct.create_account(
            {
                "account_name": name,
                "parent_account_id": int(parent["account_id"]),
                "is_posting": True,
                "require_cost_center": False,
            },
            actor_id=actor_id,
        )
        return int(created["account_id"])

    # ---------------- CASH BOXES ----------------
    def attach_approvals(self, approvals_svc: Any) -> None:
        self.approvals = approvals_svc

    def list_cash_boxes(self, include_inactive: bool = False) -> List[Dict[str, Any]]:
        branches = {b["branch_id"]: b["branch_name"] for b in self.acct.list_branches()}
        curs = {c["currency_id"]: c for c in self.acct.list_currencies()}
        accts = {a["account_id"]: a for a in self.acct.list_accounts(include_inactive=True)}

        if self.is_demo:
            rows = [dict(x) for x in self.store.cash_boxes if include_inactive or x["is_active"]]  # type: ignore
        else:
            sql_store: SqlServerDataStore = self.store  # type: ignore
            with sql_store._connect() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    SELECT CashBoxId, BoxCode, BoxName, BranchId, AccountId, CurrencyId, IsActive
                    FROM dbo.CashBoxes
                    WHERE (? = 1 OR IsActive = 1)
                    ORDER BY BoxCode ASC;
                    """,
                    (1 if include_inactive else 0,),
                )
                rows = [
                    {
                        "cash_box_id": int(r[0]), "box_code": str(r[1]), "box_name": str(r[2]),
                        "branch_id": int(r[3]), "account_id": int(r[4]), "currency_id": int(r[5]),
                        "is_active": bool(r[6]),
                    }
                    for r in cur.fetchall()
                ]
        bal_map = self._get_account_balances_map([r["account_id"] for r in rows])
        for r in rows:
            acc = accts.get(r["account_id"], {})
            cur_obj = curs.get(r["currency_id"], {})
            r["branch_name"] = branches.get(r["branch_id"], "")
            r["account_code"] = acc.get("account_code", "")
            r["account_name"] = acc.get("account_name", "")
            r["currency_code"] = cur_obj.get("currency_code", "")
            r["balance_base"] = bal_map.get(r["account_id"], 0.0)
        return rows

    @catalog_write
    def create_cash_box(self, data: Dict[str, Any], actor_id: int) -> Dict[str, Any]:
        code = nvarchar(str(data.get("box_code") or "").upper(), 30)
        name = nvarchar(data.get("box_name") or "", 150)
        if not name:
            raise ValueError("اسم الصندوق النقدي إلزامي.")
        branches = self.acct.list_branches()
        br_id = int(data.get("branch_id") or next((b["branch_id"] for b in branches if b.get("is_main")), branches[0]["branch_id"]))
        curs = self.acct.list_currencies()
        cur_id = int(data.get("currency_id") or next((c["currency_id"] for c in curs if c.get("is_base")), curs[0]["currency_id"]))
        if not any(b["branch_id"] == br_id and b["is_active"] for b in branches):
            raise ValueError("الفرع غير موجود أو موقوف.")
        if not any(c["currency_id"] == cur_id and c["is_active"] for c in curs):
            raise ValueError("العملة غير موجودة أو موقوفة.")
        acc_id = self._resolve_or_create_treasury_account(data.get("account_id"), "1101", name, actor_id)

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            if not code:
                code = f"BOX-{len(s.cash_boxes) + 1:02d}"  # type: ignore
            if any(x["box_code"].upper() == code for x in s.cash_boxes):  # type: ignore
                raise ValueError(f"كود الصندوق ({code}) مستخدم مسبقاً.")
            new_id = max((int(x["cash_box_id"]) for x in s.cash_boxes), default=0) + 1  # type: ignore
            row = {
                "cash_box_id": new_id, "box_code": code, "box_name": name,
                "branch_id": br_id, "account_id": acc_id, "currency_id": cur_id,
                "is_active": True, "created_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
            s.cash_boxes.append(row)  # type: ignore
            self.store.write_audit_log("CashBoxes", new_id, "ADD", f"إضافة صندوق {code} — {name}", actor_id)
            return next(x for x in self.list_cash_boxes(True) if x["cash_box_id"] == new_id)

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            if not code:
                cur.execute("SELECT ISNULL(MAX(CashBoxId), 0) + 1 FROM dbo.CashBoxes WITH (UPDLOCK, HOLDLOCK);")
                code = f"BOX-{int(cur.fetchone()[0]):02d}"
            cur.execute("SELECT 1 FROM dbo.CashBoxes WHERE UPPER(BoxCode) = ?;", (code,))
            if cur.fetchone():
                raise ValueError(f"كود الصندوق ({code}) مستخدم مسبقاً.")
            cur.execute(
                """
                INSERT INTO dbo.CashBoxes (BoxCode, BoxName, BranchId, AccountId, CurrencyId, IsActive)
                OUTPUT INSERTED.CashBoxId
                VALUES (?, ?, ?, ?, ?, 1);
                """,
                (code, name, br_id, acc_id, cur_id),
            )
            new_id = int(cur.fetchone()[0])
            finish_sql_cursor(cur)
        self.store.write_audit_log("CashBoxes", new_id, "ADD", f"إضافة صندوق {code} — {name}", actor_id)
        return next(x for x in self.list_cash_boxes(True) if x["cash_box_id"] == new_id)

    @catalog_write
    def update_cash_box(self, cash_box_id: int, data: Dict[str, Any], actor_id: int) -> Dict[str, Any]:
        name = nvarchar(data.get("box_name") or "", 150)
        if not name:
            raise ValueError("اسم الصندوق النقدي إلزامي.")
        is_active = bool(data.get("is_active", True))
        if self.is_demo:
            box = next((x for x in self.store.cash_boxes if int(x["cash_box_id"]) == int(cash_box_id)), None)  # type: ignore
            if not box:
                raise KeyError("الصندوق غير موجود.")
            box["box_name"] = name
            box["is_active"] = is_active
            if data.get("branch_id"):
                box["branch_id"] = int(data["branch_id"])
            self.store.write_audit_log("CashBoxes", int(cash_box_id), "EDIT", f"تعديل صندوق {box['box_code']}", actor_id)
            return next(x for x in self.list_cash_boxes(True) if x["cash_box_id"] == int(cash_box_id))

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "UPDATE dbo.CashBoxes SET BoxName = ?, IsActive = ? WHERE CashBoxId = ?;",
                (name, 1 if is_active else 0, int(cash_box_id)),
            )
            if cur.rowcount == 0:
                raise KeyError("الصندوق غير موجود.")
            finish_sql_cursor(cur)
        self.store.write_audit_log("CashBoxes", int(cash_box_id), "EDIT", f"تعديل صندوق #{cash_box_id}", actor_id)
        return next(x for x in self.list_cash_boxes(True) if x["cash_box_id"] == int(cash_box_id))

    # ---------------- BANK ACCOUNTS ----------------
    def list_bank_accounts(self, include_inactive: bool = False) -> List[Dict[str, Any]]:
        branches = {b["branch_id"]: b["branch_name"] for b in self.acct.list_branches()}
        curs = {c["currency_id"]: c for c in self.acct.list_currencies()}
        accts = {a["account_id"]: a for a in self.acct.list_accounts(include_inactive=True)}

        if self.is_demo:
            rows = [dict(x) for x in self.store.bank_accounts if include_inactive or x["is_active"]]  # type: ignore
        else:
            sql_store: SqlServerDataStore = self.store  # type: ignore
            with sql_store._connect() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    SELECT BankAccountId, BankCode, BankName, AccountNumber, IBAN, BranchId, AccountId, CurrencyId, IsActive
                    FROM dbo.BankAccounts
                    WHERE (? = 1 OR IsActive = 1)
                    ORDER BY BankCode ASC;
                    """,
                    (1 if include_inactive else 0,),
                )
                rows = [
                    {
                        "bank_account_id": int(r[0]), "bank_code": str(r[1]), "bank_name": str(r[2]),
                        "account_number": str(r[3] or ""), "iban": str(r[4] or ""),
                        "branch_id": int(r[5]), "account_id": int(r[6]), "currency_id": int(r[7]),
                        "is_active": bool(r[8]),
                    }
                    for r in cur.fetchall()
                ]
        bal_map = self._get_account_balances_map([r["account_id"] for r in rows])
        for r in rows:
            acc = accts.get(r["account_id"], {})
            cur_obj = curs.get(r["currency_id"], {})
            r["branch_name"] = branches.get(r["branch_id"], "")
            r["account_code"] = acc.get("account_code", "")
            r["account_name"] = acc.get("account_name", "")
            r["currency_code"] = cur_obj.get("currency_code", "")
            r["balance_base"] = bal_map.get(r["account_id"], 0.0)
        return rows

    @catalog_write
    def create_bank_account(self, data: Dict[str, Any], actor_id: int) -> Dict[str, Any]:
        code = nvarchar(str(data.get("bank_code") or "").upper(), 30)
        name = nvarchar(data.get("bank_name") or "", 150)
        acc_num = nvarchar(data.get("account_number") or "", 80)
        iban = nvarchar(data.get("iban") or "", 80)
        if not name:
            raise ValueError("اسم البنك / الحساب البنكي إلزامي.")
        branches = self.acct.list_branches()
        br_id = int(data.get("branch_id") or next((b["branch_id"] for b in branches if b.get("is_main")), branches[0]["branch_id"]))
        curs = self.acct.list_currencies()
        cur_id = int(data.get("currency_id") or next((c["currency_id"] for c in curs if c.get("is_base")), curs[0]["currency_id"]))
        if not any(b["branch_id"] == br_id and b["is_active"] for b in branches):
            raise ValueError("الفرع غير موجود أو موقوف.")
        if not any(c["currency_id"] == cur_id and c["is_active"] for c in curs):
            raise ValueError("العملة غير موجودة أو موقوفة.")
        acc_id = self._resolve_or_create_treasury_account(data.get("account_id"), "1102", name, actor_id)

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            if not code:
                code = f"BNK-{len(s.bank_accounts) + 1:02d}"  # type: ignore
            if any(x["bank_code"].upper() == code for x in s.bank_accounts):  # type: ignore
                raise ValueError(f"كود البنك ({code}) مستخدم مسبقاً.")
            new_id = max((int(x["bank_account_id"]) for x in s.bank_accounts), default=0) + 1  # type: ignore
            row = {
                "bank_account_id": new_id, "bank_code": code, "bank_name": name,
                "account_number": acc_num, "iban": iban,
                "branch_id": br_id, "account_id": acc_id, "currency_id": cur_id,
                "is_active": True, "created_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
            s.bank_accounts.append(row)  # type: ignore
            self.store.write_audit_log("BankAccounts", new_id, "ADD", f"إضافة حساب بنكي {code} — {name}", actor_id)
            return next(x for x in self.list_bank_accounts(True) if x["bank_account_id"] == new_id)

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            if not code:
                cur.execute("SELECT ISNULL(MAX(BankAccountId), 0) + 1 FROM dbo.BankAccounts WITH (UPDLOCK, HOLDLOCK);")
                code = f"BNK-{int(cur.fetchone()[0]):02d}"
            cur.execute("SELECT 1 FROM dbo.BankAccounts WHERE UPPER(BankCode) = ?;", (code,))
            if cur.fetchone():
                raise ValueError(f"كود البنك ({code}) مستخدم مسبقاً.")
            cur.execute(
                """
                INSERT INTO dbo.BankAccounts (BankCode, BankName, AccountNumber, IBAN, BranchId, AccountId, CurrencyId, IsActive)
                OUTPUT INSERTED.BankAccountId
                VALUES (?, ?, ?, ?, ?, ?, ?, 1);
                """,
                (code, name, acc_num, iban, br_id, acc_id, cur_id),
            )
            new_id = int(cur.fetchone()[0])
            finish_sql_cursor(cur)
        self.store.write_audit_log("BankAccounts", new_id, "ADD", f"إضافة حساب بنكي {code} — {name}", actor_id)
        return next(x for x in self.list_bank_accounts(True) if x["bank_account_id"] == new_id)

    @catalog_write
    def update_bank_account(self, bank_account_id: int, data: Dict[str, Any], actor_id: int) -> Dict[str, Any]:
        name = nvarchar(data.get("bank_name") or "", 150)
        if not name:
            raise ValueError("اسم البنك إلزامي.")
        acc_num = nvarchar(data.get("account_number") or "", 80)
        iban = nvarchar(data.get("iban") or "", 80)
        is_active = bool(data.get("is_active", True))
        if self.is_demo:
            bnk = next((x for x in self.store.bank_accounts if int(x["bank_account_id"]) == int(bank_account_id)), None)  # type: ignore
            if not bnk:
                raise KeyError("الحساب البنكي غير موجود.")
            bnk["bank_name"] = name
            bnk["account_number"] = acc_num
            bnk["iban"] = iban
            bnk["is_active"] = is_active
            self.store.write_audit_log("BankAccounts", int(bank_account_id), "EDIT", f"تعديل حساب بنكي {bnk['bank_code']}", actor_id)
            return next(x for x in self.list_bank_accounts(True) if x["bank_account_id"] == int(bank_account_id))

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "UPDATE dbo.BankAccounts SET BankName = ?, AccountNumber = ?, IBAN = ?, IsActive = ? WHERE BankAccountId = ?;",
                (name, acc_num, iban, 1 if is_active else 0, int(bank_account_id)),
            )
            if cur.rowcount == 0:
                raise KeyError("الحساب البنكي غير موجود.")
            finish_sql_cursor(cur)
        self.store.write_audit_log("BankAccounts", int(bank_account_id), "EDIT", f"تعديل حساب بنكي #{bank_account_id}", actor_id)
        return next(x for x in self.list_bank_accounts(True) if x["bank_account_id"] == int(bank_account_id))

    # ---------------- REALIZED FX SETTLEMENT HELPERS (v18.0 P2, IAS 21.28) ----------------
    def _resolve_fx_gain_loss_accounts(self) -> tuple[int, int]:
        accts = self.acct.list_accounts(include_inactive=True)
        gain_acc = next((int(a["account_id"]) for a in accts if str(a.get("account_code")) == "4202" and a.get("is_posting")), 0)
        loss_acc = next((int(a["account_id"]) for a in accts if str(a.get("account_code")) == "5204" and a.get("is_posting")), 0)
        if not gain_acc or not loss_acc:
            raise ValueError("حسابا أرباح وخسائر فروق العملة (4202 / 5204) غير مهيأين في شجرة الحسابات.")
        return gain_acc, loss_acc

    def list_voucher_allocations(self, voucher_id: int) -> List[Dict[str, Any]]:
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            return [dict(x) for x in getattr(s, "invoice_settlement_allocations", []) if int(x["voucher_id"]) == int(voucher_id)]
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT AllocationId, VoucherId, InvoiceType, InvoiceId, CurrencyId,
                       InvoiceRate, SettlementRate, AllocatedForeign, AllocatedBaseAtInvoice,
                       AllocatedBaseAtSettlement, RealizedFxDiffBase, IsReversed
                FROM dbo.InvoiceSettlementAllocations
                WHERE VoucherId = ?
                ORDER BY AllocationId ASC;
                """,
                (int(voucher_id),),
            )
            return [
                {
                    "allocation_id": int(r[0]), "voucher_id": int(r[1]), "invoice_type": str(r[2]),
                    "invoice_id": int(r[3]), "currency_id": int(r[4]),
                    "invoice_rate": legacy_exact_number(r[5],6), "settlement_rate": legacy_exact_number(r[6],6),
                    "allocated_foreign": legacy_exact_number(r[7]), "allocated_base_at_invoice": legacy_exact_number(r[8]),
                    "allocated_base_at_settlement": legacy_exact_number(r[9]),
                    "realized_fx_diff_base": legacy_exact_number(r[10]), "is_reversed": bool(r[11]),
                }
                for r in cur.fetchall()
            ]

    def list_open_invoices(
        self,
        voucher_type: str,
        counter_account_id: Optional[int] = None,
        currency_id: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """List open credit AR/AP invoices available for voucher settlement allocation."""
        vt = str(voucher_type or "").strip().upper()
        if vt not in ("RECEIPT", "PAYMENT"):
            raise ValueError("نوع السند يجب أن يكون RECEIPT أو PAYMENT.")
        inv_type = "SALES" if vt == "RECEIPT" else "PURCHASE"
        curs = {c["currency_id"]: c for c in self.acct.list_currencies()}

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            allocs = getattr(s, "invoice_settlement_allocations", [])
            alloc_map: Dict[int, float] = {}
            for a in allocs:
                if a["invoice_type"] == inv_type and not a.get("is_reversed"):
                    alloc_map[int(a["invoice_id"])] = add_amount(alloc_map.get(int(a["invoice_id"]), 0.0), a["allocated_foreign"])

            if inv_type == "SALES":
                parties = {int(c["customer_id"]): c for c in getattr(s, "customers", [])}
                invs = getattr(s, "sales_invoices", [])
                party_key, party_name_key = "customer_id", "customer_name"
            else:
                parties = {int(p["supplier_id"]): p for p in getattr(s, "suppliers", [])}
                invs = getattr(s, "purchase_invoices", [])
                party_key, party_name_key = "supplier_id", "supplier_name"

            out: List[Dict[str, Any]] = []
            for inv in invs:
                if inv.get("status") != "POSTED" or inv.get("payment_type") not in (("CREDIT","MIXED") if inv_type=="SALES" else ("CREDIT",)):
                    continue
                iid = int(inv["invoice_id"])
                cid = int(inv["currency_id"])
                if currency_id and cid != int(currency_id):
                    continue
                party = parties.get(int(inv[party_key]), {})
                p_acc = int(party.get("account_id") or 0)
                if counter_account_id and p_acc and p_acc != int(counter_account_id):
                    continue
                net_f = legacy_exact_number(inv["net_total_foreign"])
                inv_rate = legacy_exact_number(inv["exchange_rate"], 6)
                alloc_f = alloc_map.get(iid, 0.0)
                if inv.get("payment_type")=="MIXED":
                    from .pos_mixed_store import evidence
                    credit=[r for r in evidence(self.store,iid) if r["method"]=="CREDIT"]
                    if not credit or credit[0]["account_id"]!=p_acc:
                        continue
                    alloc_f=legacy_exact_number(inv["paid_amount_base"])
                elif alloc_f <= 0 and float(inv.get("paid_amount_base") or 0.0) > 0 and inv_rate > 0:
                    alloc_f = legacy_exact_number(decimal_value(inv["paid_amount_base"]) / decimal_value(inv_rate))
                # v19.0.1 Fix 2: Deduct active POSTED Credit/Debit Note returns on this invoice
                ret_list = getattr(s, "sales_returns", []) if inv_type == "SALES" else getattr(s, "purchase_returns", [])
                note_type = "CREDIT_NOTE" if inv_type == "SALES" else "DEBIT_NOTE"
                ret_f = sum((
                    decimal_value(r["net_total_foreign"])
                    for r in ret_list
                    if int(r.get("original_invoice_id") or 0) == iid
                    and r.get("status") == "POSTED"
                    and r.get("refund_type") == note_type
                ), Decimal(0))
                rem_f = legacy_exact_number(decimal_value(net_f) - decimal_value(alloc_f) - ret_f)
                if rem_f <= 0:
                    continue
                out.append({
                    "invoice_type": inv_type,
                    "invoice_id": iid,
                    "invoice_no": str(inv["invoice_no"]),
                    "invoice_date": str(inv["invoice_date"]),
                    "party_id": int(inv[party_key]),
                    "party_name": str(party.get(party_name_key) or ""),
                    "account_id": p_acc,
                    "currency_id": cid,
                    "currency_code": curs.get(cid, {}).get("currency_code", ""),
                    "invoice_rate": inv_rate,
                    "net_total_foreign": net_f,
                    "allocated_foreign": alloc_f,
                    "remaining_foreign": rem_f,
                    "remaining_base_at_invoice": product(rem_f, inv_rate),
                })
            out.sort(key=lambda x: (x["invoice_date"], x["invoice_id"]))
            return out

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            if inv_type == "SALES":
                cur.execute(
                    """
                    SELECT I.InvoiceId, I.InvoiceNo, CONVERT(NVARCHAR(10), I.InvoiceDate, 23),
                           I.CustomerId, C.CustomerName, C.AccountId,
                           I.CurrencyId, I.ExchangeRate, I.NetTotalForeign, I.PaidAmountBase,
                           CASE WHEN I.PaymentType=N'MIXED' THEN I.PaidAmountBase ELSE ISNULL((SELECT SUM(A.AllocatedForeign) FROM dbo.InvoiceSettlementAllocations A
                                   WHERE A.InvoiceType = N'SALES' AND A.InvoiceId = I.InvoiceId AND A.IsReversed = 0), 0) END,
                           ISNULL((SELECT SUM(R.NetTotalForeign) FROM dbo.SalesReturns R
                                   WHERE R.OriginalInvoiceId=I.InvoiceId AND R.Status=N'POSTED' AND R.RefundType=N'CREDIT_NOTE'),0)
                    FROM dbo.SalesInvoices I
                    INNER JOIN dbo.Customers C ON C.CustomerId = I.CustomerId
                    WHERE I.Status = N'POSTED' AND I.PaymentType IN (N'CREDIT',N'MIXED')
                      AND (I.PaymentType=N'CREDIT' OR EXISTS (SELECT 1 FROM dbo.PosInvoicePayments P WHERE P.InvoiceId=I.InvoiceId AND P.Method=N'CREDIT' AND P.AccountId=C.AccountId AND P.TargetId=I.CustomerId))
                      AND (? IS NULL OR I.CurrencyId = ?)
                      AND (? IS NULL OR C.AccountId = ?)
                    ORDER BY I.InvoiceDate ASC, I.InvoiceId ASC;
                    """,
                    (currency_id, currency_id, counter_account_id, counter_account_id),
                )
            else:
                cur.execute(
                    """
                    SELECT I.InvoiceId, I.InvoiceNo, CONVERT(NVARCHAR(10), I.InvoiceDate, 23),
                           I.SupplierId, S.SupplierName, S.AccountId,
                           I.CurrencyId, I.ExchangeRate, I.NetTotalForeign, I.PaidAmountBase,
                           ISNULL((SELECT SUM(A.AllocatedForeign) FROM dbo.InvoiceSettlementAllocations A
                                   WHERE A.InvoiceType = N'PURCHASE' AND A.InvoiceId = I.InvoiceId AND A.IsReversed = 0), 0),
                           ISNULL((SELECT SUM(R.NetTotalForeign) FROM dbo.PurchaseReturns R
                                   WHERE R.OriginalInvoiceId=I.InvoiceId AND R.Status=N'POSTED' AND R.RefundType=N'DEBIT_NOTE'),0)
                    FROM dbo.PurchaseInvoices I
                    INNER JOIN dbo.Suppliers S ON S.SupplierId = I.SupplierId
                    WHERE I.Status = N'POSTED' AND I.PaymentType = N'CREDIT'
                      AND (? IS NULL OR I.CurrencyId = ?)
                      AND (? IS NULL OR S.AccountId = ?)
                    ORDER BY I.InvoiceDate ASC, I.InvoiceId ASC;
                    """,
                    (currency_id, currency_id, counter_account_id, counter_account_id),
                )
            out = []
            for r in cur.fetchall():
                inv_rate = legacy_exact_number(r[7], 6)
                net_f = legacy_exact_number(r[8])
                paid_b = decimal_value(r[9])
                alloc_f = legacy_exact_number(r[10])
                if alloc_f <= 0 and paid_b > 0 and inv_rate > 0:
                    alloc_f = legacy_exact_number(paid_b / decimal_value(inv_rate))
                rem_f = legacy_exact_number(decimal_value(net_f) - decimal_value(alloc_f) - decimal_value(r[11]))
                if rem_f <= 0:
                    continue
                cid = int(r[6])
                out.append({
                    "invoice_type": inv_type,
                    "invoice_id": int(r[0]),
                    "invoice_no": str(r[1]),
                    "invoice_date": str(r[2]),
                    "party_id": int(r[3]),
                    "party_name": str(r[4] or ""),
                    "account_id": int(r[5]),
                    "currency_id": cid,
                    "currency_code": curs.get(cid, {}).get("currency_code", ""),
                    "invoice_rate": inv_rate,
                    "net_total_foreign": net_f,
                    "allocated_foreign": alloc_f,
                    "remaining_foreign": rem_f,
                    "remaining_base_at_invoice": product(rem_f, inv_rate),
                })
            return out

    # ---------------- TREASURY VOUCHERS (RECEIPT & PAYMENT) ----------------
    @financial_operation
    def create_voucher(self, data: Dict[str, Any], actor_id: int, *, _pending=None) -> Dict[str, Any]:
        validate_document_references(data)
        vtype = str(data.get("voucher_type") or "").strip().upper()
        if vtype not in ("RECEIPT", "PAYMENT"):
            raise ValueError("نوع السند يجب أن يكون RECEIPT (قبض) أو PAYMENT (صرف).")
        method = str(data.get("payment_method") or "CASH").strip().upper()
        if method not in ("CASH", "BANK", "CHEQUE"):
            raise ValueError("طريقة الدفع يجب أن تكون CASH أو BANK أو CHEQUE.")

        vdate = validate_iso_date(data.get("voucher_date"), "تاريخ السند")
        desc = nvarchar(data.get("description") or "", 400)
        if not desc:
            raise ValueError("البيان العام للسند إلزامي.")
        party = nvarchar(data.get("party_name") or "", 200)
        amt_f = positive_amount(data.get("amount_foreign"))
        counter_acc_id = int(data.get("counter_account_id") or 0)
        if counter_acc_id <= 0:
            raise ValueError("يجب اختيار الحساب المقابل.")
        cc_id = int(data["cost_center_id"]) if data.get("cost_center_id") not in (None, "", 0) else None

        # Currency & FX rate
        curs = {c["currency_id"]: c for c in self.acct.list_currencies()}
        base_cur = next((c for c in curs.values() if c["is_base"]), None)
        if not base_cur:
            raise ValueError("لم يتم تعيين عملة أساسية للنظام.")
        cur_id = int(data.get("currency_id") or base_cur["currency_id"])
        cur_obj = curs.get(cur_id)
        if not cur_obj or not cur_obj.get("is_active", True):
            raise ValueError("العملة المحددة غير موجودة.")
        if cur_obj["is_base"]:
            rate = 1.0
        else:
            raw_rate = data.get("exchange_rate")
            if raw_rate not in (None, "", 0):
                rate = positive_amount(raw_rate, 6)
            else:
                rate = self.acct.get_effective_rate(cur_id, vdate)
        amt_f, rate = positive_amount(amt_f), positive_amount(rate, 6)
        if amt_f <= 0 or rate <= 0 or product(amt_f, rate) <= 0:
            raise ValueError("قيمة السند بعد التقريب يجب أن تكون موجبة.")
        amt_b = product(amt_f, rate)

        # Resolve Branch & Treasury Account
        branches = self.acct.list_branches()
        if not branches:
            raise ValueError("لا يوجد فرع معرّف.")
        br_id = int(data.get("branch_id") or next((b["branch_id"] for b in branches if b.get("is_main")), branches[0]["branch_id"]))
        if not any(b["branch_id"] == br_id and b.get("is_active", True) for b in branches):
            raise ValueError("الفرع غير موجود أو موقوف.")
        if cc_id is not None and not any(c["cost_center_id"] == cc_id for c in
                                         self.acct.list_cost_centers(include_inactive=False)):
            raise ValueError("مركز التكلفة غير موجود أو موقوف.")
        settings = self.gl.get_settings()

        cash_box_id: Optional[int] = None
        bank_acc_id: Optional[int] = None
        cheque_no = nvarchar(data.get("cheque_no") or "", 60)
        cheque_due = str(data.get("cheque_due_date") or "").strip()
        cheque_bank_name = nvarchar(data.get("cheque_bank_name") or "", 150)

        if method == "CASH":
            boxes = {b["cash_box_id"]: b for b in self.list_cash_boxes(include_inactive=False)}
            cash_box_id = int(data.get("cash_box_id") or 0)
            if cash_box_id not in boxes:
                raise ValueError("يجب اختيار صندوق نقدي نشط.")
            treasury_gl_acc = int(boxes[cash_box_id]["account_id"])
        elif method == "BANK":
            banks = {b["bank_account_id"]: b for b in self.list_bank_accounts(include_inactive=False)}
            bank_acc_id = int(data.get("bank_account_id") or 0)
            if bank_acc_id not in banks:
                raise ValueError("يجب اختيار حساب بنكي نشط.")
            treasury_gl_acc = int(banks[bank_acc_id]["account_id"])
        else:  # CHEQUE
            if not cheque_no:
                raise ValueError("رقم الشيك إلزامي عند اختيار طريقة الدفع (شيك مؤجل).")
            cheque_due = validate_iso_date(cheque_due, "تاريخ استحقاق الشيك")
            if data.get("bank_account_id"):
                bank_acc_id = int(data["bank_account_id"])
            if vtype == "RECEIPT":
                treasury_gl_acc = int(settings.get("PDC_RECEIVABLE") or 0)
                if not treasury_gl_acc:
                    raise ValueError("حساب حافظة الشيكات تحت التحصيل (1103) غير مهيأ في إعدادات النظام.")
            else:
                treasury_gl_acc = int(settings.get("PDC_PAYABLE") or 0)
                if not treasury_gl_acc:
                    raise ValueError("حساب الشيكات الصادرة تحت السداد (2102) غير مهيأ في إعدادات النظام.")

        if treasury_gl_acc == counter_acc_id:
            raise ValueError("لا يمكن أن يكون الحساب المقابل مطابقاً لحساب الخزينة/البنك/الشيكات نفسه.")

        # Validate optional invoice settlement allocations & compute IAS 21.28 Realized FX
        raw_allocs = data.get("allocations") or []
        prepared_allocs: List[Dict[str, Any]] = []
        total_alloc_f = 0.0
        total_fx_diff = 0.0
        expected_inv_type = "SALES" if vtype == "RECEIPT" else "PURCHASE"

        if raw_allocs:
            open_invs = {
                int(x["invoice_id"]): x
                for x in self.list_open_invoices(vtype, counter_account_id=counter_acc_id, currency_id=cur_id)
            }
            selected_party = data.get("party_id")
            if selected_party is None:
                if self.is_demo:
                    candidates = self.store.customers if vtype == "RECEIPT" else self.store.suppliers
                    count = sum(p.get("account_id") == counter_acc_id for p in candidates)
                else:
                    table = "Customers" if vtype == "RECEIPT" else "Suppliers"
                    with self.store._connect() as conn:
                        cur = conn.cursor()
                        cur.execute(f"SELECT COUNT(*) FROM dbo.{table} WHERE AccountId=?", (counter_acc_id,))
                        count = cur.fetchone()[0]
                if count > 1:
                    raise ValueError("حدّد الطرف عند تسوية فاتورة على حساب مشترك.")
            seen_iids = set()
            for a_idx, a in enumerate(raw_allocs, start=1):
                itype = str(a.get("invoice_type") or expected_inv_type).strip().upper()
                if itype != expected_inv_type:
                    raise ValueError(f"تخصيص السطر {a_idx}: نوع الفاتورة ({itype}) لا يطابق نوع السند ({vtype}).")
                iid = int(a.get("invoice_id") or 0)
                if iid in seen_iids:
                    raise ValueError(f"لا يمكن تكرار نفس الفاتورة (#{iid}) أكثر من مرة في نفس السند.")
                seen_iids.add(iid)
                inv = open_invs.get(iid)
                if not inv:
                    raise ValueError(f"الفاتورة (#{iid}) غير مفتوحة أو بعملة مختلفة عن عملة السند.")
                if selected_party is None:
                    selected_party = inv["party_id"]
                if int(selected_party) != inv["party_id"] or inv["account_id"] != counter_acc_id:
                    raise ValueError("الطرف أو حساب الفاتورة لا يطابق السند.")
                if vdate < inv["invoice_date"]:
                    raise ValueError("تاريخ السند يسبق تاريخ الفاتورة.")
                af = legacy_exact_number(round(legacy_input_number(a.get("allocated_foreign")), 4))
                if af <= 0 or decimal_value(af) > decimal_value(inv["remaining_foreign"]):
                    raise ValueError(
                        f"مبلغ تسوية الفاتورة {inv['invoice_no']} ({af:,.4f}) يتجاوز المتبقي المفتوح ({float(inv['remaining_foreign']):,.4f})."
                    )
                inv_rate = float(inv["invoice_rate"])
                base_at_inv = product(af, inv_rate)
                base_at_set = product(af, rate)
                fx_diff = legacy_exact_number(decimal_value(base_at_set) - decimal_value(base_at_inv)) if vtype == "RECEIPT" else legacy_exact_number(decimal_value(base_at_inv) - decimal_value(base_at_set))
                total_alloc_f = add_amount(total_alloc_f, af)
                total_fx_diff = add_amount(total_fx_diff, fx_diff)
                prepared_allocs.append({
                    "invoice_type": expected_inv_type,
                    "invoice_id": iid,
                    "invoice_no": inv["invoice_no"],
                    "currency_id": cur_id,
                    "invoice_rate": inv_rate,
                    "settlement_rate": round(rate, 6),
                    "allocated_foreign": af,
                    "allocated_base_at_invoice": base_at_inv,
                    "allocated_base_at_settlement": base_at_set,
                    "realized_fx_diff_base": fx_diff,
                })
            if decimal_value(total_alloc_f) > decimal_value(amt_f):
                raise ValueError(
                    f"إجمالي المبالغ المخصصة للفواتير ({total_alloc_f:,.4f}) يتجاوز مبلغ السند ({amt_f:,.4f})."
                )

        # Build balanced Double-Entry Journal lines (with IAS 21.28 Realized FX lines when applicable)
        unalloc_f = subtract_amount(amt_f, total_alloc_f)
        base_cur_id = int(base_cur["currency_id"])
        lines: List[Dict[str, Any]] = []

        if vtype == "RECEIPT":
            lines.append({
                "account_id": treasury_gl_acc, "cost_center_id": None,
                "currency_id": cur_id, "exchange_rate": rate,
                "debit_foreign": amt_f, "credit_foreign": 0.0,
                "line_notes": f"قبض ({METHOD_AR[method]}) {party}".strip(),
            })
            if prepared_allocs:
                for pa in prepared_allocs:
                    lines.append({
                        "account_id": counter_acc_id, "cost_center_id": cc_id,
                        "currency_id": cur_id, "exchange_rate": pa["invoice_rate"],
                        "debit_foreign": 0.0, "credit_foreign": pa["allocated_foreign"],
                        "line_notes": f"تسوية فاتورة مبيعات {pa['invoice_no']} (سعر الفاتورة {pa['invoice_rate']})",
                    })
                if unalloc_f > 0:
                    lines.append({
                        "account_id": counter_acc_id, "cost_center_id": cc_id,
                        "currency_id": cur_id, "exchange_rate": rate,
                        "debit_foreign": 0.0, "credit_foreign": unalloc_f,
                        "line_notes": f"دفعة على الحساب — {desc}",
                    })
            else:
                lines.append({
                    "account_id": counter_acc_id, "cost_center_id": cc_id,
                    "currency_id": cur_id, "exchange_rate": rate,
                    "debit_foreign": 0.0, "credit_foreign": amt_f,
                    "line_notes": desc,
                })
            src_mod = "TREASURY_RV"
        else:
            if prepared_allocs:
                for pa in prepared_allocs:
                    lines.append({
                        "account_id": counter_acc_id, "cost_center_id": cc_id,
                        "currency_id": cur_id, "exchange_rate": pa["invoice_rate"],
                        "debit_foreign": pa["allocated_foreign"], "credit_foreign": 0.0,
                        "line_notes": f"تسوية فاتورة مشتريات {pa['invoice_no']} (سعر الفاتورة {pa['invoice_rate']})",
                    })
                if unalloc_f > 0:
                    lines.append({
                        "account_id": counter_acc_id, "cost_center_id": cc_id,
                        "currency_id": cur_id, "exchange_rate": rate,
                        "debit_foreign": unalloc_f, "credit_foreign": 0.0,
                        "line_notes": f"دفعة على الحساب — {desc}",
                    })
            else:
                lines.append({
                    "account_id": counter_acc_id, "cost_center_id": cc_id,
                    "currency_id": cur_id, "exchange_rate": rate,
                    "debit_foreign": amt_f, "credit_foreign": 0.0,
                    "line_notes": desc,
                })
            lines.append({
                "account_id": treasury_gl_acc, "cost_center_id": None,
                "currency_id": cur_id, "exchange_rate": rate,
                "debit_foreign": 0.0, "credit_foreign": amt_f,
                "line_notes": f"صرف ({METHOD_AR[method]}) {party}".strip(),
            })
            src_mod = "TREASURY_PV"

        if total_fx_diff != 0:
            gain_acc_id, loss_acc_id = self._resolve_fx_gain_loss_accounts()
            if total_fx_diff > 0:
                lines.append({
                    "account_id": gain_acc_id, "cost_center_id": cc_id,
                    "currency_id": base_cur_id, "exchange_rate": 1.0,
                    "debit_foreign": 0.0, "credit_foreign": abs(total_fx_diff),
                    "line_notes": f"أرباح فروق عملة محققة عند التسوية (IAS 21.28) — {desc}",
                })
            else:
                lines.append({
                    "account_id": loss_acc_id, "cost_center_id": cc_id,
                    "currency_id": base_cur_id, "exchange_rate": 1.0,
                    "debit_foreign": abs(total_fx_diff), "credit_foreign": 0.0,
                    "line_notes": f"خسائر فروق عملة محققة عند التسوية (IAS 21.28) — {desc}",
                })

        # The voucher and journal headers preserve the complete source text.
        # A derived journal line has only 300 units, so refer to its header
        # rather than truncating the description or creating an unpostable draft.
        for line in lines:
            note = line["line_notes"]
            if len(note.encode("utf-16-le")) > 600 and desc and note.endswith(desc):
                line["line_notes"] = note[:-len(desc)] + "راجع البيان الكامل في رأس القيد"
        journal_description = document_caption(f"{VOUCHER_TYPE_AR[vtype]} ({METHOD_AR[method]}): ", desc)
        prefix = "RV" if vtype == "RECEIPT" else "PV"
        now_iso = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # v19.0.1 Fix 1: Enforce Optional Maker-Checker inside Treasury business path (zero GL/cash/party/allocation effect while PENDING_APPROVAL)
        if _pending is not None:
            expected = dict(voucher_type=vtype, payment_method=method, voucher_date=vdate,
                            branch_id=br_id, cash_box_id=cash_box_id, bank_account_id=bank_acc_id,
                            counter_account_id=counter_acc_id, cost_center_id=cc_id, currency_id=cur_id,
                            exchange_rate=round(rate, 6), amount_foreign=round(amt_f, 4), amount_base=amt_b,
                            party_name=party, description=desc)
            if any(_pending[3].get(k) != value for k, value in expected.items()):
                raise ValueError("بيانات السند لا تطابق طلب الاعتماد.")
        if _pending is None and self.approvals is not None and self.approvals.requires_approval(amt_b):
            # A draft must not queue an invalid or inactive posting account.
            # The checker validates again, against the current master data.
            self.gl._prepare_and_validate_lines(vdate, lines)
            # The original request id owns the submission receipt. Approval is a
            # separate conditional transition, not a second submit with the same id.
            clean_payload = {k: v for k, v in data.items() if not str(k).startswith("_") and k != "request_id"}
            clean_payload["exchange_rate"] = round(rate, 6)
            clean_payload["amount_foreign"] = round(amt_f, 4)
            if self.is_demo:
                s_d: DemoDataStore = self.store  # type: ignore
                new_id = max((int(v["voucher_id"]) for v in s_d.treasury_vouchers), default=0) + 1  # type: ignore
                vno = f"{prefix}-{vdate[:4]}-{new_id:06d}"
                vrow = {
                    "voucher_id": new_id, "voucher_no": vno, "voucher_type": vtype, "payment_method": method,
                    "voucher_date": vdate, "branch_id": br_id, "cash_box_id": cash_box_id, "bank_account_id": bank_acc_id,
                    "counter_account_id": counter_acc_id, "cost_center_id": cc_id, "currency_id": cur_id,
                    "exchange_rate": round(rate, 6), "amount_foreign": round(amt_f, 4), "amount_base": amt_b,
                    "party_name": party, "description": desc, "status": "PENDING_APPROVAL", "version": 1,
                    "pending_payload": clean_payload,
                    "journal_id": None, "reversal_journal_id": None, "created_by": actor_id, "created_at": now_iso,
                }
                s_d.treasury_vouchers.append(vrow)  # type: ignore
            else:
                sql_store: SqlServerDataStore = self.store  # type: ignore
                import json as _json
                with sql_store._connect() as conn:
                    cur = conn.cursor()
                    cur.execute("SELECT ISNULL(MAX(VoucherId), 0) + 1 FROM dbo.TreasuryVouchers WITH (UPDLOCK, HOLDLOCK);")
                    seq = int(cur.fetchone()[0])
                    vno = f"{prefix}-{vdate[:4]}-{seq:06d}"
                    cur.execute(
                        """
                        INSERT INTO dbo.TreasuryVouchers
                            (VoucherNo, VoucherType, PaymentMethod, VoucherDate, BranchId, CashBoxId, BankAccountId,
                             CounterAccountId, CostCenterId, CurrencyId, ExchangeRate, AmountForeign, AmountBase,
                             PartyName, Description, Status, JournalId, CreatedBy)
                        OUTPUT INSERTED.VoucherId
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, N'PENDING_APPROVAL', NULL, ?);
                        """,
                        (vno, vtype, method, vdate, br_id, cash_box_id, bank_acc_id,
                         counter_acc_id, cc_id, cur_id, round(rate, 6), round(amt_f, 4), amt_b,
                         party, desc, actor_id),
                    )
                    new_id = int(cur.fetchone()[0])
                    conn.commit()
                vrow = {
                    "voucher_id": new_id, "voucher_no": vno, "voucher_type": vtype, "payment_method": method,
                    "voucher_date": vdate, "branch_id": br_id, "cash_box_id": cash_box_id, "bank_account_id": bank_acc_id,
                    "counter_account_id": counter_acc_id, "cost_center_id": cc_id, "currency_id": cur_id,
                    "exchange_rate": round(rate, 6), "amount_foreign": round(amt_f, 4), "amount_base": amt_b,
                    "party_name": party, "description": desc, "status": "PENDING_APPROVAL", "version": 1,
                    "journal_id": None, "created_by": actor_id,
                }
            req = self.approvals.submit_request(
                module_code="TREASURY",
                entity_type="TREASURY_VOUCHER",
                entity_id=new_id,
                document_no=vno,
                amount_base=amt_b,
                summary_ar=document_caption(f"{VOUCHER_TYPE_AR[vtype]} ({METHOD_AR[method]}) بانتظار الاعتماد: ", desc),
                maker_user_id=actor_id,
                payload={"version": 1, "voucher_data": clean_payload, "evaluated_amount_base": amt_b, "evaluated_rate": round(rate, 6)},
            )
            self.store.write_audit_log("TreasuryVouchers", new_id, "PENDING_APPROVAL", f"{vno} بمبلغ {amt_b:,.2f} بانتظار الاعتماد", actor_id)
            return {**vrow, "pending_approval": True, "approval_request": req}

        if self.is_demo:
            jv = self.gl.create_journal(
                journal_date=vdate,
                description=journal_description,
                lines=lines,
                actor_id=actor_id,
                branch_id=br_id,
                source_module=src_mod,
                status_val="POSTED",
            )
            jv_id = int(jv["journal_id"])
            s: DemoDataStore = self.store  # type: ignore
            if _pending is not None:
                new_id, vno, checker, current = _pending
            else:
                new_id = max((int(v["voucher_id"]) for v in s.treasury_vouchers), default=0) + 1  # type: ignore
                vno = f"{prefix}-{vdate[:4]}-{new_id:06d}"
            vrow = {
                "voucher_id": new_id, "voucher_no": vno, "voucher_type": vtype, "payment_method": method,
                "voucher_date": vdate, "branch_id": br_id, "cash_box_id": cash_box_id, "bank_account_id": bank_acc_id,
                "counter_account_id": counter_acc_id, "cost_center_id": cc_id, "currency_id": cur_id,
                "exchange_rate": round(rate, 6), "amount_foreign": round(amt_f, 4), "amount_base": amt_b,
                "party_name": party, "description": desc, "status": "POSTED",
                "journal_id": jv_id, "reversal_journal_id": None, "created_by": actor_id, "created_at": now_iso,
            }
            if _pending is None:
                s.treasury_vouchers.append(vrow)  # type: ignore
            else:
                vrow.update(created_at=current["created_at"], approved_by=checker)
                current.clear()
                current.update(vrow)
            chq_id = None
            if method == "CHEQUE":
                chq_id = max((int(c["cheque_id"]) for c in s.cheques), default=0) + 1  # type: ignore
                s.cheques.append({  # type: ignore
                    "cheque_id": chq_id, "cheque_no": cheque_no,
                    "cheque_type": "INCOMING" if vtype == "RECEIPT" else "OUTGOING",
                    "voucher_id": new_id, "bank_name": cheque_bank_name, "bank_account_id": bank_acc_id,
                    "issue_date": vdate, "due_date": cheque_due, "party_name": party,
                    "counter_account_id": counter_acc_id, "branch_id": br_id, "currency_id": cur_id,
                    "exchange_rate": round(rate, 6), "amount_foreign": round(amt_f, 4), "amount_base": amt_b,
                    "status": "PENDING", "clearing_journal_id": None, "status_notes": "",
                    "created_by": actor_id, "created_at": now_iso,
                })
            if prepared_allocs:
                if not hasattr(s, "invoice_settlement_allocations"):
                    s.invoice_settlement_allocations = []  # type: ignore
                next_aid = max((int(a["allocation_id"]) for a in s.invoice_settlement_allocations), default=0) + 1  # type: ignore
                inv_list = getattr(s, "sales_invoices", []) if expected_inv_type == "SALES" else getattr(s, "purchase_invoices", [])
                for idx_a, pa in enumerate(prepared_allocs):
                    s.invoice_settlement_allocations.append({  # type: ignore
                        "allocation_id": next_aid + idx_a,
                        "voucher_id": new_id,
                        **pa,
                        "is_reversed": False,
                        "created_by": actor_id,
                        "created_at": now_iso,
                    })
                    target_inv = next((x for x in inv_list if int(x["invoice_id"]) == int(pa["invoice_id"])), None)
                    if target_inv is not None:
                        target_inv["paid_amount_base"] = add_amount(target_inv.get("paid_amount_base") or 0.0, pa["allocated_base_at_invoice"])
            fx_note = f" (فرق صرف محقق {total_fx_diff:+,.2f})" if total_fx_diff != 0 else ""
            self.store.write_audit_log("TreasuryVouchers", new_id, "ADD", f"{vno} بمبلغ {amt_b:,.2f}{fx_note}", actor_id)
            out = self.get_voucher(new_id)
            out["cheque_id"] = chq_id
            out["realized_fx_diff_base"] = total_fx_diff
            return out

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            conn.autocommit = False
            try:
                jv = self.gl.create_journal(
                    journal_date=vdate,
                    description=journal_description,
                    lines=lines,
                    actor_id=actor_id,
                    branch_id=br_id,
                    source_module=src_mod,
                    status_val="POSTED",
                    conn=conn,
                )
                jv_id = int(jv["journal_id"])
                cur = conn.cursor()

                if _pending is not None:
                    new_id, vno, checker, current = _pending
                    cur.execute("""UPDATE dbo.TreasuryVouchers
                        SET Status=N'POSTED', JournalId=?
                        OUTPUT inserted.VoucherId
                        WHERE VoucherId=? AND Status=N'PENDING_APPROVAL' AND JournalId IS NULL AND CreatedBy=?""",
                        (jv_id, new_id, actor_id))
                    if cur.fetchone() is None:
                        raise ValueError("تغيّرت حالة سند الخزينة قبل اكتمال الترحيل.")
                else:
                    cur.execute("SELECT ISNULL(MAX(VoucherId), 0) + 1 FROM dbo.TreasuryVouchers WITH (UPDLOCK, HOLDLOCK);")
                    seq = int(cur.fetchone()[0])
                    vno = f"{prefix}-{vdate[:4]}-{seq:06d}"
                    cur.execute(
                        """
                        INSERT INTO dbo.TreasuryVouchers
                            (VoucherNo, VoucherType, PaymentMethod, VoucherDate, BranchId, CashBoxId, BankAccountId,
                             CounterAccountId, CostCenterId, CurrencyId, ExchangeRate, AmountForeign, AmountBase,
                             PartyName, Description, Status, JournalId, CreatedBy)
                        OUTPUT INSERTED.VoucherId
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, N'POSTED', ?, ?);
                        """,
                        (
                            vno, vtype, method, vdate, br_id, cash_box_id, bank_acc_id,
                            counter_acc_id, cc_id, cur_id, round(rate, 6), round(amt_f, 4), amt_b,
                            party, desc, jv_id, actor_id,
                        ),
                    )
                    new_id = int(cur.fetchone()[0])
                chq_id = None
                if method == "CHEQUE":
                    cur.execute(
                        """
                        INSERT INTO dbo.Cheques
                            (ChequeNo, ChequeType, VoucherId, BankName, BankAccountId, IssueDate, DueDate,
                             PartyName, CounterAccountId, BranchId, CurrencyId, ExchangeRate, AmountForeign, AmountBase,
                             Status, StatusNotes, CreatedBy)
                        OUTPUT INSERTED.ChequeId
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, N'PENDING', N'', ?);
                        """,
                        (
                            cheque_no, "INCOMING" if vtype == "RECEIPT" else "OUTGOING", new_id,
                            cheque_bank_name, bank_acc_id, vdate, cheque_due, party, counter_acc_id,
                            br_id, cur_id, round(rate, 6), round(amt_f, 4), amt_b, actor_id,
                        ),
                    )
                    chq_id = int(cur.fetchone()[0])
                for pa in prepared_allocs:
                    cur.execute(
                        """
                        INSERT INTO dbo.InvoiceSettlementAllocations
                            (VoucherId, InvoiceType, InvoiceId, CurrencyId, InvoiceRate, SettlementRate,
                             AllocatedForeign, AllocatedBaseAtInvoice, AllocatedBaseAtSettlement, RealizedFxDiffBase, IsReversed, CreatedBy)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?);
                        """,
                        (
                            new_id, pa["invoice_type"], pa["invoice_id"], pa["currency_id"],
                            pa["invoice_rate"], pa["settlement_rate"], pa["allocated_foreign"],
                            pa["allocated_base_at_invoice"], pa["allocated_base_at_settlement"],
                            pa["realized_fx_diff_base"], actor_id,
                        ),
                    )
                    if pa["invoice_type"] == "SALES":
                        cur.execute(
                            "UPDATE dbo.SalesInvoices SET PaidAmountBase = PaidAmountBase + ? WHERE InvoiceId = ?;",
                            (pa["allocated_base_at_invoice"], pa["invoice_id"]),
                        )
                    else:
                        cur.execute(
                            "UPDATE dbo.PurchaseInvoices SET PaidAmountBase = PaidAmountBase + ? WHERE InvoiceId = ?;",
                            (pa["allocated_base_at_invoice"], pa["invoice_id"]),
                        )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        fx_note = f" (فرق صرف محقق {total_fx_diff:+,.2f})" if total_fx_diff != 0 else ""
        self.store.write_audit_log("TreasuryVouchers", new_id, "ADD", f"{vno} بمبلغ {amt_b:,.2f}{fx_note}", actor_id)
        out = self.get_voucher(new_id)
        out["cheque_id"] = chq_id
        out["realized_fx_diff_base"] = total_fx_diff
        return out

    def _enrich_voucher(self, v: Dict[str, Any], bmap, boxes, banks, accts, curs) -> Dict[str, Any]:
        acc = accts.get(v["counter_account_id"], {})
        cur = curs.get(v["currency_id"], {})
        return {
            **v,
            "voucher_type_ar": VOUCHER_TYPE_AR.get(v["voucher_type"], v["voucher_type"]),
            "payment_method_ar": METHOD_AR.get(v["payment_method"], v["payment_method"]),
            "status_ar": VOUCHER_STATUS_AR.get(v["status"], v["status"]),
            "branch_name": bmap.get(v["branch_id"], ""),
            "cash_box_name": boxes.get(v["cash_box_id"], {}).get("box_name", "—") if v.get("cash_box_id") else "—",
            "bank_name": banks.get(v["bank_account_id"], {}).get("bank_name", "—") if v.get("bank_account_id") else "—",
            "counter_account_code": acc.get("account_code", ""),
            "counter_account_name": acc.get("account_name", ""),
            "currency_code": cur.get("currency_code", ""),
        }

    def list_vouchers(
        self,
        voucher_type: str = "",
        payment_method: str = "",
        status_filter: str = "",
        date_from: str = "",
        date_to: str = "",
        search: str = "",
        page: int = 1,
        page_size: int = 25,
    ) -> Dict[str, Any]:
        bmap = {b["branch_id"]: b["branch_name"] for b in self.acct.list_branches()}
        boxes = {b["cash_box_id"]: b for b in self.list_cash_boxes(True)}
        banks = {b["bank_account_id"]: b for b in self.list_bank_accounts(True)}
        accts = {a["account_id"]: a for a in self.acct.list_accounts(include_inactive=True)}
        curs = {c["currency_id"]: c for c in self.acct.list_currencies()}

        vt = voucher_type.strip().upper()
        pm = payment_method.strip().upper()
        st = status_filter.strip().upper()
        df = date_from.strip()
        dt_to = date_to.strip()
        q = search.strip().lower()
        if df and dt_to:
            validate_date_range(validate_iso_date(df, "من تاريخ"), validate_iso_date(dt_to, "إلى تاريخ"))

        if self.is_demo:
            rows = list(self.store.treasury_vouchers)  # type: ignore
            if vt:
                rows = [r for r in rows if r["voucher_type"] == vt]
            if pm:
                rows = [r for r in rows if r["payment_method"] == pm]
            if st:
                rows = [r for r in rows if r["status"] == st]
            if df:
                rows = [r for r in rows if r["voucher_date"] >= df]
            if dt_to:
                rows = [r for r in rows if r["voucher_date"] <= dt_to]
            if q:
                rows = [r for r in rows if q in r["voucher_no"].lower() or q in r["description"].lower() or q in r["party_name"].lower()]
            rows.sort(key=lambda x: (x["voucher_date"], x["voucher_id"]), reverse=True)
            total = len(rows)
            start = (page - 1) * page_size
            items = [self._enrich_voucher(r, bmap, boxes, banks, accts, curs) for r in rows[start:start + page_size]]
            return {"items": items, "total_count": total, "page": page, "page_size": page_size, "total_pages": max(1, (total + page_size - 1) // page_size)}

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            where = """
                WHERE (? = N'' OR VoucherType = ?)
                  AND (? = N'' OR PaymentMethod = ?)
                  AND (? = N'' OR Status = ?)
                  AND (? = N'' OR VoucherDate >= CAST(? AS DATE))
                  AND (? = N'' OR VoucherDate <= CAST(? AS DATE))
                  AND (? = N'' OR LOWER(VoucherNo) LIKE N'%' + ? + N'%' OR LOWER(Description) LIKE N'%' + ? + N'%' OR LOWER(PartyName) LIKE N'%' + ? + N'%')
            """
            params = (vt, vt, pm, pm, st, st, df, df or "1900-01-01", dt_to, dt_to or "2999-12-31", q, q, q, q)
            cur.execute(f"SELECT COUNT(*) FROM dbo.TreasuryVouchers {where};", params)
            total = int(cur.fetchone()[0])
            offset = (page - 1) * page_size
            cur.execute(
                f"""
                SELECT VoucherId, VoucherNo, VoucherType, PaymentMethod, CONVERT(NVARCHAR(10), VoucherDate, 23),
                       BranchId, CashBoxId, BankAccountId, CounterAccountId, CostCenterId, CurrencyId,
                       ExchangeRate, AmountForeign, AmountBase, PartyName, Description, Status, JournalId, ReversalJournalId
                FROM dbo.TreasuryVouchers {where}
                ORDER BY VoucherDate DESC, VoucherId DESC
                OFFSET ? ROWS FETCH NEXT ? ROWS ONLY;
                """,
                params + (offset, page_size),
            )
            items = []
            for r in cur.fetchall():
                raw = {
                    "voucher_id": int(r[0]), "voucher_no": str(r[1]), "voucher_type": str(r[2]),
                    "payment_method": str(r[3]), "voucher_date": str(r[4]), "branch_id": int(r[5]),
                    "cash_box_id": int(r[6]) if r[6] is not None else None,
                    "bank_account_id": int(r[7]) if r[7] is not None else None,
                    "counter_account_id": int(r[8]),
                    "cost_center_id": int(r[9]) if r[9] is not None else None,
                    "currency_id": int(r[10]), "exchange_rate": legacy_exact_number(r[11],6),
                    "amount_foreign": legacy_exact_number(r[12]), "amount_base": legacy_exact_number(r[13]),
                    "party_name": str(r[14] or ""), "description": str(r[15]),
                    "status": str(r[16]), "journal_id": int(r[17]) if r[17] is not None else None,
                    "reversal_journal_id": int(r[18]) if r[18] is not None else None,
                }
                items.append(self._enrich_voucher(raw, bmap, boxes, banks, accts, curs))
        return {"items": items, "total_count": total, "page": page, "page_size": page_size, "total_pages": max(1, (total + page_size - 1) // page_size)}

    def get_voucher(self, voucher_id: int) -> Dict[str, Any]:
        bmap = {b["branch_id"]: b["branch_name"] for b in self.acct.list_branches()}
        boxes = {b["cash_box_id"]: b for b in self.list_cash_boxes(True)}
        banks = {b["bank_account_id"]: b for b in self.list_bank_accounts(True)}
        accts = {a["account_id"]: a for a in self.acct.list_accounts(include_inactive=True)}
        curs = {c["currency_id"]: c for c in self.acct.list_currencies()}

        if self.is_demo:
            v = next((x for x in self.store.treasury_vouchers if int(x["voucher_id"]) == int(voucher_id)), None)  # type: ignore
            if not v:
                raise KeyError("السند غير موجود.")
            res = self._enrich_voucher(dict(v), bmap, boxes, banks, accts, curs)
            allocs = self.list_voucher_allocations(voucher_id)
            res["allocations"] = allocs
            res["realized_fx_diff_base"] = legacy_exact_number(sum((decimal_value(a["realized_fx_diff_base"]) for a in allocs if not a.get("is_reversed")), Decimal(0)))
            return res

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT VoucherId, VoucherNo, VoucherType, PaymentMethod, CONVERT(NVARCHAR(10), VoucherDate, 23),
                       BranchId, CashBoxId, BankAccountId, CounterAccountId, CostCenterId, CurrencyId,
                       ExchangeRate, AmountForeign, AmountBase, PartyName, Description, Status, JournalId, ReversalJournalId
                FROM dbo.TreasuryVouchers WHERE VoucherId = ?;
                """,
                (int(voucher_id),),
            )
            r = cur.fetchone()
            if not r:
                raise KeyError("السند غير موجود.")
            raw = {
                "voucher_id": int(r[0]), "voucher_no": str(r[1]), "voucher_type": str(r[2]),
                "payment_method": str(r[3]), "voucher_date": str(r[4]), "branch_id": int(r[5]),
                "cash_box_id": int(r[6]) if r[6] is not None else None,
                "bank_account_id": int(r[7]) if r[7] is not None else None,
                "counter_account_id": int(r[8]),
                "cost_center_id": int(r[9]) if r[9] is not None else None,
                "currency_id": int(r[10]), "exchange_rate": legacy_exact_number(r[11],6),
                "amount_foreign": legacy_exact_number(r[12]), "amount_base": legacy_exact_number(r[13]),
                "party_name": str(r[14] or ""), "description": str(r[15]),
                "status": str(r[16]), "journal_id": int(r[17]) if r[17] is not None else None,
                "reversal_journal_id": int(r[18]) if r[18] is not None else None,
            }
            res = self._enrich_voucher(raw, bmap, boxes, banks, accts, curs)
            allocs = self.list_voucher_allocations(voucher_id)
            res["allocations"] = allocs
            res["realized_fx_diff_base"] = legacy_exact_number(sum((decimal_value(a["realized_fx_diff_base"]) for a in allocs if not a.get("is_reversed")), Decimal(0)))
            return res

    @financial_operation
    def cancel_voucher(self, voucher_id: int, cancel_date: str, reason: str, actor_id: int) -> Dict[str, Any]:
        v = self.get_voucher(voucher_id)
        if v["status"] != "POSTED":
            raise ValueError("السند ملغى مسبقاً ولا يمكن إلغاؤه مرة أخرى.")
        cdate = validate_iso_date(cancel_date, "تاريخ الإلغاء")
        if cdate < v["voucher_date"]:
            raise ValueError("تاريخ الإلغاء يسبق تاريخ السند.")
        clean_reason = str(reason or "").strip()
        if not clean_reason:
            raise ValueError("يجب ذكر سبب إلغاء السند لأغراض التدقيق.")

        # Block cancellation if a linked cheque was already CLEARED or BOUNCED
        if self.is_demo:
            linked_chq = next((c for c in self.store.cheques if c.get("voucher_id") == int(voucher_id)), None)  # type: ignore
            if linked_chq and linked_chq["status"] != "PENDING":
                raise ValueError("لا يمكن إلغاء سند مرتبط بشيك تم تحصيله أو إثبات ارتجاعه.")
        else:
            sql_store: SqlServerDataStore = self.store  # type: ignore
            with sql_store._connect() as conn:
                cur = conn.cursor()
                cur.execute("SELECT Status FROM dbo.Cheques WHERE VoucherId = ?;", (int(voucher_id),))
                row = cur.fetchone()
                if row and str(row[0]) != "PENDING":
                    raise ValueError("لا يمكن إلغاء سند مرتبط بشيك تم تحصيله أو إثبات ارتجاعه.")

        rev = self.gl.reverse_journal(int(v["journal_id"]), cdate, f"إلغاء {v['voucher_no']}: {clean_reason}", actor_id)
        rev_id = int(rev["journal_id"])

        if self.is_demo:
            raw_v = next(x for x in self.store.treasury_vouchers if int(x["voucher_id"]) == int(voucher_id))  # type: ignore
            raw_v["status"] = "CANCELLED"
            raw_v["reversal_journal_id"] = rev_id
            for chq in self.store.cheques:  # type: ignore
                if chq.get("voucher_id") == int(voucher_id) and chq["status"] == "PENDING":
                    chq["status"] = "CANCELLED"
                    chq["status_notes"] = f"ملغى تبعاً لإلغاء السند {v['voucher_no']}"
            for alloc in getattr(self.store, "invoice_settlement_allocations", []):
                if int(alloc["voucher_id"]) == int(voucher_id) and not alloc.get("is_reversed"):
                    alloc["is_reversed"] = True
                    inv_list = getattr(self.store, "sales_invoices", []) if alloc["invoice_type"] == "SALES" else getattr(self.store, "purchase_invoices", [])
                    t_inv = next((x for x in inv_list if int(x["invoice_id"]) == int(alloc["invoice_id"])), None)
                    if t_inv is not None:
                        t_inv["paid_amount_base"] = max(0.0, subtract_amount(t_inv.get("paid_amount_base") or 0.0, alloc["allocated_base_at_invoice"]))
        else:
            sql_store = self.store  # type: ignore
            with sql_store._connect() as conn:
                cur = conn.cursor()
                cur.execute(
                    "UPDATE dbo.TreasuryVouchers SET Status = N'CANCELLED', ReversalJournalId = ? WHERE VoucherId = ?;",
                    (rev_id, int(voucher_id)),
                )
                cur.execute(
                    "UPDATE dbo.Cheques SET Status = N'CANCELLED', StatusNotes = ? WHERE VoucherId = ? AND Status = N'PENDING';",
                    (f"ملغى تبعاً لإلغاء السند {v['voucher_no']}", int(voucher_id)),
                )
                cur.execute(
                    "SELECT InvoiceType, InvoiceId, AllocatedBaseAtInvoice FROM dbo.InvoiceSettlementAllocations WHERE VoucherId = ? AND IsReversed = 0;",
                    (int(voucher_id),),
                )
                for arow in cur.fetchall():
                    if str(arow[0]) == "SALES":
                        cur.execute(
                            "UPDATE dbo.SalesInvoices SET PaidAmountBase = CASE WHEN PaidAmountBase - ? < 0 THEN 0 ELSE PaidAmountBase - ? END WHERE InvoiceId = ?;",
                            (quant(arow[2]), quant(arow[2]), int(arow[1])),
                        )
                    else:
                        cur.execute(
                            "UPDATE dbo.PurchaseInvoices SET PaidAmountBase = CASE WHEN PaidAmountBase - ? < 0 THEN 0 ELSE PaidAmountBase - ? END WHERE InvoiceId = ?;",
                            (quant(arow[2]), quant(arow[2]), int(arow[1])),
                        )
                cur.execute(
                    "UPDATE dbo.InvoiceSettlementAllocations SET IsReversed = 1 WHERE VoucherId = ? AND IsReversed = 0;",
                    (int(voucher_id),),
                )
                conn.commit()
        self.store.write_audit_log("TreasuryVouchers", int(voucher_id), "CANCEL", f"إلغاء {v['voucher_no']} بالقيد العكسي {rev['journal_no']}", actor_id)
        return self.get_voucher(voucher_id)

    # ---------------- CHEQUES REGISTER & LIFECYCLE ----------------
    def _enrich_cheque(self, c: Dict[str, Any], bmap, banks, accts, curs) -> Dict[str, Any]:
        acc = accts.get(c["counter_account_id"], {})
        cur = curs.get(c["currency_id"], {})
        return {
            **c,
            "cheque_type_ar": CHEQUE_TYPE_AR.get(c["cheque_type"], c["cheque_type"]),
            "status_ar": CHEQUE_STATUS_AR.get(c["status"], c["status"]),
            "branch_name": bmap.get(c["branch_id"], ""),
            "target_bank_name": banks.get(c["bank_account_id"], {}).get("bank_name", "—") if c.get("bank_account_id") else "—",
            "counter_account_code": acc.get("account_code", ""),
            "counter_account_name": acc.get("account_name", ""),
            "currency_code": cur.get("currency_code", ""),
        }

    def list_cheques(self, cheque_type: str = "", status_filter: str = "", search: str = "") -> List[Dict[str, Any]]:
        bmap = {b["branch_id"]: b["branch_name"] for b in self.acct.list_branches()}
        banks = {b["bank_account_id"]: b for b in self.list_bank_accounts(True)}
        accts = {a["account_id"]: a for a in self.acct.list_accounts(include_inactive=True)}
        curs = {c["currency_id"]: c for c in self.acct.list_currencies()}

        ct = cheque_type.strip().upper()
        st = status_filter.strip().upper()
        q = search.strip().lower()

        if self.is_demo:
            rows = list(self.store.cheques)  # type: ignore
            if ct:
                rows = [r for r in rows if r["cheque_type"] == ct]
            if st:
                rows = [r for r in rows if r["status"] == st]
            if q:
                rows = [r for r in rows if q in r["cheque_no"].lower() or q in r["party_name"].lower() or q in r["bank_name"].lower()]
            rows.sort(key=lambda x: (x["due_date"], x["cheque_id"]))
            return [self._enrich_cheque(dict(r), bmap, banks, accts, curs) for r in rows]

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT ChequeId, ChequeNo, ChequeType, VoucherId, BankName, BankAccountId,
                       CONVERT(NVARCHAR(10), IssueDate, 23), CONVERT(NVARCHAR(10), DueDate, 23),
                       PartyName, CounterAccountId, BranchId, CurrencyId, ExchangeRate, AmountForeign, AmountBase,
                       Status, ClearingJournalId, StatusNotes
                FROM dbo.Cheques
                WHERE (? = N'' OR ChequeType = ?)
                  AND (? = N'' OR Status = ?)
                  AND (? = N'' OR LOWER(ChequeNo) LIKE N'%' + ? + N'%' OR LOWER(PartyName) LIKE N'%' + ? + N'%' OR LOWER(BankName) LIKE N'%' + ? + N'%')
                ORDER BY DueDate ASC, ChequeId ASC;
                """,
                (ct, ct, st, st, q, q, q, q),
            )
            out = []
            for r in cur.fetchall():
                raw = {
                    "cheque_id": int(r[0]), "cheque_no": str(r[1]), "cheque_type": str(r[2]),
                    "voucher_id": int(r[3]) if r[3] is not None else None,
                    "bank_name": str(r[4] or ""), "bank_account_id": int(r[5]) if r[5] is not None else None,
                    "issue_date": str(r[6]), "due_date": str(r[7]), "party_name": str(r[8] or ""),
                    "counter_account_id": int(r[9]), "branch_id": int(r[10]), "currency_id": int(r[11]),
                    "exchange_rate": legacy_exact_number(r[12],6), "amount_foreign": legacy_exact_number(r[13]), "amount_base": legacy_exact_number(r[14]),
                    "status": str(r[15]), "clearing_journal_id": int(r[16]) if r[16] is not None else None,
                    "status_notes": str(r[17] or ""),
                }
                out.append(self._enrich_cheque(raw, bmap, banks, accts, curs))
            return out

    def _get_raw_cheque(self, cheque_id: int) -> Dict[str, Any]:
        all_chqs = self.list_cheques()
        chq = next((c for c in all_chqs if int(c["cheque_id"]) == int(cheque_id)), None)
        if not chq:
            raise KeyError("الشيك غير موجود.")
        return chq

    @financial_operation
    def clear_cheque(self, cheque_id: int, bank_account_id: int, clear_date: str, notes: str, actor_id: int) -> Dict[str, Any]:
        chq = self._get_raw_cheque(cheque_id)
        if chq["status"] != "PENDING":
            raise ValueError(f"لا يمكن تحصيل/صرف شيك بحالة ({chq['status_ar']})؛ يُسمح بذلك للشيكات المعلقة فقط.")
        cdate = validate_iso_date(clear_date, "تاريخ التحصيل")
        banks = {b["bank_account_id"]: b for b in self.list_bank_accounts(include_inactive=False)}
        bnk = banks.get(int(bank_account_id))
        if not bnk:
            raise ValueError("يجب اختيار حساب بنكي نشط لتحصيل/صرف الشيك.")

        settings = self.gl.get_settings()
        bank_gl_acc = int(bnk["account_id"])
        amt_f = float(chq["amount_foreign"])
        cur_id = int(chq["currency_id"])
        rate = float(chq["exchange_rate"])

        if chq["cheque_type"] == "INCOMING":
            pdc_acc = int(settings.get("PDC_RECEIVABLE") or 0)
            if not pdc_acc:
                raise ValueError("حساب حافظة الشيكات تحت التحصيل (1103) غير مهيأ.")
            lines = [
                {"account_id": bank_gl_acc, "currency_id": cur_id, "exchange_rate": rate, "debit_foreign": amt_f, "credit_foreign": 0.0, "line_notes": f"تحصيل شيك رقم {chq['cheque_no']}"},
                {"account_id": pdc_acc, "currency_id": cur_id, "exchange_rate": rate, "debit_foreign": 0.0, "credit_foreign": amt_f, "line_notes": f"إقفال حافظة الشيك {chq['cheque_no']}"},
            ]
        else:
            pdc_acc = int(settings.get("PDC_PAYABLE") or 0)
            if not pdc_acc:
                raise ValueError("حساب الشيكات الصادرة تحت السداد (2102) غير مهيأ.")
            lines = [
                {"account_id": pdc_acc, "currency_id": cur_id, "exchange_rate": rate, "debit_foreign": amt_f, "credit_foreign": 0.0, "line_notes": f"سداد شيك صادر رقم {chq['cheque_no']}"},
                {"account_id": bank_gl_acc, "currency_id": cur_id, "exchange_rate": rate, "debit_foreign": 0.0, "credit_foreign": amt_f, "line_notes": f"خصم من البنك للشيك {chq['cheque_no']}"},
            ]

        jv = self.gl.create_journal(
            journal_date=cdate,
            description=f"تحصيل/صرف شيك رقم {chq['cheque_no']} — {bnk['bank_name']} {notes}".strip(),
            lines=lines,
            actor_id=actor_id,
            branch_id=int(chq["branch_id"]),
            source_module="CHEQUE_CLEAR",
            source_ref_id=int(cheque_id),
            status_val="POSTED",
        )
        jv_id = int(jv["journal_id"])

        if self.is_demo:
            raw_c = next(c for c in self.store.cheques if int(c["cheque_id"]) == int(cheque_id))  # type: ignore
            raw_c["status"] = "CLEARED"
            raw_c["bank_account_id"] = int(bank_account_id)
            raw_c["clearing_journal_id"] = jv_id
            raw_c["status_notes"] = nvarchar(notes or "", 300)
        else:
            sql_store: SqlServerDataStore = self.store  # type: ignore
            with sql_store._connect() as conn:
                cur = conn.cursor()
                cur.execute(
                    "UPDATE dbo.Cheques SET Status = N'CLEARED', BankAccountId = ?, ClearingJournalId = ?, StatusNotes = ? WHERE ChequeId = ?;",
                    (int(bank_account_id), jv_id, nvarchar(notes or "", 300), int(cheque_id)),
                )
                conn.commit()
        self.store.write_audit_log("Cheques", int(cheque_id), "CLEAR", f"تحصيل الشيك {chq['cheque_no']} بقيد {jv['journal_no']}", actor_id)
        return self._get_raw_cheque(cheque_id)

    @financial_operation
    def bounce_cheque(self, cheque_id: int, bounce_date: str, reason: str, actor_id: int) -> Dict[str, Any]:
        chq = self._get_raw_cheque(cheque_id)
        if chq["status"] != "PENDING":
            raise ValueError(f"لا يمكن إثبات ارتجاع شيك بحالة ({chq['status_ar']})؛ يُسمح بذلك للشيكات المعلقة فقط.")
        bdate = validate_iso_date(bounce_date, "تاريخ الارتجاع")
        clean_reason = nvarchar(reason or "", 300)
        if not clean_reason:
            raise ValueError("يجب ذكر سبب ارتجاع الشيك.")

        settings = self.gl.get_settings()
        amt_f = float(chq["amount_foreign"])
        cur_id = int(chq["currency_id"])
        rate = float(chq["exchange_rate"])
        counter_acc = int(chq["counter_account_id"])

        if chq["cheque_type"] == "INCOMING":
            pdc_acc = int(settings.get("PDC_RECEIVABLE") or 0)
            lines = [
                {"account_id": counter_acc, "currency_id": cur_id, "exchange_rate": rate, "debit_foreign": amt_f, "credit_foreign": 0.0, "line_notes": f"إعادة مديونية لارتجاع شيك {chq['cheque_no']}"},
                {"account_id": pdc_acc, "currency_id": cur_id, "exchange_rate": rate, "debit_foreign": 0.0, "credit_foreign": amt_f, "line_notes": f"إقفال شيك مرتجع {chq['cheque_no']}"},
            ]
        else:
            pdc_acc = int(settings.get("PDC_PAYABLE") or 0)
            lines = [
                {"account_id": pdc_acc, "currency_id": cur_id, "exchange_rate": rate, "debit_foreign": amt_f, "credit_foreign": 0.0, "line_notes": f"إلغاء شيك صادر مرتجع {chq['cheque_no']}"},
                {"account_id": counter_acc, "currency_id": cur_id, "exchange_rate": rate, "debit_foreign": 0.0, "credit_foreign": amt_f, "line_notes": f"إعادة التزام لارتجاع شيك {chq['cheque_no']}"},
            ]

        jv = self.gl.create_journal(
            journal_date=bdate,
            description=f"ارتجاع شيك رقم {chq['cheque_no']} — السبب: {clean_reason}",
            lines=lines,
            actor_id=actor_id,
            branch_id=int(chq["branch_id"]),
            source_module="CHEQUE_BOUNCE",
            source_ref_id=int(cheque_id),
            status_val="POSTED",
        )
        jv_id = int(jv["journal_id"])

        if self.is_demo:
            raw_c = next(c for c in self.store.cheques if int(c["cheque_id"]) == int(cheque_id))  # type: ignore
            raw_c["status"] = "BOUNCED"
            raw_c["clearing_journal_id"] = jv_id
            raw_c["status_notes"] = clean_reason
        else:
            sql_store: SqlServerDataStore = self.store  # type: ignore
            with sql_store._connect() as conn:
                cur = conn.cursor()
                cur.execute(
                    "UPDATE dbo.Cheques SET Status = N'BOUNCED', ClearingJournalId = ?, StatusNotes = ? WHERE ChequeId = ?;",
                    (jv_id, clean_reason, int(cheque_id)),
                )
                conn.commit()
        self.store.write_audit_log("Cheques", int(cheque_id), "BOUNCE", f"ارتجاع الشيك {chq['cheque_no']} بقيد {jv['journal_no']}", actor_id)
        return self._get_raw_cheque(cheque_id)

    # ---------------- SUMMARY KPIs ----------------
    def get_summary(self) -> Dict[str, Any]:
        boxes = self.list_cash_boxes(include_inactive=False)
        banks = self.list_bank_accounts(include_inactive=False)
        chqs = self.list_cheques()
        today = dt.date.today()
        soon_cut = (today + dt.timedelta(days=7)).isoformat()

        pending_in = [c for c in chqs if c["cheque_type"] == "INCOMING" and c["status"] == "PENDING"]
        pending_out = [c for c in chqs if c["cheque_type"] == "OUTGOING" and c["status"] == "PENDING"]
        due_soon = [c for c in chqs if c["status"] == "PENDING" and c["due_date"] <= soon_cut]

        return {
            "total_cash_base": legacy_exact_number(sum((decimal_value(b["balance_base"]) for b in boxes), Decimal(0))),
            "total_bank_base": legacy_exact_number(sum((decimal_value(b["balance_base"]) for b in banks), Decimal(0))),
            "cash_boxes_count": len(boxes),
            "bank_accounts_count": len(banks),
            "pending_incoming_amount": legacy_exact_number(sum((decimal_value(c["amount_base"]) for c in pending_in), Decimal(0))),
            "pending_incoming_count": len(pending_in),
            "pending_outgoing_amount": legacy_exact_number(sum((decimal_value(c["amount_base"]) for c in pending_out), Decimal(0))),
            "pending_outgoing_count": len(pending_out),
            "due_soon_count": len(due_soon),
            "cleared_count": sum(1 for c in chqs if c["status"] == "CLEARED"),
            "bounced_count": sum(1 for c in chqs if c["status"] == "BOUNCED"),
        }

    @financial_operation
    def post_pending_voucher(
        self,
        voucher_id: int,
        checker_user_id: int,
        voucher_data: Dict[str, Any],
        expected_version: int = 1,
    ) -> Dict[str, Any]:
        """Atomically promote a PENDING_APPROVAL voucher to POSTED with its GL journal, cheques, allocations & audit."""
        # The enclosing financial transaction owns both the request and the
        # voucher lock. Keep the existing identity for allocations, audit and cheques.
        if self.is_demo:
            current = next((v for v in self.store.treasury_vouchers if v["voucher_id"] == voucher_id), None)
            if current is None:
                raise LookupError("سند الخزينة غير موجود.")
            maker = current["created_by"]
        else:
            with self.store._connect() as conn:
                cur = conn.cursor()
                cur.execute("SELECT CreatedBy FROM dbo.TreasuryVouchers WITH (UPDLOCK,HOLDLOCK) WHERE VoucherId=?", (voucher_id,))
                record = cur.fetchone()
                if not record:
                    raise LookupError("سند الخزينة غير موجود.")
                maker = int(record[0])
                current = self.get_voucher(voucher_id)
        if maker == checker_user_id:
            raise PermissionError("لا يجوز اعتماد السند بواسطة منشئه.")
        if current["status"] != "PENDING_APPROVAL" or current.get("journal_id") is not None:
            raise ValueError("سند الخزينة ليس في حالة انتظار الاعتماد.")
        if current.get("version", 1) != expected_version:
            raise ValueError("تغيرت نسخة سند الخزينة.")
        payload = dict(voucher_data)
        payload.pop("request_id", None)
        pending = (voucher_id, current["voucher_no"], checker_user_id, current)
        return self.create_voucher(payload, actor_id=maker, _pending=pending)

    def reject_pending_voucher(self, voucher_id: int) -> None:
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            for v in s.treasury_vouchers:  # type: ignore
                if int(v["voucher_id"]) == int(voucher_id) and v.get("status") == "PENDING_APPROVAL":
                    v["status"] = "REJECTED"
                    return
            raise ValueError("سند الخزينة ليس في حالة انتظار الاعتماد.")
        with self.store._connect() as conn:  # type: ignore
            cur = conn.cursor()
            cur.execute("UPDATE dbo.TreasuryVouchers SET Status=N'REJECTED' WHERE VoucherId=? AND Status=N'PENDING_APPROVAL';", (int(voucher_id),))
            if cur.rowcount == 0:
                raise ValueError("سند الخزينة ليس في حالة انتظار الاعتماد.")
            conn.commit()
