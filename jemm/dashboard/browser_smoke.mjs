/** Dependency-free Chromium CDP smoke test. All command requests are intercepted. */
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
const origin=process.env.DASHBOARD_ORIGIN||'http://127.0.0.1:18766';
const debug=process.env.CHROME_DEBUG||'http://127.0.0.1:18768';
const output=process.env.DASHBOARD_SHOTS||'/private/tmp/home-brain-dashboard-review';
await fs.mkdir(output,{recursive:true});
const target=await (await fetch(debug+'/json/new?about:blank',{method:'PUT'})).json();
const socket=new WebSocket(target.webSocketDebuggerUrl);
await new Promise((resolve,reject)=>{socket.addEventListener('open',resolve,{once:true});socket.addEventListener('error',reject,{once:true});});
let seq=0,mode='ok',held=null;const waiting=new Map(),posts=[],errors=[];
function send(method,params={}){const id=++seq;return new Promise((resolve,reject)=>{waiting.set(id,{resolve,reject});socket.send(JSON.stringify({id,method,params}));});}
function fulfill(id,status=200,data={status:'ok'}){return send('Fetch.fulfillRequest',{requestId:id,responseCode:status,responseHeaders:[{name:'Content-Type',value:'application/json'}],body:Buffer.from(JSON.stringify(data)).toString('base64')});}
socket.addEventListener('message',event=>{
  const packet=JSON.parse(event.data);
  if(packet.id){const handler=waiting.get(packet.id);if(handler){waiting.delete(packet.id);packet.error?handler.reject(new Error(packet.error.message)):handler.resolve(packet.result);}}
  if(packet.method==='Runtime.exceptionThrown')errors.push(packet.params.exceptionDetails.text);
  if(packet.method==='Fetch.requestPaused'){
    const {requestId,request}=packet.params;
    // Never let a test issue a real command to Jemm or an external endpoint.
    posts.push({url:request.url,body:request.postData});
    if(mode==='hold')held=requestId;
    else void fulfill(requestId,mode==='error'?503:200,mode==='error'?{error:'fixture unavailable'}:{status:'ok'});
  }
});
async function evaluate(expression){const result=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(result.exceptionDetails)throw new Error(JSON.stringify(result.exceptionDetails));return result.result.value;}
async function waitFor(expression){for(let i=0;i<100;i++){if(await evaluate(expression))return;await new Promise(resolve=>setTimeout(resolve,50));}throw new Error('Timed out: '+expression);}
async function viewport(width,height){await send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false});}
async function screenshot(name){const result=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});await fs.writeFile(output+'/'+name,Buffer.from(result.data,'base64'));}
try{
 await send('Page.enable');await send('Runtime.enable');
 await send('Fetch.enable',{patterns:[{urlPattern:'*/command',requestStage:'Request'}]});
 await viewport(1440,1100);await send('Page.navigate',{url:origin});
 await waitFor("document.readyState==='complete' && document.getElementById('endpoint-display').value.includes('ngrok')");
 assert.equal(posts.length,0,'Loading the dashboard must not send a command');
 assert.equal(await evaluate("document.querySelectorAll('[role=tab]').length"),2);
 await evaluate("document.getElementById('tab-humidifier').click()");
 assert.equal(await evaluate("document.getElementById('panel-tv').hidden"),true);
 assert.equal(await evaluate("document.getElementById('panel-humidifier').hidden"),false);
 assert.equal(await evaluate("[...document.querySelectorAll('.power-actions button')].every(button=>button.disabled)"),true);
 assert.equal(await evaluate("document.getElementById('humidifier-mode').disabled"),true);
 assert.equal(await evaluate("document.getElementById('humidifier-current-mode').textContent"),'Not reported');
 assert.equal(await evaluate("document.querySelectorAll('.power-actions[role=group]').length"),3);
 await screenshot('dashboard-humidifier-desktop.png');
 await evaluate("document.getElementById('humidifier-setup').click()");
 assert.equal(await evaluate("document.getElementById('humidifier-dialog').open"),true);
 await evaluate("document.getElementById('close-humidifier').click();document.getElementById('tab-humidifier').focus()");
 await send('Input.dispatchKeyEvent',{type:'keyDown',key:'ArrowLeft',code:'ArrowLeft',windowsVirtualKeyCode:37});
 assert.equal(await evaluate("document.getElementById('tab-tv').getAttribute('aria-selected')"),'true');
 assert.equal(await evaluate("document.activeElement.id"),'tab-tv');
 assert.equal(await evaluate("document.getElementById('panel-tv').hidden"),false);
 assert.equal(posts.length,0,'Tab selection, keyboard navigation and setup must not issue a command');
 console.log('PASS: separate TV/humidifier tabs, keyboard navigation and setup send no commands');
 await evaluate("document.getElementById('netflix-preset').click()");
 assert.equal(await evaluate("document.getElementById('command-input').value"),'open netflix');
 assert.equal(posts.length,0,'A quick action must only prepare, not execute');
 await evaluate("document.getElementById('command-input').value=''");
 await screenshot('dashboard-desktop.png');
 console.log('PASS: load and presets send no commands');
 const malicious='<img src=x onerror=window.injected=true>';
 await evaluate(`document.getElementById('command-input').value=${JSON.stringify(malicious)};document.getElementById('command-form').requestSubmit()`);
 await waitFor("document.querySelectorAll('.activity-row').length===1 && !document.getElementById('send-button').disabled");
 assert.equal(posts.length,1);assert.deepEqual(JSON.parse(posts[0].body),{text:malicious});
 assert.equal(await evaluate("document.querySelector('.activity-badge').textContent"),'Accepted');
 assert.equal(await evaluate("document.querySelectorAll('.activity-row img').length"),0);
 assert.equal(await evaluate('window.injected===true'),false);
 assert.match(await evaluate("document.querySelector('.activity-row p').textContent"),/not been verified/);
 console.log('PASS: acknowledgment stays unverified; server/user text is not HTML');
 mode='hold';
 await evaluate("document.getElementById('command-input').value='wake';document.getElementById('command-form').requestSubmit()");
 await waitFor("document.getElementById('send-button').disabled");
 for(let i=0;i<30&&!held;i++)await new Promise(resolve=>setTimeout(resolve,30));
 assert(held);assert.equal(posts.length,2);
 await evaluate("document.getElementById('command-form').requestSubmit()");
 await new Promise(resolve=>setTimeout(resolve,100));assert.equal(posts.length,2);
 await fulfill(held);held=null;mode='ok';
 await waitFor("!document.getElementById('send-button').disabled");
 console.log('PASS: repeated submission while pending does not duplicate commands');
 mode='error';
 await evaluate("document.getElementById('command-input').value='wake';document.getElementById('command-form').requestSubmit()");
 await waitFor("document.querySelectorAll('.activity-row').length===3 && !document.getElementById('send-button').disabled");
 assert.equal(posts.length,3);assert.equal(await evaluate("document.querySelector('.activity-badge').textContent"),'Check Jemm');
 assert.equal(await evaluate("document.getElementById('command-input').value"),'wake');
 console.log('PASS: server errors stay visible, retain command, and do not retry');
 await evaluate("document.getElementById('clear-activity').click();document.getElementById('command-input').value=''");
 for(const width of [375,768,1440]){
   await viewport(width,1000);
   assert(await evaluate('document.documentElement.scrollWidth<=window.innerWidth'),'Horizontal overflow at '+width);
   await evaluate("document.getElementById('tab-humidifier').click()");
   assert(await evaluate('document.documentElement.scrollWidth<=window.innerWidth'),'Humidifier overflow at '+width);
   await evaluate("document.getElementById('tab-tv').click()");
 }
 await viewport(375,1000);await screenshot('dashboard-mobile.png');
 await evaluate("document.getElementById('tab-humidifier').click()");
 await screenshot('dashboard-humidifier-mobile.png');
 await evaluate("document.getElementById('tab-tv').click()");
 await evaluate("document.getElementById('connection-nav').click()");
 assert.equal(await evaluate("document.getElementById('connection-dialog').open"),true);
 await evaluate("document.getElementById('close-connection').click()");
 console.log('PASS: 375/768/1440 layouts fit and connection dialog works');
 assert.deepEqual(errors,[]);console.log('PASS: no browser runtime errors');
 console.log('Screenshots: '+output);console.log('Live command requests during browser test: 0 (all three intercepted)');
}finally{socket.close();await fetch(debug+'/json/close/'+target.id);}
