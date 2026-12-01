"""ERP Phase 9 (v17.0) — Advanced Groups & Hierarchical Posting Profiles Engine.

Provides dual-mode (DemoDataStore + SqlServerDataStore) CRUD and 3-Tier Hierarchical Account Resolution:
  Priority 1: Explicit Record-Level Account (override)
  Priority 2: Advanced Group Posting Profile (SupplierGroup / CustomerGroup / ItemAccountingGroup / StoreGroup)
  Priority 3: System Standard Control Accounts (2101 AP, 1104 AR, 1105 Inventory, 4101 Revenue, 5101 COGS, 5201 Expense)

Zero modifications to legacy 001-005 inventory tables.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from .accounting_store import AccountingCoreService
from .db import DataStore, DemoDataStore, SqlServerDataStore

VALID_ACCOUNT_GROUP_TYPES = {"REPORTING", "CASHFLOW", "TREASURY_SCOPE", "EXPENSE_CONTROL"}
VALID_FREQUENCIES = {"MONTHLY", "QUARTERLY", "YEARLY", "ON_DEMAND"}

DEFAULT_CODES = {
    "AP": "2101",
    "AR": "1104",
    "INVENTORY": "1105",
    "REVENUE": "4101",
    "COGS": "5101",
    "EXPENSE": "5201",
}


class PostingProfilesService:
    """Manages Supplier/Customer/Store/Item/Account Groups, Recurring JV Templates & Hierarchical PostingResolver."""

    def __init__(self, store: DataStore, acct_svc: AccountingCoreService):
        self.store = store
        self.acct_svc = acct_svc
        self._init_demo_state()

    # ------------------------------------------------------------------
    # DEMO STORE SEEDING (mirrors sql/014_AdvancedGroupsPostingProfiles.sql)
    # ------------------------------------------------------------------
    def _find_account_id_by_code(self, code: str) -> Optional[int]:
        raw = self.acct_svc.list_accounts(); accts = raw.get("items", []) if isinstance(raw, dict) else (raw or [])
        for a in accts:
            if str(a.get("account_code", "")).strip() == code:
                return int(a["account_id"])
        return None

    def _find_account_info(self, account_id: Optional[int]) -> Dict[str, Any]:
        if not account_id:
            return {"account_id": None, "account_code": None, "account_name": None}
        raw = self.acct_svc.list_accounts(); accts = raw.get("items", []) if isinstance(raw, dict) else (raw or [])
        for a in accts:
            if int(a["account_id"]) == int(account_id):
                return {
                    "account_id": int(a["account_id"]),
                    "account_code": a.get("account_code"),
                    "account_name": a.get("account_name"),
                }
        return {"account_id": int(account_id), "account_code": None, "account_name": None}

    def _init_demo_state(self) -> None:
        if not isinstance(self.store, DemoDataStore):
            return
        if hasattr(self.store, "_adv_groups_ready"):
            return

        ap_id = self._find_account_id_by_code("2101")
        ar_id = self._find_account_id_by_code("1104")
        inv_id = self._find_account_id_by_code("1105")
        rev_id = self._find_account_id_by_code("4101")
        cogs_id = self._find_account_id_by_code("5101")
        exp_id = self._find_account_id_by_code("5201")
        raw_c = self.acct_svc.list_currencies(); curs = raw_c.get("items", []) if isinstance(raw_c, dict) else (raw_c or [])
        base_cur_id = next((c["currency_id"] for c in curs if c.get("is_base")), 1)

        self.store._supplier_groups = [
            {"group_id": 1, "group_code": "SUP-LOC", "group_name": "موردون محليون", "parent_payable_account_id": ap_id, "default_currency_id": base_cur_id, "payment_terms_days": 30, "default_landed_cost_account_id": None, "is_active": True},
            {"group_id": 2, "group_code": "SUP-EXT", "group_name": "موردون خارجيون واستيراد", "parent_payable_account_id": ap_id, "default_currency_id": base_cur_id, "payment_terms_days": 60, "default_landed_cost_account_id": None, "is_active": True},
            {"group_id": 3, "group_code": "SUP-SRV", "group_name": "موردو خدمات ونقل وتخليص", "parent_payable_account_id": ap_id, "default_currency_id": base_cur_id, "payment_terms_days": 15, "default_landed_cost_account_id": None, "is_active": True},
        ]
        self.store._customer_groups = [
            {"group_id": 1, "group_code": "CUS-WHL", "group_name": "عملاء الجملة", "parent_receivable_account_id": ar_id, "default_credit_limit": 250000.0, "default_discount_pct": 5.0, "price_tier_code": "WHOLESALE", "is_active": True},
            {"group_id": 2, "group_code": "CUS-RET", "group_name": "عملاء التجزئة والنقدي", "parent_receivable_account_id": ar_id, "default_credit_limit": 0.0, "default_discount_pct": 0.0, "price_tier_code": "RETAIL", "is_active": True},
            {"group_id": 3, "group_code": "CUS-CORP", "group_name": "الشركات والمؤسسات الآجلة", "parent_receivable_account_id": ar_id, "default_credit_limit": 500000.0, "default_discount_pct": 2.5, "price_tier_code": "CORPORATE", "is_active": True},
        ]
        self.store._store_groups = [
            {"group_id": 1, "group_code": "STR-COM", "group_name": "مخازن البضاعة التجارية", "inventory_account_id": inv_id, "internal_issue_expense_account_id": exp_id, "variance_account_id": cogs_id, "auto_post_internal_issue": False, "is_active": True},
            {"group_id": 2, "group_code": "STR-MNT", "group_name": "مخازن قطع الغيار والزيوت الداخلية", "inventory_account_id": inv_id, "internal_issue_expense_account_id": exp_id, "variance_account_id": exp_id, "auto_post_internal_issue": True, "is_active": True},
        ]
        self.store._store_group_map = {}  # store_id -> group_id
        self.store._item_acct_groups = [
            {"group_id": 1, "group_code": "ITM-GEN", "group_name": "البضاعة التجارية العامة", "inventory_account_id": inv_id, "sales_revenue_account_id": rev_id, "cogs_account_id": cogs_id, "variance_account_id": cogs_id, "is_active": True},
            {"group_id": 2, "group_code": "ITM-OIL", "group_name": "الزيوت والفلاتر ومواد الصيانة", "inventory_account_id": inv_id, "sales_revenue_account_id": rev_id, "cogs_account_id": cogs_id, "variance_account_id": exp_id, "is_active": True},
        ]
        self.store._cat_acct_map = {}  # category_id -> group_id
        self.store._account_groups = [
            {"account_group_id": 1, "group_code": "AG-CF-OPS", "group_name": "التدفقات النقدية التشغيلية", "group_type": "CASHFLOW", "description": "حسابات الإيرادات والمصروفات التشغيلية", "is_active": True},
            {"account_group_id": 2, "group_code": "AG-TRS-ALLOW", "group_name": "الحسابات المسموح ظهورها في الخزينة", "group_type": "TREASURY_SCOPE", "description": "تقييد الحسابات المقابلة المتاحة لأمناء الصناديق", "is_active": True},
        ]
        self.store._account_group_map = {}  # account_group_id -> set(account_id)
        self.store._recurring_templates = []
        self.store._adv_groups_ready = True

    # ------------------------------------------------------------------
    # 1. SUPPLIER GROUPS CRUD
    # ------------------------------------------------------------------
    def list_supplier_groups(self) -> Dict[str, Any]:
        if isinstance(self.store, DemoDataStore):
            return {"items": [dict(g) for g in self.store._supplier_groups]}
        assert isinstance(self.store, SqlServerDataStore)
        with self.store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT GroupID, GroupCode, GroupName, ParentPayableAccountID, DefaultCurrencyID, "
                "PaymentTermsDays, DefaultLandedCostAccountID, IsActive "
                "FROM dbo.SupplierGroups ORDER BY GroupCode"
            )
            rows = [
                {
                    "group_id": r[0], "group_code": r[1], "group_name": r[2],
                    "parent_payable_account_id": r[3], "default_currency_id": r[4],
                    "payment_terms_days": r[5], "default_landed_cost_account_id": r[6],
                    "is_active": bool(r[7]),
                }
                for r in cur.fetchall()
            ]
        return {"items": rows}

    def create_supplier_group(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        code = str(payload.get("group_code") or "").strip().upper()
        name = str(payload.get("group_name") or "").strip()
        if not code or not name:
            raise ValueError("يرجى إدخال كود واسم مجموعة الموردين.")
        terms = int(payload.get("payment_terms_days", 30))
        if terms < 0 or terms > 3650:
            raise ValueError("مهلة السداد يجب أن تكون بين 0 و 3650 يوماً.")

        if isinstance(self.store, DemoDataStore):
            if any(g["group_code"] == code for g in self.store._supplier_groups):
                raise ValueError(f"كود مجموعة الموردين ({code}) مستخدم مسبقاً.")
            nid = max((g["group_id"] for g in self.store._supplier_groups), default=0) + 1
            rec = {
                "group_id": nid, "group_code": code, "group_name": name,
                "parent_payable_account_id": payload.get("parent_payable_account_id"),
                "default_currency_id": payload.get("default_currency_id"),
                "payment_terms_days": terms,
                "default_landed_cost_account_id": payload.get("default_landed_cost_account_id"),
                "is_active": True,
            }
            self.store._supplier_groups.append(rec)
            return rec

        assert isinstance(self.store, SqlServerDataStore)
        with self.store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO dbo.SupplierGroups (GroupCode, GroupName, ParentPayableAccountID, DefaultCurrencyID, PaymentTermsDays, DefaultLandedCostAccountID) "
                "OUTPUT INSERTED.GroupID VALUES (?, ?, ?, ?, ?, ?)",
                (code, name, payload.get("parent_payable_account_id"), payload.get("default_currency_id"), terms, payload.get("default_landed_cost_account_id")),
            )
            nid = int(cur.fetchone()[0])
            conn.commit()
        return {"group_id": nid, "group_code": code, "group_name": name, "payment_terms_days": terms, "is_active": True}

    # ------------------------------------------------------------------
    # 2. CUSTOMER GROUPS CRUD
    # ------------------------------------------------------------------
    def list_customer_groups(self) -> Dict[str, Any]:
        if isinstance(self.store, DemoDataStore):
            return {"items": [dict(g) for g in self.store._customer_groups]}
        assert isinstance(self.store, SqlServerDataStore)
        with self.store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT GroupID, GroupCode, GroupName, ParentReceivableAccountID, DefaultCreditLimit, "
                "DefaultDiscountPct, PriceTierCode, IsActive FROM dbo.CustomerGroups ORDER BY GroupCode"
            )
            rows = [
                {
                    "group_id": r[0], "group_code": r[1], "group_name": r[2],
                    "parent_receivable_account_id": r[3], "default_credit_limit": float(r[4] or 0),
                    "default_discount_pct": float(r[5] or 0), "price_tier_code": r[6],
                    "is_active": bool(r[7]),
                }
                for r in cur.fetchall()
            ]
        return {"items": rows}

    def create_customer_group(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        code = str(payload.get("group_code") or "").strip().upper()
        name = str(payload.get("group_name") or "").strip()
        if not code or not name:
            raise ValueError("يرجى إدخال كود واسم مجموعة العملاء.")
        credit = float(payload.get("default_credit_limit", 0) or 0)
        disc = float(payload.get("default_discount_pct", 0) or 0)
        if credit < 0:
            raise ValueError("حد الائتمان لا يمكن أن يكون سالباً.")
        if disc < 0 or disc > 100:
            raise ValueError("نسبة الخصم الافتراضية يجب أن تكون بين 0% و 100%.")
        tier = str(payload.get("price_tier_code") or "STANDARD").strip().upper()

        if isinstance(self.store, DemoDataStore):
            if any(g["group_code"] == code for g in self.store._customer_groups):
                raise ValueError(f"كود مجموعة العملاء ({code}) مستخدم مسبقاً.")
            nid = max((g["group_id"] for g in self.store._customer_groups), default=0) + 1
            rec = {
                "group_id": nid, "group_code": code, "group_name": name,
                "parent_receivable_account_id": payload.get("parent_receivable_account_id"),
                "default_credit_limit": credit, "default_discount_pct": disc,
                "price_tier_code": tier, "is_active": True,
            }
            self.store._customer_groups.append(rec)
            return rec

        assert isinstance(self.store, SqlServerDataStore)
        with self.store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO dbo.CustomerGroups (GroupCode, GroupName, ParentReceivableAccountID, DefaultCreditLimit, DefaultDiscountPct, PriceTierCode) "
                "OUTPUT INSERTED.GroupID VALUES (?, ?, ?, ?, ?, ?)",
                (code, name, payload.get("parent_receivable_account_id"), credit, disc, tier),
            )
            nid = int(cur.fetchone()[0])
            conn.commit()
        return {"group_id": nid, "group_code": code, "group_name": name, "default_credit_limit": credit, "default_discount_pct": disc, "price_tier_code": tier, "is_active": True}

    # ------------------------------------------------------------------
    # 3. STORE GROUPS CRUD & MAPPING
    # ------------------------------------------------------------------
    def list_store_groups(self) -> Dict[str, Any]:
        if isinstance(self.store, DemoDataStore):
            items = []
            for g in self.store._store_groups:
                d = dict(g)
                d["assigned_store_ids"] = [sid for sid, gid in self.store._store_group_map.items() if gid == g["group_id"]]
                items.append(d)
            return {"items": items}
        assert isinstance(self.store, SqlServerDataStore)
        with self.store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT GroupID, GroupCode, GroupName, InventoryAccountID, InternalIssueExpenseAccountID, "
                "VarianceAccountID, AutoPostInternalIssue, IsActive FROM dbo.StoreGroups ORDER BY GroupCode"
            )
            groups = [
                {
                    "group_id": r[0], "group_code": r[1], "group_name": r[2],
                    "inventory_account_id": r[3], "internal_issue_expense_account_id": r[4],
                    "variance_account_id": r[5], "auto_post_internal_issue": bool(r[6]),
                    "is_active": bool(r[7]), "assigned_store_ids": [],
                }
                for r in cur.fetchall()
            ]
            cur.execute("SELECT StoreID, GroupID FROM dbo.StoreGroupMap")
            gmap = {g["group_id"]: g for g in groups}
            for sid, gid in cur.fetchall():
                if gid in gmap:
                    gmap[gid]["assigned_store_ids"].append(int(sid))
        return {"items": groups}

    def create_store_group(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        code = str(payload.get("group_code") or "").strip().upper()
        name = str(payload.get("group_name") or "").strip()
        if not code or not name:
            raise ValueError("يرجى إدخال كود واسم مجموعة المخازن.")
        auto_post = bool(payload.get("auto_post_internal_issue", False))

        if isinstance(self.store, DemoDataStore):
            if any(g["group_code"] == code for g in self.store._store_groups):
                raise ValueError(f"كود مجموعة المخازن ({code}) مستخدم مسبقاً.")
            nid = max((g["group_id"] for g in self.store._store_groups), default=0) + 1
            rec = {
                "group_id": nid, "group_code": code, "group_name": name,
                "inventory_account_id": payload.get("inventory_account_id"),
                "internal_issue_expense_account_id": payload.get("internal_issue_expense_account_id"),
                "variance_account_id": payload.get("variance_account_id"),
                "auto_post_internal_issue": auto_post, "is_active": True,
            }
            self.store._store_groups.append(rec)
            return rec

        assert isinstance(self.store, SqlServerDataStore)
        with self.store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO dbo.StoreGroups (GroupCode, GroupName, InventoryAccountID, InternalIssueExpenseAccountID, VarianceAccountID, AutoPostInternalIssue) "
                "OUTPUT INSERTED.GroupID VALUES (?, ?, ?, ?, ?, ?)",
                (code, name, payload.get("inventory_account_id"), payload.get("internal_issue_expense_account_id"), payload.get("variance_account_id"), 1 if auto_post else 0),
            )
            nid = int(cur.fetchone()[0])
            conn.commit()
        return {"group_id": nid, "group_code": code, "group_name": name, "auto_post_internal_issue": auto_post, "is_active": True}

    def assign_store_group(self, store_id: int, group_id: int) -> Dict[str, Any]:
        if isinstance(self.store, DemoDataStore):
            if not any(g["group_id"] == group_id for g in self.store._store_groups):
                raise ValueError("مجموعة المخازن المحددة غير موجودة.")
            self.store._store_group_map[int(store_id)] = int(group_id)
            return {"store_id": int(store_id), "group_id": int(group_id)}
        assert isinstance(self.store, SqlServerDataStore)
        with self.store._connect() as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM dbo.StoreGroupMap WHERE StoreID = ?", (int(store_id),))
            cur.execute("INSERT INTO dbo.StoreGroupMap (StoreID, GroupID) VALUES (?, ?)", (int(store_id), int(group_id)))
            conn.commit()
        return {"store_id": int(store_id), "group_id": int(group_id)}

    # ------------------------------------------------------------------
    # 4. ITEM ACCOUNTING GROUPS CRUD & CATEGORY MAPPING
    # ------------------------------------------------------------------
    def list_item_accounting_groups(self) -> Dict[str, Any]:
        if isinstance(self.store, DemoDataStore):
            items = []
            for g in self.store._item_acct_groups:
                d = dict(g)
                d["assigned_category_ids"] = [cid for cid, gid in self.store._cat_acct_map.items() if gid == g["group_id"]]
                items.append(d)
            return {"items": items}
        assert isinstance(self.store, SqlServerDataStore)
        with self.store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT GroupID, GroupCode, GroupName, InventoryAccountID, SalesRevenueAccountID, "
                "CogsAccountID, VarianceAccountID, IsActive FROM dbo.ItemAccountingGroups ORDER BY GroupCode"
            )
            groups = [
                {
                    "group_id": r[0], "group_code": r[1], "group_name": r[2],
                    "inventory_account_id": r[3], "sales_revenue_account_id": r[4],
                    "cogs_account_id": r[5], "variance_account_id": r[6],
                    "is_active": bool(r[7]), "assigned_category_ids": [],
                }
                for r in cur.fetchall()
            ]
            cur.execute("SELECT CategoryID, GroupID FROM dbo.CategoryAccountingMap")
            gmap = {g["group_id"]: g for g in groups}
            for cid, gid in cur.fetchall():
                if gid in gmap:
                    gmap[gid]["assigned_category_ids"].append(int(cid))
        return {"items": groups}

    def create_item_accounting_group(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        code = str(payload.get("group_code") or "").strip().upper()
        name = str(payload.get("group_name") or "").strip()
        if not code or not name:
            raise ValueError("يرجى إدخال كود واسم مجموعة الأصناف المحاسبية.")
        if isinstance(self.store, DemoDataStore):
            if any(g["group_code"] == code for g in self.store._item_acct_groups):
                raise ValueError(f"كود مجموعة الأصناف ({code}) مستخدم مسبقاً.")
            nid = max((g["group_id"] for g in self.store._item_acct_groups), default=0) + 1
            rec = {
                "group_id": nid, "group_code": code, "group_name": name,
                "inventory_account_id": payload.get("inventory_account_id"),
                "sales_revenue_account_id": payload.get("sales_revenue_account_id"),
                "cogs_account_id": payload.get("cogs_account_id"),
                "variance_account_id": payload.get("variance_account_id"),
                "is_active": True,
            }
            self.store._item_acct_groups.append(rec)
            return rec
        assert isinstance(self.store, SqlServerDataStore)
        with self.store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO dbo.ItemAccountingGroups (GroupCode, GroupName, InventoryAccountID, SalesRevenueAccountID, CogsAccountID, VarianceAccountID) "
                "OUTPUT INSERTED.GroupID VALUES (?, ?, ?, ?, ?, ?)",
                (code, name, payload.get("inventory_account_id"), payload.get("sales_revenue_account_id"), payload.get("cogs_account_id"), payload.get("variance_account_id")),
            )
            nid = int(cur.fetchone()[0])
            conn.commit()
        return {"group_id": nid, "group_code": code, "group_name": name, "is_active": True}

    def assign_category_accounting_group(self, category_id: int, group_id: int) -> Dict[str, Any]:
        if isinstance(self.store, DemoDataStore):
            if not any(g["group_id"] == group_id for g in self.store._item_acct_groups):
                raise ValueError("مجموعة الأصناف المحاسبية المحددة غير موجودة.")
            self.store._cat_acct_map[int(category_id)] = int(group_id)
            return {"category_id": int(category_id), "group_id": int(group_id)}
        assert isinstance(self.store, SqlServerDataStore)
        with self.store._connect() as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM dbo.CategoryAccountingMap WHERE CategoryID = ?", (int(category_id),))
            cur.execute("INSERT INTO dbo.CategoryAccountingMap (CategoryID, GroupID) VALUES (?, ?)", (int(category_id), int(group_id)))
            conn.commit()
        return {"category_id": int(category_id), "group_id": int(group_id)}

    # ------------------------------------------------------------------
    # 5. ACCOUNT GROUPS & RECURRING JOURNAL TEMPLATES
    # ------------------------------------------------------------------
    def list_account_groups(self) -> Dict[str, Any]:
        if isinstance(self.store, DemoDataStore):
            out = []
            for g in self.store._account_groups:
                d = dict(g)
                d["account_ids"] = sorted(self.store._account_group_map.get(g["account_group_id"], set()))
                out.append(d)
            return {"items": out}
        assert isinstance(self.store, SqlServerDataStore)
        with self.store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT AccountGroupID, GroupCode, GroupName, GroupType, Description, IsActive FROM dbo.AccountGroups ORDER BY GroupCode")
            groups = [
                {"account_group_id": r[0], "group_code": r[1], "group_name": r[2], "group_type": r[3], "description": r[4], "is_active": bool(r[5]), "account_ids": []}
                for r in cur.fetchall()
            ]
            cur.execute("SELECT AccountID, AccountGroupID FROM dbo.AccountGroupMap")
            gmap = {g["account_group_id"]: g for g in groups}
            for aid, gid in cur.fetchall():
                if gid in gmap:
                    gmap[gid]["account_ids"].append(int(aid))
        return {"items": groups}

    def create_account_group(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        code = str(payload.get("group_code") or "").strip().upper()
        name = str(payload.get("group_name") or "").strip()
        gtype = str(payload.get("group_type") or "REPORTING").strip().upper()
        desc = str(payload.get("description") or "").strip()
        if not code or not name:
            raise ValueError("يرجى إدخال كود واسم مجموعة الحسابات.")
        if gtype not in VALID_ACCOUNT_GROUP_TYPES:
            raise ValueError("نوع مجموعة الحسابات غير صالح.")

        if isinstance(self.store, DemoDataStore):
            if any(g["group_code"] == code for g in self.store._account_groups):
                raise ValueError(f"كود مجموعة الحسابات ({code}) مستخدم مسبقاً.")
            nid = max((g["account_group_id"] for g in self.store._account_groups), default=0) + 1
            rec = {"account_group_id": nid, "group_code": code, "group_name": name, "group_type": gtype, "description": desc, "is_active": True}
            self.store._account_groups.append(rec)
            return rec
        assert isinstance(self.store, SqlServerDataStore)
        with self.store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO dbo.AccountGroups (GroupCode, GroupName, GroupType, Description) OUTPUT INSERTED.AccountGroupID VALUES (?, ?, ?, ?)",
                (code, name, gtype, desc),
            )
            nid = int(cur.fetchone()[0])
            conn.commit()
        return {"account_group_id": nid, "group_code": code, "group_name": name, "group_type": gtype, "description": desc, "is_active": True}

    def assign_account_group(self, account_group_id: int, account_ids: List[int]) -> Dict[str, Any]:
        clean_ids = sorted({int(a) for a in (account_ids or [])})
        if isinstance(self.store, DemoDataStore):
            if not any(g["account_group_id"] == account_group_id for g in self.store._account_groups):
                raise ValueError("مجموعة الحسابات المحددة غير موجودة.")
            self.store._account_group_map[int(account_group_id)] = set(clean_ids)
            return {"account_group_id": int(account_group_id), "account_ids": clean_ids}
        assert isinstance(self.store, SqlServerDataStore)
        with self.store._connect() as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM dbo.AccountGroupMap WHERE AccountGroupID = ?", (int(account_group_id),))
            for aid in clean_ids:
                cur.execute("INSERT INTO dbo.AccountGroupMap (AccountID, AccountGroupID) VALUES (?, ?)", (aid, int(account_group_id)))
            conn.commit()
        return {"account_group_id": int(account_group_id), "account_ids": clean_ids}


    def update_supplier_group(self, group_id: int, payload: Dict[str, Any], actor_id: Optional[int] = None) -> Dict[str, Any]:
        gid = int(group_id)
        code = str(payload.get("group_code") or "").strip().upper()
        name = str(payload.get("group_name") or "").strip()
        if not code or not name:
            raise ValueError("يرجى إدخال كود واسم مجموعة الموردين.")
        terms = int(payload.get("payment_terms_days", 30))
        if terms < 0 or terms > 3650:
            raise ValueError("مهلة السداد يجب أن تكون بين 0 و 3650 يوماً.")
        is_active = bool(payload.get("is_active", True))

        if isinstance(self.store, DemoDataStore):
            target = next((g for g in self.store._supplier_groups if int(g["group_id"]) == gid), None)
            if not target:
                raise LookupError(f"مجموعة الموردين #{gid} غير موجودة.")
            if any(g["group_code"] == code and int(g["group_id"]) != gid for g in self.store._supplier_groups):
                raise ValueError(f"كود مجموعة الموردين ({code}) مستخدم مسبقاً.")
            target.update({
                "group_code": code, "group_name": name,
                "parent_payable_account_id": payload.get("parent_payable_account_id"),
                "default_currency_id": payload.get("default_currency_id"),
                "payment_terms_days": terms,
                "default_landed_cost_account_id": payload.get("default_landed_cost_account_id"),
                "is_active": is_active,
            })
            self.store.write_audit_log("SupplierGroups", gid, "EDIT", f"تعديل مجموعة موردين {code} — {name}", actor_id)
            return dict(target)

        assert isinstance(self.store, SqlServerDataStore)
        with self.store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT 1 FROM dbo.SupplierGroups WHERE GroupID = ?", (gid,))
            if not cur.fetchone():
                raise LookupError(f"مجموعة الموردين #{gid} غير موجودة.")
            cur.execute("SELECT 1 FROM dbo.SupplierGroups WHERE GroupCode = ? AND GroupID <> ?", (code, gid))
            if cur.fetchone():
                raise ValueError(f"كود مجموعة الموردين ({code}) مستخدم مسبقاً.")
            cur.execute(
                "UPDATE dbo.SupplierGroups SET GroupCode = ?, GroupName = ?, ParentPayableAccountID = ?, "
                "DefaultCurrencyID = ?, PaymentTermsDays = ?, DefaultLandedCostAccountID = ?, IsActive = ? "
                "WHERE GroupID = ?",
                (code, name, payload.get("parent_payable_account_id"), payload.get("default_currency_id"),
                 terms, payload.get("default_landed_cost_account_id"), 1 if is_active else 0, gid),
            )
            self.store.write_audit_log("SupplierGroups", gid, "EDIT", f"تعديل مجموعة موردين {code} — {name}", actor_id, conn=conn)
            conn.commit()
        return {
            "group_id": gid, "group_code": code, "group_name": name,
            "parent_payable_account_id": payload.get("parent_payable_account_id"),
            "default_currency_id": payload.get("default_currency_id"),
            "payment_terms_days": terms, "default_landed_cost_account_id": payload.get("default_landed_cost_account_id"),
            "is_active": is_active,
        }

    def update_customer_group(self, group_id: int, payload: Dict[str, Any], actor_id: Optional[int] = None) -> Dict[str, Any]:
        gid = int(group_id)
        code = str(payload.get("group_code") or "").strip().upper()
        name = str(payload.get("group_name") or "").strip()
        if not code or not name:
            raise ValueError("يرجى إدخال كود واسم مجموعة العملاء.")
        credit = float(payload.get("default_credit_limit", 0) or 0)
        disc = float(payload.get("default_discount_pct", 0) or 0)
        if credit < 0:
            raise ValueError("حد الائتمان لا يمكن أن يكون سالباً.")
        if disc < 0 or disc > 100:
            raise ValueError("نسبة الخصم الافتراضية يجب أن تكون بين 0% و 100%.")
        tier = str(payload.get("price_tier_code") or "STANDARD").strip().upper()
        is_active = bool(payload.get("is_active", True))

        if isinstance(self.store, DemoDataStore):
            target = next((g for g in self.store._customer_groups if int(g["group_id"]) == gid), None)
            if not target:
                raise LookupError(f"مجموعة العملاء #{gid} غير موجودة.")
            if any(g["group_code"] == code and int(g["group_id"]) != gid for g in self.store._customer_groups):
                raise ValueError(f"كود مجموعة العملاء ({code}) مستخدم مسبقاً.")
            target.update({
                "group_code": code, "group_name": name,
                "parent_receivable_account_id": payload.get("parent_receivable_account_id"),
                "default_credit_limit": credit, "default_discount_pct": disc,
                "price_tier_code": tier, "is_active": is_active,
            })
            self.store.write_audit_log("CustomerGroups", gid, "EDIT", f"تعديل مجموعة عملاء {code} — {name}", actor_id)
            return dict(target)

        assert isinstance(self.store, SqlServerDataStore)
        with self.store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT 1 FROM dbo.CustomerGroups WHERE GroupID = ?", (gid,))
            if not cur.fetchone():
                raise LookupError(f"مجموعة العملاء #{gid} غير موجودة.")
            cur.execute("SELECT 1 FROM dbo.CustomerGroups WHERE GroupCode = ? AND GroupID <> ?", (code, gid))
            if cur.fetchone():
                raise ValueError(f"كود مجموعة العملاء ({code}) مستخدم مسبقاً.")
            cur.execute(
                "UPDATE dbo.CustomerGroups SET GroupCode = ?, GroupName = ?, ParentReceivableAccountID = ?, "
                "DefaultCreditLimit = ?, DefaultDiscountPct = ?, PriceTierCode = ?, IsActive = ? "
                "WHERE GroupID = ?",
                (code, name, payload.get("parent_receivable_account_id"), credit, disc, tier, 1 if is_active else 0, gid),
            )
            self.store.write_audit_log("CustomerGroups", gid, "EDIT", f"تعديل مجموعة عملاء {code} — {name}", actor_id, conn=conn)
            conn.commit()
        return {
            "group_id": gid, "group_code": code, "group_name": name,
            "parent_receivable_account_id": payload.get("parent_receivable_account_id"),
            "default_credit_limit": credit, "default_discount_pct": disc,
            "price_tier_code": tier, "is_active": is_active,
        }

    def update_store_group(self, group_id: int, payload: Dict[str, Any], actor_id: Optional[int] = None) -> Dict[str, Any]:
        gid = int(group_id)
        code = str(payload.get("group_code") or "").strip().upper()
        name = str(payload.get("group_name") or "").strip()
        if not code or not name:
            raise ValueError("يرجى إدخال كود واسم مجموعة المخازن.")
        auto_post = bool(payload.get("auto_post_internal_issue", False))
        is_active = bool(payload.get("is_active", True))

        if isinstance(self.store, DemoDataStore):
            target = next((g for g in self.store._store_groups if int(g["group_id"]) == gid), None)
            if not target:
                raise LookupError(f"مجموعة المخازن #{gid} غير موجودة.")
            if any(g["group_code"] == code and int(g["group_id"]) != gid for g in self.store._store_groups):
                raise ValueError(f"كود مجموعة المخازن ({code}) مستخدم مسبقاً.")
            target.update({
                "group_code": code, "group_name": name,
                "inventory_account_id": payload.get("inventory_account_id"),
                "internal_issue_expense_account_id": payload.get("internal_issue_expense_account_id"),
                "variance_account_id": payload.get("variance_account_id"),
                "auto_post_internal_issue": auto_post, "is_active": is_active,
            })
            self.store.write_audit_log("StoreGroups", gid, "EDIT", f"تعديل مجموعة مخازن {code} — {name}", actor_id)
            return dict(target)

        assert isinstance(self.store, SqlServerDataStore)
        with self.store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT 1 FROM dbo.StoreGroups WHERE GroupID = ?", (gid,))
            if not cur.fetchone():
                raise LookupError(f"مجموعة المخازن #{gid} غير موجودة.")
            cur.execute("SELECT 1 FROM dbo.StoreGroups WHERE GroupCode = ? AND GroupID <> ?", (code, gid))
            if cur.fetchone():
                raise ValueError(f"كود مجموعة المخازن ({code}) مستخدم مسبقاً.")
            cur.execute(
                "UPDATE dbo.StoreGroups SET GroupCode = ?, GroupName = ?, InventoryAccountID = ?, "
                "InternalIssueExpenseAccountID = ?, VarianceAccountID = ?, AutoPostInternalIssue = ?, IsActive = ? "
                "WHERE GroupID = ?",
                (code, name, payload.get("inventory_account_id"), payload.get("internal_issue_expense_account_id"),
                 payload.get("variance_account_id"), 1 if auto_post else 0, 1 if is_active else 0, gid),
            )
            self.store.write_audit_log("StoreGroups", gid, "EDIT", f"تعديل مجموعة مخازن {code} — {name}", actor_id, conn=conn)
            conn.commit()
        return {
            "group_id": gid, "group_code": code, "group_name": name,
            "inventory_account_id": payload.get("inventory_account_id"),
            "internal_issue_expense_account_id": payload.get("internal_issue_expense_account_id"),
            "variance_account_id": payload.get("variance_account_id"),
            "auto_post_internal_issue": auto_post, "is_active": is_active,
        }

    def update_item_accounting_group(self, group_id: int, payload: Dict[str, Any], actor_id: Optional[int] = None) -> Dict[str, Any]:
        gid = int(group_id)
        code = str(payload.get("group_code") or "").strip().upper()
        name = str(payload.get("group_name") or "").strip()
        if not code or not name:
            raise ValueError("يرجى إدخال كود واسم مجموعة الأصناف المحاسبية.")
        is_active = bool(payload.get("is_active", True))

        if isinstance(self.store, DemoDataStore):
            target = next((g for g in self.store._item_acct_groups if int(g["group_id"]) == gid), None)
            if not target:
                raise LookupError(f"مجموعة الأصناف المحاسبية #{gid} غير موجودة.")
            if any(g["group_code"] == code and int(g["group_id"]) != gid for g in self.store._item_acct_groups):
                raise ValueError(f"كود مجموعة الأصناف ({code}) مستخدم مسبقاً.")
            target.update({
                "group_code": code, "group_name": name,
                "inventory_account_id": payload.get("inventory_account_id"),
                "sales_revenue_account_id": payload.get("sales_revenue_account_id"),
                "cogs_account_id": payload.get("cogs_account_id"),
                "variance_account_id": payload.get("variance_account_id"),
                "is_active": is_active,
            })
            self.store.write_audit_log("ItemAccountingGroups", gid, "EDIT", f"تعديل مجموعة أصناف {code} — {name}", actor_id)
            return dict(target)

        assert isinstance(self.store, SqlServerDataStore)
        with self.store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT 1 FROM dbo.ItemAccountingGroups WHERE GroupID = ?", (gid,))
            if not cur.fetchone():
                raise LookupError(f"مجموعة الأصناف المحاسبية #{gid} غير موجودة.")
            cur.execute("SELECT 1 FROM dbo.ItemAccountingGroups WHERE GroupCode = ? AND GroupID <> ?", (code, gid))
            if cur.fetchone():
                raise ValueError(f"كود مجموعة الأصناف ({code}) مستخدم مسبقاً.")
            cur.execute(
                "UPDATE dbo.ItemAccountingGroups SET GroupCode = ?, GroupName = ?, InventoryAccountID = ?, "
                "SalesRevenueAccountID = ?, CogsAccountID = ?, VarianceAccountID = ?, IsActive = ? "
                "WHERE GroupID = ?",
                (code, name, payload.get("inventory_account_id"), payload.get("sales_revenue_account_id"),
                 payload.get("cogs_account_id"), payload.get("variance_account_id"), 1 if is_active else 0, gid),
            )
            self.store.write_audit_log("ItemAccountingGroups", gid, "EDIT", f"تعديل مجموعة أصناف {code} — {name}", actor_id, conn=conn)
            conn.commit()
        return {
            "group_id": gid, "group_code": code, "group_name": name,
            "inventory_account_id": payload.get("inventory_account_id"),
            "sales_revenue_account_id": payload.get("sales_revenue_account_id"),
            "cogs_account_id": payload.get("cogs_account_id"),
            "variance_account_id": payload.get("variance_account_id"),
            "is_active": is_active,
        }

    def update_account_group(self, account_group_id: int, payload: Dict[str, Any], actor_id: Optional[int] = None) -> Dict[str, Any]:
        gid = int(account_group_id)
        code = str(payload.get("group_code") or "").strip().upper()
        name = str(payload.get("group_name") or "").strip()
        gtype = str(payload.get("group_type") or "REPORTING").strip().upper()
        desc = str(payload.get("description") or "").strip()
        if not code or not name:
            raise ValueError("يرجى إدخال كود واسم مجموعة الحسابات.")
        if gtype not in VALID_ACCOUNT_GROUP_TYPES:
            raise ValueError("نوع مجموعة الحسابات غير صالح.")
        is_active = bool(payload.get("is_active", True))

        if isinstance(self.store, DemoDataStore):
            target = next((g for g in self.store._account_groups if int(g["account_group_id"]) == gid), None)
            if not target:
                raise LookupError(f"مجموعة الحسابات #{gid} غير موجودة.")
            if any(g["group_code"] == code and int(g["account_group_id"]) != gid for g in self.store._account_groups):
                raise ValueError(f"كود مجموعة الحسابات ({code}) مستخدم مسبقاً.")
            target.update({
                "group_code": code, "group_name": name, "group_type": gtype,
                "description": desc, "is_active": is_active,
            })
            self.store.write_audit_log("AccountGroups", gid, "EDIT", f"تعديل مجموعة حسابات {code} — {name}", actor_id)
            return dict(target)

        assert isinstance(self.store, SqlServerDataStore)
        with self.store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT 1 FROM dbo.AccountGroups WHERE AccountGroupID = ?", (gid,))
            if not cur.fetchone():
                raise LookupError(f"مجموعة الحسابات #{gid} غير موجودة.")
            cur.execute("SELECT 1 FROM dbo.AccountGroups WHERE GroupCode = ? AND AccountGroupID <> ?", (code, gid))
            if cur.fetchone():
                raise ValueError(f"كود مجموعة الحسابات ({code}) مستخدم مسبقاً.")
            cur.execute(
                "UPDATE dbo.AccountGroups SET GroupCode = ?, GroupName = ?, GroupType = ?, Description = ?, IsActive = ? "
                "WHERE AccountGroupID = ?",
                (code, name, gtype, desc, 1 if is_active else 0, gid),
            )
            self.store.write_audit_log("AccountGroups", gid, "EDIT", f"تعديل مجموعة حسابات {code} — {name}", actor_id, conn=conn)
            conn.commit()
        return {
            "account_group_id": gid, "group_code": code, "group_name": name,
            "group_type": gtype, "description": desc, "is_active": is_active,
        }

    def list_recurring_templates(self) -> Dict[str, Any]:
        if isinstance(self.store, DemoDataStore):
            return {"items": [dict(t) for t in self.store._recurring_templates]}
        assert isinstance(self.store, SqlServerDataStore)
        with self.store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT TemplateID, TemplateCode, TemplateName, Description, Frequency, DefaultBranchID, IsActive FROM dbo.RecurringJournalTemplates ORDER BY TemplateCode")
            tmpls = [
                {"template_id": r[0], "template_code": r[1], "template_name": r[2], "description": r[3], "frequency": r[4], "default_branch_id": r[5], "is_active": bool(r[6]), "lines": []}
                for r in cur.fetchall()
            ]
            tmap = {t["template_id"]: t for t in tmpls}
            cur.execute("SELECT TemplateID, [LineNo], AccountID, CostCenterID, DebitAmount, CreditAmount, LineNotes FROM dbo.RecurringJournalLines ORDER BY TemplateID, LineNo")
            for tid, lno, aid, ccid, dr, cr, notes in cur.fetchall():
                if tid in tmap:
                    tmap[tid]["lines"].append({"line_no": lno, "account_id": aid, "cost_center_id": ccid, "debit_amount": float(dr or 0), "credit_amount": float(cr or 0), "line_notes": notes})
        return {"items": tmpls}

    def create_recurring_template(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        code = str(payload.get("template_code") or "").strip().upper()
        name = str(payload.get("template_name") or "").strip()
        freq = str(payload.get("frequency") or "MONTHLY").strip().upper()
        lines = payload.get("lines") or []
        if not code or not name:
            raise ValueError("يرجى إدخال كود واسم قالب القيد المتكرر.")
        if freq not in VALID_FREQUENCIES:
            raise ValueError("دورية التكرار غير صالحة.")
        if len(lines) < 2:
            raise ValueError("يجب أن يحتوي قالب القيد المتكرر على سطرين على الأقل (مدين ودائن).")
        tot_dr = sum(float(ln.get("debit_amount") or 0) for ln in lines)
        tot_cr = sum(float(ln.get("credit_amount") or 0) for ln in lines)
        if tot_dr <= 0 or abs(tot_dr - tot_cr) > 0.0001:
            raise ValueError(f"قالب القيد المتكرر غير متوازن (إجمالي المدين {tot_dr:.2f} ≠ إجمالي الدائن {tot_cr:.2f}).")

        if isinstance(self.store, DemoDataStore):
            if any(t["template_code"] == code for t in self.store._recurring_templates):
                raise ValueError(f"كود القالب ({code}) مستخدم مسبقاً.")
            nid = max((t["template_id"] for t in self.store._recurring_templates), default=0) + 1
            rec = {
                "template_id": nid, "template_code": code, "template_name": name,
                "description": str(payload.get("description") or "").strip(),
                "frequency": freq, "default_branch_id": payload.get("default_branch_id"),
                "is_active": True,
                "lines": [
                    {"line_no": i + 1, "account_id": int(ln["account_id"]), "cost_center_id": ln.get("cost_center_id"), "debit_amount": float(ln.get("debit_amount") or 0), "credit_amount": float(ln.get("credit_amount") or 0), "line_notes": str(ln.get("line_notes") or "").strip()}
                    for i, ln in enumerate(lines)
                ],
            }
            self.store._recurring_templates.append(rec)
            return rec

        assert isinstance(self.store, SqlServerDataStore)
        with self.store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO dbo.RecurringJournalTemplates (TemplateCode, TemplateName, Description, Frequency, DefaultBranchID) "
                "OUTPUT INSERTED.TemplateID VALUES (?, ?, ?, ?, ?)",
                (code, name, str(payload.get("description") or "").strip(), freq, payload.get("default_branch_id")),
            )
            nid = int(cur.fetchone()[0])
            for i, ln in enumerate(lines):
                cur.execute(
                    "INSERT INTO dbo.RecurringJournalLines (TemplateID, [LineNo], AccountID, CostCenterID, DebitAmount, CreditAmount, LineNotes) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (nid, i + 1, int(ln["account_id"]), ln.get("cost_center_id"), float(ln.get("debit_amount") or 0), float(ln.get("credit_amount") or 0), str(ln.get("line_notes") or "").strip()),
                )
            conn.commit()
        return {"template_id": nid, "template_code": code, "template_name": name, "frequency": freq, "is_active": True}

    # ------------------------------------------------------------------
    # 6. HIERARCHICAL 3-TIER POSTING RESOLVER (THE CPA ENGINE)
    # ------------------------------------------------------------------
    def resolve_supplier_control_account(
        self,
        supplier_account_id: Optional[int] = None,
        supplier_group_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        if supplier_account_id:
            info = self._find_account_info(supplier_account_id)
            return {**info, "source_tier": "RECORD"}
        if supplier_group_id:
            groups = self.list_supplier_groups().get("items", [])
            grp = next((g for g in groups if int(g["group_id"]) == int(supplier_group_id)), None)
            if grp and grp.get("parent_payable_account_id"):
                info = self._find_account_info(grp["parent_payable_account_id"])
                return {**info, "source_tier": "GROUP", "group_code": grp["group_code"]}
        fallback_id = self._find_account_id_by_code(DEFAULT_CODES["AP"])
        info = self._find_account_info(fallback_id)
        return {**info, "source_tier": "SYSTEM_DEFAULT"}

    def resolve_customer_control_account(
        self,
        customer_account_id: Optional[int] = None,
        customer_group_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        if customer_account_id:
            info = self._find_account_info(customer_account_id)
            return {**info, "source_tier": "RECORD"}
        if customer_group_id:
            groups = self.list_customer_groups().get("items", [])
            grp = next((g for g in groups if int(g["group_id"]) == int(customer_group_id)), None)
            if grp and grp.get("parent_receivable_account_id"):
                info = self._find_account_info(grp["parent_receivable_account_id"])
                return {**info, "source_tier": "GROUP", "group_code": grp["group_code"]}
        fallback_id = self._find_account_id_by_code(DEFAULT_CODES["AR"])
        info = self._find_account_info(fallback_id)
        return {**info, "source_tier": "SYSTEM_DEFAULT"}

    def resolve_inventory_and_cogs_accounts(
        self,
        category_id: Optional[int] = None,
        store_id: Optional[int] = None,
        explicit_inventory_id: Optional[int] = None,
        explicit_revenue_id: Optional[int] = None,
        explicit_cogs_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        item_grp = None
        store_grp = None

        if category_id is not None:
            for g in self.list_item_accounting_groups().get("items", []):
                if int(category_id) in (g.get("assigned_category_ids") or []):
                    item_grp = g
                    break

        if store_id is not None:
            for g in self.list_store_groups().get("items", []):
                if int(store_id) in (g.get("assigned_store_ids") or []):
                    store_grp = g
                    break

        def pick(explicit_id, item_key, store_key, default_code):
            if explicit_id:
                return {**self._find_account_info(explicit_id), "source_tier": "RECORD"}
            if item_grp and item_key and item_grp.get(item_key):
                return {**self._find_account_info(item_grp[item_key]), "source_tier": "ITEM_GROUP", "group_code": item_grp["group_code"]}
            if store_grp and store_key and store_grp.get(store_key):
                return {**self._find_account_info(store_grp[store_key]), "source_tier": "STORE_GROUP", "group_code": store_grp["group_code"]}
            return {**self._find_account_info(self._find_account_id_by_code(default_code)), "source_tier": "SYSTEM_DEFAULT"}

        return {
            "inventory": pick(explicit_inventory_id, "inventory_account_id", "inventory_account_id", DEFAULT_CODES["INVENTORY"]),
            "revenue": pick(explicit_revenue_id, "sales_revenue_account_id", None, DEFAULT_CODES["REVENUE"]),
            "cogs": pick(explicit_cogs_id, "cogs_account_id", None, DEFAULT_CODES["COGS"]),
            "internal_issue_expense": pick(None, None, "internal_issue_expense_account_id", DEFAULT_CODES["EXPENSE"]),
            "variance": pick(None, "variance_account_id", "variance_account_id", DEFAULT_CODES["COGS"]),
            "auto_post_internal_issue": bool(store_grp.get("auto_post_internal_issue")) if store_grp else False,
        }
