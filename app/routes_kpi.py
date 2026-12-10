"""FastAPI Router for ERP Phase 8 Executive KPIs Command Center (/api/kpi/*)."""
from __future__ import annotations

from typing import Callable, Optional
from datetime import date
from .inventory_insight import insight, save_rule, reorder_alerts
from .posting_transaction import PostingConflict
from pydantic import BaseModel, Field, StrictBool

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from .kpi_store import ExecutiveKPIService
from .permissions import enforce_permission, has_permission
from .security import build_content_disposition


class ReorderRuleBody(BaseModel):
    item_code: str = Field(min_length=1,max_length=80)
    store_id: int = Field(gt=0)
    minimum: str = Field(max_length=20)
    target: str = Field(max_length=20)
    enabled: StrictBool
    revision: int = Field(ge=0,lt=2147483647)

def build_kpi_router(
    kpi_svc: ExecutiveKPIService,
    get_current_session: Callable,
) -> APIRouter:
    router = APIRouter(prefix="/api/kpi", tags=["executive-kpi"])

    @router.get("/executive")
    def api_executive_kpi(
        year: Optional[int] = Query(default=None),
        branch_id: Optional[int] = Query(default=None),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "ExecutiveKPIs", "view")
        try:
            return kpi_svc.get_executive_dashboard(year=year, branch_id=branch_id)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"تعذّر تحميل مؤشرات الأداء التنفيذية: {exc}")

    @router.get("/inventory-insight/stores")
    def insight_stores(session=Depends(get_current_session)):
        enforce_permission(session.permissions,"ExecutiveKPIs","view")
        enforce_permission(session.permissions,"Reports","view")
        return {"items":[{"store_id":s["store_id"],"store_name":s["store_path"]}
                         for s in kpi_svc.sales.master.list_stores(include_inactive=False) if s["is_leaf"]],
                "can_edit_rules":has_permission(session.permissions,"ExecutiveKPIs","edit") and has_permission(session.permissions,"Items","edit")}

    @router.get("/inventory-insight")
    def inventory_insight(
        item_code: str = Query(min_length=1,max_length=80),
        store_id: int = Query(gt=0),
        date_from: date = Query(),
        date_to: date = Query(),
        minimum: Optional[str] = Query(default=None,max_length=20),
        target: Optional[str] = Query(default=None,max_length=20),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions,"ExecutiveKPIs","view")
        enforce_permission(session.permissions,"Reports","view")
        if kpi_svc.sales.is_demo:
            raise HTTPException(status_code=409,detail="هذا التحليل يتطلب قاعدة SQL مختبرية أو تشغيلية؛ لا توجد نتائج تجريبية مفترضة.")
        try:
            data=insight(kpi_svc.store,item_code.strip(),store_id,date_from,date_to,minimum,target)
            # Values are decimal strings, never binary floating point.
            return data
        except ValueError as exc:
            raise HTTPException(status_code=400,detail=str(exc))
        except KeyError:
            raise HTTPException(status_code=404,detail="الصنف أو المخزن الطرفي غير متاح.")
        except Exception:
            raise HTTPException(status_code=500,detail="تعذر قراءة تحليل المخزون؛ راجع سجل الخادم.")

    @router.put("/inventory-insight/rule")
    def update_rule(body:ReorderRuleBody,session=Depends(get_current_session)):
        for screen,action in (("ExecutiveKPIs","view"),("Reports","view"),("ExecutiveKPIs","edit"),("Items","edit")):
            enforce_permission(session.permissions,screen,action)
        if kpi_svc.sales.is_demo:
            raise HTTPException(status_code=409,detail="حفظ حدود الطلب يتطلب قاعدة SQL.")
        try:
            return {"rule":save_rule(kpi_svc.store,body.item_code.strip(),body.store_id,body.minimum,
                                     body.target,body.enabled,body.revision,session.user_id),"posting":False}
        except PostingConflict as exc:
            raise HTTPException(status_code=409,detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400,detail=str(exc))
        except KeyError:
            raise HTTPException(status_code=404,detail="الصنف أو المخزن الطرفي غير متاح.")
        except Exception:
            raise HTTPException(status_code=500,detail="تعذر حفظ حد الطلب.")

    @router.get("/inventory-insight/alerts")
    def inventory_alerts(store_id:int=Query(gt=0),after_item_id:int=Query(default=0,ge=0),
                         limit:int=Query(default=50,ge=1,le=100),session=Depends(get_current_session)):
        enforce_permission(session.permissions,"ExecutiveKPIs","view")
        enforce_permission(session.permissions,"Reports","view")
        if kpi_svc.sales.is_demo:
            raise HTTPException(status_code=409,detail="تنبيهات حدود الطلب تتطلب قاعدة SQL.")
        if not any(s["store_id"]==store_id and s["is_leaf"] for s in kpi_svc.sales.master.list_stores(include_inactive=False)):
            raise HTTPException(status_code=404,detail="المخزن الطرفي غير متاح.")
        return reorder_alerts(kpi_svc.store,store_id,after_item_id,limit)

    @router.get("/export-excel")
    def api_export_executive_excel(
        year: Optional[int] = Query(default=None),
        branch_id: Optional[int] = Query(default=None),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "ExecutiveKPIs", "view")
        enforce_permission(session.permissions, "ExecutiveKPIs", "print")
        dash = kpi_svc.get_executive_dashboard(year=year, branch_id=branch_id)
        xlsx = kpi_svc.export_boardroom_excel(dash)
        return Response(
            content=xlsx,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": build_content_disposition("attachment", f"Executive_KPIs_{dash['year']}.xlsx")},
        )

    return router
