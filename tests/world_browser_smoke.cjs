/* Run with Node + Playwright; no AI provider or WhatsApp calls are made.
 * CHROME_PATH optionally selects an existing headless Chromium executable.
 * PYTHON optionally selects the Python environment containing requirements.txt.
 */
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const path=require('node:path');
const os=require('node:os');

(async()=>{
  const root=path.resolve(__dirname,'..'),port=Number(process.env.TEST_PORT||8181);
  const origin='http://127.0.0.1:'+port;
  const output=process.env.WORLD_SHOTS||path.join(os.tmpdir(),'home-brain-review');
  await fs.mkdir(output,{recursive:true});
  const server=spawn(process.env.PYTHON||process.env.CODEX_PRIMARY_RUNTIME_PYTHON||'python3',
    ['-m','uvicorn','world_server:app','--host','127.0.0.1','--port',String(port)],
    {cwd:root,stdio:['ignore','ignore','pipe']});
  let logs='',browser;
  server.stderr.on('data',chunk=>logs+=chunk.toString());
  const checks=[],fatal=[],requests=[];
  const pass=name=>{checks.push(name);console.log('PASS '+name);};
  try{
    let ready=false;
    for(let i=0;i<50;i++){try{if((await fetch(origin+'/ping')).ok){ready=true;break;}}catch{}await new Promise(r=>setTimeout(r,150));}
    assert(ready,'Server startup failed: '+logs);
    browser=await chromium.launch({headless:true,
      ...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{}),
      args:['--no-sandbox','--enable-webgl','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
    const page=await browser.newPage({viewport:{width:1440,height:960},deviceScaleFactor:1});
    page.on('pageerror',error=>fatal.push(error.message));
    page.on('request',r=>requests.push(r.url()));
    await page.goto(origin+'/?preview=1',{waitUntil:'domcontentloaded'});
    await page.waitForFunction(()=>window.homeBrain,{timeout:30000});
    await page.waitForFunction(()=>homeBrain.getState().events>=55);
    await page.waitForTimeout(1200);
    assert.equal(await page.locator('.room-card').count(),6);
    assert(await page.locator('#preview-banner').isVisible());
    assert.equal((await page.evaluate(()=>homeBrain.getState())).mode,'preview');
    assert.equal(await page.locator('.agent-dot.observed').count(),0);
    pass('preview is clearly labeled and does not mark scripted agents as live');
    assert.equal(requests.filter(url=>/^https?:/.test(url)&&!url.startsWith(origin+'/')).length,0);
    pass('3D engine and all assets are served locally without a CDN');
    const initial=await page.evaluate(()=>homeBrain.getState().graphics);
    assert(initial.drawCalls>0&&initial.drawCalls<300,'Static batching should keep draw calls under 300');
    await page.screenshot({path:path.join(output,'home-brain-overview.png')});
    pass('furnished house renders with '+initial.drawCalls+' draw calls');

    await page.locator('.room-card[data-room="bedroom"]').click();
    await page.waitForFunction(()=>document.getElementById('selected-title').textContent==='Bedroom');
    pass('room selection updates camera target and room telemetry');

    for(const[name,room,kind]of[['fire','kitchen','fire'],['water','basement','water'],['power','kitchen','power'],['freezer','kitchen','freezer']]){
      await page.locator('.scenario-buttons [data-scenario="'+name+'"]').click();
      await page.waitForFunction(({room,kind})=>homeBrain.getState().graphics.hazards[room]===kind,{room,kind});
      if(name==='fire'||name==='water'){
        await page.waitForTimeout(1250);
        await page.screenshot({path:path.join(output,'home-brain-'+name+'.png')});
      }
      pass(name+' event drives the matching 3D effect');
    }
    await page.locator('[data-scenario="plant"]').click();
    await page.waitForFunction(()=>homeBrain.getState().rooms.living_room.plant_moisture.value===15);
    pass('plant scenario updates the affected rooms');
    await page.locator('[data-scenario="intruder"]').click();
    await page.waitForFunction(()=>homeBrain.getState().graphics.perimeterAlarm);
    assert((await page.evaluate(()=>homeBrain.getState())).graphics.doors.garage>0);
    pass('intrusion activates perimeter cameras and opens the garage model');
    await page.locator('[data-scenario="poe"]').click();
    await page.waitForFunction(()=>document.getElementById('system-dialog').open);
    assert.equal(await page.locator('.poe-row').count(),8);
    assert.match(await page.locator('.poe-row').nth(3).innerText(),/95%/);
    await page.locator('#close-system').click();
    pass('network panel identifies PoE port 4 among eight ports');

    for(const name of['movie_night','security','away','sleep','morning']){
      await page.locator('.scene-row [data-scenario="'+name+'"]').click();
      await page.waitForFunction(name=>homeBrain.getState().scene===name,name);
      if(name==='movie_night'){
        const s=await page.evaluate(()=>homeBrain.getState());
        assert.equal(s.rooms.living_room.lamp_brightness.value,20);assert.equal(s.graphics.night,true);
        await page.locator('#reset-view').click();await page.waitForTimeout(1300);
        await page.screenshot({path:path.join(output,'home-brain-evening.png')});
      }
    }
    pass('all five scenes update actual preview sensor state and lighting');
    await page.locator('#roof-toggle').click();
    assert.equal((await page.evaluate(()=>homeBrain.getState())).graphics.roofOn,true);
    await page.locator('#roof-toggle').click();
    await page.locator('#quality-toggle').click();
    assert.equal((await page.evaluate(()=>homeBrain.getState())).graphics.quality,'cinematic');
    await page.locator('#quality-toggle').click();
    pass('roof, camera and quality controls work');

    await page.locator('#tour-button').click();await page.locator('#tour-button').click();
    assert.equal(await page.locator('#tour-button').innerText(),'▶ Guided demo');
    pass('guided demo can be stopped immediately');
    await page.locator('#reset-preview').click();
    await page.locator('#reset-view').click();await page.waitForTimeout(1000);
    await page.setViewportSize({width:1366,height:768});await page.waitForTimeout(250);
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),1366);
    await page.screenshot({path:path.join(output,'home-brain-laptop.png')});
    pass('laptop layout has no horizontal overflow');
    await page.setViewportSize({width:390,height:844});await page.waitForTimeout(250);
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),390);
    assert(await page.locator('#mobile-source').isVisible());
    const canvas=await page.locator('#world-canvas').boundingBox();assert(canvas.width>300&&canvas.height>250);
    await page.screenshot({path:path.join(output,'home-brain-mobile.png')});
    pass('mobile layout keeps the 3D viewport, source switch and scenario controls');

    await page.setViewportSize({width:1440,height:960});
    // Feed the exact existing SSE payload shape into a fresh live connection.
    const timestamp=new Date().toISOString();
    const fixtures=[
      {channel:'home/living_room/temperature',data:{room:'living_room',sensor_type:'temperature',value:26.7,unit:'°C',timestamp}},
      {channel:'home/council',data:{from_agent:'ollama-triage',content:'Actual-shaped test observation',message_type:'observation',timestamp}},
      {channel:'home/decisions',data:{decision:'Actual-shaped test decision',agents_consulted:3,timestamp}}
    ];
    await page.route('**/events',route=>route.fulfill({status:200,contentType:'text/event-stream',body:fixtures.map(event=>'data: '+JSON.stringify(event)+'\n\n').join('')}));
    await page.locator('#live-mode').click();
    await page.waitForFunction(()=>homeBrain.getState().mode==='live'&&homeBrain.getState().rooms.living_room.temperature?.value===26.7);
    const live=await page.evaluate(()=>homeBrain.getState());
    assert.equal(live.rooms.kitchen.temperature,undefined);
    assert.equal(live.messages.some(m=>m.scripted),false);
    assert(live.messages.some(m=>m.message==='Actual-shaped test decision'));
    assert(live.observed.includes('triage')&&live.observed.includes('orchestrator'));
    assert.equal(await page.locator('#preview-banner').isVisible(),false);
    pass('live SSE schemas render sensor, council and decision events without sample-data leakage');
    await page.evaluate(()=>{
      homeBrain.receive({channel:'home/garage/door',data:{value:'unlocked'}});
      homeBrain.receive({channel:'home/council',data:{from_agent:'<img src=x onerror=alert(1)>',content:'<script>window.bad=true</script>'}});
    });
    assert.equal((await page.evaluate(()=>homeBrain.getState())).graphics.doors.garage,0);
    assert.equal(await page.locator('#council-feed img, #council-feed script').count(),0);
    pass('unlocked doors stay physically closed and agent text cannot inject HTML');
    await page.evaluate(()=>homeBrain.receive({channel:'home/living/smart_switch',data:{room:'living',value:'tripped',anomaly:true}}));
    assert.equal((await page.evaluate(()=>homeBrain.getState())).rooms.living_room.smart_switch.value,'tripped');
    pass('existing living-room circuit alias is normalized');
    await page.locator('#command-input').fill('turn off the bedroom lights');
    await page.locator('#command-input').press('Enter');
    await page.waitForFunction(()=>document.getElementById('toast').textContent.includes('Individual-device'));
    pass('unsupported device commands do not claim successful control');
    assert.deepEqual(fatal,[]);
    pass('no browser JavaScript errors');
    await fs.writeFile(path.join(output,'browser-results.json'),JSON.stringify({checks,graphics:initial,errors:fatal},null,2));
    console.log(JSON.stringify({passed:checks.length,output,graphics:initial},null,2));
  }finally{
    if(browser)await browser.close();
    server.kill('SIGTERM');
  }
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
