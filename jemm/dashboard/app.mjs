import {CommandClient} from './api.mjs';
const $ = id => document.getElementById(id);
const client = new CommandClient();
let entries = [];
let busy = false;
$('today').textContent = new Intl.DateTimeFormat('en', {weekday:'short', month:'short', day:'numeric'}).format(new Date());

const deviceTabs = [...document.querySelectorAll('.device-tab')];
function selectDevice(name, moveFocus = false) {
  for (const tab of deviceTabs) {
    const selected = tab.dataset.device === name;
    tab.setAttribute('aria-selected', String(selected));
    tab.tabIndex = selected ? 0 : -1;
    $(tab.getAttribute('aria-controls')).hidden = !selected;
    if (selected && moveFocus) tab.focus();
  }
}
for (const [index, tab] of deviceTabs.entries()) {
  tab.addEventListener('click', () => selectDevice(tab.dataset.device));
  tab.addEventListener('keydown', event => {
    let next;
    if (event.key === 'ArrowRight') next = (index + 1) % deviceTabs.length;
    if (event.key === 'ArrowLeft') next = (index - 1 + deviceTabs.length) % deviceTabs.length;
    if (event.key === 'Home') next = 0;
    if (event.key === 'End') next = deviceTabs.length - 1;
    if (next !== undefined) { event.preventDefault(); selectDevice(deviceTabs[next].dataset.device, true); }
  });
}
$('humidifier-setup').addEventListener('click', () => $('humidifier-dialog').showModal());
$('close-humidifier').addEventListener('click', () => $('humidifier-dialog').close());

function connection(text, state) {
  $('connection-status').textContent = text;
  $('connection-check').dataset.state = state;
}
function feedback(text, error = false) {
  $('feedback').textContent = text;
  $('feedback').dataset.state = error ? 'error' : 'normal';
}
function setBusy(value) {
  busy = value;
  document.querySelector('.assistant-card').setAttribute('aria-busy', String(value));
  for (const control of document.querySelectorAll('#command-input, #send-button, .quick-action, #netflix-preset')) control.disabled = value;
  $('clear-activity').disabled = value || entries.length === 0;
  $('assistant-title').textContent = value ? 'Sending your request…' : 'Ready when you are.';
  $('assistant-description').textContent = value ? 'One request at a time. No automatic retries.' : 'Tell Jemm what you’d like to do.';
}
function renderActivity() {
  const list = $('activity-list');
  list.replaceChildren();
  $('activity-count').textContent = String(entries.length);
  $('clear-activity').disabled = busy || entries.length === 0;
  if (!entries.length) {
    const empty = document.createElement('div'); empty.className = 'empty-activity';
    const icon = document.createElement('span'); icon.textContent = '≋'; icon.setAttribute('aria-hidden','true');
    const copy = document.createElement('div');
    const title = document.createElement('strong'); title.textContent = 'A fresh start.';
    const text = document.createElement('p'); text.textContent = 'Your requests will show up here. Nothing runs until you send it.';
    copy.append(title,text); empty.append(icon,copy); list.append(empty); return;
  }
  for (const entry of entries) {
    const row = document.createElement('article'); row.className = 'activity-row'; row.dataset.state = entry.outcome;
    const icon = document.createElement('span'); icon.className = 'activity-icon'; icon.textContent = entry.outcome === 'accepted' ? '↗' : '·'; icon.setAttribute('aria-hidden','true');
    const copy = document.createElement('div');
    const title = document.createElement('h3'); title.textContent = entry.text;
    const message = document.createElement('p'); message.textContent = entry.message;
    copy.append(title,message);
    if (entry.data) {
      const details = document.createElement('details'); const summary = document.createElement('summary'); summary.textContent = 'Service reply';
      const raw = document.createElement('pre'); raw.textContent = JSON.stringify(entry.data,null,2);
      details.append(summary,raw); copy.append(details);
    }
    const meta = document.createElement('div'); meta.className = 'activity-meta';
    const badge = document.createElement('span'); badge.className = 'activity-badge'; badge.textContent = entry.label;
    const time = document.createElement('time'); time.dateTime = entry.time.toISOString(); time.textContent = new Intl.DateTimeFormat('en',{hour:'numeric',minute:'2-digit'}).format(entry.time);
    meta.append(badge,time); row.append(icon,copy,meta); list.append(row);
  }
}
function prepare(text) {
  if (busy) return;
  $('command-input').value = text;
  $('command-input').focus();
  feedback(text ? 'Ready to send. Press Enter when you’re ready.' : 'Type what you’d like Jemm to do.');
  $('command-form').scrollIntoView({block:'nearest', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'});
}
$('command-form').addEventListener('submit', async event => {
  event.preventDefault();
  if (busy) return;
  const text = $('command-input').value.trim();
  if (!text) { $('command-input').focus(); return; }
  setBusy(true); feedback('Sending your request to Jemm…');
  let result;
  try {
    result = await client.send(text);
    connection('Service reached', 'online');
    feedback(result.message, ['failed','unknown'].includes(result.outcome));
    $('command-input').value = '';
  } catch (error) {
    result = {outcome:'unknown', label:'Check Jemm', message:error.message};
    connection('Check connection','offline'); feedback(error.message,true);
  } finally {
    if (result) { entries.unshift({text,time:new Date(),...result}); entries = entries.slice(0,30); renderActivity(); }
    setBusy(false);
  }
});
for (const button of document.querySelectorAll('[data-command]')) button.addEventListener('click',() => prepare(button.dataset.command));
$('netflix-preset').addEventListener('click',() => prepare('open netflix'));
$('custom-command').addEventListener('click',() => prepare(''));
$('clear-activity').addEventListener('click',() => { if (!busy) { entries = []; renderActivity(); feedback('History cleared in this tab. No device action was taken.'); } });
$('connection-nav').addEventListener('click',() => $('connection-dialog').showModal());
$('close-connection').addEventListener('click',() => $('connection-dialog').close());
$('connection-dialog').addEventListener('click', event => { if (event.target === $('connection-dialog')) { const r = event.target.getBoundingClientRect(); if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) event.target.close(); } });
let checking = false;
async function checkConnection() {
  if (checking) return;
  checking = true; $('connection-check').disabled = true; $('dialog-check').disabled = true;
  connection('Checking service…', 'checking');
  const controller = new AbortController(); const timer = setTimeout(() => controller.abort(),8000);
  try {
    const response = await fetch('/_dashboard/health', {signal:controller.signal,cache:'no-store',redirect:'error'});
    if (!response.ok) throw new Error('unavailable');
    const health = await response.json();
    if (health.reachable !== true) throw new Error('unavailable');
    connection('Service reachable','online');
  } catch { connection('Not confirmed','offline'); }
  finally { clearTimeout(timer); checking=false; $('connection-check').disabled=false; $('dialog-check').disabled=false; }
}
$('connection-check').addEventListener('click',checkConnection);
$('dialog-check').addEventListener('click',checkConnection);
async function loadConnection() {
  try {
    const response = await fetch('/_dashboard/config',{cache:'no-store'});
    if (!response.ok) return;
    const config = await response.json();
    if (typeof config.endpoint === 'string') $('endpoint-display').value = config.endpoint;
  } catch { /* Config unavailable: commands can still use the same-origin endpoint. */ }
}
loadConnection();
