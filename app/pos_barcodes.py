"""Unit aliases for POS only; inventory item-code semantics remain unchanged."""
import re
from threading import RLock
from .db import DemoDataStore
from .posting_transaction import finish_sql_cursor

_lock = RLock()


def normalized(code):
    value = str(code or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", value):
        raise ValueError("الباركود يجب أن يكون نصاً من 1 إلى 64 حرفاً أو رقماً لاتينياً.")
    return value.upper()


def _demo_aliases(store):
    if not hasattr(store, "pos_unit_barcodes"):
        store.pos_unit_barcodes = {}
    return store.pos_unit_barcodes


def lookup_unit_barcode(store, code):
    try:
        key = normalized(code)
    except ValueError:
        return None  # preserve original item-code lookup for non-alias codes
    if isinstance(store, DemoDataStore):
        with _lock:
            unit_id = _demo_aliases(store).get(key)
            if unit_id is None:
                return None
            if any(str(i["item_code"]).strip().upper() == key for i in store.items):
                raise ValueError("الباركود يتعارض مع كود صنف.")
            unit = next((u for u in store.item_units if u["item_unit_id"] == unit_id), None)
            item = next((i for i in store.items if unit and i["item_id"] == unit["item_id"]),None)
            if not unit or not item or not item.get("is_active",True) or not unit.get("is_active",True):
                raise ValueError("الصنف أو الوحدة المرتبطة بالباركود غير نشطة.")
            return {"item_id":item["item_id"],"item_code":item["item_code"],"item_name":item["item_name"],
                    "unit_id":unit["unit_id"],"barcode_unit_id":unit["unit_id"],"barcode":key}
    with store._connect() as conn:
        cur=conn.cursor()
        try:
            cur.execute("""SELECT I.ItemId,I.ItemCode,I.ItemName,U.UnitId,I.IsActive,U.IsActive,
                       CASE WHEN EXISTS (SELECT 1 FROM dbo.Items X
                            WHERE UPPER(LTRIM(RTRIM(X.ItemCode)))=?) THEN 1 ELSE 0 END
                       FROM dbo.PosUnitBarcodes B JOIN dbo.ItemUnits U ON U.ItemUnitId=B.ItemUnitId
                       JOIN dbo.Items I ON I.ItemId=U.ItemId WHERE B.Barcode=?""",(key,key))
            row=cur.fetchone()
            finish_sql_cursor(cur)
            if not row:
                return None
            if row[6]:
                raise ValueError("الباركود يتعارض مع كود صنف.")
            if not row[4] or not row[5]:
                raise ValueError("الصنف أو الوحدة المرتبطة بالباركود غير نشطة.")
            return {"item_id":int(row[0]),"item_code":str(row[1]),"item_name":str(row[2]),
                    "unit_id":int(row[3]),"barcode_unit_id":int(row[3]),"barcode":key}
        finally:
            cur.close()


def add_unit_barcode(store, item_unit_id, code, actor_id):
    key=normalized(code)
    uid=int(item_unit_id)
    if isinstance(store,DemoDataStore):
        with _lock:
            aliases=_demo_aliases(store)
            unit=next((u for u in store.item_units if u["item_unit_id"]==uid and u.get("is_active",True)),None)
            if not unit or not any(i["item_id"]==unit["item_id"] and i.get("is_active",True) for i in store.items):
                raise ValueError("اختر وحدة صنف نشطة.")
            if key in aliases or any(str(i["item_code"]).strip().upper()==key for i in store.items):
                raise ValueError("الباركود مستخدم مسبقاً.")
            store.write_audit_log("PosUnitBarcodes",uid,"ADD","ربط باركود بوحدة الصنف",actor_id)
            aliases[key]=uid
    else:
        with store._connect() as conn:
            cur=conn.cursor()
            try:
                cur.execute("""SELECT U.ItemUnitId FROM dbo.ItemUnits U WITH (UPDLOCK,HOLDLOCK)
                             JOIN dbo.Items I ON I.ItemId=U.ItemId WHERE U.ItemUnitId=? AND U.IsActive=1 AND I.IsActive=1""",(uid,))
                row=cur.fetchone()
                finish_sql_cursor(cur)
                if not row:
                    raise ValueError("اختر وحدة صنف نشطة.")
                cur.execute("SELECT Barcode FROM dbo.PosUnitBarcodes WITH (UPDLOCK,HOLDLOCK) WHERE Barcode=?",(key,))
                exists=cur.fetchone()
                finish_sql_cursor(cur)
                cur.execute("SELECT TOP (1) ItemId FROM dbo.Items WITH (UPDLOCK,HOLDLOCK) WHERE UPPER(LTRIM(RTRIM(ItemCode)))=?",(key,))
                collision=cur.fetchone()
                finish_sql_cursor(cur)
                if exists or collision:
                    raise ValueError("الباركود مستخدم مسبقاً.")
                cur.execute("INSERT INTO dbo.PosUnitBarcodes(Barcode,ItemUnitId,CreatedBy) VALUES(?,?,?)",(key,uid,actor_id))
                finish_sql_cursor(cur)
                store.write_audit_log("PosUnitBarcodes",uid,"ADD","ربط باركود بوحدة الصنف",actor_id,conn=conn)
                conn.commit()
            finally:
                cur.close()
    return {"barcode":key,"item_unit_id":uid}


def list_unit_barcodes(store, item_unit_id):
    uid=int(item_unit_id)
    if isinstance(store,DemoDataStore):
        with _lock:
            return [{"barcode":key,"item_unit_id":uid} for key,v in sorted(_demo_aliases(store).items()) if v==uid]
    with store._connect() as conn:
        cur=conn.cursor()
        try:
            cur.execute("SELECT Barcode,ItemUnitId FROM dbo.PosUnitBarcodes WHERE ItemUnitId=? ORDER BY Barcode",(uid,))
            return [{"barcode":str(r[0]),"item_unit_id":int(r[1])} for r in cur.fetchall()]
        finally:
            cur.close()


def delete_unit_barcode(store, item_unit_id, code, actor_id):
    uid,key=int(item_unit_id),normalized(code)
    if isinstance(store,DemoDataStore):
        with _lock:
            aliases=_demo_aliases(store)
            if aliases.get(key)!=uid:
                raise KeyError("الباركود غير موجود لهذه الوحدة.")
            store.write_audit_log("PosUnitBarcodes",uid,"DELETE","إلغاء باركود وحدة الصنف",actor_id)
            del aliases[key]
    else:
        with store._connect() as conn:
            cur=conn.cursor()
            try:
                cur.execute("DELETE FROM dbo.PosUnitBarcodes WHERE Barcode=? AND ItemUnitId=?",(key,uid))
                affected=cur.rowcount
                finish_sql_cursor(cur)
                if affected!=1:
                    raise KeyError("الباركود غير موجود لهذه الوحدة.")
                store.write_audit_log("PosUnitBarcodes",uid,"DELETE","إلغاء باركود وحدة الصنف",actor_id,conn=conn)
                conn.commit()
            finally:
                cur.close()
