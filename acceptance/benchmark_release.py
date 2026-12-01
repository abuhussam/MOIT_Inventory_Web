"""Usage: python benchmark_release.py <unpacked release root>. Includes one warm-up."""
import json
from pathlib import Path
import statistics
import sys
from time import perf_counter

root=Path(sys.argv[1]).resolve()
sys.path[:0]=[str(root),str(root/"tests")]
from test_realized_fx_settlement_p2_v180 import TestRealizedFxSettlementPhase2
from app.fin_reports_store import FinancialReportsService

f=TestRealizedFxSettlementPhase2()
f.setUp()
f.today="2026-01-10"
base=f._seed_credit_sales_invoice(137.25,1)
f.store.sales_invoices.extend(dict(base,invoice_id=i) for i in range(2,5002))
item=f.store.items[0]
f.store.items.extend(dict(item,item_id=10000+i,item_code=f"BENCH-{i:04}") for i in range(1,5002))
fin=FinancialReportsService(f.store,f.acct,f.gl,f.purchasing,f.sales)
cases={"aging":lambda:fin.get_aging_report("CUSTOMERS",f.today)["totals"]["total"],
       "search":lambda:len(f.master.list_items(search="BENCH-5001"))}
for name,func in cases.items():
    result=func()
    samples=[]
    for _ in range(41):
        start=perf_counter()
        assert func()==result
        samples.append((perf_counter()-start)*1000)
    print(json.dumps(dict(case=name,result=result,iterations=len(samples),
                          p50_ms=round(statistics.median(samples),3),p95_ms=round(sorted(samples)[38],3))))
