"""ERP Phase 4 — Suppliers, Purchase Invoices, Landed Costs & Weighted Average Cost (WAC) Engine (v13.3).

Enforces strict accounting & inventory invariants in both SQL Server & Demo Mode:
  - Every posted Purchase Invoice automatically creates a linked 'IN' Stock Transaction in OperationsService
  - Landed Costs (shipping, customs, freight, insurance) are allocated proportionally by value across invoice lines
  - Weighted Average Cost (WAC) is updated per item in dbo.ItemCosts:
      NewWAC = ((OldQty * OldWAC) + (LineNetBase + AllocatedLandedCost)) / (OldQty + BaseQty)
  - Automatic balanced Double-Entry Journal posted to GeneralLedgerService:
      DR INVENTORY_ASSET (1105) = NetTotalBase + LandedCostBase
      CR Supplier/Cash/Bank     = NetTotalBase
      CR Each LandedCost Account = LandedCost.AmountBase
  - Immutable Cancellation: cancels linked 'IN' Stock Transaction FIRST (anti-negative-stock guard),
    then posts Reversal Journal via GeneralLedgerService, then marks invoice CANCELLED.
"""
from __future__ import annotations
from .record_scope import invoice_allowed, invoice_predicate
from .posting_transaction import atomic_write, financial_operation, finish_sql_cursor
from .amounts import allocate_amount, quant, product, stock_quantity, decimal_value, invoice_unit_price, add_amount, legacy_exact_number, nonnegative_amount, positive_amount, legacy_input_number

import datetime as dt
from typing import Any, Dict, List, Optional

from .accounting_store import AccountingCoreService
from .db import DataStore, DemoDataStore, SqlServerDataStore
from .gl_store import GeneralLedgerService
from .master_store import MasterDataService
from .ops_store import OperationsService
from .treasury_store import TreasuryService
from .validators import validate_document_references, nvarchar, validate_finite_number, validate_iso_date
from .vat_engine import compute_invoice_vat, compute_lines_vat

PAY_TYPE_AR = {"CREDIT": "آجل (ذمم موردين)", "CASH": "نقدي (صندوق)", "BANK": "تحويل بنكي"}
PI_STATUS_AR = {"POSTED": "مرحّلة", "CANCELLED": "ملغاة بقيد عكسي"}


class PurchasingService:
    """Enterprise Suppliers, Purchasing, Landed Cost & WAC Service."""

    @staticmethod
    def _insert_purchase_lines(cur, new_id, prepared_lines):
        # Keep all parameters on the document cursor. Batches have at most
        # 420 binds, below the SQL Server parameter and row constructor limits.
        insert = """INSERT INTO dbo.PurchaseInvoiceLines
                        (InvoiceId, [LineNo], ItemId, UnitId, Quantity, ConversionFactor, BaseQuantity,
                         UnitPriceForeign, LineTotalForeign, LineTotalBase, AllocatedLandedCostBase, EffectiveUnitCostBase,
                         VatTreatment, VatRate, VatMode, LineDiscountForeign, LineTaxableForeign, LineVatForeign, LineTaxableBase, LineVatBase, IsVatRecoverable, VatSnapshotRecorded) VALUES """
        values = "(" + ", ".join(["?"] * 21) + ", 1)"
        for start in range(0, len(prepared_lines), 20):
            batch = prepared_lines[start:start + 20]
            params = []
            for pl in batch:
                params.extend((
                    new_id, pl["line_no"], pl["item_id"], pl["unit_id"], pl["quantity"],
                    pl["conversion_factor"], pl["base_quantity"], pl["unit_price_foreign"],
                    pl["line_total_foreign"], pl["line_total_base"], pl["allocated_landed_cost_base"],
                    pl["effective_unit_cost_base"],
                    pl["vat_treatment"], pl["vat_rate"], pl["vat_mode"], pl["line_discount_foreign"],
                    pl["line_taxable_foreign"], pl["line_vat_foreign"], pl["line_taxable_base"], pl["line_vat_base"],
                    pl["is_vat_recoverable"],
                ))
            cur.execute(insert + ", ".join([values] * len(batch)) + ";", tuple(params))

    def __init__(
        self,
        store: DataStore,
        master_svc: MasterDataService,
        ops_svc: OperationsService,
        acct_svc: AccountingCoreService,
        gl_svc: GeneralLedgerService,
        treasury_svc: TreasuryService,
    ):
        self.store = store
        self.master = master_svc
        self.ops = ops_svc
        self.acct = acct_svc
        self.gl = gl_svc
        self.treasury = treasury_svc
        self.is_demo = isinstance(store, DemoDataStore)
        self.policies = None
        if self.is_demo:
            self._init_demo_purchasing()

    def _init_demo_purchasing(self) -> None:
        s: DemoDataStore = self.store  # type: ignore
        if hasattr(s, "_purchasing_ready"):
            return
        s._purchasing_ready = True  # type: ignore
        settings = self.gl.get_settings()
        supp_acc = int(settings.get("SUPPLIERS_CONTROL") or 0)
        now_iso = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        s.suppliers = [  # type: ignore
            {
                "supplier_id": 1, "supplier_code": "SUP-001", "supplier_name": "مورد عام / مشتريات محلية",
                "phone": "", "email": "", "address": "", "tax_no": "",
                "account_id": supp_acc, "supplier_group_id": 1, "is_active": True, "created_at": now_iso,
            }
        ]
        s.item_costs = {}  # type: ignore  # item_id -> {avg_cost_base, last_purchase_cost_base, total_qty_on_hand, updated_at}
        s.purchase_invoices = []  # type: ignore
        s.purchase_invoice_lines = []  # type: ignore
        s.purchase_landed_costs = []  # type: ignore

    def _get_supplier_groups_map(self) -> Dict[int, Dict[str, Any]]:
        if self.is_demo:
            return {int(g["group_id"]): dict(g) for g in getattr(self.store, "_supplier_groups", [])}
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT OBJECT_ID('dbo.SupplierGroups', 'U');")
            if not cur.fetchone()[0]:
                return {}
            cur.execute(
                "SELECT GroupID, GroupCode, GroupName, ParentPayableAccountID, PaymentTermsDays FROM dbo.SupplierGroups;"
            )
            return {
                int(r[0]): {
                    "group_id": int(r[0]), "group_code": str(r[1]), "group_name": str(r[2]),
                    "parent_payable_account_id": int(r[3]) if r[3] is not None else None,
                    "payment_terms_days": int(r[4] or 30),
                }
                for r in cur.fetchall()
            }

    # ---------------- SUPPLIERS ----------------
    def attach_policies(self, policies_svc: Any) -> None:
        self.policies = policies_svc

    def list_suppliers(
        self, search: str = "", include_inactive: bool = False, group_id: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        q = (search or "").strip().lower()
        accts = {a["account_id"]: a for a in self.acct.list_accounts(include_inactive=True)}
        sg_map = self._get_supplier_groups_map()

        if self.is_demo:
            rows = [dict(x) for x in self.store.suppliers if include_inactive or x["is_active"]]  # type: ignore
            if group_id is not None:
                rows = [r for r in rows if r.get("supplier_group_id") == int(group_id)]
            if q:
                rows = [r for r in rows if q in r["supplier_code"].lower() or q in r["supplier_name"].lower() or q in r["phone"].lower()]
            # Compute live unpaid credit balance from posted purchase invoices
            bal_map = {}
            for inv in self.store.purchase_invoices:  # type: ignore
                if inv["status"] == "POSTED" and inv["payment_type"] == "CREDIT":
                    sid = int(inv["supplier_id"])
                    bal_map[sid] = bal_map.get(sid, 0) + decimal_value(inv["net_total_base"]) - decimal_value(inv["paid_amount_base"])
            for pr in getattr(self.store, "purchase_returns", []):
                if pr.get("status") == "POSTED" and pr.get("refund_type") == "DEBIT_NOTE":
                    sid = int(pr["supplier_id"])
                    bal_map[sid] = bal_map.get(sid, 0) - decimal_value(pr["net_total_base"])
        else:
            sql_store: SqlServerDataStore = self.store  # type: ignore
            bal_map = {}
            with sql_store._connect() as conn:
                cur = conn.cursor()
                cur.execute("SELECT COL_LENGTH('dbo.Suppliers', 'SupplierGroupID');")
                has_sg_col = cur.fetchone()[0] is not None
                if has_sg_col:
                    cur.execute(
                        """
                        SELECT SupplierId, SupplierCode, SupplierName, Phone, Email, Address, TaxNo, AccountId, IsActive, SupplierGroupID
                        FROM dbo.Suppliers
                        WHERE (? = 1 OR IsActive = 1)
                          AND (? IS NULL OR SupplierGroupID = ?)
                          AND (? = N'' OR LOWER(SupplierCode) LIKE N'%' + ? + N'%' OR LOWER(SupplierName) LIKE N'%' + ? + N'%' OR LOWER(Phone) LIKE N'%' + ? + N'%')
                        ORDER BY SupplierCode ASC;
                        """,
                        (1 if include_inactive else 0, group_id, group_id, q, q, q, q),
                    )
                    rows = [
                        {
                            "supplier_id": int(r[0]), "supplier_code": str(r[1]), "supplier_name": str(r[2]),
                            "phone": str(r[3] or ""), "email": str(r[4] or ""), "address": str(r[5] or ""),
                            "tax_no": str(r[6] or ""), "account_id": int(r[7]), "is_active": bool(r[8]),
                            "supplier_group_id": int(r[9]) if r[9] is not None else None,
                        }
                        for r in cur.fetchall()
                    ]
                else:
                    cur.execute(
                        """
                        SELECT SupplierId, SupplierCode, SupplierName, Phone, Email, Address, TaxNo, AccountId, IsActive
                        FROM dbo.Suppliers
                        WHERE (? = 1 OR IsActive = 1)
                          AND (? = N'' OR LOWER(SupplierCode) LIKE N'%' + ? + N'%' OR LOWER(SupplierName) LIKE N'%' + ? + N'%' OR LOWER(Phone) LIKE N'%' + ? + N'%')
                        ORDER BY SupplierCode ASC;
                        """,
                        (1 if include_inactive else 0, q, q, q, q),
                    )
                    rows = [
                        {
                            "supplier_id": int(r[0]), "supplier_code": str(r[1]), "supplier_name": str(r[2]),
                            "phone": str(r[3] or ""), "email": str(r[4] or ""), "address": str(r[5] or ""),
                            "tax_no": str(r[6] or ""), "account_id": int(r[7]), "is_active": bool(r[8]),
                            "supplier_group_id": None,
                        }
                        for r in cur.fetchall()
                    ]
                cur.execute(
                    """
                    SELECT SupplierId, SUM(AmountBase)
                    FROM (
                        SELECT SupplierId, NetTotalBase - PaidAmountBase AS AmountBase
                        FROM dbo.PurchaseInvoices
                        WHERE Status = N'POSTED' AND PaymentType = N'CREDIT'
                        UNION ALL
                        SELECT SupplierId, -NetTotalBase
                        FROM dbo.PurchaseReturns
                        WHERE Status = N'POSTED' AND RefundType = N'DEBIT_NOTE'
                    ) Movements
                    GROUP BY SupplierId;
                    """
                )
                for br in cur.fetchall():
                    bal_map[int(br[0])] = decimal_value(br[1])

        for r in rows:
            acc = accts.get(r["account_id"], {})
            r["account_code"] = acc.get("account_code", "")
            r["account_name"] = acc.get("account_name", "")
            r["payable_balance_base"] = legacy_input_number(bal_map.get(r["supplier_id"], 0))
            gid = r.get("supplier_group_id")
            grp = sg_map.get(int(gid)) if gid else None
            r["supplier_group_id"] = int(gid) if gid else None
            r["supplier_group_code"] = grp["group_code"] if grp else ""
            r["supplier_group_name"] = grp["group_name"] if grp else ""
            r["payment_terms_days"] = int(grp.get("payment_terms_days", 30)) if grp else 30
        return rows

    @atomic_write
    def create_supplier(self, data: Dict[str, Any], actor_id: int) -> Dict[str, Any]:
        code = nvarchar(str(data.get("supplier_code") or "").upper(), 30)
        name = nvarchar(data.get("supplier_name"), 200)
        if not name:
            raise ValueError("اسم المورد إلزامي.")
        phone = nvarchar(data.get("phone"), 60)
        email = nvarchar(data.get("email"), 120)
        address = nvarchar(data.get("address"), 250)
        tax_no = nvarchar(data.get("tax_no"), 80)
        settings = self.gl.get_settings()
        sg_id = int(data["supplier_group_id"]) if data.get("supplier_group_id") else None
        sg_map = self._get_supplier_groups_map()
        grp_acc_id = None
        if sg_id is not None:
            if sg_id not in sg_map:
                raise ValueError("مجموعة الموردين المحددة غير موجودة.")
            grp_acc_id = sg_map[sg_id].get("parent_payable_account_id")
        # 3-Tier Auto-Inheritance: Explicit Account -> Supplier Group Payable Account -> System Control (2101)
        acc_id = int(data.get("account_id") or grp_acc_id or settings.get("SUPPLIERS_CONTROL") or 0)
        if not acc_id:
            raise ValueError("حساب ذمم الموردين (2101) غير مهيأ.")

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            if not code:
                serial = len(s.suppliers) + 1
                used = {row["supplier_code"].upper() for row in s.suppliers}
                while f"SUP-{serial:03d}" in used:
                    serial += 1
                code = f"SUP-{serial:03d}"  # type: ignore
            if any(x["supplier_code"].upper() == code for x in s.suppliers):  # type: ignore
                raise ValueError(f"كود المورد ({code}) مستخدم مسبقاً.")
            new_id = max((int(x["supplier_id"]) for x in s.suppliers), default=0) + 1  # type: ignore
            s.suppliers.append({  # type: ignore
                "supplier_id": new_id, "supplier_code": code, "supplier_name": name,
                "phone": phone, "email": email, "address": address, "tax_no": tax_no,
                "account_id": acc_id, "supplier_group_id": sg_id, "is_active": True,
                "created_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })
            self.store.write_audit_log("Suppliers", new_id, "ADD", f"إضافة مورد {code} — {name}", actor_id)
            return next(x for x in self.list_suppliers(include_inactive=True) if x["supplier_id"] == new_id)

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            if not code:
                cur.execute("SELECT ISNULL(MAX(SupplierId), 0) + 1 FROM dbo.Suppliers WITH (UPDLOCK, HOLDLOCK);")
                serial = int(cur.fetchone()[0])
                while True:
                    code = f"SUP-{serial:03d}"
                    cur.execute("SELECT 1 FROM dbo.Suppliers WITH (UPDLOCK,HOLDLOCK) WHERE UPPER(SupplierCode)=?", (code,))
                    if not cur.fetchone():
                        break
                    serial += 1
            cur.execute("SELECT 1 FROM dbo.Suppliers WHERE UPPER(SupplierCode) = ?;", (code,))
            if cur.fetchone():
                raise ValueError(f"كود المورد ({code}) مستخدم مسبقاً.")
            cur.execute("SELECT COL_LENGTH('dbo.Suppliers', 'SupplierGroupID');")
            has_sg_col = cur.fetchone()[0] is not None
            if has_sg_col:
                cur.execute(
                    """
                    INSERT INTO dbo.Suppliers (SupplierCode, SupplierName, Phone, Email, Address, TaxNo, AccountId, SupplierGroupID, IsActive)
                    OUTPUT INSERTED.SupplierId
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1);
                    """,
                    (code, name, phone, email, address, tax_no, acc_id, sg_id),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO dbo.Suppliers (SupplierCode, SupplierName, Phone, Email, Address, TaxNo, AccountId, IsActive)
                    OUTPUT INSERTED.SupplierId
                    VALUES (?, ?, ?, ?, ?, ?, ?, 1);
                    """,
                    (code, name, phone, email, address, tax_no, acc_id),
                )
            new_id = int(cur.fetchone()[0])
            conn.commit()
        self.store.write_audit_log("Suppliers", new_id, "ADD", f"إضافة مورد {code} — {name}", actor_id)
        return next(x for x in self.list_suppliers(include_inactive=True) if x["supplier_id"] == new_id)

    @atomic_write
    def update_supplier(self, supplier_id: int, data: Dict[str, Any], actor_id: int) -> Dict[str, Any]:
        # Only supplied fields participate in the update. Empty strings intentionally
        # clear optional text; absence must never overwrite a stored value.
        changes = {}
        for key, limit in (("supplier_name", 200), ("phone", 60), ("email", 120),
                           ("address", 250), ("tax_no", 80)):
            if key in data:
                changes[key] = nvarchar(data[key], limit)
        if "supplier_name" in changes and not changes["supplier_name"]:
            raise ValueError("اسم المورد إلزامي.")
        if "is_active" in data:
            changes["is_active"] = bool(data["is_active"])
        sg_provided = "supplier_group_id" in data
        sg_id = int(data["supplier_group_id"]) if data.get("supplier_group_id") else None
        grp_acc_id = None
        if sg_provided:
            if sg_id is not None:
                sg_map = self._get_supplier_groups_map()
                if sg_id not in sg_map:
                    raise ValueError("مجموعة الموردين المحددة غير موجودة.")
                grp_acc_id = sg_map[sg_id].get("parent_payable_account_id")
            changes["supplier_group_id"] = sg_id
        explicit_acc_id = int(data["account_id"]) if data.get("account_id") else None
        # Preserve existing group assignment behavior; no automatic reassignment
        # for a partial update that does not mention the group.
        new_acc = explicit_acc_id or (int(grp_acc_id) if grp_acc_id else None)
        if self.is_demo:
            c = next((x for x in self.store.suppliers if int(x["supplier_id"]) == int(supplier_id)), None)
            if not c:
                raise KeyError("المورد غير موجود.")
            if new_acc:
                changes["account_id"] = new_acc
            if changes:
                c.update(changes)
                self.store.write_audit_log("Suppliers", int(supplier_id), "EDIT", f"تعديل مورد {c['supplier_code']}", actor_id)
            return next(x for x in self.list_suppliers(include_inactive=True) if x["supplier_id"] == int(supplier_id))

        # Fixed column allowlist, parameterized values. An atomic UPDATE of only
        # the supplied columns cannot clobber a concurrent edit to another field.
        columns = {"supplier_name": "SupplierName", "phone": "Phone", "email": "Email",
                   "address": "Address", "tax_no": "TaxNo",
                   "is_active": "IsActive", "supplier_group_id": "SupplierGroupID",
                   "account_id": "AccountId"}
        with self.store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT COL_LENGTH('dbo.Suppliers', 'SupplierGroupID');")
            has_sg_col = cur.fetchone()[0] is not None
            if not has_sg_col:
                changes.pop("supplier_group_id", None)
            elif sg_provided and new_acc:
                changes["account_id"] = new_acc
            if changes:
                assignments = ", ".join(columns[key] + "=?" for key in changes)
                cur.execute("UPDATE dbo.Suppliers SET " + assignments + " WHERE SupplierId=?;",
                            tuple(changes.values()) + (int(supplier_id),))
                if cur.rowcount == 0:
                    raise KeyError("المورد غير موجود.")
                conn.commit()
            else:
                cur.execute("SELECT SupplierId FROM dbo.Suppliers WHERE SupplierId=?", (int(supplier_id),))
                if cur.fetchone() is None:
                    raise KeyError("المورد غير موجود.")
        if changes:
            self.store.write_audit_log("Suppliers", int(supplier_id), "EDIT", f"تعديل مورد #{supplier_id}", actor_id)
        return next(x for x in self.list_suppliers(include_inactive=True) if x["supplier_id"] == int(supplier_id))

    # ---------------- WEIGHTED AVERAGE COST (WAC) ----------------
    def get_item_cost(self, item_id: int, conn: Any = None, for_update: bool = False) -> Dict[str, float]:
        if self.is_demo:
            c = self.store.item_costs.get(int(item_id))  # type: ignore
            if c:
                return {"carrying_value_base": c.get("carrying_value_base", product(c["avg_cost_base"],c["total_qty_on_hand"])), "avg_cost_base": float(c["avg_cost_base"]), "last_purchase_cost_base": float(c["last_purchase_cost_base"]), "total_qty_on_hand": float(c["total_qty_on_hand"])}
            return {"carrying_value_base": 0.0, "avg_cost_base": 0.0, "last_purchase_cost_base": 0.0, "total_qty_on_hand": 0.0}

        sql_store: SqlServerDataStore = self.store  # type: ignore
        owns_conn = conn is None
        active_conn = sql_store._connect() if owns_conn else conn
        hint = " WITH (UPDLOCK, HOLDLOCK)" if for_update else ""
        try:
            cur = active_conn.cursor()
            cur.execute(f"SELECT AvgCostBase, LastPurchaseCostBase, TotalQtyOnHand, CarryingValueBase FROM dbo.ItemCosts{hint} WHERE ItemId = ?;", (int(item_id),))
            r = cur.fetchone()
            finish_sql_cursor(cur)
            if r:
                return {"carrying_value_base": legacy_exact_number(r[3]) if r[3] is not None else product(r[0],r[2]), "avg_cost_base": legacy_exact_number(r[0], 6), "last_purchase_cost_base": legacy_exact_number(r[1], 6), "total_qty_on_hand": legacy_exact_number(r[2])}
            return {"carrying_value_base": 0.0, "avg_cost_base": 0.0, "last_purchase_cost_base": 0.0, "total_qty_on_hand": 0.0}
        finally:
            if owns_conn:
                active_conn.close()

    def _update_item_wac(self, item_id: int, added_base_qty: float, added_total_cost_base: float, effective_unit_cost: float, conn: Any = None) -> float:
        if self.is_demo:
            cur_c = self.get_item_cost(item_id)
            new_qty = legacy_exact_number(decimal_value(cur_c["total_qty_on_hand"]) + decimal_value(added_base_qty))
            new_value = quant(decimal_value(cur_c["carrying_value_base"]) + decimal_value(added_total_cost_base))
            if new_qty < 0 or new_value < 0 or (new_qty == 0 and new_value != 0):
                raise ValueError("تحتاج الحركة إلى تسوية تكلفة معتمدة بسبب الحركات اللاحقة أو رصيد افتتاحي غير متطابق.")
            new_wac = legacy_exact_number(new_value / decimal_value(new_qty), 6) if new_qty else 0.0
            now_iso = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            self.store.item_costs[int(item_id)] = {  # type: ignore
                "item_id": int(item_id),
                "avg_cost_base": new_wac, "carrying_value_base": legacy_exact_number(new_value),
                "last_purchase_cost_base": round(effective_unit_cost, 6),
                "total_qty_on_hand": new_qty,
                "updated_at": now_iso,
            }
            return new_wac

        sql_store: SqlServerDataStore = self.store  # type: ignore
        owns_conn = conn is None
        active_conn = sql_store._connect() if owns_conn else conn
        try:
            cur_c = self.get_item_cost(item_id, conn=active_conn, for_update=True)
            new_qty = legacy_exact_number(decimal_value(cur_c["total_qty_on_hand"]) + decimal_value(added_base_qty))
            new_value = quant(decimal_value(cur_c["carrying_value_base"]) + decimal_value(added_total_cost_base))
            if new_qty < 0 or new_value < 0 or (new_qty == 0 and new_value != 0):
                raise ValueError("تحتاج الحركة إلى تسوية تكلفة معتمدة بسبب الحركات اللاحقة أو رصيد افتتاحي غير متطابق.")
            new_wac = legacy_exact_number(new_value / decimal_value(new_qty), 6) if new_qty else 0.0
            cur = active_conn.cursor()
            cur.execute(
                """
                IF EXISTS (SELECT 1 FROM dbo.ItemCosts WHERE ItemId = ?)
                    UPDATE dbo.ItemCosts
                    SET CarryingValueBase = ?, AvgCostBase = ?, LastPurchaseCostBase = ?, TotalQtyOnHand = ?, UpdatedAt = SYSDATETIME()
                    WHERE ItemId = ?;
                ELSE
                    INSERT INTO dbo.ItemCosts (ItemId, CarryingValueBase, AvgCostBase, LastPurchaseCostBase, TotalQtyOnHand)
                    VALUES (?, ?, ?, ?, ?);
                """,
                (int(item_id), new_value, new_wac, round(effective_unit_cost, 6), new_qty, int(item_id), int(item_id), new_value, new_wac, round(effective_unit_cost, 6), new_qty),
            )
            finish_sql_cursor(cur)
            if owns_conn:
                active_conn.commit()
        except Exception:
            if owns_conn:
                active_conn.rollback()
            raise
        finally:
            if owns_conn:
                active_conn.close()
        return new_wac

    def list_item_costs(self, search: str = "") -> List[Dict[str, Any]]:
        items_res = self.master.list_items(search=search)
        items = items_res.get("items", []) if isinstance(items_res, dict) else items_res
        out = []
        # Same catalogue/filter and legacy conversion as get_item_cost.
        # Bound batches avoid SQL Server's 2100-parameter limit and N+1 calls.
        cost_map={}
        if not self.is_demo and items:
            ids=list(dict.fromkeys(int(it["item_id"]) for it in items))
            with self.store._connect() as conn:
                cur=conn.cursor()
                try:
                    for offset in range(0,len(ids),1000):
                        batch=ids[offset:offset+1000]
                        marks=",".join("?" for _ in batch)
                        cur.execute("SELECT ItemId,AvgCostBase,LastPurchaseCostBase,TotalQtyOnHand,CarryingValueBase FROM dbo.ItemCosts WHERE ItemId IN ("+marks+");",tuple(batch))
                        for r in cur.fetchall():
                            cost_map[int(r[0])]={"carrying_value_base":legacy_exact_number(r[4]) if r[4] is not None else product(r[1],r[3]),"avg_cost_base":legacy_exact_number(r[1],6),"last_purchase_cost_base":legacy_exact_number(r[2],6),"total_qty_on_hand":legacy_exact_number(r[3])}
                finally:
                    finish_sql_cursor(cur)
        zero={"carrying_value_base":0.0,"avg_cost_base":0.0,"last_purchase_cost_base":0.0,"total_qty_on_hand":0.0}
        for it in items:
            iid = int(it["item_id"])
            c = self.get_item_cost(iid) if self.is_demo else cost_map.get(iid,zero)
            out.append({
                "item_id": iid,
                "item_code": it.get("item_code", ""),
                "item_name": it.get("item_name", ""),
                "base_unit_name": it.get("base_unit_name", ""),
                "avg_cost_base": c["avg_cost_base"],
                "last_purchase_cost_base": c["last_purchase_cost_base"],
                "total_qty_on_hand": c["total_qty_on_hand"],
                "total_value_base": c["carrying_value_base"],
            })
        return out

    # ---------------- PURCHASE INVOICES ----------------
    def _resolve_conversion_factor(self, item_id: int, unit_id: int, units=None, *, posting=False) -> float:
        if units is None:
            units = self.master.list_item_units(item_id)
        for unit in units:
            if unit["unit_id"] == unit_id and unit.get("is_active", True):
                factor = float(quant(unit["conversion_factor"], 6))
                if factor > 0:
                    return factor
        # SQL inventory writes require an explicit active ItemUnits row.
        # Never reinterpret a disabled link as a factor of one.
        if any(u["unit_id"] == unit_id for u in units) or (posting and not self.is_demo):
            raise ValueError("الوحدة غير مرتبطة بالصنف برابط نشط. راجع وحدات الصنف قبل الترحيل.")
        # Legacy catalogs can store the base unit solely in Items.UnitId.
        if self.is_demo:
            base = next((i["unit_id"] for i in self.store.items if i["item_id"] == item_id), None)
        else:
            with self.store._connect() as conn:
                cur = conn.cursor()
                cur.execute("SELECT UnitId FROM dbo.Items WHERE ItemId=?", (item_id,))
                row = cur.fetchone()
                base = row[0] if row else None
        if base == unit_id:
            return 1.0
        raise ValueError("الوحدة المحددة غير مرتبطة بالصنف.")

    @financial_operation
    def create_purchase_invoice(self, data: Dict[str, Any], actor_id: int) -> Dict[str, Any]:
        validate_document_references(data)
        inv_date = validate_iso_date(data.get("invoice_date"), "تاريخ الفاتورة")
        due_date = validate_iso_date(data.get("due_date"), "تاريخ الاستحقاق") if data.get("due_date") else inv_date
        sup_id = int(data.get("supplier_id") or 0)
        # Posting requires only the current active supplier and control
        # account. Never compute the entire open AP report under this lock.
        if self.is_demo:
            sup = next((x for x in self.store.suppliers if x["supplier_id"] == sup_id and x["is_active"]), None)
        else:
            with self.store._connect() as connection:
                cursor = connection.cursor()
                cursor.execute("SELECT SupplierName, AccountId FROM dbo.Suppliers WHERE SupplierId=? AND IsActive=1", (sup_id,))
                row = cursor.fetchone()
                finish_sql_cursor(cursor)
                sup = {"supplier_name":row[0], "account_id":row[1]} if row else None
        if not sup:
            raise ValueError("يجب اختيار مورد نشط.")

        store_id = int(data.get("store_id") or 0)
        if store_id <= 0:
            raise ValueError("يجب تحديد المخزن المستلم للبضاعة.")

        pay_type = str(data.get("payment_type") or "CREDIT").strip().upper()
        if pay_type not in ("CREDIT", "CASH", "BANK"):
            raise ValueError("طريقة السداد يجب أن تكون CREDIT أو CASH أو BANK.")

        branches = self.acct.list_branches()
        if not branches:
            raise ValueError("لا يوجد فرع معرّف.")
        br_id = int(data.get("branch_id") or next((b["branch_id"] for b in branches if b.get("is_main")), branches[0]["branch_id"]))
        if not any(b["branch_id"] == br_id and b.get("is_active", True) for b in branches):
            raise ValueError("الفرع المحدد غير موجود أو موقوف.")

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
                rate = legacy_input_number(raw_rate)
                if rate <= 0:
                    raise ValueError("سعر الصرف يجب أن يكون موجبًا.")
            else:
                rate = self.acct.get_effective_rate(cur_id, inv_date)

        # Credit Account for Invoice Net Total
        cash_box_id: Optional[int] = None
        bank_acc_id: Optional[int] = None
        if pay_type == "CREDIT":
            main_credit_acc = int(sup["account_id"])
        elif pay_type == "CASH":
            boxes = {b["cash_box_id"]: b for b in self.treasury.list_cash_boxes(include_inactive=False)}
            cash_box_id = int(data.get("cash_box_id") or 0)
            if cash_box_id not in boxes:
                raise ValueError("يجب اختيار صندوق نقدي نشط لفاتورة المشتريات النقدية.")
            main_credit_acc = int(boxes[cash_box_id]["account_id"])
        else:
            banks = {b["bank_account_id"]: b for b in self.treasury.list_bank_accounts(include_inactive=False)}
            bank_acc_id = int(data.get("bank_account_id") or 0)
            if bank_acc_id not in banks:
                raise ValueError("يجب اختيار حساب بنكي نشط لفاتورة المشتريات البنكية.")
            main_credit_acc = int(banks[bank_acc_id]["account_id"])

        # Validate Lines
        raw_lines = data.get("lines") or []
        if not raw_lines:
            raise ValueError("يجب إضافة صنف واحد على الأقل في فاتورة المشتريات.")

        prepared_lines: List[Dict[str, Any]] = []
        subtotal_f = 0.0
        # Request-local only, inside the posting transaction. Preserve line
        # order, legacy base units, per-line rounding and sequential WAC.
        units_by_item = self.master.list_item_units_bulk(
            [int(line.get("item_id") or 0) for line in raw_lines]
        ) if len(raw_lines) > 1 else {}
        for idx, ln in enumerate(raw_lines, start=1):
            iid = int(ln.get("item_id") or 0)
            uid = int(ln.get("unit_id") or 0)
            qty = stock_quantity(ln.get("quantity"))
            price_f = invoice_unit_price(ln.get("unit_price_foreign"))
            if iid <= 0 or uid <= 0:
                raise ValueError(f"السطر {idx}: يجب تحديد الصنف والوحدة.")
            cf = self._resolve_conversion_factor(iid, uid, units_by_item.get(iid), posting=True)
            base_qty = stock_quantity(decimal_value(qty) * decimal_value(cf))
            line_tot_f = product(qty, price_f)
            subtotal_f = add_amount(subtotal_f, line_tot_f)
            prepared_lines.append({
                "line_no": idx, "item_id": iid, "unit_id": uid, "quantity": round(qty, 4),
                "conversion_factor": round(cf, 6), "base_quantity": base_qty,
                "unit_price_foreign": round(price_f, 4), "line_total_foreign": line_tot_f, "vat_treatment": ln.get("vat_treatment"), "vat_rate": ln.get("vat_rate"), "vat_mode": ln.get("vat_mode"), "is_vat_recoverable": ln.get("is_vat_recoverable"),
            })

        disc_f = legacy_input_number(data.get("discount_foreign", 0) or 0)
        if disc_f < 0:
            raise ValueError("الخصم لا يمكن أن يكون سالباً.")
        tax_f = legacy_input_number(data.get("tax_foreign", 0) or 0)
        if tax_f < 0:
            raise ValueError("الضريبة لا يمكن أن يكون سالباً.")
        disc_f, tax_f = nonnegative_amount(disc_f), nonnegative_amount(tax_f)
        rate = positive_amount(rate, 6)
        if rate <= 0:
            raise ValueError("سعر الصرف بعد التقريب يجب أن يكون موجبًا.")
        if due_date < inv_date:
            raise ValueError("تاريخ الاستحقاق يسبق تاريخ الفاتورة.")
        if disc_f > subtotal_f:
            raise ValueError("الخصم لا يمكن أن يتجاوز المجموع الفرعي للفاتورة.")
        _pvals = self.policies.get_effective_policies()["values"] if self.policies is not None else {}
        vat_calc = compute_lines_vat(
            lines=prepared_lines,
            discount_foreign=disc_f,
            exchange_rate=rate,
            policies_values=_pvals,
            header_vat_mode=data.get("vat_mode"),
            header_vat_treatment=data.get("vat_treatment"),
            header_vat_rate=data.get("vat_rate"),
            manual_tax_foreign=tax_f,
            is_purchase=True,
        )
        vat_mode = vat_calc["vat_mode"]
        vat_treatment = vat_calc["vat_treatment"]
        vat_rate = vat_calc["vat_rate"]
        tax_f = vat_calc["vat_foreign"]
        net_f = vat_calc["net_total_foreign"]
        taxable_b = vat_calc["taxable_base"]
        vat_b = vat_calc["recoverable_vat_base"]
        net_b = vat_calc["net_total_base"]
        inventory_goods_b = legacy_exact_number(decimal_value(net_b) - decimal_value(vat_b)) if vat_b > 0 else net_b
        if net_f <= 0:
            raise ValueError("صافي الفاتورة يجب أن يكون أكبر من صفر.")

        # Validate Landed Costs
        raw_lcs = data.get("landed_costs") or []
        prepared_lcs: List[Dict[str, Any]] = []
        total_lc_b = 0.0
        for idx, lc in enumerate(raw_lcs, start=1):
            ctype = nvarchar(lc.get("cost_type"), 80)
            amt_b = positive_amount(lc.get("amount_base"))
            cr_acc = int(lc.get("credit_account_id") or 0)
            if not ctype or cr_acc <= 0:
                raise ValueError(f"تكلفة التوريد ({idx}): نوع التكلفة والحساب الدائن إلزاميان.")
            total_lc_b = add_amount(total_lc_b, amt_b)
            prepared_lcs.append({
                "cost_type": ctype, "amount_base": round(amt_b, 4),
                "credit_account_id": cr_acc, "notes": nvarchar(lc.get("notes"), 250),
            })

        # Preserve exact VAT-adjusted line costs; allocate only landed cost proportionally.
        weights = [line["line_total_foreign"] for line in prepared_lines]
        for line, landed in zip(prepared_lines, allocate_amount(total_lc_b, weights)):
            net = quant(decimal_value(line["line_taxable_base"]) + (decimal_value(line["line_vat_base"]) if not line["is_vat_recoverable"] else 0))
            line["line_total_base"] = legacy_exact_number(net)
            line["allocated_landed_cost_base"] = landed
            cost = decimal_value(net) + decimal_value(landed)
            line["effective_unit_cost_base"] = legacy_exact_number(cost / decimal_value(line["base_quantity"]), 6)

        # 1. Post Balanced Double-Entry GL Journal FIRST (verifies open fiscal period & accounts!)
        settings = self.gl.get_settings()
        inv_asset_acc = int(settings.get("INVENTORY_ASSET") or 0)
        if not inv_asset_acc:
            raise ValueError("حساب المخزون السلعي (1105) غير مهيأ في إعدادات النظام.")

        vat_in_acc = int(settings.get("VAT_INPUT") or 0)
        if vat_b > 0 and not vat_in_acc:
            raise ValueError("حساب ضريبة المدخلات القابلة للاسترداد (1107) غير مهيأ في إعدادات الحسابات.")
        total_cap_b = add_amount(inventory_goods_b, total_lc_b)
        base_cur_id = int(base_cur["currency_id"])
        gl_lines = [
            {
                "account_id": inv_asset_acc, "currency_id": base_cur_id, "exchange_rate": 1.0,
                "debit_foreign": total_cap_b, "credit_foreign": 0.0,
                "line_notes": f"مشتريات مخزنية + تكاليف توريد — {sup['supplier_name']}",
            },
            {
                "account_id": main_credit_acc, "currency_id": cur_id, "exchange_rate": rate,
                "debit_foreign": 0.0, "credit_foreign": net_f,
                "line_notes": f"قيمة فاتورة مشتريات ({PAY_TYPE_AR[pay_type]}) — {sup['supplier_name']}",
            },
        ]
        if vat_b > 0:
            gl_lines.append({
                "account_id": vat_in_acc, "currency_id": base_cur_id, "exchange_rate": 1.0,
                "debit_foreign": vat_b, "credit_foreign": 0.0,
                "line_notes": f"ضريبة القيمة المضافة — مدخلات قابلة للاسترداد ({vat_rate:.2f}%) — {sup['supplier_name']}",
            })
        for lc in prepared_lcs:
            gl_lines.append({
                "account_id": lc["credit_account_id"], "currency_id": base_cur_id, "exchange_rate": 1.0,
                "debit_foreign": 0.0, "credit_foreign": lc["amount_base"],
                "line_notes": f"تكلفة توريد ({lc['cost_type']}): {lc['notes']}".strip(),
            })

        sup_inv_no = nvarchar(data.get("supplier_invoice_no"), 80)
        notes = nvarchar(data.get("notes"), 400)
        jv = self.gl.create_journal(
            journal_date=inv_date,
            description=f"فاتورة مشتريات من {sup['supplier_name']} {('#' + sup_inv_no) if sup_inv_no else ''}".strip(),
            lines=gl_lines,
            actor_id=actor_id,
            branch_id=br_id,
            source_module="PURCHASE_INV",
            status_val="POSTED",
        )
        jv_id = int(jv["journal_id"])

        # 2. Post Linked 'IN' Stock Receipt Transaction into target leaf Store
        stock_res = self.ops.save_transaction(
            {
                "trans_type": "IN",
                "_lot_receipts": data.get("lot_receipts"),
                "trans_date": inv_date,
                "to_store_id": store_id,
                "notes": f"توريد آلي من فاتورة مشتريات ({sup['supplier_name']}) {sup_inv_no}".strip(),
                "lines": [
                    {"item_id": pl["item_id"], "unit_id": pl["unit_id"], "quantity": pl["quantity"]}
                    for pl in prepared_lines
                ],
            },
            actor_id=actor_id,
        )
        stock_trans_id = int(stock_res.get("trans_id") or stock_res.get("transaction", {}).get("trans_id") or 0)

        # 3. Update Weighted Average Cost (WAC) for each item
        for pl in prepared_lines:
            self._update_item_wac(
                item_id=pl["item_id"],
                added_base_qty=pl["base_quantity"],
                added_total_cost_base=add_amount(pl["line_total_base"], pl["allocated_landed_cost_base"]),
                effective_unit_cost=pl["effective_unit_cost_base"],
            )

        paid_b = net_b if pay_type in ("CASH", "BANK") else 0.0
        now_iso = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            new_id = max((int(x["invoice_id"]) for x in s.purchase_invoices), default=0) + 1  # type: ignore
            inv_no = f"PI-{inv_date[:4]}-{new_id:06d}"
            s.purchase_invoices.append({  # type: ignore
                "invoice_id": new_id, "invoice_no": inv_no, "supplier_invoice_no": sup_inv_no,
                "invoice_date": inv_date, "due_date": due_date, "supplier_id": sup_id,
                "branch_id": br_id, "store_id": store_id, "currency_id": cur_id,
                "exchange_rate": round(rate, 6), "payment_type": pay_type,
                "cash_box_id": cash_box_id, "bank_account_id": bank_acc_id,
                "subtotal_foreign": subtotal_f, "discount_foreign": disc_f, "tax_foreign": tax_f,
                "vat_mode": vat_mode, "vat_treatment": vat_treatment, "vat_rate": vat_rate,
                "taxable_base": taxable_b, "vat_amount_base": vat_b,
                "landed_cost_base": total_lc_b, "net_total_foreign": net_f, "net_total_base": net_b,
                "paid_amount_base": paid_b, "status": "POSTED", "stock_trans_id": stock_trans_id,
                "journal_id": jv_id, "reversal_journal_id": None, "notes": notes,
                "created_by": actor_id, "created_at": now_iso,
            })
            next_lid = max((int(x["line_id"]) for x in s.purchase_invoice_lines), default=0) + 1  # type: ignore
            for i, pl in enumerate(prepared_lines):
                s.purchase_invoice_lines.append({"line_id": next_lid + i, "invoice_id": new_id, **pl})  # type: ignore
            next_lcid = max((int(x["landed_cost_id"]) for x in s.purchase_landed_costs), default=0) + 1  # type: ignore
            for i, lc in enumerate(prepared_lcs):
                s.purchase_landed_costs.append({"landed_cost_id": next_lcid + i, "invoice_id": new_id, **lc})  # type: ignore
            self.gl._link_new_invoice(jv_id, "PURCHASE_INV", new_id)
            self.store.write_audit_log("PurchaseInvoices", new_id, "ADD", f"{inv_no} بمبلغ {net_b:,.2f} + توريد {total_lc_b:,.2f}", actor_id)
            return self.get_purchase_invoice(new_id)

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT ISNULL(MAX(InvoiceId), 0) + 1 FROM dbo.PurchaseInvoices WITH (UPDLOCK, HOLDLOCK);")
            seq = int(cur.fetchone()[0])
            inv_no = f"PI-{inv_date[:4]}-{seq:06d}"
            cur.execute(
                """
                INSERT INTO dbo.PurchaseInvoices
                    (InvoiceNo, SupplierInvoiceNo, InvoiceDate, DueDate, SupplierId, BranchId, StoreId,
                     CurrencyId, ExchangeRate, PaymentType, CashBoxId, BankAccountId,
                     SubtotalForeign, DiscountForeign, TaxForeign, VatMode, VatTreatment, VatRate, TaxableBase, VatAmountBase,
                     LandedCostBase, NetTotalForeign, NetTotalBase, PaidAmountBase, Status, StockTransId, JournalId, Notes, CreatedBy)
                OUTPUT INSERTED.InvoiceId
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, N'POSTED', ?, ?, ?, ?);
                """,
                (
                    inv_no, sup_inv_no, inv_date, due_date, sup_id, br_id, store_id,
                    cur_id, round(rate, 6), pay_type, cash_box_id, bank_acc_id,
                    subtotal_f, disc_f, tax_f, vat_mode, vat_treatment, vat_rate, taxable_b, vat_b,
                    total_lc_b, net_f, net_b, paid_b,
                    stock_trans_id or None, jv_id, notes, actor_id,
                ),
            )
            new_id = int(cur.fetchone()[0])
            self._insert_purchase_lines(cur, new_id, prepared_lines)
            for lc in prepared_lcs:
                cur.execute(
                    """
                    INSERT INTO dbo.PurchaseLandedCosts (InvoiceId, CostType, AmountBase, CreditAccountId, Notes)
                    VALUES (?, ?, ?, ?, ?);
                    """,
                    (new_id, lc["cost_type"], lc["amount_base"], lc["credit_account_id"], lc["notes"]),
                )
            conn.commit()
        self.gl._link_new_invoice(jv_id, "PURCHASE_INV", new_id)
        self.store.write_audit_log("PurchaseInvoices", new_id, "ADD", f"{inv_no} بمبلغ {net_b:,.2f}", actor_id)
        return self.get_purchase_invoice(new_id)

    def _enrich_invoice(self, inv: Dict[str, Any], sups, stores, curs) -> Dict[str, Any]:
        sup = sups.get(inv["supplier_id"], {})
        st = stores.get(inv["store_id"], {})
        cur = curs.get(inv["currency_id"], {})
        return {
            **inv,
            "supplier_code": sup.get("supplier_code", ""),
            "supplier_name": sup.get("supplier_name", ""),
            "store_name": st.get("store_name", ""),
            "currency_code": cur.get("currency_code", ""),
            "payment_type_ar": PAY_TYPE_AR.get(inv["payment_type"], inv["payment_type"]),
            "status_ar": PI_STATUS_AR.get(inv["status"], inv["status"]),
            "total_capitalized_base": round(float(inv["net_total_base"]) + float(inv["landed_cost_base"]), 4),
        }

    def _enrich_sql_invoice(self, raw, r):
        sups = {raw["supplier_id"]: {"supplier_code":str(r[-4] or ""), "supplier_name":str(r[-3] or "")}}
        stores = {raw["store_id"]: {"store_name":str(r[-2] or "")}}
        curs = {raw["currency_id"]: {"currency_code":str(r[-1] or "")}}
        return self._enrich_invoice(raw, sups, stores, curs)

    def list_purchase_invoices(
        self, supplier_id: Optional[int] = None, status_filter: str = "", search: str = "", page: int = 1, page_size: int = 25,
        allowed_branches=None, allowed_stores=None
    ) -> Dict[str, Any]:
        st_f = status_filter.strip().upper()
        q = search.strip().lower()

        if self.is_demo:
            sups = {s["supplier_id"]: s for s in self.list_suppliers(include_inactive=True)}
            stores = {s["store_id"]: s for s in self.master.list_stores()}
            curs = {c["currency_id"]: c for c in self.acct.list_currencies()}
            rows = [r for r in self.store.purchase_invoices if invoice_allowed(allowed_branches,allowed_stores,r["branch_id"],r["store_id"])]  # type: ignore
            if supplier_id:
                rows = [r for r in rows if int(r["supplier_id"]) == int(supplier_id)]
            if st_f:
                rows = [r for r in rows if r["status"] == st_f]
            if q:
                rows = [r for r in rows if q in r["invoice_no"].lower() or q in r["supplier_invoice_no"].lower() or q in sups.get(r["supplier_id"], {}).get("supplier_name", "").lower()]
            rows.sort(key=lambda x: (x["invoice_date"], x["invoice_id"]), reverse=True)
            total = len(rows)
            start = (page - 1) * page_size
            items = [self._enrich_invoice(r, sups, stores, curs) for r in rows[start:start + page_size]]
            return {"items": items, "total_count": total, "page": page, "page_size": page_size, "total_pages": max(1, (total + page_size - 1) // page_size)}

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            where = """
                WHERE (? IS NULL OR SupplierId = ?)
                  AND (? = N'' OR Status = ?)
                  AND (? = N'' OR LOWER(InvoiceNo) LIKE N'%' + ? + N'%' OR LOWER(SupplierInvoiceNo) LIKE N'%' + ? + N'%')
            """
            predicate,scope_args=invoice_predicate(allowed_branches,allowed_stores)
            where+=predicate
            params = (supplier_id, supplier_id, st_f, st_f, q, q, q)+scope_args
            cur.execute(f"SELECT COUNT(*) FROM dbo.PurchaseInvoices {where};", params)
            total = int(cur.fetchone()[0])
            offset = (page - 1) * page_size
            cur.execute(
                f"""
                SELECT InvoiceId, InvoiceNo, SupplierInvoiceNo, CONVERT(NVARCHAR(10), InvoiceDate, 23),
                       CONVERT(NVARCHAR(10), DueDate, 23), SupplierId, BranchId, StoreId, CurrencyId, ExchangeRate,
                       PaymentType, CashBoxId, BankAccountId, SubtotalForeign, DiscountForeign, TaxForeign,
                       LandedCostBase, NetTotalForeign, NetTotalBase, PaidAmountBase, Status, StockTransId, JournalId, ReversalJournalId, Notes,
                       (SELECT p.SupplierCode FROM dbo.Suppliers p WHERE p.SupplierId=h.SupplierId),
                       (SELECT p.SupplierName FROM dbo.Suppliers p WHERE p.SupplierId=h.SupplierId),
                       (SELECT st.StoreName FROM dbo.Stores st WHERE st.StoreId=h.StoreId),
                       (SELECT c.CurrencyCode FROM dbo.Currencies c WHERE c.CurrencyId=h.CurrencyId)
                FROM dbo.PurchaseInvoices AS h {where}
                ORDER BY InvoiceDate DESC, InvoiceId DESC
                OFFSET ? ROWS FETCH NEXT ? ROWS ONLY;
                """,
                params + (offset, page_size),
            )
            items = []
            for r in cur.fetchall():
                raw = {
                    "invoice_id": int(r[0]), "invoice_no": str(r[1]), "supplier_invoice_no": str(r[2] or ""),
                    "invoice_date": str(r[3]), "due_date": str(r[4] or ""), "supplier_id": int(r[5]),
                    "branch_id": int(r[6]), "store_id": int(r[7]), "currency_id": int(r[8]),
                    "exchange_rate": float(r[9]), "payment_type": str(r[10]),
                    "cash_box_id": int(r[11]) if r[11] is not None else None,
                    "bank_account_id": int(r[12]) if r[12] is not None else None,
                    "subtotal_foreign": float(r[13]), "discount_foreign": float(r[14]), "tax_foreign": float(r[15]),
                    "landed_cost_base": float(r[16]), "net_total_foreign": float(r[17]), "net_total_base": float(r[18]),
                    "paid_amount_base": float(r[19]), "status": str(r[20]),
                    "stock_trans_id": int(r[21]) if r[21] is not None else None,
                    "journal_id": int(r[22]), "reversal_journal_id": int(r[23]) if r[23] is not None else None,
                    "notes": str(r[24] or ""),
                }
                items.append(self._enrich_sql_invoice(raw, r))
        return {"items": items, "total_count": total, "page": page, "page_size": page_size, "total_pages": max(1, (total + page_size - 1) // page_size)}

    def get_purchase_invoice(self, invoice_id: int, allowed_branches=None, allowed_stores=None) -> Dict[str, Any]:
        if self.is_demo:
            sups = {v["supplier_id"]: v for v in self.store.suppliers}
            stores = {v["store_id"]: v for v in self.store.stores}
            curs = {v["currency_id"]: v for v in self.store.currencies}
            items_map = {v["item_id"]: v for v in self.store.items}
            units_map = {v["unit_id"]: v["unit_name"] for v in self.store.units}
            accts = {a["account_id"]: a for a in self.acct.list_accounts(include_inactive=True)}
            inv = next((x for x in self.store.purchase_invoices if int(x["invoice_id"]) == int(invoice_id)), None)  # type: ignore
            if not inv or not invoice_allowed(allowed_branches,allowed_stores,inv["branch_id"],inv["store_id"]):
                raise KeyError("فاتورة المشتريات غير موجودة.")
            lines = [
                {
                    **ln,
                    "item_code": items_map.get(ln["item_id"], {}).get("item_code", ""),
                    "item_name": items_map.get(ln["item_id"], {}).get("item_name", ""),
                    "unit_name": units_map.get(ln["unit_id"], ""),
                }
                for ln in self.store.purchase_invoice_lines if int(ln["invoice_id"]) == int(invoice_id)  # type: ignore
            ]
            lcs = [
                {
                    **lc,
                    "credit_account_code": accts.get(lc["credit_account_id"], {}).get("account_code", ""),
                    "credit_account_name": accts.get(lc["credit_account_id"], {}).get("account_name", ""),
                }
                for lc in self.store.purchase_landed_costs if int(lc["invoice_id"]) == int(invoice_id)  # type: ignore
            ]
            out = self._enrich_invoice(dict(inv), sups, stores, curs)
            out["lines"] = lines
            out["landed_costs"] = lcs
            return out

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            predicate,scope_args=invoice_predicate(allowed_branches,allowed_stores)
            hint=" WITH (HOLDLOCK)" if allowed_branches is not None or allowed_stores is not None else ""
            cur.execute(
                f"""
                SELECT InvoiceId, InvoiceNo, SupplierInvoiceNo, CONVERT(NVARCHAR(10), InvoiceDate, 23),
                       CONVERT(NVARCHAR(10), DueDate, 23), SupplierId, BranchId, StoreId, CurrencyId, ExchangeRate,
                       PaymentType, CashBoxId, BankAccountId, SubtotalForeign, DiscountForeign, TaxForeign,
                       LandedCostBase, NetTotalForeign, NetTotalBase, PaidAmountBase, Status, StockTransId, JournalId, ReversalJournalId, Notes, VatMode, VatTreatment, VatRate, TaxableBase, VatAmountBase,
                       (SELECT p.SupplierCode FROM dbo.Suppliers p WHERE p.SupplierId=h.SupplierId),
                       (SELECT p.SupplierName FROM dbo.Suppliers p WHERE p.SupplierId=h.SupplierId),
                       (SELECT st.StoreName FROM dbo.Stores st WHERE st.StoreId=h.StoreId),
                       (SELECT c.CurrencyCode FROM dbo.Currencies c WHERE c.CurrencyId=h.CurrencyId)
                FROM dbo.PurchaseInvoices AS h{hint} WHERE InvoiceId = ?{predicate};
                """,
                (int(invoice_id),*scope_args),
            )
            r = cur.fetchone()
            if not r:
                raise KeyError("فاتورة المشتريات غير موجودة.")
            raw = {
                "invoice_id": int(r[0]), "invoice_no": str(r[1]), "supplier_invoice_no": str(r[2] or ""),
                "invoice_date": str(r[3]), "due_date": str(r[4] or ""), "supplier_id": int(r[5]),
                "branch_id": int(r[6]), "store_id": int(r[7]), "currency_id": int(r[8]),
                "exchange_rate": float(r[9]), "payment_type": str(r[10]),
                "cash_box_id": int(r[11]) if r[11] is not None else None,
                "bank_account_id": int(r[12]) if r[12] is not None else None,
                "subtotal_foreign": float(r[13]), "discount_foreign": float(r[14]), "tax_foreign": float(r[15]),
                "landed_cost_base": float(r[16]), "net_total_foreign": float(r[17]), "net_total_base": float(r[18]),
                "paid_amount_base": float(r[19]), "status": str(r[20]),
                "stock_trans_id": int(r[21]) if r[21] is not None else None,
                "journal_id": int(r[22]), "reversal_journal_id": int(r[23]) if r[23] is not None else None,
                "notes": str(r[24] or ""),
                "vat_mode": str(r[25]), "vat_treatment": str(r[26]), "vat_rate": float(r[27]),
                "taxable_base": float(r[28]), "vat_amount_base": float(r[29]),
            }
            cur.execute(
                """
                SELECT LineId, [LineNo], ItemId, UnitId, Quantity, ConversionFactor, BaseQuantity,
                       UnitPriceForeign, LineTotalForeign, LineTotalBase, AllocatedLandedCostBase, EffectiveUnitCostBase,
                       VatSnapshotRecorded, VatTreatment, VatRate, VatMode, LineDiscountForeign, LineTaxableForeign, LineVatForeign, LineTaxableBase, LineVatBase, IsVatRecoverable,
                       (SELECT i.ItemCode FROM dbo.Items i WHERE i.ItemId=l.ItemId),
                       (SELECT i.ItemName FROM dbo.Items i WHERE i.ItemId=l.ItemId),
                       (SELECT u.UnitName FROM dbo.Units u WHERE u.UnitId=l.UnitId)
                FROM dbo.PurchaseInvoiceLines AS l WHERE InvoiceId = ? ORDER BY [LineNo];
                """,
                (int(invoice_id),),
            )
            lines = [
                {
                    "line_id": int(lr[0]), "line_no": int(lr[1]), "item_id": int(lr[2]),
                    "item_code": str(lr[-3] or ""),
                    "item_name": str(lr[-2] or ""),
                    "unit_id": int(lr[3]), "unit_name": str(lr[-1] or ""),
                    "quantity": float(lr[4]), "conversion_factor": float(lr[5]), "base_quantity": float(lr[6]),
                    "unit_price_foreign": float(lr[7]), "line_total_foreign": float(lr[8]),
                    "line_total_base": legacy_exact_number(lr[9]), "allocated_landed_cost_base": legacy_exact_number(lr[10]),
                    "effective_unit_cost_base": float(lr[11]),
                    **({"vat_treatment": str(lr[13]), "vat_rate": float(lr[14]), "vat_mode": str(lr[15]), "line_discount_foreign": float(lr[16]), "line_taxable_foreign": float(lr[17]), "line_vat_foreign": float(lr[18]), "line_taxable_base": float(lr[19]), "line_vat_base": float(lr[20]), "is_vat_recoverable": bool(lr[21])} if lr[12] else {}),
                }
                for lr in cur.fetchall()
            ]
            cur.execute(
                "SELECT lc.LandedCostId, lc.CostType, lc.AmountBase, lc.CreditAccountId, lc.Notes, a.AccountCode, a.AccountName FROM dbo.PurchaseLandedCosts lc LEFT JOIN dbo.ChartOfAccounts a ON a.AccountId=lc.CreditAccountId WHERE lc.InvoiceId = ?;",
                (int(invoice_id),),
            )
            lcs = [
                {
                    "landed_cost_id": int(cr[0]), "cost_type": str(cr[1]), "amount_base": float(cr[2]),
                    "credit_account_id": int(cr[3]),
                    "credit_account_code": str(cr[5] or ""),
                    "credit_account_name": str(cr[6] or ""),
                    "notes": str(cr[4] or ""),
                }
                for cr in cur.fetchall()
            ]
            out = self._enrich_sql_invoice(raw, r)
            out["lines"] = lines
            out["landed_costs"] = lcs
            return out

    def _prior_cost_for_cancellation(self, invoice, item_id):
        """Do not retroactively change the cost of a later posted sale."""
        journal_id = invoice["journal_id"]
        if self.is_demo:
            sold = {r["invoice_id"] for r in self.store.sales_invoices
                    if r["status"] == "POSTED" and r["journal_id"] > journal_id}
            later_sale = any(l["item_id"] == item_id and l["invoice_id"] in sold
                             for l in self.store.sales_invoice_lines)
            active = {r["invoice_id"] for r in self.store.purchase_invoices
                      if r["status"] == "POSTED" and r["invoice_id"] != invoice["invoice_id"]}
            remaining = [l for l in self.store.purchase_invoice_lines
                         if l["item_id"] == item_id and l["invoice_id"] in active]
            last = max(remaining, key=lambda l: (l["invoice_id"],l["line_no"]), default=None)
            prior = last["effective_unit_cost_base"] if last else 0
        else:
            with self.store._connect() as conn:
                cur = conn.cursor()
                cur.execute("""SELECT TOP 1 1 FROM dbo.SalesInvoiceLines L JOIN dbo.SalesInvoices H
                    ON H.InvoiceId=L.InvoiceId WHERE H.Status=N'POSTED' AND H.JournalId>? AND L.ItemId=?""",
                    (journal_id,item_id))
                later_sale = cur.fetchone() is not None
                cur.execute("""SELECT TOP 1 L.EffectiveUnitCostBase FROM dbo.PurchaseInvoiceLines L
                    JOIN dbo.PurchaseInvoices H ON H.InvoiceId=L.InvoiceId
                    WHERE H.Status=N'POSTED' AND H.InvoiceId<>? AND L.ItemId=?
                    ORDER BY H.InvoiceId DESC,L.[LineNo] DESC""",(invoice["invoice_id"],item_id))
                row = cur.fetchone()
                prior = float(row[0]) if row else 0
        if later_sale:
            raise ValueError("تعذر إلغاء الشراء لوجود بيع لاحق للصنف. اعكس البيع المرتبط أو نفّذ تسوية تكلفة معتمدة.")
        return prior

    @financial_operation
    def cancel_purchase_invoice(self, invoice_id: int, cancel_date: str, reason: str, actor_id: int) -> Dict[str, Any]:
        inv = self.get_purchase_invoice(invoice_id)
        if inv["status"] != "POSTED":
            raise ValueError("فاتورة المشتريات ملغاة مسبقاً.")
        cdate = validate_iso_date(cancel_date, "تاريخ الإلغاء")
        if cdate < inv["invoice_date"]:
            raise ValueError("تاريخ الإلغاء يسبق تاريخ الفاتورة.")
        if inv["payment_type"] == "CREDIT" and inv["paid_amount_base"] > 0:
            raise ValueError("يجب عكس تسويات الفاتورة قبل إلغائها.")
        clean_reason = str(reason or "").strip()
        if not clean_reason:
            raise ValueError("يجب ذكر سبب إلغاء الفاتورة لأغراض التدقيق.")

        prior_cost = {iid: self._prior_cost_for_cancellation(inv, iid) for iid in {l["item_id"] for l in inv["lines"]}}

        # 1. Cancel linked Stock IN transaction FIRST (enforces strict anti-negative-stock guard!)
        if inv.get("stock_trans_id"):
            self.ops.cancel_transaction(int(inv["stock_trans_id"]), f"إلغاء فاتورة مشتريات {inv['invoice_no']}: {clean_reason}", actor_id, _lot_document_cancel=True)

        # 2. Reverse GL Journal
        rev = self.gl.reverse_journal(int(inv["journal_id"]), cdate, f"إلغاء فاتورة مشتريات {inv['invoice_no']}: {clean_reason}", actor_id)
        rev_id = int(rev["journal_id"])

        # 3. Adjust TotalQtyOnHand in ItemCosts
        for ln in inv["lines"]:
            value = decimal_value(ln["line_total_base"]) + decimal_value(ln["allocated_landed_cost_base"])
            self._update_item_wac(ln["item_id"], -ln["base_quantity"], -value, prior_cost[ln["item_id"]])

        if self.is_demo:
            raw_inv = next(x for x in self.store.purchase_invoices if int(x["invoice_id"]) == int(invoice_id))  # type: ignore
            raw_inv["status"] = "CANCELLED"
            raw_inv["reversal_journal_id"] = rev_id
        else:
            sql_store = self.store  # type: ignore
            with sql_store._connect() as conn:
                conn.cursor().execute(
                    "UPDATE dbo.PurchaseInvoices SET Status = N'CANCELLED', ReversalJournalId = ? WHERE InvoiceId = ?;",
                    (rev_id, int(invoice_id)),
                )
                conn.commit()
        self.store.write_audit_log("PurchaseInvoices", int(invoice_id), "CANCEL", f"إلغاء {inv['invoice_no']} بالقيد {rev['journal_no']}", actor_id)
        return self.get_purchase_invoice(invoice_id)
