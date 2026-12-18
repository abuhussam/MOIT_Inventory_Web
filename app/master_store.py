"""Phase 2 Master Data & RBAC Admin Store (SQL Server + Demo Mode).

Matches C# repositories:
  - StoresRepository.cs
  - CategoriesRepository.cs
  - UnitsRepository.cs
  - ItemsRepository.cs
  - TransactionLookupsManagementControl.cs
  - UsersRepository.cs
"""
from __future__ import annotations

import datetime as dt
from contextlib import nullcontext
from typing import Any, Dict, List, Optional

from .db import DataStore, DemoDataStore, SqlServerDataStore
from .validators import validate_finite_number, validate_username
from .permissions import SCREEN_CATALOG
from .security import create_user_password_hash, validate_password_policy
from .amounts import conversion_factor_value, quant
from .posting_transaction import finish_sql_cursor, financial_operation, catalog_write

LOOKUP_TABLES = {
    "directors": ("TransactionDirectors", "DirectorId", "DirectorName", "TransactionDirectors"),
    "entities": ("DirectedEntities", "EntityId", "EntityName", "DirectedEntities"),
    "drivers": ("Drivers", "DriverId", "DriverName", "Drivers"),
    "sectors": ("Sectors", "SectorId", "SectorName", "Sectors"),
}


class MasterDataService:
    """Unified service dispatching to SQL Server or DemoDataStore seamlessly."""

    def __init__(self, store: DataStore):
        self.store = store
        self.is_demo = isinstance(store, DemoDataStore)
        if self.is_demo:
            self._init_demo_master_data()

    def _init_demo_master_data(self) -> None:
        s: DemoDataStore = self.store  # type: ignore
        if hasattr(s, "_master_ready"):
            return
        s._master_ready = True  # type: ignore
        s.stores = [  # type: ignore
            {"store_id": 1, "store_code": "MAIN-000001", "store_name": "المخزن الرئيسي المركزي", "parent_store_id": None, "is_active": True},
            {"store_id": 2, "store_code": "SUB-000002", "store_name": "الزيوت والمحروقات", "parent_store_id": 1, "is_active": True},
            {"store_id": 3, "store_code": "SUB-000003", "store_name": "القرطاسية واللوازم المكتبية", "parent_store_id": 1, "is_active": True},
            {"store_id": 4, "store_code": "SUB-000004", "store_name": "قطع الغيار والمركبات", "parent_store_id": 1, "is_active": True},
            {"store_id": 5, "store_code": "MAIN-000005", "store_name": "فرع مديرية المنصورة", "parent_store_id": None, "is_active": True},
            {"store_id": 6, "store_code": "SUB-000006", "store_name": "مخزن لوازم المنصورة", "parent_store_id": 5, "is_active": True},
        ]
        s.categories = [  # type: ignore
            {"category_id": 1, "category_code": "CAT-MAIN-000001", "category_name": "زيوت وشحوم", "parent_category_id": None, "is_active": True},
            {"category_id": 2, "category_code": "CAT-SUB-000002", "category_name": "زيوت محركات ديزل", "parent_category_id": 1, "is_active": True},
            {"category_id": 3, "category_code": "CAT-SUB-000003", "category_name": "زيوت محركات بترول", "parent_category_id": 1, "is_active": True},
            {"category_id": 4, "category_code": "CAT-MAIN-000004", "category_name": "قرطاسية ومطبوعات", "parent_category_id": None, "is_active": True},
            {"category_id": 5, "category_code": "CAT-MAIN-000005", "category_name": "أجهزة ومستلزمات تقنية", "parent_category_id": None, "is_active": True},
        ]
        s.units = [  # type: ignore
            {"unit_id": 1, "unit_name": "لتر", "is_active": True},
            {"unit_id": 2, "unit_name": "جالون (4 لتر)", "is_active": True},
            {"unit_id": 3, "unit_name": "كرتون", "is_active": True},
            {"unit_id": 4, "unit_name": "حبة", "is_active": True},
            {"unit_id": 5, "unit_name": "رزمة ورق", "is_active": True},
        ]
        s.items = [  # type: ignore
            {"item_id": 1, "item_code": "ITEM-000001", "item_name": "زيت محرك 15W-40 ديزل ممتاز", "category_id": 2, "unit_id": 1, "is_active": True},
            {"item_id": 2, "item_code": "ITEM-000002", "item_name": "زيت محرك 5W-30 بترول تخليقي", "category_id": 3, "unit_id": 1, "is_active": True},
            {"item_id": 3, "item_code": "ITEM-000003", "item_name": "ورق طباعة A4 (80 جرام)", "category_id": 4, "unit_id": 5, "is_active": True},
            {"item_id": 4, "item_code": "ITEM-000004", "item_name": "حبر طابعة ليزر 85A أصلي", "category_id": 5, "unit_id": 4, "is_active": True},
        ]
        s.item_units = [  # type: ignore
            {"item_unit_id": 1, "item_id": 1, "unit_id": 1, "conversion_factor": 1.0, "is_default": True, "is_active": True},
            {"item_unit_id": 2, "item_id": 1, "unit_id": 2, "conversion_factor": 4.0, "is_default": False, "is_active": True},
            {"item_unit_id": 3, "item_id": 3, "unit_id": 5, "conversion_factor": 1.0, "is_default": True, "is_active": True},
            {"item_unit_id": 4, "item_id": 3, "unit_id": 3, "conversion_factor": 5.0, "is_default": False, "is_active": True},
        ]
        s.lookups = {  # type: ignore
            "directors": [
                {"id": 1, "name": "مدير عام الشؤون الإدارية والمالية", "is_active": True},
                {"id": 2, "name": "مدير إدارة الحركة والنقل", "is_active": True},
            ],
            "entities": [
                {"id": 1, "name": "الإدارة العامة", "is_active": True},
                {"id": 2, "name": "الفرع الرئيسي", "is_active": True},
            ],
            "drivers": [
                {"id": 1, "name": "أحمد سالم باوزير", "is_active": True},
                {"id": 2, "name": "خالد علي مقبل", "is_active": True},
            ],
            "sectors": [
                {"id": 1, "name": "قطاع العمليات", "is_active": True},
                {"id": 2, "name": "قطاع حماية المستهلك والرقابة", "is_active": True},
            ],
        }
        s.vehicles = [  # type: ignore
            {
                "vehicle_id": 1,
                "unique_no": "VEH-01",
                "plate_no": "لوحة 14205",
                "vehicle_type": "تويوتا هايلوكس دبل",
                "model": "Hilux 4x4",
                "color": "أبيض",
                "manufacture_year": 2022,
                "is_active": True,
            },
            {
                "vehicle_id": 2,
                "unique_no": "VEH-02",
                "plate_no": "لوحة 18940",
                "vehicle_type": "تويوتا لاندكروزر",
                "model": "Land Cruiser GXR",
                "color": "فضي",
                "manufacture_year": 2021,
                "is_active": True,
            },
        ]

    # ---------------- STORES ----------------
    def _build_demo_path(self, rows: List[Dict[str, Any]], id_key: str, name_key: str, parent_key: str, item_id: int) -> str:
        by_id = {r[id_key]: r for r in rows}
        parts: List[str] = []
        cur = by_id.get(item_id)
        seen = set()
        while cur and cur[id_key] not in seen:
            seen.add(cur[id_key])
            parts.append(cur[name_key])
            cur = by_id.get(cur[parent_key]) if cur.get(parent_key) else None
        return " / ".join(reversed(parts))

    def list_stores(self, search: str = "", include_inactive: bool = True) -> List[Dict[str, Any]]:
        if self.is_demo:
            rows = self.store.stores  # type: ignore
            parent_ids = {r["parent_store_id"] for r in rows if r["parent_store_id"] and r["is_active"]}
            out = []
            q = search.strip().lower()
            for r in rows:
                if not include_inactive and not r["is_active"]:
                    continue
                path = self._build_demo_path(rows, "store_id", "store_name", "parent_store_id", r["store_id"])
                if q and q not in r["store_name"].lower() and q not in r["store_code"].lower() and q not in path.lower():
                    continue
                out.append({**r, "store_path": path, "is_leaf": r["store_id"] not in parent_ids})
            return sorted(out, key=lambda x: x["store_path"])

        sql_store: SqlServerDataStore = self.store  # type: ignore
        sql = """
        SELECT S.StoreId, S.StoreCode, S.StoreName, S.ParentStoreId, S.IsActive,
               ISNULL(P.StorePath, S.StoreName) AS StorePath,
               CASE WHEN EXISTS (SELECT 1 FROM dbo.Stores C WHERE C.ParentStoreId = S.StoreId AND C.IsActive = 1) THEN 0 ELSE 1 END AS IsLeaf
        FROM dbo.Stores S
        LEFT JOIN dbo.vw_StorePaths P ON P.StoreId = S.StoreId
        WHERE (? = 1 OR S.IsActive = 1)
          AND (? = N'' OR S.StoreName LIKE N'%' + ? + N'%' OR S.StoreCode LIKE N'%' + ? + N'%' OR ISNULL(P.StorePath, N'') LIKE N'%' + ? + N'%')
        ORDER BY ISNULL(P.StorePath, S.StoreName);
        """
        q = search.strip()
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(sql, (1 if include_inactive else 0, q, q, q, q))
            return [
                {
                    "store_id": int(r[0]), "store_code": str(r[1]), "store_name": str(r[2]),
                    "parent_store_id": int(r[3]) if r[3] is not None else None,
                    "is_active": bool(r[4]), "store_path": str(r[5]), "is_leaf": bool(r[6]),
                }
                for r in cur.fetchall()
            ]

    def preview_next_store_code(self, is_root: bool) -> str:
        prefix = "MAIN" if is_root else "SUB"
        if self.is_demo:
            max_id = max((r["store_id"] for r in self.store.stores), default=0)  # type: ignore
            return f"{prefix}-{max_id + 1:06d}"
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT ? + N'-' + RIGHT(N'000000' + CAST((ISNULL(MAX(StoreId), 0) + 1) AS NVARCHAR(20)), 6) FROM dbo.Stores;", (prefix,))
            return str(cur.fetchone()[0])

    @catalog_write
    def create_store(self, store_name: str, parent_store_id: Optional[int], actor_id: int) -> Dict[str, Any]:
        name = store_name.strip()
        if not name:
            raise ValueError("اسم المخزن مطلوب.")
        code = self.preview_next_store_code(parent_store_id is None)
        if self.is_demo:
            new_id = max((r["store_id"] for r in self.store.stores), default=0) + 1  # type: ignore
            rec = {"store_id": new_id, "store_code": code, "store_name": name, "parent_store_id": parent_store_id, "is_active": True}
            self.store.stores.append(rec)  # type: ignore
            self.store.write_audit_log("Stores", new_id, "ADD", f"إضافة مخزن: {name} ({code})", actor_id)
            return rec
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO dbo.Stores (StoreCode, StoreName, ParentStoreId, IsActive) OUTPUT INSERTED.StoreId VALUES (?, ?, ?, 1);",
                (code, name, parent_store_id),
            )
            new_id = int(cur.fetchone()[0])
            finish_sql_cursor(cur)
        self.store.write_audit_log("Stores", new_id, "ADD", f"إضافة مخزن: {name} ({code})", actor_id)
        return {"store_id": new_id, "store_code": code, "store_name": name, "parent_store_id": parent_store_id, "is_active": True}

    @catalog_write
    def update_store(self, store_id: int, store_name: str, parent_store_id: Optional[int], is_active: bool, actor_id: int) -> None:
        if parent_store_id == store_id:
            raise ValueError("لا يمكن جعل المخزن أباً لنفسه.")
        if parent_store_id is not None:
            all_stores = {s["store_id"]: s["parent_store_id"] for s in self.list_stores()}
            cur_p = parent_store_id
            seen = set()
            while cur_p is not None and cur_p not in seen:
                if cur_p == store_id:
                    raise ValueError("لا يمكن ربط المخزن بأحد مخازنه الفرعية (دورة شجرية غير مسموحة).")
                seen.add(cur_p)
                cur_p = all_stores.get(cur_p)
        name = store_name.strip()
        if not name:
            raise ValueError("اسم المخزن مطلوب.")
        if self.is_demo:
            for r in self.store.stores:  # type: ignore
                if r["store_id"] == store_id:
                    r["store_name"] = name
                    r["parent_store_id"] = parent_store_id
                    r["is_active"] = bool(is_active)
                    self.store.write_audit_log("Stores", store_id, "EDIT", f"تعديل مخزن: {name}", actor_id)
                    return
            raise KeyError("المخزن غير موجود.")
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("UPDATE dbo.Stores SET StoreName=?, ParentStoreId=?, IsActive=? WHERE StoreId=?;", (name, parent_store_id, 1 if is_active else 0, store_id))
            if cur.rowcount == 0:
                raise KeyError("المخزن غير موجود.")
            finish_sql_cursor(cur)
        self.store.write_audit_log("Stores", store_id, "EDIT", f"تعديل مخزن: {name}", actor_id)

    @catalog_write
    def delete_store(self, store_id: int, actor_id: int) -> None:
        if self.is_demo:
            if any(r["parent_store_id"] == store_id for r in self.store.stores):  # type: ignore
                raise ValueError("لا يمكن حذف مخزن يحتوي على مخازن فرعية.")
            before = len(self.store.stores)  # type: ignore
            self.store.stores = [r for r in self.store.stores if r["store_id"] != store_id]  # type: ignore
            if len(self.store.stores) == before:  # type: ignore
                raise KeyError("المخزن غير موجود.")
            self.store.write_audit_log("Stores", store_id, "DELETE", f"حذف مخزن رقم {store_id}", actor_id)
            return
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT COUNT(1) FROM dbo.Stores WHERE ParentStoreId = ?;", (store_id,))
            if int(cur.fetchone()[0]) > 0:
                raise ValueError("لا يمكن حذف مخزن يحتوي على مخازن فرعية.")
            cur.execute("SELECT COUNT(1) FROM dbo.Transactions WHERE FromStoreId = ? OR ToStoreId = ?;", (store_id, store_id))
            if int(cur.fetchone()[0]) > 0:
                raise ValueError("لا يمكن حذف مخزن مرتبط بحركات مخزنية — يمكنك تعطيله بدلاً من حذفه.")
            cur.execute("DELETE FROM dbo.Stores WHERE StoreId = ?;", (store_id,))
            finish_sql_cursor(cur)
        self.store.write_audit_log("Stores", store_id, "DELETE", f"حذف مخزن رقم {store_id}", actor_id)

    # ---------------- CATEGORIES ----------------
    def list_categories(self, search: str = "", include_inactive: bool = True, *, connection=None) -> List[Dict[str, Any]]:
        if self.is_demo:
            rows = self.store.categories  # type: ignore
            q = search.strip().lower()
            out = []
            for r in rows:
                if not include_inactive and not r["is_active"]:
                    continue
                path = self._build_demo_path(rows, "category_id", "category_name", "parent_category_id", r["category_id"])
                if q and q not in r["category_name"].lower() and q not in r["category_code"].lower() and q not in path.lower():
                    continue
                out.append({**r, "category_path": path})
            return sorted(out, key=lambda x: x["category_path"])

        sql_store: SqlServerDataStore = self.store  # type: ignore
        sql = """
        SELECT C.CategoryId, C.CategoryCode, C.CategoryName, C.ParentCategoryId, C.IsActive,
               ISNULL(P.CategoryPath, C.CategoryName) AS CategoryPath
        FROM dbo.ItemCategories C
        LEFT JOIN dbo.vw_ItemCategoryPaths P ON P.CategoryId = C.CategoryId
        WHERE (? = 1 OR C.IsActive = 1)
          AND (? = N'' OR C.CategoryName LIKE N'%' + ? + N'%' OR C.CategoryCode LIKE N'%' + ? + N'%' OR ISNULL(P.CategoryPath, N'') LIKE N'%' + ? + N'%')
        ORDER BY ISNULL(P.CategoryPath, C.CategoryName);
        """
        q = search.strip()
        with (nullcontext(connection) if connection is not None else sql_store._connect()) as conn:
            cur = conn.cursor()
            cur.execute(sql, (1 if include_inactive else 0, q, q, q, q))
            return [
                {
                    "category_id": int(r[0]), "category_code": str(r[1]), "category_name": str(r[2]),
                    "parent_category_id": int(r[3]) if r[3] is not None else None,
                    "is_active": bool(r[4]), "category_path": str(r[5]),
                }
                for r in cur.fetchall()
            ]

    def preview_next_category_code(self, is_root: bool) -> str:
        prefix = "CAT-MAIN" if is_root else "CAT-SUB"
        if self.is_demo:
            max_id = max((r["category_id"] for r in self.store.categories), default=0)  # type: ignore
            return f"{prefix}-{max_id + 1:06d}"
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT ? + N'-' + RIGHT(N'000000' + CAST((ISNULL(MAX(CategoryId), 0) + 1) AS NVARCHAR(20)), 6) FROM dbo.ItemCategories;", (prefix,))
            return str(cur.fetchone()[0])

    @catalog_write
    def create_category(self, category_name: str, parent_category_id: Optional[int], actor_id: int) -> Dict[str, Any]:
        name = category_name.strip()
        if not name:
            raise ValueError("اسم التصنيف مطلوب.")
        code = self.preview_next_category_code(parent_category_id is None)
        if self.is_demo:
            new_id = max((r["category_id"] for r in self.store.categories), default=0) + 1  # type: ignore
            rec = {"category_id": new_id, "category_code": code, "category_name": name, "parent_category_id": parent_category_id, "is_active": True}
            self.store.categories.append(rec)  # type: ignore
            self.store.write_audit_log("ItemCategories", new_id, "ADD", f"إضافة تصنيف: {name} ({code})", actor_id)
            return rec
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO dbo.ItemCategories (CategoryCode, CategoryName, ParentCategoryId, IsActive) OUTPUT INSERTED.CategoryId VALUES (?, ?, ?, 1);",
                (code, name, parent_category_id),
            )
            new_id = int(cur.fetchone()[0])
            finish_sql_cursor(cur)
        self.store.write_audit_log("ItemCategories", new_id, "ADD", f"إضافة تصنيف: {name} ({code})", actor_id)
        return {"category_id": new_id, "category_code": code, "category_name": name, "parent_category_id": parent_category_id, "is_active": True}

    @catalog_write
    def update_category(self, category_id: int, category_name: str, parent_category_id: Optional[int], is_active: bool, actor_id: int) -> None:
        if parent_category_id == category_id:
            raise ValueError("لا يمكن جعل التصنيف أباً لنفسه.")
        if parent_category_id is not None:
            all_cats = {c["category_id"]: c["parent_category_id"] for c in self.list_categories()}
            cur_p = parent_category_id
            seen = set()
            while cur_p is not None and cur_p not in seen:
                if cur_p == category_id:
                    raise ValueError("لا يمكن ربط التصنيف بأحد تصنيفاته الفرعية (دورة شجرية غير مسموحة).")
                seen.add(cur_p)
                cur_p = all_cats.get(cur_p)
        name = category_name.strip()
        if not name:
            raise ValueError("اسم التصنيف مطلوب.")
        if self.is_demo:
            for r in self.store.categories:  # type: ignore
                if r["category_id"] == category_id:
                    r["category_name"] = name
                    r["parent_category_id"] = parent_category_id
                    r["is_active"] = bool(is_active)
                    self.store.write_audit_log("ItemCategories", category_id, "EDIT", f"تعديل تصنيف: {name}", actor_id)
                    return
            raise KeyError("التصنيف غير موجود.")
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("UPDATE dbo.ItemCategories SET CategoryName=?, ParentCategoryId=?, IsActive=? WHERE CategoryId=?;", (name, parent_category_id, 1 if is_active else 0, category_id))
            if cur.rowcount == 0:
                raise KeyError("التصنيف غير موجود.")
            finish_sql_cursor(cur)
        self.store.write_audit_log("ItemCategories", category_id, "EDIT", f"تعديل تصنيف: {name}", actor_id)

    @catalog_write
    def delete_category(self, category_id: int, actor_id: int) -> None:
        if self.is_demo:
            if any(r["parent_category_id"] == category_id for r in self.store.categories):  # type: ignore
                raise ValueError("لا يمكن حذف تصنيف يحتوي على تصنيفات فرعية.")
            if any(i["category_id"] == category_id for i in self.store.items):  # type: ignore
                raise ValueError("لا يمكن حذف تصنيف مرتبط بأصناف.")
            self.store.categories = [r for r in self.store.categories if r["category_id"] != category_id]  # type: ignore
            self.store.write_audit_log("ItemCategories", category_id, "DELETE", f"حذف تصنيف رقم {category_id}", actor_id)
            return
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM dbo.ItemCategories WHERE CategoryId = ?;", (category_id,))
            finish_sql_cursor(cur)
        self.store.write_audit_log("ItemCategories", category_id, "DELETE", f"حذف تصنيف رقم {category_id}", actor_id)

    # ---------------- UNITS ----------------
    def list_units(self, search: str = "", include_inactive: bool = True, *, connection=None) -> List[Dict[str, Any]]:
        if self.is_demo:
            q = search.strip().lower()
            return [
                dict(u) for u in self.store.units  # type: ignore
                if (include_inactive or u["is_active"]) and (not q or q in u["unit_name"].lower())
            ]
        sql_store: SqlServerDataStore = self.store  # type: ignore
        q = search.strip()
        with (nullcontext(connection) if connection is not None else sql_store._connect()) as conn:
            cur = conn.cursor()
            cur.execute("SELECT UnitId, UnitName, IsActive FROM dbo.Units WHERE (? = 1 OR IsActive = 1) AND (? = N'' OR UnitName LIKE N'%' + ? + N'%') ORDER BY UnitName;", (1 if include_inactive else 0, q, q))
            return [{"unit_id": int(r[0]), "unit_name": str(r[1]), "is_active": bool(r[2])} for r in cur.fetchall()]

    @catalog_write
    def create_unit(self, unit_name: str, actor_id: int) -> Dict[str, Any]:
        name = unit_name.strip()
        if not name:
            raise ValueError("اسم الوحدة مطلوب.")
        if self.is_demo:
            if any(u["unit_name"].lower() == name.lower() for u in self.store.units):  # type: ignore
                raise ValueError("اسم الوحدة موجود مسبقاً.")
            new_id = max((u["unit_id"] for u in self.store.units), default=0) + 1  # type: ignore
            rec = {"unit_id": new_id, "unit_name": name, "is_active": True}
            self.store.units.append(rec)  # type: ignore
            self.store.write_audit_log("Units", new_id, "ADD", f"إضافة وحدة: {name}", actor_id)
            return rec
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("INSERT INTO dbo.Units (UnitName, IsActive) OUTPUT INSERTED.UnitId VALUES (?, 1);", (name,))
            new_id = int(cur.fetchone()[0])
            finish_sql_cursor(cur)
        self.store.write_audit_log("Units", new_id, "ADD", f"إضافة وحدة: {name}", actor_id)
        return {"unit_id": new_id, "unit_name": name, "is_active": True}

    @catalog_write
    def update_unit(self, unit_id: int, unit_name: str, is_active: bool, actor_id: int) -> None:
        name = unit_name.strip()
        if not name:
            raise ValueError("اسم الوحدة مطلوب.")
        if self.is_demo:
            for u in self.store.units:  # type: ignore
                if u["unit_id"] == unit_id:
                    u["unit_name"] = name
                    u["is_active"] = bool(is_active)
                    self.store.write_audit_log("Units", unit_id, "EDIT", f"تعديل وحدة: {name}", actor_id)
                    return
            raise KeyError("الوحدة غير موجودة.")
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("UPDATE dbo.Units SET UnitName=?, IsActive=? WHERE UnitId=?;", (name, 1 if is_active else 0, unit_id))
            if cur.rowcount == 0:
                raise KeyError("الوحدة غير موجود.")
            finish_sql_cursor(cur)
        self.store.write_audit_log("Units", unit_id, "EDIT", f"تعديل وحدة: {name}", actor_id)

    @catalog_write
    def delete_unit(self, unit_id: int, actor_id: int) -> None:
        if self.is_demo:
            if any(i["unit_id"] == unit_id for i in self.store.items):  # type: ignore
                raise ValueError("لا يمكن حذف وحدة مرتبطة بأصناف.")
            self.store.units = [u for u in self.store.units if u["unit_id"] != unit_id]  # type: ignore
            self.store.write_audit_log("Units", unit_id, "DELETE", f"حذف وحدة رقم {unit_id}", actor_id)
            return
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM dbo.Units WHERE UnitId = ?;", (unit_id,))
            finish_sql_cursor(cur)
        self.store.write_audit_log("Units", unit_id, "DELETE", f"حذف وحدة رقم {unit_id}", actor_id)

    # ---------------- ITEMS & ITEM UNITS ----------------
    def preview_next_item_code(self, *, connection=None) -> str:
        if self.is_demo:
            max_id = max((i["item_id"] for i in self.store.items), default=0)  # type: ignore
            return f"ITEM-{max_id + 1:06d}"
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with (nullcontext(connection) if connection is not None else sql_store._connect()) as conn:
            cur = conn.cursor()
            cur.execute("SELECT N'ITEM-' + RIGHT(N'000000' + CAST((ISNULL(MAX(ItemId), 0) + 1) AS NVARCHAR(20)), 6) FROM dbo.Items;")
            return str(cur.fetchone()[0])

    def list_items(self, search: str = "", category_id: Optional[int] = None, include_inactive: bool = True) -> List[Dict[str, Any]]:
        if self.is_demo:
            units_map = {u["unit_id"]: u["unit_name"] for u in self.store.units}  # type: ignore
            q = search.strip().lower()
            out = []
            paths = {}
            unit_counts = {}
            for unit in self.store.item_units:
                if unit["is_active"]:
                    iid = unit["item_id"]
                    unit_counts[iid] = unit_counts.get(iid, 0) + 1
            for it in self.store.items:  # type: ignore
                if not include_inactive and not it["is_active"]:
                    continue
                if category_id and it["category_id"] != category_id:
                    continue
                cid = it["category_id"]
                if cid not in paths:
                    paths[cid] = self._build_demo_path(self.store.categories, "category_id", "category_name", "parent_category_id", cid)
                cpath = paths[cid]
                if q and q not in it["item_name"].lower() and q not in it["item_code"].lower() and q not in cpath.lower():
                    continue
                extra_units = unit_counts.get(it["item_id"], 0)  # type: ignore
                out.append({**it, "category_path": cpath, "unit_name": units_map.get(it["unit_id"], ""), "units_count": extra_units})
            return out

        sql_store: SqlServerDataStore = self.store  # type: ignore
        sql = """
        SELECT I.ItemId, I.ItemCode, I.ItemName, I.CategoryId, I.UnitId, I.IsActive,
               ISNULL(CP.CategoryPath, C.CategoryName) AS CategoryPath,
               ISNULL(U.UnitName, N'') AS UnitName,
               (SELECT COUNT(1) FROM dbo.ItemUnits IU WHERE IU.ItemId = I.ItemId AND IU.IsActive = 1) AS UnitsCount
        FROM dbo.Items I
        LEFT JOIN dbo.ItemCategories C ON C.CategoryId = I.CategoryId
        LEFT JOIN dbo.vw_ItemCategoryPaths CP ON CP.CategoryId = I.CategoryId
        LEFT JOIN dbo.Units U ON U.UnitId = I.UnitId
        WHERE (? = 1 OR I.IsActive = 1)
          AND (? IS NULL OR I.CategoryId = ?)
          AND (? = N'' OR I.ItemName LIKE N'%' + ? + N'%' OR I.ItemCode LIKE N'%' + ? + N'%')
        ORDER BY I.ItemId DESC;
        """
        q = search.strip()
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(sql, (1 if include_inactive else 0, category_id, category_id, q, q, q))
            return [self._item_row(r) for r in cur.fetchall()]

    @staticmethod
    def _item_row(r):
        return {
            "item_id": int(r[0]), "item_code": str(r[1]), "item_name": str(r[2]),
            "category_id": int(r[3]), "unit_id": int(r[4]), "is_active": bool(r[5]),
            "category_path": str(r[6] or ""), "unit_name": str(r[7] or ""), "units_count": int(r[8] or 0),
        }

    def _check_item_links(self, unit_id, *, category_id=None, item_id=None):
        if self.is_demo:
            valid = any(r["unit_id"] == unit_id and r["is_active"] for r in self.store.units)
            if category_id is not None:
                valid &= any(r["category_id"] == category_id and r["is_active"] for r in self.store.categories)
            if item_id is not None:
                valid &= any(r["item_id"] == item_id and r["is_active"] for r in self.store.items)
        else:
            with self.store._connect() as conn:
                cur = conn.cursor()
                query = "SELECT 1 FROM dbo.Units WHERE UnitId=? AND IsActive=1"
                args = [unit_id]
                if category_id is not None:
                    query += " AND EXISTS(SELECT 1 FROM dbo.ItemCategories WHERE CategoryId=? AND IsActive=1)"
                    args.append(category_id)
                if item_id is not None:
                    query += " AND EXISTS(SELECT 1 FROM dbo.Items WHERE ItemId=? AND IsActive=1)"
                    args.append(item_id)
                cur.execute(query, tuple(args))
                valid = cur.fetchone() is not None
                finish_sql_cursor(cur)
        if not valid:
            raise ValueError("الصنف أو الوحدة أو التصنيف غير موجود أو غير نشط.")

    @catalog_write
    def create_item(self, item_name: str, category_id: int, unit_id: int, actor_id: int) -> Dict[str, Any]:
        name = item_name.strip()
        if not name:
            raise ValueError("اسم الصنف مطلوب.")
        self._check_item_links(unit_id, category_id=category_id)
        code = self.preview_next_item_code()
        if self.is_demo:
            new_id = max((i["item_id"] for i in self.store.items), default=0) + 1  # type: ignore
            rec = {"item_id": new_id, "item_code": code, "item_name": name, "category_id": category_id, "unit_id": unit_id, "is_active": True}
            self.store.items.append(rec)  # type: ignore
            iu_id = max((x["item_unit_id"] for x in self.store.item_units), default=0) + 1  # type: ignore
            self.store.item_units.append({"item_unit_id": iu_id, "item_id": new_id, "unit_id": unit_id, "conversion_factor": 1.0, "is_default": True, "is_active": True})  # type: ignore
            self.store.write_audit_log("Items", new_id, "ADD", f"إضافة صنف: {name} ({code})", actor_id)
            return rec
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO dbo.Items (ItemCode, ItemName, CategoryId, UnitId, IsActive) OUTPUT INSERTED.ItemId VALUES (?, ?, ?, ?, 1);",
                (code, name, category_id, unit_id),
            )
            new_id = int(cur.fetchone()[0])
            finish_sql_cursor(cur)
            cur = conn.cursor()
            cur.execute("INSERT INTO dbo.ItemUnits (ItemId, UnitId, ConversionFactor, IsDefault, IsActive) VALUES (?, ?, 1, 1, 1);", (new_id, unit_id))
            finish_sql_cursor(cur)
        self.store.write_audit_log("Items", new_id, "ADD", f"إضافة صنف: {name} ({code})", actor_id)
        return {"item_id": new_id, "item_code": code, "item_name": name, "category_id": category_id, "unit_id": unit_id, "is_active": True}

    @catalog_write
    def update_item(self, item_id: int, item_name: str, category_id: int, unit_id: int, is_active: bool, actor_id: int) -> None:
        name = item_name.strip()
        if not name:
            raise ValueError("اسم الصنف مطلوب.")
        # Preserve existing historical references on a rename/deactivation.
        # A reassignment must target valid master data, like creation.
        if self.is_demo:
            prior = next(((r["category_id"], r["unit_id"]) for r in self.store.items
                          if r["item_id"] == item_id), None)
        else:
            with self.store._connect() as conn:
                cur = conn.cursor()
                cur.execute("SELECT CategoryId,UnitId FROM dbo.Items WHERE ItemId=?", (item_id,))
                prior = cur.fetchone()
                finish_sql_cursor(cur)
        if prior is None:
            raise KeyError("الصنف غير موجود.")
        if prior[0] != category_id or prior[1] != unit_id:
            self._check_item_links(unit_id, category_id=category_id)
        if self.is_demo:
            for it in self.store.items:  # type: ignore
                if it["item_id"] == item_id:
                    it.update({"item_name": name, "category_id": category_id, "unit_id": unit_id, "is_active": bool(is_active)})
                    self.store.write_audit_log("Items", item_id, "EDIT", f"تعديل صنف: {name}", actor_id)
                    return
            raise KeyError("الصنف غير موجود.")
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("UPDATE dbo.Items SET ItemName=?, CategoryId=?, UnitId=?, IsActive=? WHERE ItemId=?;", (name, category_id, unit_id, 1 if is_active else 0, item_id))
            if cur.rowcount == 0:
                raise KeyError("الصنف غير موجود.")
            finish_sql_cursor(cur)
        self.store.write_audit_log("Items", item_id, "EDIT", f"تعديل صنف: {name}", actor_id)

    @catalog_write
    def delete_item(self, item_id: int, actor_id: int) -> None:
        if self.is_demo:
            it = next((i for i in self.store.items if i["item_id"] == item_id), None)  # type: ignore
            if not it:
                raise KeyError("الصنف غير موجود.")
            has_tx = any(
                ln.get("item_id") == item_id
                for t in self.store.transactions  # type: ignore
                for ln in (t.get("lines") or [])
            )
            if has_tx:
                raise ValueError("لا يمكن حذف هذا الصنف لأنه مستخدم في حركات مخزنية سابقة؛ يمكنك إيقافه فقط.")
            has_bal = any(k[1] == item_id and abs(float(v)) > 0 for k, v in self.store.stock_balances.items())  # type: ignore
            if has_bal:
                raise ValueError("لا يمكن حذف هذا الصنف لوجود رصيد مخزني مرتبط به.")
            self.store.items = [i for i in self.store.items if i["item_id"] != item_id]  # type: ignore
            self.store.item_units = [u for u in self.store.item_units if u["item_id"] != item_id]  # type: ignore
            self.store.write_audit_log("Items", item_id, "DELETE", f"حذف صنف غير مستخدم: {it['item_name']}", actor_id)
            return
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT COUNT(1) FROM dbo.TransactionLines WHERE ItemId = ?;", (item_id,))
            if int(cur.fetchone()[0]) > 0:
                raise ValueError("لا يمكن حذف هذا الصنف لأنه مستخدم في حركات مخزنية سابقة؛ يمكنك إيقافه فقط.")
            cur.execute("SELECT COUNT(1) FROM dbo.StockBalances WHERE ItemId = ? AND Quantity <> 0;", (item_id,))
            if int(cur.fetchone()[0]) > 0:
                raise ValueError("لا يمكن حذف هذا الصنف لوجود رصيد مخزني مرتبط به.")
            cur.execute("DELETE FROM dbo.ItemUnits WHERE ItemId = ?;", (item_id,))
            cur.execute("DELETE FROM dbo.StockBalances WHERE ItemId = ?;", (item_id,))
            cur.execute("DELETE FROM dbo.Items WHERE ItemId = ?;", (item_id,))
            if cur.rowcount == 0:
                raise KeyError("الصنف غير موجود.")
            finish_sql_cursor(cur)
        sql_store.write_audit_log("Items", item_id, "DELETE", f"حذف صنف غير مستخدم رقم {item_id}", actor_id)

    def list_item_units(self, item_id: int) -> List[Dict[str, Any]]:
        if self.is_demo:
            units_map = {u["unit_id"]: u["unit_name"] for u in self.store.units}  # type: ignore
            return [
                {**iu, "unit_name": units_map.get(iu["unit_id"], "")}
                for iu in self.store.item_units if iu["item_id"] == item_id  # type: ignore
            ]
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT IU.ItemUnitId, IU.ItemId, IU.UnitId, U.UnitName, IU.ConversionFactor, IU.IsDefault, IU.IsActive
                FROM dbo.ItemUnits IU
                INNER JOIN dbo.Units U ON U.UnitId = IU.UnitId
                WHERE IU.ItemId = ?
                ORDER BY IU.IsDefault DESC, IU.ConversionFactor ASC;
                """,
                (item_id,),
            )
            return [
                {
                    "item_unit_id": int(r[0]), "item_id": int(r[1]), "unit_id": int(r[2]),
                    "unit_name": str(r[3]), "conversion_factor": float(r[4]),
                    "is_default": bool(r[5]), "is_active": bool(r[6]),
                }
                for r in cur.fetchall()
            ]

    def list_item_units_bulk(self, item_ids: List[int]) -> Dict[int, List[Dict[str, Any]]]:
        """Bounded set reads, no cross-request cache or N+1 connections."""
        ids = sorted({int(i) for i in item_ids})
        result = {i: [] for i in ids}
        if not ids:
            return result
        if self.is_demo:
            names = {u["unit_id"]: u["unit_name"] for u in self.store.units}
            for row in self.store.item_units:
                iid = int(row["item_id"])
                if iid in result:
                    result[iid].append({**row, "unit_name": names.get(row["unit_id"], "")})
            return result
        with self.store._connect() as conn:
            cur = conn.cursor()
            try:
                for start in range(0, len(ids), 500):
                    chunk = ids[start:start + 500]
                    marks = ",".join("?" for _ in chunk)
                    cur.execute(f"""
                        SELECT IU.ItemUnitId,IU.ItemId,IU.UnitId,U.UnitName,IU.ConversionFactor,IU.IsDefault,IU.IsActive
                        FROM dbo.ItemUnits IU INNER JOIN dbo.Units U ON U.UnitId=IU.UnitId
                        WHERE IU.ItemId IN ({marks})
                        ORDER BY IU.ItemId,IU.IsDefault DESC,IU.ConversionFactor ASC
                    """, tuple(chunk))
                    for r in cur.fetchall():
                        result[int(r[1])].append({
                            "item_unit_id":int(r[0]), "item_id":int(r[1]), "unit_id":int(r[2]),
                            "unit_name":str(r[3]), "conversion_factor":float(r[4]),
                            "is_default":bool(r[5]), "is_active":bool(r[6]),
                        })
            finally:
                cur.close()
        return result

    @financial_operation
    def add_item_unit(self, item_id: int, unit_id: int, conversion_factor: float, is_default: bool, actor_id: int) -> Dict[str, Any]:
        self._check_item_links(unit_id, item_id=item_id)
        conversion_factor = conversion_factor_value(conversion_factor)
        if conversion_factor <= 0:
            raise ValueError("معامل التحويل يجب أن يكون أكبر من صفر.")
        if self.is_demo:
            if any(x["item_id"] == item_id and x["unit_id"] == unit_id for x in self.store.item_units):  # type: ignore
                raise ValueError("هذه الوحدة مضافة بالفعل لهذا الصنف.")
            if is_default:
                for x in self.store.item_units:  # type: ignore
                    if x["item_id"] == item_id:
                        x["is_default"] = False
            new_id = max((x["item_unit_id"] for x in self.store.item_units), default=0) + 1  # type: ignore
            rec = {"item_unit_id": new_id, "item_id": item_id, "unit_id": unit_id, "conversion_factor": float(conversion_factor), "is_default": bool(is_default), "is_active": True}
            self.store.item_units.append(rec)  # type: ignore
            self.store.write_audit_log("ItemUnits", new_id, "ADD", f"ربط وحدة {unit_id} بالصنف {item_id}", actor_id)
            return rec
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            if is_default:
                cur.execute("UPDATE dbo.ItemUnits SET IsDefault = 0 WHERE ItemId = ?;", (item_id,))
            cur.execute(
                "INSERT INTO dbo.ItemUnits (ItemId, UnitId, ConversionFactor, IsDefault, IsActive) OUTPUT INSERTED.ItemUnitId VALUES (?, ?, ?, ?, 1);",
                (item_id, unit_id, quant(conversion_factor, 6), 1 if is_default else 0),
            )
            new_id = int(cur.fetchone()[0])
            finish_sql_cursor(cur)
            conn.commit()
        self.store.write_audit_log("ItemUnits", new_id, "ADD", f"ربط وحدة {unit_id} بالصنف {item_id}", actor_id)
        return {"item_unit_id": new_id, "item_id": item_id, "unit_id": unit_id, "conversion_factor": float(conversion_factor), "is_default": bool(is_default), "is_active": True}

    @catalog_write
    def delete_item_unit(self, item_unit_id: int, actor_id: int) -> None:
        if self.is_demo:
            if not any(x["item_unit_id"] == item_unit_id for x in self.store.item_units):
                raise KeyError("وحدة الصنف غير موجودة.")
            self.store.item_units = [x for x in self.store.item_units if x["item_unit_id"] != item_unit_id]  # type: ignore
            self.store.write_audit_log("ItemUnits", item_unit_id, "DELETE", f"حذف وحدة صنف رقم {item_unit_id}", actor_id)
            return
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM dbo.ItemUnits WHERE ItemUnitId = ?;", (item_unit_id,))
            if cur.rowcount == 0:
                raise KeyError("وحدة الصنف غير موجودة.")
            finish_sql_cursor(cur)
        self.store.write_audit_log("ItemUnits", item_unit_id, "DELETE", f"حذف وحدة صنف رقم {item_unit_id}", actor_id)

    # ---------------- TRANSACTION LOOKUPS (4 Simple + Vehicles) ----------------
    def list_lookup(self, kind: str, search: str = "") -> List[Dict[str, Any]]:
        if kind not in LOOKUP_TABLES:
            raise ValueError("نوع التعريف غير مدعوم.")
        if self.is_demo:
            q = search.strip().lower()
            return [dict(x) for x in self.store.lookups[kind] if not q or q in x["name"].lower()]  # type: ignore
        tbl, id_col, name_col, _ = LOOKUP_TABLES[kind]
        sql_store: SqlServerDataStore = self.store  # type: ignore
        q = search.strip()
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(f"SELECT {id_col}, {name_col}, IsActive FROM dbo.{tbl} WHERE (? = N'' OR {name_col} LIKE N'%' + ? + N'%') ORDER BY {name_col};", (q, q))
            return [{"id": int(r[0]), "name": str(r[1]), "is_active": bool(r[2])} for r in cur.fetchall()]

    @catalog_write
    def create_lookup(self, kind: str, name: str, actor_id: int) -> Dict[str, Any]:
        if kind not in LOOKUP_TABLES:
            raise ValueError("نوع التعريف غير مدعوم.")
        clean = name.strip()
        if not clean:
            raise ValueError("الاسم مطلوب.")
        tbl, id_col, name_col, _ = LOOKUP_TABLES[kind]
        if self.is_demo:
            arr = self.store.lookups[kind]  # type: ignore
            new_id = max((x["id"] for x in arr), default=0) + 1
            rec = {"id": new_id, "name": clean, "is_active": True}
            arr.append(rec)
            self.store.write_audit_log(tbl, new_id, "ADD", f"إضافة {clean}", actor_id)
            return rec
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(f"INSERT INTO dbo.{tbl} ({name_col}, IsActive) OUTPUT INSERTED.{id_col} VALUES (?, 1);", (clean,))
            new_id = int(cur.fetchone()[0])
            finish_sql_cursor(cur)
        self.store.write_audit_log(tbl, new_id, "ADD", f"إضافة {clean}", actor_id)
        return {"id": new_id, "name": clean, "is_active": True}

    @catalog_write
    def update_lookup(self, kind: str, rec_id: int, name: str, is_active: bool, actor_id: int) -> None:
        if kind not in LOOKUP_TABLES:
            raise ValueError("نوع التعريف غير مدعوم.")
        clean = name.strip()
        if not clean:
            raise ValueError("الاسم مطلوب.")
        tbl, id_col, name_col, _ = LOOKUP_TABLES[kind]
        if self.is_demo:
            for x in self.store.lookups[kind]:  # type: ignore
                if x["id"] == rec_id:
                    x["name"] = clean
                    x["is_active"] = bool(is_active)
                    self.store.write_audit_log(tbl, rec_id, "EDIT", f"تعديل {clean}", actor_id)
                    return
            raise KeyError("السجل غير موجود.")
        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(f"UPDATE dbo.{tbl} SET {name_col}=?, IsActive=? WHERE {id_col}=?;", (clean, 1 if is_active else 0, rec_id))
            if cur.rowcount != 1:
                finish_sql_cursor(cur)
                raise KeyError("السجل غير موجود.")
            finish_sql_cursor(cur)
        self.store.write_audit_log(tbl, rec_id, "EDIT", f"تعديل {clean}", actor_id)


    def _sql_item_page(self, search, category_id, include_inactive, page, page_size, with_options):
        # Count and clamp in the same statement. Join labels and count units
        # only for the requested page. Preserve the existing ItemId ordering.
        q = search.strip()
        sql = """
        WITH Ranked AS (
            SELECT ItemId, ROW_NUMBER() OVER (ORDER BY ItemId DESC) AS rn,
                   COUNT(*) OVER () AS n
            FROM dbo.Items
            WHERE (? = 1 OR IsActive = 1) AND (? IS NULL OR CategoryId = ?)
              AND (? = N'' OR ItemName LIKE N'%' + ? + N'%' OR ItemCode LIKE N'%' + ? + N'%')
        ), PageRows AS (
            SELECT ItemId, n, rn, CASE WHEN ? > (n-1)/? THEN (n-1)/? ELSE ? END AS page_index
            FROM Ranked
        )
        SELECT I.ItemId, I.ItemCode, I.ItemName, I.CategoryId, I.UnitId, I.IsActive,
               ISNULL(P.CategoryPath, C.CategoryName), ISNULL(U.UnitName,N''),
               (SELECT COUNT(*) FROM dbo.ItemUnits IU WHERE IU.ItemId=I.ItemId AND IU.IsActive=1), R.n
        FROM PageRows R JOIN dbo.Items I ON I.ItemId=R.ItemId
        LEFT JOIN dbo.ItemCategories C ON C.CategoryId=I.CategoryId
        LEFT JOIN dbo.vw_ItemCategoryPaths P ON P.CategoryId=I.CategoryId
        LEFT JOIN dbo.Units U ON U.UnitId=I.UnitId
        WHERE (R.rn-1)/? = R.page_index ORDER BY R.rn;
        """
        index = min(page-1, 2147483647)
        params = (int(include_inactive), category_id, category_id, q, q, q,
                  index, page_size, page_size, index, page_size)
        # The default view has no filter and cannot require last-page clamping.
        # Read the newest keys directly, and reuse the option labels below.
        first = with_options and page == 1 and include_inactive and category_id is None and not q
        if first:
            sql = """
                SELECT TOP (?) I.ItemId,I.ItemCode,I.ItemName,I.CategoryId,I.UnitId,I.IsActive,
                       (SELECT COUNT(*) FROM dbo.ItemUnits X WHERE X.ItemId=I.ItemId AND X.IsActive=1),
                       (SELECT COUNT(*) FROM dbo.Items)
                FROM dbo.Items I ORDER BY I.ItemId DESC;
            """
            params = (page_size,)
        if with_options:
            sql += """
                SELECT N'ITEM-' + RIGHT(N'000000' + CAST((ISNULL(MAX(ItemId),0)+1) AS NVARCHAR(20)),6)
                FROM dbo.Items;
                SELECT C.CategoryId,C.CategoryCode,C.CategoryName,C.ParentCategoryId,C.IsActive,
                       ISNULL(P.CategoryPath,C.CategoryName)
                FROM dbo.ItemCategories C LEFT JOIN dbo.vw_ItemCategoryPaths P ON P.CategoryId=C.CategoryId
                ORDER BY ISNULL(P.CategoryPath,C.CategoryName);
                SELECT UnitId,UnitName,IsActive FROM dbo.Units ORDER BY UnitName;
            """
        with self.store._connect() as conn:
            cur = conn.cursor()
            try:
                cur.execute(sql, params)
                rows = cur.fetchall()
                options = {}
                if with_options:
                    def read_set():
                        while cur.nextset():
                            if cur.description:
                                return cur.fetchall()
                        raise RuntimeError("تعذر تحميل بيانات خيارات الأصناف.")
                    code, = read_set()
                    categories = [dict(category_id=int(r[0]), category_code=str(r[1]), category_name=str(r[2]),
                                       parent_category_id=int(r[3]) if r[3] is not None else None,
                                       is_active=bool(r[4]), category_path=str(r[5])) for r in read_set()]
                    units = [dict(unit_id=int(r[0]), unit_name=str(r[1]), is_active=bool(r[2]))
                             for r in read_set()]
                    options = dict(next_code=str(code[0]), categories=categories, units=units)
                while cur.nextset():
                    pass
            finally:
                cur.close()
        total = int(rows[0][-1]) if rows else 0
        pages = max(1, (total+page_size-1)//page_size)
        if first:
            paths = {r["category_id"]:r["category_path"] for r in categories}
            labels = {r["unit_id"]:r["unit_name"] for r in units}
            rows = [(*r[:6], paths.get(r[3], ""), labels.get(r[4], ""), r[6]) for r in rows]
        return dict(items=[self._item_row(r) for r in rows], total_count=total,
                    page=min(page,pages), page_size=page_size, total_pages=pages, **options)

    def list_items_paged(
        self,
        search: str = "",
        category_id: Optional[int] = None,
        include_inactive: bool = True,
        page: int = 1,
        page_size: int = 25,
        *, with_options: bool = False,
    ) -> Dict[str, Any]:
        import math
        page = max(1, int(page))
        page_size = max(1, min(500, int(page_size)))
        if not self.is_demo:
            return self._sql_item_page(search, category_id, include_inactive, page, page_size, with_options)
        all_rows = self.list_items(search=search, category_id=category_id, include_inactive=include_inactive)
        total = len(all_rows)
        total_pages = max(1, math.ceil(total / page_size))
        cur_p = min(page, total_pages)
        start = (cur_p - 1) * page_size
        return {
            "items": all_rows[start : start + page_size],
            "total_count": total,
            "page": cur_p,
            "page_size": page_size,
            "total_pages": total_pages,
        }

    def list_vehicles_paged(
        self,
        search: str = "",
        page: int = 1,
        page_size: int = 25,
    ) -> Dict[str, Any]:
        import math
        page = max(1, int(page))
        page_size = max(1, min(500, int(page_size)))
        all_rows = self.list_vehicles(search=search)
        total = len(all_rows)
        total_pages = max(1, math.ceil(total / page_size))
        cur_p = min(page, total_pages)
        start = (cur_p - 1) * page_size
        return {
            "items": all_rows[start : start + page_size],
            "total_count": total,
            "page": cur_p,
            "page_size": page_size,
            "total_pages": total_pages,
        }

    def list_vehicles(self, search: str = "") -> List[Dict[str, Any]]:
        if self.is_demo:
            q = search.strip().lower()
            oil_map: Dict[int, Dict[str, Any]] = {}
            for t in sorted(self.store.transactions, key=lambda x: (str(x.get("trans_date", "")), int(x.get("trans_id", 0)))):  # type: ignore
                if t.get("is_cancelled") or not t.get("is_oil_change") or not t.get("vehicle_id"):
                    continue
                oil_map[int(t["vehicle_id"])] = {
                    "last_meter": t.get("current_meter"),
                    "last_oil_change_date": str(t.get("trans_date") or "")[:10],
                }
            out = []
            for v in self.store.vehicles:  # type: ignore
                if q and not (
                    q in v["unique_no"].lower()
                    or q in (v.get("plate_no") or "").lower()
                    or q in (v.get("vehicle_type") or "").lower()
                    or q in (v.get("model") or "").lower()
                ):
                    continue
                rec = dict(v)
                om = oil_map.get(int(v["vehicle_id"]), {})
                rec["last_meter"] = om.get("last_meter")
                rec["last_oil_change_date"] = om.get("last_oil_change_date") or ""
                out.append(rec)
            return out
        sql_store: SqlServerDataStore = self.store  # type: ignore
        q = search.strip()
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT V.VehicleId, V.UniqueNo, ISNULL(V.VehicleType, N''), ISNULL(V.Model, N''), ISNULL(V.Color, N''),
                       V.ManufactureYear, V.IsActive, ISNULL(V.PlateNo, N''),
                       OA.LastMeter, ISNULL(OA.LastOilDate, N'')
                FROM dbo.Vehicles V
                OUTER APPLY (
                    SELECT TOP 1 T.CurrentMeter AS LastMeter, CONVERT(NVARCHAR(10), T.TransDate, 120) AS LastOilDate
                    FROM dbo.Transactions T
                    WHERE T.VehicleId = V.VehicleId AND ISNULL(T.IsCancelled, 0) = 0 AND ISNULL(T.IsOilChange, 0) = 1
                    ORDER BY T.TransDate DESC, T.TransId DESC
                ) OA
                WHERE (? = N'' OR V.UniqueNo LIKE N'%' + ? + N'%' OR ISNULL(V.PlateNo, N'') LIKE N'%' + ? + N'%' OR ISNULL(V.VehicleType, N'') LIKE N'%' + ? + N'%' OR ISNULL(V.Model, N'') LIKE N'%' + ? + N'%')
                ORDER BY V.UniqueNo;
                """,
                (q, q, q, q, q),
            )
            return [
                {
                    "vehicle_id": int(r[0]), "unique_no": str(r[1]), "plate_no": str(r[7] or ""),
                    "vehicle_type": str(r[2]), "model": str(r[3]), "color": str(r[4]),
                    "manufacture_year": int(r[5]) if r[5] is not None else None,
                    "is_active": bool(r[6]),
                    "last_meter": float(r[8]) if r[8] is not None else None,
                    "last_oil_change_date": str(r[9] or ""),
                }
                for r in cur.fetchall()
            ]

    @catalog_write
    def save_vehicle(self, data: Dict[str, Any], actor_id: int, vehicle_id: Optional[int] = None) -> Dict[str, Any]:
        unique_no = str(data.get("unique_no") or "").strip()
        if not unique_no:
            raise ValueError("الرقم المميز للمركبة مطلوب.")
        if self.is_demo:
            if any(v["unique_no"].lower() == unique_no.lower() and v["vehicle_id"] != vehicle_id for v in self.store.vehicles):  # type: ignore
                raise ValueError("الرقم المميز للمركبة مستخدم بالفعل لمركبة أخرى.")
            if vehicle_id:
                for v in self.store.vehicles:  # type: ignore
                    if v["vehicle_id"] == vehicle_id:
                        v.update({
                            "unique_no": unique_no,
                            "plate_no": str(data.get("plate_no") or "").strip(),
                            "vehicle_type": str(data.get("vehicle_type") or "").strip(),
                            "model": str(data.get("model") or "").strip(),
                            "color": str(data.get("color") or "").strip(),
                            "manufacture_year": data.get("manufacture_year"),
                            "is_active": bool(data.get("is_active", True)),
                        })
                        self.store.write_audit_log("Vehicles", vehicle_id, "EDIT", f"تعديل مركبة: {unique_no}", actor_id)
                        return dict(v)
                raise KeyError("المركبة غير موجودة.")
            if any(v["unique_no"].lower() == unique_no.lower() for v in self.store.vehicles):  # type: ignore
                raise ValueError("الرقم المميز مسجل لمركبة أخرى.")
            new_id = max((v["vehicle_id"] for v in self.store.vehicles), default=0) + 1  # type: ignore
            rec = {
                "vehicle_id": new_id,
                "unique_no": unique_no,
                "plate_no": str(data.get("plate_no") or "").strip(),
                "vehicle_type": str(data.get("vehicle_type") or "").strip(),
                "model": str(data.get("model") or "").strip(),
                "color": str(data.get("color") or "").strip(),
                "manufacture_year": data.get("manufacture_year"),
                "is_active": bool(data.get("is_active", True)),
            }
            self.store.vehicles.append(rec)  # type: ignore
            self.store.write_audit_log("Vehicles", new_id, "ADD", f"إضافة مركبة: {unique_no}", actor_id)
            return rec

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            if vehicle_id:
                cur.execute(
                    "UPDATE dbo.Vehicles SET UniqueNo=?, PlateNo=?, VehicleType=?, Model=?, Color=?, ManufactureYear=?, IsActive=? WHERE VehicleId=?;",
                    (unique_no, data.get("plate_no") or None, data.get("vehicle_type"), data.get("model"), data.get("color"), data.get("manufacture_year"), 1 if data.get("is_active", True) else 0, vehicle_id),
                )
                if cur.rowcount != 1:
                    finish_sql_cursor(cur)
                    raise KeyError("المركبة غير موجودة.")
                finish_sql_cursor(cur)
                self.store.write_audit_log("Vehicles", vehicle_id, "EDIT", f"تعديل مركبة: {unique_no}", actor_id)
                return {"vehicle_id": vehicle_id, "unique_no": unique_no}
            cur.execute(
                "INSERT INTO dbo.Vehicles (UniqueNo, PlateNo, VehicleType, Model, Color, ManufactureYear, IsActive) OUTPUT INSERTED.VehicleId VALUES (?, ?, ?, ?, ?, ?, ?);",
                (unique_no, data.get("plate_no") or None, data.get("vehicle_type"), data.get("model"), data.get("color"), data.get("manufacture_year"), int(bool(data.get("is_active", True)))),
            )
            new_id = int(cur.fetchone()[0])
            finish_sql_cursor(cur)
        self.store.write_audit_log("Vehicles", new_id, "ADD", f"إضافة مركبة: {unique_no}", actor_id)
        return {"vehicle_id": new_id, "unique_no": unique_no}

    # ---------------- USERS & 21-SCREEN PERMISSIONS ----------------
    def list_users(self, search: str = "") -> List[Dict[str, Any]]:
        if self.is_demo:
            q = search.strip().lower()
            out = []
            for u in self.store.users.values():  # type: ignore
                if q and q not in u["username"].lower() and q not in u["full_name"].lower():
                    continue
                perms = self.store.permissions.get(u["user_id"], {})  # type: ignore
                view_count = sum(1 for p in perms.values() if p.get("can_view"))
                out.append({
                    "user_id": u["user_id"], "username": u["username"],
                    "full_name": u["full_name"], "is_active": u["is_active"],
                    "screens_count": view_count,
                })
            return sorted(out, key=lambda x: x["user_id"])

        sql_store: SqlServerDataStore = self.store  # type: ignore
        q = search.strip()
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT U.UserId, U.Username, U.FullName, U.IsActive,
                       (SELECT COUNT(1) FROM dbo.UserPermissions P WHERE P.UserId = U.UserId AND P.CanView = 1) AS ScreensCount
                FROM dbo.Users U
                WHERE (? = N'' OR U.Username LIKE N'%' + ? + N'%' OR U.FullName LIKE N'%' + ? + N'%')
                ORDER BY U.UserId;
                """,
                (q, q, q),
            )
            return [
                {"user_id": int(r[0]), "username": str(r[1]), "full_name": str(r[2]), "is_active": bool(r[3]), "screens_count": int(r[4] or 0)}
                for r in cur.fetchall()
            ]

    @catalog_write
    def save_user(self, username: str, full_name: str, is_active: bool, password: Optional[str], actor_id: int, user_id: Optional[int] = None) -> Dict[str, Any]:
        username = validate_username(username)
        uname = username.strip()
        fname = full_name.strip()
        if not uname or not fname:
            raise ValueError("اسم المستخدم والاسم الكامل مطلوبان.")
        if user_id and int(user_id) == int(actor_id) and not is_active:
            raise ValueError("لا يمكن تعطيل حسابك النشط الحالي أثناء تسجيل الدخول.")
        p_hash: Optional[str] = None
        p_salt: Optional[str] = None
        if not user_id:
            if not password:
                raise ValueError("كلمة المرور مطلوبة عند إنشاء مستخدم جديد.")
            validate_password_policy(password, minimum=4 if self.is_demo else 12)
            p_hash, p_salt = create_user_password_hash(password)
        elif password:
            validate_password_policy(password, minimum=4 if self.is_demo else 12)
            p_hash, p_salt = create_user_password_hash(password)

        if self.is_demo:
            if user_id:
                if any(x["username"].casefold() == uname.casefold() and key != user_id
                       for key,x in self.store.users.items()):
                    raise ValueError("اسم المستخدم موجود مسبقاً.")
                u = self.store.users.get(user_id)  # type: ignore
                if not u:
                    raise KeyError("المستخدم غير موجود.")
                u["username"] = uname
                u["full_name"] = fname
                u["is_active"] = bool(is_active)
                if p_hash and p_salt:
                    u["password_hash"] = p_hash
                    u["password_salt"] = p_salt
                self.store.write_audit_log("Users", user_id, "EDIT", f"تعديل بيانات المستخدم: {uname}", actor_id)
                return {"user_id": user_id, "username": uname, "full_name": fname, "is_active": bool(is_active)}
            if any(x["username"].lower() == uname.lower() for x in self.store.users.values()):  # type: ignore
                raise ValueError("اسم المستخدم موجود مسبقاً.")
            new_id = max(self.store.users.keys(), default=0) + 1  # type: ignore
            self.store.users[new_id] = {  # type: ignore
                "user_id": new_id, "username": uname, "full_name": fname,
                "password_hash": p_hash, "password_salt": p_salt, "is_active": bool(is_active),
            }
            self.store.permissions[new_id] = {}  # type: ignore
            self.store.write_audit_log("Users", new_id, "ADD", f"إنشاء مستخدم جديد: {uname}", actor_id)
            return {"user_id": new_id, "username": uname, "full_name": fname, "is_active": bool(is_active)}

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            if user_id:
                if p_hash and p_salt:
                    cur.execute("UPDATE dbo.Users SET Username=?, FullName=?, IsActive=?, PasswordHash=?, PasswordSalt=? WHERE UserId=?;", (uname, fname, 1 if is_active else 0, p_hash, p_salt, user_id))
                else:
                    cur.execute("UPDATE dbo.Users SET Username=?, FullName=?, IsActive=? WHERE UserId=?;", (uname, fname, 1 if is_active else 0, user_id))
                if cur.rowcount!=1:
                    finish_sql_cursor(cur)
                    raise KeyError("المستخدم غير موجود.")
                finish_sql_cursor(cur)
                self.store.write_audit_log("Users", user_id, "EDIT", f"تعديل بيانات المستخدم: {uname}; password_changed={bool(p_hash)}", actor_id, conn=conn)
                conn.commit()
                return {"user_id": user_id, "username": uname, "full_name": fname, "is_active": bool(is_active)}
            cur.execute(
                "INSERT INTO dbo.Users (Username, PasswordHash, PasswordSalt, FullName, IsActive) OUTPUT INSERTED.UserId VALUES (?, ?, ?, ?, ?);",
                (uname, p_hash, p_salt, fname, 1 if is_active else 0),
            )
            new_id = int(cur.fetchone()[0])
            finish_sql_cursor(cur)
            self.store.write_audit_log("Users", new_id, "ADD", f"إنشاء مستخدم جديد: {uname}", actor_id, conn=conn)
            conn.commit()
        return {"user_id": new_id, "username": uname, "full_name": fname, "is_active": bool(is_active)}

    def get_user_permissions_matrix(self, user_id: int) -> List[Dict[str, Any]]:
        current = self.store.get_user_permissions(user_id)
        by_lower = {k.lower(): v for k, v in current.items()}
        matrix = []
        for s in SCREEN_CATALOG:
            p = by_lower.get(s.screen_name.lower(), {})
            matrix.append({
                "screen_name": s.screen_name,
                "title_ar": s.title_ar,
                "group_ar": s.group_ar,
                "phase": s.phase,
                "can_view": bool(p.get("can_view", False)),
                "can_add": bool(p.get("can_add", False)),
                "can_edit": bool(p.get("can_edit", False)),
                "can_delete": bool(p.get("can_delete", False)),
                "can_print": bool(p.get("can_print", False)),
            })
        return matrix

    @catalog_write
    def save_user_permissions_matrix(self, user_id: int, rows: List[Dict[str, Any]], actor_id: int) -> None:
        valid_names = {s.screen_name.lower(): s.screen_name for s in SCREEN_CATALOG}
        cleaned: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            sname = valid_names.get(str(r.get("screen_name", "")).lower())
            if not sname or sname in cleaned:
                raise ValueError("مصفوفة الصلاحيات تتضمن شاشة غير معروفة أو مكررة.")
            cleaned[sname] = {
                "screen_name": sname,
                "can_view": bool(r.get("can_view", False)),
                "can_add": bool(r.get("can_add", False)),
                "can_edit": bool(r.get("can_edit", False)),
                "can_delete": bool(r.get("can_delete", False)),
                "can_print": bool(r.get("can_print", False)),
            }

        old={name.casefold():p for name,p in self.store.get_user_permissions(user_id).items()}
        actions=("view","add","edit","delete","print")
        changes=[]
        for s in SCREEN_CATALOG:
            before=old.get(s.screen_name.casefold(),{})
            after=cleaned.get(s.screen_name,{})
            delta=[f"{a}:{int(bool(before.get('can_'+a)))}->{int(bool(after.get('can_'+a)))}"
                   for a in actions if bool(before.get("can_"+a))!=bool(after.get("can_"+a))]
            if delta:changes.append(f"{s.screen_name}; "+", ".join(delta))
        if self.is_demo:
            self.store.permissions[user_id] = cleaned  # type: ignore
            self.store.write_audit_log("UserPermissions", user_id, "EDIT", f"تحديث مصفوفة الصلاحيات للمستخدم رقم {user_id}", actor_id)
            for change in changes:
                self.store.write_audit_log("UserPermissions",user_id,"EDIT",change,actor_id)
            return

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM dbo.UserPermissions WHERE UserId = ?;", (user_id,))
            for sname, p in cleaned.items():
                if any([p["can_view"], p["can_add"], p["can_edit"], p["can_delete"], p["can_print"]]):
                    cur.execute(
                        "INSERT INTO dbo.UserPermissions (UserId, ScreenName, CanView, CanAdd, CanEdit, CanDelete, CanPrint) VALUES (?, ?, ?, ?, ?, ?, ?);",
                        (user_id, sname, int(p["can_view"]), int(p["can_add"]), int(p["can_edit"]), int(p["can_delete"]), int(p["can_print"])),
                    )
            finish_sql_cursor(cur)
            self.store.write_audit_log("UserPermissions", user_id, "EDIT", f"تحديث مصفوفة الصلاحيات للمستخدم رقم {user_id}", actor_id, conn=conn)
            for change in changes:
                self.store.write_audit_log("UserPermissions",user_id,"EDIT",change,actor_id,conn=conn)
            conn.commit()
