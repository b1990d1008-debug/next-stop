/* 加载真实攻略视图与制作台，通过实际入口切换；网络和行程渲染的其它部分用替身。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const read = name => fs.readFileSync(new URL('../../frontend/static/'+name, import.meta.url),'utf8');
const sources=['making.js','guides.js'].map(name=>[name,read(name)]);
const flush=async()=>{for(let i=0;i<5;i++)await new Promise(setImmediate);};
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return{promise,resolve,reject};};
class Element {
  constructor(tag='div'){this.tagName=tag;this.children=[];this.parent=null;this.listeners={};this.attributes={};this.dataset={};this.hidden=false;this.open=false;this.className='';this._text='';this._html='';this.value='';
    this.style={values:{},setProperty(k,v){this.values[k]=String(v);}};
    this.classList={contains:n=>this.className.split(' ').includes(n),add:(...names)=>{this.className=[...new Set([...this.className.split(' ').filter(Boolean),...names])].join(' ');},remove:n=>{this.className=this.className.split(' ').filter(x=>x!==n).join(' ');},toggle:(n,force)=>{const on=force??!this.classList.contains(n);if(on)this.classList.add(n);else this.classList.remove(n);return on;}};
  }
  set textContent(v){this._text=String(v);this._html='';this.children=[];} get textContent(){return this._text+this.children.map(c=>c.textContent).join('');}
  set innerHTML(v){this._html=String(v);this._text='';this.children=[];} get innerHTML(){return this._html;}
  append(...children){children.forEach(c=>{c.remove();c.parent=this;this.children.push(c);});}
  replaceChildren(...children){this.children.forEach(c=>c.parent=null);this.children=[];this._text='';this._html='';this.append(...children);}
  insertBefore(child,reference){child.remove();child.parent=this;this.children.splice(reference?this.children.indexOf(reference):this.children.length,0,child);}
  remove(){if(this.parent)this.parent.children=this.parent.children.filter(c=>c!==this);this.parent=null;}
  setAttribute(k,v){this.attributes[k]=String(v);} getAttribute(k){return this.attributes[k];}
  addEventListener(k,fn){(this.listeners[k]||=[]).push(fn);}
  fire(k,event={}){return Promise.all((this.listeners[k]||[]).map(fn=>fn({preventDefault(){},...event})));}
  querySelectorAll(){return[];} querySelector(){return null;}
  close(){this.open=false;}
}
const all=node=>[node,...node.children.flatMap(all)];
const memory=()=>{const values=new Map();return{getItem:k=>values.get(k)||null,setItem:(k,v)=>values.set(k,String(v))};};
function setup({mobile=false,reduced=false,withPlan=true}={}){
  const ids=['guide-dialog','city','examples','head','map','timeline','legend','plan','inspire','back-to-mine','guide-bar','guide-play','guide-notice','show-inspire','guide-sort','editor-section','creator-section','editor-guides','creator-guides','user-guides','saved-section','saved-guides','making-studio','show-making'];
  const nodes=new Map(ids.map(id=>{const n=new Element();n.id=id;return[id,n];}));
  const get=id=>nodes.get(id.replace(/^#/,'')), doc=new Element();doc.hidden=false;doc.createElement=tag=>new Element(tag);doc.getElementById=get;doc.querySelectorAll=()=>[];
  get('making-studio').hidden=true;get('show-making').hidden=true;
  const close=new Element('button');get('guide-dialog').querySelector=()=>close;
  const media={matches:reduced,addEventListener(type,fn){this.listener=fn;}};
  const itinerary={id:'mine-A',title:'我的A行程',date:'2026-11-15',stops:[{id:'A1',name:'我的A地点',start:'10:00'}]};
  const guide={id:'guide-B',title:'别人的B攻略',author_name:'作者B',itinerary:{id:'guide-B',stops:[{name:'攻略B地点',start:'11:00'}]}};
  const control={guide:null}, renders=[], context=vm.createContext({console,document:doc,$:get,localStorage:memory(),sessionStorage:memory(),location:{pathname:'/'},history:{replaceState(){}},
    busy:false,viewingGuide:null,itinerary:withPlan?itinerary:null,shown:null,map:null,overlays:[],markers:[],sessionReady:new Promise(()=>{}),
    matchMedia:()=>media,addEventListener(){},isMobile:()=>mobile,setTab(){},esc:v=>String(v||''),
    renderItinerary(it,opts){context.shown=it;renders.push({it,opts});context.TGGuides.showPlan();},
    api:path=>path==='/api/guides/guide-B'?(control.guide?.promise||Promise.resolve(guide)):Promise.resolve({tags:[],guides:[]}),
    fetch(){throw new Error('测试不得访问网络');},setTimeout(){throw new Error('不得新增动画等待');}});
  context.window=context;sources.forEach(([name,code])=>new vm.Script(code,{filename:name}).runInContext(context));
  const making=context.TGMaking, studio=get('making-studio');
  const find=cls=>all(studio).find(n=>n.classList.contains(cls));
  const chooseGuide=async()=>{await doc.fire('click',{target:{closest:s=>s==='[data-open-guide]'?{dataset:{openGuide:'guide-B'}}:null}});await flush();};
  const back=()=>get('guide-bar').fire('click',{target:{closest:s=>s==='[data-guide-back]'?{}:null}});
  const finish=({error=false}={})=>{making.begin();making.feed({type:'status',tool:'search_places',call_id:'A'});making.feed({type:'tool_result',tool:'search_places',call_id:'A',outcome:'success',summary:'A地点已返回'});making.feed({type:'itinerary',data:itinerary});making.finish({completed:!error,error});context.TGGuides.showPlan();};
  return{context,get,doc,studio,find,making,finish,chooseGuide,back,control,renders,media};
}
const cases=[
  ...[false,true].map(mobile=>[`${mobile?'手机':'电脑'}：A完成→灵感→B预览→回自己，保留原记录且不重播`,async()=>{
    const t=setup({mobile});t.finish();const card=t.find('making-stop'),record=t.find('making-record'),body=t.studio.textContent;
    t.find('making-log').open=true;assert.equal(t.studio.hidden,false);assert.equal(t.get('show-making').hidden,false);
    await t.get('show-inspire').fire('click');await flush();assert.equal(t.studio.hidden,true);assert.equal(t.get('show-making').hidden,true);assert.equal(t.get('inspire').hidden,false);
    await t.chooseGuide();assert.equal(t.context.viewingGuide.id,'guide-B');assert.equal(t.context.shown.id,'guide-B');assert.equal(t.studio.hidden,true);assert.equal(t.get('show-making').hidden,true);
    await t.back();assert.equal(t.context.viewingGuide,null);assert.equal(t.context.shown.id,'mine-A');assert.equal(t.studio.hidden,false);assert.equal(t.get('show-making').hidden,false);
    assert.equal(t.find('making-stop'),card);assert.equal(t.find('making-record'),record);assert.equal(t.studio.textContent,body);assert.equal(t.find('making-log').open,true);
    assert.equal(t.find('making-paper').dataset.cameraVersion,'1');assert.ok(!t.find('making-paper').classList.contains('is-camera'));assert.ok(!card.classList.contains('is-arriving'));
  }]),
  ['直接从本人行程预览攻略，同样隐藏旧制作台',async()=>{const t=setup();t.finish();await t.chooseGuide();assert.equal(t.studio.hidden,true);await t.back();assert.equal(t.studio.hidden,false);}],
  ['没有本轮记录时不显示空制作台或查看入口',async()=>{const t=setup({withPlan:false});t.context.TGGuides.showPlan();assert.ok(t.studio.hidden);assert.ok(t.get('show-making').hidden);await t.chooseGuide();await t.back();assert.ok(t.studio.hidden);assert.ok(t.get('show-making').hidden);}],
  ['收起及关闭动效的选择跨视图保留',async()=>{const t=setup();t.finish();const controls=all(t.studio).filter(n=>n.tagName==='button');await controls.find(n=>n.textContent==='收起过程').fire('click');await controls.find(n=>n.textContent==='关闭动效').fire('click');await t.chooseGuide();await t.back();assert.ok(t.find('making-body').hidden);assert.ok(t.studio.classList.contains('making-still'));assert.ok(controls.some(n=>n.textContent==='展开过程'));assert.ok(controls.some(n=>n.textContent==='开启动效'));}],
  ['减少动态效果与后台状态不会被返回自己行程覆盖',async()=>{for(const mode of ['reduce','background']){const t=setup({reduced:mode==='reduce'});t.finish();await t.chooseGuide();if(mode==='background'){t.doc.hidden=true;await t.doc.fire('visibilitychange');}await t.back();assert.ok(t.studio.classList.contains('making-still'));assert.ok(!t.find('making-paper').classList.contains('is-camera'));}}],
  ['错误状态和已经收到的地点在返回时保持原样',async()=>{const t=setup();t.finish({error:true});const before=t.studio.textContent;await t.chooseGuide();await t.back();assert.equal(t.studio.textContent,before);assert.match(before,/这次制作中断了/);assert.ok(t.studio.classList.contains('making-still'));}],
  ['已返回本人行程后迟到的攻略响应不能再次隐藏制作台',async()=>{const t=setup();t.finish();t.control.guide=deferred();await t.chooseGuide();await t.back();t.control.guide.resolve({id:'guide-B',title:'迟到攻略',itinerary:{id:'guide-B',stops:[]}});await flush();assert.equal(t.context.viewingGuide,null);assert.equal(t.studio.hidden,false);assert.equal(t.context.shown.id,'mine-A');}],
  ['制作台模块异常不阻止攻略预览和返回',async()=>{const t=setup();t.finish();t.making.setVisible=()=>{throw new Error('模拟辅助视图故障');};await t.chooseGuide();assert.equal(t.context.shown.id,'guide-B');assert.ok(t.studio.hidden);await t.back();assert.equal(t.context.shown.id,'mine-A');}],
  ['主时间表保留真实showPlan集成入口',async()=>{assert.match(read('app.js'),/function renderItinerary\([^]*?window\.TGGuides\?\.showPlan\(\)/);}],
];
const failures=[];
for(const[name,test]of cases){try{await test();console.log('PASS:',name);}catch(error){failures.push(name);console.log('FAIL:',name,error.stack);}}
assert.deepEqual(failures,[]);
console.log(`${cases.length} 项制作台/攻略视图切换检查通过（全离线）。`);
