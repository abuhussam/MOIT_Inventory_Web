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
                    expect(form.locator("."+prefix+"-it").first.locator("option")).to_have_count(10001,timeout=60000)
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
                        assert observed["option_nodes"]==count*10001
                        assert observed["last_options"]==10001
                        perf={m["name"]:m["value"] for m in cdp.send("Performance.getMetrics")["metrics"]}
                        row={"screen":screen,"rows":count,"catalog":10000,"opening_ms":opening_ms,
                            "incremental_add_ms":elapsed_ms,"option_nodes":observed["option_nodes"],
                            "js_heap_used_bytes":perf.get("JSHeapUsedSize"),"browser_nodes":perf.get("Nodes"),
                            "first_quantity_preserved":True,"status":"MEASURED"}
                        measurements.append(row); save()
                        print("V191-08 catalog diagnostic",json.dumps(row),flush=True)
                        previous=count
                    assert not errors,errors
                    ctx.close()
                finally:browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill()
        save()
assert len(measurements)==8
