"""V191-08 diagnostic of the actual invoice composer with a synthetic 10k catalog.
No financial writes, no timings advertised as production SLA. Browser-only cost.
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse,parse_qs
from urllib.request import urlopen
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[3]
BASE="http://127.0.0.1:8094"
OUT=Path("invoice-catalog-evidence")
OUT.mkdir(exist_ok=True)
measurements=[]
def save():
    (OUT/"metrics.json").write_text(json.dumps({"scope":"actual UI, synthetic catalog API fixture, no posting",
        "source_sha":os.environ.get("GITHUB_SHA"),"engine":"chromium","samples":measurements},indent=2),encoding="utf-8")
with (OUT/"server.log").open("w",encoding="utf-8") as log:
    server=subprocess.Popen([sys.executable,"-m","uvicorn","app.main:app","--host","127.0.0.1","--port","8094"],cwd=ROOT,
        env={**os.environ,"MOIT_INV_MODE":"demo"},stdout=log,stderr=subprocess.STDOUT)
    try:
        for _ in range(60):
            if server.poll() is not None: raise RuntimeError("Demo server exited")
            try:
                with urlopen(BASE+"/api/health",timeout=1) as response:
                    assert json.load(response)["database"]["mode"]=="demo"
                break
            except OSError: time.sleep(1)
        else: raise RuntimeError("Demo not ready")
        with sync_playwright() as p:
            for screen,add,form_id,prefix in (("PurchaseInvoices","addPiBtn","newPiForm","pi"),("SalesInvoices","addSiBtn","newSiForm","si")):
                browser=p.chromium.launch()
                try:
                    ctx=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
                    page=ctx.new_page()
                    errors=[]
                    page.on("pageerror",lambda exc:errors.append(str(exc)))
                    page.goto(BASE+"/login")
                    page.locator("#username").fill("admin")
                    page.locator("#password").fill("Admin@2026")
                    page.locator("#submitBtn").click()
                    expect(page.locator("#userHandle")).to_have_text("@admin")
                    catalog_res=page.request.get(BASE+"/api/master/items",params={"page":1,"page_size":1,"include_inactive":"false"})
                    assert catalog_res.status==200
                    real=catalog_res.json()["items"][0]
                    unit=real.get("base_unit_id") or real.get("unit_id")
                    assert unit
                    # Only the first item is real; never submit or request prices for synthetic IDs.
                    items=[real]+[dict(real,item_id=1000000+i,item_code=f"V191-{i:05d}",item_name=f"Catalog fixture {i:05d}") for i in range(1,10000)]
                    if prefix=="pi":
                        unit_list=page.request.get(BASE+"/api/master/units").json()["items"]
                        alt=next(u["unit_id"] for u in unit_list if u["unit_id"]!=unit)
                        items[-1]=dict(items[-1],unit_id=alt)
                        items[-1].pop("base_unit_id",None)
                    def catalog(route):
                        args=parse_qs(urlparse(route.request.url).query)
                        if args.get("page_size")!=["500"]:
                            route.continue_()
                            return
                        number=int(args.get("page",["1"])[0])
                        route.fulfill(json={"items":items[(number-1)*500:number*500],
                            "total_count":10000,"total_pages":20,"page":number,"page_size":500})
                    page.route("**/api/master/items?**",catalog)
                    page.locator("#navQuickFilter").fill(screen)
                    page.locator(f'.sidebar .nav-item[data-screen="{screen}"]').click()
                    start=time.perf_counter()
                    page.locator("#"+add).click()
                    form=page.locator("#"+form_id)
                    expect(form).to_be_visible(timeout=60000)
                    opening_ms=round((time.perf_counter()-start)*1000,3)
                    expect(form.locator("."+prefix+"-it").first.locator("option")).to_have_count(41,timeout=60000)
                    expect(form.locator(".invoice-item-search")).to_have_count(1)
                    first_select=form.locator("."+prefix+"-it").first
                    first_select.select_option(str(real["item_id"]))
                    expect(first_select).to_have_value(str(real["item_id"]))
                    first_search=form.locator(".invoice-item-search").first
                    # Full catalog remains accessible; searching must never change
                    # the current selection or overwrite a manually entered price.
                    first_price=form.locator("."+prefix+"-pr").first
                    first_price.fill("9.125")
                    for code,index in (("V191-00001",1),("V191-05000",5000),("V191-09999",9999)):
                        first_search.fill(code)
                        expect(first_select.locator(f'option[value="{1000000+index}"]')).to_have_count(1)
                        expect(first_select).to_have_value(str(real["item_id"]))
                        expect(first_price).to_have_value("9.125")
                    first_search.fill("V191-no-match")
                    expect(form.locator(".invoice-item-status").first).to_contain_text("لا توجد نتائج")
                    expect(first_select).to_have_value(str(real["item_id"]))
                    first_search.fill("")
                    previous=0
                    cdp=ctx.new_cdp_session(page)
                    cdp.send("Performance.enable")
                    for count in (1,10,50,100):
                        # Use the real add-row click handler in bounded batches.
                        # This measures handler+DOM work, not pointer latency.
                        begin=time.perf_counter()
                        for _ in range(max(0,count-max(1,previous))):
                            page.evaluate("(id)=>document.getElementById(id).click()",prefix+"AddLnBtn")
                        elapsed_ms=round((time.perf_counter()-begin)*1000,3)
                        expect(form.locator("."+prefix+"-it")).to_have_count(count)
                        quantities=form.locator("."+prefix+"-qty")
                        if count==1:
                            quantities.first.fill("7")
                        assert quantities.first.input_value()=="7","existing quantity lost"
                        observed=page.evaluate("""(p)=>({
                            option_nodes:[...document.querySelectorAll('.'+p+'-it')].reduce((n,el)=>n+el.options.length,0),
                            last_options:[...document.querySelectorAll('.'+p+'-it')].at(-1).options.length
                        })""",prefix)
                        assert observed["option_nodes"]<=count*42,(count,observed)
                        assert observed["last_options"]<=42
                        assert first_select.input_value()==str(real["item_id"])
                        assert first_price.input_value()=="9.125"
                        perf={m["name"]:m["value"] for m in cdp.send("Performance.getMetrics")["metrics"]}
                        row={"screen":screen,"rows":count,"catalog":10000,"opening_ms":opening_ms,
                            "incremental_add_ms":elapsed_ms,"option_nodes":observed["option_nodes"],
                            "js_heap_used_bytes":perf.get("JSHeapUsedSize"),"browser_nodes":perf.get("Nodes"),
                            "first_quantity_preserved":True,"selection_and_manual_price_preserved":True,
                            "option_budget_per_row":42,"status":"PASS"}
                        measurements.append(row); save()
                        print("V191-08 catalog diagnostic",json.dumps(row),flush=True)
                        previous=count
                    last_search=form.locator(".invoice-item-search").last
                    last_select=form.locator("."+prefix+"-it").last
                    last_search.fill("V191-09999")
                    expect(last_select.locator('option[value="1009999"]')).to_have_count(1)
                    # Select a synthetic item in purchase only; sale price requires
                    # actual financial data and is covered by the real SQL tests.
                    if prefix=="pi":
                        last_select.select_option("1009999")
                        expect(last_select).to_have_value("1009999")
                        last_search.fill("V191-00001")
                        expect(last_select).to_have_value("1009999")
                        expect(form.locator(".pi-un").last).to_have_value(str(alt))
                        form.locator("#piPasteLnBtn").click()
                        source=page.locator("[data-paste-source]")
                        source.fill("V191-09999\t3.7501\t56.7543")
                        page.locator("[data-paste-check]").click()
                        expect(page.locator("[data-paste-apply]")).to_be_disabled()
                        source.fill("V191-09999\t3.750\t56.7543")
                        page.locator("[data-paste-check]").click()
                        page.locator("[data-paste-apply]").click()
                        expect(form.locator(".pi-it").last).to_have_value("1009999")
                        expect(form.locator(".pi-un").last).to_have_value(str(alt))
                        expect(form.locator(".pi-qty").last).to_have_value("3.75")
                        expect(form.locator(".pi-pr").last).to_have_value("56.7543")
                        print("PASS purchase master unit and exact Excel draft with non-first unit",flush=True)
                    assert not errors,errors
                    ctx.close()
                finally:browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill()
        save()
assert len(measurements)==8
