"""Data access layer supporting live SQL Server (pyodbc) and Demo/Test mode.

SQL queries match LocalInventorySystem C# repositories verbatim:
  - LoginForm.cs
  - PermissionService.cs
  - UsersRepository.cs
  - AuditLogger.cs (dbo.usp_AuditLog_Write)
  - DashboardRepository.cs
"""
from __future__ import annotations

import datetime as dt
from dataclasses import replace
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

from .config import AppSettings
from .permissions import SCREEN_CATALOG
from .security import create_user_password_hash


from .posting_transaction import CATALOG_FIELDS, FINANCIAL_FIELDS, active, finish_sql_cursor


class DataStore(ABC):
    @abstractmethod
    def health_check(self) -> Dict[str, Any]: ...

    @abstractmethod
    def get_active_user_by_username(self, username: str) -> Optional[Dict[str, Any]]: ...

    @abstractmethod
    def get_active_user_by_id(self, user_id: int) -> Optional[Dict[str, Any]]: ...

    @abstractmethod
    def update_user_password(self, user_id: int, password_hash: str, password_salt: str) -> bool: ...

    @abstractmethod
    def get_user_permissions(self, user_id: int) -> Dict[str, Dict[str, bool]]: ...

    @abstractmethod
    def write_audit_log(
        self,
        entity_name: str,
        entity_id: Optional[int],
        action_type: str,
        action_description: str,
        performed_by: Optional[int],
        conn: Any = None,
    ) -> None: ...

    @abstractmethod
    def get_dashboard_stats(self, year: Optional[int] = None, month: Optional[int] = None) -> Dict[str, Any]: ...

    @abstractmethod
    def get_recent_audit_logs(self, limit: int = 8) -> List[Dict[str, Any]]: ...


class _AutoCloseConn:
    """Wraps a pyodbc.Connection so `with conn:` ALWAYS closes and returns it to the ODBC pool."""
    __slots__ = ("_conn", "_closed")

    def __init__(self, conn: Any) -> None:
        self._conn = conn
        self._closed = False

    def cursor(self):
        return self._conn.cursor()

    def commit(self):
        return self._conn.commit()

    def rollback(self):
        return self._conn.rollback()

    def close(self):
        if not self._closed:
            self._closed = True
            try:
                self._conn.close()
            except Exception:
                pass

    @property
    def autocommit(self):
        return self._conn.autocommit

    @autocommit.setter
    def autocommit(self, value):
        self._conn.autocommit = value

    def __getattr__(self, name: str):
        return getattr(self._conn, name)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        try:
            if exc_type is not None:
                try:
                    self._conn.rollback()
                except Exception:
                    pass
        finally:
            self.close()
        return False


class SqlServerDataStore(DataStore):
    """Production SQL Server store using pyodbc against existing LocalInventorySystem DB."""

    def __init__(self, settings: AppSettings):
        self.settings = settings
        self.conn_str = settings.sql.build_connection_string()
        self._sess_cache: Dict[int, tuple] = {}
        self._perm_cache: Dict[int, tuple] = {}
        try:
            import pyodbc  # type: ignore
            pyodbc.pooling = True
        except Exception:
            pass

    def connect(self):
        return self._connect()

    def _connect(self):
        unit = active(self)
        if unit is not None:
            return unit
        try:
            import pyodbc  # type: ignore
        except ImportError as exc:
            raise RuntimeError("مكتبة pyodbc غير مثبتة على الخادم. نفّذ install_deps.bat أولاً.") from exc
        return _AutoCloseConn(pyodbc.connect(self.conn_str, autocommit=False))

    def _connect_maintenance(self):
        """Dedicated autocommit master connection; never reuse a posting transaction."""
        if active(self) is not None:
            raise RuntimeError("Database maintenance is not allowed within a posting transaction.")
        import pyodbc
        cfg = replace(self.settings.sql, database="master")
        return _AutoCloseConn(pyodbc.connect(cfg.build_connection_string(), autocommit=True))

    def health_check(self) -> Dict[str, Any]:
        try:
            with self._connect() as conn:
                cur = conn.cursor()
                cur.execute("SELECT DB_NAME(), @@VERSION")
                row = cur.fetchone()
                return {
                    "ok": True,
                    "mode": "sqlserver",
                    "database": str(row[0]) if row else self.settings.sql.database,
                    "server": self.settings.sql.server,
                    "state_ar": "متصل وجاهز",
                }
        except Exception as exc:
            return {
                "ok": False,
                "mode": "sqlserver",
                "database": self.settings.sql.database,
                "server": self.settings.sql.server,
                "state_ar": "خطأ اتصال بقاعدة البيانات",
                "error": str(exc),
            }

    def get_active_user_by_username(self, username: str) -> Optional[Dict[str, Any]]:
        sql = """
        SELECT TOP 1 UserId, Username, FullName, PasswordHash, PasswordSalt
        FROM dbo.Users
        WHERE Username = ? AND IsActive = 1;
        """
        with self._connect() as conn:
            cur = conn.cursor()
            cur.execute(sql, (username.strip(),))
            row = cur.fetchone()
            if not row:
                return None
            return {
                "user_id": int(row[0]),
                "username": str(row[1]),
                "full_name": str(row[2]),
                "password_hash": str(row[3] or ""),
                "password_salt": str(row[4] or ""),
            }

    def get_active_user_by_id(self, user_id: int) -> Optional[Dict[str, Any]]:
        sql = """
        SELECT TOP 1 UserId, Username, FullName, PasswordHash, PasswordSalt
        FROM dbo.Users
        WHERE UserId = ? AND IsActive = 1;
        """
        with self._connect() as conn:
            cur = conn.cursor()
            cur.execute(sql, (int(user_id),))
            row = cur.fetchone()
            finish_sql_cursor(cur)
            if not row:
                return None
            _res = {
                "user_id": int(row[0]),
                "username": str(row[1]),
                "full_name": str(row[2]),
                "password_hash": str(row[3] or ""),
                "password_salt": str(row[4] or ""),
            }
            return dict(_res)

    def invalidate_user_cache(self, user_id: Optional[int] = None) -> None:
        if user_id is None:
            self._sess_cache.clear()
            self._perm_cache.clear()
        else:
            self._sess_cache.pop(int(user_id), None)
            self._perm_cache.pop(int(user_id), None)

    def update_user_password(self, user_id: int, password_hash: str, password_salt: str) -> bool:
        sql = """
        UPDATE dbo.Users
        SET PasswordHash = ?, PasswordSalt = ?
        WHERE UserId = ?;
        """
        with self._connect() as conn:
            cur = conn.cursor()
            cur.execute(sql, (password_hash, password_salt, int(user_id)))
            affected = cur.rowcount
            conn.commit()
            self.invalidate_user_cache(user_id)
            return affected > 0

    @staticmethod
    def _permissions(rows):
        perms = {}
        for row in rows:
            name = str(row[0])
            perms[name] = {
                "screen_name": name, "can_view": bool(row[1]),
                "can_add": bool(row[2]), "can_edit": bool(row[3]),
                "can_delete": bool(row[4]), "can_print": bool(row[5]),
            }
        return perms

    def read_session_permissions(self, user_id: int, *, items_only: bool = False):
        """One live read per authenticated request. Never reuse a prior grant."""
        # Keep the filter in ON: active accounts without grants must still
        # authenticate and fail authorization. Recheck names in has_permission.
        screen = " AND P.ScreenName COLLATE Latin1_General_100_CI_AS = N'Items'" if items_only else ""
        sql = f"""
            SELECT U.UserId,U.Username,U.FullName,P.ScreenName,
                   P.CanView,P.CanAdd,P.CanEdit,P.CanDelete,P.CanPrint
            FROM dbo.Users U LEFT JOIN dbo.UserPermissions P ON U.UserId=P.UserId{screen}
            WHERE U.UserId=? AND U.IsActive=1;
        """
        with self._connect() as conn:
            cur = conn.cursor()
            cur.execute(sql, (int(user_id),))
            rows = cur.fetchall()
            finish_sql_cursor(cur)
        if not rows:
            return None, {}
        uid, username, name = rows[0][:3]
        user = {"user_id": int(uid), "username": str(username), "full_name": str(name)}
        return user, self._permissions(row[3:] for row in rows if row[3] is not None)

    def get_user_permissions(self, user_id: int) -> Dict[str, Dict[str, bool]]:
        sql = """
        SELECT ScreenName, CanView, CanAdd, CanEdit, CanDelete, CanPrint
        FROM dbo.UserPermissions
        WHERE UserId = ?;
        """
        with self._connect() as conn:
            cur = conn.cursor()
            cur.execute(sql, (int(user_id),))
            rows = cur.fetchall()
            finish_sql_cursor(cur)
        return self._permissions(rows)

    def write_audit_log(
        self,
        entity_name: str,
        entity_id: Optional[int],
        action_type: str,
        action_description: str,
        performed_by: Optional[int],
        conn: Any = None,
    ) -> None:
        owns_conn = conn is None
        try:
            if owns_conn:
                with self._connect() as active_conn:
                    cur = active_conn.cursor()
                    cur.execute(
                        "EXEC dbo.usp_AuditLog_Write @EntityName=?, @EntityId=?, @ActionType=?, @ActionDescription=?, @PerformedBy=?",
                        (entity_name, entity_id, action_type, action_description, performed_by),
                    )
                    finish_sql_cursor(cur)
                    active_conn.commit()
            else:
                cur = conn.cursor()
                cur.execute(
                    "EXEC dbo.usp_AuditLog_Write @EntityName=?, @EntityId=?, @ActionType=?, @ActionDescription=?, @PerformedBy=?",
                    (entity_name, entity_id, action_type, action_description, performed_by),
                )
                finish_sql_cursor(cur)
        except Exception:
            if not owns_conn or active(self) is not None:
                raise
            # Other operations retain best-effort logging.
            pass

    def get_dashboard_stats(self, year: Optional[int] = None, month: Optional[int] = None) -> Dict[str, Any]:
        today = dt.date.today()
        y = year or today.year
        m = month or today.month
        start = dt.date(y, m, 1)
        end = dt.date(y + 1, 1, 1) if m == 12 else dt.date(y, m + 1, 1)

        with self._connect() as conn:
            cur = conn.cursor()

            cur.execute("SELECT COUNT(1) FROM dbo.Items WHERE IsActive = 1;")
            active_items = int(cur.fetchone()[0] or 0)

            cur.execute(
                """
                SELECT COUNT(1)
                FROM dbo.Stores S
                WHERE S.IsActive = 1
                  AND NOT EXISTS (
                      SELECT 1 FROM dbo.Stores C
                      WHERE C.ParentStoreId = S.StoreId AND C.IsActive = 1
                  );
                """
            )
            leaf_stores = int(cur.fetchone()[0] or 0)

            cur.execute(
                """
                SELECT COUNT(1)
                FROM dbo.Transactions
                WHERE ISNULL(IsCancelled, 0) = 0 AND TransDate >= ? AND TransDate < ?;
                """,
                (start, end),
            )
            month_transactions = int(cur.fetchone()[0] or 0)

            cur.execute(
                """
                SELECT COUNT(1)
                FROM dbo.Transactions
                WHERE ISNULL(IsCancelled, 0) = 0 AND TransType = N'TRANSFER'
                  AND TransDate >= ? AND TransDate < ?;
                """,
                (start, end),
            )
            month_transfers = int(cur.fetchone()[0] or 0)

            cur.execute(
                """
                SELECT DAY(T.TransDate) AS DayNo, T.TransType, COUNT(1) AS CountTrans
                FROM dbo.Transactions T
                WHERE ISNULL(T.IsCancelled, 0) = 0 AND T.TransDate >= ? AND T.TransDate < ?
                GROUP BY DAY(T.TransDate), T.TransType
                ORDER BY DayNo, T.TransType;
                """,
                (start, end),
            )
            daily_movements = [
                {"day_no": int(r[0]), "trans_type": str(r[1]), "count": int(r[2])}
                for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT TOP 5
                    T.TransNo,
                    T.TransType,
                    CASE T.TransType
                        WHEN N'IN' THEN N'قبض'
                        WHEN N'OUT' THEN N'صرف'
                        WHEN N'TRANSFER' THEN N'تحويل'
                        ELSE T.TransType
                    END AS TransTypeAr,
                    CONVERT(NVARCHAR(10), T.TransDate, 120) AS TransDateStr,
                    ISNULL(FSP.StorePath, N'') AS FromStore,
                    ISNULL(TSP.StorePath, N'') AS ToStore,
                    ISNULL(T.OrderedBy, N'') AS OrderedBy,
                    ISNULL(U.FullName, N'') AS UserFullName
                FROM dbo.Transactions T
                LEFT JOIN dbo.vw_StorePaths FSP ON FSP.StoreId = T.FromStoreId
                LEFT JOIN dbo.vw_StorePaths TSP ON TSP.StoreId = T.ToStoreId
                LEFT JOIN dbo.Users U ON U.UserId = T.CreatedBy
                WHERE ISNULL(T.IsCancelled, 0) = 0
                ORDER BY T.TransDate DESC, T.TransId DESC;
                """
            )
            latest_transactions = [
                {
                    "trans_no": str(r[0]),
                    "trans_type": str(r[1]),
                    "trans_type_ar": str(r[2]),
                    "trans_date": str(r[3]),
                    "from_store": str(r[4]),
                    "to_store": str(r[5]),
                    "ordered_by": str(r[6]),
                    "user_name": str(r[7]),
                }
                for r in cur.fetchall()
            ]

        return {
            "period": {"year": y, "month": m, "start": start.isoformat(), "end": end.isoformat()},
            "kpis": {
                "active_items_count": active_items,
                "leaf_stores_count": leaf_stores,
                "month_transactions_count": month_transactions,
                "month_transfers_count": month_transfers,
            },
            "daily_movements": daily_movements,
            "latest_transactions": latest_transactions,
        }

    def get_recent_audit_logs(self, limit: int = 8) -> List[Dict[str, Any]]:
        sql = """
        SELECT TOP (?)
            A.AuditId, A.EntityName, A.ActionType, ISNULL(A.ActionDescription, N''),
            ISNULL(U.FullName, N'النظام'), CONVERT(NVARCHAR(19), A.PerformedAt, 120)
        FROM dbo.AuditLog A
        LEFT JOIN dbo.Users U ON U.UserId = A.PerformedBy
        ORDER BY A.AuditId DESC;
        """
        with self._connect() as conn:
            cur = conn.cursor()
            cur.execute(sql, (int(limit),))
            return [
                {
                    "audit_id": int(r[0]),
                    "entity_name": str(r[1]),
                    "action_type": str(r[2]),
                    "description": str(r[3]),
                    "performed_by": str(r[4]),
                    "performed_at": str(r[5]),
                }
                for r in cur.fetchall()
            ]


class DemoDataStore(DataStore):
    """Self-contained realistic store for instant Phase 1 UI preview & automated testing."""

    def __getattribute__(self, name):
        if name in FINANCIAL_FIELDS or name in CATALOG_FIELDS:
            shadow = active(self)
            if shadow is not None and name in shadow:
                return shadow[name]
        return super().__getattribute__(name)

    def __setattr__(self, name, value):
        if name in FINANCIAL_FIELDS or name in CATALOG_FIELDS:
            shadow = active(self)
            if shadow is not None:
                shadow[name] = value
                return
        super().__setattr__(name, value)

    def __init__(self) -> None:
        admin_hash, admin_salt = create_user_password_hash("Admin@2026", modern=False)
        clerk_hash, clerk_salt = create_user_password_hash("Clerk@2026", modern=False)

        self.users: Dict[int, Dict[str, Any]] = {
            1: {
                "user_id": 1,
                "username": "admin",
                "full_name": "مدير النظام العام",
                "password_hash": admin_hash,
                "password_salt": admin_salt,
                "is_active": True,
            },
            2: {
                "user_id": 2,
                "username": "store_clerk",
                "full_name": "أمين المخزن الرئيسي",
                "password_hash": clerk_hash,
                "password_salt": clerk_salt,
                "is_active": True,
            },
            3: {
                "user_id": 3,
                "username": "legacy_user",
                "full_name": "مستخدم ترحيل قديم",
                "password_hash": "legacy123",
                "password_salt": "",  # Tests automatic PBKDF2-HMAC-SHA1 upgrade on login
                "is_active": True,
            },
        }

        all_full = {
            s.screen_name: {
                "screen_name": s.screen_name,
                "can_view": True,
                "can_add": True,
                "can_edit": True,
                "can_delete": True,
                "can_print": True,
            }
            for s in SCREEN_CATALOG
        }
        clerk_limited = {
            "Dashboard": {"screen_name": "Dashboard", "can_view": True, "can_add": False, "can_edit": False, "can_delete": False, "can_print": True},
            "Transactions": {"screen_name": "Transactions", "can_view": True, "can_add": True, "can_edit": False, "can_delete": False, "can_print": True},
            "Items": {"screen_name": "Items", "can_view": True, "can_add": False, "can_edit": False, "can_delete": False, "can_print": False},
            "Reports": {"screen_name": "Reports", "can_view": True, "can_add": False, "can_edit": False, "can_delete": False, "can_print": True},
        }
        self.permissions: Dict[int, Dict[str, Dict[str, bool]]] = {
            1: all_full,
            2: clerk_limited,
            3: clerk_limited,
        }
        self.audit_logs: List[Dict[str, Any]] = [
            {
                "audit_id": 1,
                "entity_name": "System",
                "action_type": "BOOT",
                "description": "تهيئة وضع المعاينة المحلية للمرحلة الأولى",
                "performed_by": "النظام",
                "performed_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
        ]

    def health_check(self) -> Dict[str, Any]:
        return {
            "ok": True,
            "mode": "demo",
            "database": "DemoMemoryStore (LocalInventoryDB Contract)",
            "server": "LOCALHOST-DEMO",
            "state_ar": "وضع المعاينة التجريبي جاهز",
        }

    def get_active_user_by_username(self, username: str) -> Optional[Dict[str, Any]]:
        target = username.strip().lower()
        for u in self.users.values():
            if u["is_active"] and u["username"].lower() == target:
                return dict(u)
        return None

    def get_active_user_by_id(self, user_id: int) -> Optional[Dict[str, Any]]:
        u = self.users.get(int(user_id))
        return dict(u) if (u and u["is_active"]) else None

    def update_user_password(self, user_id: int, password_hash: str, password_salt: str) -> bool:
        u = self.users.get(int(user_id))
        if not u:
            return False
        u["password_hash"] = password_hash
        u["password_salt"] = password_salt
        return True

    def get_user_permissions(self, user_id: int) -> Dict[str, Dict[str, bool]]:
        return dict(self.permissions.get(int(user_id), {}))

    def write_audit_log(
        self,
        entity_name: str,
        entity_id: Optional[int],
        action_type: str,
        action_description: str,
        performed_by: Optional[int],
        conn: Any = None,
    ) -> None:
        unit = active(self)
        entry = (entity_name, entity_id, action_type, action_description, performed_by)
        if unit is not None:
            unit["audit_pending"].append(entry)
        else:
            self._append_audit(*entry)

    def _append_audit(self, entity_name, entity_id, action_type, action_description, performed_by):
        user_name = "النظام"
        if performed_by and performed_by in self.users:
            user_name = self.users[performed_by]["full_name"]
        self.audit_logs.append(
            {
                "audit_id": len(self.audit_logs) + 1,
                "entity_name": entity_name,
                "entity_id": entity_id,
                "action_type": action_type,
                "description": action_description,
                "performed_by": user_name,
                "performed_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
        )

    def get_dashboard_stats(self, year: Optional[int] = None, month: Optional[int] = None) -> Dict[str, Any]:
        today = dt.date.today()
        y = year or today.year
        m = month or today.month
        start = dt.date(y, m, 1)
        end = dt.date(y + 1, 1, 1) if m == 12 else dt.date(y, m + 1, 1)

        daily = [
            {"day_no": 2, "trans_type": "IN", "count": 4},
            {"day_no": 2, "trans_type": "OUT", "count": 6},
            {"day_no": 5, "trans_type": "IN", "count": 7},
            {"day_no": 5, "trans_type": "OUT", "count": 5},
            {"day_no": 5, "trans_type": "TRANSFER", "count": 2},
            {"day_no": 9, "trans_type": "OUT", "count": 9},
            {"day_no": 9, "trans_type": "TRANSFER", "count": 3},
            {"day_no": 14, "trans_type": "IN", "count": 8},
            {"day_no": 14, "trans_type": "OUT", "count": 6},
            {"day_no": 18, "trans_type": "IN", "count": 5},
            {"day_no": 18, "trans_type": "OUT", "count": 11},
            {"day_no": 18, "trans_type": "TRANSFER", "count": 4},
            {"day_no": 24, "trans_type": "IN", "count": 6},
            {"day_no": 24, "trans_type": "OUT", "count": 8},
            {"day_no": 24, "trans_type": "TRANSFER", "count": 3},
        ]
        latest = [
            {
                "trans_no": "OUT-2026-0418",
                "trans_type": "OUT",
                "trans_type_ar": "صرف",
                "trans_date": today.isoformat(),
                "from_store": "المخزن الرئيسي / الزيوت والمحروقات",
                "to_store": "",
                "ordered_by": "إدارة الحركة والنقل",
                "user_name": "أمين المخزن الرئيسي",
            },
            {
                "trans_no": "TRF-2026-0092",
                "trans_type": "TRANSFER",
                "trans_type_ar": "تحويل",
                "trans_date": today.isoformat(),
                "from_store": "المخزن الرئيسي / القرطاسية",
                "to_store": "فرع المنصورة / مخزن اللوازم",
                "ordered_by": "الإدارة العامة للشؤون الإدارية",
                "user_name": "مدير النظام العام",
            },
            {
                "trans_no": "IN-2026-0215",
                "trans_type": "IN",
                "trans_type_ar": "قبض",
                "trans_date": (today - dt.timedelta(days=1)).isoformat(),
                "from_store": "",
                "to_store": "المخزن الرئيسي / قطع الغيار",
                "ordered_by": "لجنة المشتريات المركزية",
                "user_name": "أمين المخزن الرئيسي",
            },
            {
                "trans_no": "OUT-2026-0417",
                "trans_type": "OUT",
                "trans_type_ar": "صرف",
                "trans_date": (today - dt.timedelta(days=1)).isoformat(),
                "from_store": "المخزن الرئيسي / الأجهزة التقنية",
                "to_store": "",
                "ordered_by": "إدارة تقنية المعلومات",
                "user_name": "مدير النظام العام",
            },
            {
                "trans_no": "IN-2026-0214",
                "trans_type": "IN",
                "trans_type_ar": "قبض",
                "trans_date": (today - dt.timedelta(days=2)).isoformat(),
                "from_store": "",
                "to_store": "المخزن الرئيسي / الزيوت والمحروقات",
                "ordered_by": "توريد محلي معتمد",
                "user_name": "أمين المخزن الرئيسي",
            },
        ]
        return {
            "period": {"year": y, "month": m, "start": start.isoformat(), "end": end.isoformat()},
            "kpis": {
                "active_items_count": 486,
                "leaf_stores_count": 14,
                "month_transactions_count": 87,
                "month_transfers_count": 12,
            },
            "daily_movements": daily,
            "latest_transactions": latest,
        }

    def get_recent_audit_logs(self, limit: int = 8) -> List[Dict[str, Any]]:
        return list(reversed(self.audit_logs[-int(limit):]))
