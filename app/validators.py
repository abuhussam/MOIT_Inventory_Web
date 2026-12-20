"""Shared input & database write/read validators with strict Arabic error messages."""

from __future__ import annotations

import math
import re
from datetime import datetime
from typing import Optional, Tuple

USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{3,50}$")


def validate_iso_date(
    value: Optional[str],
    field_label: str = "التاريخ",
    required: bool = False,
) -> Optional[str]:
    """Validate YYYY-MM-DD calendar date (1990..2100) so SQL Server DATE never crashes."""
    if value is None:
        if required:
            raise ValueError(f"{field_label} مطلوب بصيغة YYYY-MM-DD.")
        return None
    s = str(value).strip()
    if not s:
        if required:
            raise ValueError(f"{field_label} مطلوب بصيغة YYYY-MM-DD.")
        return None
    # Allow YYYY-MM-DD or YYYY-MM-DDTHH:MM... (strip time portion if ISO timestamp)
    if len(s) > 10:
        try:
            if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:[.][0-9]+)?)?(?:Z|[+-][0-9]{2}:[0-9]{2})?",s):
                raise ValueError
            datetime.fromisoformat(s)
        except ValueError:
            raise ValueError(f"صيغة {field_label} أو الوقت غير صالحة.") from None
    date_part = s[:10]
    if len(date_part) != 10 or date_part[4] != "-" or date_part[7] != "-":
        raise ValueError(f"صيغة {field_label} غير صالحة؛ يجب أن تكون YYYY-MM-DD.")
    try:
        dt = datetime.strptime(date_part, "%Y-%m-%d")
    except ValueError:
        raise ValueError(f"{field_label} غير صالح ({date_part})؛ يرجى إدخال تاريخ ميلادي صحيح.")
    if dt.year < 1990 or dt.year > 2100:
        raise ValueError(f"سنة {field_label} يجب أن تكون بين 1990 و2100.")
    return date_part


def validate_date_range(
    date_from: Optional[str],
    date_to: Optional[str],
) -> Tuple[Optional[str], Optional[str]]:
    """Validate optional start/end dates and guarantee date_from <= date_to."""
    d_from = validate_iso_date(date_from, "تاريخ البداية", required=False)
    d_to = validate_iso_date(date_to, "تاريخ النهاية", required=False)
    if d_from and d_to and d_from > d_to:
        raise ValueError("تاريخ البداية يجب أن يسبق تاريخ النهاية أو يساويه.")
    return d_from, d_to


def validate_finite_number(
    value: Optional[float],
    field_label: str = "القيمة الرقمية",
    min_val: Optional[float] = None,
    strictly_positive: bool = False,
) -> Optional[float]:
    """Reject NaN, Infinity, or out-of-range numeric values before DB writes."""
    if value is None:
        return None
    try:
        if isinstance(value, bool):
            raise ValueError
        num = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"{field_label} يجب أن تكون رقماً صالحاً.")
    if not math.isfinite(num):
        raise ValueError(f"{field_label} يجب أن تكون قيمة رقمية منتهية وصالحة.")
    if strictly_positive and num <= 0:
        raise ValueError(f"{field_label} يجب أن تكون أكبر من الصفر.")
    if min_val is not None and num < min_val:
        raise ValueError(f"{field_label} لا يمكن أن تقل عن {min_val}.")
    return num


def validate_username(username: str) -> str:
    """Validate login username (3-50 ASCII letters/digits/._-, no whitespace)."""
    u = (username or "").strip()
    if not u:
        raise ValueError("اسم المستخدم مطلوب.")
    if not USERNAME_RE.match(u):
        raise ValueError(
            "اسم المستخدم يجب أن يتكون من 3 إلى 50 حرفاً (أحرف إنجليزية وأرقام و . _ - فقط بدون مسافات)."
        )
    return u


def nvarchar(value, limit):
    """NVARCHAR(n) stores n UTF-16 code units. Never discard a suffix."""
    text = str(value if value is not None else "").strip()
    if len(text.encode("utf-16-le")) > limit * 2:
        raise ValueError(f"النص أطول من سعة الحقل ({limit} وحدة). يرجى اختصاره.")
    return text


def document_caption(prefix: str, description: str) -> str:
    """Prefer the full source description over a generated header on overflow."""
    text = nvarchar(description, 400)
    label = prefix + text
    return label if len(label.encode("utf-16-le")) <= 800 else text


def validate_document_references(data):
    """Only omitted/None links may use the document's existing defaults."""
    for name in ("branch_id", "currency_id", "cost_center_id"):
        value = data.get(name)
        if value is None:
            continue
        if isinstance(value, str) and value.isdecimal():
            value = int(value)
        if type(value) is not int or not 1 <= value <= 2147483647:
            raise ValueError("معرف الفرع أو العملة أو مركز التكلفة غير صالح.")
