"""One transaction for all reads and writes belonging to a financial document."""
from contextvars import ContextVar
from contextlib import contextmanager
from copy import deepcopy
from functools import wraps
import hashlib
import json
from threading import RLock
from uuid import UUID

_current = ContextVar("posting_transaction", default=None)
_demo_lock = RLock()
FINANCIAL_FIELDS = frozenset("""
currencies audit_logs transactions stock_balances journal_headers journal_lines purchase_invoices purchase_invoice_lines
purchase_landed_costs sales_invoices sales_invoice_lines item_costs treasury_vouchers cheques
invoice_settlement_allocations fiscal_periods fiscal_years fx_reval_runs fiscal_closing_runs
posting_requests annual_sessions annual_inventory_sessions
sales_returns sales_return_lines purchase_returns purchase_return_lines
fixed_assets fixed_asset_depr_runs approval_requests system_policies system_policy_state
""".split())


class BorrowedConnection:
    """Only the outer document may commit, roll back or close the connection."""
    def __init__(self, connection):
        self.connection = connection
        self.failed = False

    def cursor(self):
        return self.connection.cursor()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def commit(self):
        pass

    def rollback(self):
        self.failed = True

    def close(self):
        pass


def active(store):
    state = _current.get()
    return state[1] if state and state[0] is store else None


@contextmanager
def transaction(store):
    nested = active(store)
    if nested is not None:
        yield nested
        return
    from .db import DemoDataStore
    if isinstance(store, DemoDataStore):
        with _demo_lock:
            data = vars(store)
            shadow = {name: deepcopy(data[name]) for name in FINANCIAL_FIELDS if name in data}
            shadow.setdefault("posting_requests", {})
            shadow["audit_pending"] = []
            marker = _current.set((store, shadow))
            try:
                yield shadow
                logs = shadow.pop("audit_pending")
                for entry in logs:
                    store._append_audit(*entry)
                # Demo also exposes invoice records to existing in-process callers.
                for field in ("sales_invoices", "purchase_invoices"):
                    existing = {row["invoice_id"]:row for row in data.get(field, [])}
                    for index, row in enumerate(shadow.get(field, [])):
                        old = existing.get(row["invoice_id"])
                        if old is not None:
                            old.update(row)
                            shadow[field][index] = old
                data.update(shadow)
            finally:
                _current.reset(marker)
        return
    connection = store._connect()
    borrowed = BorrowedConnection(connection)
    marker = _current.set((store, borrowed))
    try:
        cur = connection.cursor()
        cur.execute("""SET XACT_ABORT ON;
            SET TRANSACTION ISOLATION LEVEL SERIALIZABLE;
            IF @@TRANCOUNT = 0 BEGIN TRANSACTION;
            DECLARE @result int;
            EXEC @result = sys.sp_getapplock @Resource=N'InventoryFinancialPosting',
                @LockMode='Exclusive', @LockOwner='Transaction', @LockTimeout=15000;
            IF @result < 0 THROW 51017, N'تعذر حجز دور الترحيل. أعد المحاولة.', 1;""")
        yield borrowed
        if borrowed.failed:
            raise ValueError("تعذّر إتمام المستند. أُلغيت جميع آثاره.")
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        _current.reset(marker)
        connection.close()


def financial_operation(method):
    @wraps(method)
    def execute(self, *args, **kwargs):
        data = args[0] if args else kwargs.get("data")
        key = data.get("request_id") if isinstance(data, dict) else None
        with transaction(self.store) as unit:
            if not key:
                return method(self, *args, **kwargs)
            try:
                key = str(UUID(str(key)))
            except ValueError:
                raise ValueError("معرف طلب الترحيل غير صالح.") from None
            actor = kwargs.get("actor_id", args[1] if len(args) > 1 else None)
            identity = (method.__name__, int(actor), key)
            digest = hashlib.sha256(json.dumps(data, sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()
            if isinstance(unit, dict):
                cached = unit["posting_requests"].get(identity)
            else:
                cur = unit.cursor()
                cur.execute("SELECT PayloadHash, ResponseJson FROM dbo.PostingRequests WHERE Operation=? AND ActorId=? AND RequestId=?",identity)
                cached = cur.fetchone()
            if cached:
                if cached[0] != digest:
                    raise ValueError("استُخدم معرف الطلب مع بيانات مختلفة.")
                return json.loads(cached[1])
            result = method(self, *args, **kwargs)
            encoded = json.dumps(result, default=str, ensure_ascii=False)
            if isinstance(unit, dict):
                unit["posting_requests"][identity] = (digest, encoded)
            else:
                cur.execute("INSERT dbo.PostingRequests (Operation,ActorId,RequestId,PayloadHash,ResponseJson) VALUES (?,?,?,?,?)", (method.__name__, int(actor), key, digest, encoded))
            return result
    return execute
