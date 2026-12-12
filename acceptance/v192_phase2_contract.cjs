/* Isolated source contracts; not real browser/session certification. */
const fs=require('node:fs');const path=require('node:path');
async function verify(read) {
 const out=[]; const eq=(a,b)=>{if(a!==b)throw Error('expected '+b+' got '+a);};
 const test=async(id,fn)=>{try{await fn();out.push({id,status:'PASS'});}catch(e){out.push({id,status:'FAIL',error:String(e)});}};
 const search=await read('static/js/turbo-search.js');
 function setupSearch(){
  const calls=[];const window={addEventListener(){},location:{}};
  new Function('window','fetch','AbortController',search)(window,(url,opt)=>new Promise(resolve=>calls.push({url,opt,resolve:v=>resolve({ok:true,status:200,json:async()=>v})})),AbortController);
  return {api:window.TurboSearch,calls};
 }
 await test('UX-0001 cached B cancels older A',async()=>{let {api,calls}=setupSearch();let b=api.fetchCached('B');calls[0].resolve('B');eq(await b,'B');let a=api.fetchCached('A');eq(await api.fetchCached('B'),'B');eq(calls[1].opt.signal.aborted,true);calls[1].resolve('A');eq(await a,null);});
 await test('UX-0029 old response cannot refill cache after mutation',async()=>{let {api,calls}=setupSearch();let p=api.fetchCached('A');api.clearCache();calls[0].resolve('v1');eq(await p,null);let q=api.fetchCached('A');eq(calls.length,2);calls[1].resolve('v2');eq(await q,'v2');});
 await test('UX-0006 duplicate requests single-flight',async()=>{let {api,calls}=setupSearch();let p=api.fetchCached('A'),q=api.fetchCached('A');eq(calls.length,1);calls[0].resolve('v1');eq(await p,'v1');eq(await q,'v1');});
 await test('separate channels do not cancel',async()=>{let {api,calls}=setupSearch();let p=api.fetchCached('A','x'),q=api.fetchCached('B','y');eq(calls[0].opt.signal.aborted,false);calls[0].resolve('A');calls[1].resolve('B');eq(await p,'A');eq(await q,'B');});
 const ws=await read('static/js/workspace-pro.js');
 function setupWorkspace(){const storage=new Map();const sessionStorage={getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)};const window={showToast(){}};const document={getElementById:()=>null,querySelector:()=>null,addEventListener(){}};new Function('window','document','localStorage','sessionStorage',ws)(window,document,{removeItem(){}},sessionStorage);return {api:window.WorkspacePro,storage};}
 const screens=Array.from({length:7},(_,i)=>({screen_name:'S'+i,title_ar:'Screen '+i}));
 const items=[{screen_name:'Dashboard',title_ar:'Dashboard'},...screens];
 await test('UX-0003 six-tab limit including dashboard',()=>{let {api,storage}=setupWorkspace();api.configureSession('A',items);for(let i=0;i<5;i++)eq(api.registerOpenTab('S'+i),true);eq(api.registerOpenTab('S5'),true);const tabs=JSON.parse([...storage.values()][0]);eq(tabs.length,6);eq(tabs.some(t=>t.screen_name==='S0'),false);eq(tabs.some(t=>t.screen_name==='S4'),true);});
 await test('UX-0002 separate users and filtered restored permissions',()=>{let {api,storage}=setupWorkspace();api.configureSession('A',items);eq(api.registerOpenTab('S0'),true);api.configureSession('B',items.filter(i=>i.screen_name!=='S0'));eq(api.registerOpenTab('S0'),false);eq(JSON.parse([...storage.values()][1]).length,1);api.configureSession('A',items.filter(i=>i.screen_name!=='S0'));eq(JSON.parse([...storage.values()][0]).length,1);});
 await test('UX-0003 restore without dashboard is capped',()=>{let {api,storage}=setupWorkspace();storage.set('moit_workspace_tabs_v1:A',JSON.stringify(items.map(i=>({...i,pinned:true}))));api.configureSession('A',items);let tabs=JSON.parse([...storage.values()][0]);eq(tabs.length,6);eq(tabs[0].screen_name,'Dashboard');eq(api.registerOpenTab('S6'),false);});
 await test('G4 dashboard not invented for restricted navigation',()=>{let {api,storage}=setupWorkspace();api.configureSession('C',screens);eq(api.registerOpenTab('Dashboard'),false);eq(JSON.parse([...storage.values()][0])[0].screen_name,'S0');});
 return out;
}
verify(p=>fs.readFileSync(path.join(__dirname,'..',p),'utf8')).then(r=>{console.log(JSON.stringify(r,null,2));if(r.some(x=>x.status!=='PASS'))process.exitCode=1;}).catch(e=>{console.error(e);process.exitCode=1;});
