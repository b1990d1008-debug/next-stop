/* 制作台只消费模拟的实际协议，不启动网页、不请求网络或模型。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const source = fs.readFileSync(new URL('../../frontend/static/making.js', import.meta.url), 'utf8');
const css = fs.readFileSync(new URL('../../frontend/static/making.css', import.meta.url), 'utf8');
const demoSource = fs.readFileSync(new URL('../../frontend/static/making-demo.html', import.meta.url), 'utf8');

class Element {
  constructor(tag = 'div') {
    this.tagName = tag; this.children = []; this.dataset = {}; this.attributes = {}; this.listeners = {};
    this.hidden = false; this.parent = null; this._text = ''; this.className = '';
    this.style = {values: {}, setProperty(key,value) { this.values[key]=String(value); }, getPropertyValue(key) { return this.values[key] || ''; }};
    this.classList = {
      add: (...names) => { this.className = [...new Set([...this.className.split(' ').filter(Boolean), ...names])].join(' '); },
      remove: name => { this.className = this.className.split(' ').filter(c=>c!==name).join(' '); },
      toggle: (name, force) => {
        const all = new Set(this.className.split(' ').filter(Boolean));
        if (force ?? !all.has(name)) all.add(name); else all.delete(name);
        this.className = [...all].join(' ');
      },
      contains: name => this.className.split(' ').includes(name),
    };
  }
  set innerHTML(value) { throw new Error('制作台不应该把外来内容作为 HTML 插入'); }
  get textContent() { return this._text + this.children.map(c => c.textContent).join(''); }
  set textContent(value) { this._text = String(value); this.children = []; }
  append(...children) { children.forEach(c => { c.remove(); c.parent = this; this.children.push(c); }); }
  insertBefore(child, reference) { child.remove(); child.parent = this; const i = reference ? this.children.indexOf(reference) : this.children.length; this.children.splice(i,0,child); }
  replaceChildren(...children) { this.children.forEach(c => { c.parent = null; }); this.children = []; this._text = ''; this.append(...children); }
  remove() { if (this.parent) this.parent.children = this.parent.children.filter(c => c !== this); this.parent = null; }
  setAttribute(key, value) { this.attributes[key] = String(value); }
  addEventListener(name, fn) { (this.listeners[name] ||= []).push(fn); }
  click() { (this.listeners.click || []).forEach(f => f()); }
}
const all = el => [el, ...el.children.flatMap(all)];
const hasClass = (el, cls) => el.className.split(' ').includes(cls);
function setup({reduced = false, present = true} = {}) {
  const container = new Element(), changes = [], visibility = [];
  const media = {matches: reduced, addEventListener(type, fn) { changes.push(fn); }};
  const document = {hidden: false, getElementById: () => present ? container : null, createElement: tag => new Element(tag),
    addEventListener(type, fn) { if(type==='visibilitychange')visibility.push(fn); }};
  const context = vm.createContext({
    document,
    matchMedia: () => media,
    setTimeout: () => { throw new Error('不能用计时器制造实际步骤'); },
    fetch: () => { throw new Error('不应发网络请求'); },
  });
  context.window = context;
  new vm.Script(source, {filename: 'making.js'}).runInContext(context);
  const api = context.TGMaking;
  return {container, api, find: cls => all(container).find(el => hasClass(el, cls)),
    findAll: cls => all(container).filter(el => hasClass(el, cls)),
    reduce(value) { media.matches = value; changes.forEach(fn => fn()); },
    hide(value) { document.hidden = value; visibility.forEach(fn => fn()); }};
}
const start = (id = 'a', tool = 'search_places') => ({type:'status',tool,call_id:id,text:'不要使用未校验的状态文案'});
const result = (id = 'a', outcome = 'success', tool = 'search_places') => ({type:'tool_result',tool,call_id:id,outcome,summary:'已返回地点资料。'});
const plan = (count = 2) => ({type:'itinerary',data:{
  title:'不展示原始标题', start:{name:'PRIVATE_ORIGIN',location:'121,31'},
  user_id:'PRIVATE_USER', session_id:'PRIVATE_SESSION',
  stops:Array.from({length:count},(_,i)=>({name:'离线地点'+(i+1),start:'13:00',location:'121,31'})),
}});
const cases = [];
const test = (name, fn) => cases.push([name, fn]);

test('没有容器时安静降级，未开始前忽略事件', () => {
  const t=setup({present:false}); t.api.feed(start()); t.api.begin(); t.api.finish(); t.api.reset();
  assert.equal(t.container.children.length,0);
});
test('开始只显示真实处理中，不把工具启动当完成', () => {
  const t=setup(); t.api.begin(); t.api.feed(start());
  assert.equal(t.findAll('making-record').length,1);
  assert.equal(t.find('making-record').dataset.state,'running');
  assert.match(t.find('making-record').textContent,/等待返回/);
  assert.equal(t.findAll('making-stop').length,0);
  assert.ok(!t.container.textContent.includes('不要使用未校验'));
});
test('同编号开始与结果去重，编号相同的不同工具互不影响', () => {
  const t=setup(); t.api.begin(); t.api.feed(start()); t.api.feed(start());
  t.api.feed(start('a','get_weather')); t.api.feed(result()); t.api.feed(result());
  assert.equal(t.findAll('making-record').length,2);
  assert.deepEqual(t.findAll('making-record').map(r=>r.dataset.state),['success','running']);
});
test('工具可以并行，后来的结果不会结束另一项', () => {
  const t=setup(); t.api.begin(); t.api.feed(start('a')); t.api.feed(start('b'));
  t.api.feed(result('b'));
  assert.deepEqual(t.findAll('making-record').map(r=>r.dataset.state),['running','success']);
  assert.equal(t.findAll('making-work').length,1);
});
test('缺编号且同工具并行时单独显示返回，不猜属于哪一次', () => {
  const t=setup(); t.api.begin(); t.api.feed(start(null)); t.api.feed(start(null)); t.api.feed(result(null));
  assert.deepEqual(t.findAll('making-record').map(r=>r.dataset.state),['running','running','success']);
  t.api.finish({completed:true});
  assert.deepEqual(t.findAll('making-record').map(r=>r.dataset.state),['unknown','unknown','success']);
});
test('仅有一次无编号调用时可以对应结果，孤立结果也不补造开始事件', () => {
  const t=setup(); t.api.begin(); t.api.feed(start(null)); t.api.feed(result(null));
  assert.equal(t.findAll('making-record').length,1); assert.equal(t.find('making-record').dataset.state,'success');
  t.api.feed(result('orphan','empty'));
  assert.equal(t.findAll('making-record').length,2); assert.equal(t.findAll('making-record')[1].dataset.state,'empty');
});
test('失败后新调用成功保留两条事实，不把工具失败等同本轮失败', () => {
  const t=setup(); t.api.begin(); t.api.feed(start('a')); t.api.feed(result('a','error'));
  t.api.feed(start('b')); t.api.feed(result('b')); t.api.feed({type:'done',ok:false});
  assert.deepEqual(t.findAll('making-record').map(r=>r.dataset.state),['error','success']);
  assert.equal(t.find('making-title').textContent,'本次回复已结束');
});
test('空结果、提醒和失败不被涂成普通成功', () => {
  const t=setup(); t.api.begin();
  for (const state of ['empty','warning','error']) { t.api.feed(start(state)); t.api.feed(result(state,state)); }
  assert.deepEqual(t.findAll('making-record').map(r=>r.dataset.state),['empty','warning','error']);
});
test('首份行程与修订只显示地点和时间，最后一站不被假装已游览', () => {
  const t=setup(); t.api.begin(); t.api.feed(plan(8));
  assert.equal(t.findAll('making-stop').length,6); assert.match(t.find('making-more').textContent,/另有 2 站/);
  assert.match(t.find('making-title').textContent,/继续完善/);
  assert.ok(!/PRIVATE|121,31|不展示原始标题|去过/.test(t.container.textContent));
  t.api.feed(plan(1)); assert.equal(t.findAll('making-stop').length,1);
  assert.match(t.find('making-paper-title').textContent,/再打磨/);
  t.api.feed({type:'done',ok:true}); assert.match(t.find('making-title').textContent,/制作完成/);
});
test('正常聊天的 done.ok=false 仍是结束，未结束的工具保持未知', () => {
  const t=setup(); t.api.begin(); t.api.feed(start()); t.api.feed({type:'done',ok:false});
  assert.equal(t.find('making-title').textContent,'本次回复已结束');
  assert.equal(t.find('making-record').dataset.state,'unknown');
  assert.equal(t.findAll('making-work').length,0);
  t.api.feed(result()); assert.equal(t.find('making-record').dataset.state,'unknown');
});
test('正常结束允许已触发的有限画卡动作收尾，重复 finish 不改成失败', () => {
  const t=setup(); t.api.begin(); t.api.feed(plan()); t.api.feed({type:'done',ok:true});
  assert.ok(!t.container.classList.contains('making-still'));
  assert.equal(t.findAll('is-arriving').length,2);
  t.api.finish(); assert.equal(t.find('making-title').textContent,'这份行程，制作完成');
  assert.equal(t.findAll('making-work').length,0);
});
test('断流和错误保留已有行程，不宣称完整完成', () => {
  for (const viaEvent of [true,false]) {
    const t=setup(); t.api.begin(); t.api.feed(plan()); t.api.feed(start());
    if(viaEvent) t.api.feed({type:'error',text:'private failure'});
    t.api.finish({completed:false,error:true});
    assert.match(t.find('making-title').textContent,/中断/); assert.equal(t.findAll('making-stop').length,2);
    assert.equal(t.find('making-record').dataset.state,'unknown');
    assert.ok(t.container.classList.contains('making-still')); assert.ok(!t.container.textContent.includes('private failure'));
  }
});
test('失效会话结束当前动作，新轮清空旧记录和旧行程', () => {
  const t=setup(); t.api.begin(); t.api.feed(plan()); t.api.feed(start());
  t.api.feed({type:'session_lost'}); assert.match(t.find('making-title').textContent,/重新连接/);
  t.api.begin(); assert.equal(t.findAll('making-record').length,0); assert.equal(t.findAll('making-stop').length,0);
  assert.ok(!t.container.classList.contains('making-still'));
  t.api.reset(); assert.equal(t.container.hidden,true); assert.equal(t.container.children.length,0);
  t.api.feed(result()); assert.equal(t.container.children.length,0);
});
test('恶意文字只作为文本，需求和未知工具原文不展示', () => {
  const t=setup(); t.api.begin();
  t.api.feed({type:'trip_request',data:{start_point:'PRIVATE',destination:'<img onerror=alert(1)>'}});
  t.api.feed(start('x','<script>bad()</script>')); t.api.feed({...result('x','warning','<script>bad()</script>'),summary:'<img src=x onerror=alert(1)>'});
  t.api.feed({type:'itinerary',data:{stops:[{name:'<script>alert(1)</script>',start:'PRIVATE'}]}});
  assert.ok(t.container.textContent.includes('<script>alert(1)</script>'));
  assert.ok(!t.container.textContent.includes('PRIVATE'));
  assert.ok(!t.container.textContent.includes('<script>bad()'));
  assert.ok(!all(t.container).some(el=>['img','script'].includes(el.tagName)));
});
test('大量操作只留最近32项并提示，不无限堆积', () => {
  const t=setup(); t.api.begin();
  for(let i=0;i<60;i++){t.api.feed(start(String(i)));t.api.feed(result(String(i)));}
  assert.equal(t.findAll('making-record').length,32); assert.match(t.find('making-log').textContent,/更早的 28 项/);
});
test('关动效、收起和系统减少动态效果均停止装饰动作', () => {
  const t=setup(); t.api.begin();
  const [motion,collapse]=t.findAll('making-control');
  motion.click(); assert.ok(t.container.classList.contains('making-still')); assert.equal(motion.attributes['aria-pressed'],'false');
  motion.click(); assert.ok(!t.container.classList.contains('making-still'));
  collapse.click(); assert.equal(t.find('making-body').hidden,true); assert.equal(collapse.attributes['aria-expanded'],'false');
  assert.ok(t.container.classList.contains('making-still'));
  collapse.click(); t.reduce(true); assert.ok(t.container.classList.contains('making-still'));
  t.reduce(false); assert.ok(!t.container.classList.contains('making-still'));
  const reduced=setup({reduced:true}); reduced.api.begin(); assert.ok(reduced.container.classList.contains('making-still'));
  assert.match(css, /prefers-reduced-motion/); assert.ok(!css.includes('infinite'));
});
test('中断或收起后旧画卡动效不会补播', () => {
  const t=setup(); t.api.begin(); t.api.feed(plan()); assert.equal(t.findAll('is-arriving').length,2);
  t.findAll('making-control')[1].click(); assert.equal(t.findAll('is-arriving').length,0);
  t.findAll('making-control')[1].click(); assert.equal(t.findAll('is-arriving').length,0);
  t.api.feed(plan()); t.api.finish({error:true}); assert.equal(t.findAll('is-arriving').length,0);
});
test('元素缺失或无名称的行程不抛错，仍用原数据数量诚实说明', () => {
  const t=setup(); t.api.begin(); t.api.feed({type:'itinerary',data:{stops:[null,{}, {name:3}]}});
  assert.equal(t.findAll('making-stop').length,0); assert.match(t.find('making-more').textContent,/暂时没有/);
});
test('后续并行状态不会重建待处理的画笔，结果落在原操作卡上', () => {
  const t=setup(); t.api.begin(); t.api.feed(start('a')); const a=t.find('making-work'), pen=all(a).find(el=>hasClass(el,'making-brush'));
  t.api.feed(start('b')); assert.equal(t.findAll('making-work')[0],a);
  assert.equal(all(a).find(el=>hasClass(el,'making-brush')),pen);
  t.api.feed(result('a')); assert.equal(t.find('making-result'),a);
  const b=t.find('making-work'), landed=t.find('making-result'), landedPen=all(landed).find(el=>hasClass(el,'making-brush'));
  t.api.feed(start('c')); assert.equal(t.findAll('making-work')[0],b); assert.equal(t.find('making-result'),landed);
  assert.equal(all(landed).find(el=>hasClass(el,'making-brush')),landedPen);
  t.api.feed({type:'done',ok:false}); assert.equal(t.find('making-result'),landed);
});
test('同一行程的顺路字段更新和重复事件不会重绘或补播', () => {
  const t=setup(); t.api.begin(); const p=plan(); t.api.feed(p);
  const before=t.findAll('making-stop'), brushes=t.findAll('making-brush'), title=t.find('making-paper-title').textContent;
  p.data.stops[0].along={coffee:[{name:'补充资料'}]}; t.api.feed(p); t.api.feed(p);
  assert.deepEqual(t.findAll('making-stop'),before); assert.deepEqual(t.findAll('making-brush'),brushes);
  assert.ok(t.findAll('making-stop').every(s=>s.dataset.drawVersion==='1'));
  assert.equal(t.find('making-paper-title').textContent,title);
});
test('仅修改一站的时间只更新那一站，新增站不重建既有站', () => {
  const t=setup(); t.api.begin(); const p=plan(); p.data.stops.forEach((s,i)=>{s.id='p'+i;});t.api.feed(p);
  const [a,b]=t.findAll('making-stop'), aContent=a.children[2];
  p.data.stops[1].start='14:00'; t.api.feed(p);
  assert.deepEqual(t.findAll('making-stop'),[a,b]); assert.equal(a.children[2],aContent);
  assert.equal(a.dataset.drawVersion,'1'); assert.equal(b.dataset.drawVersion,'2'); assert.match(b.textContent,/14:00/);
  p.data.stops.push({id:'p2',name:'新增一站',start:'15:00'}); t.api.feed(p);
  assert.equal(t.findAll('making-stop')[0],a); assert.equal(t.findAll('making-stop')[1],b);
  assert.equal(t.findAll('making-stop')[2].dataset.drawVersion,'1');
});
test('同名但不同地点或重复到访不会被合并，调整顺序仍复用地点纸卡', () => {
  const t=setup(); t.api.begin(); const p=plan(0);
  p.data.stops=[{id:'a',name:'同名地点',start:'13:00'},{id:'b',name:'同名地点',start:'14:00'},{id:'a',name:'同名地点',start:'15:00'}];
  t.api.feed(p); const [a,b,a2]=t.findAll('making-stop'); assert.equal(new Set([a,b,a2]).size,3);
  p.data.stops=[p.data.stops[1],p.data.stops[0],p.data.stops[2]]; t.api.feed(p);
  assert.deepEqual(t.findAll('making-stop'),[b,a,a2]); assert.equal(a2.dataset.drawVersion,'1');
  assert.ok(!t.container.textContent.includes('PRIVATE'));
});
test('无编号同名不同坐标站点分别保留，坐标不会写入界面', () => {
  const t=setup(); t.api.begin(); const p=plan(0);
  p.data.stops=[{name:'同名地点',location:'121.1,31.1'},{name:'同名地点',location:'121.2,31.2'}];t.api.feed(p);
  const [a,b]=t.findAll('making-stop');p.data.stops.reverse();t.api.feed(p);
  assert.deepEqual(t.findAll('making-stop'),[b,a]);assert.ok(!/121\./.test(t.container.textContent));
});
test('错误事件立即停止笔迹，关闭再开不补播待处理画笔', () => {
  const t=setup();t.api.begin();t.api.feed(start());t.api.feed(plan());
  t.api.feed({type:'error'});assert.ok(t.container.classList.contains('making-still'));
  assert.equal(t.findAll('is-arriving').length,0);assert.equal(t.findAll('is-new').length,0);
  t.api.begin();t.api.feed(start());t.findAll('making-control')[0].click();t.findAll('making-control')[0].click();
  assert.equal(t.findAll('is-new').length,0);assert.equal(t.findAll('making-brush-tip').length,1);
});
test('画笔、笔迹、连线使用有限 transform 和 opacity 动画', () => {
  const t=setup();t.api.begin();t.api.feed(plan());
  assert.equal(t.findAll('making-brush-handle').length,2);assert.equal(t.findAll('making-brush-ferrule').length,2);
  assert.equal(t.findAll('making-brush-tip').length,2);assert.equal(t.findAll('making-pointer').length,0);
  const frames=css.slice(css.indexOf('@keyframes'),css.indexOf('/* 笔迹留下'));
  assert.ok(!/\b(left|top|width|height|clip-path)\s*:/.test(frames));
  assert.ok(!css.includes('infinite'));assert.ok(!source.includes('setTimeout'));
  assert.match(css,/#making-studio\{flex-shrink:0\}/);assert.match(css,/min-height:44px/);
});
test('替换后跨到次日的到达时间正常显示，非法时间不展示', () => {
  const t=setup();t.api.begin();const p=plan(4);
  p.data.stops[0].start='23:50';p.data.stops[1].start='次日 00:15';
  p.data.stops[2].start='次日 25:00';p.data.stops[3].start='09:80';t.api.feed(p);
  assert.deepEqual(t.findAll('making-stop-time').map(el=>el.textContent),['23:50','次日 00:15','','']);
});
test('电影画布只在首份真实地点到来时轻推一次，后续修订不重放全画布', () => {
  const t=setup();t.api.begin();const canvas=t.find('making-paper');
  assert.equal(t.find('making-eyebrow').textContent,'下一站 · 旅行画布');
  assert.equal(canvas.dataset.cameraVersion,'0');assert.ok(!canvas.classList.contains('is-camera'));
  t.api.feed(start());assert.equal(canvas.dataset.cameraVersion,'0');
  const p=plan();t.api.feed(p);assert.equal(canvas.dataset.cameraVersion,'1');assert.ok(canvas.classList.contains('is-camera'));
  assert.equal(t.find('making-scene-label').textContent,'已收到 2 个地点');
  const cards=t.findAll('making-stop');p.data.stops[0].start='14:10';t.api.feed(p);
  assert.equal(t.find('making-paper'),canvas);assert.equal(canvas.dataset.cameraVersion,'1');
  assert.equal(t.findAll('making-stop')[0],cards[0]);assert.ok(cards[0].classList.contains('is-revised'));
  assert.ok(!cards[0].classList.contains('is-arriving'));assert.equal(cards[1].dataset.drawVersion,'1');
  t.api.feed({type:'done',ok:true});assert.ok(canvas.classList.contains('is-camera'));
});
test('首次为空行程时不推镜头，真正地点返回后才允许一次', () => {
  const t=setup();t.api.begin();t.api.feed({type:'itinerary',data:{stops:[]}});
  assert.equal(t.find('making-paper').dataset.cameraVersion,'0');t.api.feed(plan());
  assert.equal(t.find('making-paper').dataset.cameraVersion,'1');
});
test('切后台立即取消镜头、卡片和光轨动作，回来不补播旧动画', () => {
  const t=setup();t.api.begin();t.api.feed(plan());t.hide(true);
  assert.ok(t.container.classList.contains('making-still'));assert.ok(!t.find('making-paper').classList.contains('is-camera'));
  assert.equal(t.findAll('is-arriving').length,0);t.hide(false);
  assert.ok(!t.container.classList.contains('making-still'));assert.ok(!t.find('making-paper').classList.contains('is-camera'));
  t.api.feed(plan());assert.ok(!t.find('making-paper').classList.contains('is-camera'));
});
test('减弱动态、主动关闭和错误均禁止整幅镜头重启', () => {
  for(const way of ['reduced','switch','error']){
    const t=setup({reduced:way==='reduced'});t.api.begin();
    if(way==='switch')t.findAll('making-control')[0].click();
    t.api.feed(plan());if(way==='error')t.api.feed({type:'error'});
    assert.ok(!t.find('making-paper').classList.contains('is-camera'));
    if(way==='reduced')t.reduce(false);if(way==='switch')t.findAll('making-control')[0].click();
    assert.ok(!t.find('making-paper').classList.contains('is-camera'));
    assert.equal(t.findAll('is-arriving').length,0);assert.equal(t.findAll('is-revised').length,0);
  }
});
test('新一轮重置电影画布，仍不预填任何地点或时间', () => {
  const t=setup();t.api.begin();t.api.feed(plan());t.api.finish({completed:true});t.api.begin();
  assert.equal(t.findAll('making-stop').length,0);assert.equal(t.find('making-paper').dataset.cameraVersion,'0');
  assert.equal(t.find('making-scene-label').textContent,'旅程 · 正在成形');
  assert.ok(!t.container.textContent.includes('离线地点'));assert.ok(!t.container.textContent.includes('13:00'));
});
test('独立演示页必须手动播放，取消旧回调，修改一站不重新开始', () => {
  const nodes=new Map(),callbacks=new Map(),events=[],finishes=[];let timer=0,begins=0;
  const get=id=>{if(!nodes.has(id))nodes.set(id,new Element());return nodes.get(id);};
  const doc={hidden:false,getElementById:get,addEventListener(){}};
  const ctx=vm.createContext({document:doc,setTimeout:fn=>{const id=++timer;callbacks.set(id,()=>{callbacks.delete(id);fn();});return id;},clearTimeout:id=>callbacks.delete(id)});
  ctx.window=ctx;ctx.addEventListener=()=>{};ctx.TGMaking={begin(){begins++;},feed(ev){events.push(JSON.parse(JSON.stringify(ev)));},finish(ev){finishes.push(ev);}};
  const script=[...demoSource.matchAll(/<script>([\s\S]*?)<\/script>/g)][0][1];new vm.Script(script).runInContext(ctx);
  assert.equal(begins,0);assert.equal(callbacks.size,0);assert.equal(events.length,0);
  get('demo-play').click();const obsolete=[...callbacks.values()];get('demo-play').click();obsolete.forEach(fn=>fn());
  assert.equal(begins,2);assert.equal(events.length,0);assert.equal(callbacks.size,5);
  [...callbacks.values()].forEach(fn=>fn());assert.equal(callbacks.size,0);
  assert.equal(events.filter(ev=>ev.type==='itinerary').length,1);
  get('demo-revise').click();assert.equal(begins,2);
  const revisions=events.filter(ev=>ev.type==='itinerary');assert.equal(revisions[1].data.stops[1].start,'18:30');
  assert.equal(revisions[0].data.stops[1].start,'18:10');
  get('demo-stop').click();assert.equal(finishes.length,1);assert.equal(callbacks.size,0);
  const n=events.length;get('demo-revise').click();assert.equal(events.length,n);
  assert.match(demoSource,/界面演示 · 非实时排程/);assert.ok(!/\b(?:fetch|XMLHttpRequest|WebSocket)\s*\(/.test(script));
});
test('第六张卡仍在有限收尾预算内，正常done不截尾，出错即清理', () => {
  const t=setup();t.api.begin();t.api.feed(plan(6));const last=t.findAll('making-stop')[5];
  const order=Number(last.style.getPropertyValue('--making-order'));assert.equal(order,5);
  // 从实际声明取时长与延迟，验证最后一张卡的总时长，而不是另造一份动画参数。
  const rules=[...css.matchAll(/animation:(making-[\w-]+)\s+([\d.]+)s[^;}]*;animation-delay:calc\((?:(\.[\d]+|[\d.]+)s \+ )?var\(--making-order,0\)\*(\.[\d]+|[\d.]+)s\)/g)];
  assert.ok(rules.length>=5);
  const latest=Math.max(...rules.map(match=>Number(match[2])+Number(match[3]||0)+order*Number(match[4])));
  assert.ok(latest<=2,`最后一站总时长 ${latest} 秒超过 2 秒预算`);
  t.api.feed({type:'done',ok:true});t.api.finish({completed:true});
  assert.equal(t.findAll('making-stop')[5],last);assert.ok(last.classList.contains('is-arriving'));
  assert.ok(!t.container.classList.contains('making-still'));assert.ok(!source.includes('setTimeout'));
  t.api.finish({error:true});assert.ok(t.container.classList.contains('making-still'));
  assert.equal(t.findAll('is-arriving').length,0);assert.ok(!t.find('making-paper').classList.contains('is-camera'));
});

test('视图隐藏保留制作记录，恢复原DOM且不补播动画', () => {
  const t=setup();t.api.begin();t.api.feed(start());t.api.feed(result());t.api.feed(plan());t.api.finish({completed:true});
  const before=t.container.textContent, card=t.find('making-stop'), record=t.find('making-record');
  assert.equal(t.api.setVisible(false),false);assert.ok(t.container.hidden);assert.ok(t.container.classList.contains('making-still'));
  assert.equal(t.findAll('is-arriving').length,0);assert.ok(!t.find('making-paper').classList.contains('is-camera'));
  assert.equal(t.api.setVisible(true),true);assert.equal(t.container.hidden,false);
  assert.equal(t.find('making-stop'),card);assert.equal(t.find('making-record'),record);assert.equal(t.container.textContent,before);
  assert.equal(t.findAll('is-arriving').length,0);assert.equal(t.find('making-paper').dataset.cameraVersion,'1');
});
test('隐藏时到来的真实结果仍记录，但新轮和返回都不会偷偷播放', () => {
  const t=setup();assert.equal(t.api.setVisible(false),false);t.api.begin();t.api.feed(start());t.api.feed(result());t.api.feed(plan());t.api.finish({completed:true});
  assert.ok(t.container.hidden);assert.match(t.container.textContent,/离线地点1/);assert.equal(t.findAll('is-arriving').length,0);
  t.api.setVisible(true);assert.equal(t.container.hidden,false);assert.equal(t.findAll('is-arriving').length,0);assert.ok(!t.find('making-paper').classList.contains('is-camera'));
  t.api.reset();assert.equal(t.api.setVisible(true),false);assert.ok(t.container.hidden);
});

const failures=[];
for(const [name,fn] of cases){try{fn();console.log('通过：'+name);}catch(e){failures.push(name);console.error('失败：'+name+'：'+e.stack);}}
assert.equal(failures.length,0,failures.join('；'));
console.log(`${cases.length} 项制作台离线检查通过。`);
