// 离线验证纪念小画的数据边界与真实脚本交互，不把模拟画布当手机视觉验收。
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const source = fs.readFileSync(new URL('../../frontend/static/day-gift.js', import.meta.url), 'utf8');
const trip = (count=4) => ({date:'2026-11-15',city:'上海',title:'私人住址不能印在图上',note:'私人感想',
  user_id:'private-user',session_id:'private-session',start:{name:'私宅',location:'120,30'},
  stops:Array.from({length:count},(_,i)=>({name:['南京路步行街','外滩家宴·上海菜(外滩豫园店)','外滩','外白渡桥'][i%4],icon:['🛍','🍜','🏞','🏞'][i%4],location:'121.49,31.23'}))});
function drawing() {
  const calls=[],ctx={font:'',textAlign:'left'};
  for(const name of ['beginPath','moveTo','lineTo','stroke','fill','arc','ellipse','bezierCurveTo','quadraticCurveTo','fillRect','strokeRect','save','restore','translate','rotate','setLineDash'])ctx[name]=(...args)=>calls.push([name,...args]);
  ctx.measureText=value=>({width:[...value].length*(Number(ctx.font.match(/([\d.]+)px/)?.[1])||24)});
  ctx.fillText=(value,...args)=>calls.push(['text',value,...args]);
  return {calls,canvas:{width:0,height:0,getContext:()=>ctx}};
}
function setup({share=true,canShare=true,autoBlob=true,noContext=false}={}) {
  const elements=[],canvases=[],pending=[],created=[],revoked=[],shares=[];
  class Element {
    constructor(tag){this.tagName=tag;this.children=[];this.listeners={};this.attrs={};this.hidden=false;this.disabled=false;this.open=false;this._text='';elements.push(this);}
    set textContent(v){this._text=String(v);this.children=[];}get textContent(){return this._text+this.children.map(c=>c.textContent).join('');}
    set innerHTML(v){throw new Error('不得拼入HTML：'+v);}
    append(...children){this.children.push(...children);children.forEach(c=>c.parent=this);}
    appendChild(child){this.append(child);return child;}
    setAttribute(k,v){this.attrs[k]=v;}
    addEventListener(k,v){(this.listeners[k]||=[]).push(v);}
    async fire(k,event={}){for(const fn of this.listeners[k]||[])await fn(event);}
    showModal(){this.open=true;}
    close(){this.open=false;for(const fn of this.listeners.close||[])fn({});}
    remove(){this.removed=true;if(this.parent)this.parent.children=this.parent.children.filter(x=>x!==this);}
  }
  const document={body:new Element('body'),createElement(tag){const el=new Element(tag);if(tag==='canvas'){
    const d=drawing();el.getContext=noContext?()=>null:d.canvas.getContext;el.calls=d.calls;canvases.push(el);
    el.toBlob=(fn,type)=>{assert.equal(type,'image/png');if(autoBlob)fn({type,size:32});else pending.push(fn);};
  }return el;}};
  const navigator={};if(share)navigator.share=async payload=>{shares.push(payload);if(navigator.failure)throw navigator.failure;};
  if(canShare!==null)navigator.canShare=payload=>{assert.equal(payload.files.length,1);return canShare;};
  const context=vm.createContext({document,navigator,File:class{constructor(parts,name,{type}){this.parts=parts;this.name=name;this.type=type;}},
    URL:{createObjectURL(blob){const url='blob:offline-'+created.length;created.push({blob,url});return url;},revokeObjectURL(url){revoked.push(url);}}});
  context.window=context;
  new vm.Script(source,{filename:'day-gift.js'}).runInContext(context);
  return {api:context.TGDayGift,document,elements,canvases,pending,created,revoked,shares,navigator,
    find:(name)=>elements.findLast(el=>el.textContent===name&&!el.removed),
    dialog:()=>document.body.children.find(el=>el.tagName==='dialog'),
    status:()=>elements.findLast(el=>el.className==='day-gift-status'),
    image:()=>elements.findLast(el=>el.tagName==='img'),
  };
}
const cases=[
  ['只接收已确认地点字段，私人出发点、感想、标题、编号和坐标不进入图片',()=>{
    const t=setup(),sourceTrip=trip(),copy=JSON.stringify(sourceTrip),d=drawing();
    const out=t.api.draw(d.canvas,sourceTrip);
    const rendered=d.calls.filter(c=>c[0]==='text').map(c=>c[1]).join('|');
    assert.match(rendered,/南京路步行街/);assert.match(rendered,/外白渡桥/);assert.match(rendered,/艺术示意/);
    assert.doesNotMatch(rendered,/private|私人|私宅|121\.49|120,30/);
    assert.deepEqual(Object.keys(out.data).sort(),['appName','city','date','pages','sample','stops']);
    assert.equal(JSON.stringify(sourceTrip),copy);
  }],
  ['相同足迹生成确定性的画面；缺坐标仍按已确认顺序作艺术连线',()=>{
    const t=setup(),a=drawing(),b=drawing(),p=trip();p.stops.forEach(s=>delete s.location);
    t.api.draw(a.canvas,p);t.api.draw(b.canvas,p);assert.deepEqual(a.calls,b.calls);
    assert.match(a.calls.filter(c=>c[0]==='text').map(c=>c[1]).join(''),/不是导航地图或 GPS 轨迹/);
  }],
  ['只有一站有单站赠语；零站或坏名称不虚构地点',()=>{
    const t=setup(),d=drawing();t.api.draw(d.canvas,trip(1));
    assert.ok(d.calls.some(c=>c[0]==='text'&&c[1].includes('一站也值得')));
    for(const p of [trip(0),{stops:[null,{}, {name:45},{name:'   '}]}])assert.throws(()=>t.api.prepare(p),/没有可画的地点/);
  }],
  ['多站分页完整保留原顺序与站序，不把备选行程拼在一起',()=>{
    const t=setup(),p=trip(13);p.stops.forEach((s,i)=>s.name='真实记录站点'+i);
    assert.equal(t.api.prepare(p).pages,4);const printed=[];
    for(let page=0;page<4;page++){const d=drawing();t.api.draw(d.canvas,p,{},page);printed.push(...d.calls.filter(c=>c[0]==='text'&&/^真实记录站点/.test(c[1])).map(c=>c[1]));assert.ok(d.canvas.height<6000);}
    assert.deepEqual(printed,p.stops.map(s=>s.name));assert.throws(()=>t.api.draw(drawing().canvas,p,{},4),/找不到/);
  }],
  ['长名称换行完整绘出，极端输入明确失败而不截掉地点',()=>{
    const t=setup(),p=trip(1),d=drawing();p.stops[0].name='长名称中文地点'.repeat(20);
    t.api.draw(d.canvas,p);const names=d.calls.filter(c=>c[0]==='text'&&c[1].includes('长')).map(c=>c[1]);
    const all=d.calls.filter(c=>c[0]==='text').map(c=>c[1]);assert.ok(names.length>1);assert.ok(all.join('').includes(p.stops[0].name));
    p.stops[0].name='名'.repeat(10000);assert.throws(()=>t.api.draw(drawing().canvas,p),/名称太长/);
  }],
  ['示例标记进入图片、弹层、文件名，不伪装成用户去过',async()=>{
    const t=setup();await t.api.open(trip(),{sample:true});
    assert.match(t.dialog().textContent,/这是示例，不是你的出行记录/);
    assert.ok(t.canvases[0].calls.some(c=>c[0]==='text'&&c[1]==='示例 · 不是你的出行记录'));
    assert.match(t.find('保存这一页').download,/^示例-/);assert.match(t.image().alt,/^示例/);
  }],
  ['生成后即返回，图片、下载和主动系统分享可用，分享无内部信息',async()=>{
    const t=setup();await t.api.open(trip());assert.equal(t.dialog().open,true);assert.equal(t.image().hidden,false);
    const save=t.find('保存这一页');assert.equal(save.href,t.created[0].url);assert.match(save.download,/\.png$/);
    assert.equal(t.shares.length,0);await t.find('分享这一页').fire('click');assert.equal(t.shares.length,1);
    assert.deepEqual(Object.keys(t.shares[0]).sort(),['files','title']);assert.doesNotMatch(JSON.stringify(t.shares[0]),/private|私人|坐标/);
  }],
  ['系统不支持文件分享时仍能保存；取消分享不报失败，系统错误给替代方式',async()=>{
    for(const options of [{share:false},{canShare:false},{canShare:null}]){const t=setup(options);await t.api.open(trip());assert.equal(t.find('分享这一页').hidden,true);assert.equal(t.find('保存这一页').hidden,false);}
    const t=setup();await t.api.open(trip());const before=t.status().textContent;
    t.navigator.failure={name:'AbortError'};await t.find('分享这一页').fire('click');assert.equal(t.status().textContent,before);
    t.navigator.failure={name:'NotAllowedError'};await t.find('分享这一页').fire('click');assert.match(t.status().textContent,/保存图片后自行发送/);
  }],
  ['分页只保存当前页，每次翻页撤销旧图片地址，关闭释放剩余地址',async()=>{
    const t=setup();await t.api.open(trip(6));assert.equal(t.find('上一页').disabled,true);
    await t.find('下一页').fire('click');assert.equal(t.revoked[0],t.created[0].url);assert.match(t.find('保存这一页').download,/-2\.png$/);
    assert.equal(t.find('下一页').disabled,true);assert.match(t.image().alt,/第2页/);
    await t.find('关闭').fire('click');assert.equal(t.dialog(),undefined);assert.deepEqual(t.revoked,t.created.map(x=>x.url));
  }],
  ['关闭或重新打开时，迟到的图片不会重新显示旧弹层或泄漏地址',async()=>{
    const t=setup({autoBlob:false});const first=t.api.open(trip(1));const old=t.dialog();
    const latest=t.api.open(trip(2));assert.equal(old.removed,true);
    t.pending[0]({type:'image/png'});await first;assert.equal(t.created.length,0);
    t.pending[1]({type:'image/png'});await latest;assert.equal(t.created.length,1);assert.equal(t.image().hidden,false);
    const third=t.api.open(trip(3));await t.find('关闭').fire('click');t.pending[2]({type:'image/png'});await third;
    assert.equal(t.created.length,1);assert.equal(t.revoked.length,1);assert.equal(t.dialog(),undefined);
  }],
  ['画布或图片失败留中文提示和重试，不暴露坏下载链接',async()=>{
    const failed=setup({noContext:true});await failed.api.open(trip());assert.match(failed.status().textContent,/不能画图/);assert.equal(failed.find('保存这一页').hidden,true);
    const t=setup({autoBlob:false}),first=t.api.open(trip());t.pending[0](null);await first;
    assert.match(t.status().textContent,/没生成出来/);assert.equal(t.find('重新画这一页').hidden,false);
    const retry=t.find('重新画这一页').fire('click');t.pending[1]({type:'image/png'});await retry;
    assert.equal(t.image().hidden,false);assert.equal(t.find('保存这一页').hidden,false);
  }],
  ['地点含 HTML 只作为文字进入画布和辅助说明，任何路径不拼入 HTML',async()=>{
    const t=setup(),p=trip(1);p.stops[0].name='<img src=x onerror=alert(1)>';
    await t.api.open(p);assert.ok(t.canvases[0].calls.some(c=>c[0]==='text'&&c[1].includes('<img')));assert.match(t.image().alt,/<img/);
    assert.equal(t.elements.filter(el=>el.tagName==='img').length,1);
  }],
];
for(const [name,test] of cases){await test();console.log('通过：'+name);}
console.log(`当天小画离线检查通过：${cases.length} 组。`);
