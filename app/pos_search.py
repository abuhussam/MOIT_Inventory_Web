"""Bounded POS catalogue search; prefix first, explicit substring fallback."""
from .db import DemoDataStore
from .posting_transaction import finish_sql_cursor

def escape_like(value):
    return value.replace("!","!!").replace("%","!%").replace("_","!_").replace("[","![")

def search(store, query="", limit=40, *, contains=False):
    q=str(query or "").strip()
    limit=int(limit)
    if len(q)>100 or not 1<=limit<=40:
        raise ValueError("حد البحث غير صالح.")
    if isinstance(store,DemoDataStore):
        units={u["unit_id"]:u["unit_name"] for u in store.units}
        needle=q.casefold()
        matches=[]
        for row in store.items:
            if not row["is_active"]: continue
            code,name=row["item_code"].casefold(),row["item_name"].casefold()
            if not q or (needle in code or needle in name if contains else code.startswith(needle) or name.startswith(needle)):
                matches.append(row)
        matches.sort(key=lambda r:(r["item_code"].casefold()!=needle,r["item_name"].casefold(),r["item_id"]))
        return [{"item_id":r["item_id"],"item_code":r["item_code"],"item_name":r["item_name"],
                 "unit_id":r["unit_id"],"unit_name":units.get(r["unit_id"],"")} for r in matches[:limit]]
    with store._connect() as conn:
        cur=conn.cursor()
        pattern=("%" if contains else "")+escape_like(q)+"%"
        if not q:
            cur.execute("""SELECT TOP (?) I.ItemId,I.ItemCode,I.ItemName,I.UnitId,U.UnitName
                 FROM dbo.Items I LEFT JOIN dbo.Units U ON U.UnitId=I.UnitId
                 WHERE I.IsActive=1 ORDER BY I.ItemId DESC""",(limit,))
        else:
            cur.execute("""WITH Codes AS (
                SELECT TOP (?) ItemId,ItemCode,ItemName,UnitId FROM dbo.Items
                WHERE IsActive=1 AND ItemCode LIKE ? ESCAPE N'!' ORDER BY ItemCode,ItemId
              ), Names AS (
                SELECT TOP (?) ItemId,ItemCode,ItemName,UnitId FROM dbo.Items
                WHERE IsActive=1 AND ItemName LIKE ? ESCAPE N'!' ORDER BY ItemName,ItemId
              ), Matches AS (
                SELECT * FROM Codes UNION SELECT * FROM Names
              )
              SELECT TOP (?) M.ItemId,M.ItemCode,M.ItemName,M.UnitId,U.UnitName
              FROM Matches M LEFT JOIN dbo.Units U ON U.UnitId=M.UnitId
              ORDER BY CASE WHEN M.ItemCode=? THEN 0 ELSE 1 END,M.ItemName,M.ItemId""",
              (limit,pattern,limit,pattern,limit,q))
        rows=cur.fetchall()
        finish_sql_cursor(cur)
    return [{"item_id":int(r[0]),"item_code":str(r[1]),"item_name":str(r[2]),
             "unit_id":int(r[3]),"unit_name":str(r[4] or "")} for r in rows]
