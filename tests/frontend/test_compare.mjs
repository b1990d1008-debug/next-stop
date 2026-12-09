/* 比较页真实脚本的离线 DOM/SSE 模拟：不用浏览器和网络，不消耗模型额度。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {fileURLToPath} from 'node:url';
import {ReadableStream} from 'node:stream/web';
import {TextEncoder, TextDecoder} from 'node:util';
const root = fileURLToPath(new URL('../../', import.meta.url));
const source = fs.readFileSync(root + 'frontend/static/compare.js', 'utf8');
const html = fs.readFileSync(root + 'frontend/static/compare.html', 'utf8');
class Element {
  constructor(tag='div') {
    this.tagName=tag; this.children=[]; this.listeners={}; this.className=''; this.disabled=false; this.hidden=false; this.value=''; this._text='';
    this.classList={
      contains: name => this.className.split(' ').includes(name),
      toggle: (name,on) => { const values=new Set(this.className.split(' ').filter(Boolean)); if(on ?? !values.has(name)) values.add(name); else values.delete(name); this.className=[...values].join(' '); },
      remove: name => this.classList.toggle(name,false),
    };
  }
  set textContent(value) { this._text=String(value); this.children=[]; }
  get textContent() { return this._text + this.children.map(n=>n.textContent).join(''); }
  set innerHTML(value) { throw new Error('不许把不可信内容写入 HTML: ' + value); }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children=nodes; this._text=''; }
  addEventListener(event,handler) { this.listeners[event]=handler; }
  fire(event) { return this.listeners[event]?.(); }
}
const settle=async()=>{for(let i=0;i<8;i++)await new Promise(resolve=>setImmediate(resolve));};
const deferred=()=>{let resolve;const promise=new Promise(r=>{resolve=r;});return{promise,resolve};};
const json=(body,status=200)=>({ok:status<400,status,json:async()=>body});
const config={speeds:[{key:'fast',model:'configured-fast'},{key:'fine',model:'configured-fine'}]};
const totals={model:'actual',median_seconds:20,avg_searches:2,avg_stops:3,avg_along:4,avg_warnings:0,ok:3,runs:4};
const summary=pairs=>({pairs,fast:totals,fine:totals});
const itinerary=(name='第一站',warnings=[])=>({stops:[{start:'13:00',end:'14:00',name,icon:'☕',warnings}],total_travel_min:12});
const done=(speed,changes={})=>({type:'done',ok:true,model:'actual-'+speed,itinerary_seconds:speed==='fast'?18:25,seconds:30,tool_calls:7,searches:3,stops:1,along:4,warnings:0,...changes});
function channel() {
  let controller, cancelled=false;
  const body=new ReadableStream({start(c){controller=c;},cancel(){cancelled=true;}});
  const encoder=new TextEncoder();
  return {response:{ok:true,body}, raw(s){controller.enqueue(encoder.encode(s));},
    emit(data){this.raw('data: '+JSON.stringify(data)+'\n\n');}, close(){controller.close();},
    broken(){controller.error(new TypeError('Failed to fetch'));},get cancelled(){return cancelled;}};
}
async function setup({lateConfig=false,summaryFails=false,lateSummary=false}={}) {
  const nodes=new Map([...html.matchAll(/id="([^"]+)"/g)].map(m=>[m[1],new Element()]));
  nodes.get('comparison').hidden=true;
  const document={querySelector:s=>nodes.get(s.slice(1)),querySelectorAll:s=>s==='.preset'?nodes.get('presets').children:[],createElement:tag=>new Element(tag)};
  let now=0, timerId=0, pairs=0;
  const timers=new Map(), requests=[], summaryRequests=[], configs=deferred();
  const ctx=vm.createContext({document,TextDecoder,TypeError,console,performance:{now:()=>now},
    setInterval:callback=>{timers.set(++timerId,callback);return timerId;},clearInterval:id=>timers.delete(id),
    fetch:(url,opts={})=>{
      if(url==='/api/config')return lateConfig?configs.promise:Promise.resolve(json(config));
      if(url==='/api/compare/summary') {
        if(lateSummary) { const d=deferred();summaryRequests.push(d);return d.promise; }
        return Promise.resolve(json(summary(pairs),summaryFails?503:200));
      }
      const d=deferred();requests.push({url,body:JSON.parse(opts.body),...d});return d.promise;
    },
  });
  new vm.Script(source,{filename:'compare.js'}).runInContext(ctx);
  await settle();
  return {ctx,nodes,requests,summaryRequests,timers,configs,get:id=>nodes.get(id),evaluate:s=>vm.runInContext(s,ctx),
    tick:ms=>{now+=ms;for(const cb of timers.values())cb();},pairs:n=>{pairs=n;},
    async start() { await nodes.get('presets').children[0].fire('click'); const promise=nodes.get('start').fire('click'); await settle(); return {promise}; },
    async connect(request=requests.at(-1)) {
      request.resolve(json({pair_id:'d123456789',sides:{fast:{user_id:'duel-d123456789-fast',session_id:'fast-session'},fine:{user_id:'duel-d123456789-fine',session_id:'fine-session'}}}));
      await settle();const streams={fast:channel(),fine:channel()};
      for(const req of requests.slice(-2))req.resolve(streams[req.body.speed].response);
      await settle();return streams;
    },
  };
}
const t=await setup({lateConfig:true});
assert.match(t.get('summary-note').textContent,/现在 0 场/);
assert.equal(t.get('presets').children.length,3);
const first=await t.start();
assert.equal(t.requests.length,1);
assert.equal(t.get('start').textContent,'正在比…');
assert.ok(t.get('prompt').disabled && t.get('presets').children.every(b=>b.disabled));
assert.equal(t.timers.size,2);
t.tick(1200);
assert.equal(t.get('clock-fast').textContent,'1.2 秒');
assert.equal(t.get('clock-fine').textContent,'1.2 秒');
assert.equal(t.get('clock-fast').classList.contains('ready'),false);
await t.get('start').fire('click');
assert.equal(t.requests.length,1);
// 故意绕过 disabled 改 DOM，传出的仍应是点开始时的同一道题。
t.get('prompt').value='不应混入本场的新题';
await t.get('presets').children[2].fire('click');
const streams=await t.connect();
assert.equal(t.requests.length,3);
assert.equal(t.requests[1].body.message,t.requests[2].body.message);
assert.match(t.requests[1].body.message,/这周六下午/);
assert.equal(t.requests[1].body.prompt_key,'p1');
for(let i=1;i<=5;i++)streams.fast.emit({type:'status',call_id:'same',text:'动作'+i});
streams.fast.emit({type:'text',partial:true,text:'未完整的话'});
streams.fast.emit({type:'itinerary',data:itinerary('<img onerror=alert(1)>',['提醒'])});
await settle();
assert.equal(t.get('statuses-fast').children.length,4);
assert.equal(t.get('statuses-fast').children[0].textContent,'动作2');
assert.equal(t.get('count-fast').textContent,'已经动手 5 次');
assert.equal(t.get('answer-fast').textContent,'');
assert.match(t.get('result-fast').textContent,/<img onerror=alert\(1\)> ⚠️/);
assert.equal(t.get('clock-fast').classList.contains('ready'),true);
t.tick(700);
assert.equal(t.get('clock-fast').textContent,'1.2 秒');
assert.equal(t.get('clock-fine').textContent,'1.9 秒');
streams.fast.emit({type:'itinerary',data:itinerary('修订后的行程')});
streams.fast.emit({type:'text',partial:false,text:'第一段完整话\n\n最后一段完整话'});
streams.fast.emit(done('fast'));
await settle();
assert.equal(t.get('answer-fast').textContent,'最后一段完整话');
assert.match(t.get('result-fast').textContent,/修订后的行程/);
assert.equal(t.get('model-fast').textContent,'actual-fast');
assert.equal(streams.fast.cancelled,true);
assert.equal(t.get('start').disabled,true);
assert.equal(t.get('comparison').hidden,true);
t.configs.resolve(json(config));await settle();
assert.equal(t.get('model-fast').textContent,'actual-fast');
assert.equal(t.get('model-fine').textContent,'configured-fine');
// 分包、CRLF、没结尾空行的 done 均需要读全。
const end='data: '+JSON.stringify(done('fine'));
streams.fine.raw('data: '+JSON.stringify({type:'itinerary',data:itinerary()})+'\r\n\r\n'+end.slice(0,20));
streams.fine.raw(end.slice(20));streams.fine.close();t.pairs(3);
await first.promise;
assert.equal(t.timers.size,0);
assert.equal(t.get('start').disabled,false);
assert.equal(t.get('comparison').hidden,false);
assert.equal(t.get('comparison-headline').textContent,'⚡ 快排先出行程，快了 7.0 秒');
assert.match(t.get('comparison-table').textContent,/顺路推荐几家44/);
assert.match(t.get('summary-title').textContent,/到现在比了 3 场/);
assert.match(t.get('summary-table').textContent,/3\/4/);

// 下一场恢复配置名，手改题目记 custom；一边断线不影响另一边完成，也不能伪造比较表。
t.get('prompt').value='我的题目';await t.get('prompt').fire('input');
const second=t.get('start').fire('click');await settle();
assert.equal(t.get('model-fast').textContent,'configured-fast');
assert.equal(t.get('comparison').hidden,true);
const next=await t.connect();
assert.equal(t.requests.at(-1).body.prompt_key,'custom');
next.fast.emit({type:'itinerary',data:itinerary()});
next.fast.emit({type:'error',text:'平台暂时出错'});await settle();
assert.match(t.get('result-fast').textContent,/这一次没排出来平台暂时出错/);
assert.equal(t.get('found-fast').textContent,'');
const stopped=t.get('clock-fast').textContent;t.tick(2000);
assert.equal(t.get('clock-fast').textContent,stopped);
next.fast.close();next.fine.emit(done('fine'));await second;
assert.equal(t.get('comparison').hidden,true);
assert.equal(t.get('start').disabled,false);
assert.equal(t.timers.size,0);

// 两边真实 done 的四类结果与相同精度用时。
for(const [fast,fine,expected] of [
  [done('fast',{itinerary_seconds:30}),done('fine'),'这一次 🎯 精排反而先出，快了 5.0 秒'],
  [done('fast'),done('fine',{ok:false,itinerary_seconds:null}),'这一次只有 ⚡ 快排 排出来了'],
  [done('fast',{ok:false,itinerary_seconds:null}),done('fine'),'这一次只有 🎯 精排 排出来了'],
  [done('fast',{ok:false}),done('fine',{ok:false}),'这一次两边都没排出来，换道题再试'],
  [done('fast',{itinerary_seconds:25}),done('fine'),'这一次两边出行程用时相同（按 0.1 秒计）'],
]) {
  t.ctx.testFast=fast;t.ctx.testFine=fine;
  t.evaluate('state.sides.fast.done=testFast;state.sides.fine.done=testFine;comparison()');
  assert.equal(t.get('comparison-headline').textContent,expected);
}
const gone=await setup();const goneRun=await gone.start();const goneStreams=await gone.connect();
goneStreams.fast.emit({type:'session_lost'});goneStreams.fine.broken();await goneRun.promise;
assert.equal(goneStreams.fast.cancelled,true);
assert.match(gone.get('result-fast').textContent,/会话已失效/);
assert.match(gone.get('result-fine').textContent,/网络断了一下/);
assert.equal(gone.get('comparison').hidden,true);
assert.equal(gone.timers.size,0);
const broken=await setup({summaryFails:true});assert.match(broken.get('summary-note').textContent,/请刷新再试/);
const brokenRun=await broken.start();broken.requests[0].resolve(json({detail:'发得有点快'},429));await brokenRun.promise;
assert.equal(broken.requests.length,1);
assert.equal(broken.get('form-error').textContent,'发得有点快');
assert.equal(broken.get('start').disabled,false);assert.equal(broken.timers.size,0);
// 慢网下连续比两场：较早请求迟到的成绩或错误都不能覆盖最新累计表。
for(const staleFails of [false,true]) {
  const race=await setup({lateSummary:true});
  const runs=[];
  for(let i=0;i<2;i++) {
    const run=await race.start();runs.push(run.promise);
    const sides=await race.connect();
    sides.fast.emit(done('fast'));sides.fine.emit(done('fine'));await settle();
    assert.equal(race.get('start').disabled,false,'累计刷新期间仍能开始下一场');
  }
  assert.equal(race.summaryRequests.length,3);
  race.summaryRequests[2].resolve(json(summary(4)));await settle();
  race.summaryRequests[1].resolve(json(summary(3),staleFails?503:200));
  race.summaryRequests[0].resolve(json(summary(2)));await Promise.all(runs);await settle();
  assert.equal(race.get('summary-title').textContent,'到现在比了 4 场');
  assert.equal(race.get('summary-note').textContent,'');
  assert.match(race.get('summary-table').textContent,/3\/4/);
}
console.log('M11 前端交互模拟通过：点击起同时计时/双请求同题并发/锁定与重复提交/首行程冻结及后续修订/最后完整段落/最近四条动态/真实模型及迟到配置/分包与CRLF/断线与会话失效/错误冻结/真实done解锁/四类对照与平局/三场累计/慢网累计乱序保护/安全文字/失败后可重试。');
export {setup};
