/* Run the shipping POS price handler with controlled service responses. */
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const text = fs.readFileSync(path.join(__dirname, '../static/js/sales.js'), 'utf8');
const start = text.indexOf('async function addItem(it,');
const end = text.indexOf('function applyConfirmedInvoice(', start);
assert(start >= 0 && end > start);
const state = { paying:false, outcomeUnknown:false, defaultUnitId:1, filterText:'', cart:[],
  renderPos(){}, container:{querySelector(selector){return selector.includes(':invalid') ? null : {focus(){}};}} };
vm.runInNewContext(text.slice(start,end),state);
(async () => {
  const item = {item_id:201,item_name:'صنف',unit_id:3};
  state.apiFetch = async url => {
    assert.match(url,/item_id=201&unit_id=3$/);
    return {source:'EXPLICIT',sale_price_base:137.25};
  };
  await state.addItem(item);
  await state.addItem(item);
  assert.equal(state.cart.length,1);
  assert.equal(state.cart[0].qty,2);
  assert.equal(state.cart[0].price,137.25);
  for (const response of [{source:'MANUAL',sale_price_base:0},{sale_price_base:null},{sale_price_base:'NaN'}]) {
    state.apiFetch = async () => response;
    await assert.rejects(state.addItem(item));
  }
  state.apiFetch=async()=>{throw Error('service offline')};
  await assert.rejects(state.addItem(item));
  assert.equal(state.cart[0].qty,2);
  assert(text.includes('await addItem(exact, true, isCurrent)') && text.includes('scanQueue.enqueue({item:it})') && text.includes('scanQueue.enqueue({code:q})'));
  state.outcomeUnknown = true;
  state.apiFetch = async () => { throw Error('unexpected fetch while payment uncertain'); };
  await state.addItem(item);
  assert.equal(state.cart[0].qty,2);
  console.log('PASS shared click/scan handler, price 137.2500, repeated addition, missing/manual/invalid/offline price preserves cart.');
  // Execute the shipping FIFO itself: 100 valid rapid events plus one rejection.
  const begin=text.indexOf('function createPosScanQueue(');
  const finish=text.indexOf('async function renderQuickPOS(',begin);
  assert(begin>=0 && finish>begin);
  const env={};
  vm.runInNewContext(text.slice(begin,finish),env);
  const processed=[], failed=[];
  let concurrent=0,maxConcurrent=0,resolveIdle;
  const idle=new Promise(resolve=>{resolveIdle=resolve;});
  const queue=env.createPosScanQueue(async event=>{
    concurrent++; maxConcurrent=Math.max(maxConcurrent,concurrent);
    try {
      await Promise.resolve();
      if(event.code==='bad') throw Error('invalid barcode');
      processed.push(event.code);
    } finally { concurrent--; }
  }, n=>{if(n===0)resolveIdle();}, (error,event)=>failed.push(event.code));
  const expected=Array.from({length:100},(_,i)=>String(i%3).padStart(6,'0'));
  expected.forEach((code,i)=>{
    assert(queue.enqueue({code}));
    if(i===49) assert(queue.enqueue({code:'bad'}));
  });
  assert.equal(queue.pending(),101);
  await idle;
  assert.deepEqual(processed,expected);
  assert.deepEqual(failed,['bad']);
  assert.equal(maxConcurrent,1);
  assert.equal(queue.pending(),0);
  let unblock;
  const hold=new Promise(resolve=>{unblock=resolve;});
  const bounded=env.createPosScanQueue(()=>hold,()=>{},()=>{},2);
  assert(bounded.enqueue({code:'1'}));
  assert(bounded.enqueue({code:'2'}));
  assert.equal(bounded.enqueue({code:'3'}),false);
  unblock();
  console.log('PASS FIFO 100 valid scans in exact sequence, failure isolation, bounded overflow and no concurrent processing.');

})().catch(error=>{console.error(error);process.exitCode=1;});
