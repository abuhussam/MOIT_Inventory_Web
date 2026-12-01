"""FastAPI Router for Smart Bulk Import Studio (v12.0).

Endpoints:
  - GET  /api/import/template/{entity}
  - POST /api/import/preview/{entity}
  - POST /api/import/commit/{entity}
  - POST /api/import/errors-xlsx
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel

from .import_store import BulkImportService, ENTITY_SPECS, MAX_IMPORT_BYTES, resolve_entity_key
from .permissions import enforce_permission, has_permission
from .security import build_content_disposition


class ErrorsXlsxPayload(BaseModel):
    entity: str
    error_rows: List[Dict[str, Any]] = []


def _enforce_entity_perm(session: Any, ekey: str, action: str) -> None:
    spec = ENTITY_SPECS[ekey]
    primary = spec["screen"]
    fallback = spec.get("fallback_screen")
    if has_permission(session.permissions, primary, action):
        return
    if fallback and has_permission(session.permissions, fallback, action):
        return
    enforce_permission(session.permissions, primary, action)


def build_import_router(
    import_svc: BulkImportService,
    get_current_session: Callable,
    search_svc: Any = None,
) -> APIRouter:
    router = APIRouter(prefix="/api/import", tags=["bulk-import"])

    @router.get("/template/{entity}")
    def api_import_template(entity: str, session=Depends(get_current_session)):
        try:
            ekey = resolve_entity_key(entity)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        _enforce_entity_perm(session, ekey, "add")
        try:
            xlsx_bytes, filename = import_svc.build_template_xlsx(ekey)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return Response(
            content=xlsx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": build_content_disposition("attachment", filename)},
        )

    @router.post("/preview/{entity}")
    async def api_import_preview(
        entity: str,
        file: UploadFile = File(...),
        duplicate_mode: str = Form("skip"),
        session=Depends(get_current_session),
    ):
        try:
            ekey = resolve_entity_key(entity)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        _enforce_entity_perm(session, ekey, "add")
        if (duplicate_mode or "skip").strip().lower() == "update":
            _enforce_entity_perm(session, ekey, "edit")

        fname = (file.filename or "").lower()
        if fname and not fname.endswith(".xlsx"):
            raise HTTPException(status_code=400, detail="يُقبل فقط ملفات Excel الحديثة بامتداد (.xlsx).")

        raw = await file.read(MAX_IMPORT_BYTES + 1)
        if len(raw) > MAX_IMPORT_BYTES:
            raise HTTPException(status_code=400, detail="حجم الملف يتجاوز الحد الأقصى المسموح به (10 ميجابايت).")

        try:
            res = import_svc.preview_import(ekey, raw, duplicate_mode=duplicate_mode)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        # Strip internal fields before JSON serialization
        def _clean_row(r: Dict[str, Any]) -> Dict[str, Any]:
            return {
                "row_num": r["row_num"],
                "status": r["status"],
                "reason": r["reason"],
                "data": r["data"],
            }

        return {
            "entity": res["entity"],
            "entity_label": res["entity_label"],
            "duplicate_mode": res["duplicate_mode"],
            "total_rows": res["total_rows"],
            "summary": res["summary"],
            "can_commit": res["can_commit"],
            "truncated": res["truncated"],
            "columns": res["columns"],
            "rows": [_clean_row(r) for r in res["rows"]],
            "error_rows": [_clean_row(r) for r in res["error_rows"]],
        }

    @router.post("/commit/{entity}")
    async def api_import_commit(
        entity: str,
        file: UploadFile = File(...),
        duplicate_mode: str = Form("skip"),
        session=Depends(get_current_session),
    ):
        try:
            ekey = resolve_entity_key(entity)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        _enforce_entity_perm(session, ekey, "add")
        if (duplicate_mode or "skip").strip().lower() == "update":
            _enforce_entity_perm(session, ekey, "edit")

        fname = (file.filename or "").lower()
        if fname and not fname.endswith(".xlsx"):
            raise HTTPException(status_code=400, detail="يُقبل فقط ملفات Excel الحديثة بامتداد (.xlsx).")

        raw = await file.read(MAX_IMPORT_BYTES + 1)
        if len(raw) > MAX_IMPORT_BYTES:
            raise HTTPException(status_code=400, detail="حجم الملف يتجاوز الحد الأقصى المسموح به (10 ميجابايت).")

        try:
            result = import_svc.commit_import(
                ekey,
                raw,
                duplicate_mode=duplicate_mode,
                actor_id=session.user_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail="تعذّر إتمام الحفظ الذري للدفعة؛ تم التراجع الكامل دون تعديل أي بيانات.",
            ) from exc

        if search_svc is not None and hasattr(search_svc, "invalidate_all"):
            search_svc.invalidate_all()
        return result

    @router.post("/errors-xlsx")
    def api_import_errors_xlsx(body: ErrorsXlsxPayload, session=Depends(get_current_session)):
        try:
            ekey = resolve_entity_key(body.entity)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        _enforce_entity_perm(session, ekey, "add")
        try:
            xlsx_bytes, filename = import_svc.build_errors_xlsx(ekey, body.error_rows)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return Response(
            content=xlsx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": build_content_disposition("attachment", filename)},
        )

    return router
