/* Isolated animation scheduler contracts; not browser performance benchmarks. */
const fs=require('node:fs');const path=require('node:path');
async function verify(read) {
 const source=await read('static/js/fx-telemetry.js');
 const results=[];const eq=(a,b)=>{if(a!==b)throw Error('expected '+b+' got '+a);};
 const test=(id,fn)=>{try{fn();results.push({id,status:'PASS'});}catch(e){results.push({id,status:'FAIL',error:String(e)});}};
 function setup({reduced=false,missingContext=false}={}) {
  let id=0,paint=0,created=0;const frames=new Map(),we=new Map(),de=new Map(),me=new Map();
  const motion={matches:reduced,addEventListener:(n,f)=>me.set(n,f)};
  const context={clearRect(){paint++},beginPath(){},arc(){},fill(){},moveTo(){},lineTo(){},stroke(){}};
  const canvas={style:{},isConnected:false,getContext:()=>missingContext?null:context,remove(){this.isConnected=false;}};
  const document={readyState:'complete',hidden:false,documentElement:{getAttribute:()=>null},getElementById:()=>null,createElement:()=>{created++;return canvas},body:{firstChild:null,insertBefore(n){n.isConnected=true;}},addEventListener:(n,f)=>de.set(n,f)};
  const window={innerWidth:800,innerHeight:600,matchMedia:()=>motion,addEventListener:(n,f)=>we.set(n,f)};
  new Function('window','document','requestAnimationFrame','cancelAnimationFrame',source)(window,document,f=>{frames.set(++id,f);return id;},id=>frames.delete(id));
  const tick=t=>{const callbacks=[...frames.values()];frames.clear();callbacks.forEach(fn=>fn(t));};
  return {frames,tick,document,motion,canvas,we,de,me,paint:()=>paint,created:()=>created};
 }
 test('UX-0012 one scheduled callback and paint throttle',()=>{let s=setup();eq(s.frames.size,1);s.tick(16);s.tick(32);s.tick(48);eq(s.paint(),1);s.tick(64);eq(s.paint(),2);eq(s.frames.size,1);});
 test('UX-0012 hidden stops and visible resumes once',()=>{let s=setup();s.document.hidden=true;s.de.get('visibilitychange')();eq(s.frames.size,0);s.tick(50);eq(s.paint(),0);s.document.hidden=false;s.de.get('visibilitychange')();s.de.get('visibilitychange')();eq(s.frames.size,1);});
 test('UX-0012 reduced motion prevents initial canvas',()=>{let s=setup({reduced:true});eq(s.created(),0);eq(s.frames.size,0);});
 test('UX-0012 changed preference cancels pending frame',()=>{let s=setup();s.motion.matches=true;s.me.get('change')();eq(s.frames.size,0);s.motion.matches=false;s.me.get('change')();eq(s.frames.size,1);});
 test('UX-0012 pagehide and pageshow lifecycle',()=>{let s=setup();s.we.get('pagehide')();eq(s.frames.size,0);s.de.get('visibilitychange')();eq(s.frames.size,0);s.we.get('pageshow')();eq(s.frames.size,1);});
 test('UX-0012 unavailable canvas context is safe',()=>{let s=setup({missingContext:true});eq(s.canvas.isConnected,false);eq(s.frames.size,0);});
 const cyber=await read('static/js/fx-cyber-controls.js');
 test('UX-0011 sidebar-scoped observer source',()=>{eq(cyber.includes('obs.observe(sidebar,'),true);eq(cyber.includes('obs.observe(document.body,'),false);});
 test('stationary action targets source',()=>{eq(cyber.includes('btn.style.transform ='),false);});
 return results;
}
verify(p=>fs.readFileSync(path.join(__dirname,'..',p),'utf8')).then(r=>{console.log(JSON.stringify(r,null,2));if(r.some(x=>x.status!=='PASS'))process.exitCode=1;}).catch(e=>{console.error(e);process.exitCode=1;});
