/* 运行真实 postcard.js；DOM、寄件接口和同源存储均离线模拟，不调用模型或用户数据库。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {fileURLToPath} from 'node:url';

const source = fs.readFileSync(fileURLToPath(new URL('../../frontend/static/postcard.js', import.meta.url)), 'utf8');
const settle = async () => { for (let i = 0; i < 4; i++) await new Promise(resolve => setImmediate(resolve)); };
class Element {
  constructor(tag = 'div') {
    this.tagName = tag.toUpperCase(); this.children = []; this.parent = null; this.dataset = {};
    this.attrs = {}; this.listeners = {}; this._text = ''; this.value = ''; this.disabled = false; this.open = false;
    this.modalCalls = 0;
    const classes = new Set();
    this.classList = {add: (...values) => values.forEach(value => classes.add(value)), remove: (...values) => values.forEach(value => classes.delete(value))};
  }
  set textContent(value) { this.replaceChildren(); this._text = String(value); }
  get textContent() { return this._text + this.children.map(child => typeof child === 'string' ? child : child.textContent).join(''); }
  set innerHTML(value) { throw new Error('不可解析明信片文字为 HTML：' + value); }
  append(...children) { for (const child of children) { if (typeof child !== 'string') child.parent = this; this.children.push(child); } }
  replaceChildren(...children) {
    for (const child of this.children) if (typeof child !== 'string') child.parent = null;
    this.children = []; this._text = ''; this.append(...children);
  }
  all() { return this.children.flatMap(child => typeof child === 'string' ? [] : [child, ...child.all()]); }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  async fire(type, event = {}) { for (const fn of this.listeners[type] || []) await fn(event); }
  matches(selector) {
    if (selector.startsWith('#')) return this.id === selector.slice(1);
    if (selector === 'button[type="submit"]') return this.tagName === 'BUTTON' && this.type === 'submit';
    if (selector === '[data-postcard-kind]') return Object.hasOwn(this.dataset, 'postcardKind');
    return false;
  }
  closest(selector) { return this.matches(selector) ? this : this.parent?.closest(selector) || null; }
  querySelector(selector) { return this.all().find(el => el.matches(selector)) || null; }
  querySelectorAll(selector) { return this.all().filter(el => el.matches(selector)); }
  showModal() { this.open = true; this.modalCalls++; }
  close() { this.open = false; return this.fire('close'); }
  remove() { if (this.parent) this.parent.children = this.parent.children.filter(el => el !== this); this.parent = null; }
}
const incoming = code => ({code, from_name: code === 'parent-a' ? '甲' : '乙', depth: 1,
  place: {id: 'place-' + code, name: code === 'parent-a' ? '甲的地点' : '乙的地点', icon: '☕'}});
const sentResult = {code: 'sent-a', depth: 2, url: 'https://offline.test/p/sent-a',
  postcard: {...incoming('sent-a'), from_name: '寄件人', note: '<b>寄出的留言</b>', kind: 'friend', guide: {id: 'attached-guide'}}};

async function setup({received = incoming('parent-a')} = {}) {
  const document = new Element('document'), dialog = new Element('dialog'), content = new Element();
  dialog.id = 'guide-dialog'; content.id = 'guide-dialog-content'; dialog.append(content);
  const elements = ['envelope', 'envelope-card', 'received', 'timeline'].map(id => {const el = new Element(); el.id = id; return el;});
  document.append(dialog, ...elements); document.createElement = tag => new Element(tag);
  const data = new Map([['tg_welcome_card', '1'], ['tg_nickname', '寄件人']]);
  if (received) data.set('tg_received', JSON.stringify(received));
  const storage = {getItem: key => data.get(key) ?? null, setItem: (key, value) => data.set(key, String(value)), removeItem: key => data.delete(key)};
  const itinerary = {stops: [{kind: 'place', id: 'p1', name: '当前行程地点', icon: '☕'}]};
  const requests = [];
  const context = vm.createContext({document, localStorage: storage, console,
    $: selector => document.querySelector(selector), busy: false, viewingGuide: null, itinerary, shown: itinerary,
    userId: 'offline-user', sessionId: 'offline-session', APP_NAME: '旅行管家', navigator: {},
    location: {pathname: '/'}, sessionReady: Promise.resolve(), matchMedia: () => ({matches: true}),
    FormData: class {
      constructor(form) { this.entries = form.all().filter(el => el.name && (!['radio', 'checkbox'].includes(el.type) || el.checked)); }
      get(key) { return this.entries.find(el => el.name === key)?.value ?? null; }
      has(key) { return this.entries.some(el => el.name === key); }
    },
    api: (path, options) => {
      assert.equal(path, '/api/postcards');
      let resolve, reject;
      const promise = new Promise((yes, no) => {resolve = yes; reject = no;});
      requests.push({body: JSON.parse(options.body), resolve, reject}); return promise;
    },
    send: () => {throw new Error('不应调用模型发送入口');},
  });
  context.window = context;
  new vm.Script(source, {filename: 'postcard.js'}).runInContext(context); await settle();
  async function open(kind = 'friend', note = '这是留言') {
    const trigger = new Element('button'); trigger.dataset.postcardKind = kind;
    await document.fire('click', {target: trigger});
    const form = content.querySelector('#postcard-form');
    form.all().find(el => el.name === 'note').value = note;
    return form;
  }
  return {document, dialog, content, storage, requests, open,
    submit: form => dialog.fire('submit', {target: form, preventDefault() {}}),
    code: () => JSON.parse(storage.getItem('tg_received') || 'null')?.code ?? null,
  };
}
const assertBookkeeping = t => {
  assert.equal(t.storage.getItem('tg_nickname'), '寄件人');
  assert.deepEqual(JSON.parse(t.storage.getItem('tg_my_guides')), ['attached-guide']);
};

const cases = [
  ['当前表单正常成功、附带攻略记账、匹配接力清理及重复提交保护', async () => {
    const t = await setup(), form = await t.open('friend', '朋友请收下');
    form.all().find(el => el.name === 'from_name').value = '  寄件人  ';
    const pending = t.submit(form); await t.submit(form);
    assert.equal(t.requests.length, 1); assert.equal(form.querySelector('button[type="submit"]').disabled, true);
    assert.equal(t.requests[0].body.parent_code, 'parent-a'); assert.equal(t.requests[0].body.attach_guide, true);
    assert.equal(t.requests[0].body.from_name, '寄件人');
    t.requests[0].resolve(sentResult); await pending;
    assert.equal(t.dialog.open, true); assert.equal(t.dialog.modalCalls, 1);
    assert.match(t.content.textContent, /寄出去了！/); assert.match(t.content.textContent, /<b>寄出的留言<\/b>/);
    assert.match(t.content.textContent, /明信片链接/);
    assert.equal(t.code(), null); assertBookkeeping(t);
  }],
  ['当前失败保留表单和接力、解除提交锁并能重试', async () => {
    const t = await setup(), form = await t.open('next');
    const pending = t.submit(form);
    assert.equal(t.requests[0].body.attach_guide, false);
    t.requests[0].reject(new Error('今天寄得有点多，请明天再来')); await pending;
    assert.equal(t.content.querySelector('#postcard-form'), form);
    assert.match(form.querySelector('#postcard-error').textContent, /今天寄得有点多/);
    assert.equal(form.querySelector('button[type="submit"]').disabled, false);
    assert.equal(form.dataset.saving, undefined); assert.equal(t.code(), 'parent-a');
    assert.equal(t.storage.getItem('tg_my_guides'), null);
    const retry = t.submit(form); assert.equal(t.requests.length, 2);
    t.requests[1].resolve({...sentResult, postcard: {...sentResult.postcard, guide: null}}); await retry;
    assert.match(t.content.textContent, /已放进接力队列/); assert.equal(t.code(), null);
  }],
  ['关闭后旧成功不重开或改写隐藏表单，已成功附带攻略仍记账', async () => {
    const t = await setup(), form = await t.open(); const pending = t.submit(form);
    await t.dialog.close();
    t.requests[0].resolve(sentResult); await pending;
    assert.equal(t.dialog.open, false); assert.equal(t.dialog.modalCalls, 1);
    assert.equal(t.content.querySelector('#postcard-form'), form, '已关闭弹层的旧响应不应换成功页');
    assert.equal(t.code(), null); assertBookkeeping(t);
  }],
  ['关闭后打开新表单，旧成功不能覆盖草稿或按钮状态', async () => {
    const t = await setup(), old = await t.open(); const pending = t.submit(old);
    await t.dialog.close(); const next = await t.open('next', '新表单尚未提交的草稿');
    t.requests[0].resolve(sentResult); await pending;
    assert.equal(t.content.querySelector('#postcard-form'), next);
    assert.equal(next.all().find(el => el.name === 'note').value, '新表单尚未提交的草稿');
    assert.equal(next.querySelector('button[type="submit"]').disabled, false);
    assert.equal(next.dataset.saving, undefined); assert.equal(t.dialog.modalCalls, 2);
    assertBookkeeping(t);
    // 同一共享弹层换成其它模块的表单时，也必须保留当前内容。
    const second = await setup(), oldSecond = await second.open(); const pendingSecond = second.submit(oldSecond);
    await second.dialog.close();
    const other = new Element('form'); other.id = 'guide-publish'; other.append('存成攻略的新草稿');
    second.content.replaceChildren(other); second.dialog.showModal();
    second.requests[0].resolve(sentResult); await pendingSecond;
    assert.equal(second.content.querySelector('#guide-publish'), other); assertBookkeeping(second);
  }],
  ['旧失败只更新原表单，不污染新表单或清理新收到的明信片', async () => {
    const t = await setup(), old = await t.open(); const pending = t.submit(old);
    await t.dialog.close(); const next = await t.open('next', '新草稿');
    t.storage.setItem('tg_received', JSON.stringify(incoming('new-b')));
    t.requests[0].reject(new Error('旧请求失败')); await pending;
    assert.equal(t.content.querySelector('#postcard-form'), next);
    assert.equal(next.querySelector('#postcard-error').textContent, '');
    assert.equal(old.querySelector('#postcard-error').textContent, '旧请求失败');
    assert.equal(next.all().find(el => el.name === 'note').value, '新草稿');
    assert.equal(t.code(), 'new-b');
  }],
  ['成功只消费提交时的接力，不清理等待期间另一标签新收到的明信片', async () => {
    for (const received of [incoming('parent-a'), null]) {
      const t = await setup({received}), form = await t.open(); const pending = t.submit(form);
      assert.equal(t.requests[0].body.parent_code, received ? 'parent-a' : '');
      t.storage.setItem('tg_received', JSON.stringify(incoming('new-b')));
      t.requests[0].resolve(sentResult); await pending;
      assert.equal(t.code(), 'new-b', '提交后新收到的 B 还没有接力，不能被清除');
      assert.match(t.document.querySelector('#received').textContent, /乙的地点/);
      assert.match(t.content.textContent, /寄出去了！/); assertBookkeeping(t);
    }
  }],
];
const failed = [];
for (const [name, test] of cases) {
  try { await test(); console.log('通过：' + name); }
  catch (error) { failed.push(name); console.error('失败：' + name + '：' + error.message.split('\n')[0]); }
}
assert.equal(failed.length, 0, '明信片前端状态失败：' + failed.join('；'));
console.log('M3 明信片提交状态离线检查通过。');
