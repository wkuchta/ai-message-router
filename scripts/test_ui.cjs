'use strict';
const fs = require('node:fs'), vm = require('node:vm'), path = require('node:path');
const assert = require('node:assert/strict');
const root=path.join(__dirname,'../app/static');
const read=f=>fs.readFileSync(path.join(root,f),'utf8');
const html=read('index.html'), js=read('router.js'), metrics = JSON.parse(read('metrics.json'));
const noop=()=>{}, settle=()=>new Promise(resolve=>setImmediate(resolve));
class NodeStub {
  constructor(tag='div'){
    this.tagName=tag.toUpperCase(); this.attributes={}; this.dataset={}; this.children=[]; this.value=''; this.style={setProperty:noop};
    this.events={}; this.open=false; this.textContent=''; this.className='';
    const classes=new Set();
    this.classList={add:n=>classes.add(n), contains:n=>classes.has(n),toggle:(n,b)=>b?classes.add(n):classes.delete(n)};
  }
  setAttribute(n,v){ this.attributes[n]=v }
  removeAttribute(n){ delete this.attributes[n] }
  setCustomValidity(v){ this.validityMessage=v }
  addEventListener(name,fn){ this.events[name]=fn }
  append(...nodes){ this.children.push(...nodes) }
  prepend(...nodes){ this.children.unshift(...nodes) }
  replaceChildren(...nodes){ this.children=nodes }
  querySelector(sel){return sel==='svg'?new NodeStub('svg'):this.children.find(el=>'.'+el.className===sel)}
  replaceWith(){} focus(){} scrollIntoView(){}
  get childElementCount(){return this.children.length}
  get lastChild(){return this.children.at(-1)}
  close(){ this.open=false; this.events.close?.() }
  showModal(){ this.open=true }
}
const sent={tool:'send_email',status:'sent',department:'help-desk',recipient:'help-desk@example.com',request_id:'req1',model:'qwen3:1.7b',processing_time_ms:4100};
const mail={request_id:'req1',recipient:sent.recipient,reply_to:'jan.nowak@example.com',subject:'[Router] req1',message:'Nie działa mi komputer.'};
const resp=(status,data={},token='test-1')=>({ok:status===200,status,headers:{get:k=>k==='X-Preview-Token'?token:null},json:async()=>structuredClone(data)});
function env(replay=null){
  const events={}, calls=[], queue=[], timers=[], nodes={}, location={hash:''};
  for(const [,tag,id] of html.matchAll(/<([a-z0-9]+)\b[^>]*?\sid="([^"]+)"/g)) nodes[id]=new NodeStub(tag);
  const get=id=>{assert.ok(nodes[id], 'missing HTML id '+id);return nodes[id]};
  get('message').value=mail.message; get('email').value=mail.reply_to;
  const stamp=new NodeStub(), h2=new NodeStub('h2');h2.append(new NodeStub());
  const doc={getElementById:get,documentElement:new NodeStub('html'),createElement:n=>new NodeStub(n),createElementNS:(_,n)=>new NodeStub(n),
    querySelector:n=>n==='.stamp'?stamp:n==='.compose h2'?h2:new NodeStub(),
    querySelectorAll:n=>n==='[data-dest]'?get('routes').children:[...get('examples').children,get('clear')]};
  const fetch=async (url,args={})=>{
    calls.push([url,args]);
    if(url==='/ready')return resp(200,{status:'ready', model:sent.model});
    if(url==='/static/metrics.json')return resp(200,metrics);
    assert.ok(queue.length,'unexpected fetch '+url);
    return queue.shift();
  };
  get("form").requestSubmit=()=>get("form").onsubmit({preventDefault:noop});
  vm.runInNewContext(js,{window:{routerReplay:replay,scrollTo:noop},document:doc,navigator:{},location,fetch,
    localStorage:{getItem:()=>null,setItem:noop},setTimeout:(fn,delay)=>{timers.push(fn);return fn},clearTimeout:noop,
    clearInterval:noop,setInterval:noop,AbortSignal:{timeout:noop},performance,TextEncoder,matchMedia:()=>({matches:false}),
    addEventListener:(name,fn)=>{events[name]=fn}},{filename:'router.js'});
  return {get,queue,calls,timers,navigate:hash=>{location.hash=hash;events.hashchange()},submit:()=>get('form').onsubmit({preventDefault:noop})};
}
(async()=>{
  const {get,queue,calls,timers,submit}=env();
  await settle();
  assert.equal(get('flow').dataset.state,'idle');assert.equal(get('ready').dataset.status,'ready');assert.equal(get('send').disabled,false);
  assert.equal(get('routes').children.length,5);assert.equal(get('examples').children.length,5);
  queue.push(resp(200,sent),resp(503),resp(200,mail));
  const result=submit();assert.equal(get('send').disabled,true);assert.equal(get('flow').dataset.state,'busy');
  await submit();await result;
  assert.equal(get('flow').dataset.state,'error');assert.equal(get('stateText').textContent,'Przyjęte przez SMTP');
  assert.equal(get('view').hidden,false);get('view').onclick();
  const retry=get('body').children.find(e=>e.className==='secondary');
  assert.ok(retry);await retry.onclick({target:retry});
  assert.equal(get('flow').dataset.state,'ok');assert.equal(get('body').querySelector('.mailBody').textContent,mail.message);
  assert.equal(get('routes').children[0].attributes['aria-current'],'true');
  assert.ok(get('body').querySelector('.caseList'));
  const load=calls.shift();
  assert.equal(load[0],'/static/metrics.json');
  assert.deepEqual(calls.map(([url,opt])=>[url,opt.method||'GET']),[['/ready','GET'],['/api/v1/messages','POST'],['/api/v1/messages/req1/preview','GET'],['/api/v1/messages/req1/preview','GET']]);
  assert.ok(calls.slice(2).every(([url,opt])=>opt.headers['X-Preview-Token']==='test-1'&&opt.cache==='no-store'));
  assert.equal(calls[1][1].headers['X-Demo-Preview'],'1');
  console.log('PASS init, busy, duplicate submit blocked, preview 503, retry GET only, mail and selected route');
  timers.at(-1)();assert.equal(get('dialog').open,false);assert.equal(get('body').children.length,0);
  get('examples').children[1].onclick();assert.equal(get('flow').dataset.state,'idle');
  assert.ok(get('message').value.includes('urlop'));
  queue.push(resp(429)); await submit();
  assert.equal(get('flow').dataset.state,'error');assert.match(get('detail').textContent,/inne zgłoszenie/);assert.equal(get('send').disabled,false);
  assert.equal(get('view').hidden,true);assert.equal(calls.length,5);assert.equal(calls.at(-1)[1].method,'POST');
  console.log('PASS expiry, input reset, 429 with no duplicated send and no preview');
  const sim=env({metrics});
  const presets=JSON.parse(js.match(/const presets = (\[.*?\n  \]);/s)[1]);
  assert.equal(presets.length,22);
  assert.ok(!sim.get('archive').hidden);
  assert.ok(sim.get('senderField').hidden);
  let wrong=0;
  for(const [key,runs] of Object.entries(metrics.runs)){
  sim.get('profile').value=key;
  sim.get('profile').onchange();
  for(const [i,[id,,,message]] of presets.entries()){
    sim.get('examples').children[4].onclick();
    assert.equal(sim.get('body').children.length,presets.length);
    sim.get('body').children[i].onclick();
    assert.equal(sim.get('message').value,message);
    assert.ok(sim.get('message').readOnly);
    await sim.submit();
    const row=runs[id],correct=row.actual===row.expected;
    if(!correct)wrong++;
    assert.equal(sim.get('flow').dataset.state,correct?'ok':'error');
    sim.get('view').onclick();
    assert.equal(sim.get('dialogTitle').textContent,'Wynik testu · '+id);
    assert.ok(sim.get('body').children.some(n=>n.textContent==='send_email(department="'+row.actual+'")'));
    sim.get('close').onclick();
  }
  }
  assert.equal(wrong,15);
  sim.navigate('#wyniki');await settle();
  assert.ok(sim.get('router').hidden);
  assert.equal(sim.get('reports').children.length,2);
  assert.ok(sim.get('reports').children.every(n=>n.tagName==='ARTICLE'));
  sim.get('reports').children[0].querySelector('.secondary').onclick();
  assert.equal(sim.get('body').children.length,21);
  for(let i=1;i<=20;i++){
    sim.get('body').children[i].onclick();
    assert.equal(sim.get('body').querySelector('.caseList').children.length,5);
    sim.get('body').querySelector('.secondary').onclick();
  }
  sim.navigate('#router');
  assert.ok(sim.get('wyniki').hidden);
  sim.get('theme').onclick();
  assert.match(sim.get('theme').attributes['aria-label'],/jasny/);
  assert.equal(sim.calls.length,0);
  console.log('PASS all 88 measurements including 15 misroutes, 20 comparisons, results, theme, no fetch');
})().catch(err=>{console.error(err);process.exitCode=1});
