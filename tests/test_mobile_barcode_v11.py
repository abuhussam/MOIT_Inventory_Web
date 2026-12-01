import os
import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient

os.environ["MOIT_INV_MODE"] = "demo"
from app.main import app
from app.ssl_local import ensure_local_ssl_cert


class TestMobileBarcodeV11(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        r = cls.client.post("/api/auth/login", json={"username": "admin", "password": "Admin@2026"})
        assert r.status_code == 200
        cls.base = Path(__file__).resolve().parent.parent

    def test_item_by_code_valid_missing_and_inactive(self):
        # Valid item
        r = self.client.get("/api/ops/items/by-code/ITEM-000001?store_id=2")
        self.assertEqual(r.status_code, 200, r.text)
        it = r.json()["item"]
        self.assertEqual(it["item_code"], "ITEM-000001")
        self.assertTrue(len(it["units"]) >= 1)
        self.assertIsNotNone(it["balance"])

        # Missing item -> 404 Arabic error
        r404 = self.client.get("/api/ops/items/by-code/NO-SUCH-CODE-999")
        self.assertEqual(r404.status_code, 404)
        self.assertIn("لم يتم العثور", r404.json()["detail"])

    def test_atomic_scan_increment_undo_and_negative_guard(self):
        # Create a fresh annual inventory session on operational store 2
        cr = self.client.post("/api/ops/annual-inventory", json={
            "inventory_year": 2026,
            "store_id": 2,
            "inventory_date": "2026-11-29",
            "notes": "جلسة اختبار المسح بالكاميرا v11",
        })
        self.assertEqual(cr.status_code, 200, cr.text)
        inv_id = cr.json()["item"]["inventory_id"]

        # Scan +1 twice -> counted_quantity == 2
        r1 = self.client.post(f"/api/ops/inventory/{inv_id}/scan-increment", json={"item_code": "ITEM-000001", "delta": 1})
        self.assertEqual(r1.status_code, 200, r1.text)
        self.assertEqual(r1.json()["line"]["counted_quantity"], 1.0)

        r2 = self.client.post(f"/api/ops/inventory/{inv_id}/scan-increment", json={"item_code": "ITEM-000001", "delta": 1})
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()["line"]["counted_quantity"], 2.0)

        # Undo -1 -> counted_quantity == 1
        ru = self.client.post(f"/api/ops/inventory/{inv_id}/scan-increment", json={"item_code": "ITEM-000001", "delta": -1})
        self.assertEqual(ru.status_code, 200)
        self.assertEqual(ru.json()["line"]["counted_quantity"], 1.0)

        # Prevent negative count (delta -5 from 1 -> 400 Arabic error)
        rneg = self.client.post(f"/api/ops/inventory/{inv_id}/scan-increment", json={"item_code": "ITEM-000001", "delta": -5})
        self.assertEqual(rneg.status_code, 400)
        self.assertIn("سالبة", rneg.json()["detail"])

        # Manual set_qty mode -> 15
        rset = self.client.post(f"/api/ops/inventory/{inv_id}/scan-increment", json={"item_code": "ITEM-000001", "set_qty": 15})
        self.assertEqual(rset.status_code, 200)
        self.assertEqual(rset.json()["line"]["counted_quantity"], 15.0)

        # Cancel session -> subsequent scan must be rejected (400)
        rcan = self.client.post(f"/api/ops/annual-inventory/{inv_id}/cancel", json={"notes": "إلغاء اختبار"})
        self.assertEqual(rcan.status_code, 200)
        rclosed = self.client.post(f"/api/ops/inventory/{inv_id}/scan-increment", json={"item_code": "ITEM-000001", "delta": 1})
        self.assertEqual(rclosed.status_code, 400)
        self.assertIn("معتمدة أو ملغاة", rclosed.json()["detail"])

    def test_offline_local_ssl_cert_generation(self):
        with tempfile.TemporaryDirectory() as td:
            cert_p, key_p, ip = ensure_local_ssl_cert(cert_dir=Path(td), lan_ip="192.168.1.50")
            self.assertTrue(cert_p.exists() and key_p.exists())
            self.assertEqual(ip, "192.168.1.50")
            self.assertIn(b"BEGIN CERTIFICATE", cert_p.read_bytes())
            self.assertIn(b"BEGIN RSA PRIVATE KEY", key_p.read_bytes())

    def test_v11_frontend_wiring_and_crlf_https_launcher(self):
        idx = (self.base / "static/index.html").read_text(encoding="utf-8")
        self.assertIn("barcode-pro.js?v=__ASSET_VERSION__", idx)
        self.assertIn("camera-scanner.js?v=__ASSET_VERSION__", idx)
        self.assertIn('id="mobileBottomNav"', idx)
        bc = (self.base / "static/js/barcode-pro.js").read_text(encoding="utf-8")
        self.assertIn('shape-rendering="crispEdges"', bc)
        self.assertIn("50mm 30mm", bc)
        cam = (self.base / "static/js/camera-scanner.js").read_text(encoding="utf-8")
        self.assertIn("BarcodeDetector", cam)
        self.assertIn("visibilitychange", cam)
        raw_bat = (self.base / "start_server_https.bat").read_bytes()
        self.assertIn(b"\r\n", raw_bat)
        self.assertNotIn(b"\n", raw_bat.replace(b"\r\n", b""))


if __name__ == "__main__":
    unittest.main()
