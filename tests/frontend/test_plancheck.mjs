/* 只运行清单模块；DOM、会话和 API 都是替身，不访问模型、高德或真实服务。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const source = fs.readFileSync(new URL('../../frontend/static/plancheck.js', import.meta.url), 'utf8');
const css = fs.readFileSync(new URL('../../frontend/static/plancheck.css', import.meta.url), 'utf8');
const deferred = () => { let resolve, reject; const promise = new Promise((yes, no) => {resolve = yes; reject = no;}); return {promise, resolve, reject}; };
const settle = async () => { for (let i = 0; i < 4; i++) await new Promise(setImmediate); };
class Element {
  constructor(tag = 'div') {this.tagName = tag; this.children = []; this.parent = null; this.listeners = {}; this.attributes = {}; this.dataset = {}; this.value = ''; this.checked = false; this.hidden = false; this.open = false; this.disabled = false; this._text = '';}
  set innerHTML(value) {throw new Error('清单文字不能解析成 HTML');}
  set textContent(value) {this.replaceChildren(); this._text = String(value);}
  get textContent() {return this._text + this.children.map(c => c.textContent).join('');}
  append(...children) {for (const child of children) {child.remove(); child.parent = this; this.children.push(child);}}
  replaceChildren(...children) {for (const child of this.children) child.parent = null; this.children = []; this._text = ''; this.append(...children);}
  remove() {if (this.parent) this.parent.children = this.parent.children.filter(c => c !== this); this.parent = null;}
  setAttribute(key, value) {this.attributes[key] = String(value); if (['id', 'type', 'rows', 'name', 'maxlength'].includes(key)) this[key] = String(value);}
  addEventListener(name, fn) {(this.listeners[name] ||= []).push(fn);}
  fire(name, extra = {}) {return Promise.all((this.listeners[name] || []).map(fn => fn({preventDefault() {}, target: this, ...extra})));}
  focus() {this.focused = true;}
  showModal() {this.open = true;}
  close() {if (this.open) {this.open = false; void this.fire('close');}}
}
const all = el => [el, ...el.children.flatMap(all)];
function setup(options = {}) {
  const document = new Element(), body = new Element('body'), trigger = new Element('button'), host = new Element();
  trigger.dataset.plancheck = ''; host.id = 'plan-report'; document.body = body; body.append(trigger, host);
  document.createElement = tag => new Element(tag);
  document.querySelectorAll = selector => selector === '[data-plancheck]' ? [trigger] : [];
  document.querySelector = selector => all(body).find(n => n.id === selector.slice(1)) || null;
  const requests = [], sent = [], memory = options.memory || new Map();
  const itinerary = {id: 'original', total_travel_min: 30, stops: [{name: '满意的原站'}]};
  let current = {userId: 'offline-user', sessionId: 'offline-session', itinerary}, canStart = true, ready = options.ready || Promise.resolve();
  const NoNetwork = () => {throw new Error('禁止真实请求');};
  const Clock = options.hour == null ? Date : class extends Date {
    constructor(...args) {super(...(args.length ? args : ['2099-06-20T04:00:00Z']));}
    getHours() {return options.hour;}
    getFullYear() {return 2099;}
    getMonth() {return 5;}
    getDate() {return super.getUTCDate();}
    setDate(value) {return this.setUTCDate(value);}
  };
  const ctx = vm.createContext({document, console, Date: Clock, Intl, AbortController,
    localStorage: {getItem: key => key === 'tg_city' ? options.city || '上海' : null, setItem: NoNetwork},
    sessionStorage: {getItem: key => {if (options.storageDenied) throw new Error('blocked'); return memory.get(key) || null;}, setItem: (key, value) => {if (options.storageDenied) throw new Error('blocked'); memory.set(key, value);}},
    fetch: (url, opts) => {assert.equal(url, '/api/plans'); assert.equal(opts.method, 'POST'); const gate = deferred(); requests.push({url, opts, body: JSON.parse(opts.body),
      succeed(value = {draft_id: 'pvalid123'}, jsonPromise = null) {gate.resolve({ok: true, status: 200, json: async () => jsonPromise ? await jsonPromise : value});},
      fail(detail = '模拟中文校验失败', status = 422) {gate.resolve({ok: false, status, json: async () => ({detail})});}, reject: gate.reject}); return gate.promise;},
  });
  ctx.window = ctx; new vm.Script(source, {filename: 'plancheck.js'}).runInContext(ctx);
  const api = ctx.TGPlancheck;
  api.configure({getContext: () => current, ready: () => ready, canStart: () => canStart,
    send: async text => {sent.push(text); return options.send?.(text);}});
  const get = id => all(body).find(n => n.id === 'plancheck-' + id);
  const byText = text => all(body).find(n => n.tagName === 'button' && n.textContent === text);
  const fill = () => {api.open(); get('city').value = '上海'; get('date').value = '2099-12-01'; get('time').value = '10:00'; get('start').value = '人民广场'; get('lines').value = '上海博物馆\n12:00 人和馆\n外滩';};
  const submit = () => all(body).find(n => n.tagName === 'form').fire('submit');
  const plan = (extra = {}) => ({...itinerary, plan_check: {draft_id: 'pvalid123', kept_order: true, problems: [], suggestion: {order: ['外滩', '上海博物馆'], saves_min: 15, total_travel_min: 15}, ...extra}});
  return {api, document, body, trigger, host, get, byText, fill, submit, sent, requests, memory, original: itinerary, plan,
    current: () => current, setContext: patch => {current = {...current, ...patch};}, setReady: promise => {ready = promise;}, setReason: value => {canStart = value;}, error: () => get('error')?.textContent || ''};
}
const cases = [
  ['入口只开表单，不发请求；默认城市、时间、8行和顺序选项正确', async () => {
    const t = setup({city: '成都市'}); await t.document.fire('click', {target: {closest: s => s === '[data-plancheck]' ? t.trigger : null}});
    assert.equal(t.get('dialog').open, true); assert.equal(t.get('city').value, '成都'); assert.equal(t.get('time').value, '10:00');
    assert.equal(t.get('lines').rows, '8'); assert.equal(t.get('reorder').checked, false); assert.equal(t.requests.length, 0); assert.equal(t.sent.length, 0);
  }],
  ...[[13, '2099-06-20'], [14, '2099-06-21']].map(([hour, expected]) => [`默认日期沿用攻略的 ${hour} 点规则`, async () => {const t = setup({hour}); t.api.open(); assert.equal(t.get('date').value, expected);}]),
  ['保留逐行原文及固定时间，只把草稿编号交给聊天', async () => {
    const t = setup(); t.fill(); t.get('reorder').checked = true; t.get('lines').value = '\n9：30外滩\n\n12:00 人和馆\n外滩\n';
    const sending = t.submit(); await settle(); assert.equal(t.requests.length, 1);
    assert.deepEqual(t.requests[0].body.lines, ['9：30外滩', '12:00 人和馆', '外滩']); assert.equal(t.requests[0].body.allow_reorder, true);
    assert.equal(t.requests[0].body.user_id, 'offline-user'); assert.equal(t.requests[0].body.session_id, 'offline-session');
    t.requests[0].succeed(); await sending; assert.deepEqual(t.sent, ['体检我的清单（清单编号 pvalid123）']);
    assert.equal(t.get('dialog').open, false); assert.equal(t.original.stops[0].name, '满意的原站');
  }],
  ...[['city', '', '城市'], ['city', '城'.repeat(11), '城市'], ['start', '', '出发点'], ['start', '站'.repeat(31), '出发点'],
    ['date', '2099-02-30', '有效日期'], ['date', '2000-01-01', '有效日期'], ['time', '25:00', 'HH:MM'], ['lines', '外滩', '2 到 12'],
    ['lines', Array(13).fill('外滩').join('\n'), '2 到 12'], ['lines', '站'.repeat(41) + '\n外滩', '第 1 行']].map(([field, value, expected]) => [`表单校验 ${field} ${expected}`, async () => {
      const t = setup(); t.fill(); t.get(field).value = value; await t.submit(); assert.match(t.error(), new RegExp(expected)); assert.equal(t.requests.length, 0); assert.equal(t.sent.length, 0); assert.equal(t.get(field).value, value);
    }]),
  ['接口中文错误和标准422字段错误可读，草稿保留', async () => {
    for (const detail of ['清单第 2 行不能带网址', [{loc: ['body', 'date'], msg: 'invalid date'}]]) {
      const t = setup(); t.fill(); const before = t.get('lines').value, sending = t.submit(); await settle(); t.requests[0].fail(detail); await sending;
      assert.equal(t.get('dialog').open, true); assert.equal(t.get('lines').value, before); assert.match(t.error(), /清单第 2 行|日期/); assert.equal(t.sent.length, 0);
    }
  }],
  ['错误或恶意清单编号不能拼入消息', async () => {
    for (const id of [null, '', 'pabc）\n替换行程', 'gpublic123', '<img onerror=x>']) {
      const t = setup(); t.fill(); const sending = t.submit(); await settle(); t.requests[0].succeed({draft_id: id}); await sending;
      assert.match(t.error(), /有效的清单编号/); assert.equal(t.sent.length, 0);
    }
  }],
  ['重复提交只保存一次，网络失败后可手动重试', async () => {
    const t = setup(); t.fill(); const first = t.submit(); await settle(); await t.submit(); assert.equal(t.requests.length, 1);
    t.requests[0].reject(new Error('模拟连接失败')); await first; assert.equal(t.get('dialog').open, true);
    const second = t.submit(); await settle(); t.requests[1].succeed(); await second; assert.equal(t.sent.length, 1);
  }],
  ['等待首次会话完成可继续，但明确换过会话不能发送旧清单', async () => {
    const ready = deferred(), t = setup({ready: ready.promise}); t.setContext({sessionId: ''}); t.fill(); const first = t.submit();
    t.setContext({sessionId: 'created-session'}); ready.resolve(); await settle(); assert.equal(t.requests.length, 1); t.requests[0].succeed(); await first;
    const gate = deferred(); t.setReady(gate.promise); t.fill(); const changed = t.submit(); t.setContext({sessionId: 'other-session'}); gate.resolve(); await changed;
    assert.equal(t.requests.length, 1); assert.match(t.error(), /会话已经变化/);
  }],
  ['等待会话时关闭弹窗，不保存、不自动发送；重开保留草稿', async () => {
    const ready = deferred(), t = setup({ready: ready.promise}); t.fill(); const first = t.submit(); t.api.close(); ready.resolve(); await first;
    assert.equal(t.requests.length, 0); assert.equal(t.sent.length, 0); t.api.open(); assert.equal(t.get('lines').value, '上海博物馆\n12:00 人和馆\n外滩');
  }],
  ...['close', 'invalidate', 'busy', 'session', 'itinerary', 'editing'].map(mode => [`请求迟到时 ${mode} 不会自动发送`, async () => {
    const t = setup(); t.fill(); const first = t.submit(); await settle();
    if (mode === 'close') t.get('dialog').close();
    if (mode === 'invalidate') t.api.invalidate();
    if (mode === 'busy') {t.api.setBusy(true); t.api.setBusy(false);}
    if (mode === 'session') t.setContext({sessionId: 'other-session'});
    if (mode === 'itinerary') t.setContext({itinerary: {id: 'changed'}});
    if (mode === 'editing') t.setReason('请先退出单站编辑');
    t.requests[0].succeed(); await first; assert.equal(t.sent.length, 0);
    t.setReason(true); t.api.open(); assert.equal(t.get('lines').value, '上海博物馆\n12:00 人和馆\n外滩');
  }]),
  ['正在读响应正文时切换，同样不迟到发送', async () => {
    const t = setup(), json = deferred(); t.fill(); const first = t.submit(); await settle(); t.requests[0].succeed(null, json.promise); await settle();
    t.api.invalidate(); json.resolve({draft_id: 'pvalid123'}); await first; assert.equal(t.sent.length, 0);
    assert.equal(t.requests[0].opts.signal.aborted, true);
  }],
  ['手动关闭后旧请求返回不能覆盖新一轮表单状态', async () => {
    const t = setup(); t.fill(); const old = t.submit(); await settle(); t.api.close(); t.api.open(); t.get('lines').value = '人民公园\n成都博物馆';
    const latest = t.submit(); await settle(); t.requests[0].fail(); await old; assert.equal(t.get('lines').disabled, true); assert.equal(t.error(), '');
    t.requests[1].succeed({draft_id: 'pnew123'}); await latest; assert.deepEqual(t.sent, ['体检我的清单（清单编号 pnew123）']);
  }],
  ['send抛错重开原表单，不把存清单说成体检成功', async () => {
    const t = setup({send: async () => {throw new Error('模拟交接失败');}}); t.fill(); const first = t.submit(); await settle(); t.requests[0].succeed(); await first;
    assert.equal(t.get('dialog').open, true); assert.match(t.error(), /模拟交接失败/); assert.ok(!t.body.textContent.includes('体检通过'));
  }],
  ['显式新行程reset清草稿，普通关闭不清', async () => {
    const t = setup(); t.fill(); t.api.close(); t.api.open(); assert.ok(t.get('lines').value); t.api.reset(); t.api.open(); assert.equal(t.get('lines').value, '');
  }],
  ['成功报告安全显示问题与省时建议，不擅自采用', async () => {
    const t = setup(), it = t.plan({problems: ['第 1 站：周二不开门', '<img onerror=alert(1)>'], asked_vs_found: [{asked: '上海博物馆', found: '上海博物馆东馆', address: '<svg onload=x>'}]});
    t.setContext({itinerary: it}); t.api.render(it); assert.match(t.host.textContent, /体检发现 2 个问题/); assert.match(t.host.textContent, /<img/); assert.match(t.host.textContent, /<svg/); assert.equal(t.sent.length, 0);
    await t.byText('采用这个顺序').fire('click'); assert.deepEqual(t.sent, ['采用省时顺序（清单编号 pvalid123）']);
  }],
  ['无问题报告使用真实交通总分钟；普通行程隐藏报告', async () => {
    const t = setup(), it = t.plan({suggestion: null}); t.setContext({itinerary: it}); t.api.render(it); assert.match(t.host.textContent, /路上一共 30 分钟/);
    t.api.render(t.original); assert.equal(t.host.hidden, true);
  }],
  ['保持顺序只隐藏建议并记在当前会话，不发送请求', async () => {
    const t = setup(), it = t.plan(); t.setContext({itinerary: it}); t.api.render(it); await t.byText('保持我的顺序').fire('click');
    assert.equal(t.byText('采用这个顺序'), undefined); assert.equal(t.sent.length, 0); assert.equal(t.memory.size, 1);
    t.api.render(it); assert.equal(t.byText('采用这个顺序'), undefined);
    t.setContext({sessionId: 'next-session'}); t.api.render(it); assert.ok(t.byText('采用这个顺序'));
  }],
  ['禁止sessionStorage时保持顺序仍在本页生效', async () => {
    const t = setup({storageDenied: true}), it = t.plan(); t.setContext({itinerary: it}); t.api.render(it); await t.byText('保持我的顺序').fire('click'); t.api.render(it); assert.equal(t.byText('采用这个顺序'), undefined);
  }],
  ['只读攻略可看报告但没有采用或保持按钮，也不改本人草稿', async () => {
    const t = setup(), it = t.plan(); t.api.render(it, {readonly: true}); assert.equal(t.byText('采用这个顺序'), undefined); assert.equal(t.byText('保持我的顺序'), undefined); assert.match(t.host.textContent, /参考行程/); assert.equal(t.sent.length, 0);
  }],
  ['旧报告按钮在切换行程后失效', async () => {
    const t = setup(), it = t.plan(); t.setContext({itinerary: it}); t.api.render(it); const adopt = t.byText('采用这个顺序');
    t.setContext({itinerary: t.original}); await adopt.fire('click'); assert.equal(t.sent.length, 0); assert.match(t.host.textContent, /行程已经变化/);
    t.api.render(it, {readonly: true}); await adopt.fire('click'); assert.equal(t.sent.length, 0);
  }],
  ['等待采用建议期间曾开始其他操作，即使恢复空闲也不迟到发送', async () => {
    const gate = deferred(), t = setup({ready: gate.promise}), it = t.plan(); t.setContext({itinerary: it}); t.api.render(it);
    const adopting = t.byText('采用这个顺序').fire('click'); t.api.setBusy(true); t.api.setBusy(false); gate.resolve(); await adopting; assert.equal(t.sent.length, 0);
  }],
  ['缺失地点只显示完整核对报告和返回编辑入口，没有假行程或采用按钮', async () => {
    const t = setup(); t.fill(); t.api.close(); t.api.renderResult({draft_id: 'pvalid123', error: '有地点尚未找到，请先补正清单', problems: ['第 2 行没有找到'], asked_vs_found: [{asked: '上海博物馆', found: '上海博物馆东馆', address: '真实返回地址'}, {asked: '不存在的咖啡店', found: '没找到', address: ''}], suggestion: {order: ['x', 'y'], saves_min: 20}});
    assert.match(t.host.textContent, /原行程未改/); assert.match(t.host.textContent, /上海博物馆东馆/); assert.match(t.host.textContent, /没找到/); assert.equal(t.byText('采用这个顺序'), undefined);
    await t.byText('回到清单修改').fire('click'); assert.equal(t.get('dialog').open, true); assert.equal(t.get('lines').value, '上海博物馆\n12:00 人和馆\n外滩'); assert.equal(t.sent.length, 0); assert.equal(t.requests.length, 0);
  }],
  ['失败报告在忙碌或只读时不能打开本人草稿', async () => {
    const t = setup(); t.api.setBusy(true); t.api.renderResult({error: '没找到地点'}); assert.equal(t.byText('回到清单修改').disabled, true);
    await t.byText('回到清单修改').fire('click'); assert.equal(t.get('dialog'), undefined);
    t.api.setBusy(false); t.api.renderResult({error: '没找到地点'}, {readonly: true}); assert.equal(t.byText('回到清单修改'), undefined);
  }],
  ['手机弹窗可滚动，控件44像素且有可访问标题与错误提示', async () => {
    const t = setup(); t.api.open(); assert.equal(t.get('dialog').attributes['aria-labelledby'], 'plancheck-title'); assert.equal(t.get('error').attributes.role, 'alert');
    assert.match(css, /min-height:44px/); assert.match(css, /max-width:480px/); assert.match(css, /font-size:16px/); assert.match(css, /overflow-y:auto/); assert.match(css, /prefers-reduced-motion/);
  }],
  ['网络英文错误换成中文提示，仍保留原文', async () => {
    const t = setup(); t.fill(); const first = t.submit(); await settle(); t.requests[0].reject(new TypeError('Failed to fetch')); await first;
    assert.match(t.error(), /草稿已保留/); assert.doesNotMatch(t.error(), /Failed to fetch/);
  }],
  ['每站原文对比与后台合法行首时间规则一致', async () => {
    const t = setup();
    for (const [asked, name, expected] of [['12:00 人和馆', '人和馆', false], ['9：30外滩', '外滩', false], ['外滩', '外滩', false],
      ['25:00 x', 'x', true], ['2024 咖啡', '2024 咖啡', false], ['12:00123咖啡', '123咖啡', true], ['9:60外滩', '外滩', true],
      ['12:00', '12:00', false], ['', '外滩', false], ['上海博物馆', '上海博物馆东馆', true]]) assert.equal(t.api.askedDiffers(asked, name), expected, asked);
  }],
];
const failed = [];
for (const [name, test] of cases) {try {await test(); console.log('PASS:', name);} catch (error) {failed.push(name); console.log('FAIL:', name, error.stack);}}
assert.deepEqual(failed, [], `${failed.length}/${cases.length} 项清单体检前端检查失败`);
console.log(`${cases.length} 项清单体检前端检查通过（无真实网络/模型/高德调用）。`);
