"""Actual Demo browser create-form open/keyboard/close acceptance. No writes."""
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
OUT=Path("browser-evidence/dialogs-v20")
OUT.mkdir(parents=True,exist_ok=True)
BASE="http://127.0.0.1:8094"
# Actual controls and rendered forms; not a synthetic HTML reconstruction.
CASES=(
    ("Stores","addStoreBtn"),("Categories","addCatBtn"),("Units","addUnitBtn"),
    ("Items","addItemBtn"),("Users","addUserBtn"),("TransactionLookups","addLkpBtn"),
    ("Archive","newFolderBtn"),("Archive","newDocBtn"),("ArchiveSecurityGroups","addGrpBtn"),
    ("Transactions","newTxBtn"),("AnnualInventory","newInvBtn"),
    ("Customers","addCusBtn"),("Suppliers","addSupBtn"),
    ("SalesInvoices","addSiBtn"),("PurchaseInvoices","addPiBtn"),
    ("GeneralJournal","addJournalBtn"),("ChartOfAccounts","addCoaBtn"),
    ("CostCenters","addCcBtn"),("Currencies","addCurBtn"),("FiscalPeriods","addFyBtn"),
    ("Branches","addBrBtn"),("TreasurySetup","trsAddBtn"),
    ("TreasuryVouchers","addRvBtn"),("TreasuryVouchers","addPvBtn"),
)
rows=[]
with (OUT/"server.log").open("w",encoding="utf8") as log:
    server=subprocess.Popen([sys.executable,"-m","uvicorn","app.main:app","--host","127.0.0.1","--port","8094"],cwd=ROOT,
        env={**os.environ,"MOIT_INV_MODE":"demo"},stdout=log,stderr=subprocess.STDOUT)
    try:
        for attempt in range(60):
            if server.poll() is not None:raise RuntimeError("Demo exited")
            try:
                with urlopen(BASE+"/api/health",timeout=1) as response:
                    assert json.load(response)["database"]["mode"]=="demo"
                break
            except OSError:time.sleep(1)
        else:raise RuntimeError("Demo not ready")
        with sync_playwright() as playwright:
            for engine in ("chromium","firefox"):
                browser=getattr(playwright,engine).launch()
                try:
                    for width,height in ((1440,900),(390,844)):
                        ctx=browser.new_context(viewport={"width":width,"height":height},reduced_motion="reduce")
                        page=ctx.new_page()
                        errors=[];writes=[]
                        page.on("pageerror",lambda error:errors.append(str(error)))
                        page.goto(BASE+"/login")
                        page.locator("#username").fill("admin")
                        page.locator("#password").fill("Admin@2026")
                        page.locator("#submitBtn").click()
                        page.wait_for_function('typeof window.moitNavigateToScreen==="function"')
                        def read_only(route):
                            if route.request.method not in ("GET","HEAD","OPTIONS"):
                                writes.append({"method":route.request.method,"url":route.request.url.split("?")[0]})
                                route.abort()
                            else:route.continue_()
                        page.route("**/api/**",read_only)
                        for screen,control in CASES:
                            row={"engine":engine,"width":width,"screen":screen,"control":control}
                            prior_errors=len(errors)
                            try:
                                assert page.evaluate("(name)=>window.moitNavigateToScreen(name)",screen) is not False
                                expect(page.locator('.sidebar .nav-item[data-screen="'+screen+'"]')).to_have_class(__import__("re").compile(r"\bactive\b"))
                                expect(page.locator("#masterView")).not_to_have_attribute("aria-busy","true",timeout=15000)
                                launcher=page.locator("#"+control)
                                expect(launcher).to_be_visible(timeout=15000)
                                launcher.click()
                                dialog=page.locator('.modal-backdrop.open[role="dialog"]:visible').last
                                expect(dialog).to_be_visible(timeout=15000)
                                expect(dialog).to_have_attribute("aria-modal","true")
                                title_id=dialog.get_attribute("aria-labelledby")
                                assert title_id and dialog.locator("#"+title_id).inner_text().strip(),"missing accessible dialog name"
                                page.wait_for_function("""()=>[...document.querySelectorAll('.modal-backdrop.open[role="dialog"]')].some(x=>x.contains(document.activeElement))""")
                                nodes=dialog.evaluate("""el=>{const nodes=[...el.querySelectorAll('a[href],button,input,select,textarea,[tabindex],[contenteditable=true]')].filter(x=>!x.disabled&&x.tabIndex>=0&&x.getClientRects().length&&getComputedStyle(x).visibility==='visible'&&!x.closest('[inert],[aria-hidden=true]'));nodes[nodes.length-1]?.focus();return nodes.length;}""")
                                assert nodes>=2,"no actionable dialog fields"
                                page.keyboard.press("Tab")
                                assert dialog.evaluate("el=>el.contains(document.activeElement)"),"Tab escaped modal"
                                page.keyboard.press("Shift+Tab")
                                assert dialog.evaluate("el=>el.contains(document.activeElement)"),"Shift+Tab escaped modal"
                                shot=OUT/f"{engine}-{width}-{control}.png"
                                page.screenshot(path=str(shot),animations="disabled")
                                row.update(title=dialog.locator("#"+title_id).inner_text(),controls=nodes,screenshot=shot.name,sha256=hashlib.sha256(shot.read_bytes()).hexdigest())
                                page.keyboard.press("Escape")
                                # Some forms finish initial asynchronous row setup
                                # and regard it as dirty. Discard only the unsaved
                                # test form; no posting/financial mutation.
                                if page.get_by_role("button",name="تجاهل وإغلاق",exact=True).count():
                                    page.get_by_role("button",name="تجاهل وإغلاق",exact=True).click()
                                expect(page.locator('.modal-backdrop.open[role="dialog"]:visible')).to_have_count(0,timeout=10000)
                                assert not errors[prior_errors:],errors[prior_errors:]
                                assert not writes,writes
                                row["status"]="PASS"
                            except Exception as exc:
                                row.update(status="FAIL",error=str(exc))
                                page.screenshot(path=str(OUT/f"FAIL-{engine}-{width}-{control}.png"))
                                rows.append(row)
                                raise
                            rows.append(row)
                        ctx.close()
                finally:browser.close()
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill()
        (OUT/"results.json").write_text(json.dumps({"source_sha":os.environ.get("GITHUB_SHA"),"scope":"actual Demo dialogs; no posting or full CRUD claim","expected":len(CASES)*4,"rows":rows},ensure_ascii=False,indent=2),encoding="utf8")
assert len(rows)==len(CASES)*4 and all(row["status"]=="PASS" for row in rows)
print("PASS actual dialog open/keyboard/close",len(rows),flush=True)
