"""V191-01: document price conversion through actual Demo API and journal."""
import datetime as dt
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4
from fastapi.testclient import TestClient
from app.config import AppSettings, SecurityStateStore
from app.db import DemoDataStore
from app.main import create_app

class SalesCurrencyTests(unittest.TestCase):
    def test_document_currency_quote_and_posting(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(settings=AppSettings(mode="demo"),store=DemoDataStore(),
                             security_state=SecurityStateStore(Path(tmp)/"state.json"))
            with TestClient(app) as client:
                self.assertEqual(client.post("/api/auth/login",json={"username":"admin","password":"Admin@2026"}).status_code,200)
                headers={"X-CSRF-Token":client.cookies.get("csrf_token","")}
                day=dt.date.today().isoformat()
                def post(url,payload):
                    res=client.post(url,json=payload,headers=headers)
                    self.assertEqual(res.status_code,200,res.text)
                    return res.json()
                post("/api/purchasing/invoices",{"request_id":str(uuid4()),"supplier_id":1,"store_id":2,
                    "invoice_date":day,"payment_type":"CREDIT","lines":[{"item_id":1,"unit_id":1,"quantity":10,"unit_price_foreign":100}]})
                post("/api/sales/prices",{"item_id":1,"unit_id":1,"sale_price_base":3200})
                customer=post("/api/sales/customers",{"customer_name":"FX test","credit_limit_base":0})["item"]
                endpoint="/api/sales/prices/resolve"
                rate=client.get("/api/sales/invoice-rate",params={"currency_id":3,"on_date":day})
                self.assertEqual(rate.status_code,200,rate.text)
                self.assertEqual(rate.json()["exchange_rate"],1600)
                quote=client.get(endpoint,params={"item_id":1,"unit_id":1,"currency_id":3,"on_date":day})
                self.assertEqual(quote.status_code,200,quote.text)
                p=quote.json()
                self.assertEqual(p["sale_price_base"],3200)
                self.assertEqual(p["sale_price_foreign"],2)
                self.assertEqual(p["exchange_rate"],1600)
                base=client.get(endpoint,params={"item_id":1,"unit_id":1,"currency_id":1,"on_date":day}).json()
                self.assertEqual(base["sale_price_foreign"],3200)
                self.assertEqual(client.get(endpoint,params={"item_id":1,"unit_id":1,"currency_id":3}).status_code,400)
                inv=post("/api/sales/invoices",{"request_id":str(uuid4()),"customer_id":customer["customer_id"],
                     "store_id":2,"invoice_date":day,"payment_type":"CREDIT","currency_id":3,"exchange_rate":p["exchange_rate"],
                     "lines":[{"item_id":1,"unit_id":1,"quantity":1,"unit_price_foreign":p["sale_price_foreign"]}]})["invoice"]
                self.assertEqual(inv["net_total_foreign"],2)
                self.assertEqual(inv["net_total_base"],3200)
                j=client.get(f"/api/gl/journals/{inv['journal_id']}").json()
                self.assertEqual(j["total_debit_base"],j["total_credit_base"])
                self.assertEqual(j["total_credit_base"],3200+inv["total_cogs_base"])
                post("/api/accounting/exchange-rates",{"currency_id":3,"rate_date":day,"exchange_rate":1650,
                     "effective_at":day+" 23:59:00","notes":"FX regression"})
                detail=client.get(f"/api/sales/invoices/{inv['invoice_id']}").json()
                self.assertEqual(detail["exchange_rate"],1600)
                self.assertEqual(detail["net_total_base"],3200)
