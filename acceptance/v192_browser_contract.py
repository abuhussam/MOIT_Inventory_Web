"""Real browser DOM contracts with synthetic inputs, not SQL acceptance."""
from pathlib import Path
import json
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
def source(name):
    return (ROOT / 'static/js' / name).read_text(encoding='utf-8')
def excerpt(text, start, end):
    a = text.index(start)
    b = text.index(end, a+len(start))
    return text[a:b]

results = []
with sync_playwright() as p:
    for name in ('chromium', 'firefox'):
        browser = getattr(p, name).launch()
        page = browser.new_page()
        page.route('https://moit.invalid/**', lambda route: route.fulfill(status=200, content_type='text/html', body='<html><body></body></html>'))
        page.goto('https://moit.invalid/')
        page.set_content('<button id="faRunDeprBtn">Run</button><input id="faPeriodYm" value="2026-12">')
        page.add_script_tag(content=excerpt(source('app.js'), '  window.openGlassConfirmModal = function', '  window.validateDateRangeUI'))
        handler = excerpt(source('assets.js'), "    const deprButton = document.getElementById('faRunDeprBtn');", '    await loadData();\n  }')
        page.add_script_tag(content="window.calls=0;window.showToast=()=>{};const apiFetch=async()=>{window.calls++;return {posted_count:0,total_depreciation_base:0,skipped_already_run:0}};const loadData=async()=>{};const fmtNum=String;const defYm='2026-12';"+handler)
        page.locator('#faRunDeprBtn').click()
        assert page.locator('#gcNo').is_visible()
        assert page.evaluate('window.calls') == 0
        page.locator('#gcNo').click()
        assert page.evaluate('window.calls') == 0
        page.locator('#faRunDeprBtn').click()
        page.locator('#gcYes').click()
        assert page.evaluate('window.calls') == 1
        page.evaluate('delete window.openGlassConfirmModal')
        page.locator('#faRunDeprBtn').click()
        assert page.evaluate('window.calls') == 1
        results.append({'browser':name,'case':'UX-0020 actual confirm/cancel/missing','status':'PASS'})
        page.reload()
        page.set_content('<div class="main-area"><div class="content"><div id="dashboardView"></div><div id="masterView"></div></div></div><div class="modal-backdrop open" style="position:relative;z-index:10"><form id="a"><input id="aInput" required value="a"><button type="submit">A</button></form></div><div class="modal-backdrop open" style="position:relative;z-index:20"><form id="b"><input id="bInput" required value="b"><button type="submit">B</button></form></div>')
        page.add_script_tag(content="window.saved=[];document.querySelectorAll('form').forEach(f=>f.onsubmit=e=>{e.preventDefault();window.saved.push(f.id)});"+source('workspace-pro.js')+"\ndocument.dispatchEvent(new Event('DOMContentLoaded'));")
        page.locator('#aInput').focus()
        page.keyboard.press('Control+s')
        assert page.evaluate('window.saved') == []
        page.locator('#bInput').focus()
        page.keyboard.press('Control+s')
        assert page.evaluate('window.saved') == ['b']
        page.locator('#bInput').fill('')
        page.keyboard.press('Control+s')
        assert page.evaluate('window.saved') == ['b']
        page.evaluate("document.body.insertAdjacentHTML('beforeend','<div class=\"modal-backdrop open\" style=\"position:relative;z-index:30\"><button>Confirm</button></div>')")
        page.locator('#bInput').fill('b')
        page.keyboard.press('Control+s')
        assert page.evaluate('window.saved') == ['b']
        results.append({'browser':name,'case':'UX-0008 actual top dialog/invalid/confirmation','status':'PASS'})
        browser.close()
print(json.dumps(results, ensure_ascii=False, indent=2))
