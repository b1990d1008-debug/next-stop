/* 只用 Node 标准库模拟 DOM 和接口，检查状态与消息，不代替真实浏览器验收。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {fileURLToPath} from 'node:url';

const root = fileURLToPath(new URL('../../', import.meta.url));
const source = name => fs.readFileSync(root + 'frontend/static/' + name, 'utf8');
const seeds = JSON.parse(fs.readFileSync(root + 'seed/guides_editor.json', 'utf8'));
const guide = structuredClone(seeds.find(g => g.id === 'ge-bund-night'));
const own = structuredClone(seeds[0].itinerary);
own.title = '我的原行程';
own.start.name = '我的私人起点';

class Element {
  constructor() {
    this.innerHTML = ''; this.textContent = ''; this.hidden = false; this.disabled = false;
    this.dataset = {}; this.listeners = {}; this.open = false; this.value = ''; this.children = []; this.attributes = {};
    this.offsetWidth = 375; this.scrollTop = 0; this.scrollHeight = 100;
    this.classList = {add() {}, remove() {}, toggle() {}};
  }
  addEventListener(type, callback) { (this.listeners[type] ||= []).push(callback); }
  fire(type, event) { return Promise.all((this.listeners[type] || []).map(f => f(event))); }
  querySelector() { return new Element(); }
  querySelectorAll() { return []; }
  appendChild(child) {
    if (child.parent) child.remove();
    child.removed = false; child.parent = this; this.children.push(child);
  }
  setAttribute(key, value) { this.attributes[key] = value; }
  insertAdjacentHTML(_, html) { this.innerHTML += html; }
  remove() {
    this.removed = true;
    if (this.parent) this.parent.children = this.parent.children.filter(child => child !== this);
    this.parent = null;
  }
  focus() {}
  select() { this.selected = true; }
  showModal() { this.open = true; }
  close() { this.open = false; }
  reportValidity() { return true; }
}
const elements = new Map();
const get = selector => {
  if (!elements.has(selector)) elements.set(selector, new Element());
  return elements.get(selector);
};
const document = new Element();
document.querySelector = get;
const speedButtons = ['fast', 'fine'].map(speed => { const b = new Element(); b.dataset.speed = speed; return b; });
document.querySelectorAll = selector => selector === '#speed button' ? speedButtons
  : selector === '.retry-chat' ? get('#messages').children.flatMap(e => e.children).filter(e => e.className === 'retry-chat') : [];
document.createElement = () => new Element();
document.head = new Element();
const storage = initial => {
  const data = new Map(Object.entries(initial));
  return {getItem: k => data.get(k) ?? null, setItem: (k, v) => data.set(k, String(v)), removeItem: k => data.delete(k)};
};
const localStorage = storage({tg_user: 'test-user', tg_session: 'test-session'});
const sessionStorage = storage({});
const calls = [];
const personaBusy = [];
let missing = false, publishError = '', chatItinerary = null, hour = 13, reduced = false, ticks = 0;
const themes = Array.from({length: 5}, (_, i) => ({id: 't' + i, emoji: '☕', title: '主题' + i, prompt: '主题正文' + i}));
themes[4].fixed_date = '2026-11-21';
const response = (data, ok = true) => ({ok, status: ok ? 200 : 422, json: async () => data});
let slowGuide = null;
let chatText = '', chatDone = null, chatGate = null, chatNetworkError = false, chatStatus = 200;
let chatEvents = null, chatReadHooks = [];
// 长等待用可推进的假时钟；原来的地图/随机动画仍按微任务执行。
const longTimers = new Map();
let timerId = 0, timerNow = 0;
const advanceTimers = ms => {
  timerNow += ms;
  for (const [id, timer] of longTimers) if (timer.at <= timerNow) { longTimers.delete(id); timer.callback(); }
};
const context = vm.createContext({
  console, document, localStorage, sessionStorage, URL, TextDecoder,
  TGPersonas: {setBusy(value) { personaBusy.push(value); }},
  crypto: {randomUUID: () => 'test-user'}, navigator: {},
  location: {pathname: '/g/' + guide.id, href: ''},
  history: {replaceState(_, __, path) { context.location.pathname = path; }},
  matchMedia: query => ({matches: query.includes('reduced-motion') ? reduced : true}),
  confirm: () => true,
  addEventListener() {}, // storage 事件的城市切换行为由 test_m7_city.mjs 覆盖。
  setTimeout: (callback, delay = 0) => {
    const id = ++timerId;
    if (delay === 15000 || delay === 30000 || delay === 45000) longTimers.set(id, {at: timerNow + delay, callback});
    else queueMicrotask(callback);
    return id;
  },
  clearTimeout: id => longTimers.delete(id),
  setInterval: callback => { for (let i = 0; i < 8; i++) queueMicrotask(() => { ticks++; callback(); }); return 1; },
  clearInterval() {},
  Date: class extends Date { constructor(...args) { super(...(args.length ? args : [2026, 10, 11, hour, 0, 0])); } },
  FormData: class { constructor(form) { this.values = form.values; } get(k) { return this.values[k] ?? ''; } has(k) { return Object.hasOwn(this.values, k); } },
  fetch: async (url, options = {}) => {
    calls.push({url, ...options});
    if (url === '/api/config') return response({amap_js_key: ''});
    if (url.startsWith('/api/session/')) return response({messages: [], itinerary: own, profile: {}});
    if (url === '/api/session') return response({session_id: 'test-session'});
    if (url.startsWith('/api/inspire/themes')) return response({themes});
    if (url.startsWith('/api/guides?')) return response({guides: [guide], tags: ['咖啡', '美食', '夜景', '拍照']});
    if (url.startsWith('/api/guides/')) {
      if (options.method === 'DELETE') return response({ok: true});
      if (slowGuide) return slowGuide;
      return missing ? response({detail: '没有这份攻略'}, false) : response(guide);
    }
    if (url === '/api/guides') return publishError ? response({detail: publishError}, false)
      : response({id: 'gnew', card: guide, url: 'http://example.test/g/gnew'});
    if (url === '/api/chat') {
      if (chatGate) await chatGate;
      if (chatNetworkError) throw new Error('network error');
      if (chatStatus !== 200) return {ok: false, status: chatStatus};
      const events = chatEvents || [
        ...(chatItinerary ? [{type: 'itinerary', data: chatItinerary}] : []),
        ...(chatText ? [{type: 'text', text: chatText, partial: false}] : []),
        {type: 'done', ok: false, ...(chatDone || {})},
      ];
      let index = 0;
      return {ok: true, status: 200, body: {getReader: () => ({read: async () => {
        if (chatReadHooks[index]) await chatReadHooks[index]();
        if (index >= events.length) return {done: true};
        return {done: false, value: new TextEncoder().encode('data: ' + JSON.stringify(events[index++]) + '\n\n')};
      }})}};
    }
    throw new Error('未模拟的请求：' + url);
  },
});
context.window = context;
const run = code => vm.runInContext(code, context);
const flush = async () => { for (let i = 0; i < 15; i++) await new Promise(resolve => setImmediate(resolve)); };
const click = async (selector, data = {}) => {
  await document.fire('click', {target: {closest: query => query === selector ? {dataset: data} : null}});
  await flush();
};
const getMessage = () => JSON.parse(calls.filter(c => c.url === '/api/chat').at(-1).body).message;

new vm.Script(source('app.js'), {filename: 'app.js'}).runInContext(context);
new vm.Script(source('guides.js'), {filename: 'guides.js'}).runInContext(context);
await flush();

// 深链接在会话恢复之后打开，预览不改私人起点或自己的行程。
assert.equal(run('itinerary.title'), '我的原行程');
assert.equal(run('shown.id'), guide.itinerary.id);
assert.equal(run('viewingGuide.id'), guide.id);
assert.equal(get('#guide-bar').hidden, false);
assert.ok(!get('#timeline').innerHTML.includes('data-act='));
assert.ok(!get('#timeline').innerHTML.includes('data-along-kw='));
assert.ok(!get('#head').innerHTML.includes('id="save-guide"'));
assert.deepEqual(JSON.parse(localStorage.getItem('tg_saved_guides')), [guide.id]);

// 修改/查看各用自己的对象；普通聊天没有产生新行程时也恢复自己的内容。
await run('send("只是问候")');
assert.equal(run('viewingGuide'), null);
assert.equal(run('shown.title'), '我的原行程');
assert.equal(run('itinerary.start.name'), '我的私人起点');
assert.ok(get('#timeline').innerHTML.includes('data-act="swap"'));
assert.ok(get('#head').innerHTML.includes('id="save-guide"'));
assert.equal(context.location.pathname, '/');

// 两种照着玩消息必须逐字符合约定。
for (const start of ['', '人民广场']) {
  await click('[data-open-guide]', {openGuide: guide.id});
  const form = get('#guide-play');
  form.values = {date: '2026-11-14', time: '16:30', start};
  await form.fire('submit', {preventDefault() {}, target: form});
  await flush();
  assert.equal(getMessage(), `照着攻略「${guide.title}」玩（攻略编号 ${guide.id}），2026-11-14 16:30 ${start ? '从人民广场出发' : '出发，出发点按攻略'}`);
}

// 时间线 SSE 更新自己的行程；来源标签只读字段经过转义。
chatItinerary = structuredClone(own);
chatItinerary.title = '新行程';
chatItinerary.from_guide = {id: guide.id, title: '<script>标题</script>', author_name: '<b>作者</b>'};
await run('send("排一份")');
assert.equal(run('itinerary.title'), '新行程');
assert.equal(run('shown.title'), '新行程');
assert.ok(get('#head h1').innerHTML.includes('&lt;script&gt;标题&lt;/script&gt;'));
assert.ok(!get('#head h1').innerHTML.includes('<script>'));
chatItinerary = null;

// 迟到的预览响应不能盖掉用户已返回的自己的行程。
let release;
slowGuide = new Promise(resolve => { release = resolve; });
await click('[data-open-guide]', {openGuide: guide.id});
await run('send("返回自己的行程")');
release(response(guide));
await flush();
assert.equal(run('viewingGuide'), null);
assert.equal(run('shown.title'), '新行程');
slowGuide = null;

// 收藏保持去重和 30 个上限，404 显示规定文案但保留自己的行程。
localStorage.setItem('tg_saved_guides', JSON.stringify(Array.from({length: 30}, (_, i) => 'g' + i)));
await click('[data-open-guide]', {openGuide: guide.id});
assert.equal(JSON.parse(localStorage.getItem('tg_saved_guides')).length, 30);
await click('[data-open-guide]', {openGuide: guide.id});
assert.equal(JSON.parse(localStorage.getItem('tg_saved_guides')).filter(id => id === guide.id).length, 1);
missing = true;
await click('[data-open-guide]', {openGuide: 'not-found'});
assert.equal(get('#guide-notice').textContent, '这份攻略不存在或已被收回');
assert.equal(get('#inspire').hidden, false);
assert.equal(run('itinerary.title'), '新行程');
missing = false;

// 发布错误保留表单；成功请求只交会话编号及文字，不提交客户端行程。
await run('TGGuides.leaveForChat()');
await click('#save-guide');
assert.ok(get('#guide-dialog-content').innerHTML.includes('name="show_start" type="checkbox">'));
const form = get('#guide-publish');
form.id = 'guide-publish';
form.values = {title: '测试攻略', author_name: '13800138000', tagline: ''};
publishError = '称呼不能包含手机号';
await get('#guide-dialog').fire('submit', {preventDefault() {}, target: form, submitter: {value: 'public'}});
await flush();
assert.equal(get('#publish-error').textContent, publishError);
assert.equal(get('#guide-dialog').open, true);
publishError = '';
form.values.author_name = '小旅';
await get('#guide-dialog').fire('submit', {preventDefault() {}, target: form, submitter: {value: 'public'}});
await flush();
const posted = JSON.parse(calls.filter(c => c.url === '/api/guides').at(-1).body);
assert.equal(posted.show_start, false);
assert.equal(posted.visibility, 'public');
assert.equal(posted.user_id, 'test-user');
assert.ok(!Object.hasOwn(posted, 'itinerary'));
assert.ok(get('#guide-dialog-content').innerHTML.includes('存好了！'));
assert.ok(get('#guide-dialog-content').innerHTML.includes('/api/qr?path='));
assert.ok(!get('#guide-dialog-content').innerHTML.includes('data-open-guide='));
assert.equal(localStorage.getItem('tg_nickname'), '小旅');
assert.deepEqual(JSON.parse(localStorage.getItem('tg_my_guides')), ['gnew']);
await click('[data-delete-guide]', {deleteGuide: 'gnew'});
assert.deepEqual(JSON.parse(localStorage.getItem('tg_my_guides')), []);

// 固定随机数仍连续四次不重复；动画滚动 8 次，减少动态模式不滚动。
run('Math.random = () => 0');
const button = new Element();
button.innerHTML = '🎲 随机来一份';
const randomClick = async () => {
  await document.fire('click', {target: {closest: s => s === '[data-random]' ? button : null}});
  await flush();
};
const picked = [];
for (let i = 0; i < 4; i++) { await randomClick(); picked.push(getMessage()); }
assert.equal(new Set(picked).size, 4);
assert.ok(picked.every(m => m.startsWith('今天')));
assert.equal(ticks, 32);
reduced = true; hour = 15;
await randomClick();
assert.ok(getMessage().startsWith('明天'));
assert.equal(ticks, 32);
run('Math.random = () => 0.999');
sessionStorage.setItem('tg_recent_themes', '[]');
await randomClick();
assert.equal(getMessage(), '11月21号主题正文4');

// 没有自己的行程时聊天失败/没有排程，恢复灵感页而不保留空骨架。
run('itinerary = null; shown = null');
await run('send("不排行程")');
assert.equal(get('#inspire').hidden, false);
assert.equal(get('#timeline').hidden, true);
console.log('M2 前端状态检查通过：深链接/只读隔离/固定消息/SSE/迟到响应/收藏/404/发布错误与隐私/删除/随机与减少动态/空行程恢复。');

// M9 复用同一个 config 请求；单模式下隐藏开关且请求不带 speed。
assert.equal(calls.filter(c => c.url === '/api/config').length, 1);
assert.equal(get('#speed').hidden, true);
assert.ok(!Object.hasOwn(JSON.parse(calls.filter(c => c.url === '/api/chat').at(-1).body), 'speed'));
context.configForTest = {speeds: [
  {key: 'fast', label: '⚡ 快排', model: 'fast-config', typical_seconds: null},
  {key: 'fine', label: '🎯 精排', model: 'fine-config', typical_seconds: null},
], speed_default: 'fine'};
run('setupSpeed(configForTest)');
assert.equal(get('#speed').hidden, false);
assert.equal(run('speed'), 'fine');
assert.equal(get('#speed-hint').textContent, '不着急选它：排完再检查一遍');
const chooseSpeed = async key => get('#speed').fire('click', {target: {closest: () => speedButtons.find(b => b.dataset.speed === key)}});
await chooseSpeed('fast');
assert.equal(localStorage.getItem('tg_speed'), 'fast');
assert.equal(get('#speed-hint').textContent, '赶时间选它：排好就收工');

// 等待时锁住按钮和选择，当前请求保留发送时的 speed；同会话切换不建新会话。
let releaseChat;
chatGate = new Promise(resolve => { releaseChat = resolve; });
chatText = '排好了';
chatDone = {speed: 'fast', model: '<真实模型>', itinerary_seconds: 0};
const sending = run('send("快排一份")');
await flush();
assert.ok(speedButtons.every(b => b.disabled));
assert.equal(personaBusy.at(-1), true);
run('setupSpeed(configForTest)');
assert.ok(speedButtons.every(b => b.disabled));
await chooseSpeed('fine');
assert.equal(run('speed'), 'fast');
releaseChat();
await sending;
chatGate = null;
assert.ok(speedButtons.every(b => !b.disabled));
assert.equal(personaBusy.at(-1), false);
const fastRequest = JSON.parse(calls.filter(c => c.url === '/api/chat').at(-1).body);
assert.equal(fastRequest.speed, 'fast');
const fastBubble = get('#messages').children.filter(e => e.className === 'msg agent').at(-1);
assert.equal(fastBubble.children.at(-1).textContent, '⚡ 快排 · <真实模型> · 0 秒出行程');
assert.equal(fastBubble.children.at(-1).innerHTML, '');
await chooseSpeed('fine');
chatDone = {speed: 'fine', model: 'real-fine', itinerary_seconds: 21.2};
await run('send("把第2站换一家")');
const fineRequest = JSON.parse(calls.filter(c => c.url === '/api/chat').at(-1).body);
assert.equal(fineRequest.speed, 'fine');
assert.equal(fineRequest.session_id, fastRequest.session_id);
assert.equal(fineRequest.user_id, fastRequest.user_id);
assert.equal(get('#messages').children.filter(e => e.className === 'msg agent').at(-1).children.at(-1).textContent,
  '🎯 精排 · real-fine · 21.2 秒出行程');

// 刷新按本机选项恢复；没有出行程时不显示一行假的用时。
run('setupSpeed(configForTest)');
assert.equal(run('speed'), 'fine');
chatDone = {speed: 'fine', model: 'real-fine', itinerary_seconds: null};
await run('send("只聊天")');
assert.equal(get('#messages').children.filter(e => e.className === 'msg agent').at(-1).children.length, 0);
const infoCount = () => get('#messages').children.flatMap(e => e.children).filter(e => e.className === 'runinfo').length;
const infosBeforeFailure = infoCount();
chatNetworkError = true;
await run('send("断线时恢复按钮")');
chatNetworkError = false;
assert.equal(run('busy'), false);
assert.ok(speedButtons.every(b => !b.disabled));
assert.equal(infoCount(), infosBeforeFailure);
const networkErrorBubble = get('#messages').children.filter(e => e.className === 'msg error').at(-1);
assert.equal(networkErrorBubble.innerHTML, '网络断了一下，这次没发成功。');
assert.equal(networkErrorBubble.children.length, 1);
const networkRetry = networkErrorBubble.children[0];
assert.equal(networkRetry.className, 'retry-chat');
assert.equal(networkRetry.textContent, '再试一次');
const networkFailedRequest = JSON.parse(calls.filter(c => c.url === '/api/chat').at(-1).body);
await networkRetry.fire('click', {});
assert.equal(networkRetry.removed, true);
assert.deepEqual(JSON.parse(calls.filter(c => c.url === '/api/chat').at(-1).body), networkFailedRequest);
assert.equal(getMessage(), '断线时恢复按钮');
assert.equal(infoCount(), infosBeforeFailure);

// 会话失效仍提示新建行程，不能被当作普通断网原文重试。
for (const status of [400, 404]) {
  chatStatus = status;
  await run('send("会话失效时保留提示")');
  const sessionErrorBubble = get('#messages').children.filter(e => e.className === 'msg error').at(-1);
  assert.equal(sessionErrorBubble.innerHTML, '会话失效了，点「新行程」再试一次');
  assert.equal(sessionErrorBubble.children.length, 0);
  assert.equal(document.querySelectorAll('.retry-chat').length, 0);
  assert.equal(run('busy'), false);
}
chatStatus = 200;
localStorage.setItem('tg_speed', 'invalid');
run('setupSpeed({...configForTest, speed_default: "fast"})');
assert.equal(run('speed'), 'fast');
run('setupSpeed({speeds: [], speed_default: "fine"})');
assert.equal(get('#speed').hidden, true);
assert.equal(calls.filter(c => c.url === '/api/config').length, 1);
console.log('M9 前端状态检查通过：单模式隐藏/复用配置/默认与本机记忆/等待锁定/配置迟到仍锁定/断线解锁/同会话切换/真实模型与用时/空用时不显示。');

// §14.4：只有 retry=true 的错误在结束后出现按钮，点击原文重发且不换会话。
run('setupSpeed(configForTest)');
await chooseSpeed('fast');
chatText = ''; chatDone = null;
chatEvents = [{type: 'error', text: '<平台断开>', retry: true}, {type: 'done', ok: false}];
let releaseError;
const errorGate = new Promise(resolve => { releaseError = resolve; });
chatReadHooks = [null, () => errorGate];
const failedSending = run('send("  原文重试一份  ")');
await flush();
const retryButtons = () => document.querySelectorAll('.retry-chat');
const errorBubble = get('#messages').children.filter(e => e.className === 'msg error').at(-1);
assert.equal(errorBubble.innerHTML, '&lt;平台断开&gt;');
assert.equal(run('busy'), true);
assert.equal(retryButtons().length, 0);
releaseError(); await failedSending;
assert.equal(retryButtons().length, 1);
const retryButton = retryButtons()[0];
assert.equal(retryButton.textContent, '再试一次');
const failedRequest = JSON.parse(calls.filter(c => c.url === '/api/chat').at(-1).body);
chatEvents = [{type: 'text', text: '重试成功', partial: false}, {type: 'done', ok: true}];
chatReadHooks = [];
let releaseRetry;
chatGate = new Promise(resolve => { releaseRetry = resolve; });
const retrying = retryButton.fire('click', {});
await flush();
assert.equal(retryButton.removed, true);
assert.equal(retryButtons().length, 0);
assert.equal(run('busy'), true);
assert.ok(speedButtons.every(b => b.disabled));
const retriedRequest = JSON.parse(calls.filter(c => c.url === '/api/chat').at(-1).body);
assert.deepEqual(retriedRequest, failedRequest);
assert.equal(retriedRequest.message, '原文重试一份');
releaseRetry(); await retrying; chatGate = null;
assert.equal(run('busy'), false);

// 旧错误按钮在用户开始另一条消息时撤掉，普通错误不产生重试按钮。
chatEvents = [{type: 'error', text: '可以重试', retry: true}];
await run('send("失败的旧消息")');
const oldRetryButton = retryButtons()[0];
chatEvents = [{type: 'error', text: '不能重试'}];
await run('send("另一条消息")');
assert.equal(oldRetryButton.removed, true);
assert.equal(retryButtons().length, 0);
assert.equal(run('lastText'), '另一条消息');

// 连续 15 秒无消息先说明在自动重试，再过 30 秒（共 45 秒）换成“还在等”；
// 任何新事件都清掉提示并重新计时，结束后清掉计时器。
let releaseStatus, releaseFinish;
const statusGate = new Promise(resolve => { releaseStatus = resolve; });
const finishGate = new Promise(resolve => { releaseFinish = resolve; });
chatEvents = [{type: 'status', text: '查天气'}, {type: 'done', ok: true}];
chatReadHooks = [() => statusGate, () => finishGate];
const slowSending = run('send("等平台排程")');
await flush();
const waitingStatus = get('#messages').children.find(e => e.className === 'msg status');
assert.ok(waitingStatus);
advanceTimers(14999);
assert.ok(!waitingStatus.innerHTML.includes('平台'));
advanceTimers(1);
assert.ok(waitingStatus.innerHTML.includes('下一站在想…（平台这会儿比较忙，正在自动重试，请不要刷新页面…）'));
advanceTimers(29999);
assert.ok(waitingStatus.innerHTML.includes('正在自动重试'));
advanceTimers(1);
assert.ok(waitingStatus.innerHTML.includes('下一站在想…（平台有点慢，还在等…请不要刷新）'));
releaseStatus(); await flush();
assert.ok(waitingStatus.innerHTML.includes('正在查天气…'));
assert.ok(!waitingStatus.innerHTML.includes('平台'));
advanceTimers(14999);
assert.ok(!waitingStatus.innerHTML.includes('平台'));
advanceTimers(1);
assert.ok(waitingStatus.innerHTML.includes('正在查天气…（平台这会儿比较忙，正在自动重试，请不要刷新页面…）'));
advanceTimers(30000);
assert.ok(waitingStatus.innerHTML.includes('正在查天气…（平台有点慢，还在等…请不要刷新）'));
releaseFinish(); await slowSending;
assert.equal(waitingStatus.removed, true);
assert.ok(!waitingStatus.innerHTML.includes('平台'));
assert.equal(longTimers.size, 0);
chatEvents = null; chatReadHooks = [];
run('setupSpeed({...configForTest, speeds: configForTest.speeds.map(s => ({...s, typical_seconds: 30}))})');
await chooseSpeed('fast');
assert.equal(get('#speed-hint').textContent, '赶时间选它：排好就收工 · 一般 30 秒出行程');
await chooseSpeed('fine');
assert.equal(get('#speed-hint').textContent, '不着急选它：排完再检查一遍 · 一般 30 秒出行程');
console.log('M9 §14.4 前端状态检查通过：重试按钮等结束才显示/原文同会话重发/旧按钮撤销/无 retry 不显示/45 秒慢提示与事件重置/结束清理/两档新文案。');
