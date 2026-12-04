/* Run the shipping POS price handler with controlled service responses. */
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const text = fs.readFileSync(path.join(__dirname, '../static/js/sales.js'), 'utf8');
const start = text.indexOf('async function addItem(it)');
const end = text.indexOf('function renderPos()', start);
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
  assert(text.includes('await addItem(exact)') && text.includes('await addItem(it)'));
  state.outcomeUnknown = true;
  state.apiFetch = async () => { throw Error('unexpected fetch while payment uncertain'); };
  await state.addItem(item);
  assert.equal(state.cart[0].qty,2);
  console.log('PASS shared click/scan handler, price 137.2500, repeated addition, missing/manual/invalid/offline price preserves cart.');
})().catch(error=>{console.error(error);process.exitCode=1;});
