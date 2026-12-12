/* Isolated executable source contracts; not browser/SQL acceptance. */
const fs=require('node:fs');
const path=require('node:path');
async function verify(read) {
  const results = [];
  const eq = (a,b) => { if(a !== b) throw Error('expected '+b+' got '+a); };
  const test = async (id, fn) => { try { await fn(); results.push({id,status:'PASS'}); } catch(e) { results.push({id,status:'FAIL',error:String(e)}); } };
  const excerpt = (s,a,b) => {const x=s.indexOf(a), y=s.indexOf(b,x+1);if(x<0||y<=x)throw Error('source anchors missing');return s.slice(x,y);};
  const chart=await read('static/js/charts-pro.js');
  const win={};new Function('window',chart)(win);
  const box=()=>({innerHTML:'',querySelectorAll:()=>[]});
  await test('UX-0005 zero donut',()=>{let el=box();win.ChartsPro.renderDonutChart(el,[{label:'A',value:0,color:'red'}],'count');eq(el.innerHTML.includes('>0</text>'),true);});
  await test('UX-0005 unknown gauge',()=>{let el=box();win.ChartsPro.renderArcGauges(el,[{title:'unknown',sub:'not tested',pct:null,color:'red'}]);eq(el.innerHTML.includes('>—</text>'),true);});
  await test('UX-0005 zero gauge',()=>{let el=box();win.ChartsPro.renderArcGauges(el,[{title:'zero',sub:'known',pct:0,color:'red'}]);eq(el.innerHTML.includes('>0%</text>'),true);});
  const assets=await read('static/js/assets.js');
  const assetCode=excerpt(assets,"    const deprButton = document.getElementById('faRunDeprBtn');","    await loadData();\n  }");
  async function depr(confirm,connected=true,repeat=false) {
    let handler, calls=0; const btn={disabled:false,isConnected:connected,addEventListener(_,fn){handler=fn;}};
    const document={getElementById(id){return id==='faRunDeprBtn'?btn:{value:'2026-12'};}};
    const window={openGlassConfirmModal:confirm,showToast(){}};
    new Function('document','window','apiFetch','loadData','fmtNum','defYm',assetCode)(document,window,async()=>{calls++;return {posted_count:0};},async()=>{},String,'2026-12');
    const p=handler();if(repeat)await handler();await p;eq(btn.disabled,false);return calls;
  }
  await test('UX-0020 no confirm component',async()=>eq(await depr(null),0));
  await test('UX-0020 cancel',async()=>eq(await depr(async()=>false),0));
  await test('UX-0020 explicit confirm',async()=>eq(await depr(async()=>true),1));
  await test('UX-0020 detached button',async()=>eq(await depr(async()=>true,false),0));
  await test('UX-0020 duplicate click',async()=>eq(await depr(async()=>true,true,true),1));
  await test('UX-0020 confirmation error',async()=>eq(await depr(async()=>{throw Error('failed dialog');}),0));
  const fx=await read('static/js/fx-phase2.js');
  await test('UX-0013 no fetch replacement (source)',()=>eq(fx.includes('window.fetch ='),false));
  await test('UX-0025 exact counter text',()=>{const code=excerpt(fx,'  function animateKpiValue(el)','  function scanPhase2');const animate=new Function('prefersReduced','setTimeout',code+';return animateKpiValue;')(false,()=>{});const el={textContent:'100.1234',dataset:{},classList:{add(){},remove(){}}};animate(el);eq(el.textContent,'100.1234');el.textContent='0';animate(el);eq(el.textContent,'0');});
  const sales=await read('static/js/sales.js');
  const pos=excerpt(sales,'    function applyConfirmedInvoice(inv)','    const scanQueue =');
  async function posState(response) {
    let reqs=[],renders=0;
    const f=new Function('apiFetch','window','toast','container','renderPos','function clearPending(){};let requestId="old";let cart=[1];let paying=false;let outcomeUnknown=true;let confirmedPosInvoiceId=null;let scanCompleted=0,scanFailed=0,lastFailedCode="";'+pos+';return {reconcilePos,applyConfirmedInvoice,state:()=>({requestId,cart,paying,outcomeUnknown,confirmedPosInvoiceId})};');
    const x=f(async url=>{reqs.push(url);if(response instanceof Error)throw response;return response;},{newPostingId:()=> 'new'},()=>{},{querySelector:()=>true},()=>{renders++;});
    await x.reconcilePos();return {...x.state(),reqs,renders};
  }
  await test('UX-0018 unknown remains locked',async()=>{let x=await posState({state:'UNKNOWN'});eq(x.outcomeUnknown,true);eq(x.cart.length,1);eq(x.requestId,'old');eq(x.reqs[0],'/api/sales/invoices/request-status/old');});
  await test('UX-0018 committed recovery',async()=>{let x=await posState({state:'COMMITTED',invoice:{status:'POSTED',invoice_id:42,invoice_no:'SI-42'}});eq(x.outcomeUnknown,false);eq(x.cart.length,0);eq(x.confirmedPosInvoiceId,42);eq(x.requestId,'new');});
  await test('UX-0018 invalid committed response',async()=>{let x=await posState({state:'COMMITTED',invoice:{status:'DRAFT',invoice_id:42,invoice_no:'SI-42'}});eq(x.outcomeUnknown,true);eq(x.cart.length,1);});
  await test('UX-0018 recovery network failure',async()=>{let x=await posState(Error('offline'));eq(x.outcomeUnknown,true);eq(x.cart.length,1);eq(x.paying,false);});
  return results;
}
verify(p=>fs.readFileSync(path.join(__dirname,'..',p),'utf8')).then(results=>{console.log(JSON.stringify(results,null,2));if(results.some(x=>x.status!=='PASS'))process.exitCode=1;}).catch(e=>{console.error(e);process.exitCode=1;});
