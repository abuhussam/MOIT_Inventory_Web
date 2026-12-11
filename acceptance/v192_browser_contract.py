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
        browser.close()
print(json.dumps(results, ensure_ascii=False, indent=2))
