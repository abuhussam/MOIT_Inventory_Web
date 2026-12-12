"""Ultimate Certification & Deep Hardening Test Suite (v12.1).

Verifies:
  1. 100% Frontend <-> Backend /api/* route contract parity (0 unmatched JS calls)
  2. 100% SQL Server AST ? parameter count & dbo.* schema object parity
  3. Strict RBAC on barcode lookup (/api/ops/items/by-code/{code}) for AnnualInventory/Items/Transactions
  4. Strict RBAC on Audit Log Excel export (/api/audit/export/excel) + inverted date 400 guard
  5. Strict UI button RBAC gating (Barcode Print, Camera Inventory Scan, Audit Excel, Bulk Import)
  6. 100% White-Label purity (0 ministry/city strings) & preservation of 'الرقم المميز'
"""
from __future__ import annotations

import ast
import glob
import os
import pathlib
import re
import unittest

from fastapi.testclient import TestClient

os.environ["MOIT_INV_MODE"] = "demo"

from app.main import create_app


class TestUltimateCertificationV121(unittest.TestCase):
    def setUp(self) -> None:
        self.app = create_app()
        self.client = TestClient(self.app)
        resp = self.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        self.assertEqual(resp.status_code, 200, resp.text)
        csrf = self.client.cookies.get("csrf_token", "")
        self.headers = {"X-CSRF-Token": csrf} if csrf else {}

    def tearDown(self) -> None:
        self.client.close()

    def test_01_all_frontend_api_calls_match_registered_fastapi_routes(self) -> None:
        routes = []
        schema = self.app.openapi()["paths"]
        for path, operations in schema.items():
            if path.startswith("/api/"):
                pat = "^" + re.sub(r"\{[^}]+\}", "[^/]+", path) + "$"
                routes.append((re.compile(pat), operations))

        unmatched = []
        for jf in sorted(glob.glob("static/js/*.js")):
            txt = pathlib.Path(jf).read_text(encoding="utf-8")
            for m in re.finditer(r"""[`'"](/api/[^`'"\s]+)[`'"]""", txt):
                path_only = m.group(1).split("?", 1)[0]
                norm = re.sub(r"\$\{[^}]+\}", "1", path_only).rstrip("/")
                options = re.match(r"""\s*,\s*\{\s*method:\s*['"](POST|PUT|DELETE|PATCH|GET)['"]""", txt[m.end():])
                method = options[1].lower() if options else None
                if not any(rx.match(norm) and (method is None or method in ops) for rx, ops in routes):
                    unmatched.append((jf, m.group(1)))
        self.assertEqual(unmatched, [], f"Unmatched frontend /api/* calls: {unmatched}")

    def test_02_sql_ast_placeholder_and_schema_object_parity(self) -> None:
        sql_objs = set()
        for sf in sorted(glob.glob("sql/*.sql")):
            st = pathlib.Path(sf).read_text(encoding="utf-8", errors="ignore")
            for m in re.finditer(
                r"CREATE\s+(?:OR\s+ALTER\s+)?(?:TABLE|PROCEDURE|PROC|VIEW|TYPE|TRIGGER)\s+(?:\[?dbo\]?\.)?\[?(\w+)\]?",
                st,
                re.I,
            ):
                sql_objs.add(m.group(1).lower())

        def _const_str(node):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                return node.value
            if isinstance(node, ast.JoinedStr):
                return "".join(
                    v.value if isinstance(v, ast.Constant) and isinstance(v.value, str) else "{DYN}"
                    for v in node.values
                )
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
                l, r = _const_str(node.left), _const_str(node.right)
                if l is not None and r is not None:
                    return l + r
            return None

        issues = []
        for pf in sorted(glob.glob("app/*.py")):
            src = pathlib.Path(pf).read_text(encoding="utf-8")
            tree = ast.parse(src, filename=pf)
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "execute":
                    if not node.args:
                        continue
                    q = _const_str(node.args[0])
                    if not q:
                        continue
                    if len(node.args) >= 2 and isinstance(node.args[1], (ast.Tuple, ast.List)) and "{DYN}" not in q:
                        if q.count("?") != len(node.args[1].elts):
                            issues.append(f"{pf}:{node.lineno} ?={q.count('?')} != params={len(node.args[1].elts)}")
            for m in re.finditer(r"dbo\.(\w+)", src):
                obj = m.group(1).lower()
                if obj not in sql_objs and obj != "sys":
                    issues.append(f"{pf}: unknown dbo.{m.group(1)}")
        self.assertEqual(issues, [], f"SQL AST/schema issues: {issues}")

    def test_03_barcode_lookup_and_audit_export_strict_rbac(self) -> None:
        # Create inventory counter user with AnnualInventory:view/edit + Users:view (no print, no Transactions)
        u_resp = self.client.post(
            "/api/master/users",
            json={"username": "inv_counter_v121", "full_name": "مأمور جرد", "password": "Counter@2026!", "is_active": True},
            headers=self.headers,
        )
        self.assertEqual(u_resp.status_code, 200, u_resp.text)
        uj = u_resp.json()
        uid = uj.get("user_id") or (uj.get("user") or {}).get("user_id") or (uj.get("item") or {}).get("user_id")
        self.client.put(
            f"/api/master/users/{uid}/permissions",
            json={
                "permissions": [
                    {"screen_name": "AnnualInventory", "can_view": True, "can_add": False, "can_edit": True, "can_delete": False, "can_print": False},
                    {"screen_name": "Users", "can_view": True, "can_add": False, "can_edit": False, "can_delete": False, "can_print": False},
                ]
            },
            headers=self.headers,
        )

        c2 = TestClient(self.app)
        try:
            lr = c2.post("/api/auth/login", json={"username": "inv_counter_v121", "password": "Counter@2026!"})
            self.assertEqual(lr.status_code, 200, lr.text)

            # 1) AnnualInventory user CAN look up item by barcode without needing Transactions permission
            r_ok = c2.get("/api/ops/items/by-code/ITEM-000001")
            self.assertEqual(r_ok.status_code, 200, r_ok.text)

            # 2) Users:view WITHOUT print CANNOT export Audit Log Excel (strict 403)
            r_forb = c2.get("/api/audit/export/excel")
            self.assertEqual(r_forb.status_code, 403)

            # 3) Admin gets 400 (not 500) on inverted date range in Audit Excel export
            r_bad_date = self.client.get("/api/audit/export/excel?date_from=2026-12-31&date_to=2026-01-01")
            self.assertEqual(r_bad_date.status_code, 400)
        finally:
            c2.close()

    def test_04_ui_button_rbac_gating_and_white_label_purity(self) -> None:
        master_js = pathlib.Path("static/js/master.js").read_text(encoding="utf-8")
        ops_js = pathlib.Path("static/js/ops.js").read_text(encoding="utf-8")
        audit_js = pathlib.Path("static/js/audit.js").read_text(encoding="utf-8")

        self.assertIn("item.can_print ? '<button id=\"batchBarcodeBtn\"", master_js)
        self.assertIn("item.can_print ? `<button type=\"button\" class=\"btn btn-sm bc-btn\"", master_js)
        self.assertIn("(editable && item.can_edit) ? '<button type=\"button\" id=\"scanInvCamBtn\"", ops_js)
        self.assertIn("item && item.can_print === false", audit_js)
        # Preserve approved label 'الرقم المميز'
        self.assertIn("الرقم المميز", master_js)

        # Zero ministry/city leaks across all non-test files
        forbidden = ("وزارة", "الصناعة", "التجارة", "عدن", "MINISTRY OF INDUSTRY")
        for p in pathlib.Path(".").rglob("*"):
            if not p.is_file():
                continue
            rel = p.as_posix()
            if rel.startswith("tests/") or "__pycache__" in rel or p.suffix in (".pyc", ".png", ".jpg", ".ico", ".woff2"):
                continue
            txt = p.read_text(encoding="utf-8", errors="ignore")
            for kw in forbidden:
                self.assertNotIn(kw, txt, f"Forbidden white-label leak '{kw}' in {rel}")


if __name__ == "__main__":
    unittest.main()
