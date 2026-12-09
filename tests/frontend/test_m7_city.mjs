/* M7 城市切换的真实 guides.js 行为测试；DOM、接口和动画时钟全部离线模拟。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {fileURLToPath} from 'node:url';

const source = fs.readFileSync(fileURLToPath(new URL('../../frontend/static/guides.js', import.meta.url)), 'utf8');
class Element {
  constructor() {
    this.listeners = {}; this.dataset = {}; this.hidden = false; this.disabled = false;
    this.value = ''; this._html = ''; this._text = ''; this.open = false;
    const classes = new Set();
    this.classList = {add: value => classes.add(value), remove: value => classes.delete(value),
      contains: value => classes.has(value), toggle() {}};
  }
  set innerHTML(value) { this._html = String(value); this._text = ''; }
  get innerHTML() { return this._html; }
  set textContent(value) { this._text = String(value); this._html = ''; }
  get textContent() { return this._text; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  async fire(type, event) { for (const fn of this.listeners[type] || []) await fn(event); }
  querySelector() { return new Element(); }
  querySelectorAll() { return []; }
  close() { this.open = false; }
}
const deferred = () => {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return {promise, resolve, reject};
};
const settle = async () => { for (let i = 0; i < 6; i++) await new Promise(resolve => setImmediate(resolve)); };
const storage = initial => {
  const data = new Map(Object.entries(initial));
  return {getItem: key => data.get(key) ?? null, setItem: (key, value) => data.set(key, String(value))};
};
const guide = (city, kind = 'editor') => ({id: `${city}-${kind}`, title: `${city}的${kind}攻略`,
  kind, city, duration_min: 120, stop_count: 2, author_name: '测试作者', stops_preview: []});
const themes = city => ({themes: Array.from({length: 4}, (_, i) => ({id: `${city}-${i}`,
  emoji: '☕', title: `${city}主题${i}`, prompt: `在${city}喝咖啡，直接排`}))});

async function setup({reduced = true} = {}) {
  const nodes = new Map();
  const get = selector => { if (!nodes.has(selector)) nodes.set(selector, new Element()); return nodes.get(selector); };
  const document = new Element(), events = new Element();
  const random = [new Element(), new Element()];
  random.forEach(button => { button.innerHTML = '🎲 随机来一份<small>抽一个主题</small>'; });
  document.querySelectorAll = selector => selector === '[data-random]' ? random : [];
  const localStorage = storage({tg_city: '上海', tg_saved_guides: '["saved-beijing"]'});
  const sessionStorage = storage({});
  const requests = [], sent = [], errors = [], intervals = new Map(), timeouts = new Map();
  let nextTimer = 0;
  const defaultList = url => ({guides: url.searchParams.has('ids') ? [guide('北京', 'saved')]
    : [guide(url.searchParams.get('city'), url.searchParams.get('kinds'))], tags: ['咖啡']});
  const controls = {list: defaultList, themes: url => themes(url.searchParams.get('city'))};
  const context = vm.createContext({document, localStorage, sessionStorage, console,
    $: get, busy: false, viewingGuide: null, itinerary: null, shown: null, map: null,
    location: {pathname: '/'}, sessionReady: Promise.resolve(),
    esc: value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c])),
    isMobile: () => false, setTab() {}, renderItinerary() {},
    matchMedia: () => ({matches: reduced}),
    addEventListener: (type, fn) => events.addEventListener(type, fn),
    setInterval: callback => { intervals.set(++nextTimer, callback); return nextTimer; },
    clearInterval: id => intervals.delete(id),
    setTimeout: callback => { timeouts.set(++nextTimer, callback); return nextTimer; },
    clearTimeout: id => timeouts.delete(id),
    api: async path => {
      requests.push(path);
      const url = new URL(path, 'https://offline.test');
      if (url.pathname === '/api/guides') return controls.list(url);
      if (url.pathname === '/api/inspire/themes') return controls.themes(url);
      throw new Error('未模拟的请求：' + path);
    },
    addMsg: (kind, message) => errors.push({kind, message}),
    send: async message => {
      sent.push(message); context.busy = true; context.TGGuides.setBusy(true);
      await Promise.resolve(); context.busy = false; context.TGGuides.setBusy(false);
    },
  });
  context.window = context;
  new vm.Script(source, {filename: 'guides.js'}).runInContext(context);
  await settle();
  return {context, get, random, requests, sent, errors, controls, defaultList, localStorage, sessionStorage, intervals, timeouts,
    async clickRandom(index = 0) {
      await document.fire('click', {target: {closest: selector => selector === '[data-random]' ? random[index] : null}});
      await settle();
    },
    async city(value) { get('#city').value = value; await get('#city').fire('change', {target: get('#city')}); await settle(); },
    async storageCity(value) {
      localStorage.setItem('tg_city', value);
      await events.fire('storage', {key: 'tg_city', storageArea: localStorage}); await settle();
    },
    async frames(count = 8) {
      for (let i = 0; i < count; i++) for (const [id, callback] of [...intervals]) if (intervals.has(id)) callback();
      await settle();
    },
    async finishDelay() { for (const [id, callback] of [...timeouts]) { timeouts.delete(id); callback(); } await settle(); },
  };
}

const cases = [
  ['请求期间换城取消旧主题，旧响应不影响新抽取', async () => {
    const t = await setup(), old = deferred(), next = deferred();
    t.controls.themes = url => url.searchParams.get('city') === '上海' ? old.promise : next.promise;
    await t.clickRandom();
    assert.ok(t.random.every(button => button.disabled));
    await t.city('成都');
    assert.ok(t.random.every(button => !button.disabled), '换城应立即允许重新抽取');
    await t.clickRandom(1);
    old.resolve(themes('上海')); await settle();
    assert.equal(t.sent.length, 0, '旧城市主题不能发送');
    assert.ok(t.random.every(button => button.disabled), '旧任务收尾不能解锁新任务');
    next.resolve(themes('成都')); await settle();
    assert.equal(t.sent.length, 1); assert.match(t.sent[0], /在成都/);
    assert.ok(t.random.every(button => !button.disabled));
    assert.ok(JSON.parse(t.sessionStorage.getItem('tg_recent_themes')).every(id => id.startsWith('成都-')));
  }],
  ['动画及停留期间换城取消计时器，不发送旧城市', async () => {
    const t = await setup({reduced: false}), original = t.random[0].innerHTML;
    await t.clickRandom(); await t.frames(3);
    assert.equal(t.intervals.size, 1);
    await t.city('成都');
    assert.equal(t.intervals.size, 0); assert.equal(t.timeouts.size, 0);
    assert.equal(t.random[0].innerHTML, original); assert.equal(t.sent.length, 0);
    await t.clickRandom(); await t.frames();
    assert.equal(t.timeouts.size, 1);
    await t.city('北京'); await t.finishDelay();
    assert.equal(t.sent.length, 0); assert.equal(t.timeouts.size, 0);
    await t.clickRandom(); await t.frames(); await t.finishDelay();
    assert.equal(t.sent.length, 1); assert.match(t.sent[0], /在北京/);
  }],
  ['跨页或程序修改城市后，旧抽取也不能发送或报错', async () => {
    const t = await setup(), old = deferred(); t.controls.themes = () => old.promise;
    await t.clickRandom(); await t.storageCity('成都市');
    assert.equal(t.get('#city').value, '成都'); assert.equal(t.get('#examples').hidden, true);
    old.reject(new Error('过期的请求失败')); await settle();
    assert.equal(t.sent.length, 0); assert.equal(t.errors.length, 0);
    assert.ok(t.random.every(button => !button.disabled));
    const other = deferred(); t.controls.themes = () => other.promise; await t.clickRandom();
    // 同一页程序写 storage 不会收到 storage 事件，发送前仍须重新核对。
    t.localStorage.setItem('tg_city', '北京'); other.resolve(themes('成都')); await settle();
    assert.equal(t.sent.length, 0); assert.ok(t.random.every(button => !button.disabled));
  }],
  ['换城立即去掉旧攻略，失败保留个人收藏，之后可以恢复', async () => {
    const t = await setup(), saved = t.get('#saved-guides').innerHTML, pending = deferred();
    assert.match(t.get('#editor-guides').innerHTML, /上海/);
    t.controls.list = url => url.searchParams.has('ids') ? t.defaultList(url) : pending.promise;
    await t.city('成都');
    assert.equal(t.get('#editor-section').hidden, true); assert.equal(t.get('#creator-section').hidden, true);
    for (const id of ['#editor-guides', '#creator-guides', '#user-guides']) assert.doesNotMatch(t.get(id).innerHTML, /上海|data-open-guide/);
    assert.match(t.get('#user-guides').innerHTML, /加载/);
    assert.equal(t.get('#saved-guides').innerHTML, saved); assert.equal(t.get('#saved-section').hidden, false);
    pending.reject(new Error('模拟网络失败')); await settle();
    assert.equal(t.get('#editor-section').hidden, true); assert.equal(t.get('#creator-section').hidden, true);
    assert.doesNotMatch(t.get('#user-guides').innerHTML, /上海|data-open-guide/);
    assert.match(t.get('#guide-notice').textContent, /攻略加载失败/);
    assert.equal(t.get('#saved-guides').innerHTML, saved);
    t.controls.list = url => url.searchParams.has('ids') ? t.defaultList(url)
      : {guides: url.searchParams.get('kinds') === 'user' ? [guide('成都', 'user')] : [], tags: []};
    t.context.TGGuides.showInspire(); await settle();
    assert.equal(t.get('#editor-section').hidden, true); assert.equal(t.get('#creator-section').hidden, true);
    assert.match(t.get('#user-guides').innerHTML, /成都/); assert.equal(t.get('#guide-notice').hidden, true);
    assert.equal(t.get('#saved-guides').innerHTML, saved);
    assert.ok(t.requests.filter(path => path.includes('ids=')).every(path => !path.includes('city=')));
  }],
  ['快速换城乱序成功或失败不覆盖当前列表，空城市恢复上海', async () => {
    const t = await setup(), pending = [];
    t.controls.list = url => {
      if (url.searchParams.has('ids')) return t.defaultList(url);
      const request = deferred(); pending.push({url, ...request}); return request.promise;
    };
    await t.city('成都'); await t.city('北京');
    for (const request of pending.filter(r => r.url.searchParams.get('city') === '北京')) request.resolve(t.defaultList(request.url));
    await settle(); assert.match(t.get('#editor-guides').innerHTML, /北京/);
    for (const request of pending.filter(r => r.url.searchParams.get('city') === '成都')) request.resolve(t.defaultList(request.url));
    await settle(); assert.match(t.get('#editor-guides').innerHTML, /北京/); assert.doesNotMatch(t.get('#editor-guides').innerHTML, /成都/);
    await t.city('杭州'); await t.city('深圳');
    for (const request of pending.filter(r => r.url.searchParams.get('city') === '深圳')) request.resolve(t.defaultList(request.url));
    await settle();
    for (const request of pending.filter(r => r.url.searchParams.get('city') === '杭州')) request.reject(new Error('旧城市失败'));
    await settle(); assert.match(t.get('#editor-guides').innerHTML, /深圳/); assert.equal(t.get('#guide-notice').hidden, true);
    t.controls.list = t.defaultList; await t.city('');
    assert.equal(t.get('#city').value, '上海'); assert.equal(t.get('#examples').hidden, false);
    assert.match(t.get('#editor-guides').innerHTML, /上海/);
  }],
];
const failures = [];
for (const [name, test] of cases) {
  try { await test(); console.log('通过：' + name); }
  catch (error) { failures.push(name); console.error('失败：' + name + '：' + error.message); }
}
assert.equal(failures.length, 0, `M7 城市切换失败：${failures.join('；')}`);
console.log('M7 城市切换离线检查通过。');
