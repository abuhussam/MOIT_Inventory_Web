"""FastAPI router for Phase 2 Master Data, Lookups, Vehicles, and Users/RBAC."""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from .decimal_route import DecimalJSONRoute, FinancialInput
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse
from pydantic import Field, field_validator

from .config import SecurityStateStore
from .pos_barcodes import add_unit_barcode, list_unit_barcodes, delete_unit_barcode
from .master_store import LOOKUP_TABLES, MasterDataService
from .permissions import enforce_permission, has_permission, SCREEN_CATALOG, VALID_ACTIONS
from .posting_transaction import transaction, finish_sql_cursor


class StorePayload(FinancialInput):
    store_name: str = Field(..., min_length=1, max_length=200)
    parent_store_id: Optional[int] = None
    is_active: bool = True


class CategoryPayload(FinancialInput):
    category_name: str = Field(..., min_length=1, max_length=200)
    parent_category_id: Optional[int] = None
    is_active: bool = True


class UnitPayload(FinancialInput):
    unit_name: str = Field(..., min_length=1, max_length=100)
    is_active: bool = True


class ItemPayload(FinancialInput):
    item_name: str = Field(..., min_length=1, max_length=250)
    category_id: int
    unit_id: int
    is_active: bool = True


class ItemUnitPayload(FinancialInput):
    @field_validator("conversion_factor", mode="before")
    @classmethod
    def exact_conversion(cls, value):
        from .amounts import conversion_factor_value
        return conversion_factor_value(value)

    unit_id: int
    conversion_factor: float = Field(..., gt=0)
    is_default: bool = False


class UnitBarcodePayload(FinancialInput):
    barcode: str = Field(..., min_length=1, max_length=64)


class LookupPayload(FinancialInput):
    name: str = Field(..., min_length=1, max_length=200)
    is_active: bool = True


class VehiclePayload(FinancialInput):
    unique_no: str = Field(..., min_length=1, max_length=100)
    plate_no: str = Field(default="", max_length=50)
    vehicle_type: str = Field(default="", max_length=150)
    model: str = Field(default="", max_length=150)
    color: str = Field(default="", max_length=100)
    manufacture_year: Optional[int] = Field(default=None, ge=1950, le=2100)
    is_active: bool = True


class UserSavePayload(FinancialInput):
    username: str = Field(..., min_length=2, max_length=100)
    full_name: str = Field(..., min_length=2, max_length=200)
    is_active: bool = True
    password: Optional[str] = None


class PermissionRowPayload(FinancialInput):
    screen_name: str
    can_view: bool = False
    can_add: bool = False
    can_edit: bool = False
    can_delete: bool = False
    can_print: bool = False


class SavePermissionsPayload(FinancialInput):
    permissions: List[PermissionRowPayload] = Field(max_length=len(SCREEN_CATALOG))


def _handle_domain_error(exc: Exception) -> HTTPException:
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, KeyError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc).strip("'\""))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


def build_master_router(
    master_svc: MasterDataService,
    security_state: SecurityStateStore,
    get_current_session: Callable,
    get_current_session_items: Optional[Callable] = None,
) -> APIRouter:
    router = APIRouter(route_class=DecimalJSONRoute, prefix="/api/master", tags=["MasterData"])

    def _enforce_lookup_perm(session, screen_name: str, action: str) -> None:
        if has_permission(session.permissions, screen_name, action) or has_permission(session.permissions, "TransactionLookups", action):
            return
        enforce_permission(session.permissions, screen_name, action)

    # ---------- STORES ----------
    @router.get("/stores")
    def api_list_stores(search: str = "", include_inactive: bool = True, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Stores", "view")
        return {"items": master_svc.list_stores(search=search, include_inactive=include_inactive)}

    @router.get("/stores/next-code")
    def api_store_next_code(is_root: bool = True, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Stores", "view")
        return {"next_code": master_svc.preview_next_store_code(is_root=is_root)}

    @router.post("/stores")
    def api_create_store(body: StorePayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Stores", "add")
        try:
            return {"ok": True, "item": master_svc.create_store(body.store_name, body.parent_store_id, session.user_id)}
        except Exception as exc:
            raise _handle_domain_error(exc)

    @router.put("/stores/{store_id}")
    def api_update_store(store_id: int, body: StorePayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Stores", "edit")
        try:
            master_svc.update_store(store_id, body.store_name, body.parent_store_id, body.is_active, session.user_id)
            return {"ok": True}
        except Exception as exc:
            raise _handle_domain_error(exc)

    @router.delete("/stores/{store_id}")
    def api_delete_store(store_id: int, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Stores", "delete")
        try:
            master_svc.delete_store(store_id, session.user_id)
            return {"ok": True}
        except Exception as exc:
            raise _handle_domain_error(exc)

    # ---------- CATEGORIES ----------
    @router.get("/categories")
    def api_list_categories(search: str = "", include_inactive: bool = True, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Categories", "view")
        return {"items": master_svc.list_categories(search=search, include_inactive=include_inactive)}

    @router.get("/categories/next-code")
    def api_category_next_code(is_root: bool = True, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Categories", "view")
        return {"next_code": master_svc.preview_next_category_code(is_root=is_root)}

    @router.post("/categories")
    def api_create_category(body: CategoryPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Categories", "add")
        try:
            return {"ok": True, "item": master_svc.create_category(body.category_name, body.parent_category_id, session.user_id)}
        except Exception as exc:
            raise _handle_domain_error(exc)

    @router.put("/categories/{category_id}")
    def api_update_category(category_id: int, body: CategoryPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Categories", "edit")
        try:
            master_svc.update_category(category_id, body.category_name, body.parent_category_id, body.is_active, session.user_id)
            return {"ok": True}
        except Exception as exc:
            raise _handle_domain_error(exc)

    @router.delete("/categories/{category_id}")
    def api_delete_category(category_id: int, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Categories", "delete")
        try:
            master_svc.delete_category(category_id, session.user_id)
            return {"ok": True}
        except Exception as exc:
            raise _handle_domain_error(exc)

    # ---------- UNITS ----------
    @router.get("/units")
    def api_list_units(search: str = "", include_inactive: bool = True, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Units", "view")
        return {"items": master_svc.list_units(search=search, include_inactive=include_inactive)}

    @router.post("/units")
    def api_create_unit(body: UnitPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Units", "add")
        try:
            return {"ok": True, "item": master_svc.create_unit(body.unit_name, session.user_id)}
        except Exception as exc:
            raise _handle_domain_error(exc)

    @router.put("/units/{unit_id}")
    def api_update_unit(unit_id: int, body: UnitPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Units", "edit")
        try:
            master_svc.update_unit(unit_id, body.unit_name, body.is_active, session.user_id)
            return {"ok": True}
        except Exception as exc:
            raise _handle_domain_error(exc)

    @router.delete("/units/{unit_id}")
    def api_delete_unit(unit_id: int, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Units", "delete")
        try:
            master_svc.delete_unit(unit_id, session.user_id)
            return {"ok": True}
        except Exception as exc:
            raise _handle_domain_error(exc)

    # ---------- ITEMS & ITEM UNITS ----------
    @router.get("/items")
    def api_list_items(
        search: str = "",
        category_id: Optional[int] = Query(default=None),
        include_inactive: bool = True,
        page: Optional[int] = Query(default=None, ge=1),
        page_size: int = Query(default=25, ge=1, le=500),
        session=Depends(get_current_session_items or get_current_session),
    ):
        enforce_permission(session.permissions, "Items", "view")
        if page is not None:
            paged = master_svc.list_items_paged(
                search=search, category_id=category_id,
                include_inactive=include_inactive, page=page, page_size=page_size, with_options=True,
            )
            if "next_code" in paged:
                # SQL pages contain only explicitly projected JSON primitives.
                return JSONResponse(content=paged)
            return {
                **paged,
                "next_code": master_svc.preview_next_item_code(),
                "categories": master_svc.list_categories(),
                "units": master_svc.list_units(),
            }
        rows = master_svc.list_items(search=search, category_id=category_id, include_inactive=include_inactive)
        return {
            "items": rows,
            "total_count": len(rows),
            "page": 1,
            "page_size": len(rows) or page_size,
            "total_pages": 1,
            "next_code": master_svc.preview_next_item_code(),
            "categories": master_svc.list_categories(include_inactive=False),
            "units": master_svc.list_units(include_inactive=False),
        }

    @router.post("/items")
    def api_create_item(body: ItemPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Items", "add")
        try:
            return {"ok": True, "item": master_svc.create_item(body.item_name, body.category_id, body.unit_id, session.user_id)}
        except Exception as exc:
            raise _handle_domain_error(exc)

    @router.put("/items/{item_id}")
    def api_update_item(item_id: int, body: ItemPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Items", "edit")
        try:
            master_svc.update_item(item_id, body.item_name, body.category_id, body.unit_id, body.is_active, session.user_id)
            return {"ok": True}
        except Exception as exc:
            raise _handle_domain_error(exc)

    @router.delete("/items/{item_id}")
    def api_delete_item(item_id: int, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Items", "delete")
        try:
            master_svc.delete_item(item_id, session.user_id)
            return {"ok": True}
        except Exception as exc:
            raise _handle_domain_error(exc)

    @router.get("/items/{item_id}/units")
    def api_list_item_units(item_id: int, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Items", "view")
        return {"items": master_svc.list_item_units(item_id)}

    @router.post("/items/{item_id}/units")
    def api_add_item_unit(item_id: int, body: ItemUnitPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Items", "edit")
        try:
            return {"ok": True, "item": master_svc.add_item_unit(item_id, body.unit_id, body.conversion_factor, body.is_default, session.user_id)}
        except Exception as exc:
            raise _handle_domain_error(exc)

    @router.delete("/items/units/{item_unit_id}")
    def api_delete_item_unit(item_unit_id: int, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Items", "delete")
        try:
            master_svc.delete_item_unit(item_unit_id, session.user_id)
            return {"ok": True}
        except Exception as exc:
            raise _handle_domain_error(exc)

    @router.get("/items/units/{item_unit_id}/barcodes")
    def api_list_unit_barcodes(item_unit_id: int, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Items", "view")
        return {"items": list_unit_barcodes(master_svc.store,item_unit_id)}

    @router.post("/items/units/{item_unit_id}/barcodes")
    def api_add_unit_barcode(item_unit_id: int, body: UnitBarcodePayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Items", "edit")
        try:
            return {"ok":True,"item":add_unit_barcode(master_svc.store,item_unit_id,body.barcode,session.user_id)}
        except ValueError as exc:
            raise HTTPException(status_code=400,detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=500,detail="تعذر حفظ باركود الوحدة.") from exc

    @router.delete("/items/units/{item_unit_id}/barcodes/{barcode}")
    def api_delete_unit_barcode(item_unit_id: int, barcode: str, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Items", "delete")
        try:
            delete_unit_barcode(master_svc.store,item_unit_id,barcode,session.user_id)
            return {"ok":True}
        except (ValueError,KeyError) as exc:
            raise HTTPException(status_code=400,detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=500,detail="تعذر حذف باركود الوحدة.") from exc

    # ---------- TRANSACTION LOOKUPS (4 SIMPLE + VEHICLES) ----------
    @router.get("/lookups/{kind}")
    def api_list_lookup(kind: str, search: str = "", session=Depends(get_current_session)):
        if kind not in LOOKUP_TABLES:
            raise HTTPException(status_code=404, detail="التعريف غير موجود.")
        _enforce_lookup_perm(session, LOOKUP_TABLES[kind][3], "view")
        return {"items": master_svc.list_lookup(kind, search=search)}

    @router.post("/lookups/{kind}")
    def api_create_lookup(kind: str, body: LookupPayload, session=Depends(get_current_session)):
        if kind not in LOOKUP_TABLES:
            raise HTTPException(status_code=404, detail="التعريف غير موجود.")
        _enforce_lookup_perm(session, LOOKUP_TABLES[kind][3], "add")
        try:
            return {"ok": True, "item": master_svc.create_lookup(kind, body.name, session.user_id)}
        except Exception as exc:
            raise _handle_domain_error(exc)

    @router.put("/lookups/{kind}/{rec_id}")
    def api_update_lookup(kind: str, rec_id: int, body: LookupPayload, session=Depends(get_current_session)):
        if kind not in LOOKUP_TABLES:
            raise HTTPException(status_code=404, detail="التعريف غير موجود.")
        _enforce_lookup_perm(session, LOOKUP_TABLES[kind][3], "edit")
        try:
            master_svc.update_lookup(kind, rec_id, body.name, body.is_active, session.user_id)
            return {"ok": True}
        except Exception as exc:
            raise _handle_domain_error(exc)

    @router.get("/vehicles")
    def api_list_vehicles(
        search: str = "",
        page: Optional[int] = Query(default=None, ge=1),
        page_size: int = Query(default=25, ge=1, le=500),
        session=Depends(get_current_session),
    ):
        _enforce_lookup_perm(session, "Vehicles", "view")
        if page is not None:
            return master_svc.list_vehicles_paged(search=search, page=page, page_size=page_size)
        rows = master_svc.list_vehicles(search=search)
        return {"items": rows, "total_count": len(rows), "page": 1, "page_size": len(rows) or page_size, "total_pages": 1}

    @router.post("/vehicles")
    def api_create_vehicle(body: VehiclePayload, session=Depends(get_current_session)):
        _enforce_lookup_perm(session, "Vehicles", "add")
        try:
            return {"ok": True, "item": master_svc.save_vehicle(body.dict(), session.user_id)}
        except Exception as exc:
            raise _handle_domain_error(exc)

    @router.put("/vehicles/{vehicle_id}")
    def api_update_vehicle(vehicle_id: int, body: VehiclePayload, session=Depends(get_current_session)):
        _enforce_lookup_perm(session, "Vehicles", "edit")
        try:
            return {"ok": True, "item": master_svc.save_vehicle(body.dict(), session.user_id, vehicle_id=vehicle_id)}
        except Exception as exc:
            raise _handle_domain_error(exc)

    # ---------- USERS & 21-SCREEN PERMISSIONS ----------
    @router.get("/users")
    def api_list_users(search: str = "", session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Users", "view")
        return {"items": master_svc.list_users(search=search)}

    @router.post("/users")
    def api_create_user(body: UserSavePayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Users", "add")
        try:
            return {"ok": True, "item": master_svc.save_user(body.username, body.full_name, body.is_active, body.password, session.user_id)}
        except Exception as exc:
            raise _handle_domain_error(exc)

    def user_admin_unit():
        # SQL guard and update use the same serializable unit; demo is synthetic.
        return transaction(master_svc.store)

    def guard_user_admin(actor,target,rows=None):
        store=master_svc.store
        if not store.get_active_user_by_id(actor):
            raise HTTPException(status_code=403,detail="الحساب المنفذ غير نشط.")
        current=store.get_user_permissions(actor)
        enforce_permission(current,"Users","edit")
        if master_svc.is_demo:
            exists=target in store.users
        else:
            with store._connect() as conn:
                cur=conn.cursor()
                cur.execute("SELECT UserId FROM dbo.Users WHERE UserId=?",(target,))
                exists=cur.fetchone() is not None
                finish_sql_cursor(cur)
        if not exists:
            raise HTTPException(status_code=404,detail="المستخدم غير موجود.")
        def grants(matrix):
            return {(name.casefold(),action) for name,p in matrix.items()
                    for action in VALID_ACTIONS if p.get("can_"+action)}
        allowed=grants(current)
        existing=grants(store.get_user_permissions(target))
        if not existing<=allowed:
            raise HTTPException(status_code=403,detail="لا يمكن تعديل حساب يمتلك صلاحيات أعلى من صلاحياتك.")
        if rows is not None:
            known={s.screen_name.casefold() for s in SCREEN_CATALOG}
            proposed={}
            for r in rows:
                name=r["screen_name"].casefold()
                if name not in known or name in proposed:
                    raise HTTPException(status_code=400,detail="مصفوفة الصلاحيات تتضمن شاشة غير معروفة أو مكررة.")
                proposed[name]=r
            if not grants(proposed)<=allowed:
                raise HTTPException(status_code=403,detail="لا يمكن تفويض صلاحية غير ممنوحة لحسابك.")

    @router.put("/users/{user_id}")
    def api_update_user(user_id: int, body: UserSavePayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Users", "edit")
        try:
            with user_admin_unit():
                guard_user_admin(session.user_id,user_id)
                item = master_svc.save_user(body.username, body.full_name, body.is_active, body.password, session.user_id, user_id=user_id)
            if body.password or not body.is_active:
                security_state.bump_token_version(user_id)
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _handle_domain_error(exc)

    @router.get("/users/{user_id}/permissions")
    def api_get_user_permissions(user_id: int, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Users", "view")
        return {"items": master_svc.get_user_permissions_matrix(user_id)}

    @router.put("/users/{user_id}/permissions")
    def api_save_user_permissions(user_id: int, body: SavePermissionsPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Users", "edit")
        rows=[r.model_dump() for r in body.permissions]
        with user_admin_unit():
            guard_user_admin(session.user_id,user_id,rows)
            master_svc.save_user_permissions_matrix(user_id,rows,session.user_id)
        return {"ok": True, "message": "تم حفظ مصفوفة الصلاحيات بنجاح."}

    return router
