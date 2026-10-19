const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const source = fs.readFileSync('static/listening.js', 'utf8');
const start = source.indexOf('  const learningKey') >= 0 ? source.indexOf('  const learningKey') : source.indexOf('  const closedKey');
const keys = source.slice(start, source.indexOf('  const fmt', start));
const stored = new Map([['listenPos:1','42'], ['listenClosed:1','1']]);
const ctx = {state:{status:{accounts:true,account_id:'owner'}}, localStorage:{
 getItem:k=>stored.get(k) ?? null, setItem:(k,v)=>stored.set(k,v),removeItem:k=>stored.delete(k)}};
vm.createContext(ctx);
vm.runInContext(keys+'\nglobalThis.positionKey=posKey;globalThis.foldKey=closedKey;',ctx);
const ownerKey=ctx.positionKey(1);
assert.equal(stored.get(ownerKey),'42','existing owner progress preserved');
ctx.state.status.account_id='aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa';
assert.notEqual(ctx.positionKey(1),ownerKey,'same material ID must use different user storage');
assert.equal(stored.get(ctx.positionKey(1)),undefined,'new user cannot inherit owner position');
console.log('PASS: listening storage isolation and owner migration');
