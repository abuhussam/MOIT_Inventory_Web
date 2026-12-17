"""FastAPI router for Phase 5: FinalDMS Archive, Archive Reports & Security Groups."""
from __future__ import annotations

import base64
import hashlib
import hmac
import time
from typing import Callable, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from .decimal_route import FinancialInput, DecimalJSONRoute
from pydantic import Field

from .archive_store import ArchiveDmsService
from .archive_acl import ArchiveACL
from .permissions import enforce_permission, has_permission
from .policies_store import PolicyDisabledError
from .security import build_content_disposition


class CreateFolderPayload(FinancialInput):
    folder_name: str = Field(..., min_length=1, max_length=200)
    parent_folder_id: Optional[int] = None
    password: Optional[str] = None


class UnlockPayload(FinancialInput):
    password: str = ""


class SaveDocumentPayload(FinancialInput):
    title: str = Field(..., min_length=1, max_length=300)
    document_type: str = "وثيقة رسمية"
    reference_no: str = ""
    document_date: Optional[str] = None
    entity_name: str = ""
    confidentiality: str = "عادي"
    folder_id: int = 1
    notes: str = ""
    password: Optional[str] = None
    file_name: str = Field(..., min_length=1, max_length=260)
    content_base64: str = Field(..., min_length=1, max_length=4 * ((25 * 1024 * 1024 + 2) // 3))


class CreateGroupPayload(FinancialInput):
    group_name: str = Field(..., min_length=2, max_length=150)
    description: str = ""


class MoveDocumentPayload(FinancialInput):
    folder_id: int


class SetPasswordPayload(FinancialInput):
    password: Optional[str] = None


class FolderGroupPermPayload(FinancialInput):
    group_id: int
    can_view: bool = True
    can_upload: bool = False
    can_delete: bool = False


class GroupMemberPayload(FinancialInput):
    user_id: int


def _map_archive_err(exc: Exception) -> HTTPException:
    if isinstance(exc, PermissionError):
        return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    if isinstance(exc, KeyError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc).strip("'\""))
    if isinstance(exc, ValueError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="تعذر تنفيذ عملية الأرشيف.")


def build_archive_router(archive_svc: ArchiveDmsService, get_current_session: Callable, policies_svc=None) -> APIRouter:
    router = APIRouter(route_class=DecimalJSONRoute, prefix="/api/archive", tags=["ArchiveDMS"])

    @router.get("/folders")
    def api_list_folders(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Archive", "view")
        return {"items": archive_svc.list_folders_for_actor(session.user_id)}

    @router.post("/folders")
    def api_create_folder(body: CreateFolderPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Archive", "add")
        if policies_svc:
            try: policies_svc.assert_module_enabled("mod_dms_archive")
            except PolicyDisabledError as exc: raise HTTPException(status_code=403, detail=str(exc))
        try:
            return {"ok": True, "item": archive_svc.create_folder(body.folder_name, body.parent_folder_id, body.password, session.user_id)}
        except Exception as exc:
            raise _map_archive_err(exc)

    @router.post("/folders/{folder_id}/unlock")
    def api_unlock_folder(folder_id: int, body: UnlockPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Archive", "view")
        try:
            ArchiveACL(archive_svc.store, session.user_id).require_folder(folder_id, "folder")
            ok = archive_svc.verify_folder_unlock(folder_id, body.password)
            if not ok:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="كلمة مرور المجلد غير صحيحة.")
            return {"ok": True}
        except HTTPException:
            raise
        except Exception as exc:
            raise _map_archive_err(exc)

    @router.get("/documents")
    def api_list_documents(
        folder_id: Optional[int] = Query(default=None),
        search: str = "",
        confidentiality: str = "",
        page: Optional[int] = Query(default=None, ge=1),
        page_size: int = Query(default=25, ge=1, le=500),
        session=Depends(get_current_session),
    ):
        enforce_permission(session.permissions, "Archive", "view")
        can_secret = has_permission(session.permissions, "ArchiveSecret", "view")
        if page is not None:
            acl = ArchiveACL(archive_svc.store, session.user_id) if archive_svc.is_demo else None
            try:
                res = archive_svc.list_documents_paged(
                    folder_id=folder_id, search=search, confidentiality=confidentiality,
                    can_view_secret=can_secret, page=page, page_size=page_size, acl=acl, actor_id=session.user_id,
                )
            except Exception as exc:
                raise _map_archive_err(exc)
            return {"can_view_secret": can_secret, **res}
        acl = ArchiveACL(archive_svc.store, session.user_id)
        rows = archive_svc.list_documents(folder_id=folder_id, search=search, confidentiality=confidentiality, can_view_secret=can_secret, acl=acl)
        return {
            "can_view_secret": can_secret,
            "items": rows,
            "total_count": len(rows),
            "page": 1,
            "page_size": len(rows) or page_size,
            "total_pages": 1,
        }

    @router.post("/documents")
    def api_save_document(body: SaveDocumentPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Archive", "add")
        if policies_svc:
            try: policies_svc.assert_module_enabled("mod_dms_archive")
            except PolicyDisabledError as exc: raise HTTPException(status_code=403, detail=str(exc))
        try:
            raw = base64.b64decode(body.content_base64, validate=True)
            if len(raw) > 25 * 1024 * 1024:
                raise ValueError("الحد الأقصى لحجم الوثيقة المؤرشفة هو 25 ميجابايت.")
            item = archive_svc.save_document(body.dict(exclude={"file_name", "content_base64"}), body.file_name, raw, session.user_id)
            return {"ok": True, "item": item}
        except Exception as exc:
            raise _map_archive_err(exc)

    def grant_signature(request, file_id, version, expires):
        settings = request.app.state.settings
        token = request.cookies.get(settings.cookie_name) or request.headers.get("authorization", "")
        payload = f"archive/{file_id}/{expires}/{version}/{hashlib.sha256(token.encode()).hexdigest()}"
        key = request.app.state.security_state.signing_secret.encode()
        return hmac.new(key, payload.encode(), hashlib.sha256).hexdigest()

    @router.post("/files/{file_id}/unlock")
    def authorize_file(file_id: int, body: UnlockPayload, request: Request, response: Response,
                       session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Archive", "view")
        try:
            version = archive_svc.get_document_file(
                file_id, body.password, has_permission(session.permissions, "ArchiveSecret", "view"),
                session.user_id, authorize_only=True,
            )
        except Exception as exc:
            raise _map_archive_err(exc)
        expires = int(time.time()) + 120
        signature = grant_signature(request, file_id, version, expires)
        response.set_cookie("archive_grant", f"{expires}.{signature}", max_age=120,
                            path=f"/api/archive/files/{file_id}", httponly=True, samesite="strict",
                            secure=request.app.state.settings.cookie_secure or request.url.scheme == "https")
        response.headers["Cache-Control"] = "no-store"
        return {"ok": True}

    @router.get("/files/{file_id}")
    def api_stream_file(file_id: int, request: Request, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Archive", "view")
        can_secret = has_permission(session.permissions, "ArchiveSecret", "view")
        try:
            if "password" in request.query_params:
                raise ValueError("استخدم نافذة فتح الوثيقة لإرسال كلمة المرور بأمان.")
            def valid_grant(version):
                stamp, _, signature = request.cookies.get("archive_grant", "").partition(".")
                if not stamp.isascii() or not stamp.isdigit() or len(stamp) > 12:
                    return False
                return int(time.time()) < int(stamp) and hmac.compare_digest(
                    signature.encode(), grant_signature(request, file_id, version, int(stamp)).encode())
            fname, mime, raw = archive_svc.get_document_file(file_id, "", can_secret, session.user_id, grant=valid_grant)
            etag = hashlib.sha256(raw).hexdigest()[:16]
            return Response(
                content=raw,
                media_type=mime,
                headers={
                    "Content-Disposition": build_content_disposition("inline" if mime in ("application/pdf","image/jpeg","image/png","image/gif","image/webp") else "attachment", fname),
                    **({"Content-Security-Policy": "sandbox; default-src 'none'; img-src data:; style-src 'unsafe-inline'"}
                       if mime != "application/pdf" else {}),
                    "X-Content-Type-Options": "nosniff",
                    "ETag": f'"{etag}"',
                    "Cache-Control": "private, no-store",
                },
            )
        except Exception as exc:
            raise _map_archive_err(exc)

    @router.put("/documents/{document_id}/move")
    def api_move_document(document_id: int, body: MoveDocumentPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Archive", "edit")
        try:
            archive_svc.move_document(document_id, body.folder_id, session.user_id)
            return {"ok": True}
        except Exception as exc:
            raise _map_archive_err(exc)

    @router.put("/documents/{document_id}/password")
    def api_set_document_password(document_id: int, body: SetPasswordPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Archive", "edit")
        try:
            prot = archive_svc.set_document_password(document_id, body.password, session.user_id)
            return {"ok": True, "is_protected": prot}
        except Exception as exc:
            raise _map_archive_err(exc)

    @router.put("/folders/{folder_id}/password")
    def api_set_folder_password(folder_id: int, body: SetPasswordPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Archive", "edit")
        try:
            prot = archive_svc.set_folder_password(folder_id, body.password, session.user_id)
            return {"ok": True, "is_protected": prot}
        except Exception as exc:
            raise _map_archive_err(exc)

    @router.get("/folders/{folder_id}/permissions")
    def api_list_folder_perms(folder_id: int, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "ArchiveSecurityGroups", "view")
        return {"items": archive_svc.list_folder_group_permissions(folder_id)}

    @router.post("/folders/{folder_id}/permissions")
    def api_save_folder_perm(folder_id: int, body: FolderGroupPermPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "ArchiveSecurityGroups", "edit")
        archive_svc.save_folder_group_permission(folder_id, body.group_id, body.can_view, body.can_upload, body.can_delete, session.user_id)
        return {"ok": True}

    @router.delete("/documents/{document_id}")
    def api_delete_document(document_id: int, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "Archive", "delete")
        can_del_secret = has_permission(session.permissions, "ArchiveSecret", "delete")
        try:
            archive_svc.delete_document(document_id, can_del_secret, session.user_id)
            return {"ok": True}
        except Exception as exc:
            raise _map_archive_err(exc)

    @router.get("/reports")
    def api_archive_reports(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "ArchiveReports", "view")
        can_secret = has_permission(session.permissions, "ArchiveSecret", "view")
        return archive_svc.get_archive_reports(can_view_secret=can_secret, acl=ArchiveACL(archive_svc.store, session.user_id))

    @router.get("/security-groups")
    def api_list_groups(session=Depends(get_current_session)):
        enforce_permission(session.permissions, "ArchiveSecurityGroups", "view")
        return {"items": archive_svc.list_security_groups()}

    @router.post("/security-groups")
    def api_create_group(body: CreateGroupPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "ArchiveSecurityGroups", "add")
        try:
            return {"ok": True, "item": archive_svc.save_security_group(body.group_name, body.description, session.user_id)}
        except Exception as exc:
            raise _map_archive_err(exc)

    @router.post("/security-groups/{group_id}/members")
    def api_add_member(group_id: int, body: GroupMemberPayload, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "ArchiveSecurityGroups", "edit")
        archive_svc.set_group_member(group_id, body.user_id, True, session.user_id)
        return {"ok": True}

    @router.delete("/security-groups/{group_id}/members/{user_id}")
    def api_remove_member(group_id: int, user_id: int, session=Depends(get_current_session)):
        enforce_permission(session.permissions, "ArchiveSecurityGroups", "delete")
        archive_svc.set_group_member(group_id, user_id, False, session.user_id)
        return {"ok": True}

    return router
