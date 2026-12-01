"""Navigation/layout gate for an isolated local Demo server, not a CRUD certification."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
BASE = 'http://127.0.0.1:8090'
OUT = Path(os.environ.get('MOIT_BROWSER_EVIDENCE', 'browser-evidence'))
OUT.mkdir(parents=True, exist_ok=True)
rows = []
with (OUT/'server.log').open('w', encoding='utf-8') as log:
    server = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8090'], cwd=ROOT, env={**os.environ, 'MOIT_INV_MODE':'demo'}, stdout=log, stderr=subprocess.STDOUT)
    try:
        for _ in range(60):
            if server.poll() is not None:
                raise RuntimeError('Demo server exited')
            try:
                with urlopen(BASE+'/api/health', timeout=1) as r:
                    assert json.load(r)['database']['mode'] == 'demo'
                break
            except OSError:
                time.sleep(1)
        else:
            raise RuntimeError('Demo not ready')
        with sync_playwright() as p:
            for engine in ('chromium', 'firefox'):
                browser = getattr(p, engine).launch()
                try:
                    for width, height in ((1440,900),(390,844)):
                        ctx = browser.new_context(viewport={'width':width,'height':height})
                        page = ctx.new_page()
                        errors, api_errors = [], []
                        page.on('pageerror', lambda e: errors.append(str(e)))
                        page.on('response', lambda r: api_errors.append({'status':r.status,'path':r.url.split('?')[0]}) if '/api/' in r.url and r.status >= 400 else None)
                        page.goto(BASE+'/login')
                        page.locator('#username').fill('admin')
                        page.locator('#password').fill('Admin@2026')
                        page.locator('#submitBtn').click()
                        page.wait_for_function('typeof window.moitNavigateToScreen === "function"')
                        catalog = page.evaluate("async()=> (await (await fetch('/api/system/screens')).json()).screens")
                        screens = list(dict.fromkeys(s['screen_name'] for s in catalog if s['nav_visible']))
                        page.locator('#themeToggle').click()
                        themes = page.locator('[data-theme-id]').evaluate_all('(els)=>els.map(e=>e.dataset.themeId)')
                        page.locator('#themeToggle').click()
                        if len(set(themes)) != 5:
                            raise RuntimeError('Theme catalog mismatch')
                        for theme in themes:
                            page.locator('#themeToggle').click()
                            page.locator('[data-theme-id="'+theme+'"]').click()
                            for screen in screens:
                                row = dict(engine=engine,width=width,height=height,theme=theme,screen=screen)
                                e, a = len(errors), len(api_errors)
                                try:
                                    if width < 600 and not page.locator('#navQuickFilter').is_visible():
                                        page.locator('#mobileMenuBtn').click()
                                    page.locator('#navQuickFilter').fill(screen)
                                    page.locator('.sidebar .nav-item[data-screen="'+screen+'"]').click(timeout=5000)
                                    page.wait_for_load_state('networkidle', timeout=10000)
                                    row.update(page.evaluate("""()=>({title:document.querySelector('#viewTitle').innerText,overflow:Math.max(0,document.documentElement.scrollWidth-innerWidth),themeActual:document.documentElement.dataset.theme,placeholder:!!document.querySelector('#moduleStageView').getClientRects().length,controls:[...document.querySelectorAll('main button,main input,main select')].filter(e=>e.getClientRects().length).map(e=>({id:e.id,text:e.innerText||e.getAttribute('aria-label')||'',disabled:e.disabled}))})"""))
                                    row.update(errors=errors[e:],api_errors=api_errors[a:])
                                    row['status'] = 'FAIL' if row['overflow'] or row['placeholder'] or row['errors'] or row['api_errors'] or row['themeActual'] != theme else 'PASS'
                                except Exception as exc:
                                    row.update(status='FAIL',error=str(exc))
                                rows.append(row)
                                if row['status']=='FAIL':
                                    page.screenshot(path=str(OUT/f'{engine}-{width}-{theme}-{screen}.png'),full_page=True)
                        ctx.close()
                finally:
                    browser.close()
    finally:
        server.terminate()
        try: server.wait(timeout=10)
        except subprocess.TimeoutExpired: server.kill()
        (OUT/'navigation.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
if not rows or any(r['status']!='PASS' for r in rows):
    raise SystemExit(1)
print('Navigation/layout checks:',len(rows),'PASS; CRUD and internal controls require separate scenarios.')
