"""Navigation/layout gate for an isolated local Demo server, not a CRUD certification."""
import csv
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[2]
BASE = 'http://127.0.0.1:8090'
OUT = Path(os.environ.get('MOIT_BROWSER_EVIDENCE', 'browser-evidence'))
OUT.mkdir(parents=True, exist_ok=True)
rows = []
source_sha = os.environ.get('GITHUB_SHA') or subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
shots = OUT/'all-screens'
shots.mkdir(exist_ok=True)
expected_cases = 0
setup_checks = []
failed_screenshots = 0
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
                        toggle = page.locator('#themeToggle')
                        pop = page.locator('#themeStudioPop')
                        toggle.click()
                        expect(pop).to_be_visible()
                        themes = pop.locator('[data-theme-id]').evaluate_all('(els)=>els.map(e=>e.dataset.themeId)')
                        if len(themes) != 5 or len(set(themes)) != 5:
                            raise RuntimeError('Theme catalog mismatch')
                        # Regression: a real second click must work, with no force-click.
                        toggle.click(timeout=5000)
                        expect(pop).to_be_hidden()
                        toggle.click()
                        page.keyboard.press('Escape')
                        expect(pop).to_be_hidden()
                        expect(toggle).to_be_focused()
                        setup_checks.append(dict(engine=engine,width=width,height=height,theme_toggle='PASS'))
                        expected_cases += len(screens) * len(themes)
                        for theme in themes:
                            toggle.click()
                            pop.locator('[data-theme-id="'+theme+'"]').click()
                            expect(pop).to_be_hidden()
                            expect(page.locator('html')).to_have_attribute('data-theme', theme)
                            for screen in screens:
                                row = dict(engine=engine,width=width,height=height,theme=theme,screen=screen)
                                e, a = len(errors), len(api_errors)
                                try:
                                    if width < 600 and not page.locator('#sidebar.open').count():
                                        page.locator('#mobileMenuBtn').click()
                                    page.locator('#navQuickFilter').fill(screen)
                                    button = page.locator('.sidebar .nav-item[data-screen="'+screen+'"]')
                                    expected_title = button.locator('.nav-item-txt').inner_text(timeout=5000)
                                    button.click(timeout=5000)
                                    expect(button).to_have_class(re.compile(r'\bactive\b'))
                                    expect(page.locator('#viewTitle')).to_have_text(expected_title)
                                    page.wait_for_load_state('networkidle', timeout=10000)
                                    # Network idle alone did not prove the renderer had finished:
                                    # prior evidence had 12/20 ExecutiveKPIs cases with no controls.
                                    if screen!='Dashboard':
                                        expect(page.locator('#masterView')).to_be_visible()
                                        expect(page.locator('#masterView')).not_to_have_attribute('aria-busy','true',timeout=15000)
                                        expect(page.locator('#masterView')).not_to_be_empty(timeout=15000)
                                    if screen=='ExecutiveKPIs':
                                        expect(page.locator('#kpiRunBtn')).to_be_visible(timeout=15000)
                                        expect(page.locator('#kpiRefreshStatus')).to_contain_text('آخر جلب ناجح',timeout=15000)
                                    row.update(page.evaluate("""()=>({title:document.querySelector('#viewTitle').innerText,overflow:Math.max(0,document.documentElement.scrollWidth-innerWidth),themeActual:document.documentElement.dataset.theme,placeholder:!!document.querySelector('#moduleStageView').getClientRects().length,controls:[...document.querySelectorAll('main button,main input,main select,main textarea,main a[href],main [role=button],main [role=tab]')].filter(e=>e.getClientRects().length&&getComputedStyle(e).visibility==='visible'&&!e.closest('[inert],[aria-hidden=true]')).map(e=>({id:e.id,name:e.getAttribute('name')||'',tag:e.tagName,role:e.getAttribute('role')||'',text:(e.getAttribute('aria-label')||Array.from(e.labels||[]).map(l=>l.innerText).join(' ')||e.innerText||e.getAttribute('title')||e.getAttribute('placeholder')||'').trim().slice(0,180),disabled:!!e.disabled||e.getAttribute('aria-disabled')==='true',tabIndex:e.tabIndex}))})"""))
                                    row.update(errors=errors[e:],api_errors=api_errors[a:])
                                    row['status'] = 'FAIL' if row['overflow'] or row['placeholder'] or row['errors'] or row['api_errors'] or row['themeActual'] != theme else 'PASS'
                                    if row['status']=='PASS' and theme in ('light',next(t for t in themes if t!='light')):
                                        path = shots/f'{engine}-{width}-{theme}-{screen}.png'
                                        page.screenshot(path=str(path),animations='disabled')
                                        row['screenshot'] = str(path.relative_to(OUT))
                                        row['screenshot_sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
                                except Exception as exc:
                                    row.update(status='FAIL',error=str(exc))
                                rows.append(row)
                                if row['status']=='FAIL' and failed_screenshots < 20:
                                    page.screenshot(path=str(OUT/f'{engine}-{width}-{theme}-{screen}.png'),full_page=True)
                                    failed_screenshots += 1
                        ctx.close()
                finally:
                    browser.close()
    finally:
        server.terminate()
        try: server.wait(timeout=10)
        except subprocess.TimeoutExpired: server.kill()
        (OUT/'navigation.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
        with (OUT/'ALL_SCREENS_CONTROL_MATRIX.csv').open('w',encoding='utf-8-sig',newline='') as stream:
            columns=['source_sha','engine','width','height','theme','screen','id','name','tag','role','text','disabled','tabIndex','verification']
            writer=csv.DictWriter(stream,fieldnames=columns)
            writer.writeheader()
            for row in rows:
                for control in row.get('controls',[]):
                    writer.writerow({**{k:row[k] for k in ('engine','width','height','theme','screen')},**control,'source_sha':source_sha,'verification':'VISIBLE_UNEXERCISED'})
        (OUT/'summary.json').write_text(json.dumps({'source_sha':source_sha,'successful_screenshots':sum(bool(r.get('screenshot')) for r in rows),'setup_checks':setup_checks,'expected':expected_cases,'executed':len(rows),'pass':sum(r['status']=='PASS' for r in rows),'fail':sum(r['status']=='FAIL' for r in rows)},ensure_ascii=False,indent=2),encoding='utf-8')
if len(setup_checks)!=4 or not rows or len(rows)!=expected_cases or any(r['status']!='PASS' for r in rows):
    raise SystemExit(1)
print('Navigation/layout checks:',len(rows),'PASS; CRUD and internal controls require separate scenarios.')
