"""ERP Phase 5 — Customers, Hybrid Multi-Unit Pricing, Sales Invoices, Quick POS & COGS Engine (v13.4).

Enforces strict accounting & inventory invariants in both SQL Server & Demo Mode:
  - Hybrid Multi-Unit Pricing: explicit (ItemId, UnitId) price override OR automatic BasePrice * ConversionFactor
  - Strict Credit Limit guard on CREDIT sales when CreditLimitBase > 0
  - Every posted Sales Invoice creates a linked 'OUT' Stock Transaction via OperationsService
    (automatically enforcing anti-negative-stock guard in the target leaf store!)
  - Automatic Balanced Double-Entry GL Posting (Revenue + COGS in one atomic journal):
      DR CashBox / BankAccount / Customer (1104) = NetTotalBase
      CR SALES_REVENUE (4101)                    = NetTotalBase
      (if TotalCogsBase > 0):
      DR COGS (5101)                             = TotalCogsBase
      CR INVENTORY_ASSET (1105)                  = TotalCogsBase
  - Immutable Cancellation: cancels linked 'OUT' Stock Transaction (restoring stock), posts GL Reversal,
    restores ItemCosts.TotalQtyOnHand, and marks invoice CANCELLED.
"""
from __future__ import annotations
from .record_scope import invoice_allowed, invoice_predicate
from .posting_transaction import atomic_write, financial_operation, finish_sql_cursor
from . import pos_mixed_store
from .amounts import allocate_amount, quant, product, stock_quantity, decimal_value, invoice_unit_price, add_amount, legacy_exact_number, nonnegative_amount, positive_amount, legacy_input_number

import datetime as dt
from typing import Any, Dict, List, Optional

from .accounting_store import AccountingCoreService
from .db import DataStore, DemoDataStore, SqlServerDataStore
from .gl_store import GeneralLedgerService
from .master_store import MasterDataService
from .ops_store import OperationsService
from .purchasing_store import PurchasingService
from .treasury_store import TreasuryService
from .validators import validate_document_references, nvarchar, validate_finite_number, validate_iso_date
from .vat_engine import compute_invoice_vat, compute_lines_vat

SALE_PAY_AR = {"CASH": "نقدي (صندوق)", "BANK": "تحويل بنكي", "CREDIT": "آجل (ذمم عملاء)", "MIXED": "دفع مختلط"}
SI_STATUS_AR = {"POSTED": "مرحّلة", "CANCELLED": "ملغاة بقيد عكسي"}


class SalesService:
    """Enterprise Customers, Hybrid Multi-Unit Pricing, Sales Invoices, POS & COGS Service."""

    def __init__(
        self,
        store: DataStore,
        master_svc: MasterDataService,
        ops_svc: OperationsService,
        acct_svc: AccountingCoreService,
        gl_svc: GeneralLedgerService,
        treasury_svc: TreasuryService,
        purchasing_svc: PurchasingService,
    ):
        self.store = store
        self.master = master_svc
        self.ops = ops_svc
        self.acct = acct_svc
        self.gl = gl_svc
        self.treasury = treasury_svc
        self.purchasing = purchasing_svc
        self.is_demo = isinstance(store, DemoDataStore)
        self.policies = None
        if self.is_demo:
            self._init_demo_sales()

    def attach_policies(self, policies_svc: Any) -> None:
        self.policies = policies_svc

    def _init_demo_sales(self) -> None:
        s: DemoDataStore = self.store  # type: ignore
        if hasattr(s, "_sales_ready"):
            return
        s._sales_ready = True  # type: ignore
        settings = self.gl.get_settings()
        cust_acc = int(settings.get("CUSTOMERS_CONTROL") or 0)
        now_iso = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        s.customers = [  # type: ignore
            {
                "customer_id": 1, "customer_code": "CUS-001", "customer_name": "عميل نقدي عام (نقطة بيع)",
                "phone": "", "email": "", "address": "", "tax_no": "",
                "credit_limit_base": 0.0, "account_id": cust_acc, "customer_group_id": 2, "is_active": True, "created_at": now_iso,
            }
        ]
        s.item_prices = []  # type: ignore
        s.sales_invoices = []  # type: ignore
        s.sales_invoice_lines = []  # type: ignore

    def _get_customer_groups_map(self) -> Dict[int, Dict[str, Any]]:
        if self.is_demo:
            return {int(g["group_id"]): dict(g) for g in getattr(self.store, "_customer_groups", [])}
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT OBJECT_ID('dbo.CustomerGroups', 'U');")
            if not cur.fetchone()[0]:
                return {}
            cur.execute(
                "SELECT GroupID, GroupCode, GroupName, ParentReceivableAccountID, DefaultCreditLimit, DefaultDiscountPct, PriceTierCode FROM dbo.CustomerGroups;"
            )
            return {
                int(r[0]): {
                    "group_id": int(r[0]), "group_code": str(r[1]), "group_name": str(r[2]),
                    "parent_receivable_account_id": int(r[3]) if r[3] is not None else None,
                    "default_credit_limit": float(r[4] or 0.0),
                    "default_discount_pct": float(r[5] or 0.0),
                    "price_tier_code": str(r[6] or "STANDARD"),
                }
                for r in cur.fetchall()
            }

    # ---------------- CUSTOMERS ----------------
    def list_customers(
        self, search: str = "", include_inactive: bool = False, group_id: Optional[int] = None,
        *, _exact_financial: bool = False
    ) -> List[Dict[str, Any]]:
        q = (search or "").strip().lower()
        accts = {a["account_id"]: a for a in self.acct.list_accounts(include_inactive=True)}
        cg_map = self._get_customer_groups_map()

        if self.is_demo:
            rows = [dict(x) for x in self.store.customers if include_inactive or x["is_active"]]  # type: ignore
            if group_id is not None:
                rows = [r for r in rows if r.get("customer_group_id") == int(group_id)]
            if q:
                rows = [r for r in rows if q in r["customer_code"].lower() or q in r["customer_name"].lower() or q in r["phone"].lower()]
            bal_map = {}
            for inv in self.store.sales_invoices:  # type: ignore
                if inv["status"] == "POSTED" and inv["payment_type"] in ("CREDIT","MIXED"):
                    cid = int(inv["customer_id"])
                    bal_map[cid] = bal_map.get(cid, 0) + decimal_value(inv["net_total_base"]) - decimal_value(inv["paid_amount_base"])
            for sr in getattr(self.store, "sales_returns", []):
                if sr.get("status") == "POSTED" and sr.get("refund_type") == "CREDIT_NOTE":
                    cid = int(sr["customer_id"])
                    bal_map[cid] = bal_map.get(cid, 0) - decimal_value(sr["net_total_base"])
        else:
            sql_store: SqlServerDataStore = self.store  # type: ignore
            bal_map = {}
            with sql_store._connect() as conn:
                cur = conn.cursor()
                cur.execute("SELECT COL_LENGTH('dbo.Customers', 'CustomerGroupID');")
                has_cg_col = cur.fetchone()[0] is not None
                if has_cg_col:
                    cur.execute(
                        """
                        SELECT CustomerId, CustomerCode, CustomerName, Phone, Email, Address, TaxNo, CreditLimitBase, AccountId, IsActive, CustomerGroupID
                        FROM dbo.Customers
                        WHERE (? = 1 OR IsActive = 1)
                          AND (? IS NULL OR CustomerGroupID = ?)
                          AND (? = N'' OR LOWER(CustomerCode) LIKE N'%' + ? + N'%' OR LOWER(CustomerName) LIKE N'%' + ? + N'%' OR LOWER(Phone) LIKE N'%' + ? + N'%')
                        ORDER BY CustomerCode ASC;
                        """,
                        (1 if include_inactive else 0, group_id, group_id, q, q, q, q),
                    )
                    rows = [
                        {
                            "customer_id": int(r[0]), "customer_code": str(r[1]), "customer_name": str(r[2]),
                            "phone": str(r[3] or ""), "email": str(r[4] or ""), "address": str(r[5] or ""),
                            "tax_no": str(r[6] or ""), "credit_limit_base": decimal_value(r[7]), "account_id": int(r[8]),
                            "is_active": bool(r[9]),
                            "customer_group_id": int(r[10]) if r[10] is not None else None,
                        }
                        for r in cur.fetchall()
                    ]
                else:
                    cur.execute(
                        """
                        SELECT CustomerId, CustomerCode, CustomerName, Phone, Email, Address, TaxNo, CreditLimitBase, AccountId, IsActive
                        FROM dbo.Customers
                        WHERE (? = 1 OR IsActive = 1)
                          AND (? = N'' OR LOWER(CustomerCode) LIKE N'%' + ? + N'%' OR LOWER(CustomerName) LIKE N'%' + ? + N'%' OR LOWER(Phone) LIKE N'%' + ? + N'%')
                        ORDER BY CustomerCode ASC;
                        """,
                        (1 if include_inactive else 0, q, q, q, q),
                    )
                    rows = [
                        {
                            "customer_id": int(r[0]), "customer_code": str(r[1]), "customer_name": str(r[2]),
                            "phone": str(r[3] or ""), "email": str(r[4] or ""), "address": str(r[5] or ""),
                            "tax_no": str(r[6] or ""), "credit_limit_base": decimal_value(r[7]), "account_id": int(r[8]),
                            "is_active": bool(r[9]), "customer_group_id": None,
                        }
                        for r in cur.fetchall()
                    ]
                cur.execute(
                    """
                    SELECT CustomerId, SUM(AmountBase)
                    FROM (
                        SELECT CustomerId, NetTotalBase - PaidAmountBase AS AmountBase
                        FROM dbo.SalesInvoices
                        WHERE Status = N'POSTED' AND PaymentType IN (N'CREDIT',N'MIXED')
                        UNION ALL
                        SELECT CustomerId, -NetTotalBase
                        FROM dbo.SalesReturns
                        WHERE Status = N'POSTED' AND RefundType = N'CREDIT_NOTE'
                    ) Movements
                    GROUP BY CustomerId;
                    """
                )
                for br in cur.fetchall():
                    bal_map[int(br[0])] = decimal_value(br[1])

        for r in rows:
            acc = accts.get(r["account_id"], {})
            r["account_code"] = acc.get("account_code", "")
            r["account_name"] = acc.get("account_name", "")
            r["receivable_balance_base"] = bal_map.get(r["customer_id"], decimal_value(0))
            r["credit_limit_base"] = decimal_value(r["credit_limit_base"])
            if not _exact_financial:
                r["receivable_balance_base"] = legacy_input_number(r["receivable_balance_base"])
                r["credit_limit_base"] = legacy_exact_number(r["credit_limit_base"])
            gid = r.get("customer_group_id")
            grp = cg_map.get(int(gid)) if gid else None
            r["customer_group_id"] = int(gid) if gid else None
            r["customer_group_code"] = grp["group_code"] if grp else ""
            r["customer_group_name"] = grp["group_name"] if grp else ""
            r["default_discount_pct"] = float(grp.get("default_discount_pct", 0.0)) if grp else 0.0
            r["price_tier_code"] = grp.get("price_tier_code", "STANDARD") if grp else "STANDARD"
        return rows

    @atomic_write
    def create_customer(self, data: Dict[str, Any], actor_id: int) -> Dict[str, Any]:
        code = nvarchar(str(data.get("customer_code") or "").upper(), 30)
        name = nvarchar(data.get("customer_name"), 200)
        if not name:
            raise ValueError("اسم العميل إلزامي.")
        phone = nvarchar(data.get("phone"), 60)
        email = nvarchar(data.get("email"), 120)
        address = nvarchar(data.get("address"), 250)
        tax_no = nvarchar(data.get("tax_no"), 80)
        climit = quant(decimal_value(data.get("credit_limit_base", 0)))
        if decimal_value(data.get("credit_limit_base", 0)) < 0:
            raise ValueError("حد الائتمان لا يمكن أن يكون سالباً.")
        legacy_exact_number(climit)
        settings = self.gl.get_settings()
        cg_id = int(data["customer_group_id"]) if data.get("customer_group_id") else None
        cg_map = self._get_customer_groups_map()
        grp_acc_id = None
        if cg_id is not None:
            if cg_id not in cg_map:
                raise ValueError("مجموعة العملاء المحددة غير موجودة.")
            grp = cg_map[cg_id]
            grp_acc_id = grp.get("parent_receivable_account_id")
            if climit == 0 and decimal_value(grp.get("default_credit_limit") or 0) > 0:
                climit = quant(grp["default_credit_limit"])
        legacy_exact_number(climit)
        # 3-Tier Auto-Inheritance: Explicit Account -> Customer Group Receivable Account -> System Control (1104)
        acc_id = int(data.get("account_id") or grp_acc_id or settings.get("CUSTOMERS_CONTROL") or 0)
        if not acc_id:
            raise ValueError("حساب ذمم العملاء (1104) غير مهيأ.")

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            if not code:
                serial = len(s.customers) + 1
                used = {row["customer_code"].upper() for row in s.customers}
                while f"CUS-{serial:03d}" in used:
                    serial += 1
                code = f"CUS-{serial:03d}"  # type: ignore
            if any(x["customer_code"].upper() == code for x in s.customers):  # type: ignore
                raise ValueError(f"كود العميل ({code}) مستخدم مسبقاً.")
            new_id = max((int(x["customer_id"]) for x in s.customers), default=0) + 1  # type: ignore
            s.customers.append({  # type: ignore
                "customer_id": new_id, "customer_code": code, "customer_name": name,
                "phone": phone, "email": email, "address": address, "tax_no": tax_no,
                "credit_limit_base": legacy_exact_number(climit), "account_id": acc_id,
                "customer_group_id": cg_id, "is_active": True,
                "created_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            })
            self.store.write_audit_log("Customers", new_id, "ADD", f"إضافة عميل {code} — {name}", actor_id)
            return next(x for x in self.list_customers(include_inactive=True) if x["customer_id"] == new_id)

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            if not code:
                cur.execute("SELECT ISNULL(MAX(CustomerId), 0) + 1 FROM dbo.Customers WITH (UPDLOCK, HOLDLOCK);")
                serial = int(cur.fetchone()[0])
                while True:
                    code = f"CUS-{serial:03d}"
                    cur.execute("SELECT 1 FROM dbo.Customers WITH (UPDLOCK,HOLDLOCK) WHERE UPPER(CustomerCode)=?", (code,))
                    if not cur.fetchone():
                        break
                    serial += 1
            cur.execute("SELECT 1 FROM dbo.Customers WHERE UPPER(CustomerCode) = ?;", (code,))
            if cur.fetchone():
                raise ValueError(f"كود العميل ({code}) مستخدم مسبقاً.")
            cur.execute("SELECT COL_LENGTH('dbo.Customers', 'CustomerGroupID');")
            has_cg_col = cur.fetchone()[0] is not None
            if has_cg_col:
                cur.execute(
                    """
                    INSERT INTO dbo.Customers (CustomerCode, CustomerName, Phone, Email, Address, TaxNo, CreditLimitBase, AccountId, CustomerGroupID, IsActive)
                    OUTPUT INSERTED.CustomerId
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1);
                    """,
                    (code, name, phone, email, address, tax_no, round(climit, 4), acc_id, cg_id),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO dbo.Customers (CustomerCode, CustomerName, Phone, Email, Address, TaxNo, CreditLimitBase, AccountId, IsActive)
                    OUTPUT INSERTED.CustomerId
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1);
                    """,
                    (code, name, phone, email, address, tax_no, round(climit, 4), acc_id),
                )
            new_id = int(cur.fetchone()[0])
            conn.commit()
        self.store.write_audit_log("Customers", new_id, "ADD", f"إضافة عميل {code} — {name}", actor_id)
        return next(x for x in self.list_customers(include_inactive=True) if x["customer_id"] == new_id)

    @atomic_write
    def update_customer(self, customer_id: int, data: Dict[str, Any], actor_id: int) -> Dict[str, Any]:
        # Only supplied fields participate in the update. Empty strings intentionally
        # clear optional text; absence must never overwrite a stored value.
        changes = {}
        for key, limit in (("customer_name", 200), ("phone", 60), ("email", 120),
                           ("address", 250), ("tax_no", 80)):
            if key in data:
                changes[key] = nvarchar(data[key], limit)
        if "customer_name" in changes and not changes["customer_name"]:
            raise ValueError("اسم العميل إلزامي.")
        if "credit_limit_base" in data:
            limit = decimal_value(data["credit_limit_base"])
            if limit < 0:
                raise ValueError("حد الائتمان لا يمكن أن يكون سالباً.")
            changes["credit_limit_base"] = quant(limit)
            legacy_exact_number(changes["credit_limit_base"])
            if self.is_demo:
                changes["credit_limit_base"] = legacy_exact_number(changes["credit_limit_base"])
        if "is_active" in data:
            changes["is_active"] = bool(data["is_active"])
        cg_provided = "customer_group_id" in data
        cg_id = int(data["customer_group_id"]) if data.get("customer_group_id") else None
        grp_acc_id = None
        if cg_provided:
            if cg_id is not None:
                cg_map = self._get_customer_groups_map()
                if cg_id not in cg_map:
                    raise ValueError("مجموعة العملاء المحددة غير موجودة.")
                grp_acc_id = cg_map[cg_id].get("parent_receivable_account_id")
            changes["customer_group_id"] = cg_id
        explicit_acc_id = int(data["account_id"]) if data.get("account_id") else None
        # Preserve existing group assignment behavior; no automatic reassignment
        # for a partial update that does not mention the group.
        new_acc = explicit_acc_id or (int(grp_acc_id) if grp_acc_id else None)
        if self.is_demo:
            c = next((x for x in self.store.customers if int(x["customer_id"]) == int(customer_id)), None)
            if not c:
                raise KeyError("العميل غير موجود.")
            if new_acc:
                changes["account_id"] = new_acc
            if changes:
                c.update(changes)
                self.store.write_audit_log("Customers", int(customer_id), "EDIT", f"تعديل عميل {c['customer_code']}", actor_id)
            return next(x for x in self.list_customers(include_inactive=True) if x["customer_id"] == int(customer_id))

        # Fixed column allowlist, parameterized values. An atomic UPDATE of only
        # the supplied columns cannot clobber a concurrent edit to another field.
        columns = {"customer_name": "CustomerName", "phone": "Phone", "email": "Email",
                   "address": "Address", "tax_no": "TaxNo", "credit_limit_base": "CreditLimitBase",
                   "is_active": "IsActive", "customer_group_id": "CustomerGroupID",
                   "account_id": "AccountId"}
        with self.store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT COL_LENGTH('dbo.Customers', 'CustomerGroupID');")
            has_cg_col = cur.fetchone()[0] is not None
            if not has_cg_col:
                changes.pop("customer_group_id", None)
            elif cg_provided and new_acc:
                changes["account_id"] = new_acc
            if changes:
                assignments = ", ".join(columns[key] + "=?" for key in changes)
                cur.execute("UPDATE dbo.Customers SET " + assignments + " WHERE CustomerId=?;",
                            tuple(changes.values()) + (int(customer_id),))
                if cur.rowcount == 0:
                    raise KeyError("العميل غير موجود.")
                conn.commit()
            else:
                cur.execute("SELECT CustomerId FROM dbo.Customers WHERE CustomerId=?", (int(customer_id),))
                if cur.fetchone() is None:
                    raise KeyError("العميل غير موجود.")
        if changes:
            self.store.write_audit_log("Customers", int(customer_id), "EDIT", f"تعديل عميل #{customer_id}", actor_id)
        return next(x for x in self.list_customers(include_inactive=True) if x["customer_id"] == int(customer_id))

    # ---------------- HYBRID MULTI-UNIT PRICING ----------------
    def list_item_prices(self, item_id: Optional[int] = None) -> List[Dict[str, Any]]:
        items_map = {int(x["item_id"]): x for x in self.master.list_items()}
        units_map = {int(u["unit_id"]): u["unit_name"] for u in self.master.list_units()}
        curs_map = {int(c["currency_id"]): c for c in self.acct.list_currencies()}

        if self.is_demo:
            rows = [dict(x) for x in self.store.item_prices if not item_id or int(x["item_id"]) == int(item_id)]  # type: ignore
        else:
            sql_store: SqlServerDataStore = self.store  # type: ignore
            with sql_store._connect() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    SELECT PriceId, ItemId, UnitId, SalePriceBase, MinPriceBase, PricingCurrencyId, PricingUnitPrice
                    FROM dbo.ItemPrices
                    WHERE (? IS NULL OR ItemId = ?)
                    ORDER BY ItemId ASC, UnitId ASC;
                    """,
                    (item_id, item_id),
                )
                rows = [
                    {
                        "price_id": int(r[0]), "item_id": int(r[1]), "unit_id": int(r[2]),
                        "sale_price_base": float(r[3]), "min_price_base": float(r[4]),
                        "pricing_currency_id": int(r[5]) if r[5] is not None else None,
                        "pricing_unit_price": float(r[6]) if r[6] is not None else None,
                    }
                    for r in cur.fetchall()
                ]
        for r in rows:
            it = items_map.get(r["item_id"], {})
            r["item_code"] = it.get("item_code", "")
            r["item_name"] = it.get("item_name", "")
            r["unit_name"] = units_map.get(r["unit_id"], "")
            pcid = r.get("pricing_currency_id")
            r["pricing_currency_code"] = curs_map.get(int(pcid), {}).get("currency_code", "") if pcid else ""
        return rows

    @financial_operation
    def upsert_item_price(
        self,
        item_id: int,
        unit_id: int,
        sale_price_base: float,
        min_price_base: float,
        actor_id: int,
        pricing_currency_id: Optional[int] = None,
        pricing_unit_price: Optional[float] = None,
    ) -> Dict[str, Any]:
        sp = nonnegative_amount(sale_price_base)
        mp = nonnegative_amount(min_price_base)
        # Honor the existing legacy Items.UnitId fallback when no ItemUnits row exists.
        self.purchasing._resolve_conversion_factor(item_id,unit_id)
        if mp > sp and not (pricing_currency_id and pricing_unit_price):
            raise ValueError("الحد الأدنى للسعر لا يمكن أن يتجاوز سعر البيع.")
        pcid = int(pricing_currency_id) if pricing_currency_id not in (None, "", 0) else None
        pprice = (
            positive_amount(pricing_unit_price)
            if pcid and pricing_unit_price not in (None, "", 0)
            else None
        )
        if pcid and not any(c["currency_id"]==pcid and c.get("is_active",True) for c in self.acct.list_currencies()):
            raise ValueError("عملة التسعير غير موجودة أو موقوفة.")
        if pcid and pprice is None:
            raise ValueError("يجب إدخال السعر بالعملة المرجعية عند تحديد عملة تسعير مرجعية.")

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            ex = next((x for x in s.item_prices if int(x["item_id"]) == int(item_id) and int(x["unit_id"]) == int(unit_id)), None)  # type: ignore
            if ex:
                ex["sale_price_base"] = round(sp, 4)
                ex["min_price_base"] = round(mp, 4)
                ex["pricing_currency_id"] = pcid
                ex["pricing_unit_price"] = pprice
            else:
                new_id = max((int(x["price_id"]) for x in s.item_prices), default=0) + 1  # type: ignore
                s.item_prices.append({  # type: ignore
                    "price_id": new_id, "item_id": int(item_id), "unit_id": int(unit_id),
                    "sale_price_base": round(sp, 4), "min_price_base": round(mp, 4),
                    "pricing_currency_id": pcid, "pricing_unit_price": pprice,
                })
            self.store.write_audit_log("ItemPrices", int(item_id), "EDIT", f"تحديث سعر الصنف #{item_id} للوحدة #{unit_id} = {sp:,.2f}", actor_id)
            return next(x for x in self.list_item_prices(item_id) if int(x["unit_id"]) == int(unit_id))

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                IF EXISTS (SELECT 1 FROM dbo.ItemPrices WHERE ItemId = ? AND UnitId = ?)
                    UPDATE dbo.ItemPrices
                    SET SalePriceBase = ?, MinPriceBase = ?, PricingCurrencyId = ?, PricingUnitPrice = ?, UpdatedAt = SYSDATETIME()
                    WHERE ItemId = ? AND UnitId = ?;
                ELSE
                    INSERT INTO dbo.ItemPrices (ItemId, UnitId, SalePriceBase, MinPriceBase, PricingCurrencyId, PricingUnitPrice)
                    VALUES (?, ?, ?, ?, ?, ?);
                """,
                (
                    int(item_id), int(unit_id),
                    quant(sp), quant(mp), pcid, quant(pprice) if pprice is not None else None, int(item_id), int(unit_id),
                    int(item_id), int(unit_id), quant(sp), quant(mp), pcid, quant(pprice) if pprice is not None else None,
                ),
            )
            finish_sql_cursor(cur)
            conn.commit()
        self.store.write_audit_log("ItemPrices", int(item_id), "EDIT", f"تحديث سعر الصنف #{item_id} = {sp:,.2f}", actor_id)
        return next(x for x in self.list_item_prices(item_id) if int(x["unit_id"]) == int(unit_id))

    def _compute_wac_unit_cost(self, item_id: int, cf: float) -> float:
        try:
            costs = self.purchasing.list_item_costs("")
            match = next((c for c in costs if int(c["item_id"]) == int(item_id)), None)
            wac = float(match["avg_cost_base"]) if match else 0.0
            return round(wac * cf, 4)
        except Exception:
            return 0.0

    def resolve_item_price(self, item_id: int, unit_id: int) -> Dict[str, Any]:
        """Hybrid pricing + IAS 2 Live FX Reference-Currency Shield (never modifies historical WAC)."""
        prices = self.list_item_prices(item_id)
        exact = next((p for p in prices if int(p["unit_id"]) == int(unit_id)), None)
        cf = self.purchasing._resolve_conversion_factor(item_id, unit_id)
        wac_unit = self._compute_wac_unit_cost(item_id, cf)
        today = dt.date.today().isoformat()

        def _apply_live_fx(rec: Dict[str, Any], factor: float, base_source: str) -> Dict[str, Any]:
            pcid = rec.get("pricing_currency_id")
            pprice = rec.get("pricing_unit_price")
            if pcid and pprice and float(pprice) > 0:
                live_rate = self.acct.get_effective_rate(int(pcid), today, rate_type="SELL")
                sale_b = float(quant(decimal_value(pprice) * decimal_value(factor) * decimal_value(live_rate)))
                min_b = round(float(rec["min_price_base"]) * factor, 4)
                return {
                    "item_id": int(item_id), "unit_id": int(unit_id), "conversion_factor": cf,
                    "sale_price_base": sale_b, "min_price_base": min_b,
                    "source": "LIVE_FX_REF",
                    "pricing_currency_id": int(pcid),
                    "pricing_currency_code": rec.get("pricing_currency_code", ""),
                    "pricing_unit_price": round(float(pprice) * factor, 4),
                    "live_fx_rate": live_rate,
                    "wac_unit_cost_base": wac_unit,
                    "below_cost_warning": bool(sale_b > 0 and wac_unit > 0 and sale_b < wac_unit),
                }
            sale_b = round(float(rec["sale_price_base"]) * factor, 4)
            min_b = round(float(rec["min_price_base"]) * factor, 4)
            return {
                "item_id": int(item_id), "unit_id": int(unit_id), "conversion_factor": cf,
                "sale_price_base": sale_b, "min_price_base": min_b,
                "source": base_source,
                "wac_unit_cost_base": wac_unit,
                "below_cost_warning": bool(sale_b > 0 and wac_unit > 0 and sale_b < wac_unit),
            }

        if exact:
            return _apply_live_fx(exact, 1.0, "EXPLICIT")
        iunits = self.master.list_item_units(item_id)
        base_u = next((u for u in iunits if abs(float(u.get("conversion_factor") or 1.0) - 1.0) < 0.0001), None)
        if base_u:
            bp = next((p for p in prices if int(p["unit_id"]) == int(base_u["unit_id"])), None)
            if bp:
                return _apply_live_fx(bp, cf, "AUTO_FACTOR")
        return {
            "item_id": int(item_id), "unit_id": int(unit_id), "conversion_factor": cf,
            "sale_price_base": 0.0, "min_price_base": 0.0, "source": "MANUAL",
            "wac_unit_cost_base": wac_unit, "below_cost_warning": False,
        }

    def invoice_exchange_rate(self, currency_id: int, on_date: str) -> float:
        rate = legacy_exact_number(self.acct.get_effective_rate(currency_id, on_date), 6)
        if rate <= 0:
            raise ValueError("سعر الصرف المعتمد يجب أن يكون موجباً.")
        return rate

    def resolve_document_price(self, item_id: int, unit_id: int, currency_id: int, on_date: str) -> Dict[str, Any]:
        # Keep existing hybrid price policy; conversion to document currency
        # is a separate, explicitly labelled operation at persisted precision.
        rate = self.invoice_exchange_rate(currency_id, on_date)
        quote = self.resolve_item_price(item_id, unit_id)
        base = decimal_value(quote["sale_price_base"])
        foreign = legacy_exact_number(base / decimal_value(rate)) if base > 0 else None
        return {**quote, "currency_id": currency_id, "on_date": on_date,
                "exchange_rate": rate, "sale_price_foreign": foreign if foreign and foreign > 0 else None}

    # ---------------- SALES INVOICES & POS ----------------
    @financial_operation
    def create_sales_invoice(self, data: Dict[str, Any], actor_id: int) -> Dict[str, Any]:
        validate_document_references(data)
        from .pos_drafts import guard_invoice_request
        guard_invoice_request(self.store,data.get("request_id"),actor_id)
        inv_date = validate_iso_date(data.get("invoice_date"), "تاريخ الفاتورة")
        due_date = validate_iso_date(data.get("due_date"), "تاريخ الاستحقاق") if data.get("due_date") else inv_date
        cus_id = int(data.get("customer_id") or 0)
        cuss = {c["customer_id"]: c for c in self.list_customers(include_inactive=False, _exact_financial=True)}
        cus = cuss.get(cus_id)
        if not cus:
            raise ValueError("يجب اختيار عميل نشط.")

        store_id = int(data.get("store_id") or 0)
        if store_id <= 0:
            raise ValueError("يجب تحديد المخزن الصارف للبضاعة.")

        pay_type = str(data.get("payment_type") or "CASH").strip().upper()
        if pay_type not in ("CASH", "BANK", "CREDIT","MIXED"):
            raise ValueError("طريقة التحصيل غير صالحة.")
        if pay_type!="MIXED" and (data.get("payments") or data.get("cash_received") is not None):
            raise ValueError("تخصيصات الدفع تتطلب نوع الدفع المختلط.")

        branches = self.acct.list_branches()
        if not branches:
            raise ValueError("لا يوجد فرع معرّف.")
        br_id = int(data.get("branch_id") or next((b["branch_id"] for b in branches if b.get("is_main")), branches[0]["branch_id"]))
        if not any(b["branch_id"] == br_id and b.get("is_active", True) for b in branches):
            raise ValueError("الفرع المحدد غير موجود أو موقوف.")

        # Cost Center (auto-resolve if SALES_REVENUE or COGS requires cost center)
        ccs = self.acct.list_cost_centers(include_inactive=False)
        cc_id = int(data["cost_center_id"]) if data.get("cost_center_id") not in (None, "", 0) else (int(ccs[0]["cost_center_id"]) if ccs else None)
        if cc_id is not None and not any(c["cost_center_id"] == cc_id for c in ccs):
            raise ValueError("مركز التكلفة غير موجود أو موقوف.")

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

        # Debit Account for Revenue Side
        cash_box_id: Optional[int] = None
        bank_acc_id: Optional[int] = None
        if pay_type == "MIXED":
            main_debit_acc = None
        elif pay_type == "CREDIT":
            main_debit_acc = int(cus["account_id"])
        elif pay_type == "CASH":
            boxes = {b["cash_box_id"]: b for b in self.treasury.list_cash_boxes(include_inactive=False)}
            cash_box_id = int(data.get("cash_box_id") or (next(iter(boxes.keys())) if boxes else 0))
            if cash_box_id not in boxes:
                raise ValueError("يجب اختيار صندوق نقدي نشط لفاتورة المبيعات النقدية.")
            main_debit_acc = int(boxes[cash_box_id]["account_id"])
        else:
            banks = {b["bank_account_id"]: b for b in self.treasury.list_bank_accounts(include_inactive=False)}
            bank_acc_id = int(data.get("bank_account_id") or (next(iter(banks.keys())) if banks else 0))
            if bank_acc_id not in banks:
                raise ValueError("يجب اختيار حساب بنكي نشط لفاتورة المبيعات البنكية.")
            main_debit_acc = int(banks[bank_acc_id]["account_id"])

        # Validate Lines & Snapshot Live WAC for COGS
        raw_lines = data.get("lines") or []
        if not raw_lines:
            raise ValueError("يجب إضافة صنف واحد على الأقل في فاتورة المبيعات.")

        prepared_lines: List[Dict[str, Any]] = []
        subtotal_f = 0.0
        total_cogs_b = 0.0
        issued = {}
        units_by_item = self.purchasing.master.list_item_units_bulk(
            [int(line.get("item_id") or 0) for line in raw_lines]
        ) if len(raw_lines) > 1 else {}
        for idx, ln in enumerate(raw_lines, start=1):
            iid = int(ln.get("item_id") or 0)
            uid = int(ln.get("unit_id") or 0)
            qty = stock_quantity(ln.get("quantity"))
            price_f = invoice_unit_price(ln.get("unit_price_foreign"))
            if iid <= 0 or uid <= 0:
                raise ValueError(f"السطر {idx}: يجب تحديد الصنف والوحدة.")
            cf = self.purchasing._resolve_conversion_factor(iid, uid, units_by_item.get(iid), posting=True)
            base_qty = stock_quantity(decimal_value(qty) * decimal_value(cf))
            line_tot_f = product(qty, price_f)
            subtotal_f = add_amount(subtotal_f, line_tot_f)

            ic = self.purchasing.get_item_cost(iid)
            unit_wac = float(ic["avg_cost_base"])
            prior_qty, prior_cost = issued.get(iid, (0, 0))
            used_qty = decimal_value(prior_qty) + decimal_value(base_qty)
            if used_qty == decimal_value(ic["total_qty_on_hand"]):
                line_cogs = legacy_exact_number(decimal_value(ic["carrying_value_base"]) - prior_cost)
            else:
                line_cogs = product(base_qty, unit_wac)
            issued[iid] = used_qty, prior_cost + decimal_value(line_cogs)
            total_cogs_b = add_amount(total_cogs_b, line_cogs)

            prepared_lines.append({
                "line_no": idx, "item_id": iid, "unit_id": uid, "quantity": round(qty, 4),
                "conversion_factor": round(cf, 6), "base_quantity": base_qty,
                "unit_price_foreign": round(price_f, 4), "line_total_foreign": line_tot_f, "vat_treatment": ln.get("vat_treatment"), "vat_rate": ln.get("vat_rate"), "vat_mode": ln.get("vat_mode"),
                "unit_wac_base": round(unit_wac, 6), "line_cogs_base": line_cogs,
            })

        disc_f = legacy_input_number(data.get("discount_foreign", 0) or 0)
        if disc_f < 0:
            raise ValueError("الخصم لا يمكن أن يكون سالباً.")
        tax_f = legacy_input_number(data.get("tax_foreign", 0) or 0)
        if tax_f < 0:
            raise ValueError("الضريبة لا يمكن أن يكون سالباً.")
        # v19.0 Phase 1 — Server-side Organization Policy Enforcement (POS / Discount / Price Edit / Below-Cost WAC)
        if self.policies is not None:
            is_pos_req = bool(data.get("is_pos"))
            if is_pos_req:
                self.policies.assert_module_enabled("mod_pos")
            pvals = self.policies.get_effective_policies()["values"]
            # 1. Max Cashier Discount %
            max_disc_pct = decimal_value(pvals.get("max_cashier_discount_pct", 100))
            if subtotal_f > 0 and disc_f > 0:
                actual_disc_pct = quant((decimal_value(disc_f) / decimal_value(subtotal_f)) * decimal_value(100), 4)
                if actual_disc_pct > max_disc_pct:
                    raise ValueError(
                        f"نسبة الخصم ({actual_disc_pct:.2f}%) تتجاوز الحد الأقصى المسموح في إعدادات المنشأة ({max_disc_pct:.2f}%)."
                    )
            # 2. POS Manual Price Edit Lock
            if is_pos_req and not bool(pvals.get("allow_pos_price_edit", True)):
                for ln in prepared_lines:
                    resolved_p = self.resolve_item_price(int(ln["item_id"]), int(ln["unit_id"]))
                    expected_f = quant(decimal_value(resolved_p["sale_price_base"]) / decimal_value(rate), 4) if rate > 0 else decimal_value(0)
                    actual_f = quant(decimal_value(ln["unit_price_foreign"]), 4)
                    if expected_f > 0 and abs(actual_f - expected_f) > decimal_value("0.01"):
                        raise ValueError(
                            f"تعديل سعر البيع يدوياً في نقطة البيع ممنوع حسب إعدادات المنشأة (السعر المعتمد: {expected_f}، المدخل: {actual_f})."
                        )
            # 3. Block Sale Below Cost (WAC) — compares net unit price AFTER discount & BEFORE tax, in base currency per base unit
            if bool(pvals.get("block_sale_below_cost", False)):
                unk_pol = str(pvals.get("unknown_cost_sale_policy", "ALLOW")).upper()
                line_discs = allocate_amount(disc_f, [ln["line_total_foreign"] for ln in prepared_lines]) if disc_f > 0 else [0.0] * len(prepared_lines)
                costs_by_item = {int(c["item_id"]): c for c in self.purchasing.list_item_costs("")}
                for ln, ld in zip(prepared_lines, line_discs):
                    qty_base = decimal_value(ln["quantity"]) * decimal_value(ln["conversion_factor"])
                    if qty_base <= 0:
                        continue
                    net_line_f = decimal_value(ln["line_total_foreign"]) - decimal_value(ld)
                    net_unit_base = quant((net_line_f * decimal_value(rate)) / qty_base, 4)
                    c_rec = costs_by_item.get(int(ln["item_id"]))
                    cost_known = bool(c_rec and (float(c_rec.get("avg_cost_base") or 0) > 0 or float(c_rec.get("total_qty_base") or 0) > 0))
                    if not cost_known:
                        if unk_pol == "BLOCK":
                            raise ValueError(
                                f"لا يمكن بيع الصنف (#{ln['item_id']}) لأن تكلفته غير معروفة وسياسة المنشأة تمنع البيع دون تكلفة موثقة."
                            )
                    else:
                        wac_base = quant(decimal_value(c_rec["avg_cost_base"]), 4)
                        if net_unit_base < wac_base:
                            raise ValueError(
                                f"سعر البيع الصافي بعد الخصم ({net_unit_base}) أقل من متوسط التكلفة المرجح ({wac_base}) للصنف (#{ln['item_id']})."
                            )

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
            is_purchase=False,
        )
        vat_mode = vat_calc["vat_mode"]
        vat_treatment = vat_calc["vat_treatment"]
        vat_rate = vat_calc["vat_rate"]
        tax_f = vat_calc["vat_foreign"]
        net_f = vat_calc["net_total_foreign"]
        taxable_b = vat_calc["taxable_base"]
        vat_b = vat_calc["vat_amount_base"]
        net_b = vat_calc["net_total_base"]
        if net_f <= 0:
            raise ValueError("صافي فاتورة المبيعات يجب أن يكون أكبر من صفر.")

        mixed = pos_mixed_store.prepare(self,data,cus,br_id,store_id,cur_id,rate,net_f) if pay_type=="MIXED" else None
        credit_amount = mixed["credit_due"] if mixed else decimal_value(net_b) if pay_type=="CREDIT" else decimal_value(0)
        # Credit Limit Guard applies only to the unpaid leg.
        if credit_amount>0 and decimal_value(cus["credit_limit_base"]) > 0:
            projected = decimal_value(cus["receivable_balance_base"]) + credit_amount
            if projected > decimal_value(cus["credit_limit_base"]):
                raise ValueError(
                    f"تجاوز حد الائتمان للعميل ({cus['customer_name']}): الرصيد المتوقع ({projected:,.2f}) يتجاوز الحد المسموح ({cus['credit_limit_base']:,.2f})."
                )

        # Store the exact line net rather than reallocate mixed VAT proportionally.
        for line in prepared_lines:
            line["line_total_base"] = float(quant(decimal_value(line["line_taxable_base"]) + decimal_value(line["line_vat_base"])))

        # Aggregate all lines in base units, including repeated items. This read
        # participates in the outer SERIALIZABLE posting transaction. The stock
        # procedure remains the final guard against any concurrent external write.
        for iid, (needed, _) in issued.items():
            available = decimal_value(self.ops.get_stock_balance(store_id, iid))
            if needed > available:
                raise ValueError(f"الرصيد المتاح غير كافٍ للصنف رقم {iid} (المتاح: {available}، المطلوب: {needed}).")

        # 1. Post Linked 'OUT' Stock Transaction FIRST (strict anti-negative-stock guard!)
        notes = nvarchar(data.get("notes"), 400)
        stock_res = self.ops.save_transaction(
            {
                "trans_type": "OUT",
                "trans_date": inv_date,
                "from_store_id": store_id,
                "_skip_gl_autopost": True,
                "_lot_sale": True,
                "_lot_pos_confirmation_required": bool(data.get("is_pos")),
                "_lot_confirmation": data.get("lot_confirmation"),
                "notes": f"صرف آلي لفاتورة مبيعات ({cus['customer_name']}) {notes}".strip(),
                "lines": [
                    {"item_id": pl["item_id"], "unit_id": pl["unit_id"], "quantity": pl["quantity"]}
                    for pl in prepared_lines
                ],
            },
            actor_id=actor_id,
        )
        stock_trans_id = int(stock_res.get("trans_id") or stock_res.get("transaction", {}).get("trans_id") or 0)

        # 2. Post Balanced Double-Entry GL Journal (Revenue + COGS)
        settings = self.gl.get_settings()
        rev_acc = int(settings.get("SALES_REVENUE") or 0)
        cogs_acc = int(settings.get("COGS") or 0)
        inv_acc = int(settings.get("INVENTORY_ASSET") or 0)
        if not rev_acc:
            raise ValueError("حساب إيرادات المبيعات (4101) غير مهيأ.")

        base_cur_id = int(base_cur["currency_id"])
        vat_out_acc = int(settings.get("VAT_OUTPUT") or 0)
        if vat_b > 0 and not vat_out_acc:
            raise ValueError("حساب ضريبة المخرجات (210401) غير مهيأ في إعدادات الحسابات.")
        rev_credit_b = taxable_b if vat_b > 0 else net_b
        gl_lines = ([{
                "account_id": r["account_id"], "currency_id": cur_id, "exchange_rate": rate,
                "debit_foreign": legacy_exact_number(r["amount_foreign"]), "credit_foreign": 0.0,
                "line_notes": "تخصيص دفع مختلط — "+r["method"],
            } for r in mixed["allocations"]] if mixed else [{
                "account_id": main_debit_acc, "currency_id": cur_id, "exchange_rate": rate,
                "debit_foreign": net_f, "credit_foreign": 0.0,
                "line_notes": f"تحصيل/ذمة مبيعات ({SALE_PAY_AR[pay_type]}) — {cus['customer_name']}",
            }]) + [
            {
                "account_id": rev_acc, "cost_center_id": cc_id, "currency_id": base_cur_id, "exchange_rate": 1.0,
                "debit_foreign": 0.0, "credit_foreign": rev_credit_b,
                "line_notes": f"إيراد فاتورة مبيعات — {cus['customer_name']}",
            },
        ]
        if vat_b > 0:
            gl_lines.append({
                "account_id": vat_out_acc, "currency_id": base_cur_id, "exchange_rate": 1.0,
                "debit_foreign": 0.0, "credit_foreign": vat_b,
                "line_notes": f"ضريبة القيمة المضافة — مخرجات ({vat_rate:.2f}%) — {cus['customer_name']}",
            })
        if total_cogs_b > 0 and cogs_acc and inv_acc:
            gl_lines.append({
                "account_id": cogs_acc, "cost_center_id": cc_id, "currency_id": base_cur_id, "exchange_rate": 1.0,
                "debit_foreign": total_cogs_b, "credit_foreign": 0.0,
                "line_notes": f"تكلفة البضاعة المباعة (COGS) — {cus['customer_name']}",
            })
            gl_lines.append({
                "account_id": inv_acc, "currency_id": base_cur_id, "exchange_rate": 1.0,
                "debit_foreign": 0.0, "credit_foreign": total_cogs_b,
                "line_notes": f"تخفيض المخزون السلعي بتكلفة WAC — {cus['customer_name']}",
            })

        jv = self.gl.create_journal(
            journal_date=inv_date,
            description=f"فاتورة مبيعات ({SALE_PAY_AR[pay_type]}) — {cus['customer_name']}",
            lines=gl_lines,
            actor_id=actor_id,
            branch_id=br_id,
            source_module="SALES_INV",
            status_val="POSTED",
        )

        jv_id = int(jv["journal_id"])

        # 3. Deduct TotalQtyOnHand in ItemCosts
        for pl in prepared_lines:
            cur_c = self.purchasing.get_item_cost(pl["item_id"])
            if cur_c["total_qty_on_hand"] or pl["line_cogs_base"]:
                self.purchasing._update_item_wac(pl["item_id"], -pl["base_quantity"], -pl["line_cogs_base"], cur_c["last_purchase_cost_base"])

        paid_b = legacy_exact_number(mixed["paid_foreign"]) if mixed else net_b if pay_type in ("CASH", "BANK") else 0.0
        gross_profit_b = round((taxable_b if vat_b > 0 else net_b) - total_cogs_b, 4)
        now_iso = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            new_id = max((int(x["invoice_id"]) for x in s.sales_invoices), default=0) + 1  # type: ignore
            inv_no = f"SI-{inv_date[:4]}-{new_id:06d}"
            s.sales_invoices.append({  # type: ignore
                "invoice_id": new_id, "invoice_no": inv_no, "invoice_date": inv_date, "due_date": due_date,
                "customer_id": cus_id, "branch_id": br_id, "store_id": store_id, "cost_center_id": cc_id,
                "currency_id": cur_id, "exchange_rate": round(rate, 6), "payment_type": pay_type,
                "cash_box_id": cash_box_id, "bank_account_id": bank_acc_id,
                "subtotal_foreign": subtotal_f, "discount_foreign": disc_f, "tax_foreign": tax_f,
                "vat_mode": vat_mode, "vat_treatment": vat_treatment, "vat_rate": vat_rate,
                "taxable_base": taxable_b, "vat_amount_base": vat_b,
                "net_total_foreign": net_f, "net_total_base": net_b, "paid_amount_base": paid_b,
                "initial_paid_base": paid_b if mixed else None,
                "total_cogs_base": total_cogs_b, "gross_profit_base": gross_profit_b,
                "status": "POSTED", "stock_trans_id": stock_trans_id, "journal_id": jv_id,
                "reversal_journal_id": None, "notes": notes, "created_by": actor_id, "created_at": now_iso,
            })
            next_lid = max((int(x["line_id"]) for x in s.sales_invoice_lines), default=0) + 1  # type: ignore
            for i, pl in enumerate(prepared_lines):
                s.sales_invoice_lines.append({"line_id": next_lid + i, "invoice_id": new_id, **pl})  # type: ignore
            pos_mixed_store.persist(self.store,new_id,mixed)
            self.gl._link_new_invoice(jv_id, "SALES_INV", new_id)
            self.store.write_audit_log("SalesInvoices", new_id, "ADD", f"{inv_no} بمبلغ {net_b:,.2f} (ربح {gross_profit_b:,.2f})", actor_id)
            return self.get_sales_invoice(new_id)

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT ISNULL(MAX(InvoiceId), 0) + 1 FROM dbo.SalesInvoices WITH (UPDLOCK, HOLDLOCK);")
            seq = int(cur.fetchone()[0])
            inv_no = f"SI-{inv_date[:4]}-{seq:06d}"
            cur.execute(
                """
                INSERT INTO dbo.SalesInvoices
                    (InvoiceNo, InvoiceDate, DueDate, CustomerId, BranchId, StoreId, CostCenterId,
                     CurrencyId, ExchangeRate, PaymentType, CashBoxId, BankAccountId,
                     SubtotalForeign, DiscountForeign, TaxForeign, VatMode, VatTreatment, VatRate, TaxableBase, VatAmountBase,
                     NetTotalForeign, NetTotalBase, PaidAmountBase, InitialPaidBase,
                     TotalCogsBase, GrossProfitBase, Status, StockTransId, JournalId, Notes, CreatedBy)
                OUTPUT INSERTED.InvoiceId
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, N'POSTED', ?, ?, ?, ?);
                """,
                (
                    inv_no, inv_date, due_date, cus_id, br_id, store_id, cc_id,
                    cur_id, round(rate, 6), pay_type, cash_box_id, bank_acc_id,
                    subtotal_f, disc_f, tax_f, vat_mode, vat_treatment, vat_rate, taxable_b, vat_b,
                    net_f, net_b, paid_b, paid_b if mixed else None,
                    total_cogs_b, gross_profit_b, stock_trans_id or None, jv_id, notes, actor_id,
                ),
            )
            new_id = int(cur.fetchone()[0])
            for pl in prepared_lines:
                cur.execute(
                    """
                    INSERT INTO dbo.SalesInvoiceLines
                        (InvoiceId, [LineNo], ItemId, UnitId, Quantity, ConversionFactor, BaseQuantity,
                         UnitPriceForeign, LineTotalForeign, LineTotalBase, UnitWacBase, LineCogsBase,
                         VatTreatment, VatRate, VatMode, LineDiscountForeign, LineTaxableForeign, LineVatForeign, LineTaxableBase, LineVatBase, VatSnapshotRecorded)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1);
                    """,
                    (
                        new_id, pl["line_no"], pl["item_id"], pl["unit_id"], pl["quantity"],
                        pl["conversion_factor"], pl["base_quantity"], pl["unit_price_foreign"],
                        pl["line_total_foreign"], pl["line_total_base"], pl["unit_wac_base"], pl["line_cogs_base"],
                        pl["vat_treatment"], pl["vat_rate"], pl["vat_mode"], pl["line_discount_foreign"],
                        pl["line_taxable_foreign"], pl["line_vat_foreign"], pl["line_taxable_base"], pl["line_vat_base"],
                    ),
                )
            conn.commit()
        pos_mixed_store.persist(self.store,new_id,mixed)
        self.gl._link_new_invoice(jv_id, "SALES_INV", new_id)
        self.store.write_audit_log("SalesInvoices", new_id, "ADD", f"{inv_no} بمبلغ {net_b:,.2f}", actor_id)
        return self.get_sales_invoice(new_id)

    def _enrich_invoice(self, inv: Dict[str, Any], cuss, stores, curs) -> Dict[str, Any]:
        cus = cuss.get(inv["customer_id"], {})
        st = stores.get(inv["store_id"], {})
        cur = curs.get(inv["currency_id"], {})
        return {
            **inv,
            "customer_code": cus.get("customer_code", ""),
            "customer_name": cus.get("customer_name", ""),
            "store_name": st.get("store_name", ""),
            "currency_code": cur.get("currency_code", ""),
            "payment_type_ar": SALE_PAY_AR.get(inv["payment_type"], inv["payment_type"]),
            "status_ar": SI_STATUS_AR.get(inv["status"], inv["status"]),
        }

    def list_sales_invoices(
        self, customer_id: Optional[int] = None, status_filter: str = "", search: str = "", page: int = 1, page_size: int = 25,
        allowed_branches=None, allowed_stores=None
    ) -> Dict[str, Any]:
        cuss = {c["customer_id"]: c for c in self.list_customers(include_inactive=True)}
        stores = {s["store_id"]: s for s in self.master.list_stores()}
        curs = {c["currency_id"]: c for c in self.acct.list_currencies()}
        st_f = status_filter.strip().upper()
        q = search.strip().lower()

        if self.is_demo:
            rows = [r for r in self.store.sales_invoices if invoice_allowed(allowed_branches,allowed_stores,r["branch_id"],r["store_id"])]  # type: ignore
            if customer_id:
                rows = [r for r in rows if int(r["customer_id"]) == int(customer_id)]
            if st_f:
                rows = [r for r in rows if r["status"] == st_f]
            if q:
                rows = [r for r in rows if q in r["invoice_no"].lower() or q in cuss.get(r["customer_id"], {}).get("customer_name", "").lower()]
            rows.sort(key=lambda x: (x["invoice_date"], x["invoice_id"]), reverse=True)
            total = len(rows)
            start = (page - 1) * page_size
            items = [self._enrich_invoice(r, cuss, stores, curs) for r in rows[start:start + page_size]]
            return {"items": items, "total_count": total, "page": page, "page_size": page_size, "total_pages": max(1, (total + page_size - 1) // page_size)}

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            where = """
                WHERE (? IS NULL OR CustomerId = ?)
                  AND (? = N'' OR Status = ?)
                  AND (? = N'' OR LOWER(InvoiceNo) LIKE N'%' + ? + N'%')
            """
            predicate,scope_args=invoice_predicate(allowed_branches,allowed_stores)
            where+=predicate
            params = (customer_id, customer_id, st_f, st_f, q, q)+scope_args
            cur.execute(f"SELECT COUNT(*) FROM dbo.SalesInvoices {where};", params)
            total = int(cur.fetchone()[0])
            offset = (page - 1) * page_size
            cur.execute(
                f"""
                SELECT InvoiceId, InvoiceNo, CONVERT(NVARCHAR(10), InvoiceDate, 23), CONVERT(NVARCHAR(10), DueDate, 23),
                       CustomerId, BranchId, StoreId, CostCenterId, CurrencyId, ExchangeRate, PaymentType,
                       CashBoxId, BankAccountId, SubtotalForeign, DiscountForeign, TaxForeign,
                       NetTotalForeign, NetTotalBase, PaidAmountBase, TotalCogsBase, GrossProfitBase,
                       Status, StockTransId, JournalId, ReversalJournalId, Notes
                FROM dbo.SalesInvoices {where}
                ORDER BY InvoiceDate DESC, InvoiceId DESC
                OFFSET ? ROWS FETCH NEXT ? ROWS ONLY;
                """,
                params + (offset, page_size),
            )
            items = []
            for r in cur.fetchall():
                raw = {
                    "invoice_id": int(r[0]), "invoice_no": str(r[1]), "invoice_date": str(r[2]), "due_date": str(r[3] or ""),
                    "customer_id": int(r[4]), "branch_id": int(r[5]), "store_id": int(r[6]),
                    "cost_center_id": int(r[7]) if r[7] is not None else None,
                    "currency_id": int(r[8]), "exchange_rate": float(r[9]), "payment_type": str(r[10]),
                    "cash_box_id": int(r[11]) if r[11] is not None else None,
                    "bank_account_id": int(r[12]) if r[12] is not None else None,
                    "subtotal_foreign": float(r[13]), "discount_foreign": float(r[14]), "tax_foreign": float(r[15]),
                    "net_total_foreign": float(r[16]), "net_total_base": float(r[17]), "paid_amount_base": float(r[18]),
                    "total_cogs_base": float(r[19]), "gross_profit_base": float(r[20]), "status": str(r[21]),
                    "stock_trans_id": int(r[22]) if r[22] is not None else None,
                    "journal_id": int(r[23]), "reversal_journal_id": int(r[24]) if r[24] is not None else None,
                    "notes": str(r[25] or ""),
                }
                items.append(self._enrich_invoice(raw, cuss, stores, curs))
        return {"items": items, "total_count": total, "page": page, "page_size": page_size, "total_pages": max(1, (total + page_size - 1) // page_size)}

    def get_sales_invoice(self, invoice_id: int, allowed_branches=None, allowed_stores=None) -> Dict[str, Any]:
        if self.is_demo:
            cuss = {v["customer_id"]: v for v in self.store.customers}
            stores = {v["store_id"]: v for v in self.store.stores}
            curs = {v["currency_id"]: v for v in self.store.currencies}
            items_map = {v["item_id"]: v for v in self.store.items}
            units_map = {v["unit_id"]: v["unit_name"] for v in self.store.units}

            inv = next((x for x in self.store.sales_invoices if int(x["invoice_id"]) == int(invoice_id)), None)  # type: ignore
            if not inv or not invoice_allowed(allowed_branches,allowed_stores,inv["branch_id"],inv["store_id"]):
                raise KeyError("فاتورة المبيعات غير موجودة.")
            lines = [
                {
                    **ln,
                    "item_code": items_map.get(ln["item_id"], {}).get("item_code", ""),
                    "item_name": items_map.get(ln["item_id"], {}).get("item_name", ""),
                    "unit_name": units_map.get(ln["unit_id"], ""),
                }
                for ln in self.store.sales_invoice_lines if int(ln["invoice_id"]) == int(invoice_id)  # type: ignore
            ]
            out = self._enrich_invoice(dict(inv), cuss, stores, curs)
            out["lines"] = lines
            if out["payment_type"]=="MIXED":
                out["payments"]=pos_mixed_store.evidence(self.store,int(invoice_id))
            receipt=pos_mixed_store.receipt_evidence(self.store,int(invoice_id))
            if receipt is not None: out["pos_receipt"]=receipt
            return out

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            predicate,scope_args=invoice_predicate(allowed_branches,allowed_stores)
            hint=" WITH (HOLDLOCK)" if allowed_branches is not None or allowed_stores is not None else ""
            cur.execute(
                f"""
                SELECT InvoiceId, InvoiceNo, CONVERT(NVARCHAR(10), InvoiceDate, 23), CONVERT(NVARCHAR(10), DueDate, 23),
                       CustomerId, BranchId, StoreId, CostCenterId, CurrencyId, ExchangeRate, PaymentType,
                       CashBoxId, BankAccountId, SubtotalForeign, DiscountForeign, TaxForeign,
                       NetTotalForeign, NetTotalBase, PaidAmountBase, TotalCogsBase, GrossProfitBase,
                       Status, StockTransId, JournalId, ReversalJournalId, Notes, VatMode, VatTreatment, VatRate, TaxableBase, VatAmountBase, InitialPaidBase,
                       (SELECT p.CustomerCode FROM dbo.Customers p WHERE p.CustomerId=h.CustomerId),
                       (SELECT p.CustomerName FROM dbo.Customers p WHERE p.CustomerId=h.CustomerId),
                       (SELECT st.StoreName FROM dbo.Stores st WHERE st.StoreId=h.StoreId),
                       (SELECT c.CurrencyCode FROM dbo.Currencies c WHERE c.CurrencyId=h.CurrencyId)
                FROM dbo.SalesInvoices AS h{hint} WHERE InvoiceId = ?{predicate};
                """,
                (int(invoice_id),*scope_args),
            )
            r = cur.fetchone()
            if not r:
                raise KeyError("فاتورة المبيعات غير موجودة.")
            raw = {
                "invoice_id": int(r[0]), "invoice_no": str(r[1]), "invoice_date": str(r[2]), "due_date": str(r[3] or ""),
                "customer_id": int(r[4]), "branch_id": int(r[5]), "store_id": int(r[6]),
                "cost_center_id": int(r[7]) if r[7] is not None else None,
                "currency_id": int(r[8]), "exchange_rate": float(r[9]), "payment_type": str(r[10]),
                "cash_box_id": int(r[11]) if r[11] is not None else None,
                "bank_account_id": int(r[12]) if r[12] is not None else None,
                "subtotal_foreign": float(r[13]), "discount_foreign": float(r[14]), "tax_foreign": float(r[15]),
                "net_total_foreign": float(r[16]), "net_total_base": float(r[17]), "paid_amount_base": float(r[18]),
                "total_cogs_base": float(r[19]), "gross_profit_base": float(r[20]), "status": str(r[21]),
                "stock_trans_id": int(r[22]) if r[22] is not None else None,
                "journal_id": int(r[23]), "reversal_journal_id": int(r[24]) if r[24] is not None else None,
                "notes": str(r[25] or ""),
                "vat_mode": str(r[26]), "vat_treatment": str(r[27]), "vat_rate": float(r[28]),
                "taxable_base": float(r[29]), "vat_amount_base": float(r[30]),
                "initial_paid_base": legacy_exact_number(r[31]) if r[31] is not None else None,
            }
            cur.execute(
                """
                SELECT LineId, [LineNo], ItemId, UnitId, Quantity, ConversionFactor, BaseQuantity,
                       UnitPriceForeign, LineTotalForeign, LineTotalBase, UnitWacBase, LineCogsBase,
                       VatSnapshotRecorded, VatTreatment, VatRate, VatMode, LineDiscountForeign, LineTaxableForeign, LineVatForeign, LineTaxableBase, LineVatBase,
                       (SELECT i.ItemCode FROM dbo.Items i WHERE i.ItemId=l.ItemId),
                       (SELECT i.ItemName FROM dbo.Items i WHERE i.ItemId=l.ItemId),
                       (SELECT u.UnitName FROM dbo.Units u WHERE u.UnitId=l.UnitId)
                FROM dbo.SalesInvoiceLines AS l WHERE InvoiceId = ? ORDER BY [LineNo];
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
                    "line_total_base": legacy_exact_number(lr[9]), "unit_wac_base": legacy_exact_number(lr[10], 6), "line_cogs_base": legacy_exact_number(lr[11]),
                    **({"vat_treatment": str(lr[13]), "vat_rate": float(lr[14]), "vat_mode": str(lr[15]), "line_discount_foreign": float(lr[16]), "line_taxable_foreign": float(lr[17]), "line_vat_foreign": float(lr[18]), "line_taxable_base": float(lr[19]), "line_vat_base": float(lr[20])} if lr[12] else {}),
                }
                for lr in cur.fetchall()
            ]
            cuss = {raw["customer_id"]: {"customer_code":str(r[-4] or ""), "customer_name":str(r[-3] or "")}}
            stores = {raw["store_id"]: {"store_name":str(r[-2] or "")}}
            curs = {raw["currency_id"]: {"currency_code":str(r[-1] or "")}}
            out = self._enrich_invoice(raw, cuss, stores, curs)
            out["lines"] = lines
            if out["payment_type"]=="MIXED":
                out["payments"]=pos_mixed_store.evidence(self.store,int(invoice_id))
            receipt=pos_mixed_store.receipt_evidence(self.store,int(invoice_id))
            if receipt is not None: out["pos_receipt"]=receipt
            return out

    @financial_operation
    def cancel_sales_invoice(self, invoice_id: int, cancel_date: str, reason: str, actor_id: int) -> Dict[str, Any]:
        inv = self.get_sales_invoice(invoice_id)
        if inv["status"] != "POSTED":
            raise ValueError("فاتورة المبيعات ملغاة مسبقاً.")
        cdate = validate_iso_date(cancel_date, "تاريخ الإلغاء")
        if cdate < inv["invoice_date"]:
            raise ValueError("تاريخ الإلغاء يسبق تاريخ الفاتورة.")
        if inv["payment_type"]=="MIXED":
            pos_mixed_store.assert_can_cancel(self.store,inv)
        if inv["payment_type"] == "CREDIT" and inv["paid_amount_base"] > 0:
            raise ValueError("يجب عكس تسويات الفاتورة قبل إلغائها.")
        clean_reason = str(reason or "").strip()
        if not clean_reason:
            raise ValueError("يجب ذكر سبب إلغاء الفاتورة لأغراض التدقيق.")

        # 1. Cancel linked Stock OUT transaction (restores stock balance!)
        if inv.get("stock_trans_id"):
            self.ops.cancel_transaction(int(inv["stock_trans_id"]), f"إلغاء فاتورة مبيعات {inv['invoice_no']}: {clean_reason}", actor_id, _lot_document_cancel=True)

        # 2. Reverse GL Journal (reverses both Revenue & COGS!)
        rev = self.gl.reverse_journal(int(inv["journal_id"]), cdate, f"إلغاء فاتورة مبيعات {inv['invoice_no']}: {clean_reason}", actor_id)
        rev_id = int(rev["journal_id"])

        # 3. Restore TotalQtyOnHand in ItemCosts
        for ln in inv["lines"]:
            cur_c = self.purchasing.get_item_cost(ln["item_id"])
            if ln["line_cogs_base"] or cur_c["total_qty_on_hand"]:
                self.purchasing._update_item_wac(ln["item_id"], ln["base_quantity"], ln["line_cogs_base"], cur_c["last_purchase_cost_base"])

        if self.is_demo:
            raw_inv = next(x for x in self.store.sales_invoices if int(x["invoice_id"]) == int(invoice_id))  # type: ignore
            raw_inv["status"] = "CANCELLED"
            raw_inv["reversal_journal_id"] = rev_id
        else:
            sql_store = self.store  # type: ignore
            with sql_store._connect() as conn:
                conn.cursor().execute(
                    "UPDATE dbo.SalesInvoices SET Status = N'CANCELLED', ReversalJournalId = ? WHERE InvoiceId = ?;",
                    (rev_id, int(invoice_id)),
                )
                conn.commit()
        self.store.write_audit_log("SalesInvoices", int(invoice_id), "CANCEL", f"إلغاء {inv['invoice_no']} بالقيد {rev['journal_no']}", actor_id)
        return self.get_sales_invoice(invoice_id)
