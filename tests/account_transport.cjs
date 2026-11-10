const fs=require('fs'),vm=require('vm'),assert=require('assert');
(async()=>{
 const nav=[];let next=new Response('',{headers:{'X-Saturn-Account':'alice'}});
 const location={href:'https://app.test/',origin:'https://app.test',replace:p=>nav.push(p)};
 const window={fetch:async()=>next,addEventListener:()=>{},location};
 vm.runInNewContext(fs.readFileSync('static/account-transport.js','utf8'),{window,parent:window,location,Request,Headers,URL});
 await window.fetch('/api/status');assert.equal(window.saturnAccountId,'alice');
 next=new Response('',{headers:{'X-Saturn-Account':'mallory'}});
 await window.fetch('https://external.test/file');
 assert.equal(window.saturnAccountId,'alice');assert.equal(nav.length,0);
 next=new Response('',{headers:{'X-Saturn-Account':'bob'}});
 await assert.rejects(()=>window.fetch('/api/status'));assert.deepEqual(nav,['/']);
 console.log('account transport: passed');
})().catch(e=>{console.error(e);process.exit(1)});
