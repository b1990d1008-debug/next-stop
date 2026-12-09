/* 实际大屏脚本的离线行为测试。几何模拟覆盖裁剪边界，不代替 1920×1080 浏览器验收。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {fileURLToPath} from 'node:url';

const page = fs.readFileSync(fileURLToPath(new URL('../../frontend/static/wall.html', import.meta.url)), 'utf8');
const source = page.match(/<script>([\s\S]*?)<\/script>/)[1];
const viewportHeight = 1080;
const slideDistance = Number(page.match(/translateY\(-([\d.]+)vh\)/)[1]) * viewportHeight / 100;
const cardGap = Number(page.match(/\.feed\s*\{[^}]*gap:\s*([\d.]+)vh/)[1]) * viewportHeight / 100;
const settle = async () => { for (let i = 0; i < 5; i++) await new Promise(resolve => setImmediate(resolve)); };
const deferred = () => {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return {promise, resolve, reject};
};
const response = (data, ok = true) => ({ok, json: async () => data});
const card = (name, number = 1) => ({created: number, from_name: name, note: '留给你的话',
  place: {name: '一家真实地点', icon: '☕'}, depth: number});
const snapshot = (number, latest = [card('观众' + number, number)]) => ({
  stats: {itineraries_today: number, postcards_total: number, longest_chain: number}, latest,
});

async function setup({feedHeight = 2000} = {}) {
  const geometry = {feedHeight, cardHeight: 120, animating: true};
  class Element {
    constructor(tag = 'div', id = '') {
      this.tagName = tag; this.id = id; this.children = []; this.className = ''; this._text = '';
      this.classList = {
        contains: name => this.className.split(' ').includes(name),
        add: name => { this.className = [...new Set([...this.className.split(' ').filter(Boolean), name])].join(' '); },
      };
    }
    set textContent(value) { this._text = String(value); this.children = []; }
    get textContent() { return this._text + this.children.map(child => child.textContent).join(''); }
    set innerHTML(value) { throw new Error('大屏不应解析用户文字：' + value); }
    append(...children) { for (const child of children) { child.parent = this; this.children.push(child); } }
    replaceChildren(...children) { this.children = []; this._text = ''; this.append(...children); }
    get lastElementChild() { return this.children.at(-1); }
    remove() { this.parent.children = this.parent.children.filter(child => child !== this); }
    getBoundingClientRect() {
      if (this.id === 'feed') return {top: 0, bottom: geometry.feedHeight, height: geometry.feedHeight};
      const index = this.parent.children.indexOf(this);
      // DOMRect 包含 transform。偏移和间距取实际 CSS；布局高度固定在可复现的临界值。
      const offset = geometry.animating && this.classList.contains('new') ? slideDistance : 0;
      const top = index * (geometry.cardHeight + cardGap) - offset;
      return {top, bottom: top + geometry.cardHeight, height: geometry.cardHeight};
    }
  }
  const elements = new Map(['feed', 'n-itineraries', 'n-postcards', 'n-chain', 'qr', 'brand'].map(id => [id, new Element('div', id)]));
  const document = {getElementById: id => elements.get(id), createElement: tag => new Element(tag), title: ''};
  elements.get('qr').src = '/api/qr?path=/';
  const timers = new Map(), requests = [];
  let now = 0;
  const context = vm.createContext({document,
    Date: {now: () => now},
    setInterval: (callback, delay) => { timers.set(delay, callback); return delay; },
    fetch: url => {
      if (url === '/api/config') return Promise.resolve(response({app_name: '<b>旅行管家</b>'}));
      assert.equal(url, '/api/wall');
      const request = deferred(); requests.push(request); return request.promise;
    },
  });
  new vm.Script(source, {filename: 'wall.html'}).runInContext(context);
  await settle();
  return {document, geometry, requests, timers, get: id => elements.get(id),
    async tick(delay) { now += delay; timers.get(delay)(); await settle(); },
    async resolve(index, data, ok = true) { requests[index].resolve(response(data, ok)); await settle(); },
    async reject(index) { requests[index].reject(new Error('模拟网络断开')); await settle(); },
  };
}

const cases = [
  ['持续慢网超过八秒时，在途新请求不能阻止已返回结果显示', async () => {
    const t = await setup();
    await t.tick(8000); // 请求 0 超过一个周期；请求 1 已发出但还没返回。
    await t.resolve(0, snapshot(1));
    assert.equal(t.get('n-postcards').textContent, '1', '较新的请求仍在等待，已返回结果应先展示');
    await t.tick(8000); // 请求 2 已发出，请求 1 随后返回。
    await t.resolve(1, snapshot(2));
    assert.equal(t.get('n-postcards').textContent, '2');
    await t.tick(8000);
    await t.resolve(2, snapshot(3));
    assert.equal(t.get('n-postcards').textContent, '3');
    assert.match(t.get('feed').textContent, /观众3/);
  }],
  ['迟到的旧响应不能倒退数字或恢复已收回的明信片', async () => {
    const t = await setup();
    assert.deepEqual([...t.timers.keys()], [8000, 60000]);
    assert.equal(t.requests.length, 1);
    await t.resolve(0, snapshot(1));
    await t.tick(8000); // 请求 1 等待期间，下一轮照常发起。
    await t.tick(8000);
    await t.resolve(2, snapshot(3, [card('最新观众', 3)]));
    await t.resolve(1, snapshot(2, [card('已收回的明信片', 2)]));
    assert.equal(t.get('n-postcards').textContent, '3');
    assert.match(t.get('feed').textContent, /最新观众/);
    assert.doesNotMatch(t.get('feed').textContent, /已收回/);
  }],
  ['请求失败保持上次内容，下一轮仍能恢复刷新', async () => {
    const t = await setup(); await t.resolve(0, snapshot(5));
    const existing = t.get('feed').children[0];
    await t.tick(8000); await t.reject(1);
    assert.equal(t.get('feed').children[0], existing); assert.equal(t.get('n-chain').textContent, '5');
    await t.tick(8000); await t.resolve(2, {detail: '暂不可用'}, false);
    assert.equal(t.get('feed').children[0], existing);
    await t.tick(8000);
    t.requests[3].resolve({ok: true, json: async () => { throw new SyntaxError('模拟无效 JSON'); }}); await settle();
    assert.equal(t.get('feed').children[0], existing);
    await t.tick(8000); await t.resolve(4, snapshot(6));
    assert.equal(t.get('n-itineraries').textContent, '6');
  }],
  ['按静止位置裁剪，滑入结束后不能露半截卡片', async () => {
    const t = await setup({feedHeight: 635});
    await t.resolve(0, snapshot(0, []));
    await t.tick(8000);
    await t.resolve(1, snapshot(5, Array.from({length: 5}, (_, i) => card('新观众' + i, i + 1))));
    const feed = t.get('feed');
    // 5 张静止底边 660.48，滑入初始底边 617.28；容量 635 只能容纳 4 张。
    assert.ok(5 * 120 + 4 * cardGap > t.geometry.feedHeight);
    assert.ok(5 * 120 + 4 * cardGap - slideDistance < t.geometry.feedHeight);
    assert.ok(feed.children.every(item => item.classList.contains('new')), '保留新卡片滑入动画');
    assert.ok(feed.lastElementChild.getBoundingClientRect().bottom <= t.geometry.feedHeight + 1);
    t.geometry.animating = false;
    const bottom = feed.lastElementChild.getBoundingClientRect().bottom;
    assert.ok(bottom <= t.geometry.feedHeight + 1, `动画结束后最后一张底边 ${bottom} 超过容器 ${t.geometry.feedHeight}`);
    assert.equal(feed.children.length, 4);
  }],
  ['首次不动画、用户文字不解析为 HTML，空列表显示提示', async () => {
    const t = await setup();
    const unsafe = card('<b>名字</b>'); unsafe.note = '<img onerror=alert(1)>'; unsafe.place.name = '<script>地点</script>';
    await t.resolve(0, snapshot(1, [unsafe]));
    assert.equal(t.get('feed').children[0].className, 'card');
    assert.match(t.get('feed').textContent, /<b>名字<\/b>/);
    assert.match(t.get('feed').textContent, /<img onerror=alert\(1\)>/);
    assert.match(t.get('feed').textContent, /<script>地点<\/script>/);
    assert.equal(t.get('brand').textContent, '<b>旅行管家</b>');
    await t.tick(8000); await t.resolve(1, snapshot(0, []));
    assert.match(t.get('feed').textContent, /还没有人留下最后一站/);
  }],
  ['二维码每分钟换新地址，数据轮询仍保持八秒', async () => {
    const t = await setup();
    assert.equal(t.get('qr').src, '/api/qr?path=/');
    await t.tick(60000); assert.equal(t.get('qr').src, '/api/qr?path=/&t=60000');
    await t.tick(60000); assert.equal(t.get('qr').src, '/api/qr?path=/&t=120000');
    assert.equal(t.requests.length, 1);
    await t.tick(8000); assert.equal(t.requests.length, 2);
  }],
];
const failed = [];
for (const [name, test] of cases) {
  try { await test(); console.log('通过：' + name); }
  catch (error) { failed.push(name); console.error('失败：' + name + '：' + error.message); }
}
assert.equal(failed.length, 0, '大屏离线行为失败：' + failed.join('；'));
console.log('M5 大屏离线行为检查通过。');
