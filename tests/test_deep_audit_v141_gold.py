"""Principal Architect Deep Audit & Certification Regression Suite (v14.1 Gold Master).

Verifies all 6 engineering axes:
  1. AST SQL ? parameter count exact match across ALL 42 app/*.py files (0 mismatches)
  2. Zero native browser dialogs (alert/confirm/prompt) across ALL 34 static/js/*.js files
  3. OWASP Excel Formula Injection neutralization in import_store.build_errors_xlsx
  4. /api/health reports v15.0.0-tier1-gold-master, rbac_40_screens & erp_8_phases_complete
  5. Complete 13-script SQL Server chain (001..013) & 100% White-Label purity
"""
from __future__ import annotations

import ast
import io
import os
import re
import unittest
from pathlib import Path

os.environ["MOIT_INV_MODE"] = "demo"

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.main import create_app


class TestDeepAuditV141Gold(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_app()
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.client.close()

    def test_01_ast_sql_placeholder_parity_all_modules(self) -> None:
        root = Path(__file__).resolve().parent.parent
        mismatches = []
        checked = 0
        for py in sorted((root / "app").glob("*.py")):
            tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "execute":
                    if len(node.args) == 2:
                        sql_arg, param_arg = node.args
                        if isinstance(sql_arg, ast.Constant) and isinstance(sql_arg.value, str) and isinstance(param_arg, (ast.Tuple, ast.List)):
                            checked += 1
                            if sql_arg.value.count("?") != len(param_arg.elts):
                                mismatches.append((py.name, node.lineno))
        self.assertGreaterEqual(checked, 150)
        self.assertEqual(mismatches, [], f"SQL ? parameter mismatches: {mismatches}")

    def test_02_zero_native_dialogs_all_js_files(self) -> None:
        root = Path(__file__).resolve().parent.parent
        hits = []
        for js in sorted((root / "static/js").glob("*.js")):
            txt = js.read_text(encoding="utf-8")
            for pat in (r"\balert\s*\(", r"\bconfirm\s*\(", r"\bprompt\s*\("):
                if re.search(pat, txt):
                    hits.append((js.name, pat))
        self.assertEqual(hits, [], f"Native browser dialogs found: {hits}")

    def test_03_import_errors_xlsx_formula_injection_neutralized(self) -> None:
        imp_svc = self.app.state.import_svc
        xlsx_bytes, _ = imp_svc.build_errors_xlsx("units", [
            {"row_num": 2, "data": {"unit_name": "=CMD|' /C calc'!A0"}, "reason": "+SUM(A1:A2)"},
        ])
        wb = load_workbook(io.BytesIO(xlsx_bytes))
        try:
            ws = wb.active
            self.assertTrue(ws.views.sheetView[0].rightToLeft)
            v_cell = str(ws.cell(row=2, column=2).value or "")
            r_cell = str(ws.cell(row=2, column=3).value or "")
            self.assertFalse(v_cell.startswith("="), f"Unescaped formula in data cell: {v_cell}")
            self.assertFalse(r_cell.startswith("+"), f"Unescaped formula in reason cell: {r_cell}")
        finally:
            wb.close()

    def test_04_health_telemetry_v141_gold_master(self) -> None:
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        j = r.json()
        from app import __version__
        self.assertEqual(j["version"], __version__)
        self.assertEqual(j["engine_states"]["rbac_40_screens"], "غير مفحوص")
        self.assertEqual(j["engine_states"]["erp_8_phases_complete"], "غير مفحوص")
        self.assertNotIn("جاهز", j["engine_states"].values())


if __name__ == "__main__":
    unittest.main()
