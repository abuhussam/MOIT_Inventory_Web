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
        # Real DOM, actual shared error component and POS handlers, synthetic data only.
        page.reload()
        page.set_content('<main id="masterView"></main><div id="fields"><span id="help">help</span><input id="f1" aria-describedby="help"><input id="f2"></div>')
        page.add_script_tag(content=source('erp-ui-pro.js'))
        page.evaluate("""() => {
          ErpInputPro.setFieldError(document.querySelector('#f1'),'first');
          ErpInputPro.setFieldError(document.querySelector('#f2'),'second');
        }""")
        assert page.locator('#fields .erp-field-err').count() == 2
        assert page.locator('#f1').get_attribute('aria-describedby').startswith('help erp-field-error-')
        other = page.locator('#f2').get_attribute('aria-describedby')
        page.locator('#f1').fill('corrected')
        assert page.locator('#fields .erp-field-err').count() == 1
        assert page.locator('#'+other).inner_text() == 'second'
        assert page.locator('#f1').get_attribute('aria-describedby') == 'help'
        results.append({'browser':name,'case':'UX-0004/0030 actual field error isolation','status':'PASS'})
        # Actual shared modal: accessible title, keyboard focus containment and return.
        page.evaluate("""() => {
          const b=document.createElement('button');b.id='g4Launcher';b.textContent='Launch';document.body.append(b);b.focus();
          window.g4Dialog=GlassModalPro.open({title:'اختبار لوحة المفاتيح',bodyHtml:'<label>المبلغ <input id="g4Amount"></label><button id="g4Last" type="button">آخر</button>'});
        }""")
        page.wait_for_function("document.activeElement.id==='g4Amount'")
        dialog=page.get_by_role('dialog',name='اختبار لوحة المفاتيح')
        assert dialog.count()==1
        page.locator('#g4Last').focus()
        page.keyboard.press('Tab')
        assert page.evaluate("document.activeElement.classList.contains('erp-m-close')")
        page.keyboard.press('Shift+Tab')
        assert page.evaluate("document.activeElement.id")=='g4Last'
        page.locator('#g4Launcher').focus()
        page.keyboard.press('Tab')
        assert dialog.evaluate("el=>el.contains(document.activeElement)")
        page.keyboard.press('Escape')
        page.wait_for_function("document.activeElement.id==='g4Launcher'")
        results.append({'browser':name,'case':'G4 shared dialog accessible name, keyboard containment, Escape and return','status':'PASS'})
        page.add_script_tag(content=excerpt(source('app.js'), '  window.openGlassConfirmModal = function', '  window.validateDateRangeUI'))
        page.add_script_tag(content=source('sales.js'))
        page.evaluate("""async () => {
          sessionStorage.clear();
          window.newPostingId=()=>crypto.randomUUID();
          window.showToast=()=>{};
          window.postCalls=0;
          window.lotPlanCalls=0;
          window.posPostingPayload=null;
          window.scanLookups=[];
          window.scanGate=new Promise(resolve=>{window.scanRelease=resolve;});
          const fixture = async (url,opts={})=>{
            if(url==='/api/sales/pos/lot-plan'&&opts.method==='POST'){
              window.lotPlanCalls++;
              return {required:true,items:[{item_name:'Fixture item',batch_code:'B-EARLY',expiry_date:'2099-01-01',quantity:'100'}],confirmation:'a'.repeat(64),posting:false};
            }
            if(opts.method==='POST') { window.postCalls++;window.posPostingPayload=JSON.parse(opts.body);throw Error('posting prohibited in fixture'); }
            if(url.includes('/customers')) return {items:[{customer_id:1,customer_name:'Fixture customer'}]};
            if(url.includes('/stores')) return {items:[{store_id:1,store_name:'Fixture store',is_leaf:true,is_active:true}]};
            if(url.includes('/units')) return {items:[{unit_id:1,unit_name:'Unit'}]};
            if(url.includes('/prices/resolve')) return {source:'LIST',sale_price_base:12.3456};
            if(url.includes('/pos-item/')) {
              const code=decodeURIComponent(url.split('/').pop());
              window.scanLookups.push(code);
              await window.scanGate;
              if(code!=='001') throw Error('unknown fixture barcode');
              return {item:{item_id:1,item_code:'001',item_name:'Fixture item',unit_id:1}};
            }
            if(url==='/api/sales/pos/workspace') return {enabled:false};
            if(url.startsWith('/api/sales/pos-search?')) return {items:[{item_id:1,item_code:'001',item_name:'Fixture item',unit_id:1}],limit:40,mode:'PREFIX'};
            if(url.includes('/items')) return {items:[{item_id:1,item_code:'001',item_name:'Fixture item',unit_id:1}]};
            throw Error('unexpected fixture URL: '+url);
          };
          await SalesUI.render({screen_name:'QuickPOS',can_add:true,can_print:true},document.querySelector('#masterView'),{apiFetch:fixture,escapeHtml:String,actorId:1});
        }""")
        page.locator('.pos-item-card').first.click()
        qty=page.locator('.pos-c-qty')
        price=page.locator('.pos-c-pr')
        qty.wait_for()
        qty.fill('')
        page.locator('#posPayCash').click()
        assert page.evaluate('window.postCalls') == 0
        assert qty.input_value() == ''
        qty.fill('2.125')
        price.fill('')
        page.locator('#posPayCash').click()
        assert page.evaluate('window.postCalls') == 0
        assert price.input_value() == ''
        price.fill('0')
        price.press('Tab')
        assert price.input_value() == '0'
        assert qty.input_value() == '2.125'
        # A delayed answer to the sidebar discard prompt must never replace the basket.
        page.add_script_tag(content=source('fx-polish-p2.js'))
        page.evaluate("""() => {
          const nav = document.createElement('div');
          nav.className = 'sidebar';
          nav.innerHTML = '<button class="nav-item" data-screen="Items">Items</button>';
          nav.onclick = () => window.openGlassConfirmModal('Discard?', 'Yes');
          document.body.append(nav);
          nav.firstElementChild.click();
          nav.remove();
        }""")
        page.locator('#gcNo').wait_for()
        page.wait_for_timeout(350)
        assert page.locator('.fx-skeleton-wrap').count() == 0
        page.locator('#gcNo').click()
        assert qty.input_value() == '2.125' and page.evaluate('window.postCalls') == 0
        page.locator('#posClear').click()
        page.locator('#gcNo').click()
        assert qty.input_value() == '2.125'
        page.locator('#posClear').click()
        page.locator('#gcYes').click()
        assert page.locator('.pos-c-qty').count() == 0
        assert page.evaluate('window.postCalls') == 0
        results.append({'browser':name,'case':'UX-0019/0022 actual POS invalid values and confirmed clear','status':'PASS'})
        # Use the actual input/Enter listener while the first API lookup is held.
        # 100 rapid valid scans plus an unknown code must not overwrite input or
        # allow posting before the queue settles. Synthetic keyboard events.
        page.evaluate("""() => {
          const search=document.querySelector('#posSearch');
          search.focus();
          for(let i=0;i<101;i++){
            search.value=i===50?'missing':'001';
            search.dispatchEvent(new Event('input',{bubbles:true}));
            search.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));
            if(search.value!=='') throw Error('scan input not cleared synchronously');
          }
        }""")
        assert page.locator('#posPayCash').is_disabled()
        assert page.locator('#posClear').is_disabled()
        assert page.evaluate('window.scanLookups') == ['001']
        assert page.evaluate('window.postCalls') == 0
        page.evaluate('window.scanRelease()')
        page.wait_for_function("""() => document.querySelector('#posScanStatus').textContent.includes('معلقة: 0') &&
          document.querySelector('.pos-c-qty')?.value==='100'""")
        assert page.evaluate('window.scanLookups') == ['001']*50+['missing']+['001']*50
        assert 'مضافة: 100' in page.locator('#posScanStatus').inner_text()
        assert 'مرفوضة: 1' in page.locator('#posScanStatus').inner_text()
        assert page.locator('#posPayCash').is_enabled()
        assert page.evaluate('window.postCalls') == 0
        results.append({'browser':name,'case':'v20 POS FIFO 100 valid scans + one rejection, actual DOM with synthetic API','status':'PASS'})
        # The physical FEFO confirmation must await a real affirmative click.
        page.locator('#posPayCash').click()
        page.locator('#gcNo').wait_for()
        assert 'B-EARLY' in page.locator('#glassConfirmBackdrop').inner_text()
        assert page.evaluate('window.postCalls')==0
        page.locator('#gcNo').click()
        page.wait_for_function("!document.querySelector('#posPayCash').disabled")
        assert page.evaluate('window.postCalls')==0
        page.locator('#posPayCash').click()
        page.locator('#gcYes').wait_for()
        assert page.evaluate('window.postCalls')==0
        page.locator('#gcYes').click()
        page.wait_for_function('window.postCalls===1')
        assert page.evaluate('window.posPostingPayload.lot_confirmation')=='a'*64
        results.append({'browser':name,'case':'G3 POS FEFO operator cancel/confirm gates actual posting call','status':'PASS'})

        # Actual shared paste preview UI, deliberately no backend writes.
        page.reload()
        page.set_content('<main id="masterView"></main>')
        page.add_script_tag(content=source('erp-ui-pro.js'))
        page.evaluate("""() => {
          window.applied=[];
          const root=GlassModalPro.open({title:'Invoice fixture',bodyHtml:'<button type="button" id="pasteBtn">Paste</button>'}).bd;
          ErpInputPro.attachInvoicePaste({button:root.querySelector('#pasteBtn'),root,
            items:[{item_id:1,item_code:'001',item_name:'Fixture',base_unit_id:7}],
            units:[{unit_id:7,unit_name:'Unit'}],unitOf:x=>x.base_unit_id,
            addRows:rows=>window.applied=rows.map(r=>[r.item.item_code,r.qty,r.price])});
        }""")
        page.locator('#pasteBtn').click()
        page.locator('[data-paste-source]').fill('001\t1\t')
        page.locator('[data-paste-check]').click()
        assert page.locator('[data-paste-apply]').is_disabled()
        page.locator('[data-paste-source]').fill('\n'.join(['001\t1.125\t12.3456']*100))
        page.locator('[data-paste-check]').click()
        assert page.locator('[data-paste-preview] tr').count()==100
        assert page.evaluate('window.applied.length')==0
        page.locator('[data-paste-apply]').click()
        assert page.evaluate('window.applied.length')==100
        assert page.evaluate('window.applied[99]')==['001',1.125,12.3456]
        results.append({'browser':name,'case':'actual paste preview and 100-row draft callback','status':'PASS'})
        # Real returns screen, simulated lost response after a committed write.
        page.reload()
        page.set_content('<main id="masterView"></main>')
        page.add_script_tag(content=excerpt(source('app.js'), '  window.openGlassConfirmModal = function', '  window.validateDateRangeUI'))
        page.add_script_tag(content=source('returns.js'))
        page.evaluate("""async () => {
          sessionStorage.clear();
          window.newPostingId=()=>crypto.randomUUID();
          window.showToast=()=>{};
          window.returnWrites=[];
          window.fixture=async(url,opts={})=>{
            if(opts.method==='POST') { window.returnWrites.push(JSON.parse(opts.body)); throw Error('response lost'); }
            if(url.includes('/request-status/')) return {state:'COMMITTED',item:{return_id:17,status:'POSTED'}};
            if(url.includes('/eligible/')) return {lines:[{original_line_id:8,item_name:'Fixture',original_quantity:2,already_returned_quantity:0,remaining_quantity:2}]};
            if(url.includes('/invoices?')) return {items:[{invoice_id:4,invoice_no:'F-4',net_total_base:3}]};
            return {items:[]};
          };
          window.renderReturns=async()=>PartialReturnsUI.render({screen_name:'PartialReturns'},document.querySelector('#masterView'),{apiFetch:fixture,escapeHtml:String,actorId:1});
          await window.renderReturns();
        }""")
        page.locator('#retLoadLinesBtn').click()
        page.locator('.ret-qty-input').fill('0.125')
        page.locator('#retSubmitBtn').click()
        page.locator('#gcNo').wait_for()
        assert page.evaluate('returnWrites.length')==0
        page.locator('#gcNo').click()
        page.wait_for_function("!document.querySelector('#retSubmitBtn').disabled")
        assert page.evaluate('returnWrites.length')==0
        page.locator('#retSubmitBtn').click()
        page.locator('#gcYes').wait_for()
        assert page.evaluate('returnWrites.length')==0
        page.locator('#gcYes').click()
        page.locator('#retCheckPending').wait_for()
        assert page.evaluate('returnWrites.length')==1
        assert page.evaluate('returnWrites[0].lines[0].quantity')=='0.125'
        page.evaluate('renderReturns()')
        assert page.evaluate('returnWrites.length')==1
        page.locator('#retCheckPending').click()
        page.wait_for_function("!sessionStorage.getItem('moit.returns.pending.v193.1')")
        assert page.evaluate('returnWrites.length')==1
        results.append({'browser':name,'case':'actual return lost response, same-tab recovery without replay','status':'PASS'})
        # E2: shipping executive KPI renderer; synthetic API, real Chromium/Firefox DOM.
        # No actual database, financial export or production request in this fixture.
        page.reload()
        page.set_viewport_size({"width":1366,"height":900})
        page.set_content('<main id="masterView" dir="rtl"></main>')
        page.add_style_tag(path=str(ROOT/'static/css/theme.css'))
        page.add_script_tag(content=source('executive-kpi.js'))
        page.add_script_tag(content=excerpt(source('app.js'), '  window.openGlassPromptModal = function', '  window.validateDateRangeUI'))
        page.evaluate("""async () => {
          window.showToast=()=>{};
          window.kpiFail=false;
          window.kpiActive=true;
          window.kpiCaptures=[];
          window.exportUrls=[];
          window.downloads=[];
          window.fetch=async url=>{
            window.exportUrls.push(String(url));
            return {ok:true,blob:async()=>new Blob(['fixture'],{type:'application/octet-stream'})};
          };
          HTMLAnchorElement.prototype.click=function(){window.downloads.push(this.download);};
          const escapeHtml=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
          const fixture=async(url,opts={})=>{
            if(url==='/api/accounting/branches')return {items:[{branch_id:1,branch_name:'فرع تجريبي'}]};
            if(url.startsWith('/api/kpi/executive?')){
              if(window.kpiFail)throw Error('fixture connection failed');
              const q=new URLSearchParams(url.split('?')[1]), year=Number(q.get('year')), branch=q.get('branch_id');
              return {year,scope:{date_from:year+'-01-01',date_to:year+'-12-31',branch_id:branch,position_as_of:'2026-12-12'},
                kpis:{total_revenue:1234.5,gross_profit:-123.4567,net_income:-140,gross_margin_pct:-10,net_margin_pct:-11,total_cogs:1357.9567,
                      total_liquidity_base:500,total_cash_base:200,total_bank_base:300,inventory_valuation_base:700,total_ar_base:80,total_ap_base:90,sales_invoices_count:2},
                risk_radar:{trial_balance_balanced:true,overdue_ar_over_30d:0,overdue_ap_over_30d:0,due_soon_cheques:0},
                monthly_trend:[{month:1,sales_base:1234.5,gross_profit_base:-123.4567,purchases_base:null},
                               {month:2,sales_base:0,gross_profit_base:0,purchases_base:120},
                               {month:3,sales_base:'5000.0001',gross_profit_base:0,purchases_base:0}],
                top_customers:[],top_products:[],branch_profitability:[]};
            }
            if(url==='/api/kpi/inventory-insight/stores')return {items:[{store_id:1,store_name:'مخزن مختبر'}],can_capture_valuation:true};
            if(url==='/api/kpi/inventory-insight/valuation/capture'){
              window.kpiCaptures.push(JSON.parse(opts.body));
              if(window.kpiCaptures.length===1)throw Error('fixture lost response');
              return {snapshot_id:7};
            }
            if(url.startsWith('/api/kpi/inventory-insight/valuation/history?'))return {items:[{business_date:'2026-12-12',captured_at_utc:'2026-12-12T00:00:00Z',store_value:null,company_value:'0.0000',evidence_ref:'fixture'}]};
            throw Error('Unexpected synthetic KPI URL');
          };
          await ExecutiveKPIUI.render({screen_name:'ExecutiveKPIs',can_print:true},document.querySelector('#masterView'),
             {apiFetch:fixture,escapeHtml,isActive:()=>window.kpiActive});
        }""")
        scope=page.locator('#kpiScope')
        assert 'جميع الفروع' in scope.inner_text()
        axis=float(page.locator('[data-zero-axis]').get_attribute('y1'))
        negative=page.locator('[data-month="1"][data-series="gross_profit_base"]')
        assert negative.get_attribute('data-value-state')=='negative'
        assert float(negative.get_attribute('y'))>=axis-.01
        assert float(negative.get_attribute('height'))>0
        assert page.locator('[data-month="1"][data-series="purchases_base"]').get_attribute('data-value-state')=='missing'
        assert page.locator('[data-month="2"][data-series="sales_base"]').get_attribute('data-value-state')=='zero'
        assert page.locator('[data-month="4"][data-series="sales_base"]').get_attribute('data-value-state')=='missing'
        assert page.evaluate("Array.from(document.querySelectorAll('.sovereign-kpi-chart rect')).every(x=>Number(x.getAttribute('height'))>=0)")
        page.locator('.sovereign-kpi-data summary').click()
        assert 'غير متاح' in page.locator('.sovereign-kpi-data tbody').inner_text()
        assert '-123.4567' in page.locator('.sovereign-kpi-data tbody').inner_text()
        page.locator('.sovereign-kpi-data summary').click()
        # Actual chart and responsive screen screenshots, not visual certification.
        evidence=ROOT/'browser-evidence'/'sovereign'
        evidence.mkdir(parents=True,exist_ok=True)
        for theme,width in (('dark',1366),('light',1366),('light',360)):
            page.set_viewport_size({"width":width,"height":900})
            page.evaluate("(t)=>{document.documentElement.dataset.theme=t;document.body.dataset.theme=t;}",theme)
            page.screenshot(path=str(evidence/f'{name}-executive-{theme}-{width}.png'),full_page=True,animations="disabled")
        results.append({'browser':name,'case':'E-A17/E-A22 signed, observed zero and missing chart/table; scoped KPI groups','status':'PASS','screenshots':3})
        page.set_viewport_size({"width":1366,"height":900})
        old_scope=scope.inner_text()
        old_year=int(page.locator('#kpiYearInp').input_value())
        changed_year=old_year-1 if old_year>2020 else old_year+1
        page.locator('#kpiYearInp').fill(str(changed_year))
        page.locator('#kpiBrSel').select_option('1')
        page.evaluate('window.kpiFail=true')
        page.locator('#kpiRunBtn').click()
        page.wait_for_function("document.querySelector('#kpiRefreshStatus').textContent.includes('تعذّر')")
        assert scope.inner_text()==old_scope
        assert '1,234.50' in page.locator('.sovereign-kpi-cards').first.inner_text()
        page.locator('#kpiExpBtn').click()
        page.wait_for_function('window.downloads.length===1')
        assert f'year={old_year}' in page.evaluate('window.exportUrls[0]')
        assert 'branch_id=' not in page.evaluate('window.exportUrls[0]')
        page.evaluate('window.kpiFail=false')
        page.locator('#kpiRunBtn').click()
        page.wait_for_function(f"document.querySelector('#kpiScope').textContent.includes('{changed_year}-01-01')")
        assert 'الفرع المحدد' in scope.inner_text()
        results.append({'browser':name,'case':'E-A24/E-A27 failed refresh preserves last confirmed data/export scope; successful retry','status':'PASS'})
        # G3 SQL040 UI: no POST before real dialog confirmation; replay uses
        # identical UUID and payload after ambiguous response. Synthetic API.
        page.locator('#kpiInsightOpen').click()
        page.locator('#kpiValuationCapture').wait_for()
        page.locator('#kpiInsightForm select[name="store_id"]').select_option('1')
        page.locator('#kpiValuationCapture').click()
        page.locator('#gpCancel').wait_for()
        assert page.evaluate('window.kpiCaptures.length')==0
        page.locator('#gpCancel').click()
        page.wait_for_function("!document.querySelector('#kpiValuationCapture').disabled")
        assert page.evaluate('window.kpiCaptures.length')==0
        page.locator('#kpiValuationCapture').click()
        page.locator('#gpInput').fill('fixture evidence')
        page.locator('#gpForm button[type="submit"]').click()
        page.wait_for_function("window.kpiCaptures.length===1 && !document.querySelector('#kpiValuationCapture').disabled")
        assert 'استعادة نفس الطلب' in page.locator('#kpiReorderResult').inner_text()
        page.locator('#kpiValuationCapture').click()
        page.wait_for_function("window.kpiCaptures.length===2 && document.querySelector('#kpiReorderResult').textContent.includes('سجل تقييم المخزن')")
        assert page.evaluate('JSON.stringify(window.kpiCaptures[0])===JSON.stringify(window.kpiCaptures[1])')
        assert 'غير متاح' in page.locator('#kpiReorderResult').inner_text()
        assert '0.0000' in page.locator('#kpiReorderResult').inner_text()
        results.append({'browser':name,'case':'G3/E-A47/E-A67 actual valuation confirmation, unknown-response replay and missing-vs-zero history','status':'PASS'})
        # G4/E3 legacy modal is the actual app.js implementation.
        page.reload()
        page.set_content('<button id="launcher">Launch</button>')
        page.add_script_tag(content=excerpt(source('app.js'), '  window.openGlassPromptModal = function', '  window.validateDateRangeUI'))
        page.locator('#launcher').focus()
        page.evaluate("""() => {
          window.modalResults=[];
          openGlassConfirmModal('تأكيد مختبري').then(x=>modalResults.push(['first',x]));
          openGlassConfirmModal('طلب متداخل').then(x=>modalResults.push(['second',x]));
        }""")
        page.wait_for_function("modalResults.length===1")
        assert page.evaluate("modalResults") == [['second', False]]
        assert page.get_by_role('dialog',name='تأكيد الإجراء').count()==1
        assert page.locator('#gcNo').evaluate("e=>document.activeElement===e")
        page.locator('#gcYes').focus()
        page.keyboard.press('Tab')
        assert page.locator('#gcClose').evaluate("e=>document.activeElement===e")
        page.keyboard.press('Shift+Tab')
        assert page.locator('#gcYes').evaluate("e=>document.activeElement===e")
        page.keyboard.press('Escape')
        page.wait_for_function("modalResults.length===2")
        assert page.evaluate("modalResults[1]") == ['first',False]
        assert page.locator('#launcher').evaluate("e=>document.activeElement===e")
        page.evaluate("openGlassPromptModal({title:'مرجع',label:'مرجع الدليل'}).then(x=>modalResults.push(['prompt',x]));void 0")
        assert page.get_by_role('dialog',name='مرجع').count()==1
        assert page.locator('#gpInput').evaluate("e=>document.activeElement===e")
        page.keyboard.press('Escape')
        page.wait_for_function("modalResults.length===3")
        assert page.evaluate("modalResults[2]") == ['prompt',None]
        assert page.locator('#launcher').evaluate("e=>document.activeElement===e")
        results.append({'browser':name,'case':'G4/E-A10/E-A14 legacy dialog overlap, keyboard trap, safe cancel and focus return','status':'PASS'})

        # Actual FinancialStatements renderer: synthetic source, controlled races.
        page.reload()
        page.set_content('<main id="masterView" class="enterprise-workspace" dir="rtl"></main>')
        page.add_style_tag(path=str(ROOT/'static/css/theme.css'))
        page.add_script_tag(content=source('fin-reports.js'))
        page.evaluate("""async () => {
          window.calls=[];window.pending=[];window.printed=[];window.failNext=false;
          window.showToast=()=>{};
          window.ErpPrintPro={printFinancialReport:opts=>window.printed.push(opts)};
          const income={total_revenue:55,total_cogs:22,gross_profit:33,net_income:30,
            revenues:[{account_code:'401',account_name:'Revenue',amount_base:55}],
            cogs:[{account_code:'501',account_name:'Cost',amount_base:22}],expenses:[]};
          const balance={is_balanced:true,total_assets:55,total_liabilities:25,total_equity:30,total_liabilities_and_equity:55,
            assets:[{account_code:'101',account_name:'Cash',amount_base:55}],
            liabilities:[{account_code:'201',account_name:'Debt',amount_base:25}],
            equity:[{account_code:'301',account_name:'Capital',amount_base:30}]};
          const fixture=async url=>{
            calls.push(url);
            if(url==='/api/accounting/branches')return {items:[{branch_id:7,branch_name:'فرع مختبر'}]};
            if(url==='/api/accounting/cost-centers')return {items:[]};
            if(window.failNext){window.failNext=false;throw Error('fixture failure');}
            if(url.includes('/income-statement?'))return income;
            if(url.includes('/balance-sheet?'))return new Promise(resolve=>pending.push(()=>resolve(balance)));
            if(url.includes('/trial-balance?'))return new Promise(resolve=>pending.push(()=>resolve({is_balanced:true,rows:[],totals:{opening_debit:0,opening_credit:0,period_debit:0,period_credit:0,closing_debit:0,closing_credit:0}})));
            if(url.includes('/aging?'))return {rows:[],totals:{current:0,d1_30:0,d31_60:null,d61_90:2,d90_plus:0,total:2}};
            throw Error('unexpected fixture URL');
          };
          window.fixtureCtx={apiFetch:fixture,escapeHtml:String,isActive:()=>true};
          await FinReportsUI.render({screen_name:'FinancialStatements',can_print:true},document.querySelector('#masterView'),
            {...fixtureCtx,financialReport:{tab:'income_statement',dateFrom:'2026-01-01',dateTo:'2026-12-31',branchId:'7'}});
        }""")
        assert page.locator('#fsTabIs').get_attribute('aria-pressed')=='true'
        assert page.locator('#fsBr').input_value()=='7'
        assert page.locator('#fsTo').input_value()=='2026-12-31'
        assert 'branch_id=7' in page.evaluate('calls.at(-1)')
        page.locator('#fsTabTb').click()
        page.locator('#fsTabBs').click()
        page.wait_for_function('pending.length===2')
        assert page.locator('#fsPrintBtn').is_disabled()
        page.evaluate('pending[1]()')
        page.wait_for_function("document.querySelector('#fsTabBs').getAttribute('aria-pressed')==='true'")
        page.evaluate('pending[0]()')
        assert page.locator('#fsTabBs').get_attribute('aria-pressed')=='true'
        page.locator('#fsPrintBtn').click()
        assert page.evaluate("printed.length")==1
        printed=page.evaluate("printed[0]")
        assert {'101','201','301'}.issubset({r[1] for r in printed['rows']})
        assert all(len(r)==4 for r in printed['rows'])
        assert 'فرع مختبر' in printed['docDate']
        page.evaluate('window.failNext=true')
        page.locator('#fsRunBtn').click()
        page.wait_for_function("document.querySelector('[data-fin-status]').textContent.includes('لا توجد نتيجة مؤكدة')")
        assert page.locator('#fsPrintBtn').count()==0
        assert page.locator('#fsExpBtn').count()==0
        page.evaluate("""async()=>{await FinReportsUI.render({screen_name:'AgingReports',can_print:true},document.querySelector('#masterView'),{...fixtureCtx,financialReport:{partyType:'SUPPLIERS',asOf:'2026-12-12'}})}""")
        assert page.locator('#agTabSup').get_attribute('aria-pressed')=='true'
        assert page.locator('#agAsOf').input_value()=='2026-12-12'
        assert 'party_type=SUPPLIERS' in page.evaluate('calls.at(-1)')
        assert 'غير متوفر' in page.locator('.kpi-grid').inner_text()
        results.append({'browser':name,'case':'E2/E3 drill-down filters, superseded response, complete balance print, failure hides export, missing aging','status':'PASS'})
        # Exercise the actual shared workspace, including busy modal isolation.
        page.reload()
        page.set_content('<div class="main-area"><div class="content"><main id="masterView"><button id="newTxBtn">New</button></main></div></div>')
        page.add_script_tag(content=source('workspace-pro.js'))
        page.evaluate("""() => {
          window.intents=[];window.navigation=[];
          window.moitNavigateToScreen=(screen,opts)=>{navigation.push([screen,opts]);return true;};
          window.WorkspacePro.configureSession('test-actor',[{screen_name:'Transactions',title_ar:'حركات',can_add:false}]);
          document.querySelector('#newTxBtn').addEventListener('moit:new-transaction',e=>intents.push(e.detail.type));
        }""")
        assert page.locator('.ws-tab[data-screen="Dashboard"]').count()==0
        assert page.locator('#wsQuickNewTxBtn').is_disabled()
        assert page.evaluate("WorkspacePro.triggerQuickNewTx('OUT')") is False
        page.evaluate("""() => WorkspacePro.configureSession('test-actor',[{screen_name:'Transactions',title_ar:'حركات',can_add:true}])""")
        assert page.evaluate("WorkspacePro.triggerQuickNewTx('OUT')") is True
        assert page.evaluate('intents')==['OUT']
        page.evaluate("""() => {
          const d=document.createElement('div');d.id='testBusy';d.setAttribute('role','dialog');d.setAttribute('aria-modal','true');d.setAttribute('aria-busy','true');d.textContent='Busy';document.body.append(d);
        }""")
        assert page.evaluate("WorkspacePro.triggerQuickNewTx('IN')") is False
        page.evaluate("document.querySelector('#testBusy').remove()")
        page.locator('#wsShortcutsBtn').focus()
        page.locator('#wsShortcutsBtn').click()
        assert page.get_by_role('dialog',name='⌨️ دليل اختصارات لوحة المفاتيح السريعة').count()==1
        assert page.locator('#wsScClose').evaluate('e=>document.activeElement===e')
        page.keyboard.press('Tab')
        assert page.locator('#wsScClose').evaluate('e=>document.activeElement===e')
        page.keyboard.press('Escape')
        assert page.locator('#wsShortcutsBackdrop').count()==0
        assert page.locator('#wsShortcutsBtn').evaluate('e=>document.activeElement===e')
        results.append({'browser':name,'case':'G4/E3 authorized workspace, typed stock movement, busy dialog isolation and keyboard guide','status':'PASS'})
        # The list view is replaced after search. A delayed response must not
        # discard an IME candidate or move a selection to the start of the text.
        probe = browser.new_page()
        probe.set_content('<main><input id="probe"></main>')
        probe.add_script_tag(content=source('pager-pro.js'))
        observed = probe.evaluate("""async () => {
          const root = document.querySelector('main'), field = root.firstChild, calls = [];
          const pause = () => new Promise(resolve => setTimeout(resolve, 60));
          const input = () => field.dispatchEvent(new Event('input'));
          const composition = type => field.dispatchEvent(new Event(type));
          PagerPro.bindSearch(field, PagerPro.debounce(value => calls.push(value), 10));
          field.value = 'a'; input();
          const stale = PagerPro.searchCurrent(root, field.id);
          composition('compositionstart');
          field.value = 'صن'; input(); await pause();
          if (stale() || calls.length) throw Error('render during IME');
          field.value = 'صنف'; composition('compositionend'); input(); await pause();
          const first = PagerPro.searchCurrent(root, field.id);
          const latest = PagerPro.searchCurrent(root, field.id);
          if (first() || !latest()) throw Error('stale response');
          field.focus(); field.setSelectionRange(1, 3, 'backward');
          const snap = captureInputFocus();
          field.value = 'x'; input();
          root.innerHTML = '<input id="probe" value="صنف">';
          restoreInputFocus(snap); await pause();
          const restored = document.activeElement;
          return [calls, restored.id, restored.selectionStart, restored.selectionEnd,
                  restored.selectionDirection, latest()];
        }""")
        assert observed == [['صنف'], 'probe', 1, 3, 'backward', False], observed
        probe.close()
        results.append({'browser':name,'case':'IME, caret, stale and detached search callbacks','status':'PASS'})
        report = browser.new_page()
        report.set_content('<header>OUTSIDE</header><main></main>')
        report.add_script_tag(content=source('erp-ui-pro.js'))
        amounts = report.evaluate("""() => {
          const calc = ErpInputPro.invoicePreview;
          const rows = Array.from({length:41}, (_,i) => ({
            qty: (i+1.125).toFixed(3), price: ((i+1)*1.0001).toFixed(4)}));
          const half = {qty:'٠٫٥', price:'٠٫٠٠٠١'};
          const fx = calc([{qty:'1',price:'1.0001'}],'0.0002','0.0002','1.5',['1.0001']);
          return [calc(rows).net,calc([half,half]).net,fx.net,fx.capital,
                  calc([half],'0','0','').net,calc([{qty:'1',price:''}]).net];
        }""")
        assert amounts == ['23,931.0181','0.0002','1.5002','2.5003','غير متوفر','غير متوفر'], amounts
        results.append({'browser':name,'case':'Invoice and POS line rounding before sum','status':'PASS'})
        report.add_script_tag(content=source('vat.js'))
        values = report.evaluate("""async () => {
          const root = document.querySelector('main'), pending = [];
          const setup = {apiFetch: () => new Promise((ok, fail) => pending.push({ok, fail})),
                         escapeHtml: s => String(s)};
          const render = VatReturnUI.render({screen_name:'VatReturn',can_print:true},root,setup);
          const print = root.querySelector('#vatPrintBtn');
          const from = root.querySelector('#vatDateFrom');
          const go = root.querySelector('#vatRefreshBtn');
          const out = [print.disabled];
          pending.shift().ok({}); await render;
          out.push(print.disabled);
          const change = value => {from.value=value;from.dispatchEvent(new Event('input'));};
          change('2020-01-01'); out.push(print.disabled); go.click();
          change('2020-02-01'); go.click();
          pending.pop().ok({organization:{org_display_name:'NEWEST'}});
          await Promise.resolve();
          pending.pop().ok({organization:{org_display_name:'STALE'}});
          await Promise.resolve();
          out.push(print.disabled); print.click();
          const doc = document.querySelector('#erpPrintFrame').contentDocument;
          const text = doc.body.textContent;
          out.push(text.includes('NEWEST'),text.includes('2020-02-01'),
                   /OUTSIDE|STALE/.test(text),!!doc.querySelector('button,input'));
          go.click(); pending.shift().fail(new Error('offline')); await Promise.resolve();
          out.push(print.disabled);
          return out;
        }""")
        assert values == [True, False, True, False, True, True, False, False, True], values
        report.close()
        results.append({'browser':name,'case':'VAT print snapshot and stale response','status':'PASS'})
        inv = browser.new_page()
        inv.set_content('<main></main>')
        for module in ('erp-ui-pro.js', 'ops.js'):
            inv.add_script_tag(content=source(module))
        inv.evaluate("""async () => {
          const units = [1,4].map(conversion_factor => ({conversion_factor}));
          const lines = [1,2].map(inventory_line_id => ({
            inventory_line_id, system_quantity:2, counted_quantity:null, notes:'001', units
          }));
          window.writes = [];
          window.confirmations = 0;
          window.openGlassConfirmModal = () => { confirmations++; return false; };
          const apiFetch = async (url,opts) => {
            if (opts?.method === 'PUT') {
              writes.push(JSON.parse(opts.body));
              if (writes.length === 1) throw new Error('offline');
              return {};
            }
            if (url.endsWith('lot-template')) return {items:[]};
            if (url.endsWith('/1')) return {item:{lines, summary:{}, status:'IN_PROGRESS'}};
            return {items:[{inventory_id:1}]};
          };
          await OpsUI.render({screen_name:'AnnualInventory',can_edit:true},
              document.querySelector('main'), {apiFetch,escapeHtml:String});
        }""")
        inv.locator('.open-inv').click()
        first, second = inv.locator('.cnt-in').first, inv.locator('.cnt-in').last
        first.fill('0')
        second.fill('2.125')
        inv.select_option('#invLineFilter', 'COUNTED')
        inv.select_option('#invLineFilter', 'ALL')
        assert first.input_value() == '0' and second.input_value() == '2.125'
        save = inv.locator('.save-ln')
        save.first.click()
        assert first.input_value() == '0' and first.is_enabled()
        save.first.click()
        assert second.input_value() == '2.125'
        inv.locator('#invReviewBtn').click()
        assert inv.evaluate('confirmations') == 0
        save.last.click()
        inv.locator('.calc-unit-ln').first.click()
        base_unit = inv.locator('.uc-inp[data-cf="1"]')
        for bad in ('-1', '', '0.0001'):
            base_unit.fill(bad)
            inv.locator('.uc-apply').click()
            assert inv.evaluate('writes.length') == 3
        base_unit.fill('1.125')
        inv.locator('.uc-inp[data-cf="4"]').fill('2')
        inv.locator('.uc-apply').click()
        assert inv.evaluate('writes') == [
            dict(counted_quantity=v, notes='001') for v in (0, 0, 2.125, 9.125)]
        inv.close()
        results.append({'browser':name,'case':'Inventory drafts, retry and exact compound count','status':'PASS'})
        scanner = browser.new_page()
        scanner.set_content('<main></main>')
        scanner.add_script_tag(content=source('camera-scanner.js'))
        scanner.evaluate("""() => {
          window.calls = 0; window.stopped = 0;
          Object.defineProperty(navigator,'mediaDevices',{configurable:true,value:{
            getUserMedia:()=>new Promise(resolve=>{
              window.resolveVideo = () => resolve({getTracks:()=>[{stop:()=>stopped++}]});
            })
          }});
          CameraScanner.openScannerModal({continuous:true,
            onCode:async code=>({label:code, recordHistory:true}),
            onUndo:async()=>{calls++;await new Promise(resolve=>window.finish=resolve)}
          });
        }""")
        scanner.fill('#csManualInput','001')
        scanner.click('#csManualForm button')
        scanner.locator('.cs-undo').dblclick()
        assert scanner.evaluate('calls') == 1
        scanner.evaluate('finish()')
        scanner.wait_for_selector('.cs-undo', state='detached')
        scanner.click('#csCloseBtn')
        scanner.evaluate('resolveVideo()')
        scanner.wait_for_function('stopped===1',timeout=4000)
        scanner.close()
        results.append({'browser':name,'case':'One undo per scan and late media cleanup','status':'PASS'})
        groups = browser.new_page()
        groups.set_content('<main></main>')
        for module in ('erp-ui-pro.js', 'sales.js'):
            groups.add_script_tag(content=source(module))
        groups.evaluate("""async () => {
          window.writes = 0;
          const apiFetch = async (url, opts) => {
            if (opts?.method && opts.method !== 'GET') writes++;
            return {items:url === '/api/groups/customers' ?
              [{group_id:1,group_code:'G1',group_name:'Original'}] : []};
          };
          await SalesUI.render({screen_name:'Customers',can_edit:true},
            document.querySelector('main'),{apiFetch,escapeHtml:String});
        }""")
        groups.click('[data-subtab="groups"]')
        groups.click('.edit-cus-grp-btn')
        groups.fill('input[name="group_name"]', 'Unsaved')
        cancel = groups.locator('form:has(input[name="group_name"]) button[type="button"]')
        cancel.click()
        groups.locator('.erp-confirm-go').wait_for(timeout=3500)
        groups.locator('.erp-glass-backdrop').last.locator('button.erp-m-close').last.click()
        groups.wait_for_selector('.erp-confirm-go', state='detached',timeout=3500)
        assert groups.input_value('input[name="group_name"]') == 'Unsaved'
        cancel.click()
        groups.click('.erp-confirm-go')
        groups.wait_for_selector('input[name="group_name"]',state='detached',timeout=3500)
        assert groups.evaluate('writes') == 0
        groups.close()
        results.append({'browser':name,'case':'Cancel group edit keeps or discards without writing','status':'PASS'})
        assets = browser.new_page()
        assets.set_content('<main></main>')
        assets.add_script_tag(content=source('assets.js'))
        for add in (False, True, False):
            assets.evaluate("""async can_add => {
              await FixedAssetsUI.render({screen_name:'FixedAssets',can_add},
                document.querySelector('main'),{escapeHtml:String,apiFetch:async () => ({items:[]})});
            }""", add)
            assert assets.locator('#faContentBody table').count() == 1
            for key in ('faToggleAddBtn', 'faSaveAssetBtn', 'faPeriodYm', 'faRunDeprBtn'):
                assert assets.locator('#'+key).count() == int(add)
            if add:
                assets.click('#faToggleAddBtn')
                assert assets.locator('#faSaveAssetBtn').is_visible()
        assets.close()
        results.append({'browser':name,'case':'Fixed assets and depreciation follow the add grant','status':'PASS'})
        browser.close()
print(json.dumps(results, ensure_ascii=False, indent=2))
