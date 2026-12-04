"""Focused actual application screenshots and layout checks; Demo only, not CRUD/zoom certification."""
import json, os, re, subprocess, sys, time
from pathlib import Path
from urllib.request import urlopen
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
OUT=Path('browser-evidence/v192-reference-views')
OUT.mkdir(parents=True,exist_ok=True)
BASE='http://127.0.0.1:8091'
screens=('Dashboard','Items','SalesInvoices','Reports')
sizes=((1920,1080),(1366,768),(1024,768),(768,1024),(390,844))
rows=[]
with (OUT/'server.log').open('w',encoding='utf8') as log:
    server=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port','8091'],cwd=ROOT,env={**os.environ,'MOIT_INV_MODE':'demo'},stdout=log,stderr=subprocess.STDOUT)
    try:
        for _ in range(60):
            if server.poll() is not None: raise RuntimeError('Demo server exited')
            try:
                with urlopen(BASE+'/api/health',timeout=1) as response:
                    assert json.load(response)['database']['mode']=='demo'
                break
            except OSError: time.sleep(1)
        else: raise RuntimeError('Demo unavailable')
        with sync_playwright() as p:
            for engine in ('chromium','firefox'):
                browser=getattr(p,engine).launch()
                try:
                    for width,height in sizes:
                        ctx=browser.new_context(viewport={'width':width,'height':height},reduced_motion='reduce')
                        page=ctx.new_page()
                        errors=[]
                        page.on('pageerror',lambda e:errors.append(str(e)))
                        page.goto(BASE+'/login')
                        page.locator('#username').fill('admin')
                        page.locator('#password').fill('Admin@2026')
                        page.locator('#submitBtn').click()
                        page.wait_for_function('typeof window.moitNavigateToScreen==="function"')
                        for theme in ('light','dark'):
                            # Use a real theme selector; dark is the existing default theme ID if present.
                            pop=page.locator('#themeStudioPop')
                            page.locator('#themeToggle').click()
                            expect(pop).to_be_visible()
                            ids=pop.locator('[data-theme-id]').evaluate_all('(els)=>els.map(e=>e.dataset.themeId)')
                            theme_id=theme if theme in ids else next((x for x in ids if x!='light'),None)
                            assert theme_id is not None
                            pop.locator('[data-theme-id="'+theme_id+'"]').click()
                            expect(pop).to_be_hidden()
                            for screen in screens:
                                row={'engine':engine,'width':width,'height':height,'theme':theme_id,'screen':screen}
                                before=len(errors)
                                try:
                                    if page.locator('#mobileMenuBtn').is_visible() and not page.locator('#sidebar.open').count():
                                        page.locator('#mobileMenuBtn').click()
                                        expect(page.locator('#sidebar')).to_have_class(re.compile(r'\bopen\b'))
                                    page.locator('#navQuickFilter').fill(screen)
                                    button=page.locator('.sidebar .nav-item[data-screen="'+screen+'"]')
                                    title=button.locator('.nav-item-txt').inner_text()
                                    button.click()
                                    expect(page.locator('#viewTitle')).to_have_text(title)
                                    page.wait_for_load_state('networkidle')
                                    row.update(page.evaluate("""()=>({
                                      overflow:Math.max(0,document.documentElement.scrollWidth-innerWidth),
                                      actualTheme:document.documentElement.dataset.theme,
                                      visibleTables:[...document.querySelectorAll('.table-wrap')].filter(x=>x.getClientRects().length).map(x=>({client:x.clientWidth,scroll:x.scrollWidth,overflowX:getComputedStyle(x).overflowX})),
                                      reducedMotion:matchMedia('(prefers-reduced-motion: reduce)').matches,
                                      overflowCandidates:document.documentElement.scrollWidth>innerWidth ? [...document.querySelectorAll('#dashboardView *')].filter(x=>x.getClientRects().length).map(x=>({tag:x.tagName,id:x.id,cls:typeof x.className==='string'?x.className:'',left:Math.round(x.getBoundingClientRect().left*10)/10,right:Math.round(x.getBoundingClientRect().right*10)/10})).filter(x=>x.left<0||x.right>innerWidth).slice(0,30) : []
                                    })"""))
                                    row['errors']=errors[before:]
                                    row['status']='PASS' if row['overflow']==0 and not row['errors'] and row['actualTheme']==theme_id else 'FAIL'
                                    name=f'{engine}-{width}-{theme_id}-{screen}.png'
                                    page.screenshot(path=str(OUT/name),animations='disabled')
                                    row['screenshot']=name
                                except Exception as exc:
                                    row.update(status='FAIL',error=str(exc))
                                rows.append(row)
                                print(json.dumps(row,ensure_ascii=False),flush=True)
                        ctx.close()
                finally: browser.close()
    finally:
        server.terminate()
        try: server.wait(timeout=10)
        except subprocess.TimeoutExpired: server.kill()
        (OUT/'visual-results.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf8')
assert len(rows)==80 and all(r['status']=='PASS' for r in rows), 'Reference view gate failed'
print('PASS 80 actual demo reference views; no baseline comparison or browser zoom certification.')
