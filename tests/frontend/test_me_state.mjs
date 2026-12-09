/* 运行实际足迹脚本；DOM、高德和接口均为隔离模拟，不访问网络或真实数据库。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {fileURLToPath} from 'node:url';

const source = fs.readFileSync(fileURLToPath(new URL('../../frontend/static/me.js', import.meta.url)), 'utf8');
const settle = async () => { for (let i = 0; i < 5; i++) await new Promise(resolve => setImmediate(resolve)); };
const clone = value => JSON.parse(JSON.stringify(value));
const trip = (id = 't-one') => ({id, date: '2026-11-01', weekday: '周日', city: '上海', title: id,
  rating: 0, note: '', stops: [], stop_count: 0, km: 0, travel_min: 0});
const payload = (trips = [], sample = false) => ({sample, trips, pending: [],
  stats: {trips: trips.length, places: 0, km: 0, cities: [], icons: [], travel_hours: 0, spend: 0}});

async function setup({trips = [trip()], mapKey = false, user = 'offline-user'} = {}) {
  let document;
  class Element {
    constructor(tag = 'div') {
      this.tagName = tag.toUpperCase(); this.children = []; this.parent = null; this.className = '';
      this.listeners = {}; this.attrs = {}; this._text = ''; this.hidden = false; this.value = '';
      this.style = {setProperty() {}};
      this.classList = {toggle: (name, on) => {
        const classes = new Set(this.className.split(' ').filter(Boolean));
        if (on) classes.add(name); else classes.delete(name); this.className = [...classes].join(' ');
      }};
    }
    set textContent(value) { this.replaceChildren(); this._text = String(value); }
    get textContent() { return this._text + this.children.map(child => child.textContent).join(''); }
    set innerHTML(value) { throw new Error('足迹文字不可解析为 HTML：' + value); }
    append(...children) { for (const child of children) { child.remove(); child.parent = this; this.children.push(child); } }
    appendChild(child) { this.append(child); return child; }
    replaceChildren(...children) { for (const child of this.children) child.parent = null; this.children = []; this._text = ''; this.append(...children); }
    remove() { if (this.parent) this.parent.children = this.parent.children.filter(el => el !== this); this.parent = null; }
    replaceWith(next) {
      if (!this.parent) return;
      const parent = this.parent, index = parent.children.indexOf(this);
      next.remove(); parent.children[index] = next; next.parent = parent; this.parent = null;
    }
    setAttribute(key, value) { this.attrs[key] = String(value); }
    addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
    fire(type, event = {}) { return Promise.all((this.listeners[type] || []).map(fn => fn({target: this, ...event}))); }
    all() { return this.children.flatMap(child => [child, ...child.all()]); }
    matches(selector) {
      if (selector.startsWith('#')) return this.id === selector.slice(1);
      if (selector.startsWith('.')) return this.className.split(' ').includes(selector.slice(1));
      return this.tagName.toLowerCase() === selector;
    }
    querySelector(selector) { return this.all().find(el => el.matches(selector)) || null; }
    closest(selector) { return selector.split(',').some(s => this.matches(s.trim())) ? this : this.parent?.closest(selector) || null; }
    focus() { document.activeElement = this; }
    blur() { if (document.activeElement === this) document.activeElement = null; return this.fire('blur'); }
  }
  document = new Element('document'); document.activeElement = null;
  document.head = new Element('head'); document.append(document.head);
  document.createElement = tag => new Element(tag);
  const ids = ['load-error', 'sample-banner', 'numbers', 'map-box', 'export', 'empty', 'nums', 'icons', 'totals', 'pending',
    'timeline', 'map-fail', 'export-poster', 'print-page', 'poster-close', 'poster-layer', 'show-sample', 'leave-sample', 'sample-error', 'export-error'];
  const elements = new Map(ids.map(id => {const el = new Element(); el.id = id; document.append(el); return [id, el];}));
  const stored = new Map(trips.map(t => [t.id, clone(t)])), requests = [], sampleRequests = [];
  const listRequests = [], detailRequests = [], pageEvents = new Map();
  const maps = [], timers = new Map(); let timerId = 0, personal = payload(clone(trips)), holdLists = false, holdDetails = false;
  const response = data => ({ok: true, json: async () => clone(data)});
  const context = vm.createContext({document, console, confirm: () => true,
    addEventListener(type, fn) {const listeners = pageEvents.get(type) || []; listeners.push(fn); pageEvents.set(type, listeners);},
    localStorage: {getItem: key => key === 'tg_user' ? user : null, setItem() {}},
    setTimeout: (fn, ms) => {const id = ++timerId; timers.set(id, {fn, ms}); return id;}, clearTimeout: id => timers.delete(id),
    TGFlyMap: {COLORS: ['#7cc4ff'], STYLE: 'offline-style', draw: map => {map.drawn++; return {clear() {}, focus() {}};}},
    fetch: (url, opts = {}) => {
      if (url === '/api/config') return Promise.resolve(response({amap_js_key: mapKey ? 'offline-fixture' : ''}));
      if (url === '/api/trips/offline-user') {
        const result = clone(personal);
        return new Promise((resolve, reject) => {
          const request = {succeed: (value = result) => resolve(response(value)), fail: () => reject(new Error('模拟刷新失败'))};
          listRequests.push(request); if (!holdLists) request.succeed();
        });
      }
      if (url === '/api/trips-sample') return new Promise(resolve => sampleRequests.push({resolve: data => resolve(response(data))}));
      if (!opts.method) return new Promise(resolve => {
        const request = {succeed: (stops = []) => resolve(response({itinerary: {stops}}))};
        detailRequests.push(request); if (!holdDetails) request.succeed();
      });
      assert.equal(opts.method, 'POST');
      const id = url.split('/').at(-1), patch = JSON.parse(opts.body);
      return new Promise((resolve, reject) => requests.push({id, patch,
        succeed() {Object.assign(stored.get(id), patch); const current = personal.trips.find(t => t.id === id); if (current) Object.assign(current, patch); resolve(response({trip: stored.get(id)}));},
        fail() {reject(new Error('模拟保存失败'));},
      }));
    },
  });
  context.window = context;
  const fakeAmap = {Map: class {
    constructor() {this.destroyed = false; this.handlers = new Map(); this.history = []; this.drawn = 0; maps.push(this);}
    on(type, fn) {this.handlers.set(type, fn); this.history.push(fn);}
    off(type, fn) {if (this.handlers.get(type) === fn) this.handlers.delete(type);}
    complete() {this.handlers.get('complete')?.();}
    destroy() {this.destroyed = true;}
  }};
  new vm.Script(source, {filename: 'me.js'}).runInContext(context); await settle();
  return {requests, stored, maps, timers, document, sampleRequests, listRequests, detailRequests,
    get: id => elements.get(id), card: (i = 0) => elements.get('timeline').children[i],
    setPersonal: value => {personal = value;},
    setUser: value => {user = value;},
    holdLists: () => {holdLists = true;}, holdDetails: () => {holdDetails = true;},
    async pageShow(persisted = true) {for (const fn of pageEvents.get('pageshow') || []) fn({persisted}); await settle();},
    clickHeart(n, i = 0) {return this.card(i).querySelector('.hearts').children[n - 1].fire('click');},
    async editNote(i = 0) {await this.card(i).querySelector('.trip-note').children[0].fire('click'); return this.card(i).querySelector('input');},
    async loadScript() {context.AMap = fakeAmap; const script = document.head.children[0]; script.onload(); await settle();},
    async sample(value = payload([trip('sample-one')], true)) {const action = elements.get('show-sample').fire('click'); await settle(); sampleRequests.at(-1).resolve(value); await action; await settle();},
    rating(i = 0) {return this.card(i).querySelector('.hearts').children.filter(el => el.className.split(' ').includes('on')).length;},
  };
}

const cases = [
  ['浏览器恢复足迹页后读取新记录和统计；首次 pageshow 不重复读取', async () => {
    const t = await setup(); assert.equal(t.listRequests.length, 1);
    await t.pageShow(false); assert.equal(t.listRequests.length, 1);
    t.setPersonal(payload([trip('t-new'), trip()])); await t.pageShow();
    assert.equal(t.listRequests.length, 2); assert.equal(t.get('timeline').children.length, 2);
    assert.equal(t.card().querySelector('h3').textContent, 't-new');
    assert.equal(t.get('nums').children[0].textContent, '2次出行');
  }],
  ['首次空足迹返回时重新读取规划页新建的浏览器身份，不在足迹页创建身份', async () => {
    const t = await setup({trips: [], user: ''}); assert.equal(t.listRequests.length, 0);
    t.setUser('offline-user'); t.setPersonal(payload([trip()])); await t.pageShow();
    assert.equal(t.listRequests.length, 1); assert.equal(t.get('timeline').children.length, 1);
  }],
  ['返回时保留未提交感想，保存后才更新新增足迹；不自动提交输入', async () => {
    const t = await setup(), input = await t.editNote(); input.value = '尚未提交的感想';
    t.setPersonal(payload([trip('t-new'), trip()])); await t.pageShow();
    assert.equal(t.card().querySelector('input'), input); assert.equal(input.value, '尚未提交的感想');
    assert.equal(t.requests.length, 0); assert.equal(t.listRequests.length, 1);
    const saved = input.blur(); await settle(); t.requests[0].succeed(); await saved; await settle();
    assert.equal(t.listRequests.length, 2); assert.equal(t.card().querySelector('h3').textContent, 't-new');
    assert.match(t.card(1).textContent, /尚未提交的感想/);
  }],
  ['返回时等全部排队评分和感想写完，只读取最终结果', async () => {
    const t = await setup(), first = t.clickHeart(1), last = t.clickHeart(5), input = await t.editNote();
    input.value = '排队保存的感想'; const note = input.blur(); await t.pageShow();
    assert.equal(t.listRequests.length, 1); t.requests[0].succeed(); await first; await settle();
    assert.equal(t.listRequests.length, 1); t.requests[1].succeed(); await last; await settle();
    assert.equal(t.listRequests.length, 1); t.requests[2].succeed(); await note; await settle();
    assert.equal(t.listRequests.length, 2); assert.equal(t.rating(), 5); assert.match(t.card().textContent, /排队保存的感想/);
  }],
  ['返回时评分失败仍保留原因，成功重试后才刷新', async () => {
    const t = await setup(), failed = t.clickHeart(3); await t.pageShow();
    t.requests[0].fail(); await failed; await settle();
    assert.equal(t.listRequests.length, 1); assert.match(t.card().textContent, /模拟保存失败/);
    const retry = t.clickHeart(3); await settle(); t.requests[1].succeed(); await retry; await settle();
    assert.equal(t.listRequests.length, 2); assert.equal(t.rating(), 3);
  }],
  ['返回时感想保存失败保留最新草稿，主动取消后可继续刷新', async () => {
    const t = await setup(), input = await t.editNote(); input.value = '保存失败的草稿';
    const saved = input.blur(); await t.pageShow(); input.value = '继续输入的草稿';
    t.requests[0].fail(); await saved; await settle();
    assert.equal(t.card().querySelector('input'), input); assert.equal(input.value, '继续输入的草稿');
    assert.equal(t.listRequests.length, 1); await input.fire('keydown', {key: 'Escape'}); await settle();
    assert.equal(t.listRequests.length, 2); assert.equal(t.card().querySelector('input'), null);
  }],
  ['返回读取期间开始且完成的评分不会被早先读取结果覆盖', async () => {
    const t = await setup(); t.holdLists(); await t.pageShow();
    const saved = t.clickHeart(4); await settle(); t.requests[0].succeed(); await saved;
    t.listRequests[1].succeed(); await settle();
    assert.equal(t.rating(), 4); assert.equal(t.listRequests.length, 3);
    t.listRequests[2].succeed(); await settle(); assert.equal(t.rating(), 4);
  }],
  ['返回读取失败保留原卡片并可重试；等待读取时新草稿也不会被擦掉', async () => {
    const t = await setup(); t.holdLists(); const old = t.card(); await t.pageShow();
    t.listRequests[1].fail(); await settle(); assert.equal(t.card(), old);
    assert.match(t.get('load-error').textContent, /原记录和编辑已保留/);
    await t.get('load-error').querySelector('button').fire('click'); await settle();
    const input = await t.editNote(); input.value = '读取时输入的草稿';
    t.listRequests[2].succeed(payload([trip('t-new'), trip()])); await settle();
    assert.equal(t.card(), old); assert.equal(t.card().querySelector('input'), input); assert.equal(input.value, '读取时输入的草稿');
    t.setPersonal(payload([trip('t-new'), trip()])); await input.fire('keydown', {key: 'Escape'}); await settle();
    assert.equal(t.listRequests.length, 4); t.listRequests[3].succeed(); await settle();
    assert.equal(t.card().querySelector('h3').textContent, 't-new');
  }],
  ['旧详情在返回刷新后迟到，不进入新快照缓存；展开时间表不丢当前感想输入', async () => {
    const t = await setup(); t.holdDetails();
    const oldDetail = t.card().querySelector('.trip-actions').children[0].fire('click'); await settle();
    const updated = trip(); updated.title = '最新足迹'; t.setPersonal(payload([updated])); await t.pageShow();
    t.detailRequests[0].succeed([{start: '10:00', end: '11:00', name: '旧地点'}]); await oldDetail;
    assert.equal(t.card().querySelector('.trip-table'), null);
    const input = await t.editNote(); input.value = '不应被时间表擦掉';
    const detail = t.card().querySelector('.trip-actions').children[0].fire('click'); await settle();
    assert.equal(t.detailRequests.length, 2); t.detailRequests[1].succeed([{start: '12:00', end: '13:00', name: '新地点'}]); await detail;
    assert.equal(t.card().querySelector('input'), input); assert.equal(input.value, '不应被时间表擦掉');
    assert.match(t.card().textContent, /新地点/); assert.doesNotMatch(t.card().textContent, /旧地点/);
  }],
  ['返回期间切到示例后，旧刷新结果不覆盖示例；地图只画最新足迹', async () => {
    const t = await setup({mapKey: true}); await t.loadScript(); const currentMap = t.maps[0];
    t.holdLists(); await t.pageShow(); await t.sample(); const sample = t.card();
    t.listRequests[1].succeed(payload([trip('t-new')])); await settle();
    assert.equal(t.card(), sample); assert.equal(t.get('sample-banner').hidden, false);
    currentMap.complete(); await settle(); assert.equal(currentMap.drawn, 1);
    await t.pageShow(); t.listRequests[2].succeed(payload([])); await settle();
    assert.equal(currentMap.destroyed, true); assert.equal(t.timers.size, 0); assert.equal(t.get('empty').hidden, false);
  }],
  ['同一足迹按点击顺序写入，最后评分不会倒退；再点同一颗清零', async () => {
    const t = await setup(); const first = t.clickHeart(1), last = t.clickHeart(5); await settle();
    assert.equal(t.requests.length, 1, '同一足迹第二次保存必须等第一次结束');
    t.requests[0].succeed(); await first; await settle();
    assert.equal(t.requests.length, 2); assert.equal(t.requests[1].patch.rating, 5);
    t.requests[1].succeed(); await last; assert.equal(t.stored.get('t-one').rating, 5); assert.equal(t.rating(), 5);
    const clear = t.clickHeart(5); await settle(); assert.equal(t.requests[2].patch.rating, 0);
    t.requests[2].succeed(); await clear; assert.equal(t.rating(), 0);
  }],
  ['快速重复点同一颗心，按最后一次意图清零', async () => {
    const t = await setup(); const first = t.clickHeart(3), clear = t.clickHeart(3); await settle();
    assert.equal(t.requests.length, 1); t.requests[0].succeed(); await first; await settle();
    assert.equal(t.requests[1].patch.rating, 0); t.requests[1].succeed(); await clear;
    assert.equal(t.stored.get('t-one').rating, 0); assert.equal(t.rating(), 0);
  }],
  ['评分与感想共用同一保存顺序，正在输入的新感想不被评分响应擦掉', async () => {
    const t = await setup(); const rating = t.clickHeart(4); await settle();
    const input = await t.editNote(); input.value = '正在写的新感想';
    t.requests[0].succeed(); await rating;
    assert.equal(t.card().querySelector('input'), input); assert.equal(input.value, '正在写的新感想');
    const saveNote = input.blur(); const nextRating = t.clickHeart(2); await settle();
    assert.equal(t.requests.length, 2); assert.deepEqual(t.requests[1].patch, {note: '正在写的新感想'});
    t.requests[1].succeed(); await saveNote; await settle(); assert.equal(t.requests.length, 3);
    t.requests[2].succeed(); await nextRating;
    assert.deepEqual({rating: t.stored.get('t-one').rating, note: t.stored.get('t-one').note}, {rating: 2, note: '正在写的新感想'});
    assert.equal(t.rating(), 2); assert.match(t.card().textContent, /正在写的新感想/);
  }],
  ['感想保存期间再次修改并离开输入框，仍保存最后输入', async () => {
    const t = await setup(); const input = await t.editNote(); input.value = '第一句';
    const first = input.blur(); await settle(); input.focus(); input.value = '最后一句'; const last = input.blur();
    t.requests[0].succeed(); await settle(); assert.equal(t.requests.length, 2);
    assert.equal(t.requests[1].patch.note, '最后一句'); t.requests[1].succeed(); await Promise.all([first, last]); await settle();
    assert.equal(t.stored.get('t-one').note, '最后一句'); assert.match(t.card().textContent, /最后一句/);
    assert.equal(t.card().querySelector('input'), null);
  }],
  ['保存失败不会堵住后续保存，不同足迹可各自保存', async () => {
    const t = await setup({trips: [trip(), trip('t-two')]});
    const first = t.clickHeart(1), next = t.clickHeart(5), other = t.clickHeart(2, 1); await settle();
    assert.deepEqual(t.requests.map(r => r.id), ['t-one', 't-two']);
    t.requests[0].fail(); await first; await settle(); assert.equal(t.requests.length, 3);
    assert.equal(t.requests[2].patch.rating, 5); t.requests[2].succeed(); t.requests[1].succeed();
    await Promise.all([next, other]); assert.equal(t.rating(), 5); assert.equal(t.rating(1), 2);
  }],
  ['感想失败保留最新草稿和中文原因，重试成功后收起；重复失焦不多写', async () => {
    const t = await setup(), input = await t.editNote(); input.value = '第一份草稿';
    const first = input.blur(); await input.blur(); await settle(); assert.equal(t.requests.length, 1);
    input.focus(); input.value = '还没提交的新草稿'; t.requests[0].fail(); await first;
    assert.equal(t.card().querySelector('input'), input); assert.equal(input.value, '还没提交的新草稿');
    assert.match(t.card().querySelector('.trip-note').textContent, /模拟保存失败/);
    const retry = input.blur(); await settle(); assert.equal(t.requests[1].patch.note, '还没提交的新草稿');
    t.requests[1].succeed(); await retry;
    assert.equal(t.card().querySelector('input'), null); assert.match(t.card().textContent, /还没提交的新草稿/);
    assert.doesNotMatch(t.card().textContent, /模拟保存失败/);
  }],
  ['评分失败后还有感想等待时，再点同一颗是重试，不误判为清零', async () => {
    const t = await setup(); const failed = t.clickHeart(3); const input = await t.editNote(); input.value = '感想';
    const note = input.blur(); await settle(); t.requests[0].fail(); await failed; await settle();
    const retry = t.clickHeart(3); t.requests[1].succeed(); await note; await settle();
    assert.equal(t.requests[2].patch.rating, 3); t.requests[2].succeed(); await retry; assert.equal(t.rating(), 3);
  }],
  ['感想保存中展开时间表，成功后当前卡片也显示已保存文字', async () => {
    const t = await setup(), input = await t.editNote(); input.value = '等待保存的感想';
    const saved = input.blur(); await settle(); await t.card().querySelector('.trip-actions').children[0].fire('click');
    t.requests[0].succeed(); await saved;
    assert.match(t.card().textContent, /等待保存的感想/); assert.equal(t.stored.get('t-one').note, '等待保存的感想');
  }],
  ['旧记录的迟到保存不能替换示例卡片或覆盖重新加载的同编号记录', async () => {
    const t = await setup(); const old = t.clickHeart(4); await settle(); await t.sample();
    const sampleCard = t.card(); t.requests[0].succeed(); await old;
    assert.equal(t.card(), sampleCard); assert.equal(t.card().querySelector('.hearts'), null);
    await t.get('leave-sample').fire('click'); const pending = t.clickHeart(3); await settle();
    const refreshed = trip(); refreshed.note = '刷新后的记录'; refreshed.rating = 5;
    t.setPersonal(payload([refreshed])); await t.get('leave-sample').fire('click'); const current = t.card();
    t.requests[1].succeed(); await pending;
    assert.equal(t.card(), current); assert.equal(t.rating(), 5); assert.match(t.card().textContent, /刷新后的记录/);
  }],
  ['地图脚本还没加载时离开示例，不应在隐藏容器创建地图', async () => {
    const t = await setup({trips: [], mapKey: true}); await t.sample();
    await t.get('leave-sample').fire('click'); await t.loadScript();
    assert.equal(t.maps.length, 0); assert.equal(t.timers.size, 0);
  }],
  ['脚本加载中退出再进入，只创建当前地图；十五秒提示后仍可完成', async () => {
    const t = await setup({trips: [], mapKey: true}); await t.sample();
    await t.get('leave-sample').fire('click'); await t.sample(); await t.loadScript();
    assert.equal(t.maps.length, 1); assert.equal(t.timers.size, 1);
    const timer = [...t.timers.values()][0]; assert.equal(timer.ms, 15000); timer.fn();
    assert.equal(t.get('map-fail').hidden, false);
    t.maps[0].complete(); await settle(); assert.equal(t.get('map-fail').hidden, true);
    assert.equal(t.maps[0].drawn, 1); assert.equal(t.timers.size, 0);
  }],
  ['关闭正在初始化的地图清理计时器，迟到 complete 不会污染新地图', async () => {
    const t = await setup({trips: [], mapKey: true}); await t.sample(); await t.loadScript();
    const old = t.maps[0], staleComplete = old.history[0];
    await t.get('leave-sample').fire('click'); assert.equal(old.destroyed, true); assert.equal(t.timers.size, 0);
    await t.sample(); assert.equal(t.maps.length, 2); const latest = t.maps[1];
    staleComplete(); await settle(); assert.equal(old.drawn, 0); assert.equal(t.timers.size, 1);
    latest.complete(); await settle(); assert.equal(latest.drawn, 1); assert.equal(t.timers.size, 0);
  }],
  ['地图脚本失败后再进示例可重试，未创建的地图不残留计时器', async () => {
    const t = await setup({trips: [], mapKey: true}); await t.sample();
    t.document.head.children[0].onerror(); await settle();
    assert.equal(t.get('map-fail').hidden, false); assert.equal(t.maps.length, 0); assert.equal(t.timers.size, 0);
    await t.get('leave-sample').fire('click'); await t.sample(); await t.loadScript();
    assert.equal(t.maps.length, 1); t.maps[0].complete(); await settle();
    assert.equal(t.maps[0].drawn, 1); assert.equal(t.get('map-fail').hidden, true); assert.equal(t.timers.size, 0);
  }],
];
const failed = [];
for (const [name, test] of cases) {
  try {await test(); console.log('通过：' + name);}
  catch (error) {failed.push(name); console.error('失败：' + name + '：' + error.message.split('\n')[0]);}
}
assert.equal(failed.length, 0, '足迹离线行为失败：' + failed.join('；'));
console.log(`M10 足迹离线行为检查通过：${cases.length} 组。`);
