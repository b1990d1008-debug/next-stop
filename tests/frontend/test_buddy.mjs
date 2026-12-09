/* 执行实际旅伴前端；存储与 DOM 为隔离替身，不请求模型、地图或真实服务。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const source = fs.readFileSync(new URL('../../frontend/static/buddy.js', import.meta.url), 'utf8');
class Element {
  constructor(tag = 'div') {this.tagName = tag; this.children = []; this.parent = null; this.listeners = {}; this.attributes = {}; this.value = ''; this.open = false; this._text = '';}
  set innerHTML(_) {throw new Error('旅伴文字不能解析为 HTML');}
  set textContent(value) {this.replaceChildren(); this._text = String(value);}
  get textContent() {return this._text + this.children.map(c => c.textContent).join('');}
  append(...children) {for (const child of children) {child.remove(); child.parent = this; this.children.push(child);}}
  prepend(child) {child.remove(); child.parent = this; this.children.unshift(child);}
  replaceChildren(...children) {for (const child of this.children) child.parent = null; this.children = []; this._text = ''; this.append(...children);}
  remove() {if (this.parent) this.parent.children = this.parent.children.filter(c => c !== this); this.parent = null;}
  setAttribute(key, value) {this.attributes[key] = String(value);}
  getAttribute(key) {return this.attributes[key];}
  addEventListener(name, fn) {(this.listeners[name] ||= []).push(fn);}
  fire(name) {return Promise.all((this.listeners[name] || []).map(fn => fn({preventDefault() {}, target: this})));}
  querySelector(selector) {return this.querySelectorAll(selector)[0] || null;}
  querySelectorAll(selector) {return all(this).slice(1).filter(el => selector.startsWith('.') ? (el.className || '').split(' ').includes(selector.slice(1)) : el.tagName === selector);}
  showModal() {this.open = true;}
  close() {this.open = false;}
}
const all = el => [el, ...el.children.flatMap(all)];
function setup({storage = new Map(), denyRead = false, denyWrite = false, noWelcome = false} = {}) {
  const body = new Element('body'), elements = {};
  for (const id of ['buddy', 'guide-dialog', 'guide-dialog-content', 'head', 'messages', ...(!noWelcome ? ['welcome'] : [])]) {
    const el = new Element(id === 'buddy' ? 'button' : 'div'); el.id = id; elements[id] = el; body.append(el);
  }
  elements['guide-dialog'].append(elements['guide-dialog-content']);
  const calls = {reads: 0, writes: 0};
  const $ = selector => all(body).find(el => selector.startsWith('#') ? el.id === selector.slice(1) : (el.className || '').split(' ').includes(selector.slice(1))) || null;
  const noNetwork = () => {throw new Error('禁止真实网络/模型调用');};
  const context = vm.createContext({console, $, document: {createElement: tag => new Element(tag), querySelector: $, body},
    localStorage: {getItem(key) {calls.reads++; if (denyRead) throw new Error('Storage blocked'); return storage.get(key) || null;},
      setItem(key, value) {calls.writes++; if (denyWrite) throw new Error('Quota exceeded'); storage.set(key, String(value));}},
    fetch: noNetwork, api: noNetwork, send: noNetwork});
  context.window = context;
  let initializationError = null;
  try {new vm.Script(source, {filename: 'buddy.js'}).runInContext(context);} catch (e) {initializationError = e;}
  const picker = () => elements['guide-dialog'].open ? elements['guide-dialog-content'].querySelector('form') : elements.welcome?.querySelector('form');
  return {context, body, storage, elements, calls, initializationError, $, picker,
    input: () => picker().querySelector('input'),
    face: emoji => picker().querySelectorAll('button').find(b => b.textContent === emoji),
    later: () => picker().querySelectorAll('button').find(b => b.textContent === '以后再说'),
    render: text => context.TGBuddy.renderNote({buddy_note: text}),
    open: () => elements.buddy.fire('click'), submit: () => picker().fire('submit')};
}
const cases = [
  ['首次默认团子，欢迎卡六个选择与可访问名字完整', async () => {
    const t = setup(); assert.equal(t.initializationError, null); assert.equal(t.elements.buddy.textContent, '🐱 团子');
    assert.equal(t.picker().querySelectorAll('.buddy-face-pick').length, 6); assert.equal(t.input().maxLength, 8);
    assert.equal(t.input().getAttribute('aria-label'), '旅伴的名字'); assert.equal(t.face('🐱').getAttribute('aria-pressed'), 'true');
    t.render('慢慢走，今天不赶时间。'); assert.equal(t.$('.buddy-note').querySelector('small').textContent, '—— 团子');
  }],
  ['选择与改名更新按钮和落款，正文不变，欢迎卡消失', async () => {
    const t = setup(); t.render('真实天气寄语'); await t.face('🦊').fire('click'); assert.equal(t.input().value, '小狐');
    assert.equal(t.face('🐱').getAttribute('aria-pressed'), 'false'); assert.equal(t.face('🦊').getAttribute('aria-pressed'), 'true');
    t.input().value = '阿橘'; await t.submit(); assert.equal(t.elements.buddy.textContent, '🦊 阿橘'); assert.equal(t.elements.welcome.querySelector('form'), null);
    assert.equal(t.$('.buddy-note').querySelector('p').textContent, '真实天气寄语'); assert.equal(t.$('.buddy-note').querySelector('small').textContent, '—— 阿橘');
    assert.deepEqual(JSON.parse(t.storage.get('tg_buddy')), {emoji: '🦊', name: '阿橘'}); assert.equal(t.storage.get('tg_buddy_asked'), '1');
  }],
  ['刷新恢复已选旅伴，不再次询问', async () => {
    const storage = new Map([['tg_buddy', JSON.stringify({emoji: '🐼', name: '滚滚同学'})], ['tg_buddy_asked', '1']]);
    const t = setup({storage}); assert.equal(t.elements.buddy.textContent, '🐼 滚滚同学'); assert.equal(t.elements.welcome.querySelector('form'), null);
    t.render('已有寄语'); assert.equal(t.$('.buddy-note').querySelector('small').textContent, '—— 滚滚同学');
  }],
  ['顶栏弹层改名仅更新本人的落款，取消保留原选择', async () => {
    const t = setup({storage: new Map([['tg_buddy_asked', '1']])}); t.render('参考攻略自己的正文'); await t.open();
    await t.face('🤖').fire('click'); t.input().value = '小助手'; await t.submit(); assert.equal(t.elements['guide-dialog'].open, false);
    assert.equal(t.elements.buddy.textContent, '🤖 小助手'); assert.equal(t.$('.buddy-note').querySelector('p').textContent, '参考攻略自己的正文');
    await t.open(); await t.face('🐰').fire('click'); await t.later().fire('click'); assert.equal(t.elements['guide-dialog'].open, false); assert.equal(t.elements.buddy.textContent, '🤖 小助手');
  }],
  ['以后再说不保存新旅伴，下次不再自动问', async () => {
    const t = setup(); await t.face('🐶').fire('click'); await t.later().fire('click');
    assert.equal(t.storage.has('tg_buddy'), false); assert.equal(t.elements.buddy.textContent, '🐱 团子'); assert.equal(t.elements.welcome.querySelector('form'), null);
    const refreshed = setup({storage: t.storage}); assert.equal(refreshed.elements.welcome.querySelector('form'), null);
  }],
  ['空名字用对应默认名字，长名字限制八字', async () => {
    const t = setup(); await t.face('🐶').fire('click'); t.input().value = '   '; await t.submit(); assert.equal(t.elements.buddy.textContent, '🐶 阿旺');
    await t.open(); t.input().value = '一二三四五六七八九'; await t.submit(); assert.equal(t.elements.buddy.textContent, '🐶 一二三四五六七八');
  }],
  ['名字和寄语含标签只显示为文字，不解析HTML', async () => {
    const t = setup(); t.input().value = '<b>橘</b>'; await t.submit(); t.render('<img src=x onerror=alert(1)>');
    assert.equal(t.elements.buddy.textContent, '🐱 <b>橘</b>'); assert.equal(t.$('.buddy-note').querySelector('p').textContent, '<img src=x onerror=alert(1)>');
  }],
  ['旧行程没有寄语时移除前一次寄语，不留错落款', async () => {
    const t = setup(); t.render('第一次的寄语'); t.context.TGBuddy.renderNote({}); assert.equal(t.$('.buddy-note'), null);
    t.render('新的寄语'); t.render(''); assert.equal(t.$('.buddy-note'), null);
  }],
  ['坏JSON、未知表情、空名字与错误结构都回默认', async () => {
    for (const raw of ['{', 'null', '[]', '{"emoji":"🦄","name":"独角兽"}', '{"emoji":"🐱","name":" "}', '{"emoji":"🐱","name":123}']) {
      const t = setup({storage: new Map([['tg_buddy', raw]])}); assert.equal(t.initializationError, null); assert.equal(t.elements.buddy.textContent, '🐱 团子');
    }
  }],
  ['已有聊天无欢迎区仍能从顶栏修改', async () => {
    const t = setup({noWelcome: true}); assert.equal(t.initializationError, null); await t.open(); await t.face('🐰').fire('click'); await t.submit(); assert.equal(t.elements.buddy.textContent, '🐰 糯米');
  }],
  ['存储无法读取不阻断注册，本页选择可用且有中文提示', async () => {
    const t = setup({denyRead: true}); assert.equal(t.initializationError, null); assert.equal(typeof t.context.TGBuddy?.renderNote, 'function');
    t.render('仍能展示寄语'); await t.open(); await t.face('🦊').fire('click'); t.input().value = '本页阿橘'; await t.submit();
    assert.equal(t.elements.buddy.textContent, '🦊 本页阿橘'); assert.equal(t.$('.buddy-note').querySelector('small').textContent, '—— 本页阿橘');
    assert.match(t.body.textContent, /本页|无法.*保存|不能.*保存/); const reads = t.calls.reads; t.render('再次渲染'); t.render('又一次'); assert.equal(t.calls.reads, reads);
  }],
  ['存储写满时本页仍可选择，刷新不假称已经持久保存', async () => {
    const t = setup({denyWrite: true}); await t.face('🐶').fire('click'); t.input().value = '本页阿旺'; await t.submit();
    assert.equal(t.elements.buddy.textContent, '🐶 本页阿旺'); assert.match(t.body.textContent, /本页|无法.*保存|不能.*保存/);
    const writes = t.calls.writes; await t.open(); await t.face('🐼').fire('click'); await t.submit(); assert.equal(t.elements.buddy.textContent, '🐼 滚滚'); assert.equal(t.calls.writes, writes);
    const refreshed = setup({storage: t.storage}); assert.equal(refreshed.elements.buddy.textContent, '🐱 团子');
  }],
  ['存储写失败时以后再说仍能关闭欢迎卡', async () => {
    const t = setup({denyWrite: true}); await t.later().fire('click'); assert.equal(t.elements.welcome.querySelector('form'), null); assert.match(t.body.textContent, /本页|无法.*保存|不能.*保存/);
  }],
  ['已有聊天的保存失败提示留在对话区，重复操作不堆叠提示', async () => {
    const t = setup({noWelcome: true, denyWrite: true}); await t.open(); await t.face('🐼').fire('click'); await t.submit();
    assert.match(t.elements.messages.textContent, /刷新后可能恢复默认/); assert.equal(t.$('#buddy-storage-notice').getAttribute('role'), 'status');
    await t.open(); await t.later().fire('click'); t.render('再次渲染');
    assert.equal(all(t.body).filter(el => el.id === 'buddy-storage-notice').length, 1);
  }],
  ['首次欢迎卡存在时从顶栏完成选择，不留下旧表单再次覆盖', async () => {
    const t = setup(); await t.open(); await t.face('🦊').fire('click'); t.input().value = '阿橘'; await t.submit();
    assert.equal(t.elements.welcome.querySelector('form'), null); assert.equal(t.elements.buddy.textContent, '🦊 阿橘');
  }],
  ['首次从顶栏点以后再说也撤下欢迎卡，保持默认', async () => {
    const t = setup(); await t.open(); await t.later().fire('click'); assert.equal(t.elements.welcome.querySelector('form'), null); assert.equal(t.elements.buddy.textContent, '🐱 团子');
  }],
];
const failed = [];
for (const [name, test] of cases) {try {await test(); console.log('PASS:', name);} catch (e) {failed.push(name); console.log('FAIL:', name, e.message);}}
assert.deepEqual(failed, [], `${failed.length}/${cases.length} 项旅伴动态检查失败`);
console.log(`${cases.length} 项旅伴前端动态检查通过（无真实请求）。`);
