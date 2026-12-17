import test from 'node:test';
import assert from 'node:assert/strict';
import {CommandClient, CommandError} from './api.mjs';

const reply = (data, status=200) => new Response(JSON.stringify(data),{status});
test('actual acknowledgment is not treated as Netflix opening',async()=>{
  let request;
  const client=new CommandClient({fetcher:async(url,options)=>{request={url,...options};return reply({status:'ok'});}});
  const result=await client.send('open netflix');
  assert.equal(request.url,'/command'); assert.equal(request.method,'POST');
  assert.deepEqual(JSON.parse(request.body),{text:'open netflix'});
  assert.equal(result.outcome,'accepted'); assert.match(result.message,/not been verified/);
  assert.equal(request.redirect,'error');
});
test('blank and overlong commands send nothing',async()=>{
  let calls=0;const client=new CommandClient({fetcher:async()=>{calls++;return reply({status:'ok'});}});
  await assert.rejects(client.send('  '),CommandError);
  await assert.rejects(client.send('x'.repeat(1001)),CommandError);assert.equal(calls,0);
});
test('overlapping submissions cannot produce duplicate commands',async()=>{
  let release,calls=0;
  const client=new CommandClient({fetcher:()=>{calls++;return new Promise(resolve=>{release=resolve;});}});
  const first=client.send('wake'); await assert.rejects(client.send('wake'),/already being sent/);
  assert.equal(calls,1);release(reply({status:'ok'}));await first;assert.equal(client.pending,false);
});
test('network failures have unknown outcomes and are never retried',async()=>{
  let calls=0;const client=new CommandClient({fetcher:async()=>{calls++;throw new Error('disconnected');}});
  await assert.rejects(client.send('wake'),error=>error.outcome==='unknown'&&/may have received/.test(error.message));
  assert.equal(calls,1);assert.equal(client.pending,false);
});
test('timeouts free the interface and warn that the command may have arrived',async()=>{
  const client=new CommandClient({timeout:10,fetcher:async(_url,{signal})=>new Promise((_resolve,reject)=>{
    signal.addEventListener('abort',()=>reject(new Error('aborted')));
  })});
  await assert.rejects(client.send('wake'),/timed out.*may have received/);assert.equal(client.pending,false);
});
test('HTTP errors, invalid JSON and oversized responses never become accepted',async()=>{
  for(const response of [reply({error:'failed'},503),new Response('<html>ngrok warning</html>'),reply([]),reply(null),new Response('x'.repeat(65537))]){
    const client=new CommandClient({fetcher:async()=>response});await assert.rejects(client.send('wake'),CommandError);
  }
});
test('simulation, server-reported success, failed processing and unknown replies remain distinct',async()=>{
  for(const [data,outcome] of [[{status:'completed',source:'simulated'},'simulated'],[{status:'completed'},'reported'],[{status:'failed'},'failed'],[{anything:true},'unknown']]){
    const client=new CommandClient({fetcher:async()=>reply(data)});assert.equal((await client.send('wake')).outcome,outcome);
  }
});
