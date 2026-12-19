"""v19.0 Phase 5 — Optional Dual Approval (Maker-Checker) Engine & Simplified Accountant Guide.

COSO Internal Control Segregation of Duties:
- Driven dynamically by Phase 1 policies (`mod_maker_checker` and `maker_checker_threshold`).
- When disabled (default for Supermarkets & Small Trading), transactions post directly with zero friction.
- When enabled and document amount >= threshold, document is queued as PENDING for a SECOND authorized user.
- Strictly blocks self-approval (CheckerUserId != MakerUserId -> PermissionError -> HTTP 403).
"""
from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal
from typing import Any, Dict, List, Optional

from .amounts import decimal_value, quant, legacy_exact_number
from .validators import nvarchar
from .db import DataStore, DemoDataStore, SqlServerDataStore
from .posting_transaction import financial_operation


class ApprovalsAndGuideService:
    """Manages optional Maker-Checker approval queue and dynamic Simplified Accountant Guide."""

    def __init__(
        self,
        store: DataStore,
        gl_svc: Any,
        policies_svc: Any = None,
    ) -> None:
        self.store = store
        self.gl = gl_svc
        self.policies = policies_svc
        self.treasury = None
        self.is_demo = isinstance(store, DemoDataStore)
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            if not hasattr(s, "approval_requests"):
                s.approval_requests = []  # type: ignore

    def attach_treasury(self, treasury_svc: Any) -> None:
        self.treasury = treasury_svc

    def requires_approval(self, amount_base: Any) -> bool:
        """Return True iff mod_maker_checker is enabled AND amount_base >= maker_checker_threshold."""
        if self.policies is None:
            return False
        pvals = self.policies.get_effective_policies()["values"]
        if not bool(pvals.get("mod_maker_checker", False)):
            return False
        thresh = quant(decimal_value(pvals.get("maker_checker_threshold", "0.0000")), 4)
        amt = quant(decimal_value(amount_base), 4)
        return amt >= thresh

    def list_requests(self, status: Optional[str] = None) -> Dict[str, Any]:
        items: List[Dict[str, Any]] = []
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            for r in s.approval_requests:  # type: ignore
                if status and r.get("status") != status.upper():
                    continue
                items.append(dict(r))
            items.sort(key=lambda x: int(x["request_id"]), reverse=True)
        else:
            with self.store.connect() as conn:  # type: ignore
                cur = conn.cursor()
                where = "WHERE Status = ?" if status else ""
                params = (status.upper(),) if status else ()
                cur.execute(
                    f"""
                    SELECT RequestId, RequestNo, ModuleCode, EntityType, EntityId, DocumentNo,
                           AmountBase, SummaryAr, Status, MakerUserId,
                           CONVERT(NVARCHAR(19), MakerAt, 120), CheckerUserId,
                           CONVERT(NVARCHAR(19), CheckerAt, 120), DecisionNote
                    FROM dbo.ApprovalRequests
                    {where}
                    ORDER BY RequestId DESC;
                    """,
                    params,
                )
                for x in cur.fetchall():
                    items.append({
                        "request_id": int(x[0]), "request_no": str(x[1]), "module_code": str(x[2]),
                        "entity_type": str(x[3]), "entity_id": int(x[4]) if x[4] else None,
                        "document_no": str(x[5] or ""), "amount_base": float(x[6]),
                        "summary_ar": str(x[7]), "status": str(x[8]), "maker_user_id": int(x[9]),
                        "maker_at": str(x[10]), "checker_user_id": int(x[11]) if x[11] else None,
                        "checker_at": str(x[12]) if x[12] else None, "decision_note": str(x[13] or ""),
                    })

        pending_cnt = sum(1 for x in items if x["status"] == "PENDING")
        pvals = self.policies.get_effective_policies()["values"] if self.policies else {}
        return {
            "items": items,
            "summary": {
                "mod_maker_checker": bool(pvals.get("mod_maker_checker", False)),
                "maker_checker_threshold": float(decimal_value(pvals.get("maker_checker_threshold", 0))),
                "pending_count": pending_cnt,
                "total_count": len(items),
            },
        }

    def get_request(self, request_id: int) -> Dict[str, Any]:
        for r in self.list_requests()["items"]:
            if int(r["request_id"]) == int(request_id):
                return r
        raise LookupError(f"طلب الاعتماد رقم #{request_id} غير موجود.")

    @financial_operation
    def submit_request(
        self,
        *,
        module_code: str,
        entity_type: str,
        entity_id: Optional[int],
        document_no: str,
        amount_base: Any,
        summary_ar: str,
        maker_user_id: int,
        payload: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        amt = quant(decimal_value(amount_base), 4)
        public_amount = legacy_exact_number(amt)
        module_code = nvarchar(module_code, 40)
        entity_type = nvarchar(entity_type, 40)
        document_no = nvarchar(document_no, 60)
        summary_ar = nvarchar(summary_ar, 400)
        now_iso = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        payload_json = json.dumps(payload or {}, ensure_ascii=False)

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            new_id = max((int(x["request_id"]) for x in s.approval_requests), default=0) + 1  # type: ignore
            req_no = f"APR-{now_iso[:4]}-{new_id:06d}"
            rec = {
                "request_id": new_id, "request_no": req_no, "module_code": module_code,
                "entity_type": entity_type, "entity_id": entity_id,
                "document_no": document_no, "amount_base": public_amount,
                "summary_ar": summary_ar, "payload_json": payload_json,
                "status": "PENDING", "maker_user_id": int(maker_user_id), "maker_at": now_iso,
                "checker_user_id": None, "checker_at": None, "decision_note": "",
                "executed_result_json": "{}",
            }
            s.approval_requests.append(rec)  # type: ignore
            self.store.write_audit_log("ApprovalRequests", new_id, "SUBMIT", f"{req_no}: {summary_ar}", maker_user_id)
            return rec

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT ISNULL(MAX(RequestId), 0) + 1 FROM dbo.ApprovalRequests WITH (UPDLOCK, HOLDLOCK);")
            seq = int(cur.fetchone()[0])
            req_no = f"APR-{now_iso[:4]}-{seq:06d}"
            cur.execute(
                """
                INSERT INTO dbo.ApprovalRequests
                    (RequestNo, ModuleCode, EntityType, EntityId, DocumentNo, AmountBase,
                     SummaryAr, PayloadJson, Status, MakerUserId)
                OUTPUT INSERTED.RequestId
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, N'PENDING', ?);
                """,
                (req_no, module_code, entity_type, entity_id, document_no,
                 amt, summary_ar, payload_json, int(maker_user_id)),
            )
            new_id = int(cur.fetchone()[0])
            conn.commit()
        self.store.write_audit_log("ApprovalRequests", new_id, "SUBMIT", f"{req_no}: {summary_ar}", maker_user_id)
        return self.get_request(new_id)

    def _post_draft_journal(self, journal_id: int, checker_user_id: int) -> Dict[str, Any]:
        """Promote a DRAFT GL journal to POSTED upon Maker-Checker approval."""
        detail = self.gl.get_journal_detail(journal_id)
        self.gl._resolve_open_period(detail["journal_date"], skip_window=True)
        if detail["status"] != "DRAFT":
            raise ValueError("القيد المرتبط ليس في حالة مسودة (DRAFT).")
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            for j in s.journal_headers:  # type: ignore
                if int(j["journal_id"]) == int(journal_id):
                    if j.get("status") != "DRAFT":
                        raise ValueError("القيد المرتبط ليس في حالة مسودة (DRAFT).")
                    j["status"] = "POSTED"
                    j["posted_by"] = int(checker_user_id)
                    j["posted_at"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    return {"journal_id": journal_id, "status": "POSTED"}
            raise LookupError(f"القيد رقم #{journal_id} غير موجود.")

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("UPDATE dbo.JournalHeaders SET Status = N'POSTED' WHERE JournalId = ? AND Status = N'DRAFT';", (int(journal_id),))
            if cur.rowcount == 0:
                raise ValueError("القيد المرتبط غير موجود أو ليس في حالة مسودة (DRAFT).")
            conn.commit()
        return {"journal_id": journal_id, "status": "POSTED"}

    @financial_operation
    def approve_request(self, request_id: int, checker_user_id: int, decision_note: str = "") -> Dict[str, Any]:
        req = self.get_request(request_id)
        if req["status"] != "PENDING":
            raise ValueError("لا يمكن اعتماد طلب تم البت فيه مسبقًا.")
        if int(req["maker_user_id"]) == int(checker_user_id):
            raise PermissionError("لا يجوز لمنشئ الطلب اعتماد طلبه بنفسه (ضابط فصل المهام Maker-Checker).")

        note_clean = nvarchar(decision_note, 400)
        exec_res: Dict[str, Any] = {}
        if req["entity_type"] == "GL_JOURNAL" and req.get("entity_id"):
            exec_res = self._post_draft_journal(int(req["entity_id"]), checker_user_id)
        elif req["entity_type"] == "TREASURY_VOUCHER" and req.get("entity_id"):
            if self.treasury is None:
                raise ValueError("خدمة الخزينة غير مربوطة بمحرك الاعتماد.")
            p_raw = req.get("payload_json") or "{}"
            if not self.is_demo:
                # Keep the private posting snapshot out of the queue listing.
                with self.store._connect() as conn:
                    cur = conn.cursor()
                    cur.execute("SELECT PayloadJson FROM dbo.ApprovalRequests WITH (UPDLOCK,HOLDLOCK) WHERE RequestId=? AND Status=N'PENDING'", (request_id,))
                    snapshot = cur.fetchone()
                    if not snapshot:
                        raise ValueError("تغيرت حالة طلب الاعتماد.")
                    p_raw = snapshot[0]
            p_obj = json.loads(p_raw) if isinstance(p_raw, str) else (p_raw or {})
            if not p_obj.get("voucher_data"):
                raise ValueError("بيانات سند الاعتماد غير مكتملة.")
            exec_res = self.treasury.post_pending_voucher(
                voucher_id=int(req["entity_id"]),
                checker_user_id=checker_user_id,
                voucher_data=p_obj.get("voucher_data") or {},
                expected_version=int(p_obj.get("version") or 1),
            )

        now_iso = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        res_json = json.dumps(exec_res, ensure_ascii=False)

        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            for r in s.approval_requests:  # type: ignore
                if int(r["request_id"]) == int(request_id):
                    r["status"] = "APPROVED"
                    r["checker_user_id"] = int(checker_user_id)
                    r["checker_at"] = now_iso
                    r["decision_note"] = note_clean
                    r["executed_result_json"] = res_json
                    break
        else:
            sql_store: SqlServerDataStore = self.store  # type: ignore
            with sql_store._connect() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    UPDATE dbo.ApprovalRequests
                    SET Status=N'APPROVED', CheckerUserId=?, CheckerAt=SYSDATETIME(),
                        DecisionNote=?, ExecutedResultJson=?
                    WHERE RequestId=? AND Status=N'PENDING';
                    """,
                    (int(checker_user_id), note_clean, res_json, int(request_id)),
                )
                if getattr(cur, "rowcount", 1) == 0:
                    raise ValueError("لا يمكن اعتماد طلب تم البت فيه مسبقًا.")
                self.store.write_audit_log("ApprovalRequests", int(request_id), "APPROVE", f"اعتماد {req['request_no']}", checker_user_id, conn=conn)
                conn.commit()

        if self.is_demo:
            self.store.write_audit_log("ApprovalRequests", int(request_id), "APPROVE", f"اعتماد {req['request_no']}", checker_user_id)
        return {"ok": True, "item": self.get_request(request_id), "executed": exec_res}

    @financial_operation
    def reject_request(self, request_id: int, checker_user_id: int, decision_note: str) -> Dict[str, Any]:
        req = self.get_request(request_id)
        if req["status"] != "PENDING":
            raise ValueError("لا يمكن رفض طلب تم البت فيه مسبقًا.")
        if int(req["maker_user_id"]) == int(checker_user_id):
            raise PermissionError("لا يجوز لمنشئ الطلب البت في طلبه بنفسه (ضابط فصل المهام Maker-Checker).")
        note_clean = nvarchar(decision_note, 400)
        if not note_clean:
            raise ValueError("يجب إدخال سبب واضح عند رفض طلب الاعتماد.")

        now_iso = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            for r in s.approval_requests:  # type: ignore
                if int(r["request_id"]) == int(request_id):
                    r["status"] = "REJECTED"
                    r["checker_user_id"] = int(checker_user_id)
                    r["checker_at"] = now_iso
                    r["decision_note"] = note_clean
                    break
        else:
            sql_store: SqlServerDataStore = self.store  # type: ignore
            with sql_store._connect() as conn:
                cur = conn.cursor()
                cur.execute(
                    """
                    UPDATE dbo.ApprovalRequests
                    SET Status=N'REJECTED', CheckerUserId=?, CheckerAt=SYSDATETIME(), DecisionNote=?
                    WHERE RequestId=? AND Status=N'PENDING';
                    """,
                    (int(checker_user_id), note_clean, int(request_id)),
                )
                if cur.rowcount == 0:
                    raise ValueError("سبق البت في طلب الاعتماد.")
                conn.commit()

        if req["entity_type"] == "TREASURY_VOUCHER" and req.get("entity_id") and self.treasury is not None:
            self.treasury.reject_pending_voucher(int(req["entity_id"]))
        self.store.write_audit_log("ApprovalRequests", int(request_id), "REJECT", f"رفض {req['request_no']}: {note_clean}", checker_user_id)
        return {"ok": True, "item": self.get_request(request_id)}

    def get_accountant_guide(self) -> Dict[str, Any]:
        """Return a simplified, plain-Arabic operational guide dynamically reflecting active policies."""
        eff = self.policies.get_effective_policies() if self.policies else {"active_preset": "TRADING_SME", "values": {}}
        pvals = eff.get("values") or {}
        return {
            "version": "v19.0",
            "organization_name": str(pvals.get("org_display_name") or "المنشأة"),
            "active_preset": eff.get("active_preset", "TRADING_SME"),
            "active_flags": {
                "mod_pos": bool(pvals.get("mod_pos", True)),
                "mod_vat": bool(pvals.get("mod_vat", False)),
                "mod_returns": bool(pvals.get("mod_returns", True)),
                "mod_fixed_assets": bool(pvals.get("mod_fixed_assets", False)),
                "mod_maker_checker": bool(pvals.get("mod_maker_checker", False)),
                "mod_multi_currency": bool(pvals.get("mod_multi_currency", False)),
            },
            "sections": [
                {
                    "id": "setup",
                    "title": "1. البداية السريعة (إعدادات المنشأة)",
                    "module_flag": None,
                    "steps": [
                        "افتح شاشة «إعدادات المنشأة والسياسات» واختر القالب الأقرب لنشاطك (سوبر ماركت / شركة تجارية صغيرة ومتوسطة / شركة متوسطة).",
                        "أدخل اسم المنشأة والرقم الضريبي ومقاس الورق الافتراضي (80mm للكاشير أو A4 للفواتير الرسمية).",
                        "يمكنك تفعيل أو تعطيل أي وحدة إضافية في أي وقت دون فقدان أي بيانات تاريخية."
                    ],
                },
                {
                    "id": "daily_sales",
                    "title": "2. المبيعات اليومية ونقطة البيع (POS)",
                    "module_flag": "mod_pos",
                    "steps": [
                        "استخدم شاشة «نقطة البيع» لمسح الباركود أو البحث عن الصنف وإتمام الفاتورة النقدية أو الآجلة.",
                        "يتحقق الخادم تلقائيًا من سقف خصم الكاشير ومنع البيع بأقل من التكلفة (WAC) حسب السياسات المفعّلة.",
                        "عند إغلاق الفاتورة يُخصم المخزون ويُرحّل القيد المحاسبي آليًا دون أي إدخال يدوي."
                    ],
                },
                {
                    "id": "vat",
                    "title": "3. ضريبة القيمة المضافة (VAT) وإقرارها",
                    "module_flag": "mod_vat",
                    "steps": [
                        "فعّل وحدة الضريبة وحدّد نمط التسعير (شامل للضريبة أو غير شامل) والنسبة الافتراضية من إعدادات المنشأة.",
                        "يُفصل مبلغ ضريبة المبيعات آليًا إلى حساب «210401 ضريبة المخرجات» وضريبة المشتريات إلى «1107 ضريبة المدخلات القابلة للاسترداد» دون تضخيم تكلفة المخزون.",
                        "في نهاية الفترة افتح شاشة «إقرار ضريبة القيمة المضافة» لمراجعة صافي الضريبة المستحقة والتحقق من المطابقة 100% مع الأستاذ العام."
                    ],
                },
                {
                    "id": "returns",
                    "title": "4. المرتجعات الجزئية والكلية",
                    "module_flag": "mod_returns",
                    "steps": [
                        "من شاشة «المرتجعات الجزئية» اختر الفاتورة الأصلية واضغط «عرض البنود القابلة للإرجاع».",
                        "أدخل الكمية المرتجعة فقط؛ يمنع النظام آليًا تجاوز الكمية المتبقية أو إرجاع بضاعة مباعة من المشتريات.",
                        "يُعكس المخزون ومتوسط التكلفة والضريبة في إقرار الـ VAT تلقائيًا بقيد متوازن."
                    ],
                },
                {
                    "id": "assets",
                    "title": "5. الأصول الثابتة والإهلاك الشهري",
                    "module_flag": "mod_fixed_assets",
                    "steps": [
                        "سجّل الأصول (المعدات، الثلاجات، أجهزة الكاشير، السيارات) مع التكلفة والقيمة التخريدية والعمر الإنتاجي بالأشهر.",
                        "في نهاية كل شهر اختر الفترة (YYYY-MM) واضغط «تشغيل إهلاك الشهر» — يمنع النظام تكرار الإهلاك لنفس الشهر تلقائيًا.",
                        "عند بيع أو تخريد أي أصل، يُغلق النظام الأصل ومجمع إهلاكه ويثبت الربح (4201) أو الخسارة (5206) آليًا."
                    ],
                },
                {
                    "id": "maker_checker",
                    "title": "6. الاعتماد المزدوج الاختياري (Maker-Checker)",
                    "module_flag": "mod_maker_checker",
                    "steps": [
                        "للمنشآت الصغيرة يبقى معطّلًا لتعمل بسرعة دون خطوات زائدة.",
                        "عند تفعيله وتحديد عتبة المبلغ، تُحفظ القيود اليدوية التي تبلغ أو تتجاوز العتبة كـ «مسودة بانتظار الاعتماد».",
                        "يدخل المدير أو المراجع (مستخدم ثانٍ غير منشئ القيد) إلى «مركز الاعتماد المزدوج» لاعتماد القيد وترحيله أو رفضه مع ذكر السبب."
                    ],
                },
            ],
        }
