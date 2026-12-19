"""One transaction for all reads and writes belonging to a financial document."""
from contextvars import ContextVar
from contextlib import contextmanager
from copy import deepcopy
from functools import wraps
import hashlib
import json
from threading import RLock
from uuid import UUID
from inspect import signature


def finish_sql_cursor(cursor):
    """Drain deferred ODBC result/error packets before starting another command.

    This is needed on SQL Server without MARS. Do not hide nextset errors; the
    outer financial transaction must roll back rather than audit partial work.
    """
    try:
        while cursor.nextset() is True:
            pass
    finally:
        cursor.close()


class PostingConflict(ValueError):
    """A previously committed request ID was reused with a different payload."""

_current = ContextVar("posting_transaction", default=None)
_demo_lock = RLock()
FINANCIAL_FIELDS = frozenset("""
currencies customers suppliers item_prices item_units audit_logs transactions stock_balances journal_headers journal_lines purchase_invoices purchase_invoice_lines
purchase_landed_costs sales_invoices sales_invoice_lines item_costs treasury_vouchers cheques
invoice_settlement_allocations fiscal_periods fiscal_years fx_reval_runs fiscal_closing_runs
posting_requests pos_unit_barcodes annual_lines pos_drafts pos_shifts pos_shift_invoices pos_invoice_payments annual_sessions annual_inventory_sessions
sales_returns sales_return_lines purchase_returns purchase_return_lines
fixed_assets fixed_asset_depr_runs approval_requests system_policies system_policy_state
""".split())


# Fast snapshots for the many flat rows in the demo ledger. Mutable values
# still need independent copies and repeated references must stay shared.
def _snapshot(value, memo):
    t = type(value)
    if t in (str, int, float, bool, bytes, type(None)):
        return value
    key = id(value)
    if key in memo:
        return memo[key]
    if t is dict:
        result = memo[key] = {}
        for k, v in value.items():
            result[k] = _snapshot(v, memo)
        return result
    if t is list:
        result = memo[key] = []
        result.extend(_snapshot(v, memo) for v in value)
        return result
    return deepcopy(value, memo)


def atomic_write(method):
    """Use the existing transaction without interpreting master data as a receipt."""
    @wraps(method)
    def execute(self, *args, **kwargs):
        with transaction(self.store):
            return method(self, *args, **kwargs)
    return execute


CATALOG_FIELDS = frozenset((
    "items", "stores", "categories", "units", "vehicles", "lookups", "users", "permissions",
    "branches", "branch_stores", "cost_centers", "chart_of_accounts", "cash_boxes",
    "bank_accounts", "transaction_attachments", "exchange_rates", "posting_window",
))


def catalog_write(method):
    """Enlist catalogue edits in the parent transaction, copying Demo only on write."""
    @wraps(method)
    def execute(self, *args, **kwargs):
        with transaction(self.store) as unit:
            if isinstance(unit, dict):
                memo = {}
                for key in CATALOG_FIELDS:
                    if key not in unit and key in vars(self.store):
                        unit[key] = _snapshot(vars(self.store)[key], memo)
            return method(self, *args, **kwargs)
    return execute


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
        if exc[0] is not None:
            self.failed = True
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
        try:
            yield nested
        except BaseException:
            if isinstance(nested, dict):
                nested["rollback_only"] = True
            else:
                nested.failed = True
            raise
        return
    from .db import DemoDataStore
    if isinstance(store, DemoDataStore):
        with _demo_lock:
            data = vars(store)
            memo = {}
            shadow = {name: _snapshot(data[name], memo) for name in FINANCIAL_FIELDS if name in data}
            shadow.setdefault("posting_requests", {})
            shadow["audit_pending"] = []
            marker = _current.set((store, shadow))
            try:
                yield shadow
                if shadow.pop("rollback_only", False):
                    raise ValueError("تعذّر إتمام المستند. أُلغيت جميع آثاره.")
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
        finish_sql_cursor(cur)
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


def committed_request(store, operation, actor_id, request_id):
    """Read the committed result for the authenticated actor and operation only."""
    try:
        key = str(UUID(str(request_id)))
    except ValueError:
        raise ValueError("معرف طلب الترحيل غير صالح.") from None
    identity = (operation, int(actor_id), key)
    # NOT_FOUND is not proof no request is in flight.
    with transaction(store) as unit:
        if isinstance(unit, dict):
            cached = unit["posting_requests"].get(identity)
        else:
            cur = unit.cursor()
            cur.execute("SELECT PayloadHash, ResponseJson FROM dbo.PostingRequests WHERE Operation=? AND ActorId=? AND RequestId=?", identity)
            cached = cur.fetchone()
            finish_sql_cursor(cur)
        return json.loads(cached[1]) if cached else None


def financial_operation(method):
    parameters = signature(method)

    @wraps(method)
    def execute(self, *args, **kwargs):
        bound = parameters.bind(self, *args, **kwargs)
        payload_name = next((name for name in ("data", "payload")
                             if isinstance(bound.arguments.get(name), dict)), None)
        data = bound.arguments.get(payload_name) if payload_name else None
        key = data.get("request_id") if isinstance(data, dict) else None
        with transaction(self.store) as unit:
            if not key:
                return method(self, *args, **kwargs)
            try:
                key = str(UUID(str(key)))
            except ValueError:
                raise ValueError("معرف طلب الترحيل غير صالح.") from None
            actor = bound.arguments.get("actor_id")
            identity = (method.__name__, int(actor), key)
            # Preserve the historical digest contract; include target identity for
            # update methods whose document ID is a separate argument.
            hash_data = data if "trans_id" not in bound.arguments else {"trans_id": bound.arguments["trans_id"], "payload": data}
            digest = hashlib.sha256(json.dumps(hash_data, sort_keys=True, default=str, ensure_ascii=False, allow_nan=False).encode()).hexdigest()
            if isinstance(unit, dict):
                cached = unit["posting_requests"].get(identity)
            else:
                cur = unit.cursor()
                cur.execute("SELECT PayloadHash, ResponseJson FROM dbo.PostingRequests WHERE Operation=? AND ActorId=? AND RequestId=?",identity)
                cached = cur.fetchone()
                finish_sql_cursor(cur)
            if cached:
                if cached[0] != digest:
                    raise PostingConflict("استُخدم معرف الطلب مع بيانات مختلفة.")
                return json.loads(cached[1])
            # Keep existing receipts scoped to their owner. A miss must not turn a
            # retry from another session into a second accounting document.
            # The outer posting lock serializes this check with insertion.
            if isinstance(unit, dict):
                conflict = any(op == identity[0] and rid == key and uid != identity[1]
                               for op, uid, rid in unit["posting_requests"])
            else:
                cur = unit.cursor()
                cur.execute("SELECT TOP (1) 1 FROM dbo.PostingRequests WHERE Operation=? AND RequestId=? AND ActorId<>?",
                            (identity[0], key, identity[1]))
                conflict = cur.fetchone() is not None
                finish_sql_cursor(cur)
            if conflict:
                raise PostingConflict("تعذر إعادة استخدام معرف طلب الترحيل.")
            result = method(self, *args, **kwargs)
            encoded = json.dumps(result, default=str, ensure_ascii=False)
            if isinstance(unit, dict):
                unit["posting_requests"][identity] = (digest, encoded)
            else:
                cur = unit.cursor()
                cur.execute("INSERT dbo.PostingRequests (Operation,ActorId,RequestId,PayloadHash,ResponseJson) VALUES (?,?,?,?,?)", (method.__name__, int(actor), key, digest, encoded))
                finish_sql_cursor(cur)
            return result
    return execute
