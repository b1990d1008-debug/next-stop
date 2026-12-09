/* 定位按钮的真实脚本离线测试：模拟 GPS、DOM、聊天，不请求位置或网络。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {fileURLToPath} from 'node:url';

const root = fileURLToPath(new URL('../../frontend/static/', import.meta.url));
const sources = ['coord.js', 'nearby.js'].map(name => [name, fs.readFileSync(root + name, 'utf8')]);

class Element {
  constructor(tag = 'div') {
    this.tagName = tag.toUpperCase(); this.children = []; this.dataset = {};
    this.listeners = {}; this.disabled = false; this.textContent = '';
  }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  addEventListener(type, callback) { (this.listeners[type] ||= []).push(callback); }
  fire(type, event) { for (const callback of this.listeners[type] || []) callback(event); }
}

function setup({hour = 13, mobile = false, supported = true} = {}) {
  const document = new Element(), containers = [new Element(), new Element()];
  const requests = [], sent = [], messages = [], tabs = [];
  document.querySelectorAll = () => containers;
  document.createElement = tag => new Element(tag);
  const navigator = supported ? {geolocation: {getCurrentPosition(success, failure, options) {
    requests.push({success, failure, options});
  }}} : {};
  const context = vm.createContext({document, navigator, console, busy: false,
    Date: class extends Date { getHours() { return hour; } },
    addMsg: (kind, text) => messages.push({kind, text}), esc: text => text,
    isMobile: () => mobile, setTab: tab => tabs.push(tab),
    send: message => {
      if (context.busy) return;
      sent.push(message);
      // 模拟会话已就绪后进入聊天忙碌状态；定位成功不能在它之后再解锁按钮。
      context.busy = true;
      context.TGNearby.setBusy(true);
    },
  });
  context.window = context;
  sources.forEach(([name, source]) => new vm.Script(source, {filename: name}).runInContext(context));
  const buttons = () => containers.flatMap(container => container.children[0].children);
  const click = (easy = false, container = 0) => {
    const button = containers[container].children[0].children[easy ? 1 : 0];
    document.fire('click', {target: {closest: () => button}});
  };
  const chat = value => { context.busy = value; context.TGNearby.setBusy(value); };
  return {context, containers, requests, sent, messages, tabs, buttons, click, chat};
}
const chengdu = {coords: {longitude: 104.0787, latitude: 30.6570}};
const failureText = '没拿到你的位置。直接告诉我你在哪也行，比如「我在国家会展中心」。';

const cases = [
  ['打开页面不定位，两处按钮只发一次定位请求', () => {
    const t = setup(); assert.equal(t.requests.length, 0);
    t.click(); t.click(false, 1);
    assert.equal(t.requests.length, 1); assert.ok(t.buttons().every(b => b.disabled));
    assert.deepEqual(JSON.parse(JSON.stringify(t.requests[0].options)),
      {enableHighAccuracy: true, timeout: 8000, maximumAge: 60000});
  }],
  ...[[10, '一上午'], [11, '一下午'], [16, '一下午'], [17, '一晚上']].map(([hour, period]) =>
    [`${hour}点定位成功按固定格式发送${period}，并保持聊天锁定`, () => {
      const t = setup({hour}); t.click(); t.requests[0].success(chengdu);
      assert.deepEqual(t.sent, [`今天我在这里（坐标 104.081227,30.654593），想就在附近 1 公里内、走路能到的地方玩${period}，直接排`]);
      assert.ok(t.buttons().every(b => b.disabled));
      t.chat(false); assert.ok(t.buttons().every(b => !b.disabled));
    }]),
  ['轻松逛使用固定两小时消息', () => {
    const t = setup(); t.click(true); t.requests[0].success(chengdu);
    assert.match(t.sent[0], /玩2 小时，轻松一点、少走路，直接排$/);
  }],
  ['拒绝或超时只提示一次，手机切回聊天且可以重试', () => {
    const t = setup({mobile: true}); t.click(); t.requests[0].failure();
    assert.deepEqual(t.messages, [{kind: 'error', text: failureText}]);
    assert.deepEqual(t.tabs, ['chat']); assert.equal(t.sent.length, 0);
    assert.ok(t.buttons().every(b => !b.disabled));
    t.click(); assert.equal(t.requests.length, 2);
  }],
  ['浏览器不支持定位时使用既有提示', () => {
    const t = setup({supported: false}); t.click();
    assert.deepEqual(t.messages, [{kind: 'error', text: failureText}]);
    assert.equal(t.sent.length, 0); assert.ok(t.buttons().every(b => !b.disabled));
  }],
  ['东京坐标不会发送排程', () => {
    const t = setup(); t.click(); t.requests[0].success({coords: {longitude: 139.7967, latitude: 35.7148}});
    assert.equal(t.sent.length, 0);
    assert.equal(t.messages[0].text, '目前只支持中国大陆的城市（地图数据来自高德）。');
    assert.ok(t.buttons().every(b => !b.disabled));
  }],
  ...['success', 'failure'].map(outcome => [`另一轮聊天已完成，旧定位${outcome}不能再发送或提示`, () => {
    const t = setup({mobile: true}); t.click(); t.chat(true); t.chat(false);
    t.requests[0][outcome](chengdu);
    assert.equal(t.sent.length, 0); assert.deepEqual(t.messages, []); assert.deepEqual(t.tabs, []);
    assert.ok(t.buttons().every(b => !b.disabled));
  }]),
  ...['success', 'failure'].map(outcome => [`新定位进行中，旧回调${outcome}不能解锁或覆盖新任务`, () => {
    const t = setup(); t.click(); t.chat(true); t.chat(false); t.click(true);
    assert.equal(t.requests.length, 2, '聊天结束应立即允许重新定位');
    t.requests[0][outcome](chengdu);
    assert.ok(t.buttons().every(b => b.disabled)); assert.equal(t.sent.length, 0); assert.deepEqual(t.messages, []);
    t.requests[1].success(chengdu);
    assert.equal(t.sent.length, 1); assert.match(t.sent[0], /玩2 小时，轻松一点、少走路/);
    assert.ok(t.buttons().every(b => b.disabled));
  }]),
];

const failures = [];
for (const [name, test] of cases) {
  try { test(); console.log('通过：' + name); }
  catch (error) { failures.push(name); console.error('失败：' + name + '：' + error.message); }
}
assert.equal(failures.length, 0, `定位状态失败：${failures.join('；')}`);
console.log(`${cases.length} 项定位状态离线检查通过。`);
