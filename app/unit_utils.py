"""Pure Multi-Unit Balance Breakdown Utility (v12.3).

Decomposes a base-unit quantity (smallest unit) into a human-readable Arabic
multi-unit representation using dbo.ItemUnits conversion factors, without
altering any underlying base-unit accounting values.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List


def _fmt_num(val: float) -> str:
    rounded = round(float(val), 3)
    if abs(rounded - round(rounded)) < 1e-6:
        return str(int(round(rounded)))
    return f"{rounded:.3f}".rstrip("0").rstrip(".")


def format_unit_breakdown(
    base_qty: Any,
    item_units: List[Dict[str, Any]],
    fallback_unit_name: str = "",
) -> str:
    """Format base_qty using item_units sorted from largest conversion_factor to smallest.

    Examples (باكت=50, شريط=10, حبة=1):
      - 65   -> "1 باكت + 1 شريط + 5 حبة"
      - 387  -> "7 باكت + 3 شريط + 7 حبة"
      - 100  -> "2 باكت"
      - 0    -> "0 حبة"
      - -65  -> "- (1 باكت + 1 شريط + 5 حبة)"
      - 12.5 -> "1 شريط + 2.5 حبة"
    """
    try:
        qty = float(base_qty)
        if not math.isfinite(qty) or isinstance(base_qty, bool):
            return "غير متاح"
    except (TypeError, ValueError, OverflowError):
        return "غير متاح"

    # Filter valid positive-factor active units and deduplicate by factor
    valid_units: List[Dict[str, Any]] = []
    seen_factors = set()
    for u in item_units or []:
        if u.get("is_active") is False:
            continue
        try:
            cf = float(u.get("conversion_factor", 1.0))
        except (TypeError, ValueError):
            continue
        uname = str(u.get("unit_name") or "").strip()
        if not math.isfinite(cf) or cf <= 0 or not uname:
            continue
        key = round(cf, 6)
        if key in seen_factors:
            continue
        seen_factors.add(key)
        valid_units.append({"unit_name": uname, "conversion_factor": cf})

    # Find smallest (base) unit name
    valid_units.sort(key=lambda x: x["conversion_factor"])
    base_unit_name = (
        valid_units[0]["unit_name"]
        if valid_units
        else (fallback_unit_name or "").strip()
    )

    if abs(qty) < 1e-9:
        return f"0 {base_unit_name}".strip()

    negative = qty < 0
    rem = abs(qty)

    # Single-unit (or no larger unit > 1): concise direct format
    larger_units = [u for u in valid_units if u["conversion_factor"] > 1.0 + 1e-9]
    if not larger_units:
        core = f"{_fmt_num(rem)} {base_unit_name}".strip()
        return f"-{core}" if negative else core

    # Sort descending by conversion_factor (largest package first)
    larger_units.sort(key=lambda x: x["conversion_factor"], reverse=True)
    parts: List[str] = []
    for u in larger_units:
        cf = u["conversion_factor"]
        cnt = int((rem + 1e-9) // cf)
        if cnt > 0:
            parts.append(f"{cnt} {u['unit_name']}")
            rem = max(0.0, rem - cnt * cf)

    if rem > 1e-6 or not parts:
        parts.append(f"{_fmt_num(rem)} {base_unit_name}".strip())

    joined = " + ".join(parts)
    if negative:
        return f"- ({joined})" if len(parts) > 1 else f"-{joined}"
    return joined
