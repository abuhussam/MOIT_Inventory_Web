"""Authentication, Dashboard, and Health API routers + FastAPI app factory."""
from __future__ import annotations

import datetime as dt
import mimetypes
import hashlib

mimetypes.add_type('application/javascript', '.js')
mimetypes.add_type('text/css', '.css')
mimetypes.add_type('application/manifest+json', '.json')
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .config import AppSettings, BASE_DIR, SecurityStateStore, load_settings
from .db_bootstrap import ensure_database_initialized
from .db import DataStore, DemoDataStore, SqlServerDataStore
from .master_store import MasterDataService
from .permissions import SCREEN_CATALOG, build_navigation_menu, enforce_permission, has_permission
from .ops_store import OperationsService
from .routes_master import build_master_router
from .reports_store import ReportsService
from .routes_ops import build_ops_router
from .archive_store import ArchiveDmsService
from .backup_store import BackupRestoreService, build_backup_router
from .routes_archive import build_archive_router
from .routes_reports import build_reports_router
from .alerts_store import AlertsService
from .routes_alerts import build_alerts_router
from .audit_store import AuditService
from .routes_audit import build_audit_router
from .import_store import BulkImportService
from .routes_import import build_import_router
from .accounting_store import AccountingCoreService
from .policies_store import SystemPoliciesService
from .routes_policies import build_policies_router
from .routes_vat import build_vat_router
from .routes_returns import build_returns_router
from .routes_assets import build_assets_router
from .routes_approvals import build_approvals_router
from .approvals_store import ApprovalsAndGuideService
from .assets_store import FixedAssetsService
from .returns_store import PartialReturnsService
from .vat_engine import VatReportService
from .routes_accounting import build_accounting_router
from .gl_store import GeneralLedgerService
from .treasury_store import TreasuryService
from .purchasing_store import PurchasingService
from .sales_store import SalesService
from .fin_reports_store import FinancialReportsService
from .closing_store import FiscalClosingService
from .kpi_store import ExecutiveKPIService
from .routes_gl import build_gl_router
from .routes_treasury import build_treasury_router
from .routes_purchasing import build_purchasing_router
from .routes_sales import build_sales_router
from .routes_fin_reports import build_fin_reports_router
from .routes_closing import build_closing_router
from .routes_kpi import build_kpi_router
from .posting_profiles_store import PostingProfilesService
from .routes_posting_profiles import build_posting_profiles_router
from .search_engine import TurboSearchService
from .security import (
    create_user_password_hash,
    decode_and_verify_token,
    issue_session_token,
    validate_password_policy,
    verify_user_password,
)


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=1, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=4, max_length=128)


class SessionContext(BaseModel):
    user_id: int
    username: str
    full_name: str
    token_version: int
    permissions: Dict[str, Dict[str, Any]]
    scoped_store_ids: Optional[tuple[int,...]] = None
    scoped_branch_ids: Optional[tuple[int,...]] = None



from .login_guard import LoginGuard
from .body_limit import AttachmentBodyLimit
from .security import request_origin_allowed
from starlette.middleware.trustedhost import TrustedHostMiddleware

def _is_https_request(request: Request, cfg_secure: bool) -> bool:
    if cfg_secure:
        return True
    return str(request.url.scheme).lower() == "https"


def create_app(
    settings: Optional[AppSettings] = None,
    store: Optional[DataStore] = None,
    security_state: Optional[SecurityStateStore] = None,
) -> FastAPI:
    cfg = settings or load_settings()
    from .record_scope import compile_grants, enforce_record_scope
    if cfg.mode not in ("demo", "sqlserver"):
        raise ValueError("وضع التشغيل غير معروف. تحقق من الإعدادات.")
    record_grants = compile_grants(cfg.record_scope_pilot)
    schema_ready = True
    if cfg.mode == "sqlserver":
        try:
            ensure_database_initialized(cfg)
        except Exception as _boot_exc:
            schema_ready = False
            import logging as _log
            _log.getLogger("inventory.main").warning("تعذّر التهيئة التلقائية لقاعدة البيانات عند الإقلاع: %s", _boot_exc)
    # Old signing keys were shared between Demo and live databases.
    # Fresh per-target state invalidates old sessions without dropping any records.
    scope = "demo" if cfg.mode == "demo" else "sql-" + hashlib.sha256(
        (cfg.sql.server + "\0" + cfg.sql.database).encode("utf-8")
    ).hexdigest()
    state = security_state or SecurityStateStore(BASE_DIR / f"runtime_security_state-{scope}.json")
    data_store: DataStore = store or (DemoDataStore() if cfg.mode == "demo" else SqlServerDataStore(cfg))

    login_limiter = LoginGuard(None if cfg.mode == "demo" else state.state_path.with_suffix(".login.sqlite3"))
    app = FastAPI(
        title=cfg.app_name,
        version=__version__,
        docs_url="/api/docs",
        redoc_url=None,
    )
    app.state.schema_ready = schema_ready
    app.state.settings = cfg
    app.state.store = data_store
    app.state.security_state = state
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(AttachmentBodyLimit)
    if cfg.allowed_hosts:
        app.add_middleware(TrustedHostMiddleware,allowed_hosts=list(cfg.allowed_hosts),www_redirect=False)

    static_dir = BASE_DIR / "static"
    # A content fingerprint changes even when a candidate version is rebuilt.
    digest = hashlib.sha256()
    for asset in sorted(static_dir.rglob("*")):
        if asset.is_file():
            digest.update(asset.relative_to(static_dir).as_posix().encode())
            digest.update(b"\0")
            digest.update(hashlib.sha256(asset.read_bytes()).digest())
    asset_version = f"{__version__}-{digest.hexdigest()[:16]}"

    def serve_html(name):
        source = (static_dir / name).read_text(encoding="utf-8")
        source = source.replace("__ASSET_VERSION__", asset_version)
        return HTMLResponse(source, headers={"Cache-Control": "no-store"})

    _EN_HTTP_AR = {
        "not found": "المسار أو السجل المطلوب غير موجود.",
        "method not allowed": "طريقة الطلب غير مسموح بها لهذا المسار.",
        "forbidden": "ليس لديك صلاحية تنفيذ هذا الإجراء.",
        "unauthorized": "يرجى تسجيل الدخول أولاً.",
        "internal server error": "حدث خطأ غير متوقع في الخادم.",
    }

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException):
        raw = str(exc.detail or "").strip()
        msg = (_EN_HTTP_AR["internal server error"] if exc.status_code >= 500
               else _EN_HTTP_AR.get(raw.lower(), raw or "تعذر تنفيذ الطلب."))
        return JSONResponse(status_code=exc.status_code, content={"detail": msg})

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError):
        errs = exc.errors() or []
        fields = []
        for e in errs[:3]:
            loc = [str(x) for x in e.get("loc", []) if str(x) not in ("body", "query", "path")]
            if loc:
                fields.append(".".join(loc))
        f_txt = f" ({'، '.join(fields)})" if fields else ""
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"detail": f"يرجى التحقق من صحة البيانات المدخلة في الحقول المطلوبة{f_txt}."},
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "حدث خطأ غير متوقع في الخادم أثناء تنفيذ العملية. يرجى المحاولة مرة أخرى."},
        )

    @app.exception_handler(ValueError)
    async def value_error_handler(request: Request, exc: ValueError):
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"detail": str(exc)})

    @app.exception_handler(KeyError)
    async def key_error_handler(request: Request, exc: KeyError):
        msg = str(exc.args[0]) if exc.args else "السجل المطلوب غير موجود."
        return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": msg})

    @app.exception_handler(PermissionError)
    async def permission_error_handler(request: Request, exc: PermissionError):
        return JSONResponse(status_code=status.HTTP_403_FORBIDDEN, content={"detail": str(exc)})

    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next):
        if not app.state.schema_ready and request.url.path.startswith("/api/"):
            return JSONResponse(status_code=503, content={"status": "degraded", "schema_ready": False, "detail": "تعذّر التحقق من مخطط قاعدة البيانات. راجع الإعداد ثم أعد تشغيل الخادم."})
        # OWASP CSRF Defense-in-Depth: verify Origin/Referer host match on state-changing API calls
        if request.method in ("POST", "PUT", "DELETE", "PATCH") and request.url.path.startswith("/api/"):
            origin = (request.headers.get("origin") or "").strip()
            referer = (request.headers.get("referer") or "").strip()
            req_host = (request.headers.get("host") or "").strip().lower()
            if not request_origin_allowed(origin,referer,req_host,
                                          "https" if cfg.cookie_secure else request.url.scheme,
                                          request.headers.get("sec-fetch-site","")):
                return JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={"detail":"تم رفض الطلب لأسباب أمنية (تحقق CSRF لمصدر الطلب)."},
                    headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","X-Frame-Options":"SAMEORIGIN","Referrer-Policy":"same-origin"},
                )
        response = await call_next(request)
        path_l = request.url.path.lower()
        if path_l.endswith(".js"):
            response.headers["content-type"] = "application/javascript; charset=utf-8"
            response.headers["cache-control"] = "no-cache"
        elif path_l.endswith(".css"):
            response.headers["content-type"] = "text/css; charset=utf-8"
            response.headers["cache-control"] = "no-cache"
        if path_l.startswith("/api/") or path_l in ("/", "/login", "/manifest.json", "/sw.js") or path_l.endswith(".html"):
            response.headers["cache-control"] = "no-store"
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        if request.method in ("POST", "PUT", "DELETE", "PATCH") and response.status_code < 400:
            tsvc = getattr(app.state, "turbo_search", None)
            if tsvc is not None:
                tsvc.invalidate_all()
        return response

    def get_current_session(request: Request) -> SessionContext:
        return _read_session(request, items_only=False)

    def get_current_session_items(request: Request) -> SessionContext:
        # Separate dependency, never a client-controlled FastAPI parameter.
        return _read_session(request, items_only=True)

    def _read_session(request: Request, *, items_only: bool) -> SessionContext:
        token = request.cookies.get(cfg.cookie_name)
        if not token:
            auth_header = request.headers.get("Authorization", "")
            if auth_header.lower().startswith("bearer "):
                token = auth_header[7:].strip()
        if not token:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="يرجى تسجيل الدخول أولاً.")

        payload, expected_ver = state.read_verified_session(token)
        if not payload:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="انتهت صلاحية الجلسة أو أنها غير صالحة.")

        user_id = int(payload.get("sub", 0))
        if int(payload.get("ver", -1)) != expected_ver:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="تم إبطال الجلسة بعد تحديث بيانات الأمان.")

        if isinstance(data_store, SqlServerDataStore):
            user, perms = data_store.read_session_permissions(user_id, items_only=items_only)
        else:
            user = data_store.get_active_user_by_id(user_id)
            perms = None
        if not user:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="الحساب غير نشط أو غير موجود.")

        enforce_record_scope(record_grants, user, request)
        if perms is None:
            perms = data_store.get_user_permissions(user_id)
        return SessionContext(
            user_id=user["user_id"],
            username=user["username"],
            full_name=user["full_name"],
            token_version=expected_ver,
            permissions=perms,
            scoped_store_ids=tuple(sorted(record_grants[user_id].store_ids)) if user_id in record_grants else None,
            scoped_branch_ids=tuple(sorted(record_grants[user_id].branch_ids)) if user_id in record_grants else None,
        )

    @app.get("/api/health")
    def api_health() -> Dict[str, Any]:
        db_health = data_store.health_check()
        return {
            "status": "ok" if db_health.get("ok") else "degraded",
            "version": __version__,
            "release_checkpoint": f"v{__version__}",
            "asset_version": asset_version,
            "schema_ready": app.state.schema_ready,
            "app_name": cfg.app_name,
            "org_name": cfg.org_name,
            "server_time": dt.datetime.now().isoformat(timespec="seconds"),
            "database": {"ok": bool(db_health.get("ok")), "mode": cfg.mode,
                         "state_ar": "متصل وجاهز" if db_health.get("ok") else "خطأ اتصال بقاعدة البيانات"},
            "engine_states": {
                "auth_pbkdf2_sha1": "غير مفحوص",
                "rbac_21_screens": "غير مفحوص",
                "rbac_40_screens": "غير مفحوص",
                "erp_8_phases_complete": "غير مفحوص",
                "sql_scripts_001_to_013": "غير مفحوص",
                "sql_scripts_001_to_014": "غير مفحوص",
                "advanced_groups_v17": "غير مفحوص",
                "audit_logger": "غير مفحوص",
                "dashboard_telemetry": "غير مفحوص" if db_health.get("ok") else "متوقف",
                "master_data_phase2": "غير مفحوص" if db_health.get("ok") else "متوقف",
                "operations_phase3": "غير مفحوص" if db_health.get("ok") else "متوقف",
                "reports_phase4": "غير مفحوص" if db_health.get("ok") else "متوقف",
                "archive_dms_phase5": "غير مفحوص" if db_health.get("ok") else "متوقف",
                "backup_restore_phase5": "غير مفحوص" if db_health.get("ok") else "متوقف",
                "alerts_audit_qr_p3": "غير مفحوص" if db_health.get("ok") else "متوقف",
                "turbo_search_v71": "غير مفحوص",
            },
        }

    @app.post("/api/auth/login")
    def api_login(body: LoginRequest, response: Response, request: Request) -> Dict[str, Any]:
        client_ip = request.client.host if request.client else "local"
        reservation = login_limiter.begin(body.username, client_ip, wait_seconds=2)
        if reservation is None:
            data_store.write_audit_log("Users", 0, "LOGIN_LOCKED", f"حظر مؤقت لتكرار محاولات الدخول الفاشلة ({body.username}) من {client_ip}", None)
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="تم تجاوز الحد الأقصى لمحاولات الدخول الفاشلة (5 محاولات). يرجى المحاولة بعد 15 دقيقة.",
            )

        user = data_store.get_active_user_by_username(body.username)
        if not user:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="اسم المستخدم أو كلمة المرور غير صحيحة.")

        is_valid, needs_upgrade = verify_user_password(
            body.password, user["password_hash"], user["password_salt"]
        )
        if not is_valid:
            data_store.write_audit_log("Users", user["user_id"], "LOGIN_FAILED", f"محاولة دخول فاشلة للمستخدم {user['username']}", None)
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="اسم المستخدم أو كلمة المرور غير صحيحة.")
        login_limiter.succeed(reservation)

        # Demo seeds are intentionally inexpensive; real accounts migrate on successful login.
        needs_upgrade = needs_upgrade and (cfg.mode != "demo" or not user["password_salt"])
        if needs_upgrade:
            new_hash, new_salt = create_user_password_hash(body.password)
            if not data_store.update_user_password(user["user_id"], new_hash, new_salt):
                raise HTTPException(status_code=503, detail="تعذر تحديث حماية الحساب.")
            data_store.write_audit_log("Users", user["user_id"], "PASSWORD_UPGRADED", "ترقية تلقائية لتشفير كلمة المرور إلى PBKDF2-SHA256", user["user_id"])

        ver = state.get_token_version(user["user_id"])
        token = issue_session_token(
            user_id=user["user_id"],
            username=user["username"],
            full_name=user["full_name"],
            token_version=ver,
            signing_secret=state.signing_secret,
            ttl_seconds=cfg.session_ttl_hours * 3600,
        )

        response.set_cookie(
            key=cfg.cookie_name,
            value=token,
            httponly=True,
            samesite="lax",
            secure=_is_https_request(request, cfg.cookie_secure),
            max_age=cfg.session_ttl_hours * 3600,
            path="/",
        )
        data_store.write_audit_log("Users", user["user_id"], "LOGIN", f"تسجيل دخول ويب ناجح: {user['username']}", user["user_id"])
        perms = data_store.get_user_permissions(user["user_id"])
        return {
            "ok": True,
            "user": {
                "user_id": user["user_id"],
                "username": user["username"],
                "full_name": user["full_name"],
            },
            "upgraded_legacy_password": needs_upgrade,
            "navigation": build_navigation_menu(perms),
            "permissions": perms,
        }

    @app.post("/api/auth/logout")
    def api_logout(response: Response, request: Request) -> Dict[str, Any]:
        token = request.cookies.get(cfg.cookie_name)
        if not token:
            auth = request.headers.get("Authorization", "")
            if auth.lower().startswith("bearer "):
                token = auth[7:].strip()
        if token:
            payload = decode_and_verify_token(token, state.signing_secret)
            if payload:
                state.revoke_session(str(payload.get("jti") or ""), int(payload["exp"]))
                uid = int(payload.get("sub", 0))
                data_store.write_audit_log("Users", uid, "LOGOUT", "تسجيل خروج من واجهة الويب", uid)
        response.delete_cookie(cfg.cookie_name, path="/")
        return {"ok": True}

    @app.get("/api/auth/me")
    def api_me(session: SessionContext = Depends(get_current_session)) -> Dict[str, Any]:
        return {
            "user": {
                "user_id": session.user_id,
                "username": session.username,
                "full_name": session.full_name,
            },
            "app_name": cfg.app_name,
            "org_name": cfg.org_name,
            "mode": cfg.mode,
            "navigation": build_navigation_menu(session.permissions),
            "permissions": session.permissions,
        }

    @app.post("/api/auth/change-password")
    def api_change_password(
        body: ChangePasswordRequest,
        request: Request,
        response: Response,
        session: SessionContext = Depends(get_current_session),
    ) -> Dict[str, Any]:
        user = data_store.get_active_user_by_id(session.user_id)
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="المستخدم غير موجود.")

        ok, _ = verify_user_password(body.current_password, user["password_hash"], user["password_salt"])
        if not ok:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="كلمة المرور الحالية غير صحيحة.")

        try:
            validate_password_policy(body.new_password, minimum=4 if cfg.mode == "demo" else 12)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

        new_hash, new_salt = create_user_password_hash(body.new_password)
        if not data_store.update_user_password(session.user_id, new_hash, new_salt):
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="تعذر تحديث كلمة المرور.")

        # Revoke all previous sessions by bumping token_version and issue fresh session cookie
        new_ver = state.bump_token_version(session.user_id)
        new_token = issue_session_token(
            user_id=session.user_id,
            username=session.username,
            full_name=session.full_name,
            token_version=new_ver,
            signing_secret=state.signing_secret,
            ttl_seconds=cfg.session_ttl_hours * 3600,
        )
        response.set_cookie(
            key=cfg.cookie_name,
            value=new_token,
            httponly=True,
            samesite="lax",
            secure=_is_https_request(request, cfg.cookie_secure),
            max_age=cfg.session_ttl_hours * 3600,
            path="/",
        )
        data_store.write_audit_log("Users", session.user_id, "CHANGE_PASSWORD", "تغيير كلمة المرور وإبطال الجلسات السابقة", session.user_id)
        return {"ok": True, "message": "تم تحديث كلمة المرور بنجاح وإبطال الجلسات السابقة."}

    @app.get("/api/dashboard/stats")
    def api_dashboard_stats(
        year: Optional[int] = Query(default=None, ge=2000, le=2100),
        month: Optional[int] = Query(default=None, ge=1, le=12),
        session: SessionContext = Depends(get_current_session),
    ) -> Dict[str, Any]:
        enforce_permission(session.permissions, "Dashboard", "view")
        stats = data_store.get_dashboard_stats(year=year, month=month)
        return {
            "ok": True,
            "stats": stats,
            "recent_audit": data_store.get_recent_audit_logs(limit=6) if has_permission(session.permissions, "AuditLog", "view") else [],
        }

    @app.get("/api/system/screens")
    def api_system_screens(session: SessionContext = Depends(get_current_session)) -> Dict[str, Any]:
        enforce_permission(session.permissions, "Users", "view")
        return {
            "count": len(SCREEN_CATALOG),
            "screens": [
                {
                    "screen_name": s.screen_name,
                    "title_ar": s.title_ar,
                    "group_ar": s.group_ar,
                    "phase": s.phase,
                    "nav_visible": s.nav_visible,
                }
                for s in SCREEN_CATALOG
            ],
        }

    master_svc = MasterDataService(data_store)
    app.state.master_svc = master_svc
    policies_svc = SystemPoliciesService(data_store)
    app.include_router(build_master_router(master_svc, state, get_current_session, get_current_session_items))
    ops_svc = OperationsService(data_store, master_svc)
    app.state.ops_svc = ops_svc
    app.include_router(build_ops_router(ops_svc, get_current_session))
    reports_svc = ReportsService(data_store, master_svc, ops_svc)
    app.state.reports_svc = reports_svc
    app.include_router(build_reports_router(reports_svc, get_current_session))
    archive_svc = ArchiveDmsService(data_store)
    app.state.archive_svc = archive_svc
    app.include_router(build_archive_router(archive_svc, get_current_session, policies_svc=policies_svc))
    backup_svc = BackupRestoreService(cfg, data_store)
    app.state.backup_svc = backup_svc
    app.include_router(build_backup_router(backup_svc, get_current_session))
    alerts_svc = AlertsService(data_store, reports_svc, ops_svc)
    app.state.alerts_svc = alerts_svc
    app.include_router(build_alerts_router(alerts_svc, get_current_session))
    audit_svc = AuditService(data_store)
    app.state.audit_svc = audit_svc
    app.include_router(build_audit_router(audit_svc, get_current_session))
    turbo_svc = TurboSearchService(master_svc, ops_svc, archive_svc)
    app.state.turbo_search = turbo_svc
    acct_svc = AccountingCoreService(data_store)
    app.state.acct_svc = acct_svc
    app.include_router(build_policies_router(policies_svc, get_current_session))
    app.include_router(build_accounting_router(acct_svc, get_current_session, policies_svc=policies_svc))
    gl_svc = GeneralLedgerService(data_store, acct_svc)
    app.state.gl_svc = gl_svc
    approvals_svc = ApprovalsAndGuideService(data_store, gl_svc, policies_svc)
    app.state.approvals_svc = approvals_svc
    app.include_router(build_gl_router(gl_svc, get_current_session, approvals_svc=approvals_svc))
    app.include_router(build_approvals_router(approvals_svc, get_current_session))
    treasury_svc = TreasuryService(data_store, acct_svc, gl_svc)
    app.state.treasury_svc = treasury_svc
    treasury_svc.attach_approvals(approvals_svc)
    approvals_svc.attach_treasury(treasury_svc)
    app.include_router(build_treasury_router(treasury_svc, get_current_session, policies_svc=policies_svc))
    purchasing_svc = PurchasingService(data_store, master_svc, ops_svc, acct_svc, gl_svc, treasury_svc)
    purchasing_svc.attach_policies(policies_svc)
    app.state.purchasing_svc = purchasing_svc
    vat_report_svc = VatReportService(data_store, gl_svc, policies_svc)
    app.state.vat_report_svc = vat_report_svc
    app.include_router(build_vat_router(vat_report_svc, policies_svc, get_current_session))
    app.include_router(build_purchasing_router(purchasing_svc, get_current_session))
    sales_svc = SalesService(data_store, master_svc, ops_svc, acct_svc, gl_svc, treasury_svc, purchasing_svc)
    sales_svc.attach_policies(policies_svc)
    app.state.sales_svc = sales_svc
    returns_svc = PartialReturnsService(data_store, ops_svc, acct_svc, gl_svc, treasury_svc, purchasing_svc, sales_svc, policies_svc)
    app.state.returns_svc = returns_svc
    app.include_router(build_returns_router(returns_svc, get_current_session))
    assets_svc = FixedAssetsService(data_store, acct_svc, gl_svc, policies_svc)
    app.state.assets_svc = assets_svc
    app.include_router(build_assets_router(assets_svc, get_current_session))
    app.include_router(build_sales_router(sales_svc, get_current_session))
    fin_svc = FinancialReportsService(data_store, acct_svc, gl_svc, purchasing_svc, sales_svc)
    app.state.fin_svc = fin_svc
    app.include_router(build_fin_reports_router(fin_svc, get_current_session))
    closing_svc = FiscalClosingService(data_store, acct_svc, gl_svc, fin_svc)
    app.state.closing_svc = closing_svc
    app.include_router(build_closing_router(closing_svc, get_current_session))
    kpi_svc = ExecutiveKPIService(data_store, acct_svc, treasury_svc, purchasing_svc, sales_svc, fin_svc)
    app.state.kpi_svc = kpi_svc
    app.include_router(build_kpi_router(kpi_svc, get_current_session))
    posting_profiles_svc = PostingProfilesService(data_store, acct_svc)
    app.state.posting_profiles_svc = posting_profiles_svc
    ops_svc.attach_accounting_engine(gl_svc=gl_svc, purchasing_svc=purchasing_svc, posting_svc=posting_profiles_svc)
    app.include_router(build_posting_profiles_router(posting_profiles_svc, get_current_session, gl_svc=gl_svc))
    import_svc = BulkImportService(data_store, master_svc, acct_svc=acct_svc, gl_svc=gl_svc)
    import_svc.approvals = approvals_svc
    app.state.import_svc = import_svc
    app.include_router(build_import_router(import_svc, get_current_session, turbo_svc))

    @app.get("/api/master/items/{item_id}/summary360")
    def api_item_summary360(
        item_id: int,
        session: SessionContext = Depends(get_current_session),
    ) -> Dict[str, Any]:
        from .permissions import has_permission
        if not (
            has_permission(session.permissions, "Items", "view")
            or has_permission(session.permissions, "Transactions", "view")
            or has_permission(session.permissions, "Reports", "view")
        ):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="ليس لديك صلاحية استعراض بطاقة الصنف.")
        items = master_svc.list_items(include_inactive=True)
        it = next((x for x in items if x["item_id"] == item_id), None)
        if not it:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="الصنف غير موجود.")
        units = master_svc.list_item_units(item_id)
        # Identity, not display name: different catalog items can share a label.
        bal_rep = reports_svc.report_stock_balances(item_id=item_id, balance_filter="ALL")
        store_balances = bal_rep["rows"]
        total_balance = round(sum(float(r.get("quantity", 0) or 0) for r in store_balances), 3)
        mov = reports_svc.report_item_movement(
            item_id=item_id,
            date_from="2020-01-01",
            date_to=dt.date.today().isoformat(),
            page=1,
            page_size=5,
            latest_first=True,
        )
        recent_movs = [
            {
                "trans_no": r.get("trans_no", ""),
                "trans_type": r["trans_type"],
                "trans_type_ar": r.get("trans_type_ar", ""),
                "trans_date": r.get("trans_date", ""),
                "store_path": r.get("store_path", ""),
                "quantity": r.get("in_qty") or r.get("out_qty") or 0,
                "unit_name": it.get("unit_name", ""),
            }
            for r in mov.get("rows", [])
            if not r.get("is_opening") and r.get("trans_no")
        ][:5]
        from .unit_utils import format_unit_breakdown
        for sb in store_balances:
            if not sb.get("unit_breakdown"):
                sb["unit_breakdown"] = format_unit_breakdown(sb.get("quantity", 0), units, it.get("unit_name", ""))
        return {
            "ok": True,
            "item": it,
            "units": units,
            "store_balances": store_balances,
            "total_balance": total_balance,
            "total_breakdown": format_unit_breakdown(total_balance, units, it.get("unit_name", "")),
            "recent_movements": recent_movs,
        }

    @app.post("/api/ops/transactions/{trans_id}/archive-to-dms")
    def api_archive_transaction_to_dms(
        trans_id: int,
        session: SessionContext = Depends(get_current_session),
    ) -> Dict[str, Any]:
        enforce_permission(session.permissions, "Transactions", "view")
        enforce_permission(session.permissions, "Archive", "add")
        tx = ops_svc.get_transaction_detail(trans_id)
        folders = archive_svc.list_folders_for_actor(session.user_id)
        target_folder = next(
            (f for f in folders if "صرف" in f.get("folder_name", "") or "توريد" in f.get("folder_name", "")),
            folders[0] if folders else None,
        )
        folder_id = target_folder["folder_id"] if target_folder else 1
        atts = tx.get("attachments") or []
        if atts:
            fname, _, fbytes = ops_svc.get_attachment_content(atts[0]["attachment_id"])
        else:
            from .archive_store import _build_valid_demo_pdf
            fname = f"{tx['trans_no']}.pdf"
            fbytes = _build_valid_demo_pdf(
                tx["trans_no"],
                f"Inventory Voucher ({tx['trans_type']}) - {len(tx.get('lines') or [])} Lines",
                tx["trans_no"],
                "ARCHIVED FROM TRANSACTIONS",
            )
        doc = archive_svc.save_document(
            payload={
                "folder_id": folder_id,
                "title": f"سند {tx['trans_type_ar']} مخزني رقم {tx['trans_no']}",
                "document_type": "سند مخزني",
                "reference_no": tx["trans_no"],
                "document_date": tx["trans_date"],
                "entity_name": tx.get("ordered_by") or tx.get("from_store") or tx.get("to_store") or "إدارة المخازن",
                "confidentiality": "عادي",
                "notes": f"مؤرشف تلقائياً من شاشة الحركات المخزنية ({len(tx.get('lines') or [])} سطور أصناف).",
            },
            file_name=fname,
            file_bytes=fbytes,
            actor_id=session.user_id,
        )
        return {"ok": True, "document": doc, "message": f"تم ترحيل السند {tx['trans_no']} إلى الأرشيف بنجاح ({doc['document_no']})."}

    @app.get("/api/search/instant")
    def api_instant_search(
        q: str = Query(default="", max_length=120),
        scope: str = Query(default="all"),
        limit: int = Query(default=15, ge=1, le=50),
        session: SessionContext = Depends(get_current_session),
    ) -> Dict[str, Any]:
        return turbo_svc.instant_search(query=q, scope=scope, limit=limit, permissions=session.permissions, actor_id=session.user_id)

    # Static & PWA routes
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @app.get("/")
    def serve_index(request: Request):
        try:
            get_current_session(request)
        except HTTPException:
            return RedirectResponse(url="/login", status_code=302)
        return serve_html("index.html")

    @app.get("/login")
    def serve_login():
        return serve_html("login.html")

    @app.get("/manifest.json")
    def serve_manifest():
        import json
        manifest = json.loads((static_dir / "manifest.json").read_text(encoding="utf-8"))
        manifest["version"] = __version__
        return JSONResponse(manifest, media_type="application/manifest+json")

    @app.get("/sw.js")
    def serve_sw():
        source = (static_dir / "sw.js").read_text(encoding="utf-8").replace("__ASSET_VERSION__", asset_version)
        return Response(source, media_type="application/javascript")

    return app


app = create_app()
