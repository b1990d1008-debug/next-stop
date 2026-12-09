/* 主聊天真实脚本的离线消息边界：不连接浏览器、后端或模型。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {TextEncoder, TextDecoder} from 'node:util';

const source = fs.readFileSync(new URL('../../frontend/static/app.js', import.meta.url), 'utf8');
const plancheckSource = fs.readFileSync(new URL('../../frontend/static/plancheck.js', import.meta.url), 'utf8');
const guidesSource = fs.readFileSync(new URL('../../frontend/static/guides.js', import.meta.url), 'utf8');
const encoder = new TextEncoder();
const settle = async () => { for (let i = 0; i < 8; i++) await new Promise(r => setImmediate(r)); };
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return {promise, resolve}; };
const json = (data, status = 200) => ({ok: status < 400, status, json: async () => data});
const event = (data, ending = '\n\n') => 'data: ' + JSON.stringify(data) + ending;

class Element {
  constructor(tag = 'div') {
    this.tagName = tag.toUpperCase(); this.children = []; this.listeners = {}; this.innerHTML = ''; this._text = ''; this.attributes = {}; this.open = false;
    this.dataset = {}; this.value = ''; this.disabled = false; this.hidden = false;
    const classes = new Set();
    this.classList = {add: name => classes.add(name), remove: name => classes.delete(name), contains: name => classes.has(name), toggle: (name, on) => {if (on) classes.add(name); else classes.delete(name);}};
  }
  set textContent(value) {this.replaceChildren(); this._text = String(value);}
  get textContent() {return this._text + this.children.map(c => c.textContent).join('');}
  addEventListener(name, fn) { (this.listeners[name] ||= []).push(fn); }
  fire(name, extra = {}) { return Promise.all((this.listeners[name] || []).map(fn => fn({target: this, preventDefault() {}, ...extra}))); }
  appendChild(child) { child.remove(); child.parent = this; this.children.push(child); return child; }
  append(...children) {children.forEach(child => this.appendChild(child));}
  replaceChildren(...children) {for (const child of this.children) child.parent = null; this.children = []; this._text = ''; this.append(...children);}
  remove() { if (this.parent) this.parent.children = this.parent.children.filter(x => x !== this); this.parent = null; }
  setAttribute(key, value) {this.attributes[key] = String(value); if (key === 'id') this.id = String(value);}
  querySelector() {return new Element();}
  querySelectorAll() {return [];}
  insertAdjacentHTML(_, html) {this.innerHTML += html;}
  focus() {}
  showModal() {this.open = true;}
  close() {if (this.open) {this.open = false; void this.fire('close');}}
}
const descendants = el => [el, ...el.children.flatMap(descendants)];

async function setup({chunks = [], status = 200, detail = '', readError = false, newSessionGate = null, withPlancheck = false, guide = null} = {}) {
  const nodes = new Map(), requests = [], timers = new Map(), makingCalls = [];
  const body = new Element('body');
  const get = key => {const dynamic = descendants(body).find(n => key === '#' + n.id); if (dynamic) return dynamic; if (!nodes.has(key)) nodes.set(key, new Element()); return nodes.get(key); };
  const store = new Map([['tg_user', 'offline-user'], ...(!newSessionGate ? [['tg_session', 'existing-session']] : [])]);
  let serial = 0, sessionCount = 0, cancelled = false;
  const document = Object.assign(new Element('document'), {
    body,
    querySelector: get,
    querySelectorAll: selector => selector === '.retry-chat'
      ? get('#messages').children.flatMap(n => n.children).filter(n => n.className === 'retry-chat') : [],
    createElement: tag => new Element(tag), head: new Element(),
  });
  const sessionStore = new Map();
  const ctx = vm.createContext({document, console, TextDecoder, Date, URL, Intl, AbortController,
    localStorage: {getItem: k => store.get(k) ?? null, setItem: (k,v) => store.set(k,String(v)), removeItem: k => store.delete(k)},
    crypto: {randomUUID: () => 'offline-user'}, navigator: {}, location: {pathname: '/', href: ''},
    sessionStorage: {getItem: k => sessionStore.get(k) ?? null, setItem: (k, v) => sessionStore.set(k, String(v))},
    addEventListener() {}, history: {replaceState() {}},
    matchMedia: () => ({matches: false}),
    setTimeout: fn => { timers.set(++serial,fn); return serial; }, clearTimeout: id => timers.delete(id),
    fetch: async (url, opts = {}) => {
      requests.push({url, ...opts});
      if (url === '/api/config') return json({amap_js_key: ''});
      if (url === '/api/session') {
        const id = 'new-session-' + ++sessionCount;
        if (newSessionGate) await newSessionGate.promise;
        return json({session_id: id});
      }
      if (url.startsWith('/api/session/')) return json({messages: [], profile: {}});
      if (withPlancheck && (url.startsWith('/api/guides?') || url.startsWith('/api/guides/by-ids?'))) return json({guides: [], tags: []});
      if (withPlancheck && guide && url === '/api/guides/' + guide.id) return json(guide);
      assert.equal(url, '/api/chat', '不允许真实网络请求');
      if (status !== 200) return json({detail}, status);
      const streamChunks = typeof chunks === 'function'
        ? chunks(requests.filter(r => r.url === '/api/chat').length) : chunks;
      let index = 0;
      return {ok: true, status, body: {getReader: () => ({
        read: async () => {
          if (index < streamChunks.length) {
            const value = streamChunks[index++];
            return {done: false, value: typeof value === 'string' ? encoder.encode(value) : value};
          }
          if (readError) throw new TypeError('private network details');
          return {done: true};
        },
        cancel: async () => { cancelled = true; },
      })}};
    },
  });
  ctx.window = ctx;
  ctx.TGMaking = Object.fromEntries(['begin', 'feed', 'finish', 'reset'].map(name => [name, (...args) => makingCalls.push([name, ...args])]));
  if (withPlancheck) new vm.Script(plancheckSource, {filename: 'plancheck.js'}).runInContext(ctx);
  new vm.Script(source, {filename: 'app.js'}).runInContext(ctx);
  if (!newSessionGate) await ctx.sessionReady;
  if (withPlancheck) {new vm.Script(guidesSource, {filename: 'guides.js'}).runInContext(ctx); await settle();}
  return {ctx, document, body, requests, timers, get, store, makingCalls, evaluate: code => vm.runInContext(code,ctx),
    errors: () => get('#messages').children.filter(n => n.className === 'msg error'),
    replies: () => get('#messages').children.filter(n => n.className === 'msg agent'),
    retries: () => document.querySelectorAll('.retry-chat'), get cancelled() { return cancelled; }};
}

const cases = [];
function test(name, body) { cases.push({name, body}); }
const reply = {type: 'text', text: '已记住：不吃辣。', partial: false};
const done = {type: 'done', ok: false}; // 偏好与普通问答没有行程，ok=false 仍是完整响应。

test('正常完成不要求生成行程', async () => {
  const t = await setup({chunks: [event(reply) + event(done)]});
  await t.evaluate('send("我不吃辣")');
  assert.match(t.replies()[0].innerHTML, /已记住/);
  assert.equal(t.errors().length, 0); assert.equal(t.evaluate('busy'), false);
  assert.equal(t.timers.size, 0);
});
test('空响应或中途结束必须提示并允许手动重试', async () => {
  for (const chunks of [[], [event({...reply, partial: true})]]) {
    const t = await setup({chunks}); await t.evaluate('send("请继续")');
    assert.equal(t.errors().length, 1); assert.equal(t.retries().length, 1);
    assert.equal(t.requests.filter(r => r.url === '/api/chat').length, 1);
    assert.equal(t.evaluate('busy'), false); assert.equal(t.timers.size, 0);
  }
});
test('中文分包和 CRLF、最后没有空行仍完整读取', async () => {
  const raw = encoder.encode(event(reply, '\r\n\r\n') + event(done, ''));
  const t = await setup({chunks: [...raw].map(byte => Uint8Array.of(byte))});
  await t.evaluate('send("我不吃辣")');
  assert.equal(t.replies().length, 1); assert.match(t.replies()[0].innerHTML, /已记住：不吃辣/);
  assert.equal(t.errors().length, 0);
});
test('收到完成事件后不被连接尾部错误改成失败', async () => {
  const t = await setup({chunks: [event(reply) + event(done)], readError: true});
  await t.evaluate('send("我不吃辣")');
  assert.equal(t.errors().length, 0); assert.equal(t.cancelled, true);
});
test('已有后台错误不再追加第二条断流提示', async () => {
  for (const retry of [true, false]) {
    const t = await setup({chunks: [event({type:'error', text:'平台暂时忙', retry})]});
    await t.evaluate('send("请继续")');
    assert.equal(t.errors().length, 1); assert.equal(t.retries().length, retry ? 1 : 0);
  }
});
test('限额原因正常显示而不是误报断网', async () => {
  const t = await setup({status: 429, detail: '发得有点快，等一分钟再试'});
  await t.evaluate('send("请继续")');
  assert.equal(t.errors().length, 1); assert.match(t.errors()[0].innerHTML, /等一分钟再试/);
  assert.equal(t.requests.filter(r => r.url === '/api/chat').length, 1);
});
test('后台错误文字仍然转义', async () => {
  const t = await setup({status: 429, detail: '<b>等一分钟再试</b>'});
  await t.evaluate('send("请继续")');
  assert.match(t.errors()[0].innerHTML, /&lt;b&gt;/);
  assert.ok(!t.errors()[0].innerHTML.includes('<b>'));
});
test('首次打开时马上发送也只创建一次会话', async () => {
  const gate = deferred();
  const t = await setup({newSessionGate: gate, chunks: [event(done)]});
  await settle(); const sending = t.evaluate('send("请继续")'); await settle();
  const before = t.requests.filter(r => r.url === '/api/session').length;
  const chatsBefore = t.requests.filter(r => r.url === '/api/chat').length;
  gate.resolve(); await sending; await t.ctx.sessionReady;
  assert.equal(before, 1); assert.equal(chatsBefore, 0);
  const chats = t.requests.filter(r => r.url === '/api/chat');
  assert.equal(chats.length, 1); assert.equal(JSON.parse(chats[0].body).session_id, t.store.get('tg_session'));
});
test('会话失效只自动恢复一次，再失效时明确提示', async () => {
  for (const losses of [1, 2]) {
    const t = await setup({chunks: call => [event(call <= losses ? {type:'session_lost'} : done)]});
    await t.evaluate('send("请继续")');
    assert.equal(t.requests.filter(r => r.url === '/api/chat').length, 2);
    assert.equal(t.requests.filter(r => r.url === '/api/session').length, 1);
    assert.equal(t.get('#messages').children.filter(n => n.className === 'msg user').length, 1);
    assert.equal(t.errors().length, losses === 2 ? 1 : 0);
    if (losses === 2) assert.match(t.errors()[0].innerHTML, /会话失效了/);
    assert.equal(t.retries().length, 0); assert.equal(t.timers.size, 0);
  }
});

test('制作台收到真实完成事件，普通回复结束不误判为失败', async () => {
  const result = {type:'tool_result', tool:'remember_preferences', call_id:'p1', outcome:'success', summary:'偏好已保存'};
  const t = await setup({chunks:[event(result) + event(reply) + event(done)]});
  await t.evaluate('send("我不吃辣")');
  assert.equal(t.makingCalls[0][0], 'begin');
  assert.deepEqual(JSON.parse(JSON.stringify(t.makingCalls.filter(x => x[0] === 'feed').map(x => x[1]))), [result, reply, done]);
  assert.deepEqual(JSON.parse(JSON.stringify(t.makingCalls.at(-1))), ['finish', {completed:true,error:false,sessionLost:false}]);
});
test('制作台不会把断流标为成功，辅助视图异常不影响对话', async () => {
  const t = await setup({chunks:[event(reply)]});
  await t.evaluate('send("请继续")');
  assert.equal(t.makingCalls.at(-1)[1].error, true);
  assert.equal(t.makingCalls.at(-1)[1].completed, false);
  const other = await setup({chunks:[event(reply) + event(done)]});
  other.ctx.TGMaking = {begin(){throw new Error('动画异常')},feed(){throw new Error('动画异常')},finish(){throw new Error('动画异常')}};
  await other.evaluate('send("请继续")');
  assert.equal(other.errors().length, 0); assert.equal(other.replies().length, 1);
  assert.equal(other.evaluate('busy'), false);
});

const giftTrip = {id:'test-day',date:'2020-01-01',stops:[{name:'确认的地点'}]};
async function giftSetup(confirmValue=true) {
  const t = await setup();
  t.evaluate('itinerary = ' + JSON.stringify(giftTrip));
  t.ctx.confirm = () => confirmValue;
  const opened = [];
  t.ctx.TGDayGift = {open: async (trip, options) => opened.push({trip, options})};
  return Object.assign(t,{opened,button:new Element()});
}
test('确认后先成功保存，再用返回的精简足迹绘画；锁住并发保存', async () => {
  const t = await giftSetup(), gate = deferred(), saved = {id:'saved',date:'2020-01-01',stops:[{name:'已保存的地点'}]};
  let writes=0;
  t.ctx.api = async (path, opts) => {writes++; assert.equal(path,'/api/trips'); assert.equal(JSON.parse(opts.body).itinerary_id,giftTrip.id); await gate.promise; return {trip:saved};};
  t.ctx.giftButton=t.button;
  const first=t.evaluate('finishDay(giftButton)');
  assert.equal(t.evaluate('busy'),true); assert.equal(t.opened.length,0);
  await t.evaluate('finishDay(giftButton)'); await t.evaluate('markTrip(giftButton)');
  assert.equal(writes,1);
  gate.resolve(); await first;
  assert.equal(t.opened.length,1); assert.equal(t.opened[0].trip,saved);
  assert.equal(t.evaluate('busy'),false); assert.equal(t.evaluate('recordingTrip'),false); assert.equal(t.button.disabled,false);
});
test('取消、未来日期或只读攻略都不会保存和绘画', async () => {
  for (const variant of ['cancel','future','guide']) {
    const t = await giftSetup(variant !== 'cancel');
    if(variant==='future') t.evaluate('itinerary.date="2999-01-01"');
    if(variant==='guide') t.evaluate('viewingGuide={id:"guide"}');
    t.ctx.api=()=>{throw new Error('不应保存')}; t.ctx.giftButton=t.button;
    await t.evaluate('finishDay(giftButton)'); assert.equal(t.opened.length,0);
    assert.equal(t.evaluate('busy'),false);
  }
});
test('保存失败不画小画；绘图失败不误报足迹未保存，两者都可重试', async () => {
  for (const drawingFailure of [false,true]) {
    const t = await giftSetup(); t.ctx.giftButton=t.button;
    t.ctx.api=async()=>{if(!drawingFailure) throw new Error('保存失败'); return {trip:giftTrip};};
    if(drawingFailure) t.ctx.TGDayGift.open=async()=>{throw new Error('绘制失败')};
    await t.evaluate('finishDay(giftButton)');
    assert.match(t.get('#trip-status').textContent, drawingFailure ? /足迹已保存/ : /保存失败/);
    assert.equal(t.opened.length,0); assert.equal(t.evaluate('busy'),false); assert.equal(t.button.disabled,false);
  }
});
test('原去过了请求未返回时不能从小画入口再写一次', async () => {
  const t = await giftSetup(), gate=deferred(); let writes=0;
  t.ctx.api=async()=>{writes++;await gate.promise;return {trip:giftTrip}}; t.ctx.giftButton=t.button;
  const recording=t.evaluate('markTrip(giftButton)');
  await t.evaluate('finishDay(giftButton)'); assert.equal(writes,1); assert.equal(t.opened.length,0);
  gate.resolve(); await recording; assert.equal(t.evaluate('recordingTrip'),false);
});
test('缺坐标的站点在领取确认里明说，取消后不创建不完整小画', async () => {
  const t = await giftSetup(); let prompt='';
  t.ctx.confirm=value=>{prompt=value;return false}; t.ctx.giftButton=t.button;
  t.ctx.api=()=>{throw new Error('取消不应写入')};
  await t.evaluate('finishDay(giftButton)');
  assert.match(prompt,/1 站缺少地点资料/);assert.match(prompt,/不会出现在当前足迹小画里/);
  assert.equal(t.opened.length,0);
});

test('餐厅选店只打开候选面板，不发送模型消息；保存真实结果后才更新主页面', async () => {
  const t=await setup();let options,rendered;
  const original={id:'test-itinerary',date:'2026-11-15',stops:[{id:'food',name:'原餐厅',icon:'🍜',kind:'place',category:'中餐厅'}]};
  t.evaluate('itinerary='+JSON.stringify(original));
  t.ctx.TGAlternatives={open:value=>{options=value}};
  await t.evaluate('openAlternatives(0)');
  assert.equal(options.index,0);assert.equal(options.userId,'offline-user');assert.equal(options.isCurrent(),true);
  assert.equal(options.kind,undefined, '页面不猜类别，等待后台核实');
  assert.equal(t.requests.filter(r=>r.url==='/api/chat').length,0);
  options.onBusy(true);assert.equal(t.evaluate('busy'),true);assert.equal(t.get('#send').disabled,true);
  t.ctx.renderItinerary=value=>{rendered=value}; t.ctx.renderQuick=()=>{};
  const updated={...original,stops:[{id:'selected',name:'自选餐厅',icon:'🍜',kind:'place'}]};
  options.onApplied(updated);assert.equal(rendered,updated);assert.equal(options.isCurrent(),false);
  assert.equal(t.evaluate('itinerary'),updated);
  options.onBusy(false);assert.equal(t.evaluate('busy'),false);
  assert.match(t.get('#head-hint').textContent,/其他地点保留/);
  options.onApplied(original,{reconciled:true});
  assert.match(t.get('#head-hint').textContent,/已核对当前行程/);
  assert.doesNotMatch(t.get('#head-hint').textContent,/已替换/);
  assert.equal(t.requests.filter(r=>r.url==='/api/chat').length,0);
});
test('忙碌、保存足迹、只读攻略或固定活动不能打开候选', async () => {
  const t=await setup();let opened=0;t.ctx.TGAlternatives={open:()=>opened++};
  for(const state of ['busy=true','recordingTrip=true','viewingGuide={id:"g"}','itinerary.stops[0].kind="event"']){
    t.evaluate('busy=false;recordingTrip=false;viewingGuide=null;itinerary={id:"plan",stops:[{icon:"🍜",kind:"place",category:"中餐厅"}]}');
    t.evaluate(state);await t.evaluate('openAlternatives(0)');
  }
  assert.equal(opened,0);
});
test('新聊天使旧候选面板失效，旧会话与旧行程不能再确认', async () => {
  const t=await setup({chunks:[event(done)]});let invalidations=0,options;
  t.evaluate('itinerary={id:"plan",stops:[{icon:"🍜",kind:"place",category:"中餐厅"}]}');
  t.ctx.TGAlternatives={open:value=>{options=value},invalidate:()=>invalidations++};
  await t.evaluate('openAlternatives(0)');t.evaluate('itinerary={id:"plan",stops:[{icon:"🍜",kind:"place",category:"中餐厅"}]}');
  assert.equal(options.isCurrent(),false);
  // 去掉这份仅供面板边界用的不完整行程，正常聊天另走原来的展示分支。
  t.evaluate('itinerary=null');await t.evaluate('send("你好")');assert.equal(invalidations,1);
});

test('所有真实地点均进入同类面板，不预设类别、不发送模型消息', async () => {
  const t=await setup();const options=[];t.ctx.TGAlternatives={open:value=>options.push(value)};
  const stops=[
    {id:'park',name:'公园',category:'公园广场',typecode:'110101'},
    {id:'museum',name:'博物馆',typecode:'140100'},
    {id:'cafe',name:'咖啡',category:'咖啡厅',typecode:'050500'},
    {id:'games',name:'桌游俱乐部',typecode:'080306'},
    {id:'sports',name:'羽毛球馆',typecode:'080118'},
    {id:'books',name:'书店',typecode:'061205'},
    {id:'hotel',name:'酒店',typecode:'100100'},
    {id:'mall',name:'商场',typecode:'060101'},
    {id:'old',name:'旧行程地点'},
  ].map(s=>({...s,kind:'place'}));
  t.evaluate('itinerary='+JSON.stringify({id:'plan',stops}));
  for(let i=0;i<stops.length;i++)await t.evaluate(`openAlternatives(${i})`);
  assert.equal(options.length,stops.length);
  assert.deepEqual(options.map(o=>o.index),stops.map((_,i)=>i));
  assert.ok(options.every(o=>o.kind===undefined && o.category===undefined));
  assert.equal(t.requests.filter(r=>r.url==='/api/chat').length,0);
});
test('活动和未知站不冒充真实地点；缺类别由后台查证', async () => {
  const t=await setup();let opened=0;t.ctx.TGAlternatives={open:()=>opened++};
  for(const stop of [null,{}, {kind:'event',category:'公园'}, {kind:'unknown',typecode:'050100'}]){
    t.evaluate('itinerary='+JSON.stringify({id:'plan',stops:[stop]}));
    await t.evaluate('openAlternatives(0)');
  }
  assert.equal(opened,0);
  for(const stop of [{kind:'place'}, {kind:'place',typecode:'bad'}, {kind:'place',category:'综合商场'}]){
    t.evaluate('itinerary='+JSON.stringify({id:'plan',stops:[stop]}));
    await t.evaluate('openAlternatives(0)');
  }
  assert.equal(opened,3);
});

test('整天日历入口只交付当前行程，保持同步点击且不发送模型消息', async () => {
  const t=await setup();let received;
  t.evaluate('itinerary='+JSON.stringify(giftTrip));
  t.ctx.TGCalendar={start:options=>{received=options;return {status:'opened'}}};
  const result=t.evaluate('addToCalendar()');
  assert.equal(result.status,'opened');assert.equal(received.itinerary,t.evaluate('itinerary'));
  assert.equal(received.userId,'offline-user');assert.equal(received.sessionId,'existing-session');
  assert.equal(received.isCurrent(),true);assert.equal(received.hintElement,t.get('#head-hint'));
  t.evaluate('itinerary={id:"another",stops:[]}');assert.equal(received.isCurrent(),false);
  assert.equal(t.requests.filter(r=>r.url==='/api/chat').length,0);
});
test('排程中、保存中、只读攻略或会话已变不能继续导出旧日历', async () => {
  const t=await setup();let starts=0,options;
  t.ctx.TGCalendar={start:value=>{starts++;options=value}};
  for(const state of ['busy=true','recordingTrip=true','viewingGuide={id:"guide"}','sessionId=""']){
    t.evaluate('busy=false;recordingTrip=false;viewingGuide=null;sessionId="existing-session";itinerary='+JSON.stringify(giftTrip));
    t.evaluate(state);t.evaluate('addToCalendar()');
  }
  assert.equal(starts,0);
  t.evaluate('busy=false;recordingTrip=false;viewingGuide=null;sessionId="existing-session"');
  t.evaluate('addToCalendar()');assert.equal(options.isCurrent(),true);
  t.evaluate('busy=true');assert.equal(options.isCurrent(),false);
  t.evaluate('busy=false;sessionId="another-session"');assert.equal(options.isCurrent(),false);
});
test('日历脚本缺失明确提示，不能假称系统已保存', async () => {
  const t=await setup();t.evaluate('itinerary='+JSON.stringify(giftTrip));
  t.evaluate('addToCalendar()');assert.match(t.get('#head-hint').textContent,/还没加载好/);
  assert.doesNotMatch(t.get('#head-hint').textContent,/已添加|已生成/);
});

test('输入框单站对话带token，预览单独展示，结束后释放编辑锁', async () => {
  const t=await setup({chunks:[event({type:'stop_edit_preview',edit_token:'edit-one'})+event(done)]});
  const calls=[];t.ctx.TGStopEdit={active:()=>true,request:()=>({edit_token:'edit-one'}),startRun:r=>{calls.push(['start',r]);return true;},endRun:r=>calls.push(['end',r]),preview:p=>calls.push(['preview',p]),cancel:()=>{throw new Error('输入框不能擅自退出模式');}};
  t.get('#input').value='只把这一站改得安静一点';await t.evaluate('sendComposer()');
  const body=JSON.parse(t.requests.find(r=>r.url==='/api/chat').body);assert.equal(body.edit_token,'edit-one');assert.equal(body.message,'只把这一站改得安静一点');
  assert.deepEqual(calls.map(c=>c[0]),['start','preview','end']);assert.equal(t.evaluate('busy'),false);
});
test('普通攻略或随机发送必须显式退出编辑，不能悄悄放开整天保存', async () => {
  const t=await setup({chunks:[event(done)]});let exits=0,hints=0,active=true;
  t.ctx.TGStopEdit={active:()=>active,explainExit:()=>hints++,cancel:()=>{exits++;return true;}};t.get('#input').value='保留我正在输入的要求';
  await t.evaluate('send("普通整天请求")');assert.equal(exits,0);assert.equal(hints,1);assert.equal(t.requests.filter(r=>r.url==='/api/chat').length,0);assert.equal(t.get('#input').value,'保留我正在输入的要求');
  active=false;await t.evaluate('send("退出后普通请求")');assert.equal(exits,1);assert.equal('edit_token' in JSON.parse(t.requests.find(r=>r.url==='/api/chat').body),false);
  t.ctx.TGStopEdit.cancel=()=>false;await t.evaluate('send("不能丢掉待核对修改")');assert.equal(t.requests.filter(r=>r.url==='/api/chat').length,1);
});
test('编辑中点击多待半小时和删掉，事件入口不绕过受限聊天', async () => {
  const t=await setup();let hints=0,exits=0;
  t.ctx.TGStopEdit={active:()=>true,explainExit:()=>hints++,cancel:()=>{exits++;return true;}};
  t.evaluate('itinerary='+JSON.stringify(giftTrip));
  const handler=t.get('#timeline').listeners.click[0];
  for(const act of ['longer','remove']){
    const button={dataset:{act,i:'0'}};handler({target:{closest:selector=>selector==='button[data-act]'?button:null}});await settle();
  }
  assert.equal(hints,2);assert.equal(exits,0);assert.equal(t.requests.filter(r=>r.url==='/api/chat').length,0);
});
test('单站会话丢失不新建会话或自动重排整天', async () => {
  const t=await setup({chunks:[event({type:'session_lost'})]});let ended=0;
  t.ctx.TGStopEdit={startRun:()=>true,endRun:()=>ended++};await t.evaluate('send("修改本站",false,{edit_token:"edit-one"})');
  assert.equal(t.requests.filter(r=>r.url==='/api/chat').length,1);assert.equal(t.requests.filter(r=>r.url==='/api/session').length,0);
  assert.match(t.errors()[0].innerHTML,/编辑目标所在会话已失效/);assert.equal(ended,1);assert.equal(t.evaluate('sessionId'),'existing-session');
});
test('单站断流的手动重试保留原token，不转换成普通全日消息', async () => {
  const t=await setup({chunks:count=>count===1?[]:[event(done)]});const sent=[];
  t.ctx.TGStopEdit={startRun:r=>{sent.push(r.edit_token);return true;},endRun:()=>{}};
  await t.evaluate('send("修改本站",false,{edit_token:"edit-one"})');assert.equal(t.retries().length,1);await t.retries()[0].fire('click');
  assert.deepEqual(sent,['edit-one','edit-one']);assert.deepEqual(t.requests.filter(r=>r.url==='/api/chat').map(r=>JSON.parse(r.body).edit_token),['edit-one','edit-one']);
});

const planFailure = {type: 'plan_check', data: {draft_id: 'pcheck123', error: '有地点尚未找到，请先补正清单', problems: ['第 2 行未找到'], asked_vs_found: [{asked: '不存在的咖啡店', found: '没找到', address: ''}]}};
const checkedPlan = () => ({id: 'checked-plan', date: '2099-12-01', weekday: '周二', title: '我的清单', city: '上海',
  start: {time: '10:00', name: '人民广场', location: '121.47,31.23'}, end_time: '12:00', total_travel_min: 20,
  stops: [{kind: 'place', id: 'offline-poi', name: '上海博物馆东馆', asked: '12:00 上海博物馆', start: '11:00', end: '12:00'}],
  plan_check: {draft_id: 'pcheck123', problems: [], kept_order: true, suggestion: {saves_min: 15, order: ['外滩', '上海博物馆东馆']}}});
const reportButton = (t, text) => descendants(t.get('#plan-report')).find(n => n.tagName === 'BUTTON' && n.textContent === text);

test('清单首次失败展示可补正报告，流结束去掉骨架并恢复按钮，不回灵感页', async () => {
  const t = await setup({withPlancheck: true, chunks: [event(planFailure) + event(done)]});
  await t.evaluate('send("体检我的清单（清单编号 pcheck123）")');
  assert.equal(t.evaluate('itinerary'), null); assert.equal(t.get('#plan-report').hidden, false);
  assert.match(t.get('#plan-report').textContent, /原行程未改/); assert.match(t.get('#plan-report').textContent, /不存在的咖啡店/);
  assert.match(t.get('#head').innerHTML, /先把清单补充完整/); assert.equal(t.get('#inspire').hidden, true);
  for (const id of ['map', 'legend', 'timeline']) assert.equal(t.get('#' + id).hidden, true, id);
  assert.equal(t.evaluate('busy'), false); assert.equal(t.get('#send').disabled, false); assert.equal(t.get('#plan').classList.contains('updating'), false);
  assert.equal(reportButton(t, '回到清单修改').disabled, false); assert.equal(t.errors().length, 0);
});
test('清单失败保留原行程与时间线，只更新报告并恢复主界面', async () => {
  const t = await setup({withPlancheck: true, chunks: [event(planFailure) + event(done)]});
  t.evaluate('itinerary=' + JSON.stringify(checkedPlan()) + ';renderItinerary(itinerary)');
  const previous = t.evaluate('itinerary'), title = t.get('#head').innerHTML, timeline = t.get('#timeline').innerHTML;
  await t.evaluate('send("体检我的清单（清单编号 pcheck123）")');
  assert.equal(t.evaluate('itinerary'), previous); assert.equal(t.get('#head').innerHTML, title); assert.equal(t.get('#timeline').innerHTML, timeline);
  assert.equal(t.get('#timeline').hidden, false); assert.equal(t.get('#map').hidden, false); assert.equal(t.get('#plan-report').hidden, false);
  assert.match(t.get('#plan-report').textContent, /未找到/); assert.equal(reportButton(t, '采用这个顺序'), undefined);
  assert.equal(t.get('#plan').classList.contains('updating'), false); assert.equal(t.evaluate('busy'), false);
});
test('首次缺失补正成功后重新显示地图时间线和成功报告，原文提示经过转义', async () => {
  const fixed = checkedPlan(); fixed.stops[0].asked = '12:00 <img src=x>';
  const t = await setup({withPlancheck: true, chunks: count => count === 1 ? [event(planFailure) + event(done)] : [event({type: 'itinerary', data: fixed}) + event({type: 'done', ok: true})]});
  await t.evaluate('send("体检我的清单（清单编号 pcheck123）")'); await t.evaluate('send("体检我的清单（清单编号 pcorrected）")');
  assert.equal(t.evaluate('itinerary.id'), fixed.id); assert.equal(t.get('#map').hidden, false); assert.equal(t.get('#timeline').hidden, false);
  assert.match(t.get('#plan-report').textContent, /体检通过/); assert.doesNotMatch(t.get('#plan-report').textContent, /未找到/);
  assert.match(t.get('#timeline').innerHTML, /你写的：12:00 &lt;img/); assert.doesNotMatch(t.get('#timeline').innerHTML, /<img src=x>/);
});
test('已收到缺失报告后网络提前结束，仍保留报告与可编辑入口并解除忙碌', async () => {
  const t = await setup({withPlancheck: true, chunks: [event(planFailure)], readError: true}); await t.evaluate('send("体检我的清单（清单编号 pcheck123）")');
  assert.equal(t.errors().length, 1); assert.equal(t.retries().length, 1); assert.equal(t.get('#plan-report').hidden, false);
  assert.equal(reportButton(t, '回到清单修改').disabled, false); assert.equal(t.get('#timeline').hidden, true); assert.equal(t.evaluate('busy'), false);
});
test('浏览攻略的体检报告只读，返回本人行程后恢复本人的建议和编号', async () => {
  const other = checkedPlan(); other.id = 'public-plan'; other.plan_check.draft_id = 'ppublic123';
  const guide = {id: 'gfixture', itinerary: other, title: '参考清单', author_name: '示例', tagline: ''};
  const t = await setup({withPlancheck: true, guide}); t.evaluate('itinerary=' + JSON.stringify(checkedPlan()) + ';renderItinerary(itinerary)');
  const mine = t.evaluate('itinerary'); assert.ok(reportButton(t, '采用这个顺序'));
  await t.document.fire('click', {target: {closest: selector => selector === '[data-open-guide]' ? {dataset: {openGuide: guide.id}} : null}}); await settle();
  assert.equal(t.evaluate('itinerary'), mine); assert.equal(t.evaluate('viewingGuide.id'), guide.id); assert.equal(reportButton(t, '采用这个顺序'), undefined);
  assert.match(t.get('#plan-report').textContent, /参考行程/); t.ctx.TGPlancheck.open(); assert.match(t.get('#plancheck-error').textContent, /回到我的行程/);
  await t.get('#guide-bar').fire('click', {target: {closest: selector => selector === '[data-guide-back]' ? {} : null}});
  assert.equal(t.evaluate('viewingGuide'), null); assert.ok(reportButton(t, '采用这个顺序')); assert.equal(t.requests.filter(r => r.url === '/api/chat').length, 0);
});
test('新会话和新行程清除旧报告的操作入口，单站编辑时不能打开清单提交', async () => {
  const t = await setup({withPlancheck: true}); t.evaluate('itinerary=' + JSON.stringify(checkedPlan()) + ';renderItinerary(itinerary)');
  await t.evaluate('newSession()'); assert.equal(t.get('#plan-report').hidden, true);
  t.ctx.TGStopEdit = {active: () => true, cancel: () => true}; t.ctx.TGPlancheck.open(); assert.match(t.get('#plancheck-error').textContent, /退出单站编辑/);
  t.get('#plancheck-lines').value = '未提交原文\n外滩'; await t.get('#new-trip').fire('click');
  assert.equal(t.ctx.location.href, '/'); assert.equal(descendants(t.body).some(n => n.id === 'plancheck-dialog'), false);
});
test('清单资源先于主脚本加载，报告与三个入口均已接入', async () => {
  const html = fs.readFileSync(new URL('../../frontend/static/index.html', import.meta.url), 'utf8');
  assert.ok(html.indexOf('/static/plancheck.js') < html.indexOf('/static/app.js'));
  assert.ok(html.includes('/static/plancheck.css')); assert.equal((html.match(/data-plancheck/g) || []).length, 3);
  assert.ok(html.includes('id="plan-report"')); assert.ok(html.indexOf('id="plan-report"') < html.indexOf('id="timeline"'));
});

let failures = 0;
for (const {name, body} of cases) {
  try { await body(); console.log('通过：' + name); }
  catch (error) { failures++; console.error('失败：' + name + '\n' + error.message); }
}
assert.equal(failures, 0, `主聊天边界 ${failures} 组失败`);
console.log(`主聊天边界 ${cases.length} 组通过。`);
