/* Capture the running application's labeled Visual Preview. No AI or messages
 * are sent. Run npm run screenshots after installing the dev dependencies.
 */
const {chromium}=require('playwright');
const {spawn,execFileSync}=require('node:child_process');
const fs=require('node:fs/promises');
const path=require('node:path');
const crypto=require('node:crypto');
const assert=require('node:assert/strict');

(async()=>{
  const root=path.resolve(__dirname,'..'),port=Number(process.env.TEST_PORT||8183);
  const origin='http://127.0.0.1:'+port;
  const output=process.env.WORLD_SHOTS||path.join(root,'docs','screenshots');
  await fs.mkdir(output,{recursive:true});
  const server=spawn(process.env.PYTHON||process.env.CODEX_PRIMARY_RUNTIME_PYTHON||'python3',
    ['-m','uvicorn','world_server:app','--host','127.0.0.1','--port',String(port)],
    {cwd:root,stdio:['ignore','ignore','pipe']});
  let logs='',browser;const errors=[],requests=[],captures=[];
  server.stderr.on('data',chunk=>logs+=chunk.toString());
  try{
    let ready=false;
    for(let i=0;i<50;i++){
      try{if((await fetch(origin+'/ping')).ok){ready=true;break;}}catch{}
      await new Promise(resolve=>setTimeout(resolve,150));
    }
    assert(ready,'World server did not start: '+logs);
    browser=await chromium.launch({headless:true,
      ...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{}),
      args:['--no-sandbox','--enable-webgl','--use-gl=angle','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
    const page=await browser.newPage({viewport:{width:1600,height:1000},deviceScaleFactor:1,reducedMotion:'reduce'});
    page.on('pageerror',error=>errors.push(error.message));
    page.on('request',request=>requests.push({url:request.url(),method:request.method()}));
    await page.goto(origin+'/?preview=1',{waitUntil:'domcontentloaded'});
    await page.waitForFunction(()=>window.homeBrain&&homeBrain.getState().events>=55);
    async function capture(file,description,selector=null){
      await page.locator('#toast').waitFor({state:'hidden',timeout:15000});
      await page.waitForTimeout(1200);
      assert.equal((await page.evaluate(()=>homeBrain.getState())).mode,'preview');
      assert(await page.locator('#preview-banner').isVisible());
      if(selector)await page.locator(selector).screenshot({path:path.join(output,file)});
      else await page.screenshot({path:path.join(output,file)});
      captures.push({file,description,mode:'visual-preview',telemetry:'sample',council:'scripted',framing:selector||'viewport'});
      console.log('Captured '+file);
    }
    await page.locator('#world-canvas').hover();await page.mouse.wheel(0,-200);
    await capture('overview.png','Whole-home architectural cutaway with room telemetry and energy panel.');
    await page.locator('[data-scenario="movie_night"]').click();
    await page.locator('#reset-view').click();
    await capture('movie-night.png','Movie Night scene: evening lighting and sample AC/lamp states.');
    await page.locator('[data-scenario="fire"]').click();
    await page.waitForFunction(()=>homeBrain.getState().graphics.hazards.kitchen==='fire');
    await capture('fire-response.png','Kitchen fire visualization with scripted preview council responses.');
    await page.locator('[data-scenario="water"]').click();
    await page.waitForFunction(()=>homeBrain.getState().graphics.hazards.basement==='water');
    await capture('water-leak.png','Basement leak visualization with sample humidity and water readings.');
    await page.locator('[data-scenario="poe"]').click();
    await page.waitForFunction(()=>document.getElementById('system-dialog').open);
    await capture('network-health.png','Eight-port network panel showing the simulated overload on port 4.','#system-dialog');
    await page.locator('#close-system').click();
    await page.locator('#reset-preview').click();
    await page.locator('#reset-view').click();
    await page.setViewportSize({width:390,height:844});
    await capture('mobile.png','Responsive dashboard on a narrow mobile viewport.');
    assert.equal(requests.filter(r=>r.method==='POST').length,0,'Preview must not send commands');
    assert.equal(requests.filter(r=>/^https?:/.test(r.url)&&!r.url.startsWith(origin+'/')).length,0);
    assert.deepEqual(errors,[]);
    const appFiles={};
    for(const name of ['static/world.html','static/world.css','static/world.js','static/world-model.js']){
      appFiles[name]=crypto.createHash('sha256').update(await fs.readFile(path.join(root,name))).digest('hex');
    }
    const manifest={capture_type:'Browser screenshots of the running application',
      mode:'visual-preview',telemetry:'sample',council:'scripted',live_provider_or_whatsapp_evidence:false,
      graphics:'Software WebGL; frame rates in images are not Mac benchmarks',
      browser:browser.version(),source_base_commit:execFileSync('git',['rev-parse','HEAD'],{cwd:root,encoding:'utf8'}).trim(),
      app_sha256:appFiles,captures,errors};
    await fs.writeFile(path.join(output,'capture-manifest.json'),JSON.stringify(manifest,null,2)+'\n');
    console.log('Saved '+captures.length+' screenshots with provenance.');
  }finally{
    if(browser)await browser.close();
    server.kill('SIGTERM');
  }
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
