"""Smart Bulk Import Studio Engine (v12.0) — SQL Server & Demo Mode.

Provides:
  - Official RTL Excel templates with DataValidation dropdowns (openpyxl, 0 external deps)
  - Strict Dry-Run Preview with Arabic normalization, formula-injection sanitization,
    5,000-row / 10MB guardrails, in-file duplicate detection, and Kahn's Topological Sort
    with multi-level cycle detection for hierarchical Stores & Categories
  - Atomic Commit (single SQL Server transaction COMMIT/ROLLBACK; snapshot rollback in Demo)
  - Styled RTL Errors Excel exporter for rapid user correction
"""
from __future__ import annotations

import copy
import hashlib
from uuid import UUID
from .amounts import decimal_value, legacy_exact_number, positive_amount, product
from .validators import nvarchar, validate_iso_date
from .posting_transaction import financial_operation
import io
import re
from collections import deque
from typing import Any, Dict, List, Optional, Tuple

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from .db import DataStore, DemoDataStore, SqlServerDataStore
from .master_store import LOOKUP_TABLES, MasterDataService

MAX_IMPORT_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_IMPORT_ROWS = 5000
PREVIEW_MAX_RETURN_ROWS = 500

# Arabic diacritics & tatweel regex
_AR_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670\u0640]")
_WHITESPACE_RE = re.compile(r"\s+")
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

ENTITY_SPECS: Dict[str, Dict[str, Any]] = {
    "stores": {
        "label_ar": "شجرة المخازن",
        "screen": "Stores",
        "fallback_screen": None,
        "audit_table": "Stores",
        "filename": "template_stores.xlsx",
        "hierarchical": True,
        "columns": [
            {"key": "code", "header": "كود المخزن (اختياري)", "required": False, "width": 22, "aliases": ["كود المخزن", "الكود", "store_code", "code"]},
            {"key": "name", "header": "اسم المخزن", "required": True, "width": 34, "aliases": ["اسم المخزن", "المخزن", "store_name", "name"]},
            {"key": "parent", "header": "كود أو اسم المخزن الأب (اختياري)", "required": False, "width": 34, "aliases": ["المخزن الأب", "كود أو اسم المخزن الأب", "الأب", "parent_store", "parent"]},
            {"key": "active", "header": "نشط (نعم/لا)", "required": False, "width": 16, "aliases": ["نشط", "الحالة", "is_active", "active"]},
        ],
        "example": ["MAIN-000101", "المخزن الإقليمي الأول", "", "نعم"],
        "example2": ["SUB-000102", "مستودع اللوازم الفنية", "MAIN-000101", "نعم"],
    },
    "categories": {
        "label_ar": "شجرة التصنيفات",
        "screen": "Categories",
        "fallback_screen": None,
        "audit_table": "ItemCategories",
        "filename": "template_categories.xlsx",
        "hierarchical": True,
        "columns": [
            {"key": "code", "header": "كود التصنيف (اختياري)", "required": False, "width": 24, "aliases": ["كود التصنيف", "الكود", "category_code", "code"]},
            {"key": "name", "header": "اسم التصنيف", "required": True, "width": 34, "aliases": ["اسم التصنيف", "التصنيف", "category_name", "name"]},
            {"key": "parent", "header": "كود أو اسم التصنيف الأب (اختياري)", "required": False, "width": 34, "aliases": ["التصنيف الأب", "كود أو اسم التصنيف الأب", "الأب", "parent_category", "parent"]},
            {"key": "active", "header": "نشط (نعم/لا)", "required": False, "width": 16, "aliases": ["نشط", "الحالة", "is_active", "active"]},
        ],
        "example": ["CAT-MAIN-000101", "المستلزمات الكهربائية", "", "نعم"],
        "example2": ["CAT-SUB-000102", "الكابلات والأسلاك", "CAT-MAIN-000101", "نعم"],
    },
    "units": {
        "label_ar": "وحدات القياس",
        "screen": "Units",
        "fallback_screen": None,
        "audit_table": "Units",
        "filename": "template_units.xlsx",
        "hierarchical": False,
        "columns": [
            {"key": "name", "header": "اسم الوحدة", "required": True, "width": 30, "aliases": ["اسم الوحدة", "الوحدة", "unit_name", "name"]},
            {"key": "active", "header": "نشط (نعم/لا)", "required": False, "width": 16, "aliases": ["نشط", "نشطة", "الحالة", "is_active", "active"]},
        ],
        "example": ["صندوق", "نعم"],
    },
    "items": {
        "label_ar": "الأصناف والوحدات",
        "screen": "Items",
        "fallback_screen": None,
        "audit_table": "Items",
        "filename": "template_items.xlsx",
        "hierarchical": False,
        "columns": [
            {"key": "code", "header": "كود الصنف / الباركود", "required": True, "width": 26, "aliases": ["كود الصنف / الباركود", "كود الصنف", "الباركود", "الكود", "item_code", "code"]},
            {"key": "name", "header": "اسم الصنف", "required": True, "width": 36, "aliases": ["اسم الصنف", "الصنف", "item_name", "name"]},
            {"key": "category", "header": "التصنيف", "required": True, "width": 28, "aliases": ["التصنيف", "اسم التصنيف", "كود التصنيف", "category", "category_name"]},
            {"key": "unit", "header": "الوحدة الافتراضية", "required": True, "width": 24, "aliases": ["الوحدة الافتراضية", "الوحدة", "اسم الوحدة", "unit", "unit_name"]},
            {"key": "active", "header": "نشط (نعم/لا)", "required": False, "width": 16, "aliases": ["نشط", "الحالة", "is_active", "active"]},
        ],
        "example": ["ITEM-000501", "ورق طباعة A4 فاخر", "قرطاسية ومطبوعات", "رزمة ورق", "نعم"],
    },
    "vehicles": {
        "label_ar": "المركبات",
        "screen": "Vehicles",
        "fallback_screen": "TransactionLookups",
        "audit_table": "Vehicles",
        "filename": "template_vehicles.xlsx",
        "hierarchical": False,
        "columns": [
            {"key": "unique_no", "header": "الرقم المميز", "required": True, "width": 20, "aliases": ["الرقم المميز", "رقم المركبة", "unique_no", "code"]},
            {"key": "plate_no", "header": "رقم اللوحة", "required": False, "width": 22, "aliases": ["رقم اللوحة", "اللوحة", "plate_no"]},
            {"key": "vehicle_type", "header": "نوع المركبة", "required": False, "width": 24, "aliases": ["نوع المركبة", "النوع", "vehicle_type"]},
            {"key": "model", "header": "الموديل", "required": False, "width": 20, "aliases": ["الموديل", "model"]},
            {"key": "color", "header": "اللون", "required": False, "width": 16, "aliases": ["اللون", "color"]},
            {"key": "manufacture_year", "header": "سنة الصنع", "required": False, "width": 14, "aliases": ["سنة الصنع", "السنة", "manufacture_year", "year"]},
            {"key": "active", "header": "نشط (نعم/لا)", "required": False, "width": 16, "aliases": ["نشط", "نشطة", "الحالة", "is_active", "active"]},
        ],
        "example": ["VEH-101", "لوحة 44510", "تويوتا هايلوكس", "Hilux 4x4", "أبيض", 2024, "نعم"],
    },
    "directors": {
        "label_ar": "الموجّهون",
        "screen": "TransactionDirectors",
        "fallback_screen": "TransactionLookups",
        "audit_table": "TransactionDirectors",
        "filename": "template_directors.xlsx",
        "hierarchical": False,
        "lookup_kind": "directors",
        "columns": [
            {"key": "name", "header": "الاسم", "required": True, "width": 36, "aliases": ["الاسم", "اسم الموجّه", "اسم الموجه", "name"]},
            {"key": "active", "header": "نشط (نعم/لا)", "required": False, "width": 16, "aliases": ["نشط", "الحالة", "is_active", "active"]},
        ],
        "example": ["مدير عام العمليات واللوجستيات", "نعم"],
    },
    "entities": {
        "label_ar": "الجهات",
        "screen": "DirectedEntities",
        "fallback_screen": "TransactionLookups",
        "audit_table": "DirectedEntities",
        "filename": "template_entities.xlsx",
        "hierarchical": False,
        "lookup_kind": "entities",
        "columns": [
            {"key": "name", "header": "الاسم", "required": True, "width": 36, "aliases": ["الاسم", "اسم الجهة", "الجهة", "name"]},
            {"key": "active", "header": "نشط (نعم/لا)", "required": False, "width": 16, "aliases": ["نشط", "الحالة", "is_active", "active"]},
        ],
        "example": ["إدارة الصيانة والتشغيل", "نعم"],
    },
    "drivers": {
        "label_ar": "السائقون",
        "screen": "Drivers",
        "fallback_screen": "TransactionLookups",
        "audit_table": "Drivers",
        "filename": "template_drivers.xlsx",
        "hierarchical": False,
        "lookup_kind": "drivers",
        "columns": [
            {"key": "name", "header": "الاسم", "required": True, "width": 34, "aliases": ["الاسم", "اسم السائق", "السائق", "name"]},
            {"key": "active", "header": "نشط (نعم/لا)", "required": False, "width": 16, "aliases": ["نشط", "الحالة", "is_active", "active"]},
        ],
        "example": ["سالم عبده الحداد", "نعم"],
    },
    "coa": {
        "label_ar": "شجرة الحسابات",
        "screen": "ChartOfAccounts",
        "fallback_screen": None,
        "audit_table": "ChartOfAccounts",
        "filename": "template_chart_of_accounts.xlsx",
        "hierarchical": True,
        "columns": [
            {"key": "code", "header": "كود الحساب", "required": True, "width": 18, "aliases": ["كود الحساب", "رمز الحساب", "الكود", "account_code", "code"]},
            {"key": "name", "header": "اسم الحساب", "required": True, "width": 34, "aliases": ["اسم الحساب", "الحساب", "account_name", "name"]},
            {"key": "parent", "header": "كود أو اسم الحساب الأب", "required": False, "width": 28, "aliases": ["الحساب الأب", "كود أو اسم الحساب الأب", "الأب", "parent"]},
            {"key": "root_type", "header": "المجموعة الرئيسية", "required": False, "width": 22, "aliases": ["المجموعة الرئيسية", "الأصل", "النوع", "root_type"]},
            {"key": "is_posting", "header": "قابل للترحيل (نعم/لا)", "required": False, "width": 18, "aliases": ["قابل للترحيل", "ترحيل", "is_posting"]},
            {"key": "require_cc", "header": "يتطلب مركز تكلفة (نعم/لا)", "required": False, "width": 22, "aliases": ["يتطلب مركز تكلفة", "مركز تكلفة", "require_cc"]},
            {"key": "active", "header": "نشط (نعم/لا)", "required": False, "width": 14, "aliases": ["نشط", "الحالة", "is_active", "active"]},
        ],
        "example": ["520205", "مصروفات الاتصالات والإنترنت", "5202", "المصروفات والتكاليف", "نعم", "نعم", "نعم"],
        "example2": ["520206", "مصروفات الضيافة والنثريات", "5202", "المصروفات والتكاليف", "نعم", "لا", "نعم"],
    },
    "cost_centers": {
        "label_ar": "مراكز التكلفة",
        "screen": "CostCenters",
        "fallback_screen": None,
        "audit_table": "CostCenters",
        "filename": "template_cost_centers.xlsx",
        "hierarchical": True,
        "columns": [
            {"key": "code", "header": "كود المركز (اختياري)", "required": False, "width": 20, "aliases": ["كود المركز", "الكود", "center_code", "code"]},
            {"key": "name", "header": "اسم مركز التكلفة", "required": True, "width": 34, "aliases": ["اسم مركز التكلفة", "المركز", "center_name", "name"]},
            {"key": "parent", "header": "كود أو اسم المركز الأب (اختياري)", "required": False, "width": 30, "aliases": ["المركز الأب", "الأب", "parent"]},
            {"key": "branch", "header": "كود أو اسم الفرع (اختياري)", "required": False, "width": 24, "aliases": ["الفرع", "كود أو اسم الفرع", "branch"]},
            {"key": "active", "header": "نشط (نعم/لا)", "required": False, "width": 14, "aliases": ["نشط", "الحالة", "is_active", "active"]},
        ],
        "example": ["CC-10", "إدارة التوزيع الميداني", "", "BR-01", "نعم"],
        "example2": ["CC-11", "فريق التوزيع الشمالي", "CC-10", "BR-01", "نعم"],
    },
    "journals": {
        "label_ar": "قيود اليومية والأرصدة الافتتاحية",
        "screen": "GeneralJournal",
        "fallback_screen": None,
        "audit_table": "JournalHeaders",
        "filename": "template_journals.xlsx",
        "hierarchical": False,
        "columns": [
            {"key": "voucher_ref", "header": "رقم القيد المرجعي", "required": True, "width": 18, "aliases": ["رقم القيد المرجعي", "رقم القيد", "المرجع", "voucher_ref", "ref"]},
            {"key": "journal_date", "header": "تاريخ القيد", "required": True, "width": 16, "aliases": ["تاريخ القيد", "التاريخ", "journal_date", "date"]},
            {"key": "description", "header": "البيان", "required": True, "width": 32, "aliases": ["البيان", "الوصف", "description"]},
            {"key": "account_code", "header": "كود الحساب", "required": True, "width": 16, "aliases": ["كود الحساب", "رمز الحساب", "account_code"]},
            {"key": "debit", "header": "مدين", "required": False, "width": 16, "aliases": ["مدين", "debit"]},
            {"key": "credit", "header": "دائن", "required": False, "width": 16, "aliases": ["دائن", "credit"]},
            {"key": "currency_code", "header": "العملة (اختياري)", "required": False, "width": 14, "aliases": ["العملة", "رمز العملة", "كود العملة", "currency_code", "currency"]},
            {"key": "exchange_rate", "header": "سعر الصرف (اختياري)", "required": False, "width": 16, "aliases": ["سعر الصرف", "exchange_rate", "rate"]},
            {"key": "cost_center_code", "header": "مركز التكلفة (اختياري)", "required": False, "width": 18, "aliases": ["مركز التكلفة", "كود مركز التكلفة", "cost_center_code"]},
            {"key": "line_notes", "header": "ملاحظة السطر", "required": False, "width": 24, "aliases": ["ملاحظة السطر", "ملاحظات", "line_notes"]},
        ],
        "example": ["OP-001", "2026-01-01", "قيد رصيد افتتاحي تجريبي", "1105", 500000, 0, "", "", "", "رصيد مخزون أول المدة"],
        "example2": ["OP-001", "2026-01-01", "قيد رصيد افتتاحي تجريبي", "3101", 0, 500000, "", "", "", "مقابل رأس المال"],
    },
    "sectors": {
        "label_ar": "القطاعات",
        "screen": "Sectors",
        "fallback_screen": "TransactionLookups",
        "audit_table": "Sectors",
        "filename": "template_sectors.xlsx",
        "hierarchical": False,
        "lookup_kind": "sectors",
        "columns": [
            {"key": "name", "header": "الاسم", "required": True, "width": 34, "aliases": ["الاسم", "اسم القطاع", "القطاع", "name"]},
            {"key": "active", "header": "نشط (نعم/لا)", "required": False, "width": 16, "aliases": ["نشط", "الحالة", "is_active", "active"]},
        ],
        "example": ["قطاع الإمداد والتموين", "نعم"],
    },
}


def resolve_entity_key(entity: str) -> str:
    """Normalize and validate entity identifier."""
    clean = (entity or "").strip().lower()
    if clean.startswith("lookups:"):
        clean = clean.split(":", 1)[1].strip()
    if clean not in ENTITY_SPECS:
        raise ValueError("نوع الكيان المطلوب للاستيراد غير مدعوم.")
    return clean


def norm_arabic_key(text: Any) -> str:
    """Normalize Arabic/Latin strings for reliable duplicate & reference matching."""
    if text is None:
        return ""
    s = str(text).strip()
    s = _AR_DIACRITICS_RE.sub("", s)
    s = s.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    s = s.replace("ة", "ه").replace("ى", "ي")
    s = _WHITESPACE_RE.sub(" ", s).strip().lower()
    return s


def sanitize_cell_text(val: Any) -> str:
    """Trim whitespace and strip Excel Formula Injection prefixes (= + - @)."""
    if val is None:
        return ""
    if isinstance(val, bool):
        return "نعم" if val else "لا"
    if isinstance(val, (int, float)):
        if isinstance(val, float) and val.is_integer():
            s = str(int(val))
        else:
            s = str(val)
    else:
        s = str(val)
    s = s.replace("\x00", "").strip()
    while s and s[0] in _FORMULA_PREFIXES:
        s = s[1:].lstrip()
    s = _WHITESPACE_RE.sub(" ", s).strip()
    return s


def sanitize_code_text(val: Any) -> str:
    """Sanitize an identifier/barcode code while preserving uppercase ASCII/digits/dashes."""
    s = sanitize_cell_text(val)
    return s.strip()


def parse_active_flag(val: Any) -> Tuple[bool, Optional[str]]:
    """Parse Arabic/English boolean flag; empty defaults to True."""
    raw = sanitize_cell_text(val)
    if not raw:
        return True, None
    key = norm_arabic_key(raw)
    if key in ("نعم", "نشط", "نشطه", "فعال", "فعاله", "1", "true", "yes", "y", "active"):
        return True, None
    if key in ("لا", "موقوف", "موقوفه", "غير نشط", "غير نشطه", "0", "false", "no", "n", "inactive"):
        return False, None
    return True, f"قيمة حقل «نشط» غير صالحة ({raw})؛ استخدم «نعم» أو «لا»."


class BulkImportService:
    """Zero-Error Smart Bulk Import Service for SQL Server & Demo Mode."""

    def __init__(self, store: DataStore, master_svc: MasterDataService, acct_svc: Any = None, gl_svc: Any = None):
        self.store = store
        self.master = master_svc
        self.acct = acct_svc
        self.gl = gl_svc
        self.approvals = None
        self.is_demo = isinstance(store, DemoDataStore)

    # ------------------------------------------------------------------
    # 1. OFFICIAL RTL EXCEL TEMPLATE GENERATOR
    # ------------------------------------------------------------------
    def build_template_xlsx(self, entity: str) -> Tuple[bytes, str]:
        ekey = resolve_entity_key(entity)
        spec = ENTITY_SPECS[ekey]
        wb = Workbook()
        try:
            ws = wb.active
            ws.title = "البيانات"
            ws.views.sheetView[0].rightToLeft = True
            ws.freeze_panes = "A2"

            header_fill = PatternFill(start_color="0F3D33", end_color="0F3D33", fill_type="solid")
            header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
            example_fill = PatternFill(start_color="F0FAF6", end_color="F0FAF6", fill_type="solid")
            example_font = Font(name="Calibri", size=11, color="0F2B24")
            thin = Side(border_style="thin", color="CBD5E1")
            border = Border(left=thin, right=thin, top=thin, bottom=thin)

            cols = spec["columns"]
            for idx, col in enumerate(cols, start=1):
                cell = ws.cell(row=1, column=idx, value=col["header"])
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                cell.border = border
                ws.column_dimensions[get_column_letter(idx)].width = col["width"]
            ws.row_dimensions[1].height = 28

            # Sample rows (real active values for items if available)
            ex1 = list(spec["example"])
            if ekey == "items":
                cats = [c for c in self.master.list_categories(include_inactive=False)]
                units = [u for u in self.master.list_units(include_inactive=False)]
                if cats:
                    ex1[2] = cats[0]["category_name"]
                if units:
                    ex1[3] = units[0]["unit_name"]

            sample_rows = [ex1]
            if "example2" in spec:
                sample_rows.append(list(spec["example2"]))

            for r_offset, srow in enumerate(sample_rows, start=2):
                for c_idx, val in enumerate(srow, start=1):
                    c = ws.cell(row=r_offset, column=c_idx, value=val)
                    c.fill = example_fill
                    c.font = example_font
                    c.alignment = Alignment(horizontal="right", vertical="center")
                    c.border = border
                ws.row_dimensions[r_offset].height = 22

            # DataValidation for active column
            active_col_idx = next((i + 1 for i, c in enumerate(cols) if c["key"] == "active"), None)
            if active_col_idx:
                col_ltr = get_column_letter(active_col_idx)
                dv_active = DataValidation(type="list", formula1='"نعم,لا"', allow_blank=True)
                dv_active.promptTitle = "الحالة"
                dv_active.prompt = "اختر نعم أو لا"
                dv_active.errorTitle = "قيمة غير صالحة"
                dv_active.error = "يرجى اختيار نعم أو لا فقط"
                ws.add_data_validation(dv_active)
                dv_active.add(f"{col_ltr}2:{col_ltr}5001")

            # Live reference lists sheet for items / stores / categories
            if ekey == "items":
                ref_ws = wb.create_sheet(title="قوائم_النظام")
                ref_ws.views.sheetView[0].rightToLeft = True
                ref_ws.cell(row=1, column=1, value="التصنيفات المتاحة").font = header_font
                ref_ws.cell(row=1, column=1).fill = header_fill
                ref_ws.cell(row=1, column=2, value="الوحدات المتاحة").font = header_font
                ref_ws.cell(row=1, column=2).fill = header_fill
                ref_ws.column_dimensions["A"].width = 34
                ref_ws.column_dimensions["B"].width = 24

                cats = [c["category_name"] for c in self.master.list_categories(include_inactive=False)]
                units = [u["unit_name"] for u in self.master.list_units(include_inactive=False)]
                for i, cname in enumerate(cats, start=2):
                    ref_ws.cell(row=i, column=1, value=cname)
                for i, uname in enumerate(units, start=2):
                    ref_ws.cell(row=i, column=2, value=uname)

                if cats:
                    dv_cat = DataValidation(
                        type="list",
                        formula1=f"='قوائم_النظام'!$A$2:$A${len(cats) + 1}",
                        allow_blank=False,
                    )
                    dv_cat.errorTitle = "تصنيف غير مطابق"
                    dv_cat.error = "اختر تصنيفاً من القائمة المعتمدة في النظام"
                    ws.add_data_validation(dv_cat)
                    dv_cat.add("C2:C5001")
                if units:
                    dv_unit = DataValidation(
                        type="list",
                        formula1=f"='قوائم_النظام'!$B$2:$B${len(units) + 1}",
                        allow_blank=False,
                    )
                    dv_unit.errorTitle = "وحدة غير مطابقة"
                    dv_unit.error = "اختر وحدة قياس من القائمة المعتمدة في النظام"
                    ws.add_data_validation(dv_unit)
                    dv_unit.add("D2:D5001")
            elif ekey in ("stores", "categories"):
                ref_ws = wb.create_sheet(title="القائمة_الحالية")
                ref_ws.views.sheetView[0].rightToLeft = True
                ref_ws.cell(row=1, column=1, value="الكود").font = header_font
                ref_ws.cell(row=1, column=1).fill = header_fill
                ref_ws.cell(row=1, column=2, value="الاسم").font = header_font
                ref_ws.cell(row=1, column=2).fill = header_fill
                ref_ws.column_dimensions["A"].width = 22
                ref_ws.column_dimensions["B"].width = 36
                existing = (
                    self.master.list_stores(include_inactive=True)
                    if ekey == "stores"
                    else self.master.list_categories(include_inactive=True)
                )
                code_k = "store_code" if ekey == "stores" else "category_code"
                name_k = "store_name" if ekey == "stores" else "category_name"
                for i, row in enumerate(existing, start=2):
                    ref_ws.cell(row=i, column=1, value=row.get(code_k, ""))
                    ref_ws.cell(row=i, column=2, value=row.get(name_k, ""))

            # Instructions sheet
            inst = wb.create_sheet(title="التعليمات")
            inst.views.sheetView[0].rightToLeft = True
            inst.column_dimensions["A"].width = 28
            inst.column_dimensions["B"].width = 78
            inst.cell(row=1, column=1, value="البند").fill = header_fill
            inst.cell(row=1, column=1).font = header_font
            inst.cell(row=1, column=2, value="التعليمات الإرشادية").fill = header_fill
            inst.cell(row=1, column=2).font = header_font
            notes = [
                ("الكيان المستهدف", spec["label_ar"]),
                ("صيغة الملف المقبولة", "ملفات Excel بصيغة .xlsx فقط، بحد أقصى 10 ميجابايت و5,000 صف للدفعة الواحدة."),
                ("الصف الأول", "يُرجى عدم تعديل عناوين الأعمدة في الصف الأول لضمان المطابقة الآلية الدقيقة."),
                ("الصفوف التجريبية", "يمكنك استبدال الصفوف الملوّنة بالأخضر الفاتح ببياناتك الحقيقية أو حذفها."),
                ("الأمان والتعقيم", "يمنع إدخال صيغ Excel في بداية النصوص (= + - @)؛ يقوم النظام بتعقيمها تلقائياً."),
            ]
            if spec["hierarchical"]:
                notes.append((
                    "الشجرة الهرمية (الأب والابن)",
                    "يمكنك ترتيب الصفوف بأي تسلسل؛ يقوم المحرك بفرزها طوبولوجياً (الأب قبل الابن) واكتشاف أي دورات شجرية قبل الحفظ.",
                ))
            for idx, (k, v) in enumerate(notes, start=2):
                c1 = inst.cell(row=idx, column=1, value=k)
                c2 = inst.cell(row=idx, column=2, value=v)
                c1.font = Font(name="Calibri", size=11, bold=True)
                c2.font = Font(name="Calibri", size=11)
                c1.alignment = Alignment(horizontal="right", vertical="center")
                c2.alignment = Alignment(horizontal="right", vertical="center", wrap_text=True)
                inst.row_dimensions[idx].height = 24

            buf = io.BytesIO()
            wb.save(buf)
            return buf.getvalue(), spec["filename"]
        finally:
            wb.close()

    # ------------------------------------------------------------------
    # 2. EXCEL PARSER + DRY-RUN PREVIEW ENGINE
    # ------------------------------------------------------------------
    def _parse_workbook_rows(self, ekey: str, file_bytes: bytes) -> List[Dict[str, Any]]:
        if not file_bytes:
            raise ValueError("الملف المرفوع فارغ؛ يرجى اختيار ملف Excel (.xlsx) صالح.")
        if len(file_bytes) > MAX_IMPORT_BYTES:
            raise ValueError("حجم الملف يتجاوز الحد الأقصى المسموح به (10 ميجابايت).")
        if not file_bytes.startswith(b"PK\x03\x04"):
            raise ValueError("صيغة الملف غير مدعومة؛ يُقبل فقط ملفات Excel الحديثة بامتداد (.xlsx).")

        spec = ENTITY_SPECS[ekey]
        cols = spec["columns"]

        try:
            wb = load_workbook(io.BytesIO(file_bytes), data_only=True)
            wb_raw = load_workbook(io.BytesIO(file_bytes), data_only=False)
        except Exception as exc:
            raise ValueError("تعذّر قراءة ملف Excel؛ تأكد أن الملف غير تالف وغير محمي بكلمة مرور.") from exc

        try:
            ws = wb["البيانات"] if "البيانات" in wb.sheetnames else wb.active
            ws_raw = wb_raw["البيانات"] if "البيانات" in wb_raw.sheetnames else wb_raw.active
            header_row = [ws.cell(row=1, column=c).value for c in range(1, ws.max_column + 1)]
            if not any(h is not None and str(h).strip() for h in header_row):
                raise ValueError("الصف الأول في الملف لا يحتوي على عناوين أعمدة؛ استخدم القالب الرسمي للنظام.")

            # Map column index -> field key
            alias_map: Dict[str, str] = {}
            for col in cols:
                alias_map[norm_arabic_key(col["header"])] = col["key"]
                for al in col["aliases"]:
                    alias_map[norm_arabic_key(al)] = col["key"]

            col_index_by_key: Dict[str, int] = {}
            for idx, raw_h in enumerate(header_row, start=1):
                nk = norm_arabic_key(raw_h)
                if nk in alias_map and alias_map[nk] in col_index_by_key:
                    raise ValueError(f"يوجد أكثر من عمود للحقل {alias_map[nk]}. يرجى تصحيح العناوين.")
                if nk in alias_map:
                    col_index_by_key[alias_map[nk]] = idx

            missing_headers = [c["header"] for c in cols if c["required"] and c["key"] not in col_index_by_key]
            if missing_headers:
                raise ValueError(
                    "الملف لا يطابق القالب الرسمي — الأعمدة الإلزامية المفقودة: "
                    + "، ".join(missing_headers)
                )

            parsed: List[Dict[str, Any]] = []
            for r in range(2, ws.max_row + 1):
                raw_vals = {}
                any_non_empty = False
                for col in cols:
                    cidx = col_index_by_key.get(col["key"])
                    if ekey == "journals" and cidx and ws_raw.cell(row=r,column=cidx).data_type == "f":
                        raise ValueError(f"الصف {r}: يلزم إدخال قيمة ثابتة بدلاً من صيغة Excel للقيد.")
                    val = ws.cell(row=r, column=cidx).value if cidx else None
                    if val is None and cidx:
                        raw_val = ws_raw.cell(row=r, column=cidx).value
                        if raw_val is not None:
                            val = raw_val
                    if val is not None and str(val).strip() != "":
                        any_non_empty = True
                    raw_vals[col["key"]] = val
                if not any_non_empty:
                    continue
                if len(parsed) >= MAX_IMPORT_ROWS:
                    raise ValueError(
                        f"يتجاوز الملف الحد الأقصى المسموح به للدفعة الواحدة ({MAX_IMPORT_ROWS:,} صف)."
                    )
                raw_vals["_row_num"] = r
                parsed.append(raw_vals)

            if not parsed:
                raise ValueError("الملف لا يحتوي على أي صفوف بيانات للاستيراد (تأكد من إضافة البيانات أسفل الصف الأول).")
            return parsed
        finally:
            wb.close()
            wb_raw.close()

    def preview_import(
        self,
        entity: str,
        file_bytes: bytes,
        duplicate_mode: str = "skip",
    ) -> Dict[str, Any]:
        """Validate & classify every row without writing anything to the database."""
        ekey = resolve_entity_key(entity)
        dup_mode = (duplicate_mode or "skip").strip().lower()
        if dup_mode not in ("skip", "update"):
            raise ValueError("سياسة التكرار غير صالحة؛ القيم المقبولة: skip أو update.")

        spec = ENTITY_SPECS[ekey]
        raw_rows = self._parse_workbook_rows(ekey, file_bytes)

        if ekey in ("stores", "categories"):
            analyzed = self._analyze_hierarchical(ekey, raw_rows, dup_mode)
        elif ekey in ("coa", "cost_centers"):
            analyzed = self._analyze_accounting_tree(ekey, raw_rows, dup_mode)
        elif ekey == "journals":
            analyzed = self._analyze_journals(raw_rows)
        elif ekey == "units":
            analyzed = self._analyze_units(raw_rows, dup_mode)
        elif ekey == "items":
            analyzed = self._analyze_items(raw_rows, dup_mode)
        elif ekey == "vehicles":
            analyzed = self._analyze_vehicles(raw_rows, dup_mode)
        else:
            analyzed = self._analyze_lookup(ekey, raw_rows, dup_mode)

        summary = {"new": 0, "update": 0, "skip": 0, "error": 0}
        for row in analyzed:
            st = row["status"]
            if st == "NEW":
                summary["new"] += 1
            elif st == "UPDATE":
                summary["update"] += 1
            elif st == "SKIP":
                summary["skip"] += 1
            else:
                summary["error"] += 1

        error_rows = [r for r in analyzed if r["status"] == "ERROR"]
        return {
            "entity": ekey,
            "entity_label": spec["label_ar"],
            "duplicate_mode": dup_mode,
            "total_rows": len(analyzed),
            "summary": summary,
            "can_commit": summary["error"] == 0 and (summary["new"] + summary["update"]) > 0,
            "truncated": len(analyzed) > PREVIEW_MAX_RETURN_ROWS,
            "columns": [{"key": c["key"], "header": c["header"]} for c in spec["columns"]],
            "rows": analyzed[:PREVIEW_MAX_RETURN_ROWS],
            "error_rows": error_rows,
            "_all_rows": analyzed,
        }

    # --- Hierarchical Analyzer (Stores & Categories) with Topological Sort & Cycle Guard ---
    def _analyze_hierarchical(
        self, ekey: str, raw_rows: List[Dict[str, Any]], dup_mode: str
    ) -> List[Dict[str, Any]]:
        is_store = ekey == "stores"
        existing = (
            self.master.list_stores(include_inactive=True)
            if is_store
            else self.master.list_categories(include_inactive=True)
        )
        id_k = "store_id" if is_store else "category_id"
        code_k = "store_code" if is_store else "category_code"
        name_k = "store_name" if is_store else "category_name"
        parent_k = "parent_store_id" if is_store else "parent_category_id"

        existing_by_code: Dict[str, Dict[str, Any]] = {}
        existing_by_name: Dict[str, Dict[str, Any]] = {}
        existing_by_id: Dict[int, Dict[str, Any]] = {}
        for r in existing:
            existing_by_id[int(r[id_k])] = r
            ck = norm_arabic_key(r.get(code_k))
            nk = norm_arabic_key(r.get(name_k))
            if ck:
                existing_by_code[ck] = r
            if nk:
                existing_by_name[nk] = r

        # Pass 1: sanitize, basic field validation, in-file duplicate check
        nodes: List[Dict[str, Any]] = []
        seen_codes: Dict[str, int] = {}
        seen_names: Dict[str, int] = {}
        file_index_by_code: Dict[str, int] = {}
        file_index_by_name: Dict[str, int] = {}

        for idx, raw in enumerate(raw_rows):
            row_num = int(raw["_row_num"])
            code = sanitize_code_text(raw.get("code"))
            name = sanitize_cell_text(raw.get("name"))
            parent_ref = sanitize_cell_text(raw.get("parent"))
            is_active, active_err = parse_active_flag(raw.get("active"))

            errors: List[str] = []
            if not name:
                errors.append("الاسم إلزامي ولا يمكن تركه فارغاً.")
            elif len(name) > 150:
                errors.append("الاسم يتجاوز الحد الأقصى (150 حرفاً).")
            if len(code) > 50:
                errors.append("الكود يتجاوز الحد الأقصى (50 حرفاً).")
            if active_err:
                errors.append(active_err)

            ck = norm_arabic_key(code)
            nk = norm_arabic_key(name)

            if ck:
                if ck in seen_codes:
                    errors.append(f"الكود ({code}) مكرر داخل نفس الملف (سبق في الصف {seen_codes[ck]}).")
                else:
                    seen_codes[ck] = row_num
                    file_index_by_code[ck] = idx
            if nk:
                if nk in seen_names:
                    errors.append(f"الاسم ({name}) مكرر داخل نفس الملف (سبق في الصف {seen_names[nk]}).")
                else:
                    seen_names[nk] = row_num
                    file_index_by_name[nk] = idx

            # Match against existing DB
            matched = None
            if ck and ck in existing_by_code:
                matched = existing_by_code[ck]
            elif nk and nk in existing_by_name:
                matched = existing_by_name[nk]

            if matched and ck and nk:
                other_by_name = existing_by_name.get(nk)
                if other_by_name and int(other_by_name[id_k]) != int(matched[id_k]):
                    errors.append(f"الاسم ({name}) مستخدم بالفعل لسجل آخر في النظام.")

            node = {
                "_idx": idx,
                "row_num": row_num,
                "data": {
                    "code": code,
                    "name": name,
                    "parent": parent_ref,
                    "active": "نعم" if is_active else "لا",
                },
                "parsed": {
                    "code": code,
                    "name": name,
                    "parent_ref": parent_ref,
                    "is_active": is_active,
                    "existing_id": int(matched[id_k]) if matched else None,
                    "existing_code": matched.get(code_k) if matched else None,
                    "resolved_parent_db_id": None,
                    "resolved_parent_file_idx": None,
                },
                "errors": errors,
                "status": "ERROR" if errors else ("NEW" if not matched else ("UPDATE" if dup_mode == "update" else "SKIP")),
                "reason": "؛ ".join(errors) if errors else (
                    "سجل جديد جاهز للإضافة" if not matched else (
                        "سجل موجود — سيتم تحديثه" if dup_mode == "update" else "سجل موجود مسبقاً — سيتم تخطيه"
                    )
                ),
            }
            nodes.append(node)

        # Helper: check existing DB ancestry for cycle when updating an existing node
        def _is_db_descendant(candidate_parent_id: int, target_id: int) -> bool:
            cur = existing_by_id.get(candidate_parent_id)
            visited = set()
            while cur and int(cur[id_k]) not in visited:
                cid = int(cur[id_k])
                if cid == target_id:
                    return True
                visited.add(cid)
                pid = cur.get(parent_k)
                cur = existing_by_id.get(int(pid)) if pid is not None else None
            return False

        # Pass 2: resolve parent links (in-file first, then DB) & build dependency graph
        adj: Dict[int, List[int]] = {i: [] for i in range(len(nodes))}
        in_deg: Dict[int, int] = {i: 0 for i in range(len(nodes))}

        for idx, node in enumerate(nodes):
            if node["status"] == "ERROR":
                continue
            pref = node["parsed"]["parent_ref"]
            if not pref:
                continue
            pk = norm_arabic_key(pref)
            # Check self-reference
            my_ck = norm_arabic_key(node["parsed"]["code"])
            my_nk = norm_arabic_key(node["parsed"]["name"])
            if (my_ck and pk == my_ck) or (my_nk and pk == my_nk):
                node["errors"].append("لا يمكن ربط العنصر بنفسه كأب (دورة شجرية مباشرة).")
                node["status"] = "ERROR"
                node["reason"] = "؛ ".join(node["errors"])
                continue

            parent_file_idx = file_index_by_code.get(pk)
            if parent_file_idx is None:
                parent_file_idx = file_index_by_name.get(pk)

            if parent_file_idx is not None:
                if parent_file_idx == idx:
                    node["errors"].append("لا يمكن ربط العنصر بنفسه كأب (دورة شجرية مباشرة).")
                    node["status"] = "ERROR"
                    node["reason"] = "؛ ".join(node["errors"])
                    continue
                node["parsed"]["resolved_parent_file_idx"] = parent_file_idx
                adj[parent_file_idx].append(idx)
                in_deg[idx] += 1
            else:
                db_parent = existing_by_code.get(pk) or existing_by_name.get(pk)
                if not db_parent:
                    node["errors"].append(f"العنصر الأب «{pref}» غير موجود في النظام ولا في هذا الملف.")
                    node["status"] = "ERROR"
                    node["reason"] = "؛ ".join(node["errors"])
                    continue
                db_pid = int(db_parent[id_k])
                ex_id = node["parsed"]["existing_id"]
                if ex_id is not None and (db_pid == ex_id or _is_db_descendant(db_pid, ex_id)):
                    node["errors"].append(f"ربط العنصر بالأب «{pref}» يسبب دورة شجرية في قاعدة البيانات.")
                    node["status"] = "ERROR"
                    node["reason"] = "؛ ".join(node["errors"])
                    continue
                node["parsed"]["resolved_parent_db_id"] = db_pid

        # Pass 3: Kahn's Topological Sort for all non-errored nodes
        valid_indices = [i for i, n in enumerate(nodes) if n["status"] != "ERROR"]
        valid_set = set(valid_indices)
        # Recompute in_deg restricted to valid_set; mark children of errored parents as ERROR
        for idx in list(valid_indices):
            pfi = nodes[idx]["parsed"]["resolved_parent_file_idx"]
            if pfi is not None and pfi not in valid_set:
                nodes[idx]["errors"].append(
                    f"العنصر الأب (الصف {nodes[pfi]['row_num']}) يحتوي على أخطاء تمنع ربط هذا الصف."
                )
                nodes[idx]["status"] = "ERROR"
                nodes[idx]["reason"] = "؛ ".join(nodes[idx]["errors"])
                valid_set.discard(idx)

        # Iteratively propagate errored parents downwards
        changed = True
        while changed:
            changed = False
            for idx in list(valid_set):
                pfi = nodes[idx]["parsed"]["resolved_parent_file_idx"]
                if pfi is not None and pfi not in valid_set:
                    nodes[idx]["errors"].append(
                        f"العنصر الأب (الصف {nodes[pfi]['row_num']}) متعثر بسبب خطأ في التسلسل الشجري."
                    )
                    nodes[idx]["status"] = "ERROR"
                    nodes[idx]["reason"] = "؛ ".join(nodes[idx]["errors"])
                    valid_set.discard(idx)
                    changed = True

        sub_in_deg = {i: 0 for i in valid_set}
        sub_adj: Dict[int, List[int]] = {i: [] for i in valid_set}
        for idx in valid_set:
            pfi = nodes[idx]["parsed"]["resolved_parent_file_idx"]
            if pfi is not None and pfi in valid_set:
                sub_adj[pfi].append(idx)
                sub_in_deg[idx] += 1

        q = deque(sorted([i for i in valid_set if sub_in_deg[i] == 0]))
        topo_order: List[int] = []
        while q:
            u = q.popleft()
            topo_order.append(u)
            for v in sub_adj[u]:
                sub_in_deg[v] -= 1
                if sub_in_deg[v] == 0:
                    q.append(v)

        # Any remaining nodes in valid_set not in topo_order are part of a cycle (or descend from a cycle)
        if len(topo_order) < len(valid_set):
            cycle_nodes = sorted(valid_set - set(topo_order))
            cycle_rows_str = "، ".join(str(nodes[i]["row_num"]) for i in cycle_nodes[:10])
            for ci in cycle_nodes:
                nodes[ci]["errors"].append(
                    f"تم اكتشاف دورة شجرية (تبعية دائرية) تشمل الصفوف: {cycle_rows_str}."
                )
                nodes[ci]["status"] = "ERROR"
                nodes[ci]["reason"] = "؛ ".join(nodes[ci]["errors"])

        # Attach topo_rank so commit executes strictly parent-before-child while preview stays sorted by row_num
        rank_map = {idx: pos for pos, idx in enumerate(topo_order)}
        for idx, node in enumerate(nodes):
            node["_topo_rank"] = rank_map.get(idx, 10**9 + idx)

        return [self._strip_internal(n) for n in nodes]

    def _strip_internal(self, node: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "row_num": node["row_num"],
            "status": node["status"],
            "reason": node["reason"],
            "data": node["data"],
            "_parsed": node["parsed"],
            "_idx": node.get("_idx", 0),
            "_topo_rank": node.get("_topo_rank", node["row_num"]),
        }

    # --- Units Analyzer ---

    def _analyze_accounting_tree(self, ekey: str, raw_rows: List[Dict[str, Any]], dup_mode: str) -> List[Dict[str, Any]]:
        if not self.acct:
            raise ValueError("خدمة النظام المحاسبي غير مفعّلة.")
        is_coa = ekey == "coa"
        existing = self.acct.list_accounts(include_inactive=True) if is_coa else self.acct.list_cost_centers(include_inactive=True)
        id_k = "account_id" if is_coa else "cost_center_id"
        code_k = "account_code" if is_coa else "center_code"
        name_k = "account_name" if is_coa else "center_name"
        parent_k = "parent_account_id" if is_coa else "parent_center_id"

        ex_by_code = {norm_arabic_key(r.get(code_k)): r for r in existing if r.get(code_k)}
        ex_by_name = {norm_arabic_key(r.get(name_k)): r for r in existing if r.get(name_k)}
        ex_by_id = {int(r[id_k]): r for r in existing}

        branch_by_key = {}
        if not is_coa:
            for b in self.acct.list_branches():
                branch_by_key[norm_arabic_key(b["branch_code"])] = int(b["branch_id"])
                branch_by_key[norm_arabic_key(b["branch_name"])] = int(b["branch_id"])

        root_aliases = {
            "asset": "ASSET", "assets": "ASSET", norm_arabic_key("الأصول"): "ASSET", norm_arabic_key("اصول"): "ASSET",
            "liability": "LIABILITY", "liabilities": "LIABILITY", norm_arabic_key("الخصوم"): "LIABILITY", norm_arabic_key("الخصوم والالتزامات"): "LIABILITY",
            "equity": "EQUITY", norm_arabic_key("حقوق الملكية"): "EQUITY",
            "revenue": "REVENUE", "revenues": "REVENUE", norm_arabic_key("الإيرادات"): "REVENUE", norm_arabic_key("ايرادات"): "REVENUE",
            "expense": "EXPENSE", "expenses": "EXPENSE", norm_arabic_key("المصروفات"): "EXPENSE", norm_arabic_key("المصروفات والتكاليف"): "EXPENSE",
        }
        nature_map = {"ASSET": "DEBIT", "LIABILITY": "CREDIT", "EQUITY": "CREDIT", "REVENUE": "CREDIT", "EXPENSE": "DEBIT"}

        nodes = []
        seen_codes: Dict[str, int] = {}
        file_idx_by_code: Dict[str, int] = {}
        file_idx_by_name: Dict[str, int] = {}

        for idx, raw in enumerate(raw_rows):
            row_num = int(raw["_row_num"])
            code = sanitize_code_text(raw.get("code"))
            name = sanitize_cell_text(raw.get("name"))
            parent_ref = sanitize_cell_text(raw.get("parent"))
            is_active, act_err = parse_active_flag(raw.get("active"))
            errors: List[str] = []

            if is_coa and not code:
                errors.append("كود الحساب إلزامي.")
            if not name:
                errors.append("الاسم إلزامي.")
            if act_err:
                errors.append(act_err)

            ck = norm_arabic_key(code)
            nk = norm_arabic_key(name)
            if ck:
                if ck in seen_codes:
                    errors.append(f"الكود ({code}) مكرر داخل نفس الملف (سبق في الصف {seen_codes[ck]}).")
                else:
                    seen_codes[ck] = row_num
                    file_idx_by_code[ck] = idx
            if nk and nk not in file_idx_by_name:
                file_idx_by_name[nk] = idx

            root_type = ""
            is_posting = True
            req_cc = False
            branch_id = None
            branch_ref = ""
            if is_coa:
                rt_raw = sanitize_cell_text(raw.get("root_type"))
                if rt_raw:
                    root_type = root_aliases.get(norm_arabic_key(rt_raw), "")
                    if not root_type:
                        errors.append(f"المجموعة الرئيسية «{rt_raw}» غير صالحة (أصول/خصوم/حقوق ملكية/إيرادات/مصروفات).")
                is_posting, p_err = parse_active_flag(raw.get("is_posting"))
                if p_err:
                    errors.append(p_err)
                req_cc_raw = sanitize_cell_text(raw.get("require_cc"))
                if req_cc_raw:
                    req_cc, cc_err = parse_active_flag(req_cc_raw)
                    if cc_err:
                        errors.append(cc_err)
            else:
                branch_ref = sanitize_cell_text(raw.get("branch"))
                if branch_ref:
                    branch_id = branch_by_key.get(norm_arabic_key(branch_ref))
                    if branch_id is None:
                        errors.append(f"الفرع «{branch_ref}» غير موجود في دليل الفروع.")

            matched = ex_by_code.get(ck) if ck else ex_by_name.get(nk)
            if matched and is_coa and matched.get("is_system") and not is_active and dup_mode == "update":
                errors.append("لا يمكن تعطيل حساب نظامي أساسي.")

            status = "ERROR" if errors else ("NEW" if not matched else ("UPDATE" if dup_mode == "update" else "SKIP"))
            reason = "؛ ".join(errors) if errors else (
                "سجل جديد جاهز للإضافة" if not matched else ("سجل موجود — سيتم تحديثه" if dup_mode == "update" else "سجل موجود مسبقاً — سيتم تخطيه")
            )
            row_data = (
                {"code": code, "name": name, "parent": parent_ref, "root_type": root_type or "—", "is_posting": "نعم" if is_posting else "لا", "require_cc": "نعم" if req_cc else "لا", "active": "نعم" if is_active else "لا"}
                if is_coa
                else {"code": code, "name": name, "parent": parent_ref, "branch": branch_ref, "active": "نعم" if is_active else "لا"}
            )
            nodes.append({
                "_idx": idx, "row_num": row_num, "data": row_data, "errors": errors, "status": status, "reason": reason,
                "parsed": {
                    "code": code, "name": name, "parent_ref": parent_ref, "is_active": is_active,
                    "root_type": root_type, "is_posting": is_posting, "require_cc": req_cc, "branch_id": branch_id,
                    "existing_id": int(matched[id_k]) if matched else None,
                    "resolved_parent_db_id": None, "resolved_parent_file_idx": None,
                },
            })

        # Pass 2: parent links + topological sort + cycle guard
        for idx, node in enumerate(nodes):
            if node["status"] == "ERROR":
                continue
            pref = node["parsed"]["parent_ref"]
            if not pref:
                if is_coa and not node["parsed"]["root_type"] and node["parsed"]["existing_id"] is None:
                    node["errors"].append("يجب تحديد الحساب الأب أو المجموعة الرئيسية.")
                    node["status"] = "ERROR"; node["reason"] = "؛ ".join(node["errors"])
                continue
            pk = norm_arabic_key(pref)
            if pk and (pk == norm_arabic_key(node["parsed"]["code"]) or pk == norm_arabic_key(node["parsed"]["name"])):
                node["errors"].append("لا يمكن ربط العنصر بنفسه كأب (دورة شجرية مباشرة).")
                node["status"] = "ERROR"; node["reason"] = "؛ ".join(node["errors"])
                continue
            pfi = file_idx_by_code.get(pk)
            if pfi is None:
                pfi = file_idx_by_name.get(pk)
            if pfi is not None:
                node["parsed"]["resolved_parent_file_idx"] = pfi
            else:
                dbp = ex_by_code.get(pk) or ex_by_name.get(pk)
                if not dbp:
                    node["errors"].append(f"العنصر الأب «{pref}» غير موجود في النظام ولا في هذا الملف.")
                    node["status"] = "ERROR"; node["reason"] = "؛ ".join(node["errors"])
                    continue
                node["parsed"]["resolved_parent_db_id"] = int(dbp[id_k])
                if is_coa and not node["parsed"]["root_type"]:
                    node["parsed"]["root_type"] = dbp["root_type"]

        valid_set = {i for i, n in enumerate(nodes) if n["status"] != "ERROR"}
        changed = True
        while changed:
            changed = False
            for idx in list(valid_set):
                pfi = nodes[idx]["parsed"]["resolved_parent_file_idx"]
                if pfi is not None and pfi not in valid_set:
                    nodes[idx]["errors"].append(f"العنصر الأب (الصف {nodes[pfi]['row_num']}) يحتوي على أخطاء.")
                    nodes[idx]["status"] = "ERROR"; nodes[idx]["reason"] = "؛ ".join(nodes[idx]["errors"])
                    valid_set.discard(idx); changed = True

        sub_in = {i: 0 for i in valid_set}
        sub_adj: Dict[int, List[int]] = {i: [] for i in valid_set}
        for idx in valid_set:
            pfi = nodes[idx]["parsed"]["resolved_parent_file_idx"]
            if pfi is not None and pfi in valid_set:
                sub_adj[pfi].append(idx); sub_in[idx] += 1
        q = deque(sorted([i for i in valid_set if sub_in[i] == 0]))
        topo = []
        while q:
            u = q.popleft()
            topo.append(u)
            for v in sub_adj[u]:
                if is_coa and not nodes[v]["parsed"]["root_type"]:
                    nodes[v]["parsed"]["root_type"] = nodes[u]["parsed"]["root_type"]
                sub_in[v] -= 1
                if sub_in[v] == 0:
                    q.append(v)

        if len(topo) < len(valid_set):
            cyc = sorted(valid_set - set(topo))
            rows_s = "، ".join(str(nodes[i]["row_num"]) for i in cyc[:10])
            for ci in cyc:
                nodes[ci]["errors"].append(f"تم اكتشاف دورة شجرية (تبعية دائرية) تشمل الصفوف: {rows_s}.")
                nodes[ci]["status"] = "ERROR"; nodes[ci]["reason"] = "؛ ".join(nodes[ci]["errors"])

        # Finalize nature for COA
        for idx in topo:
            if is_coa:
                rt = nodes[idx]["parsed"]["root_type"] or "EXPENSE"
                nodes[idx]["parsed"]["root_type"] = rt
                nodes[idx]["parsed"]["account_nature"] = nature_map.get(rt, "DEBIT")

        rank_map = {idx: pos for pos, idx in enumerate(topo)}
        for idx, n in enumerate(nodes):
            n["_topo_rank"] = rank_map.get(idx, 10**9 + idx)
        return [self._strip_internal(n) for n in nodes]


    def _analyze_journals(self, raw_rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if not self.acct or not self.gl:
            raise ValueError("خدمة اليومية العامة غير مفعّلة.")
        accts_by_code = {norm_arabic_key(a["account_code"]): a for a in self.acct.list_accounts(include_inactive=True)}
        curs_by_code = {norm_arabic_key(c["currency_code"]): c for c in self.acct.list_currencies()}
        base_cur = next((c for c in curs_by_code.values() if c["is_base"]), None)
        cc_by_code = {norm_arabic_key(c["center_code"]): c for c in self.acct.list_cost_centers(include_inactive=True)}

        out = []
        vouchers: Dict[str, List[int]] = {}
        for idx, raw in enumerate(raw_rows):
            row_num = int(raw["_row_num"])
            vref = sanitize_code_text(raw.get("voucher_ref"))
            jdate_raw = raw.get("journal_date")
            if hasattr(jdate_raw, "strftime"):
                jdate = jdate_raw.strftime("%Y-%m-%d")
            else:
                jdate = sanitize_cell_text(jdate_raw)
            desc = sanitize_cell_text(raw.get("description"))
            acode = sanitize_code_text(raw.get("account_code"))
            ccode = sanitize_code_text(raw.get("currency_code"))
            cc_code = sanitize_code_text(raw.get("cost_center_code"))
            lnotes = sanitize_cell_text(raw.get("line_notes"))

            errors: List[str] = []
            if not vref:
                errors.append("رقم القيد المرجعي إلزامي.")
            if not jdate:
                errors.append("تاريخ القيد إلزامي.")
            else:
                try:
                    jdate = validate_iso_date(jdate,required=True)
                    self.gl._resolve_open_period(jdate)
                    nvarchar(f"[{vref}] {desc}",400)
                    nvarchar(lnotes,300)
                except ValueError as exc:
                    errors.append(str(exc))
            if not desc:
                errors.append("البيان إلزامي.")

            acc = accts_by_code.get(norm_arabic_key(acode)) if acode else None
            if not acode:
                errors.append("كود الحساب إلزامي.")
            elif not acc:
                errors.append(f"كود الحساب «{acode}» غير موجود في شجرة الحسابات.")
            elif not acc["is_active"]:
                errors.append(f"الحساب «{acode}» موقوف.")
            elif not acc["is_posting"]:
                errors.append(f"الحساب «{acode}» تجميعي (أب) ولا يقبل الترحيل المباشر.")

            cur_obj = curs_by_code.get(norm_arabic_key(ccode)) if ccode else base_cur
            if ccode and not cur_obj:
                errors.append(f"رمز العملة «{ccode}» غير موجود.")

            rate_val = 1.0
            if not cur_obj or not cur_obj.get("is_active",True):
                errors.append("العملة غير متاحة أو موقوفة.")
            else:
                # Never strip a leading minus or replace missing historical FX with today's rate.
                raw_rate = raw.get("exchange_rate")
                try:
                    if raw_rate is not None and str(raw_rate).strip():
                        rate_val = positive_amount(raw_rate,6)
                        if cur_obj["is_base"] and decimal_value(raw_rate) != 1:
                            errors.append("يجب أن يكون سعر العملة الأساسية واحداً.")
                    elif not cur_obj["is_base"]:
                        rate_val = positive_amount(self.acct.get_effective_rate(cur_obj["currency_id"],jdate),6)
                except ValueError:
                    errors.append("سعر الصرف غير صالح أو غير متاح في تاريخ القيد.")

            cc_obj = cc_by_code.get(norm_arabic_key(cc_code)) if cc_code else None
            if cc_obj and not cc_obj.get("is_active",True):
                errors.append("مركز التكلفة موقوف.")
            if cc_code and not cc_obj:
                errors.append(f"مركز التكلفة «{cc_code}» غير موجود.")
            if acc and acc.get("require_cost_center") and not cc_obj:
                errors.append(f"الحساب «{acode}» يتطلب تحديد مركز تكلفة.")

            def _num(v):
                if v is None or str(v).strip() == "":
                    return 0.0, None
                try:
                    number = decimal_value(v)
                    if number < 0:
                        return 0.0, "لا يُسمح بمبالغ سالبة."
                    return (positive_amount(number) if number else 0.0), None
                except ValueError:
                    return 0.0, "قيمة رقمية غير صالحة أو غير قابلة للتخزين."

            dr, e1 = _num(raw.get("debit"))
            cr, e2 = _num(raw.get("credit"))
            if e1: errors.append(e1)
            if e2: errors.append(e2)
            if dr > 0 and cr > 0:
                errors.append("لا يمكن إدخال مدين ودائن في نفس السطر.")
            elif dr <= 0 and cr <= 0 and not e1 and not e2:
                errors.append("يجب إدخال مبلغ أكبر من صفر في المدين أو الدائن.")

            try:
                dr_base = product(dr,rate_val)
                cr_base = product(cr,rate_val)
                if (dr or cr) and not (dr_base or cr_base):
                    errors.append("قيمة السطر بالعملة الأساسية تساوي صفراً بعد التقريب.")
            except ValueError as exc:
                errors.append(str(exc))
                dr_base = cr_base = None
            vouchers.setdefault(vref or f"__row_{row_num}", []).append(idx)

            out.append({
                "row_num": row_num,
                "status": "ERROR" if errors else "NEW",
                "reason": "؛ ".join(errors) if errors else "سطر قيد سليم وجاهز للترحيل",
                "data": {
                    "voucher_ref": vref, "journal_date": jdate, "description": desc, "account_code": acode,
                    "debit": dr, "credit": cr, "currency_code": cur_obj["currency_code"] if cur_obj else ccode,
                    "exchange_rate": rate_val, "cost_center_code": cc_code, "line_notes": lnotes,
                },
                "_parsed": {
                    "voucher_ref": vref, "journal_date": jdate, "description": desc,
                    "account_id": acc["account_id"] if acc else None,
                    "currency_id": cur_obj["currency_id"] if cur_obj else None,
                    "exchange_rate": rate_val,
                    "cost_center_id": cc_obj["cost_center_id"] if cc_obj else None,
                    "debit_foreign": dr, "credit_foreign": cr,
                    "debit_base": dr_base, "credit_base": cr_base,
                    "line_notes": lnotes,
                },
                "_idx": idx, "_topo_rank": idx,
            })

        # Pass 2: Per-voucher Double-Entry Balance Verification!
        for vref, idxs in vouchers.items():
            if len(idxs) < 2:
                for i in idxs:
                    out[i]["status"] = "ERROR"
                    out[i]["reason"] = (out[i]["reason"] + "؛ " if out[i]["status"] == "ERROR" and "سليم" not in out[i]["reason"] else "") + f"القيد «{vref}» يحتوي على سطر واحد فقط (يجب سطران على الأقل)."
                continue
            group = [out[i]["_parsed"] for i in idxs]
            reason = ""
            if len({(r["journal_date"],r["description"]) for r in group}) != 1:
                reason = "تعارض تاريخ أو بيان القيد الواحد."
            elif any(out[i]["status"]=="ERROR" for i in idxs):
                reason = "يوجد سطر غير صالح في القيد ذاته."
            else:
                try:
                    debit = sum(decimal_value(r["debit_base"]) for r in group)
                    credit = sum(decimal_value(r["credit_base"]) for r in group)
                    legacy_exact_number(debit)
                    legacy_exact_number(credit)
                    if debit != credit:
                        reason = f"القيد «{vref}» غير متوازن. الفرق {abs(debit-credit):,.4f}."
                except ValueError as exc:
                    reason = str(exc)
            if reason:
                for i in idxs:
                    if out[i]["status"] != "ERROR":
                        out[i].update(status="ERROR",reason=reason)
        return out

    def _analyze_units(self, raw_rows: List[Dict[str, Any]], dup_mode: str) -> List[Dict[str, Any]]:
        existing = self.master.list_units(include_inactive=True)
        ex_by_name = {norm_arabic_key(u["unit_name"]): u for u in existing}
        seen: Dict[str, int] = {}
        out: List[Dict[str, Any]] = []

        for idx, raw in enumerate(raw_rows):
            row_num = int(raw["_row_num"])
            name = sanitize_cell_text(raw.get("name"))
            is_active, active_err = parse_active_flag(raw.get("active"))
            errors: List[str] = []
            if not name:
                errors.append("اسم الوحدة إلزامي.")
            elif len(name) > 100:
                errors.append("اسم الوحدة يتجاوز 100 حرف.")
            if active_err:
                errors.append(active_err)
            nk = norm_arabic_key(name)
            if nk:
                if nk in seen:
                    errors.append(f"اسم الوحدة ({name}) مكرر داخل نفس الملف (سبق في الصف {seen[nk]}).")
                else:
                    seen[nk] = row_num

            matched = ex_by_name.get(nk) if nk else None
            status = "ERROR" if errors else ("NEW" if not matched else ("UPDATE" if dup_mode == "update" else "SKIP"))
            reason = "؛ ".join(errors) if errors else (
                "وحدة جديدة جاهزة للإضافة" if not matched else (
                    "وحدة موجودة — سيتم تحديثها" if dup_mode == "update" else "وحدة موجودة مسبقاً — سيتم تخطيها"
                )
            )
            out.append({
                "row_num": row_num,
                "status": status,
                "reason": reason,
                "data": {"name": name, "active": "نعم" if is_active else "لا"},
                "_parsed": {"name": name, "is_active": is_active, "existing_id": int(matched["unit_id"]) if matched else None},
                "_idx": idx,
                "_topo_rank": idx,
            })
        return out

    # --- Items Analyzer ---
    def _analyze_items(self, raw_rows: List[Dict[str, Any]], dup_mode: str) -> List[Dict[str, Any]]:
        existing_items = self.master.list_items(include_inactive=True)
        ex_by_code = {norm_arabic_key(i["item_code"]): i for i in existing_items}
        cats = self.master.list_categories(include_inactive=True)
        cat_by_key: Dict[str, int] = {}
        for c in cats:
            cat_by_key[norm_arabic_key(c["category_name"])] = int(c["category_id"])
            if c.get("category_code"):
                cat_by_key[norm_arabic_key(c["category_code"])] = int(c["category_id"])
        units = self.master.list_units(include_inactive=True)
        unit_by_key = {norm_arabic_key(u["unit_name"]): int(u["unit_id"]) for u in units}

        seen_codes: Dict[str, int] = {}
        out: List[Dict[str, Any]] = []
        for idx, raw in enumerate(raw_rows):
            row_num = int(raw["_row_num"])
            code = sanitize_code_text(raw.get("code"))
            name = sanitize_cell_text(raw.get("name"))
            cat_text = sanitize_cell_text(raw.get("category"))
            unit_text = sanitize_cell_text(raw.get("unit"))
            is_active, active_err = parse_active_flag(raw.get("active"))

            errors: List[str] = []
            if not code:
                errors.append("كود الصنف / الباركود إلزامي.")
            elif len(code) > 50:
                errors.append("كود الصنف يتجاوز 50 حرفاً.")
            if not name:
                errors.append("اسم الصنف إلزامي.")
            elif len(name) > 200:
                errors.append("اسم الصنف يتجاوز 200 حرف.")
            if active_err:
                errors.append(active_err)

            ck = norm_arabic_key(code)
            if ck:
                if ck in seen_codes:
                    errors.append(f"كود الصنف ({code}) مكرر داخل نفس الملف (سبق في الصف {seen_codes[ck]}).")
                else:
                    seen_codes[ck] = row_num

            cat_id = cat_by_key.get(norm_arabic_key(cat_text)) if cat_text else None
            if not cat_text:
                errors.append("التصنيف إلزامي.")
            elif cat_id is None:
                errors.append(f"التصنيف «{cat_text}» غير موجود في شجرة التصنيفات؛ أضفه أولاً أو اختر من القالب.")

            unit_id = unit_by_key.get(norm_arabic_key(unit_text)) if unit_text else None
            if not unit_text:
                errors.append("الوحدة الافتراضية إلزامية.")
            elif unit_id is None:
                errors.append(f"الوحدة «{unit_text}» غير موجودة في وحدات القياس؛ أضفها أولاً أو اختر من القالب.")

            matched = ex_by_code.get(ck) if ck else None
            status = "ERROR" if errors else ("NEW" if not matched else ("UPDATE" if dup_mode == "update" else "SKIP"))
            reason = "؛ ".join(errors) if errors else (
                "صنف جديد جاهز للإضافة" if not matched else (
                    "صنف موجود — سيتم تحديث بياناته" if dup_mode == "update" else "صنف موجود مسبقاً — سيتم تخطيه"
                )
            )
            out.append({
                "row_num": row_num,
                "status": status,
                "reason": reason,
                "data": {
                    "code": code,
                    "name": name,
                    "category": cat_text,
                    "unit": unit_text,
                    "active": "نعم" if is_active else "لا",
                },
                "_parsed": {
                    "code": code,
                    "name": name,
                    "category_id": cat_id,
                    "unit_id": unit_id,
                    "is_active": is_active,
                    "existing_id": int(matched["item_id"]) if matched else None,
                },
                "_idx": idx,
                "_topo_rank": idx,
            })
        return out

    # --- Vehicles Analyzer ---
    def _analyze_vehicles(self, raw_rows: List[Dict[str, Any]], dup_mode: str) -> List[Dict[str, Any]]:
        existing = self.master.list_vehicles()
        ex_by_unique = {norm_arabic_key(v["unique_no"]): v for v in existing}
        seen: Dict[str, int] = {}
        out: List[Dict[str, Any]] = []

        for idx, raw in enumerate(raw_rows):
            row_num = int(raw["_row_num"])
            unique_no = sanitize_code_text(raw.get("unique_no"))
            plate_no = sanitize_cell_text(raw.get("plate_no"))
            vtype = sanitize_cell_text(raw.get("vehicle_type"))
            model = sanitize_cell_text(raw.get("model"))
            color = sanitize_cell_text(raw.get("color"))
            year_raw = sanitize_cell_text(raw.get("manufacture_year"))
            is_active, active_err = parse_active_flag(raw.get("active"))

            errors: List[str] = []
            if not unique_no:
                errors.append("الرقم المميز للمركبة إلزامي.")
            elif len(unique_no) > 50:
                errors.append("الرقم المميز يتجاوز 50 حرفاً.")
            if active_err:
                errors.append(active_err)

            year_val: Optional[int] = None
            if year_raw:
                try:
                    year_val = int(float(year_raw))
                    if year_val < 1950 or year_val > 2100:
                        errors.append(f"سنة الصنع ({year_raw}) يجب أن تكون بين 1950 و2100.")
                except ValueError:
                    errors.append(f"سنة الصنع ({year_raw}) يجب أن تكون رقماً صحيحاً.")

            uk = norm_arabic_key(unique_no)
            if uk:
                if uk in seen:
                    errors.append(f"الرقم المميز ({unique_no}) مكرر داخل نفس الملف (سبق في الصف {seen[uk]}).")
                else:
                    seen[uk] = row_num

            matched = ex_by_unique.get(uk) if uk else None
            status = "ERROR" if errors else ("NEW" if not matched else ("UPDATE" if dup_mode == "update" else "SKIP"))
            reason = "؛ ".join(errors) if errors else (
                "مركبة جديدة جاهزة للإضافة" if not matched else (
                    "مركبة موجودة — سيتم تحديثها" if dup_mode == "update" else "مركبة موجودة مسبقاً — سيتم تخطيها"
                )
            )
            out.append({
                "row_num": row_num,
                "status": status,
                "reason": reason,
                "data": {
                    "unique_no": unique_no,
                    "plate_no": plate_no,
                    "vehicle_type": vtype,
                    "model": model,
                    "color": color,
                    "manufacture_year": year_val if year_val is not None else "",
                    "active": "نعم" if is_active else "لا",
                },
                "_parsed": {
                    "unique_no": unique_no,
                    "plate_no": plate_no,
                    "vehicle_type": vtype,
                    "model": model,
                    "color": color,
                    "manufacture_year": year_val,
                    "is_active": is_active,
                    "existing_id": int(matched["vehicle_id"]) if matched else None,
                },
                "_idx": idx,
                "_topo_rank": idx,
            })
        return out

    # --- Lookups Analyzer (directors / entities / drivers / sectors) ---
    def _analyze_lookup(self, ekey: str, raw_rows: List[Dict[str, Any]], dup_mode: str) -> List[Dict[str, Any]]:
        kind = ENTITY_SPECS[ekey]["lookup_kind"]
        existing = self.master.list_lookup(kind)
        ex_by_name = {norm_arabic_key(r["name"]): r for r in existing}
        seen: Dict[str, int] = {}
        out: List[Dict[str, Any]] = []

        for idx, raw in enumerate(raw_rows):
            row_num = int(raw["_row_num"])
            name = sanitize_cell_text(raw.get("name"))
            is_active, active_err = parse_active_flag(raw.get("active"))
            errors: List[str] = []
            if not name:
                errors.append("الاسم إلزامي.")
            elif len(name) > 150:
                errors.append("الاسم يتجاوز 150 حرفاً.")
            if active_err:
                errors.append(active_err)
            nk = norm_arabic_key(name)
            if nk:
                if nk in seen:
                    errors.append(f"الاسم ({name}) مكرر داخل نفس الملف (سبق في الصف {seen[nk]}).")
                else:
                    seen[nk] = row_num

            matched = ex_by_name.get(nk) if nk else None
            status = "ERROR" if errors else ("NEW" if not matched else ("UPDATE" if dup_mode == "update" else "SKIP"))
            reason = "؛ ".join(errors) if errors else (
                "سجل جديد جاهز للإضافة" if not matched else (
                    "سجل موجود — سيتم تحديثه" if dup_mode == "update" else "سجل موجود مسبقاً — سيتم تخطيه"
                )
            )
            out.append({
                "row_num": row_num,
                "status": status,
                "reason": reason,
                "data": {"name": name, "active": "نعم" if is_active else "لا"},
                "_parsed": {"name": name, "is_active": is_active, "existing_id": int(matched["id"]) if matched else None},
                "_idx": idx,
                "_topo_rank": idx,
            })
        return out

    # ------------------------------------------------------------------
    # 3. ATOMIC COMMIT ENGINE (SQL Server Single Transaction + Demo Snapshot)
    # ------------------------------------------------------------------
    def commit_import(
        self,
        entity: str,
        file_bytes: bytes,
        duplicate_mode: str,
        actor_id: int,
    ) -> Dict[str, Any]:
        """Only a byte-identical journal batch by the same actor can replay its receipt."""
        ekey = resolve_entity_key(entity)
        if ekey == "journals":
            if (duplicate_mode or "skip").strip().lower() not in ("skip","update"):
                raise ValueError("سياسة التكرار غير صالحة.")
            digest = hashlib.sha256(file_bytes).hexdigest()
            key = {"request_id":str(UUID(hex=digest[:32])), "sha256":digest}
            return self._post_journal_batch(key, actor_id, file_bytes, duplicate_mode)
        return self._commit_validated(ekey,file_bytes,duplicate_mode,actor_id)

    @financial_operation
    def _post_journal_batch(self, data, actor_id, file_bytes, duplicate_mode):
        return self._commit_validated("journals",file_bytes,duplicate_mode,actor_id)

    def _commit_validated(self, ekey, file_bytes, duplicate_mode, actor_id):
        pending = 0
        spec = ENTITY_SPECS[ekey]
        preview = self.preview_import(ekey, file_bytes, duplicate_mode)
        summary = preview["summary"]
        if summary["error"] > 0:
            first_err = preview["error_rows"][0] if preview["error_rows"] else {}
            raise ValueError(
                f"تعذّر اعتماد الاستيراد لوجود {summary['error']} صفوف بها أخطاء "
                f"(مثال — الصف {first_err.get('row_num', '?')}: {first_err.get('reason', '')}). "
                "يرجى تنزيل ملف الأخطاء وتصحيحها ثم إعادة المحاولة."
            )

        all_rows = sorted(preview["_all_rows"], key=lambda r: r["_topo_rank"])
        if summary["new"] == 0 and summary["update"] == 0:
            return {
                "entity": ekey,
                "entity_label": spec["label_ar"],
                "inserted": 0,
                "updated": 0,
                "skipped": summary["skip"],
                "total_rows": preview["total_rows"],
                "message": "جميع الصفوف موجودة مسبقاً وتم تخطيها دون أي تعديل.",
            }

        if ekey == "journals":
            groups: Dict[str, List[Dict[str, Any]]] = {}
            for r in all_rows:
                groups.setdefault(r["_parsed"]["voucher_ref"], []).append(r["_parsed"])
            inserted = 0
            for vref, glines in groups.items():
                first = glines[0]
                amount = sum(decimal_value(row["debit_base"]) for row in glines)
                hold = self.approvals is not None and self.approvals.requires_approval(amount)
                journal = self.gl.create_journal(
                    journal_date=first["journal_date"],
                    description=f"[{vref}] {first['description']}",
                    lines=glines,
                    actor_id=actor_id,
                    source_module="IMPORT",
                    status_val="DRAFT" if hold else "POSTED",
                )
                if hold:
                    self.approvals.submit_request(module_code="GENERAL_LEDGER",entity_type="GL_JOURNAL",
                        entity_id=journal["journal_id"],document_no=journal["journal_no"],amount_base=amount,
                        summary_ar=f"قيد مستورد بانتظار الاعتماد {journal['journal_no']}",maker_user_id=actor_id)
                    pending += 1
                inserted += 1
            updated, skipped = 0, 0
        elif self.is_demo:
            inserted, updated, skipped = self._commit_demo(ekey, all_rows)
        else:
            inserted, updated, skipped = self._commit_sqlserver(ekey, all_rows)

        self.store.write_audit_log(
            spec["audit_table"],
            0,
            "BULK_IMPORT",
            f"استيراد جماعي من Excel ({spec['label_ar']}): إضافة {inserted}، تحديث {updated}، تخطي {skipped}",
            actor_id,
        )
        return {
            "entity": ekey,
            "entity_label": spec["label_ar"],
            "inserted": inserted,
            "updated": updated,
            "skipped": skipped,
            "total_rows": preview["total_rows"],
            **({"pending_approval": pending} if ekey == "journals" else {}),
            "message": f"تم حفظ الدفعة. إضافة {inserted}، تحديث {updated}، تخطي {skipped}."
                       + (f" بانتظار الاعتماد المزدوج {pending}." if pending else ""),
        }

    def _commit_demo(self, ekey: str, ordered_rows: List[Dict[str, Any]]) -> Tuple[int, int, int]:
        s: DemoDataStore = self.store  # type: ignore
        # Snapshot for atomic rollback
        snap = {
            "stores": copy.deepcopy(getattr(s, "stores", [])),
            "categories": copy.deepcopy(getattr(s, "categories", [])),
            "units": copy.deepcopy(getattr(s, "units", [])),
            "items": copy.deepcopy(getattr(s, "items", [])),
            "item_units": copy.deepcopy(getattr(s, "item_units", [])),
            "vehicles": copy.deepcopy(getattr(s, "vehicles", [])),
            "lookups": copy.deepcopy(getattr(s, "lookups", {})),
        }
        inserted = 0
        updated = 0
        skipped = 0
        file_idx_to_id: Dict[int, int] = {}

        try:
            if ekey in ("stores", "categories"):
                is_store = ekey == "stores"
                coll = s.stores if is_store else s.categories  # type: ignore
                id_k = "store_id" if is_store else "category_id"
                code_k = "store_code" if is_store else "category_code"
                name_k = "store_name" if is_store else "category_name"
                parent_k = "parent_store_id" if is_store else "parent_category_id"

                for row in ordered_rows:
                    p = row["_parsed"]
                    st = row["status"]
                    if st == "SKIP":
                        skipped += 1
                        if p["existing_id"] is not None:
                            file_idx_to_id[row["_idx"]] = int(p["existing_id"])
                        continue

                    parent_id: Optional[int] = p["resolved_parent_db_id"]
                    if p["resolved_parent_file_idx"] is not None:
                        parent_id = file_idx_to_id.get(p["resolved_parent_file_idx"])

                    if st == "NEW":
                        new_id = max((int(r[id_k]) for r in coll), default=0) + 1
                        if p["code"]:
                            code = p["code"]
                        else:
                            if is_store:
                                prefix = "MAIN" if parent_id is None else "SUB"
                            else:
                                prefix = "CAT-MAIN" if parent_id is None else "CAT-SUB"
                            code = f"{prefix}-{new_id:06d}"
                        coll.append({
                            id_k: new_id,
                            code_k: code,
                            name_k: p["name"],
                            parent_k: parent_id,
                            "is_active": p["is_active"],
                        })
                        file_idx_to_id[row["_idx"]] = new_id
                        inserted += 1
                    elif st == "UPDATE":
                        ex_id = int(p["existing_id"])
                        rec = next(r for r in coll if int(r[id_k]) == ex_id)
                        rec[name_k] = p["name"]
                        if p["parent_ref"]:
                            rec[parent_k] = parent_id
                        rec["is_active"] = p["is_active"]
                        file_idx_to_id[row["_idx"]] = ex_id
                        updated += 1

            elif ekey in ("coa", "cost_centers"):
                is_coa = ekey == "coa"
                coll = s.chart_of_accounts if is_coa else s.cost_centers  # type: ignore
                id_k = "account_id" if is_coa else "cost_center_id"
                for row in ordered_rows:
                    p = row["_parsed"]
                    st = row["status"]
                    if st == "SKIP":
                        skipped += 1
                        if p["existing_id"] is not None:
                            file_idx_to_id[row["_idx"]] = int(p["existing_id"])
                        continue
                    parent_id = p["resolved_parent_db_id"]
                    if p["resolved_parent_file_idx"] is not None:
                        parent_id = file_idx_to_id.get(p["resolved_parent_file_idx"])
                    if st == "NEW":
                        new_id = max((int(r[id_k]) for r in coll), default=0) + 1
                        if is_coa:
                            if parent_id is not None:
                                pr = next((x for x in coll if int(x["account_id"]) == int(parent_id)), None)
                                if pr:
                                    pr["is_posting"] = False
                            coll.append({
                                "account_id": new_id, "account_code": p["code"], "account_name": p["name"],
                                "parent_account_id": parent_id, "root_type": p["root_type"],
                                "account_nature": p.get("account_nature", "DEBIT"),
                                "is_posting": p["is_posting"], "currency_id": None,
                                "require_cost_center": p["require_cc"], "is_system": False, "is_active": p["is_active"],
                            })
                        else:
                            code = p["code"] or f"CC-{new_id:02d}"
                            coll.append({
                                "cost_center_id": new_id, "center_code": code, "center_name": p["name"],
                                "parent_center_id": parent_id, "branch_id": p["branch_id"], "is_active": p["is_active"],
                            })
                        file_idx_to_id[row["_idx"]] = new_id
                        inserted += 1
                    elif st == "UPDATE":
                        ex_id = int(p["existing_id"])
                        rec = next(r for r in coll if int(r[id_k]) == ex_id)
                        if is_coa:
                            rec["account_name"] = p["name"]
                            if p["parent_ref"]:
                                rec["parent_account_id"] = parent_id
                            rec["is_posting"] = p["is_posting"]
                            rec["require_cost_center"] = p["require_cc"]
                            rec["is_active"] = p["is_active"]
                        else:
                            rec["center_name"] = p["name"]
                            if p["parent_ref"]:
                                rec["parent_center_id"] = parent_id
                            rec["branch_id"] = p["branch_id"]
                            rec["is_active"] = p["is_active"]
                        file_idx_to_id[row["_idx"]] = ex_id
                        updated += 1

            elif ekey == "units":
                for row in ordered_rows:
                    p = row["_parsed"]
                    if row["status"] == "SKIP":
                        skipped += 1
                    elif row["status"] == "NEW":
                        new_id = max((int(u["unit_id"]) for u in s.units), default=0) + 1  # type: ignore
                        s.units.append({"unit_id": new_id, "unit_name": p["name"], "is_active": p["is_active"]})  # type: ignore
                        inserted += 1
                    elif row["status"] == "UPDATE":
                        rec = next(u for u in s.units if int(u["unit_id"]) == int(p["existing_id"]))  # type: ignore
                        rec["unit_name"] = p["name"]
                        rec["is_active"] = p["is_active"]
                        updated += 1

            elif ekey == "items":
                for row in ordered_rows:
                    p = row["_parsed"]
                    if row["status"] == "SKIP":
                        skipped += 1
                    elif row["status"] == "NEW":
                        new_id = max((int(i["item_id"]) for i in s.items), default=0) + 1  # type: ignore
                        s.items.append({  # type: ignore
                            "item_id": new_id,
                            "item_code": p["code"],
                            "item_name": p["name"],
                            "category_id": p["category_id"],
                            "unit_id": p["unit_id"],
                            "is_active": p["is_active"],
                        })
                        iu_id = max((int(iu["item_unit_id"]) for iu in s.item_units), default=0) + 1  # type: ignore
                        s.item_units.append({  # type: ignore
                            "item_unit_id": iu_id,
                            "item_id": new_id,
                            "unit_id": p["unit_id"],
                            "conversion_factor": 1.0,
                            "is_default": True,
                            "is_active": True,
                        })
                        inserted += 1
                    elif row["status"] == "UPDATE":
                        rec = next(i for i in s.items if int(i["item_id"]) == int(p["existing_id"]))  # type: ignore
                        rec["item_name"] = p["name"]
                        rec["category_id"] = p["category_id"]
                        rec["unit_id"] = p["unit_id"]
                        rec["is_active"] = p["is_active"]
                        updated += 1

            elif ekey == "vehicles":
                for row in ordered_rows:
                    p = row["_parsed"]
                    if row["status"] == "SKIP":
                        skipped += 1
                    elif row["status"] == "NEW":
                        new_id = max((int(v["vehicle_id"]) for v in s.vehicles), default=0) + 1  # type: ignore
                        s.vehicles.append({  # type: ignore
                            "vehicle_id": new_id,
                            "unique_no": p["unique_no"],
                            "plate_no": p["plate_no"],
                            "vehicle_type": p["vehicle_type"],
                            "model": p["model"],
                            "color": p["color"],
                            "manufacture_year": p["manufacture_year"],
                            "is_active": p["is_active"],
                        })
                        inserted += 1
                    elif row["status"] == "UPDATE":
                        rec = next(v for v in s.vehicles if int(v["vehicle_id"]) == int(p["existing_id"]))  # type: ignore
                        rec["plate_no"] = p["plate_no"]
                        rec["vehicle_type"] = p["vehicle_type"]
                        rec["model"] = p["model"]
                        rec["color"] = p["color"]
                        rec["manufacture_year"] = p["manufacture_year"]
                        rec["is_active"] = p["is_active"]
                        updated += 1

            else:
                kind = ENTITY_SPECS[ekey]["lookup_kind"]
                coll = s.lookups[kind]  # type: ignore
                for row in ordered_rows:
                    p = row["_parsed"]
                    if row["status"] == "SKIP":
                        skipped += 1
                    elif row["status"] == "NEW":
                        new_id = max((int(r["id"]) for r in coll), default=0) + 1
                        coll.append({"id": new_id, "name": p["name"], "is_active": p["is_active"]})
                        inserted += 1
                    elif row["status"] == "UPDATE":
                        rec = next(r for r in coll if int(r["id"]) == int(p["existing_id"]))
                        rec["name"] = p["name"]
                        rec["is_active"] = p["is_active"]
                        updated += 1

            return inserted, updated, skipped
        except Exception:
            s.stores = snap["stores"]  # type: ignore
            s.categories = snap["categories"]  # type: ignore
            s.units = snap["units"]  # type: ignore
            s.items = snap["items"]  # type: ignore
            s.item_units = snap["item_units"]  # type: ignore
            s.vehicles = snap["vehicles"]  # type: ignore
            s.lookups = snap["lookups"]  # type: ignore
            raise

    def _commit_sqlserver(self, ekey: str, ordered_rows: List[Dict[str, Any]]) -> Tuple[int, int, int]:
        sql_store: SqlServerDataStore = self.store  # type: ignore
        inserted = 0
        updated = 0
        skipped = 0
        file_idx_to_id: Dict[int, int] = {}

        with sql_store._connect() as conn:
            conn.autocommit = False
            cur = conn.cursor()
            try:
                if ekey in ("stores", "categories"):
                    is_store = ekey == "stores"
                    tbl = "dbo.Stores" if is_store else "dbo.ItemCategories"
                    id_col = "StoreId" if is_store else "CategoryId"
                    code_col = "StoreCode" if is_store else "CategoryCode"
                    name_col = "StoreName" if is_store else "CategoryName"
                    parent_col = "ParentStoreId" if is_store else "ParentCategoryId"

                    cur.execute(f"SELECT ISNULL(MAX({id_col}), 0) FROM {tbl};")
                    next_seq = int(cur.fetchone()[0]) + 1

                    for row in ordered_rows:
                        p = row["_parsed"]
                        st = row["status"]
                        if st == "SKIP":
                            skipped += 1
                            if p["existing_id"] is not None:
                                file_idx_to_id[row["_idx"]] = int(p["existing_id"])
                            continue

                        parent_id: Optional[int] = p["resolved_parent_db_id"]
                        if p["resolved_parent_file_idx"] is not None:
                            parent_id = file_idx_to_id.get(p["resolved_parent_file_idx"])

                        if st == "NEW":
                            if p["code"]:
                                code = p["code"]
                            else:
                                if is_store:
                                    prefix = "MAIN" if parent_id is None else "SUB"
                                else:
                                    prefix = "CAT-MAIN" if parent_id is None else "CAT-SUB"
                                code = f"{prefix}-{next_seq:06d}"
                            next_seq += 1
                            cur.execute(
                                f"INSERT INTO {tbl} ({code_col}, {name_col}, {parent_col}, IsActive) "
                                f"OUTPUT INSERTED.{id_col} VALUES (?, ?, ?, ?);",
                                (code, p["name"], parent_id, 1 if p["is_active"] else 0),
                            )
                            new_id = int(cur.fetchone()[0])
                            file_idx_to_id[row["_idx"]] = new_id
                            inserted += 1
                        elif st == "UPDATE":
                            ex_id = int(p["existing_id"])
                            if p["parent_ref"]:
                                cur.execute(
                                    f"UPDATE {tbl} SET {name_col} = ?, {parent_col} = ?, IsActive = ? WHERE {id_col} = ?;",
                                    (p["name"], parent_id, 1 if p["is_active"] else 0, ex_id),
                                )
                            else:
                                cur.execute(
                                    f"UPDATE {tbl} SET {name_col} = ?, IsActive = ? WHERE {id_col} = ?;",
                                    (p["name"], 1 if p["is_active"] else 0, ex_id),
                                )
                            file_idx_to_id[row["_idx"]] = ex_id
                            updated += 1

                elif ekey in ("coa", "cost_centers"):
                    is_coa = ekey == "coa"
                    for row in ordered_rows:
                        p = row["_parsed"]
                        st = row["status"]
                        if st == "SKIP":
                            skipped += 1
                            if p["existing_id"] is not None:
                                file_idx_to_id[row["_idx"]] = int(p["existing_id"])
                            continue
                        parent_id = p["resolved_parent_db_id"]
                        if p["resolved_parent_file_idx"] is not None:
                            parent_id = file_idx_to_id.get(p["resolved_parent_file_idx"])
                        if st == "NEW":
                            if is_coa:
                                if parent_id is not None:
                                    cur.execute("UPDATE dbo.ChartOfAccounts SET IsPosting = 0 WHERE AccountId = ?;", (parent_id,))
                                cur.execute(
                                    "INSERT INTO dbo.ChartOfAccounts (AccountCode, AccountName, ParentAccountId, RootType, AccountNature, IsPosting, RequireCostCenter, IsSystem, IsActive) "
                                    "OUTPUT INSERTED.AccountId VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?);",
                                    (p["code"], p["name"], parent_id, p["root_type"], p.get("account_nature", "DEBIT"), 1 if p["is_posting"] else 0, 1 if p["require_cc"] else 0, 1 if p["is_active"] else 0),
                                )
                            else:
                                code = p["code"]
                                if not code:
                                    cur.execute("SELECT ISNULL(MAX(CostCenterId), 0) + 1 FROM dbo.CostCenters WITH (UPDLOCK, HOLDLOCK);")
                                    code = f"CC-{int(cur.fetchone()[0]):02d}"
                                cur.execute(
                                    "INSERT INTO dbo.CostCenters (CenterCode, CenterName, ParentCenterId, BranchId, IsActive) "
                                    "OUTPUT INSERTED.CostCenterId VALUES (?, ?, ?, ?, ?);",
                                    (code, p["name"], parent_id, p["branch_id"], 1 if p["is_active"] else 0),
                                )
                            file_idx_to_id[row["_idx"]] = int(cur.fetchone()[0])
                            inserted += 1
                        elif st == "UPDATE":
                            ex_id = int(p["existing_id"])
                            if is_coa:
                                cur.execute(
                                    "UPDATE dbo.ChartOfAccounts SET AccountName=?, IsPosting=?, RequireCostCenter=?, IsActive=? WHERE AccountId=?;",
                                    (p["name"], 1 if p["is_posting"] else 0, 1 if p["require_cc"] else 0, 1 if p["is_active"] else 0, ex_id),
                                )
                            else:
                                cur.execute(
                                    "UPDATE dbo.CostCenters SET CenterName=?, BranchId=?, IsActive=? WHERE CostCenterId=?;",
                                    (p["name"], p["branch_id"], 1 if p["is_active"] else 0, ex_id),
                                )
                            file_idx_to_id[row["_idx"]] = ex_id
                            updated += 1

                elif ekey == "units":
                    for row in ordered_rows:
                        p = row["_parsed"]
                        if row["status"] == "SKIP":
                            skipped += 1
                        elif row["status"] == "NEW":
                            cur.execute(
                                "INSERT INTO dbo.Units (UnitName, IsActive) VALUES (?, ?);",
                                (p["name"], 1 if p["is_active"] else 0),
                            )
                            inserted += 1
                        elif row["status"] == "UPDATE":
                            cur.execute(
                                "UPDATE dbo.Units SET UnitName = ?, IsActive = ? WHERE UnitId = ?;",
                                (p["name"], 1 if p["is_active"] else 0, int(p["existing_id"])),
                            )
                            updated += 1

                elif ekey == "items":
                    for row in ordered_rows:
                        p = row["_parsed"]
                        if row["status"] == "SKIP":
                            skipped += 1
                        elif row["status"] == "NEW":
                            cur.execute(
                                "INSERT INTO dbo.Items (ItemCode, ItemName, CategoryId, UnitId, IsActive) "
                                "OUTPUT INSERTED.ItemId VALUES (?, ?, ?, ?, ?);",
                                (p["code"], p["name"], p["category_id"], p["unit_id"], 1 if p["is_active"] else 0),
                            )
                            new_id = int(cur.fetchone()[0])
                            cur.execute(
                                "INSERT INTO dbo.ItemUnits (ItemId, UnitId, ConversionFactor, IsDefault, IsActive) "
                                "VALUES (?, ?, 1, 1, 1);",
                                (new_id, p["unit_id"]),
                            )
                            inserted += 1
                        elif row["status"] == "UPDATE":
                            cur.execute(
                                "UPDATE dbo.Items SET ItemName = ?, CategoryId = ?, UnitId = ?, IsActive = ? "
                                "WHERE ItemId = ?;",
                                (p["name"], p["category_id"], p["unit_id"], 1 if p["is_active"] else 0, int(p["existing_id"])),
                            )
                            updated += 1

                elif ekey == "vehicles":
                    for row in ordered_rows:
                        p = row["_parsed"]
                        if row["status"] == "SKIP":
                            skipped += 1
                        elif row["status"] == "NEW":
                            cur.execute(
                                "INSERT INTO dbo.Vehicles (UniqueNo, PlateNo, VehicleType, Model, Color, ManufactureYear, IsActive) "
                                "VALUES (?, ?, ?, ?, ?, ?, ?);",
                                (
                                    p["unique_no"],
                                    p["plate_no"] or None,
                                    p["vehicle_type"] or None,
                                    p["model"] or None,
                                    p["color"] or None,
                                    p["manufacture_year"],
                                    1 if p["is_active"] else 0,
                                ),
                            )
                            inserted += 1
                        elif row["status"] == "UPDATE":
                            cur.execute(
                                "UPDATE dbo.Vehicles SET PlateNo = ?, VehicleType = ?, Model = ?, Color = ?, "
                                "ManufactureYear = ?, IsActive = ? WHERE VehicleId = ?;",
                                (
                                    p["plate_no"] or None,
                                    p["vehicle_type"] or None,
                                    p["model"] or None,
                                    p["color"] or None,
                                    p["manufacture_year"],
                                    1 if p["is_active"] else 0,
                                    int(p["existing_id"]),
                                ),
                            )
                            updated += 1

                else:
                    kind = ENTITY_SPECS[ekey]["lookup_kind"]
                    tbl, id_col, name_col, _ = LOOKUP_TABLES[kind]
                    for row in ordered_rows:
                        p = row["_parsed"]
                        if row["status"] == "SKIP":
                            skipped += 1
                        elif row["status"] == "NEW":
                            cur.execute(
                                f"INSERT INTO dbo.{tbl} ({name_col}, IsActive) VALUES (?, ?);",
                                (p["name"], 1 if p["is_active"] else 0),
                            )
                            inserted += 1
                        elif row["status"] == "UPDATE":
                            cur.execute(
                                f"UPDATE dbo.{tbl} SET {name_col} = ?, IsActive = ? WHERE {id_col} = ?;",
                                (p["name"], 1 if p["is_active"] else 0, int(p["existing_id"])),
                            )
                            updated += 1

                conn.commit()
                return inserted, updated, skipped
            except Exception:
                conn.rollback()
                raise

    # ------------------------------------------------------------------
    # 4. ERRORS REPORT EXCEL EXPORTER
    # ------------------------------------------------------------------
    def build_errors_xlsx(self, entity: str, error_rows: List[Dict[str, Any]]) -> Tuple[bytes, str]:
        ekey = resolve_entity_key(entity)
        spec = ENTITY_SPECS[ekey]
        wb = Workbook()
        try:
            ws = wb.active
            ws.title = "الأخطاء"
            ws.views.sheetView[0].rightToLeft = True
            ws.freeze_panes = "A2"

            header_fill = PatternFill(start_color="991B1B", end_color="991B1B", fill_type="solid")
            header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
            err_fill = PatternFill(start_color="FEF2F2", end_color="FEF2F2", fill_type="solid")
            err_font = Font(name="Calibri", size=11, color="7F1D1D")
            thin = Side(border_style="thin", color="FCA5A5")
            border = Border(left=thin, right=thin, top=thin, bottom=thin)

            headers = ["رقم الصف"] + [c["header"] for c in spec["columns"]] + ["سبب الخطأ"]
            widths = [12] + [c["width"] for c in spec["columns"]] + [48]
            for idx, (h, w) in enumerate(zip(headers, widths), start=1):
                c = ws.cell(row=1, column=idx, value=h)
                c.fill = header_fill
                c.font = header_font
                c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                c.border = border
                ws.column_dimensions[get_column_letter(idx)].width = w
            ws.row_dimensions[1].height = 26

            def _esc_formula(val):
                s = sanitize_cell_text(val)
                if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
                    return "'" + s
                return s

            for r_idx, erow in enumerate(error_rows, start=2):
                data = erow.get("data") or {}
                vals = [erow.get("row_num", "")] + [
                    _esc_formula(data.get(col["key"], "")) for col in spec["columns"]
                ] + [_esc_formula(erow.get("reason", ""))]
                for c_idx, v in enumerate(vals, start=1):
                    cell = ws.cell(row=r_idx, column=c_idx, value=v)
                    cell.fill = err_fill
                    cell.font = err_font
                    cell.alignment = Alignment(horizontal="right", vertical="center", wrap_text=True)
                    cell.border = border
                ws.row_dimensions[r_idx].height = 22

            buf = io.BytesIO()
            wb.save(buf)
            return buf.getvalue(), f"import_errors_{ekey}.xlsx"
        finally:
            wb.close()
