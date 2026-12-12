"""Explicit, read-only, opt-in record scope pilot; not the complete ACL.

Configured actors are denied all unreviewed authenticated routes. Empty
configuration preserves existing screen/action policy; never infer grants
from organizational BranchStores or request payload.
"""
from dataclasses import dataclass
from types import MappingProxyType
from fastapi import HTTPException

BRANCH_READS=frozenset(("/api/fin-reports/trial-balance",
    "/api/fin-reports/income-statement","/api/fin-reports/balance-sheet"))
STORE_READS=frozenset(("/api/ops/stock-balance",))


@dataclass(frozen=True)
class Grant:
    username: str
    branch_ids: frozenset
    store_ids: frozenset


def _ids(values):
    if not isinstance(values,list) or any(type(v) is not int or not 1<=v<=2147483647 for v in values):
        raise ValueError("record scope requires positive integer IDs")
    if len(values)>500:
        raise ValueError("record scope supports at most 500 IDs per dimension")
    if len(values)!=len(set(values)):
        raise ValueError("record scope duplicate IDs")
    return frozenset(values)


def compile_grants(raw):
    if not isinstance(raw,dict):
        raise ValueError("record_scope_pilot must be an object")
    grants={}
    for key,value in raw.items():
        if not isinstance(key,str) or not key.isascii() or not key.isdecimal() or len(key)>10 or str(int(key))!=key or not 1<=int(key)<=2147483647:
            raise ValueError("invalid actor ID")
        if not isinstance(value,dict) or set(value)!={"username","branch_ids","store_ids"}:
            raise ValueError("explicit username, branch_ids and store_ids required")
        name=value["username"]
        if not isinstance(name,str) or not name or name!=name.strip():
            raise ValueError("invalid username")
        grants[int(key)]=Grant(name,_ids(value["branch_ids"]),_ids(value["store_ids"]))
    return MappingProxyType(grants)


def deny():
    raise HTTPException(403,"العملية خارج نطاق السجلات المصرح به في وضع التأهيل المقيد.")


def require_id(query,key,allowed):
    values=query.getlist(key)
    if len(values)!=1:
        deny()
    value=values[0]
    if not value.isascii() or not value.isdecimal() or len(value)>10 or int(value) not in allowed:
        deny()


def enforce_record_scope(grants,user,request):
    grant=grants.get(int(user["user_id"]))
    if grant is None:
        return
    if user["username"]!=grant.username or request.method!="GET":
        deny()
    path=request.scope.get("path","")
    if path=="/api/auth/me":
        return
    if path in BRANCH_READS:
        require_id(request.query_params,"branch_id",grant.branch_ids)
    elif path=="/api/fin-reports/export-excel":
        reports=request.query_params.getlist("report_type")
        if len(reports)!=1 or reports[0] not in ("trial_balance","income_statement","balance_sheet"):
            deny()
        require_id(request.query_params,"branch_id",grant.branch_ids)
    elif path in STORE_READS:
        require_id(request.query_params,"store_id",grant.store_ids)
    elif path=="/api/ops/transactions":
        if request.query_params.getlist("store_id"):
            require_id(request.query_params,"store_id",grant.store_ids)
    elif getattr(request.scope.get("route"),"path",None) in (
        "/api/ops/transactions/{trans_id}","/api/ops/attachments/{attachment_id}"):
        # The route passes the actor grant to the SQL row predicate.
        pass
    else:
        deny()


def movement_allowed(allowed, source, target):
    if allowed is None:
        return True
    return (source is not None or target is not None) and all(
        sid is None or sid in allowed for sid in (source,target))


def movement_predicate(allowed):
    """SQL alias T fixed by callers. Every non-null end must be granted.
    None is unrestricted legacy; an empty grant matches nothing.
    """
    if allowed is None:
        return "",()
    ids=tuple(sorted(set(allowed)))
    if not ids:
        return " AND 1=0",()
    if len(ids)>500 or any(type(x) is not int or not 1<=x<=2147483647 for x in ids):
        raise ValueError("invalid movement scope")
    marks=",".join("?" for _ in ids)
    return (" AND (T.FromStoreId IS NOT NULL OR T.ToStoreId IS NOT NULL)"
            f" AND (T.FromStoreId IS NULL OR T.FromStoreId IN ({marks}))"
            f" AND (T.ToStoreId IS NULL OR T.ToStoreId IN ({marks}))",ids+ids)

