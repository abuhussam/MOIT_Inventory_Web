"""FastAPI Router for ERP Phase 8 Executive KPIs Command Center (/api/kpi/*)."""
from __future__ import annotations

from typing import Callable, Optional
from datetime import date
from .inventory_insight import insight, save_rule, reorder_alerts, portfolio, ledger_turnover
from .inventory_lot_observation import record_count, inspect_count
from .inventory_lot_live import activate, live_status, expiry_alerts
from .posting_transaction import PostingConflict
from .inventory_valuation import capture as capture_valuation, history as valuation_history, enabled as valuation_enabled
from .decimal_route import FinancialInput, DecimalJSONRoute
from pydantic import Field, StrictBool

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from .kpi_store import ExecutiveKPIService
from .permissions import enforce_permission, has_permission
from .security import build_content_disposition


class ReorderRuleBody(FinancialInput):
    item_code: str = Field(min_length=1,max_length=80)
    store_id: int = Field(gt=0)
    minimum: str = Field(max_length=20)
    target: str = Field(max_length=20)
    enabled: StrictBool
    revision: int = Field(ge=0,lt=2147483647)

class LotCountLine(FinancialInput):
    batch_code: Optional[str] = Field(default=None,max_length=100)
    expiry_date: Optional[date] = None
    quantity: str = Field(max_length=20)

class LotCountBody(FinancialInput):
    request_id: str = Field(min_length=36,max_length=36)
    item_code: str = Field(min_length=1,max_length=80)
    store_id: int = Field(gt=0)
    evidence_ref: str = Field(min_length=1,max_length=200)
    lines: list[LotCountLine] = Field(max_length=200)

class ValuationCaptureBody(FinancialInput):
    request_id: str = Field(min_length=36,max_length=36)
    evidence_ref: str = Field(min_length=1,max_length=200)

class ActivateLotBody(FinancialInput):
    item_code: str = Field(min_length=1,max_length=80)
    store_id: int = Field(gt=0)
    count_id: int = Field(gt=0)

def build_kpi_router(
    kpi_svc: ExecutiveKPIService,
    get_current_session: Callable,
) -> APIRouter:
    router = APIRouter(route_class=DecimalJSONRoute, prefix="/api/kpi", tags=["executive-kpi"])

    @router.get("/executive")
    def api_executive_kpi(
        year: Optional[int] = Query(default=None),
        branch_id: Optional[int] = Query(default=None),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "ExecutiveKPIs", "view")
        try:
            return kpi_svc.get_executive_dashboard(year=year, branch_id=branch_id)
        except Exception:
            # Do not send raw driver errors, SQL or internal values to clients.
            raise HTTPException(status_code=500, detail="تعذّر تحميل المؤشرات التنفيذية دون نتيجة مؤكدة.")

    @router.get("/inventory-insight/stores")
    def insight_stores(session=Depends(get_current_session)):
        enforce_permission(session.permissions,"ExecutiveKPIs","view")
        enforce_permission(session.permissions,"Reports","view")
        return {"items":[{"store_id":s["store_id"],"store_name":s["store_path"]}
                         for s in kpi_svc.sales.master.list_stores(include_inactive=False) if s["is_leaf"]],
                "can_edit_rules":has_permission(session.permissions,"ExecutiveKPIs","edit") and has_permission(session.permissions,"Items","edit"),
                "can_count_lots":has_permission(session.permissions,"ExecutiveKPIs","edit") and has_permission(session.permissions,"AnnualInventory","edit") and not kpi_svc.sales.is_demo,
                "can_capture_valuation":valuation_enabled() and not kpi_svc.sales.is_demo and has_permission(session.permissions,"ExecutiveKPIs","edit") and has_permission(session.permissions,"OrganizationSettings","edit")}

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

    @router.get("/inventory-insight/lots")
    def lot_observation(item_code:str=Query(min_length=1,max_length=80),store_id:int=Query(gt=0),
                        near_days:int=Query(default=30,ge=0,le=365),
                        requested:Optional[str]=Query(default=None,max_length=20),session=Depends(get_current_session)):
        enforce_permission(session.permissions,"ExecutiveKPIs","view")
        enforce_permission(session.permissions,"Reports","view")
        if kpi_svc.sales.is_demo:
            raise HTTPException(status_code=409,detail="معاينة التشغيلات تتطلب قاعدة SQL.")
        try:
            return inspect_count(kpi_svc.store,item_code.strip(),store_id,near_days,requested)
        except ValueError as exc:
            raise HTTPException(status_code=400,detail=str(exc))
        except KeyError:
            raise HTTPException(status_code=404,detail="الصنف أو المخزن غير متاح.")
        except Exception:
            raise HTTPException(status_code=500,detail="تعذر التحقق من جرد التشغيلات.")

    @router.post("/inventory-insight/lots/count")
    def lot_count(body:LotCountBody,session=Depends(get_current_session)):
        for screen,action in (("ExecutiveKPIs","view"),("Reports","view"),("ExecutiveKPIs","edit"),("AnnualInventory","edit")):
            enforce_permission(session.permissions,screen,action)
        if kpi_svc.sales.is_demo:
            raise HTTPException(status_code=409,detail="توثيق جرد التشغيلات يتطلب قاعدة SQL.")
        try:
            return record_count(kpi_svc.store,body.request_id,body.item_code.strip(),body.store_id,body.evidence_ref,
                                [x.model_dump() for x in body.lines],session.user_id)
        except PostingConflict as exc:
            raise HTTPException(status_code=409,detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400,detail=str(exc))
        except KeyError:
            raise HTTPException(status_code=404,detail="الصنف أو المخزن غير متاح.")
        except Exception:
            raise HTTPException(status_code=500,detail="تعذر توثيق جرد التشغيلات.")

    @router.post("/inventory-insight/lots/activate")
    def activate_lot(body:ActivateLotBody,session=Depends(get_current_session)):
        for screen,action in (("ExecutiveKPIs","view"),("Reports","view"),("ExecutiveKPIs","edit"),("AnnualInventory","edit"),("OrganizationSettings","edit")):
            enforce_permission(session.permissions,screen,action)
        if kpi_svc.sales.is_demo:raise HTTPException(status_code=409,detail="التفعيل يتطلب SQL.")
        try:return activate(kpi_svc.store,body.item_code.strip(),body.store_id,body.count_id,session.user_id)
        except PostingConflict as exc:raise HTTPException(status_code=409,detail=str(exc))
        except ValueError as exc:raise HTTPException(status_code=400,detail=str(exc))
        except KeyError:raise HTTPException(status_code=404,detail="الصنف أو المخزن غير متاح.")
        except Exception:raise HTTPException(status_code=500,detail="تعذر تفعيل التشغيلات.")

    @router.get("/inventory-insight/lots/live")
    def live_lot(item_code:str=Query(min_length=1,max_length=80),store_id:int=Query(gt=0),session=Depends(get_current_session)):
        enforce_permission(session.permissions,"ExecutiveKPIs","view")
        enforce_permission(session.permissions,"Reports","view")
        if kpi_svc.sales.is_demo:raise HTTPException(status_code=409,detail="التتبع الحي يتطلب SQL.")
        try:return live_status(kpi_svc.store,item_code.strip(),store_id)
        except ValueError as exc:raise HTTPException(status_code=409,detail=str(exc))
        except KeyError:raise HTTPException(status_code=404,detail="الصنف أو المخزن غير متاح.")
        except Exception:raise HTTPException(status_code=500,detail="تعذر قراءة التشغيلات الحية.")

    @router.get("/inventory-insight/lots/expiry-alerts")
    def lot_expiry_alerts(store_id:int=Query(gt=0),near_days:int=Query(default=30,ge=0,le=365),
                           after_lot_id:int=Query(default=0,ge=0),limit:int=Query(default=50,ge=1,le=100),
                           session=Depends(get_current_session)):
        enforce_permission(session.permissions,"ExecutiveKPIs","view")
        enforce_permission(session.permissions,"Reports","view")
        if kpi_svc.sales.is_demo:raise HTTPException(status_code=409,detail="التتبع الحي يتطلب SQL.")
        if not any(s["store_id"]==store_id and s["is_leaf"] for s in kpi_svc.sales.master.list_stores(include_inactive=False)):
            raise HTTPException(status_code=404,detail="المخزن الطرفي غير متاح.")
        try:return expiry_alerts(kpi_svc.store,store_id,near_days,after_lot_id,limit)
        except ValueError as exc:raise HTTPException(status_code=409,detail=str(exc))
        except Exception:raise HTTPException(status_code=500,detail="تعذر قراءة تنبيهات الصلاحية.")

    @router.get("/inventory-insight/portfolio")
    def inventory_portfolio(store_id:int=Query(gt=0),date_from:date=Query(),date_to:date=Query(),
                            mode:str=Query(default="profit",max_length=10),limit:int=Query(default=50,ge=1,le=100),
                            session=Depends(get_current_session)):
        enforce_permission(session.permissions,"ExecutiveKPIs","view")
        enforce_permission(session.permissions,"Reports","view")
        if kpi_svc.sales.is_demo:raise HTTPException(status_code=409,detail="تحليل المحفظة يتطلب SQL.")
        if not any(s["store_id"]==store_id and s["is_leaf"] for s in kpi_svc.sales.master.list_stores(include_inactive=False)):
            raise HTTPException(status_code=404,detail="المخزن الطرفي غير متاح.")
        try:return portfolio(kpi_svc.store,store_id,date_from,date_to,mode,limit)
        except ValueError as exc:raise HTTPException(status_code=400,detail=str(exc))
        except Exception:raise HTTPException(status_code=500,detail="تعذر قراءة تحليل الأصناف.")

    @router.get("/inventory-insight/ledger-turnover")
    def inventory_turnover(date_from:date=Query(),date_to:date=Query(),session=Depends(get_current_session)):
        enforce_permission(session.permissions,"ExecutiveKPIs","view")
        enforce_permission(session.permissions,"Reports","view")
        if kpi_svc.sales.is_demo:raise HTTPException(status_code=409,detail="دوران المخزون يتطلب دفتر أستاذ SQL.")
        try:return ledger_turnover(kpi_svc.store,date_from,date_to)
        except ValueError as exc:raise HTTPException(status_code=400,detail=str(exc))
        except Exception:raise HTTPException(status_code=500,detail="تعذر قراءة دوران المخزون.")

    @router.post("/inventory-insight/valuation/capture")
    def capture_inventory_valuation(body:ValuationCaptureBody,session=Depends(get_current_session)):
        for screen,action in (("ExecutiveKPIs","view"),("Reports","view"),("ExecutiveKPIs","edit"),("OrganizationSettings","edit")):
            enforce_permission(session.permissions,screen,action)
        if kpi_svc.sales.is_demo:raise HTTPException(status_code=409,detail="التقييم يتطلب SQL.")
        try:return capture_valuation(kpi_svc.store,body.request_id,body.evidence_ref,session.user_id)
        except PostingConflict as exc:raise HTTPException(status_code=409,detail=str(exc))
        except ValueError as exc:raise HTTPException(status_code=400,detail=str(exc))
        except Exception:raise HTTPException(status_code=500,detail="تعذر حفظ أدلة التقييم.")

    @router.get("/inventory-insight/valuation/history")
    def inventory_valuation_history(store_id:int=Query(gt=0),date_from:date=Query(),date_to:date=Query(),
                                    limit:int=Query(default=50,ge=1,le=100),session=Depends(get_current_session)):
        enforce_permission(session.permissions,"ExecutiveKPIs","view")
        enforce_permission(session.permissions,"Reports","view")
        if kpi_svc.sales.is_demo:raise HTTPException(status_code=409,detail="التقييم يتطلب SQL.")
        try:return valuation_history(kpi_svc.store,store_id,date_from,date_to,limit)
        except ValueError as exc:raise HTTPException(status_code=400,detail=str(exc))
        except KeyError:raise HTTPException(status_code=404,detail="المخزن غير متاح.")
        except Exception:raise HTTPException(status_code=500,detail="تعذر قراءة سجل التقييم.")

    @router.get("/export-excel")
    def api_export_executive_excel(
        year: Optional[int] = Query(default=None),
        branch_id: Optional[int] = Query(default=None),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "ExecutiveKPIs", "view")
        enforce_permission(session.permissions, "ExecutiveKPIs", "print")
        try:
            dash = kpi_svc.get_executive_dashboard(year=year, branch_id=branch_id)
            xlsx = kpi_svc.export_boardroom_excel(dash)
        except Exception:
            raise HTTPException(status_code=500, detail="تعذّر تجهيز التقرير التنفيذي دون نتيجة مؤكدة.")
        return Response(
            content=xlsx,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": build_content_disposition("attachment", f"Executive_KPIs_{dash['year']}.xlsx")},
        )

    return router
