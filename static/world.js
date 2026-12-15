import {createWorld,ROOM_DEFS} from './world-model.js';

const $=id=>document.getElementById(id);
const escape=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const title=value=>String(value??'').replace(/_/g,' ').replace(/\b\w/g,c=>c.toUpperCase());
const isRoom=id=>Object.prototype.hasOwnProperty.call(ROOM_DEFS,id);
const finite=value=>value!==null&&value!==''&&value!==undefined&&Number.isFinite(Number(value))?Number(value):null;
const format=(value,digits=1)=>finite(value)===null?'—':Number(value).toFixed(digits);
const AGENTS=[
  {id:'triage',label:'Local triage',short:'NT',match:/triage|ollama|nemotron-mini/},
  {id:'gpt',label:'GPT behavioral analyst',short:'GP',match:/gpt|chatgpt|openai/},
  {id:'nvidia',label:'NVIDIA systems analyst',short:'NV',match:/nvidia|nemotron/},
  {id:'muse',label:'Muse automation agent',short:'MU',match:/muse/},
  {id:'analyst',label:'Deep event analyst',short:'GE',match:/cloud.?analyst|gemini|deep.?analyst/},
  {id:'fast',label:'Fast second opinion',short:'FA',match:/fast/},
  {id:'vision',label:'Vision verifier',short:'VI',match:/vision|camera/},
  {id:'orchestrator',label:'Orchestrator',short:'OR',match:/orchestrator|claude|home.?brain/}
];
const ALIASES={living:'living_room',livingroom:'living_room',perimeter:'compound',garden:'compound'};
const SENSOR_ALIASES={water_leak:'water',door_status:'door',smart_switch_status:'smart_switch',ambient_light_lux:'light_lux',electric_field_perimeter:'electric_field',energy_kwh:'total_kwh'};
const SCENARIOS=['fire','intruder','water','power','plant','freezer','poe','movie_night','security','away','sleep','morning'];
const state={rooms:Object.create(null),poe:Array(8).fill(null),energy:null,bill:null,scene:null,pet:null,events:0,lastEvent:0,messages:[],observed:new Set(),alerts:Object.create(null)};
for(const id of Object.keys(ROOM_DEFS))state.rooms[id]=Object.create(null);
let mode='live',selected='living_room',source=null,sourceGeneration=0,dirty=true,model=null,previewTimer=null,previewEpoch=0,tourTimer=null,tourRunning=false,tourGeneration=0,toastTimer=null,requestBusy=false;
const roomCards={},roomLabels={},agentDots={},powerHistory=[],scheduled=new Set();
let lastRenderAt=0,lastFps=-1,lastSceneApplied=null;

for(const[id,r]of Object.entries(ROOM_DEFS)){
  const card=document.createElement('button');card.className='room-card';card.dataset.room=id;card.title='Focus '+r.name;
  card.innerHTML='<span class="room-icon">'+r.icon+'</span><span class="room-card-info"><span class="room-card-name">'+r.name+'</span><span class="room-card-summary">Awaiting telemetry</span></span><span class="room-reading"><span class="room-card-temp">—</span><i class="room-state-dot"></i></span>';
  card.addEventListener('click',()=>selectRoom(id));$('room-list').appendChild(card);roomCards[id]=card;
  const label=document.createElement('button');label.className='room-label';label.dataset.room=id;
  label.innerHTML='<i class="label-dot"></i><span>'+r.name+'</span><span class="label-temperature">—</span>';
  label.addEventListener('click',()=>selectRoom(id));$('room-labels').appendChild(label);roomLabels[id]=label;
}
for(const a of AGENTS){const el=document.createElement('span');el.className='agent-dot';el.textContent=a.short;el.title=a.label+' · no message observed';$('agent-roster').appendChild(el);agentDots[a.id]=el;}

function selectRoom(id,move=true){if(!isRoom(id))return;selected=id;dirty=true;if(move&&model)model.focus(id);}
function toast(message,error=false,duration=4500){$('toast').textContent=message;$('toast').classList.toggle('error',error);$('toast').hidden=false;clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('toast').hidden=true,duration);}
function connection(text,kind=''){$('connection-text').textContent=text;$('connection').className='connection '+kind;}
function value(id,key){return state.rooms[id]?.[key]?.value;}
function roomAlert(id){return Object.values(state.rooms[id]).some(s=>s.anomaly)||!!(state.alerts[id]&&Date.now()-state.alerts[id].at<45000);}
function sensor(room,sensorType,val,unit='',anomaly=false,detail=''){
  const timestamp=new Date().toISOString();
  handleEvent({channel:'home/'+room+'/'+sensorType,data:{room,sensor_type:sensorType,value:val,unit,anomaly,anomaly_detail:detail,timestamp}});
}
function handleEvent(payload){
  if(!payload||typeof payload!=='object'||typeof payload.channel!=='string'||!payload.data||typeof payload.data!=='object')return;
  const {channel,data}=payload;if(!channel.startsWith('home/'))return;
  state.events++;state.lastEvent=Date.now();dirty=true;
  if(channel==='home/council'||channel==='home/decisions'){addCouncil(data,channel==='home/decisions');return;}
  if(channel==='home/alerts'){
    const id=ALIASES[data.room]||data.room;
    if(isRoom(id))state.alerts[id]={at:Date.now(),category:data.category,description:data.description};
    toast((data.severity||'Alert')+' · '+(ROOM_DEFS[id]?.name||data.room||'Home')+' · '+String(data.description||data.category||'Sensor anomaly').slice(0,180),true,7000);return;
  }
  const parts=channel.split('/');
  let room=String(data.room||parts[1]||''),key=String(data.sensor_type||parts[2]||'');
  room=ALIASES[room]||room;key=SENSOR_ALIASES[key]||key;
  if(key==='active_scene'){state.scene=String(data.value);applyScene();return;}
  if(room==='energy'){
    if(key==='total_kwh')state.energy=finite(data.value);
    if(key==='bill_estimate')state.bill=finite(data.value);
    return;
  }
  if(room==='network'){
    const m=/^poe_(?:port_)?([1-8])$/.exec(key);
    if(m){state.poe[Number(m[1])-1]=finite(data.value);model?.setNetwork(state.poe);}
    return;
  }
  if(key==='pet_location'){const target=ALIASES[String(data.value)]||String(data.value);if(isRoom(target)){state.pet=target;model?.setSensor(room,key,target);}return;}
  if(!isRoom(room)||!key||key==='__proto__'||key==='constructor'||key==='prototype')return;
  const sourceTime=Date.parse(data.timestamp||data._ts||'');
  const previous=state.rooms[room][key];
  if(previous&&Number.isFinite(sourceTime)&&Number.isFinite(previous.sourceTime)&&sourceTime<previous.sourceTime)return;
  state.rooms[room][key]={value:data.value,unit:String(data.unit||''),anomaly:data.anomaly===true,detail:String(data.anomaly_detail||''),at:Date.now(),sourceTime};
  model?.setSensor(room,key,data.value,data.anomaly===true);
}
function addCouncil(data,isDecision=false,scripted=false){
  const from=String(data.from_agent||data.source_agent||data.agent||(isDecision?'Orchestrator':'Council'));
  const message=String(data.content||data.decision||data.message||'');if(!message)return;
  const kind=isDecision?'decision':String(data.message_type||data.type||'observation');
  const ts=typeof data.ts==='number'?data.ts*1000:Date.parse(data.timestamp||data._ts||'')||Date.now();
  const key=from+'|'+kind+'|'+message+'|'+Math.floor(ts/1000);
  if(state.messages.some(m=>m.key===key))return;
  state.messages.unshift({key,from,message:message.slice(0,3000),kind,ts,scripted});state.messages=state.messages.slice(0,40);
  if(!scripted){const a=AGENTS.find(a=>a.match.test(from.toLowerCase()));if(a)state.observed.add(a.id);}
  renderCouncil();dirty=true;
}
function renderCouncil(){
  const el=$('council-feed');
  if(!state.messages.length){el.innerHTML='<div class="feed-empty"><span>◇</span><strong>'+(mode==='preview'?'A walkthrough, ready to run':'Listening for the council')+'</strong><p>'+(mode==='preview'?'Choose an event or run Guided demo. Responses here will be explicitly scripted.':'Agent observations and decisions appear here as they arrive.')+'</p></div>';return;}
  const fragment=document.createDocumentFragment();
  for(const m of state.messages){
    const entry=document.createElement('article');entry.className='council-message'+(m.kind==='decision'||m.kind==='action'?' decision':'');
    const head=document.createElement('div');head.className='message-head';
    const name=document.createElement('strong');name.textContent=m.from;
    const time=document.createElement('time');time.textContent=new Date(m.ts).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'});head.append(name,time);
    const kind=document.createElement('div');kind.className='message-type';kind.textContent=m.scripted?'SCRIPTED PREVIEW · '+m.kind:m.kind;
    const p=document.createElement('p');p.textContent=m.message;entry.append(head,kind,p);fragment.appendChild(entry);
  }
  el.replaceChildren(fragment);
}
function detail(label,text,anomaly=false){return'<div class="detail-row"><span>'+escape(label)+'</span><span class="'+(anomaly?'danger':'')+'">'+escape(text)+'</span></div>';}
function render(){
  const now=Date.now();
  for(const[id,r]of Object.entries(ROOM_DEFS)){
    const s=state.rooms[id],hasData=Object.keys(s).length>0,alert=roomAlert(id),card=roomCards[id],temp=finite(value(id,'temperature'));
    card.classList.toggle('selected',id===selected);card.classList.toggle('alert',alert);card.setAttribute('aria-pressed',String(id===selected));
    card.querySelector('.room-card-temp').textContent=temp===null?'—':temp.toFixed(1)+'°';
    const anomalies=Object.entries(s).filter(([,v])=>v.anomaly);
    card.querySelector('.room-card-summary').textContent=anomalies.length?title(anomalies[0][0])+' · attention':alert?'Council alert':hasData?(id==='compound'?'Perimeter & garden':format(value(id,'power_watts'),0)+' W · '+(value(id,'ac_status')==='on'?'Cooling':'Monitoring')):'Awaiting telemetry';
    card.querySelector('.room-state-dot').className='room-state-dot '+(alert?'alert':hasData?'healthy':'');
    const label=roomLabels[id];label.classList.toggle('selected',id===selected);label.classList.toggle('alert',alert);
    label.querySelector('.label-temperature').textContent=temp===null?'—':temp.toFixed(1)+'°';
  }
  const r=ROOM_DEFS[selected],s=state.rooms[selected],alert=roomAlert(selected);
  $('selected-title').textContent=r.name;$('selected-subtitle').textContent=r.description;
  $('room-health').textContent=alert?'Attention':Object.keys(s).length?'Monitoring':'Waiting';$('room-health').classList.toggle('alert',alert);
  $('selected-temp').innerHTML=format(value(selected,'temperature'))+'<small>°C</small>';
  $('selected-humidity').innerHTML=format(value(selected,'humidity'),0)+'<small>%</small>';
  const keys=selected==='compound'?['electric_field','lamp_brightness','door','light_lux','motion']:selected==='kitchen'?['power_watts','freezer_temp','smart_switch','smoke','ac_status']:selected==='basement'?['water','humidity','smart_switch','power_watts']:selected==='bedroom'?['ac_status','lamp_brightness','plant_moisture','smart_switch']:selected==='garage'?['door','motion','power_watts','smart_switch']:['ac_status','power_watts','plant_moisture','door','lamp_brightness'];
  const labels={electric_field:'Electric perimeter',lamp_brightness:'Light level',door:'Door / lock',light_lux:'Ambient light',motion:'Motion',power_watts:'Circuit draw',freezer_temp:'Freezer',smart_switch:'Room circuit',smoke:'Smoke sensor',ac_status:'Climate control',water:'Floor leak sensor',humidity:'Utility humidity',plant_moisture:'Soil moisture'};
  $('selected-details').innerHTML=keys.map(k=>{const v=s[k];return detail(labels[k]||title(k),!v?'Awaiting data':k==='ac_status'?(v.value==='on'?'Cooling active':'Standby'):typeof v.value==='number'?format(v.value,k==='power_watts'||k==='lamp_brightness'?0:1)+(v.unit?' '+v.unit:''):title(v.value),v?.anomaly);}).join('');
  const field=value('compound','electric_field');$('perimeter-status').textContent=field===undefined?'Awaiting data':field==='disturbed'?'Disturbance':'Monitored';$('perimeter-status').classList.toggle('danger',field==='disturbed');
  $('pet-location').textContent=state.pet?ROOM_DEFS[state.pet].name:'Awaiting data';
  $('active-scene').textContent=state.scene?title(state.scene):'Awaiting data';$('event-count').textContent=state.events.toLocaleString();
  $('energy-kwh').textContent=state.energy===null?'—':state.energy.toFixed(4);$('energy-bill').textContent=state.bill===null?'— estimated':'$'+state.bill.toFixed(4)+' estimated';
  const watts=Object.values(state.rooms).map(s=>finite(s.power_watts?.value)).filter(v=>v!==null);
  const total=watts.reduce((a,b)=>a+b,0);$('current-power').textContent=watts.length?Math.round(total).toLocaleString()+' W':'— W';
  if(watts.length&&now-lastRenderAt>950){powerHistory.push(total);if(powerHistory.length>45)powerHistory.shift();lastRenderAt=now;}
  if(powerHistory.length>1){const max=Math.max(100,...powerHistory)*1.1;const points=powerHistory.map((w,i)=>[i/(powerHistory.length-1)*240,31-w/max*27]);const path='M'+points.map(p=>p.join(',')).join(' L');$('power-line').setAttribute('d',path);$('power-area').setAttribute('d',path+' L240,34 L0,34 Z');}else{$('power-line').removeAttribute('d');$('power-area').removeAttribute('d');}
  $('agents-observed').textContent=mode==='preview'?'SCRIPTED PREVIEW':state.observed.size+' / 8 OBSERVED';
  for(const a of AGENTS){agentDots[a.id].classList.toggle('observed',state.observed.has(a.id));agentDots[a.id].title=a.label+' · '+(state.observed.has(a.id)?'message observed':'no live message observed');}
  document.querySelectorAll('.scene-row button').forEach(b=>b.classList.toggle('active',b.dataset.scenario===state.scene));
  renderSystem();dirty=false;
}
function renderSystem(){
  $('system-dialog').querySelector('.dialog-note').textContent=mode==='preview'?'VISUAL PREVIEW · sample telemetry. This panel illustrates simulated PoE and circuit states.':'The real-time bridge carries sensor readings, council observations and final decisions over Server-Sent Events.';
  $('poe-grid').innerHTML=state.poe.map((load,i)=>'<div class="poe-row"><span>Port '+(i+1)+'</span><div class="poe-track"><div class="poe-fill '+(load>85?'critical':load>70?'warn':'')+'" style="width:'+(load===null?0:Math.max(0,Math.min(load,100)))+'%"></div></div><span>'+(load===null?'—':Math.round(load)+'%')+'</span></div>').join('');
  $('circuit-grid').innerHTML=Object.entries(ROOM_DEFS).filter(([id])=>id!=='compound').map(([id,r])=>detail(r.name,value(id,'smart_switch')===undefined?'Not received':title(value(id,'smart_switch')),value(id,'smart_switch')==='tripped')).join('');
}
function applyScene(){
  if(state.scene===lastSceneApplied)return;lastSceneApplied=state.scene;model?.setScene(state.scene);syncLightingButton();
}
function syncLightingButton(){if(!model)return;const night=model.getStats().night;$('lighting-toggle').innerHTML=(night?'☾ <span>Evening</span>':'☀ <span>Daylight</span>');}
function resetData(){
  for(const id of Object.keys(ROOM_DEFS))state.rooms[id]=Object.create(null);
  Object.assign(state,{poe:Array(8).fill(null),energy:null,bill:null,scene:null,pet:null,events:0,lastEvent:0,messages:[],alerts:Object.create(null)});
  state.observed.clear();powerHistory.length=0;lastSceneApplied=null;model?.reset();renderCouncil();dirty=true;syncLightingButton();
}
function startLive(){
  const generation=++sourceGeneration;source=new EventSource('/events');
  source.onopen=()=>{if(mode==='live'&&generation===sourceGeneration)connection('Connected · waiting for data');};
  source.onmessage=event=>{if(mode!=='live'||generation!==sourceGeneration)return;try{handleEvent(JSON.parse(event.data));connection('Live sensor stream','live');}catch{toast('A malformed event was ignored. The stream is still listening.',true);}};
  source.addEventListener('status',event=>{if(mode!=='live'||generation!==sourceGeneration)return;try{const data=JSON.parse(event.data);connection(data.status==='connected'?'Connected · waiting for data':'Redis unavailable',data.status==='connected'?'':'error');}catch{}});
  source.onerror=()=>{if(mode==='live'&&generation===sourceGeneration)connection('Reconnecting to home','error');};
  fetch('/messages').then(r=>r.ok?r.json():[]).then(messages=>{if(mode==='live'&&generation===sourceGeneration&&Array.isArray(messages))messages.slice(-20).forEach(m=>addCouncil(m,m.type==='decision'));}).catch(()=>{});
}
function later(fn,ms){
  const epoch=previewEpoch;
  const timer=setTimeout(()=>{scheduled.delete(timer);if(mode==='preview'&&epoch===previewEpoch)fn();},ms);scheduled.add(timer);
}
function sampleBaseline(clear=true){
  previewEpoch++;scheduled.forEach(clearTimeout);scheduled.clear();if(clear)resetData();
  const temps={living_room:22.4,kitchen:24.1,bedroom:20.8,basement:17.3,garage:19.6,compound:23.2};
  const humidities={living_room:48,kitchen:54,bedroom:45,basement:60,garage:42,compound:51};
  const powers={living_room:135,kitchen:430,bedroom:48,basement:24,garage:65};
  for(const id of Object.keys(ROOM_DEFS)){
    sensor(id,'temperature',temps[id],'°C');sensor(id,'humidity',humidities[id],'%');
    if(powers[id]!=null){sensor(id,'power_watts',powers[id],'W');sensor(id,'smart_switch','on','state');}
    sensor(id,'door','locked','state');
  }
  for(const id of['living_room','kitchen','bedroom']){sensor(id,'ac_status',id==='living_room'?'on':'off','state');sensor(id,'lamp_brightness',75,'%');sensor(id,'plant_moisture',64,'%');}
  sensor('kitchen','freezer_temp',-18.1,'°C');sensor('kitchen','smoke','clear');
  sensor('basement','water','dry');sensor('compound','electric_field','normal');sensor('compound','light_lux',640,'lux');sensor('compound','lamp_brightness',20,'%');
  sensor('living_room','pet_location','living_room','room');sensor('scenes','active_scene','normal');
  sensor('energy','total_kwh',.1846,'kWh');sensor('energy','bill_estimate',.0222,'USD');
  [24,38,31,46,28,19,42,36].forEach((n,i)=>sensor('network','poe_port_'+(i+1),n,'%'));
}
function startPreview(){
  sampleBaseline();connection('Visual preview · sample data');
  let ticks=0;previewTimer=setInterval(()=>{
    if(mode!=='preview')return;ticks++;
    for(const[id,r]of Object.entries(ROOM_DEFS)){
      if(!roomAlert(id)&&finite(value(id,'temperature'))!==null)sensor(id,'temperature',Number((Number(value(id,'temperature'))+Math.sin(ticks*.8+r.x)*.035).toFixed(2)),'°C');
    }
    if(ticks%8===0){const rooms=['living_room','kitchen','bedroom','compound'];const id=rooms[(ticks/8)%4];sensor(id,'pet_location',id,'room');}
    const watts=Object.values(state.rooms).reduce((sum,s)=>sum+(finite(s.power_watts?.value)||0),0);
    state.energy=(state.energy||0)+watts*2/3600000;state.bill=state.energy*.12;dirty=true;
  },2000);
}
function setMode(next){
  if(next!==mode||!source&&!previewTimer){
    stopTour();sourceGeneration++;source?.close();source=null;clearInterval(previewTimer);previewTimer=null;previewEpoch++;scheduled.forEach(clearTimeout);scheduled.clear();mode=next;resetData();
    document.body.classList.toggle('preview',mode==='preview');$('preview-banner').hidden=mode!=='preview';
    $('live-mode').classList.toggle('active',mode==='live');$('preview-mode').classList.toggle('active',mode==='preview');
    $('reset-preview').disabled=mode!=='preview';$('mobile-source').textContent=mode==='preview'?'Go live':'Preview';$('source-description').textContent=mode==='preview'?'Sample telemetry · no live agent inference':'Redis events · real agent responses';
    if(mode==='preview')startPreview();else startLive();
  }
}
const PREVIEW_RESPONSES={
  fire:['Kitchen smoke and a rapid temperature rise have been detected.','Example action: alert the owner, identify the affected circuit, and request human assessment.'],
  intruder:['Electric field disturbance followed by motion at the compound.','Example action: illuminate the perimeter, request camera verification, and notify the owner.'],
  water:['The basement floor sensor reports a leak and rising humidity.','Example action: identify the water source and notify the owner to inspect the utility area.'],
  power:['Kitchen circuit draw exceeds the configured threshold.','Example action: flag the overloaded circuit and request an appliance load inspection.'],
  plant:['Living room soil moisture is below the demonstration threshold.','Example action: send a watering reminder with the plant location.'],
  freezer:['The freezer reading is warmer than the configured threshold.','Example action: flag the freezer circuit and ask the owner to inspect the appliance.'],
  poe:['The network switch reports an overload on PoE port 4.','Example action: identify port 4 and recommend checking its connected device.']
};
function previewScenario(name){
  if(!SCENARIOS.includes(name))return;
  if(['fire','intruder','water','power','plant','freezer','poe'].includes(name)){
    sampleBaseline();const target={fire:'kitchen',intruder:'compound',water:'basement',power:'kitchen',plant:'living_room',freezer:'kitchen',poe:'garage'}[name];
    selectRoom(target);
    const scenarios={
      fire:()=>{sensor('kitchen','temperature',62.5,'°C',true);sensor('kitchen','smoke','detected','event',true);sensor('kitchen','power_watts',3100,'W',true);},
      intruder:()=>{sensor('compound','electric_field','disturbed','event',true);sensor('compound','motion','detected','event',true);sensor('garage','door','open','state',true);sensor('compound','lamp_brightness',100,'%');model.setNight(true);syncLightingButton();},
      water:()=>{sensor('basement','water','leak_detected','event',true);sensor('basement','humidity',88,'% ',true);},
      power:()=>{sensor('kitchen','power_watts',3800,'W',true);sensor('kitchen','smoke','trace','event',true);sensor('kitchen','smart_switch','tripped','state',true);},
      plant:()=>{sensor('living_room','plant_moisture',15,'%',true);sensor('bedroom','plant_moisture',18,'%',true);},
      freezer:()=>{sensor('kitchen','freezer_temp',4.5,'°C',true);sensor('kitchen','smart_switch','tripped','state',true);},
      poe:()=>{sensor('network','poe_port_4',95,'%',true);renderSystem();$('system-dialog').showModal();}
    };scenarios[name]();
    const response=PREVIEW_RESPONSES[name];addCouncil({from_agent:'Example triage',content:response[0],message_type:'observation'},false,true);
    later(()=>addCouncil({from_agent:'Example orchestrator',content:response[1],message_type:'decision'},true,true),2200);
    toast('Visual preview · '+title(name)+' · sample event, scripted council');
  }else{
    sampleBaseline();sensor('scenes','active_scene',name);
    if(name==='movie_night'){sensor('living_room','lamp_brightness',20,'%');sensor('living_room','ac_status','on');selectRoom('living_room');}
    if(name==='security'){sensor('compound','lamp_brightness',100,'%');sensor('compound','door','locked');selectRoom('compound');}
    if(name==='sleep'){sensor('living_room','lamp_brightness',0,'%');sensor('bedroom','lamp_brightness',10,'%');sensor('bedroom','ac_status','on');selectRoom('bedroom');}
    if(name==='away')for(const room of['living_room','kitchen','bedroom']){sensor(room,'lamp_brightness',0,'%');sensor(room,'ac_status','off');}
    if(name==='morning'){for(const room of['living_room','kitchen','bedroom'])sensor(room,'lamp_brightness',85,'%');model.home();}
    addCouncil({from_agent:'Scene preview',content:title(name)+' is illustrated using sample device states. No live command was sent.',message_type:'scene'},false,true);
    toast('Visual preview · '+title(name));
  }
}
async function inject(name){
  if(!SCENARIOS.includes(name))return false;
  if(mode==='preview'){previewScenario(name);return true;}
  if(requestBusy){toast('A scenario request is already running. Please wait.');return false;}
  requestBusy=true;const generation=sourceGeneration,controller=new AbortController();const timeout=setTimeout(()=>controller.abort(),15000);
  document.querySelectorAll('[data-scenario="'+name+'"]').forEach(b=>b.classList.add('pending'));
  toast('Sending '+title(name)+' to the simulator…');
  try{
    const response=await fetch('/inject/'+name,{method:'POST',signal:controller.signal});const data=await response.json();
    if(!response.ok||data.error||data.detail)throw new Error(data.detail||data.error||'HTTP '+response.status);
    if(generation===sourceGeneration&&mode==='live')toast('Scenario delivered. Watching the live sensor stream and council.');
    return true;
  }catch(error){if(generation===sourceGeneration&&mode==='live')toast('Could not inject the scenario. Check Redis and world_server.py. Visual preview is available for rehearsal.',true,7000);return false;}
  finally{clearTimeout(timeout);requestBusy=false;document.querySelectorAll('[data-scenario="'+name+'"]').forEach(b=>b.classList.remove('pending'));}
}
function stopTour(){tourRunning=false;tourGeneration++;clearTimeout(tourTimer);tourTimer=null;$('tour-button').textContent='▶ Guided demo';$('tour-button').classList.remove('running');}
async function startTour(){
  if(tourRunning){stopTour();return;}
  tourRunning=true;const generation=++tourGeneration;const sequence=['morning','movie_night','fire','water','intruder','poe'];
  $('tour-button').textContent='■ Stop demo';$('tour-button').classList.add('running');
  let index=0;
  async function step(){
    if(!tourRunning||generation!==tourGeneration)return;
    if($('system-dialog').open)$('system-dialog').close();
    if(index>=sequence.length){stopTour();toast('Walkthrough complete. Select any room to explore.');return;}
    const ok=await inject(sequence[index++]);
    if(!tourRunning||generation!==tourGeneration)return;
    if(!ok){stopTour();return;}
    tourTimer=setTimeout(step,mode==='preview'?9500:15000);
  }step();
}

document.querySelectorAll('[data-scenario]').forEach(b=>b.addEventListener('click',()=>{stopTour();inject(b.dataset.scenario);}));
$('live-mode').addEventListener('click',()=>setMode('live'));$('preview-mode').addEventListener('click',()=>setMode('preview'));
$('reset-preview').addEventListener('click',()=>{stopTour();sampleBaseline();model.home();syncLightingButton();toast('Sample home reset. No live system was changed.');});
$('tour-button').addEventListener('click',startTour);
$('system-button').addEventListener('click',()=>{renderSystem();$('system-dialog').showModal();});$('close-system').addEventListener('click',()=>$('system-dialog').close());
$('mobile-source').addEventListener('click',()=>setMode(mode==='live'?'preview':'live'));$('mobile-system').addEventListener('click',()=>{renderSystem();$('system-dialog').showModal();});
$('system-dialog').addEventListener('click',e=>{if(e.target===$('system-dialog')){const r=e.target.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)e.target.close();}});
$('reset-view').addEventListener('click',()=>model?.home());
$('roof-toggle').addEventListener('click',()=>{if(!model)return;const on=model.toggleRoof();$('roof-toggle').setAttribute('aria-pressed',String(on));$('roof-toggle').innerHTML='▱ <span>Roof '+(on?'on':'off')+'</span>';$('view-caption').textContent=on?'Exterior view':'Architectural cutaway';});
$('lighting-toggle').addEventListener('click',()=>{model?.toggleNight();syncLightingButton();});
$('quality-toggle').addEventListener('click',()=>{const q=model?.toggleQuality();$('quality-toggle').innerHTML='◈ <span>'+title(q||'balanced')+'</span>';});
$('fullscreen-toggle').addEventListener('click',async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen();}catch{toast('Fullscreen is unavailable in this browser.');}});
$('command-form').addEventListener('submit',event=>{
  event.preventDefault();const command=$('command-input').value.trim().toLowerCase();if(!command)return;
  const commands=[[/movie/,'movie_night'],[/security/,'security'],[/away/,'away'],[/sleep/,'sleep'],[/morning/,'morning'],[/fire/,'fire'],[/intrud/,'intruder'],[/water.*leak|leak/,'water'],[/power/,'power'],[/plant/,'plant'],[/freez/,'freezer'],[/poe|network/,'poe']];
  const match=commands.find(([pattern])=>pattern.test(command));
  if(match){stopTour();inject(match[1]);$('command-input').value='';}
  else toast('Try “Hey Jemm, movie night”, “security”, “sleep”, or another supported scene. Individual-device voice control is not connected here.');
});
try{
  model=createWorld($('world-canvas'),$('viewport'),selectRoom,(labels,fps)=>{
    for(const[id,p]of Object.entries(labels)){const el=roomLabels[id];el.hidden=!p.visible;el.style.left=p.x.toFixed(1)+'px';el.style.top=p.y.toFixed(1)+'px';}
    if(fps!==lastFps){$('fps').textContent=(fps||'—')+' fps';lastFps=fps;}
    $('loading').hidden=true;
  });
  // Diagnostics and deterministic event injection for browser smoke tests.
  window.homeBrain={receive:handleEvent,selectRoom,inject,getState:()=>({mode,selected,events:state.events,scene:state.scene,poe:state.poe.slice(),messages:state.messages.map(m=>({...m})),observed:[...state.observed],rooms:JSON.parse(JSON.stringify(state.rooms)),graphics:model.getStats()})};
  const params=new URLSearchParams(location.search);
  setMode(params.get('preview')==='1'?'preview':'live');selectRoom('living_room',false);render();
  if(params.get('tour')==='1'&&mode==='preview')startTour();
}catch(error){
  console.error('Home Brain renderer:',error);$('loading').hidden=false;$('loading').querySelector('strong').textContent='3D view could not start';$('loading').querySelector('span:last-child').textContent='Enable browser hardware acceleration and reload. '+error.message;
}
setInterval(()=>{
  if(dirty)render();
  if(!state.lastEvent){$('data-age').textContent='Waiting for telemetry';return;}
  const age=Math.floor((Date.now()-state.lastEvent)/1000);
  $('data-age').textContent=(mode==='preview'?'Sample update ':'Last event ')+(age<1?'just now':age+'s ago');
  if(mode==='live'&&age>20)connection('Stream idle · '+age+'s since data');
},250);
window.addEventListener('pagehide',()=>{source?.close();clearInterval(previewTimer);scheduled.forEach(clearTimeout);stopTour();model?.dispose();});
