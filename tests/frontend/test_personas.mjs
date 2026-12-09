/* 人群场景的 DOM / 接口模拟；不调模型，不代替真实浏览器验收。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {fileURLToPath} from 'node:url';

const root = fileURLToPath(new URL('../../', import.meta.url));
const source = fs.readFileSync(root + 'frontend/static/personas.js', 'utf8');
const seed = JSON.parse(fs.readFileSync(root + 'seed/personas.json', 'utf8'));
class Element {
  constructor(tag = 'div') {
    this.tagName = tag; this.children = []; this.dataset = {}; this.attrs = {};
    this.listeners = {}; this.textContent = ''; this.id = ''; this.disabled = false;
    this.valid = true; this.open = false; this.modalCalls = 0;
  }
  set value(value) { this._value = String(value); }
  get value() { return this._value || ''; }
  set innerHTML(value) { throw new Error('人群模块不应把用户文字插进 HTML：' + value); }
  append(...nodes) { for (const n of nodes) { n.parent = this; this.children.push(n); } }
  replaceChildren(...nodes) { this.children = []; this.append(...nodes); }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  async fire(type, event) { for (const fn of this.listeners[type] || []) await fn(event); }
  all() { return this.children.flatMap(n => [n, ...n.all()]); }
  closest(selector) { return selector === '[data-persona]' && this.dataset.persona ? this : this.parent?.closest(selector); }
  get elements() { return {namedItem: name => this.all().find(n => n.name === name)}; }
  reportValidity() { this.validityChecked = true; return this.valid; }
  focus() { this.focused = true; }
  showModal() { this.open = true; this.modalCalls++; }
  close() { this.open = false; }
}
const settle = async () => { for (let i = 0; i < 5; i++) await new Promise(resolve => setImmediate(resolve)); };
async function setup({time = '2026-11-14T13:59:00', saved = '', delayed = false, fail = false} = {}) {
  const document = new Element('document');
  const welcome = new Element(), inspire = new Element(), dialog = new Element('dialog'), content = new Element();
  welcome.dataset.personas = ''; inspire.dataset.personas = '';
  dialog.id = 'guide-dialog'; content.id = 'guide-dialog-content';
  dialog.append(content); document.append(welcome, inspire, dialog);
  document.createElement = tag => new Element(tag);
  document.querySelector = selector => document.all().find(n => n.id === selector.slice(1)) || null;
  document.querySelectorAll = selector => {
    if (selector === '[data-personas]') return [welcome, inspire];
    if (selector === '[data-persona], #persona-form button') return document.all().filter(n =>
      n.dataset.persona || n.tagName === 'button' && n.parent?.id === 'persona-form');
    throw new Error('未模拟的选择器：' + selector);
  };
  const stored = new Map([['tg_last_start', saved]]), sent = [], requests = [];
  let resolveApi;
  const response = delayed ? new Promise(resolve => { resolveApi = resolve; }) : Promise.resolve({personas: seed});
  const ctx = vm.createContext({document, console, busy: false,
    $: selector => document.querySelector(selector),
    localStorage: {getItem: k => stored.get(k) ?? null, setItem: (k, v) => stored.set(k, String(v))},
    Date: class extends Date { constructor(...args) { super(...(args.length ? args : [time])); } },
    FormData: class { constructor(form) { this.form = form; } get(name) { return this.form.elements.namedItem(name).value; } },
    api: path => { requests.push(path); return fail ? Promise.reject(new Error('模拟网络失败')) : response; },
    send: message => { sent.push(message); ctx.busy = true; ctx.TGPersonas.setBusy(true); },
  });
  ctx.window = ctx;
  new vm.Script(source, {filename: 'personas.js'}).runInContext(ctx);
  await settle();
  const cards = host => host.all().filter(n => n.dataset.persona);
  const click = async (id, host = welcome) => document.fire('click', {target: cards(host).find(n => n.dataset.persona === id)});
  const form = () => document.querySelector('#persona-form');
  const input = name => form().elements.namedItem(name);
  const submit = async () => dialog.fire('submit', {target: form(), preventDefault() {}});
  return {ctx, document, welcome, inspire, dialog, content, stored, sent, requests, cards, click, form, input, submit,
    ready: async () => { resolveApi({personas: seed}); await settle(); }};
}

const t = await setup();
assert.deepEqual(t.requests, ['/api/inspire/personas']);
for (const host of [t.welcome, t.inspire]) {
  assert.equal(host.children[0].textContent, '和谁去？点一个，我来排');
  assert.equal(t.cards(host).length, 8);
  assert.deepEqual(t.cards(host).map(n => n.dataset.persona), seed.map(p => p.id));
}
await t.click('students');
assert.equal(t.dialog.open, true);
assert.equal(t.content.children[0].textContent, '🎓 学生党周末');
assert.equal(t.content.children[1].textContent, seed[0].plan);
assert.equal(t.input('date').value, '2026-11-14');
assert.equal(t.input('date').attrs.min, '2026-11-14');
assert.equal(t.input('time').value, '14:00');
assert.equal(t.input('people').value, '4');
assert.equal(t.input('budget').value, '200');
assert.equal(t.input('start').attrs.maxlength, '30');
assert.equal(t.input('start').attrs.placeholder, '地铁站、商场、学校都行，例如：五角场');
assert.equal(t.input('start').required, true);
assert.equal(t.input('people').attrs.min, '1');
assert.equal(t.input('people').attrs.max, '12');
assert.equal(t.input('budget').attrs.min, '50');
assert.equal(t.input('budget').attrs.max, '2000');
assert.equal(t.input('budget').attrs.step, '50');
assert.equal(t.form().children.at(-1).textContent, '就按这个排');

// 空白也算没有出发点，不能靠浏览器原生校验吞掉指定的提示。
for (const empty of ['', ' \r\n ']) {
  t.input('start').value = empty;
  await t.submit();
  assert.equal(t.sent.length, 0);
  assert.equal(t.document.querySelector('#persona-start-error').textContent, '先告诉我从哪出发');
  assert.equal(t.dialog.open, true);
}
t.input('start').value = ' \n五角\r\n场  ';
t.form().valid = false;
await t.submit();
assert.equal(t.sent.length, 0);
assert.equal(t.form().validityChecked, true);
t.form().valid = true;
await t.submit();
const example = '2026-11-14 14:00 从五角场出发，几个同学周末一起玩，一共 4 个人。先找一家评分高的桌游或密室玩两三个小时，再吃一顿实惠的晚饭，最后去 KTV 唱歌。全程人均 200 元以内，直接排';
assert.deepEqual(t.sent, [example]);
assert.equal(t.stored.get('tg_last_start'), '五角场');
assert.equal(t.dialog.open, false);
assert.ok(t.cards(t.inspire).every(n => n.disabled));
await t.submit();
await t.click('kids', t.inspire);
assert.equal(t.sent.length, 1);
assert.equal(t.dialog.modalCalls, 1);
t.ctx.busy = false; t.ctx.TGPersonas.setBusy(false);
await t.click('kids', t.inspire);
assert.equal(t.input('start').value, '五角场');
assert.equal(t.input('people').value, '3');
assert.equal(t.input('time').value, '10:00');
assert.equal(t.input('budget').value, '250');

for (const [time, expected] of [
  ['2026-11-14T13:59:00', '2026-11-14'], ['2026-11-14T14:00:00', '2026-11-15'],
  ['2026-12-31T14:00:00', '2027-01-01'],
]) {
  const test = await setup({time});
  await test.click('students');
  assert.equal(test.input('date').value, expected);
  assert.equal(test.input('date').attrs.min, time.slice(0, 10));
}
// localStorage 可能被写入任意文字，必须用 value / textContent 展示。
const unsafe = '<img src=x onerror=alert(1)>';
const safe = await setup({saved: unsafe});
await safe.click('solo');
assert.equal(safe.input('start').value, unsafe);
await safe.submit();
assert.ok(safe.sent[0].includes(`从${unsafe}出发`));

const late = await setup({delayed: true});
late.ctx.busy = true; late.ctx.TGPersonas.setBusy(true);
await late.ready();
assert.ok(late.cards(late.welcome).every(n => n.disabled));
await late.click('students');
assert.equal(late.dialog.open, false);
late.ctx.busy = false; late.ctx.TGPersonas.setBusy(false);
await late.click('students');
assert.equal(late.dialog.open, true);
const broken = await setup({fail: true});
assert.equal(broken.sent.length, 0);
assert.ok(broken.welcome.children[0].textContent.includes('请刷新再试'));
assert.ok(broken.inspire.children[0].textContent.includes('请刷新再试'));
console.log('M12 前端模拟通过：两处八卡/表单默认与限制/固定消息逐字一致/空出发点不发送/日期14点与跨年边界/上次起点和安全展示/忙碌及迟到接口禁用/重复提交/加载失败。');
