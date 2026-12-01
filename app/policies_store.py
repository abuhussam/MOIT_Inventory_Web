"""ERP v19.0 Phase 1 — Centralized Organization Settings & Policy Engine (SQL Server & Demo Mode).

Provides:
- Typed policy registry with validation ranges, defaults, Arabic labels, daily/advanced grouping,
  and explicit availability flags (blocking unsupported features instead of fake switches).
- 3 ready-made presets (SUPERMARKET, TRADING_SME, MEDIUM_CORP) + CUSTOM state with live diff preview.
- Optimistic concurrency via Revision check (prevents silent overwrite between concurrent admins).
- Atomic persistence + AuditLog recording via @financial_operation.
- Server-side enforcement helpers for disabled modules and sales/POS policies.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any, Dict, List, Optional

from .amounts import decimal_value, quant
from .db import DataStore, DemoDataStore, SqlServerDataStore
from .posting_transaction import financial_operation


class PolicyConflictError(ValueError):
    """Raised when optimistic concurrency revision does not match current DB revision (HTTP 409)."""


class PolicyDisabledError(PermissionError):
    """Raised when a user attempts to create/mutate records in a module disabled by Organization Policies."""


POLICY_REGISTRY: Dict[str, Dict[str, Any]] = {
    # ---------------- MODULE TOGGLES ----------------
    "mod_pos": {
        "type": "bool", "category": "MODULE", "default": True, "group": "daily",
        "label_ar": "نقطة البيع السريعة (POS)", "available": True,
        "enforced_in": ["QuickPOS", "POST /api/sales/invoices (POS)"],
    },
    "mod_multi_currency": {
        "type": "bool", "category": "MODULE", "default": True, "group": "daily",
        "label_ar": "تعدد العملات وتيكر الصرف اللحظي", "available": True,
        "enforced_in": ["Currencies", "POST /api/accounting/fx-quick-update"],
    },
    "mod_returns": {
        "type": "bool", "category": "MODULE", "default": True, "group": "daily",
        "label_ar": "المرتجعات الجزئية وإشعارات الدائن/المدين", "available": True,
        "enforced_in": ["SalesReturns", "PurchaseReturns"],
    },
    "mod_vat": {
        "type": "bool", "category": "MODULE", "default": False, "group": "daily",
        "label_ar": "ضريبة القيمة المضافة (VAT)", "available": True,
        "enforced_in": ["SalesInvoices", "PurchaseInvoices", "VatReturn"],
    },
    "mod_fixed_assets": {
        "type": "bool", "category": "MODULE", "default": False, "group": "advanced",
        "label_ar": "الأصول الثابتة والإهلاك الشهري", "available": True,
        "enforced_in": ["FixedAssets"],
    },
    "mod_cheques": {
        "type": "bool", "category": "MODULE", "default": True, "group": "daily",
        "label_ar": "محفظة الشيكات المؤجلة (PDC)", "available": True,
        "enforced_in": ["ChequesRegister", "POST /api/treasury/vouchers (CHEQUE)"],
    },
    "mod_dms_archive": {
        "type": "bool", "category": "MODULE", "default": True, "group": "daily",
        "label_ar": "الأرشفة الإلكترونية السرية (DMS)", "available": True,
        "enforced_in": ["Archive", "POST /api/archive/*"],
    },
    "mod_cost_centers": {
        "type": "bool", "category": "MODULE", "default": True, "group": "advanced",
        "label_ar": "مراكز التكلفة التحليلية", "available": True,
        "enforced_in": ["CostCenters", "POST /api/accounting/cost-centers"],
    },
    "mod_oil_reports": {
        "type": "bool", "category": "MODULE", "default": True, "group": "advanced",
        "label_ar": "تقارير الزيوت والمحروقات", "available": True,
        "enforced_in": ["Reports (Oil)"],
    },
    "mod_maker_checker": {
        "type": "bool", "category": "MODULE", "default": False, "group": "advanced",
        "label_ar": "الاعتماد الاختياري المزدوج (Maker-Checker)", "available": True,
        "enforced_in": ["TreasuryVouchers", "GeneralJournal"],
    },
    # ---------------- OPERATIONAL & ACCOUNTING POLICIES ----------------
    "allow_negative_stock": {
        "type": "enum", "category": "POLICY", "default": "BLOCK", "group": "daily",
        "allowed": ("BLOCK", "WARN", "ALLOW"),
        "supported_values": ("BLOCK",),
        "label_ar": "سياسة البيع عند نفاذ المخزون", "available": True,
        "unsupported_note_ar": "خيارا السماح/التحذير بالبيع السالب معلقان حالياً لحماية دقة متوسط التكلفة المرجح (WAC)؛ يتطلب تفعيلهما بنية تقييم مخزون سالب معتمدة.",
        "enforced_in": ["SalesInvoices", "Transactions"],
    },
    "block_sale_below_cost": {
        "type": "bool", "category": "POLICY", "default": False, "group": "daily",
        "label_ar": "منع البيع بأقل من متوسط التكلفة (WAC)", "available": True,
        "enforced_in": ["POST /api/sales/invoices"],
    },
    "unknown_cost_sale_policy": {
        "type": "enum", "category": "POLICY", "default": "ALLOW", "group": "advanced",
        "allowed": ("ALLOW", "BLOCK"),
        "label_ar": "التعامل مع صنف بلا تكلفة مسجلة (مجهول التكلفة)", "available": True,
        "enforced_in": ["POST /api/sales/invoices"],
    },
    "allow_pos_price_edit": {
        "type": "bool", "category": "POLICY", "default": True, "group": "daily",
        "label_ar": "السماح للكاشير بتعديل سعر البيع يدوياً", "available": True,
        "enforced_in": ["POST /api/sales/invoices", "QuickPOS"],
    },
    "max_cashier_discount_pct": {
        "type": "decimal", "category": "POLICY", "default": "100.0000", "group": "daily",
        "min": Decimal("0"), "max": Decimal("100"),
        "label_ar": "سقف الخصم الأقصى المسموح في المبيعات (%)", "available": True,
        "enforced_in": ["POST /api/sales/invoices", "QuickPOS"],
    },
    "track_expiry_batch": {
        "type": "bool", "category": "POLICY", "default": False, "group": "advanced",
        "available": False,
        "label_ar": "تتبع تواريخ الصلاحية وأرقام التشغيلات (Batch/Expiry)",
        "unsupported_note_ar": "غير متاح حالياً: أعمدة التشغيلات وتواريخ الصلاحية غير مضافة بعد في جداول المخزون والفواتير.",
        "enforced_in": ["PurchaseInvoices", "SalesInvoices", "Transactions"],
    },
    "vat_mode": {
        "type": "enum", "category": "POLICY", "default": "DISABLED", "group": "daily",
        "allowed": ("DISABLED", "EXCLUSIVE", "INCLUSIVE"),
        "label_ar": "نمط احتساب ضريبة القيمة المضافة", "available": True,
        "enforced_in": ["SalesInvoices", "PurchaseInvoices"],
    },
    "default_vat_rate": {
        "type": "decimal", "category": "POLICY", "default": "0.0000", "group": "daily",
        "min": Decimal("0"), "max": Decimal("100"),
        "label_ar": "نسبة الضريبة الافتراضية (%)", "available": True,
        "enforced_in": ["SalesInvoices", "PurchaseInvoices"],
    },
    "maker_checker_threshold": {
        "type": "decimal", "category": "POLICY", "default": "0.0000", "group": "advanced",
        "min": Decimal("0"), "max": Decimal("999999999999"),
        "label_ar": "عتبة مبلغ الاعتماد المزدوج بالعملة الأساسية (0 = الكل)", "available": True,
        "enforced_in": ["TreasuryVouchers", "GeneralJournal"],
    },
    # ---------------- PRINT & BRANDING ----------------
    "print_paper_size": {
        "type": "enum", "category": "PRINT", "default": "A4", "group": "daily",
        "allowed": ("A4", "80MM", "A5"),
        "label_ar": "مقاس ورق طباعة الفواتير الافتراضي", "available": True,
        "enforced_in": ["ErpPrintPro", "QuickPOS", "SalesInvoices"],
    },
    "org_display_name": {
        "type": "str", "category": "BRANDING", "default": "المنظومة الموحدة للحسابات والمخازن والأرشفة", "group": "daily",
        "max_len": 160, "label_ar": "اسم المنشأة الظاهر في الفواتير والتقارير", "available": True,
        "enforced_in": ["Topbar", "ErpPrintPro"],
    },
    "org_phone": {
        "type": "str", "category": "BRANDING", "default": "", "group": "daily",
        "max_len": 60, "label_ar": "رقم هاتف المنشأة (للطباعة)", "available": True,
        "enforced_in": ["ErpPrintPro"],
    },
    "org_address": {
        "type": "str", "category": "BRANDING", "default": "", "group": "daily",
        "max_len": 240, "label_ar": "عنوان المنشأة (للطباعة)", "available": True,
        "enforced_in": ["ErpPrintPro"],
    },
    "org_tax_no": {
        "type": "str", "category": "BRANDING", "default": "", "group": "daily",
        "max_len": 60, "label_ar": "الرقم الضريبي للمنشأة", "available": True,
        "enforced_in": ["ErpPrintPro", "VatReturn"],
    },
    "invoice_footer_note": {
        "type": "str", "category": "PRINT", "default": "شكراً لتعاملكم معنا", "group": "daily",
        "max_len": 250, "label_ar": "تذييل الفاتورة المطبوعة", "available": True,
        "enforced_in": ["ErpPrintPro"],
    },
}

PRESETS: Dict[str, Dict[str, Any]] = {
    "SUPERMARKET": {
        "name_ar": "سوبر ماركت ونقاط بيع (تجزئة سريعة)",
        "description_ar": "واجهة خفيفة تركز على نقطة البيع POS والباركود والمرتجعات الجزئية مع طباعة حرارية 80mm وحماية هامش الربح.",
        "values": {
            "mod_pos": True,
            "mod_multi_currency": False,
            "mod_returns": True,
            "mod_vat": False,
            "mod_fixed_assets": False,
            "mod_cheques": False,
            "mod_dms_archive": False,
            "mod_cost_centers": False,
            "mod_oil_reports": False,
            "mod_maker_checker": False,
            "allow_negative_stock": "BLOCK",
            "block_sale_below_cost": True,
            "allow_pos_price_edit": False,
            "max_cashier_discount_pct": "5.0000",
            "vat_mode": "DISABLED",
            "default_vat_rate": "0.0000",
            "print_paper_size": "80MM",
        },
    },
    "TRADING_SME": {
        "name_ar": "متجر / شركة تجارية صغيرة ومتوسطة",
        "description_ar": "توازن عملي بين المبيعات والمشتريات والعملات المتعددة والشيكات المؤجلة والأرشفة الإلكترونية.",
        "values": {
            "mod_pos": True,
            "mod_multi_currency": True,
            "mod_returns": True,
            "mod_vat": False,
            "mod_fixed_assets": False,
            "mod_cheques": True,
            "mod_dms_archive": True,
            "mod_cost_centers": True,
            "mod_oil_reports": True,
            "mod_maker_checker": False,
            "allow_negative_stock": "BLOCK",
            "block_sale_below_cost": False,
            "allow_pos_price_edit": True,
            "max_cashier_discount_pct": "15.0000",
            "vat_mode": "DISABLED",
            "default_vat_rate": "0.0000",
            "print_paper_size": "A4",
        },
    },
    "MEDIUM_CORP": {
        "name_ar": "شركة متوسطة متعددة الفروع ورقابة مالية",
        "description_ar": "تفعيل شامل للعملات والشيكات ومراكز التكلفة والأرشفة والأصول الثابتة والاعتماد الاختياري.",
        "values": {
            "mod_pos": True,
            "mod_multi_currency": True,
            "mod_returns": True,
            "mod_vat": True,
            "mod_fixed_assets": True,
            "mod_cheques": True,
            "mod_dms_archive": True,
            "mod_cost_centers": True,
            "mod_oil_reports": True,
            "mod_maker_checker": True,
            "allow_negative_stock": "BLOCK",
            "block_sale_below_cost": True,
            "allow_pos_price_edit": False,
            "max_cashier_discount_pct": "10.0000",
            "maker_checker_threshold": "1000.0000",
            "print_paper_size": "A4",
        },
    },
}


def _serialize_policy(spec: Dict[str, Any], raw_val: Any) -> str:
    ptype = spec["type"]
    if ptype == "bool":
        if isinstance(raw_val, bool):
            b = raw_val
        elif isinstance(raw_val, (int, float)):
            b = bool(raw_val)
        else:
            s = str(raw_val).strip().lower()
            if s in ("1", "true", "yes", "on"):
                b = True
            elif s in ("0", "false", "no", "off", ""):
                b = False
            else:
                raise ValueError(f"قيمة منطقية غير صالحة للمفتاح ({spec['label_ar']}).")
        if b and not spec.get("available", True):
            raise ValueError(spec.get("unsupported_note_ar") or f"الخيار ({spec['label_ar']}) غير متاح حالياً.")
        return "1" if b else "0"
    if ptype == "enum":
        val = str(raw_val or "").strip().upper()
        if val not in spec["allowed"]:
            raise ValueError(f"القيمة ({val}) غير صالحة لـ ({spec['label_ar']}). القيم المسموحة: {', '.join(spec['allowed'])}.")
        supported = spec.get("supported_values")
        if supported and val not in supported:
            raise ValueError(spec.get("unsupported_note_ar") or f"القيمة ({val}) غير متاحة حالياً لـ ({spec['label_ar']}).")
        return val
    if ptype == "decimal":
        try:
            d = quant(decimal_value(raw_val), 4)
        except Exception as exc:
            raise ValueError(f"قيمة رقمية غير صالحة لـ ({spec['label_ar']}).") from exc
        if d < spec["min"] or d > spec["max"]:
            raise ValueError(f"قيمة ({spec['label_ar']}) يجب أن تكون بين {spec['min']} و {spec['max']}.")
        return f"{d:.4f}"
    # str
    txt = str(raw_val if raw_val is not None else "").strip()
    max_len = int(spec.get("max_len", 250))
    if len(txt) > max_len:
        raise ValueError(f"نص ({spec['label_ar']}) يتجاوز الحد الأقصى ({max_len} حرفاً).")
    return txt


def _deserialize_policy(spec: Dict[str, Any], stored: str) -> Any:
    ptype = spec["type"]
    if ptype == "bool":
        return str(stored).strip().lower() in ("1", "true", "yes")
    if ptype == "decimal":
        return float(quant(decimal_value(stored or "0"), 4))
    return str(stored)


class SystemPoliciesService:
    """Centralized Organization Settings & Feature Policy Service (SQL Server & Demo Mode)."""

    def __init__(self, store: DataStore):
        self.store = store
        self.is_demo = isinstance(store, DemoDataStore)
        if self.is_demo:
            self._init_demo_policies()

    def _init_demo_policies(self) -> None:
        s: DemoDataStore = self.store  # type: ignore
        if hasattr(s, "_policies_ready"):
            return
        s._policies_ready = True  # type: ignore
        s.system_policies = {  # type: ignore
            k: _serialize_policy(spec, spec["default"])
            for k, spec in POLICY_REGISTRY.items()
        }
        s.system_policy_state = {  # type: ignore
            "revision": 1,
            "active_preset": "TRADING_SME",
            "updated_by": None,
            "updated_at": dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }

    def _read_raw_state(self) -> tuple[Dict[str, str], int, str]:
        defaults = {k: _serialize_policy(spec, spec["default"]) for k, spec in POLICY_REGISTRY.items()}
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            self._init_demo_policies()
            vals = {**defaults, **dict(s.system_policies)}  # type: ignore
            st = s.system_policy_state  # type: ignore
            return vals, int(st["revision"]), str(st["active_preset"])

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT PolicyKey, PolicyValue FROM dbo.SystemPolicies;")
            for r in cur.fetchall():
                k = str(r[0])
                if k in defaults:
                    defaults[k] = str(r[1])
            cur.execute("SELECT Revision, ActivePreset FROM dbo.SystemPolicyState WHERE StateId = 1;")
            st_row = cur.fetchone()
            rev = int(st_row[0]) if st_row else 1
            preset = str(st_row[1]) if st_row else "TRADING_SME"
            return defaults, rev, preset

    def get_effective_policies(self) -> Dict[str, Any]:
        raw, rev, preset = self._read_raw_state()
        typed = {k: _deserialize_policy(POLICY_REGISTRY[k], raw[k]) for k in POLICY_REGISTRY}
        reg_meta = {
            k: {
                "type": spec["type"],
                "category": spec["category"],
                "group": spec["group"],
                "label_ar": spec["label_ar"],
                "available": bool(spec.get("available", True)),
                "allowed": list(spec.get("allowed", ())),
                "supported_values": list(spec.get("supported_values", spec.get("allowed", ()))),
                "unsupported_note_ar": spec.get("unsupported_note_ar", ""),
            }
            for k, spec in POLICY_REGISTRY.items()
        }
        presets_meta = {
            code: {"name_ar": p["name_ar"], "description_ar": p["description_ar"]}
            for code, p in PRESETS.items()
        }
        return {
            "revision": rev,
            "active_preset": preset,
            "values": typed,
            "registry": reg_meta,
            "presets": presets_meta,
        }

    def get_value(self, key: str) -> Any:
        if key not in POLICY_REGISTRY:
            raise KeyError(f"مفتاح السياسة ({key}) غير معرّف.")
        raw, _, _ = self._read_raw_state()
        return _deserialize_policy(POLICY_REGISTRY[key], raw[key])

    def is_module_enabled(self, module_key: str) -> bool:
        return bool(self.get_value(module_key))

    def assert_module_enabled(self, module_key: str, label_ar: Optional[str] = None) -> None:
        if not self.is_module_enabled(module_key):
            lbl = label_ar or POLICY_REGISTRY.get(module_key, {}).get("label_ar", module_key)
            raise PolicyDisabledError(
                f"الوحدة ({lbl}) معطّلة حالياً من «إعدادات المنشأة»؛ تواصل مع مدير النظام لتفعيلها أو استعرض السجلات التاريخية فقط."
            )

    def preview_preset_diff(self, preset_code: str) -> Dict[str, Any]:
        code = str(preset_code or "").strip().upper()
        if code not in PRESETS:
            raise KeyError(f"القالب ({code}) غير موجود.")
        raw, rev, cur_preset = self._read_raw_state()
        target_vals = PRESETS[code]["values"]
        diffs: List[Dict[str, Any]] = []
        for k, new_raw in target_vals.items():
            spec = POLICY_REGISTRY[k]
            norm_new = _serialize_policy(spec, new_raw)
            cur_raw = raw[k]
            if norm_new != cur_raw:
                diffs.append({
                    "key": k,
                    "label_ar": spec["label_ar"],
                    "current_value": _deserialize_policy(spec, cur_raw),
                    "new_value": _deserialize_policy(spec, norm_new),
                })
        return {
            "preset_code": code,
            "preset_name_ar": PRESETS[code]["name_ar"],
            "current_preset": cur_preset,
            "revision": rev,
            "changes": diffs,
            "changes_count": len(diffs),
        }

    @financial_operation
    def update_policies(
        self,
        updates: Dict[str, Any],
        actor_id: int,
        expected_revision: Optional[int] = None,
        preset_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        if not updates or not isinstance(updates, dict):
            raise ValueError("يجب إرسال مفتاح سياسة واحد على الأقل للتحديث.")
        normalized: Dict[str, str] = {}
        for k, v in updates.items():
            if k not in POLICY_REGISTRY:
                raise ValueError(f"مفتاح السياسة ({k}) غير معروف في النظام.")
            normalized[k] = _serialize_policy(POLICY_REGISTRY[k], v)

        now_iso = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if self.is_demo:
            s: DemoDataStore = self.store  # type: ignore
            self._init_demo_policies()
            cur_rev = int(s.system_policy_state["revision"])  # type: ignore
            if expected_revision is not None and int(expected_revision) != cur_rev:
                raise PolicyConflictError(
                    f"تم تعديل إعدادات المنشأة بواسطة مدير آخر (المراجعة الحالية {cur_rev}، المرسلة {expected_revision}). يرجى تحديث الشاشة والمحاولة مجدداً."
                )
            changes = []
            for k, new_v in normalized.items():
                old_v = s.system_policies.get(k, "")  # type: ignore
                if old_v != new_v:
                    s.system_policies[k] = new_v  # type: ignore
                    changes.append(f"{k}:{old_v}->{new_v}")
            new_rev = cur_rev + 1
            s.system_policy_state["revision"] = new_rev  # type: ignore
            s.system_policy_state["active_preset"] = preset_override or "CUSTOM"  # type: ignore
            s.system_policy_state["updated_by"] = actor_id  # type: ignore
            s.system_policy_state["updated_at"] = now_iso  # type: ignore
            detail = f"تحديث إعدادات المنشأة (مراجعة {new_rev}): " + (", ".join(changes[:12]) if changes else "تأكيد القيم")
            self.store.write_audit_log("SystemPolicies", 1, "EDIT", detail[:480], actor_id)
            return self.get_effective_policies()

        sql_store: SqlServerDataStore = self.store  # type: ignore
        with sql_store._connect() as conn:
            cur = conn.cursor()
            cur.execute("SELECT Revision, ActivePreset FROM dbo.SystemPolicyState WITH (UPDLOCK, HOLDLOCK) WHERE StateId = 1;")
            row = cur.fetchone()
            cur_rev = int(row[0]) if row else 1
            if expected_revision is not None and int(expected_revision) != cur_rev:
                raise PolicyConflictError(
                    f"تم تعديل إعدادات المنشأة بواسطة مدير آخر (المراجعة الحالية {cur_rev}، المرسلة {expected_revision}). يرجى تحديث الشاشة والمحاولة مجدداً."
                )
            new_rev = cur_rev + 1
            changes = []
            for k, new_v in normalized.items():
                spec = POLICY_REGISTRY[k]
                cur.execute("SELECT PolicyValue FROM dbo.SystemPolicies WHERE PolicyKey = ?;", (k,))
                erow = cur.fetchone()
                old_v = str(erow[0]) if erow else ""
                if erow:
                    cur.execute(
                        "UPDATE dbo.SystemPolicies SET PolicyValue = ?, Revision = ?, UpdatedBy = ?, UpdatedAt = SYSDATETIME() WHERE PolicyKey = ?;",
                        (new_v, new_rev, actor_id, k),
                    )
                else:
                    cur.execute(
                        "INSERT INTO dbo.SystemPolicies (PolicyKey, PolicyValue, Category, Revision, UpdatedBy) VALUES (?, ?, ?, ?, ?);",
                        (k, new_v, spec["category"], new_rev, actor_id),
                    )
                if old_v != new_v:
                    changes.append(f"{k}:{old_v}->{new_v}")
            next_preset = preset_override or "CUSTOM"
            cur.execute(
                "UPDATE dbo.SystemPolicyState SET Revision = ?, ActivePreset = ?, UpdatedBy = ?, UpdatedAt = SYSDATETIME() WHERE StateId = 1;",
                (new_rev, next_preset, actor_id),
            )
            detail = f"تحديث إعدادات المنشأة (مراجعة {new_rev}): " + (", ".join(changes[:12]) if changes else "تأكيد القيم")
            self.store.write_audit_log("SystemPolicies", 1, "EDIT", detail[:480], actor_id)
        return self.get_effective_policies()

    def apply_preset(self, preset_code: str, actor_id: int, expected_revision: Optional[int] = None) -> Dict[str, Any]:
        diff = self.preview_preset_diff(preset_code)
        code = diff["preset_code"]
        updated = self.update_policies(
            PRESETS[code]["values"],
            actor_id=actor_id,
            expected_revision=expected_revision,
            preset_override=code,
        )
        return {"ok": True, "diff": diff, "policies": updated}
