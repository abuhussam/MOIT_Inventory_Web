/* Isolated source contracts; not financial/real-browser acceptance. */
const fs=require('node:fs');const path=require('node:path');
async function verify(read) {
 const out=[];const equal=(a,b)=>{if(a!==b)throw Error('expected '+b+' got '+a);};
 const test=async(id,fn)=>{try{await fn();out.push({id,status:'PASS'});}catch(e){out.push({id,status:'FAIL',error:String(e)});}};
 const cut=(s,a,b)=>{const i=s.indexOf(a),j=s.indexOf(b,i+1);if(i<0||j<i)throw Error('missing source');return s.slice(i,j);};
 const sales=await read('static/js/sales.js');
 const cart=[{qty:2,price:100}];
 const validate=new Function('window','cart',cut(sales,'      function validateCartInput(inp, apply = false)','      const numericInputs')+';return validateCartInput;')({},cart);
 const make=(value,qty=true,valid=true)=>({value,validity:{valid},classList:{contains:()=>qty},dataset:{idx:'0'},setCustomValidity(s){this.validationMessage=s;}});
 for(const [label,raw,qty,expected] of [['empty quantity','',true,false],['zero quantity','0',true,false],['negative quantity','-1',true,false],['valid quantity','1.125',true,true],['excess quantity precision','1.1251',true,false],['empty price','',false,false],['explicit zero price','0',false,true],['negative price','-1',false,false],['valid four decimals','12.3456',false,true],['excess price precision','12.34567',false,false],['non-finite','Infinity',false,false]]) {
  await test('UX-0022 '+label,()=>equal(validate(make(raw,qty)),expected));
 }
 await test('UX-0022 rejection leaves cart intact',()=>{equal(validate(make(''),true),false);equal(cart[0].qty,2);equal(validate(make('',false),true),false);equal(cart[0].price,100);});
 await test('UX-0022 explicit zero price applies',()=>{equal(validate(make('0',false),true),true);equal(cart[0].price,0);});
 const erp=await read('static/js/erp-ui-pro.js');
 const nodes=new Map(); const document={getElementById:id=>nodes.get(id),createElement:()=>({setAttribute(){},remove(){nodes.delete(this.id)}})};
 const parent={appendChild:n=>nodes.set(n.id,n)};
 const mk=()=>{const attrs=new Map([['aria-describedby','help']]);return {parentElement:parent,dataset:{},classList:{add(){},remove(){}},getAttribute:k=>attrs.get(k),setAttribute:(k,v)=>attrs.set(k,v),removeAttribute:k=>attrs.delete(k),addEventListener(){},focus(){}};};
 const api=new Function('document',cut(erp,'  let fieldErrorSequence','  function clearAllErrors')+';return {setFieldError,clearFieldError};')(document);
 await test('UX-0004 independent aria-describedby',()=>{let a=mk(),b=mk();api.setFieldError(a,'A');api.setFieldError(b,'B');equal(nodes.size,2);equal(a.getAttribute('aria-describedby'),'help '+a.dataset.erpErrorId);equal(b.getAttribute('aria-describedby'),'help '+b.dataset.erpErrorId);equal(a.dataset.erpErrorId===b.dataset.erpErrorId,false);});
 await test('UX-0030 clearing one field preserves sibling error',()=>{nodes.clear();let a=mk(),b=mk();api.setFieldError(a,'A');api.setFieldError(b,'B');let id=b.dataset.erpErrorId;api.clearFieldError(a);equal(nodes.size,1);equal(nodes.has(id),true);equal(a.getAttribute('aria-describedby'),'help');equal(b.getAttribute('aria-invalid'),'true');});
 const parse = new Function(cut(erp,"  const ARABIC_DIGITS","  function attachDigitNormalizer")+cut(erp,"  function parseFinancialDecimal","  function requireFinancialDecimal")+";return parseFinancialDecimal;")();
 for(const [label,value,precision,min,expected] of [
   ['Arabic decimal','١٢٣٫٤٥٦',3,0,123.456],
   ['Persian decimal','۱۲۳٫۴۵۶۷',4,0,123.4567],
   ['valid grouping','١٬٢٣٤٫٥',3,0,1234.5],
   ['invalid grouping','١٢٬٣٤',3,0,null],
   ['empty','',4,0,null],['zero price','0',4,0,0],
   ['zero quantity','0',3,0.001,null],['excess precision','1.12345',4,0,null],
   ['negative','-1',4,0,null],['exponent','1e3',4,0,null],
   ['invalid identifier','ABC-001',4,0,null],
   ['lost decimal digits','100000000000000.001',3,0,null],
   ['overflow price','99999999999999.9999',4,0,null],
   ['exact small rate','0.000001',6,0,0.000001],
   ['leading and trailing zeros','00012.3400',4,0,12.34]
 ]) await test('invoice decimal '+label,()=>equal(parse(value,precision,min),expected));
 const paste = new Function('parseFinancialDecimal',cut(erp,'  function parseInvoicePaste','  function attachInvoicePaste')+';return parseInvoicePaste;')(parse);
 const items=[{item_id:1,item_code:'001',base_unit_id:7},{item_id:2,item_code:'002',base_unit_id:7}];
 const units=[{unit_id:7,unit_name:'Unit'}], run=(raw,cat=items,us=units)=>paste(raw,cat,us,x=>x.base_unit_id);
 await test('paste 100 rows exact codes and decimal quantities',()=>{const r=run(Array.from({length:100},(_,i)=>(i%2?'002':'001')+'\t1.125\t12.3456').join('\n'));equal(r.errors.length,0);equal(r.rows.length,100);equal(r.rows[0].item.item_id,1);equal(r.rows[49].item.item_id,2);equal(r.rows[99].price,12.3456);});
 for(const [label,raw] of [['unknown code','1\t1\t2'],['empty price','001\t1\t'],['zero quantity','001\t0\t2'],['formula','001\t=1+1\t2'],['too many fields','001\t1\t2\t3'],['excess rows',Array(101).fill('001\t1\t2').join('\n')],['malformed grouping','001\t١٢٬٣٤\t2']]) await test('paste rejects '+label,()=>equal(run(raw).errors.length>0,true));
 await test('paste rejects ambiguous code',()=>equal(run('001\t1\t2',[...items,{...items[0],item_id:3}]).errors.length>0,true));
 await test('paste rejects unavailable unit',()=>equal(run('001\t1\t2',items,[]).errors.length>0,true));
 await test('paste preserves explicit zero price and Arabic digits',()=>{let r=run('001\t١٫٢٥\t0');equal(r.errors.length,0);equal(r.rows[0].qty,1.25);equal(r.rows[0].price,0);});
 return out;
}
verify(p=>fs.readFileSync(path.join(__dirname,'..',p),'utf8')).then(r=>{console.log(JSON.stringify(r,null,2));if(r.some(x=>x.status!=='PASS'))process.exitCode=1;}).catch(e=>{console.error(e);process.exitCode=1;});
