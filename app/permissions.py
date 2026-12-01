"""21-Screen RBAC Permission Catalog & FastAPI enforcement matching PermissionService.cs."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

from fastapi import HTTPException, status


@dataclass(frozen=True)
class ScreenDefinition:
    screen_name: str
    title_ar: str
    group_ar: str
    phase: int
    icon: str
    nav_visible: bool = True


# Exact 21 screens from UsersRepository.GetAvailableScreens()
SCREEN_CATALOG: List[ScreenDefinition] = [
    ScreenDefinition("Dashboard", "لوحة القيادة الرئيسية", "العمليات اليومية", 1, "dashboard", True),
    ScreenDefinition("ExecutiveKPIs", "مؤشرات الأداء التنفيذية (ERP)", "النظام المحاسبي والمالي", 13, "trending-up", True),
    ScreenDefinition("Transactions", "الحركات المخزنية", "العمليات اليومية", 3, "swap", True),
    ScreenDefinition("AnnualInventory", "الجرد السنوي", "العمليات اليومية", 3, "clipboard", True),
    ScreenDefinition("Reports", "مركز التقارير والزيوت", "التقارير والتحليلات", 4, "chart", True),
    ScreenDefinition("TransactionReportsAdvanced", "فلاتر وأعمدة الحركات المتقدمة", "التقارير والتحليلات", 4, "filter", False),
    ScreenDefinition("Stores", "المخازن الشجرية", "البيانات الأساسية", 2, "warehouse", True),
    ScreenDefinition("Categories", "التصنيفات", "البيانات الأساسية", 2, "folder-tree", True),
    ScreenDefinition("Items", "الأصناف والوحدات", "البيانات الأساسية", 2, "box", True),
    ScreenDefinition("Units", "وحدات القياس", "البيانات الأساسية", 2, "ruler", True),
    ScreenDefinition("TransactionLookups", "تعريفات الحركات والمركبات", "البيانات الأساسية", 2, "truck", True),
    ScreenDefinition("TransactionDirectors", "تعريفات الحركات - الموجّهون", "البيانات الأساسية", 2, "user-check", False),
    ScreenDefinition("DirectedEntities", "تعريفات الحركات - الجهات", "البيانات الأساسية", 2, "building", False),
    ScreenDefinition("Drivers", "تعريفات الحركات - السائقون", "البيانات الأساسية", 2, "id-card", False),
    ScreenDefinition("Sectors", "تعريفات الحركات - القطاعات", "البيانات الأساسية", 2, "layers", False),
    ScreenDefinition("Vehicles", "تعريفات الحركات - المركبات", "البيانات الأساسية", 2, "car", False),
    ScreenDefinition("Archive", "الأرشفة الإلكترونية (DMS)", "الأرشفة والأمان", 5, "archive", True),
    ScreenDefinition("ArchiveReports", "تقارير الأرشيف", "الأرشفة والأمان", 5, "file-chart", True),
    ScreenDefinition("ArchiveSecurityGroups", "مجموعات صلاحيات الأرشيف", "الأرشفة والأمان", 5, "shield", True),
    ScreenDefinition("ArchiveSecret", "صلاحيات الوثائق السرية", "الأرشفة والأمان", 5, "lock", False),
    ScreenDefinition("Users", "المستخدمون والصلاحيات", "إدارة النظام", 2, "users", True),
    ScreenDefinition("Customers", "دليل العملاء", "المبيعات والعملاء", 10, "users", True),
    ScreenDefinition("SalesInvoices", "فواتير المبيعات والتسعير", "المبيعات والعملاء", 10, "file-text", True),
    ScreenDefinition("QuickPOS", "نقطة البيع السريعة (POS)", "المبيعات والعملاء", 10, "zap", True),
    ScreenDefinition("Suppliers", "دليل الموردين", "المشتريات والموردون", 9, "truck", True),
    ScreenDefinition("PurchaseInvoices", "فواتير المشتريات وتكاليف التوريد", "المشتريات والموردون", 9, "shopping-cart", True),
    ScreenDefinition("TreasurySetup", "الصناديق والبنوك", "الخزينة والبنوك", 8, "wallet", True),
    ScreenDefinition("TreasuryVouchers", "سندات القبض والصرف", "الخزينة والبنوك", 8, "receipt", True),
    ScreenDefinition("ChequesRegister", "محفظة الشيكات المؤجلة", "الخزينة والبنوك", 8, "credit-card", True),
    ScreenDefinition("FiscalClosing", "إعادة التقييم والإقفال السنوي", "النظام المحاسبي والمالي", 12, "lock", True),
    ScreenDefinition("FinancialStatements", "القوائم المالية الختامية", "النظام المحاسبي والمالي", 11, "bar-chart", True),
    ScreenDefinition("AgingReports", "أعمار ذمم العملاء والموردين", "النظام المحاسبي والمالي", 11, "clock", True),
    ScreenDefinition("GeneralJournal", "اليومية العامة والقيود", "النظام المحاسبي والمالي", 7, "book-open", True),
    ScreenDefinition("AccountLedger", "دفتر الأستاذ العام", "النظام المحاسبي والمالي", 7, "file-text", True),
    ScreenDefinition("ChartOfAccounts", "شجرة الحسابات", "النظام المحاسبي والمالي", 6, "folder-tree", True),
    ScreenDefinition("CostCenters", "مراكز التكلفة", "النظام المحاسبي والمالي", 6, "layers", True),
    ScreenDefinition("Currencies", "العملات وأسعار الصرف", "النظام المحاسبي والمالي", 6, "coins", True),
    ScreenDefinition("FiscalPeriods", "السنوات والفترات المحاسبية", "النظام المحاسبي والمالي", 6, "calendar", True),
    ScreenDefinition("Branches", "الفروع والربط بالمخازن", "النظام المحاسبي والمالي", 6, "building", True),
    ScreenDefinition("AuditLog", "سجل التدقيق والرقابة", "إدارة النظام", 6, "shield", True),
    ScreenDefinition("BackupRestore", "النسخ الاحتياطي والاستعادة", "إدارة النظام", 5, "database", True),
    ScreenDefinition("OrganizationSettings", "إعدادات المنشأة والسياسات", "إدارة النظام", 1, "settings", True),
    ScreenDefinition("VatReturn", "إقرار ضريبة القيمة المضافة", "التقارير المالية", 2, "receipt", True),
    ScreenDefinition("PartialReturns", "المرتجعات الجزئية (مبيعات ومشتريات)", "المبيعات والعملاء", 19, "rotate-ccw", True),
    ScreenDefinition("FixedAssets", "الأصول الثابتة والإهلاك", "الحسابات والأستاذ العام", 19, "briefcase", True),
    ScreenDefinition("ApprovalsCenter", "مركز الاعتماد المزدوج (Maker-Checker)", "إدارة النظام", 19, "check-circle", True),
    ScreenDefinition("AccountantGuide", "دليل تشغيل المحاسب المبسط", "إدارة النظام", 19, "book-open", True),
]

VALID_ACTIONS = {"view", "add", "edit", "delete", "print"}


def empty_permission(screen_name: str) -> Dict[str, bool]:
    return {
        "screen_name": screen_name,
        "can_view": False,
        "can_add": False,
        "can_edit": False,
        "can_delete": False,
        "can_print": False,
    }


def has_permission(permissions_map: Dict[str, Dict[str, bool]], screen_name: str, action: str = "view") -> bool:
    act = action.strip().lower()
    if act not in VALID_ACTIONS:
        return False
    # Case-insensitive lookup matching C# StringComparer.OrdinalIgnoreCase
    target = screen_name.strip().lower()
    for k, perm in permissions_map.items():
        if k.lower() == target:
            return bool(perm.get(f"can_{act}", False))
    return False


def enforce_permission(permissions_map: Dict[str, Dict[str, bool]], screen_name: str, action: str = "view") -> None:
    if not has_permission(permissions_map, screen_name, action):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"ليس لديك صلاحية ({action}) على الشاشة: {screen_name}",
        )


def build_navigation_menu(permissions_map: Dict[str, Dict[str, bool]]) -> List[Dict[str, object]]:
    """Returns grouped RTL sidebar navigation filtered strictly by CanView."""
    groups: Dict[str, List[Dict[str, object]]] = {}
    for item in SCREEN_CATALOG:
        if not item.nav_visible:
            continue
        if not has_permission(permissions_map, item.screen_name, "view"):
            continue
        groups.setdefault(item.group_ar, []).append(
            {
                "screen_name": item.screen_name,
                "title_ar": item.title_ar,
                "phase": item.phase,
                "icon": item.icon,
                "is_ready": True,
                "can_add": has_permission(permissions_map, item.screen_name, "add"),
                "can_edit": has_permission(permissions_map, item.screen_name, "edit"),
                "can_delete": has_permission(permissions_map, item.screen_name, "delete"),
                "can_print": has_permission(permissions_map, item.screen_name, "print"),
            }
        )
    return [{"group_ar": g, "items": items} for g, items in groups.items()]
