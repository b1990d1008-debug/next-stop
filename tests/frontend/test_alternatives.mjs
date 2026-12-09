// 候选和替换全部使用隔离响应；不查询真实餐厅、不调用模型。
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const source=fs.readFileSync(new URL('../../frontend/static/alternatives.js',import.meta.url),'utf8');
const initial={id:'offline-itinerary',end_time:'19:00',stops:[{id:'old',name:'原餐厅',start:'12:00',end:'13:00'},{id:'park',name:'原公园',start:'14:00',end:'16:00'}]};
const replacement={...initial,end_time:'19:30',stops:[{id:'new',name:'新餐厅',start:'12:30',end:'13:30'},initial.stops[1]]};
const diningCategory={id:'dining',label:'餐厅',kind:'dining',keyword:'',price_filter:true,source:'高德分类'};
const scenicCategory={id:'sightseeing',label:'景点',kind:'sightseeing',keyword:'',price_filter:false,source:'高德分类'};
const candidates=()=>({query_token:'query-one',revision:'rev-one',category_kind:'dining',category:{...diningCategory},stop:{id:'old',name:'原餐厅'},radius_m:1500,
  preferences:{food:'不吃辣、花生过敏',interests:['博物馆','不要酒吧'],budget:'人均150'},source:'高德地图',
  places:[{id:'a',name:'高分较远',rating:4.8,cost_per_person:100,distance_m:800,category:'本帮菜',tags:['上海菜'],photo:'https://example.test/a.jpg'},
    {id:'b',name:'同分较近',rating:4.8,cost_per_person:null,distance_m:200},
    {id:'c',name:'高分餐厅',rating:5,cost_per_person:200,distance_m:500},
    {id:'d',name:'暂无评分餐厅',rating:null,cost_per_person:50,distance_m:100},
    {id:'e',name:'同距低分',rating:3.9,cost_per_person:90,distance_m:200}]});
const previewData=()=>({proposal_token:'proposal-one',category_kind:'dining',category:{...diningCategory},itinerary:replacement,warnings:['后续活动可能迟到','营业时间以现场为准'],change:{old_name:'原餐厅',new_name:'新餐厅'}});
function scenicSetup() {
  const t=setup();t.options.kind='sightseeing';
  t.options.itinerary={id:'offline-itinerary',end_time:'19:00',stops:[{id:'old-sight',name:'原公园',start:'14:00',end:'16:00'}]};
  const data={...candidates(),category_kind:'sightseeing',category:{...scenicCategory},stop:{id:'old-sight',name:'原公园',category_kind:'sightseeing'},places:[
    {id:'s-one',name:'候选美术馆',category:'美术馆',rating:4.8,distance_m:100,cost_per_person:120,photo:'https://example.test/museum.jpg',open_today:'09:00-17:00'},
    {id:'s-two',name:'候选公园',category:'公园',rating:4.6,distance_m:200,cost_per_person:null},
  ]};
  const result={...previewData(),category_kind:'sightseeing',category:{...scenicCategory},itinerary:{...t.options.itinerary,end_time:'19:20',stops:[{id:'s-one',name:'候选美术馆',start:'14:20',end:'16:20'}]},warnings:['可能赶不上闭馆时间'],change:{old_name:'原公园',new_name:'候选美术馆'}};
  return {t,data,result};
}
function boardSetup(label='桌游',id='activity_board_games') {
  const t=setup();delete t.options.kind;
  t.options.itinerary={id:'offline-itinerary',end_time:'19:00',stops:[{id:'old-board',name:`原${label}场所`,start:'14:00',end:'16:00'}]};
  const category={id,label,kind:'other',keyword:label==='桌游'?'桌游':'',price_filter:false,source:'高德分类＋明确活动标签'};
  const data={...candidates(),category_kind:id,category,stop:{id:'old-board',name:`原${label}场所`},places:[{id:'board-one',name:`同类${label}候选`,category:label,rating:4.7,distance_m:200,cost_per_person:99}]};
  const result={...previewData(),category_kind:id,category,itinerary:{...t.options.itinerary,end_time:'19:10',stops:[{id:'board-one',name:`同类${label}候选`,start:'14:10',end:'16:10'}]},warnings:[],change:{old_name:`原${label}场所`,new_name:`同类${label}候选`}};
  return {t,data,result};
}
const settle=async()=>{for(let i=0;i<12;i++)await Promise.resolve();};
function setup(){
  const nodes=[],requests=[],busy=[],applied=[];let valid=true;
  const matches=(node,selector)=>selector.startsWith('.')?node.className.split(' ').includes(selector.slice(1)):selector.startsWith('#')?node.id===selector.slice(1):node.tagName===selector;
  class Element{
    constructor(tag){this.tagName=tag;this.children=[];this.parent=null;this.listeners={};this.attrs={};this.className='';this.value='';this.hidden=false;this.disabled=false;this._text='';this.open=false;nodes.push(this);}
    set textContent(value){this._text=String(value);this.children.forEach(c=>c.parent=null);this.children=[];}get textContent(){return this._text+this.children.map(c=>c.textContent).join('');}
    set innerHTML(value){throw new Error('禁止拼HTML：'+value);}
    append(...children){children.forEach(c=>{c.parent=this;this.children.push(c);});}appendChild(c){this.append(c);return c;}
    replaceChildren(...children){this.children.forEach(c=>c.parent=null);this.children=[];this._text='';this.append(...children);}
    setAttribute(name,value){this.attrs[name]=value;}
    querySelectorAll(selector){return this.children.flatMap(c=>[...(matches(c,selector)?[c]:[]),...c.querySelectorAll(selector)]);}
    querySelector(selector){return this.querySelectorAll(selector)[0]||null;}
    addEventListener(name,fn){(this.listeners[name]||=[]).push(fn);}
    async fire(name,event={}){if(this.disabled&&name==='click')return;for(const fn of this.listeners[name]||[])await fn({preventDefault(){},...event});}
    focus(){document.activeElement=this;}showModal(){this.open=true;}
    close(){this.open=false;for(const fn of this.listeners.close||[])fn({});}
    remove(){if(this.parent)this.parent.children=this.parent.children.filter(c=>c!==this);this.parent=null;this.removed=true;}
  }
  const document={body:new Element('body'),createElement:tag=>new Element(tag)};
  const context=vm.createContext({document,AbortController,URL,fetch:(url,opts)=>new Promise((resolve,reject)=>requests.push({url,body:JSON.parse(opts.body),signal:opts.signal,
    respond(data,status=200,headers={}){resolve({ok:status>=200&&status<300,status,headers:{get:name=>headers[name]||null},json:async()=>data});},fail(){reject(new TypeError('offline network failure'));}}))});context.window=context;
  new vm.Script(source,{filename:'alternatives.js'}).runInContext(context);
  const options={userId:'private-user',sessionId:'private-session',itinerary:initial,index:0,isCurrent:()=>valid,onBusy:v=>busy.push(v),onApplied:it=>{applied.push(it);valid=false;}};
  const connected=node=>node===document.body||node.parent&&connected(node.parent);
  const t={api:context.TGAlternatives,document,nodes,requests,busy,applied,options,setValid:value=>{valid=value;},
    open:()=>context.TGAlternatives.open(options),
    find:text=>nodes.findLast(n=>connected(n)&&n.textContent===text),
    field:label=>nodes.findLast(n=>connected(n)&&n.attrs['aria-label']===label),
    section:cls=>nodes.findLast(n=>connected(n)&&n.className===cls),
    names:()=>t.section('alt-list').querySelectorAll('h3').map(x=>x.textContent),
    card:index=>t.section('alt-list').children[index],
    async start(data=candidates()){assert.equal(t.open(),true);requests.at(-1).respond(data);await settle();},
    async preview(data=previewData()){const action=t.card(0).querySelector('button').fire('click');requests.at(-1).respond(data);await action;await settle();},
    dialog:()=>document.body.querySelector('dialog')};return t;
}
const cases=[
 ['首次只发身份、行程编号、站序和范围；否定偏好不自动变成搜索词',async()=>{
   const t=setup();await t.start();assert.equal(t.requests.length,1);
   assert.deepEqual(t.requests[0].body,{user_id:'private-user',session_id:'private-session',itinerary_id:'offline-itinerary',stop_index:0,stop_id:'old',radius_m:1500,keyword:''});
   assert.equal(t.field('餐厅关键词').value,'');assert.match(t.section('alt-preferences').textContent,/不吃辣、花生过敏/);
   assert.doesNotMatch(t.dialog().textContent,/private-user|private-session|offline-itinerary|rev-one|query-one/);
 }],
 ['评分同分按距离，未知置后；本地排序和预算不重新请求',async()=>{
   const t=setup();await t.start();assert.deepEqual(t.names(),['高分餐厅','同分较近','高分较远','同距低分','暂无评分餐厅']);assert.match(t.card(0).textContent,/距原餐厅约 500 米（直线）/);
   const sort=t.field('候选排序');sort.value='distance';await sort.fire('change');assert.deepEqual(t.names(),['暂无评分餐厅','同分较近','同距低分','高分餐厅','高分较远']);
   const cap=t.field('人均最多');cap.value='100';await cap.fire('input');assert.deepEqual(t.names(),['暂无评分餐厅','同距低分','高分较远']);
   cap.value='0';await cap.fire('input');assert.equal(t.names().length,0);assert.match(t.section('alt-status').textContent,/人均已知且符合/);
   cap.value='';await cap.fire('input');assert.equal(t.names().length,5);assert.equal(t.requests.length,1);assert.match(t.dialog().textContent,/人均未知/);
 }],
 ['关键词显式提交才查询，范围改变一次查询，旧响应不能覆盖新结果',async()=>{
   const t=setup();await t.start();const input=t.field('餐厅关键词');input.value='粤菜';await input.fire('input');assert.equal(t.requests.length,1);
   const first=t.section('alt-search').fire('submit');assert.equal(t.requests[1].body.keyword,'粤菜');
   const radius=t.field('附近范围');radius.value='3000';const last=radius.fire('change');assert.equal(t.requests.length,3);assert.equal(t.requests[1].signal.aborted,true);assert.equal(t.requests[2].body.radius_m,3000);
   const newest=candidates();newest.query_token='new-query';newest.places=[{id:'new',name:'最新候选'}];t.requests[2].respond(newest);await last;
   t.requests[1].respond(candidates());await first;assert.deepEqual(t.names(),['最新候选']);
 }],
 ['真实HTTP照片升级HTTPS且保留路径，坏图回退；其它协议和带账号地址拒绝',async()=>{
   const t=setup(),data=candidates();data.places=[{id:'x',name:'<img src=x onerror=alert(1)>',tags:['<script>bad</script>'],photo:'javascript:alert(1)'},{id:'y',name:'明文照片',photo:'http://example.test/photos/a.jpg?size=500'},{id:'z',name:'有效照片',photo:'https://example.test/a.jpg'},{id:'u',name:'不可用照片',photo:'https://user:secret@example.test/a.jpg'}];
   await t.start(data);assert.equal(t.section('alt-list').querySelectorAll('img').length,2);
   assert.deepEqual(t.section('alt-list').querySelectorAll('img').map(img=>img.src),['https://example.test/photos/a.jpg?size=500','https://example.test/a.jpg']);
   const img=t.section('alt-list').querySelector('img'),card=img.parent;await img.fire('error');assert.equal(card.querySelector('img'),null);assert.equal(card.children[0].hidden,false);
   assert.match(t.dialog().textContent,/<script>bad<\/script>/);assert.equal(t.section('alt-list').querySelectorAll('script').length,0);
 }],
 ['选店只拿预览，展示原店、新店、结束时间和全部冲突，不自动应用',async()=>{
   const t=setup();await t.start();await t.preview();assert.equal(t.requests.length,2);assert.equal(t.requests[1].url,'/api/stops/replace-preview');
   assert.deepEqual(t.requests[1].body,{user_id:'private-user',session_id:'private-session',query_token:'query-one',place_id:'c'});
   const shown=t.section('alt-proposal').textContent;assert.match(shown,/原来：原餐厅/);assert.match(shown,/换成：新餐厅/);assert.match(shown,/19:00 → 新结束 19:30/);assert.match(shown,/后续活动可能迟到/);assert.match(shown,/营业时间以现场为准/);
   assert.equal(t.applied.length,0);assert.equal(t.busy.length,0);assert.match(t.section('alt-status').textContent,/还没有替换/);
   await t.find('再选选').fire('click');assert.equal(t.requests.length,2);assert.equal(t.section('alt-proposal').hidden,true);assert.equal(t.names().length,5);
 }],
 ['确认只传提案token，提交中禁关，成功才改主视图且成功后仍解锁',async()=>{
   const t=setup();await t.start();await t.preview();const applying=t.find('确认替换').fire('click');
   assert.deepEqual(t.busy,[true]);assert.equal(t.find('关闭').disabled,true);assert.equal(t.requests[2].signal,undefined);
   assert.deepEqual(t.requests[2].body,{user_id:'private-user',session_id:'private-session',proposal_token:'proposal-one'});
   await t.find('关闭').fire('click');await t.dialog().fire('cancel');assert.ok(t.dialog());assert.equal(t.requests.length,3);
   t.requests[2].respond({itinerary:replacement});await applying;assert.equal(t.applied.length,1);assert.equal(t.applied[0],replacement);assert.deepEqual(t.busy,[true,false]);assert.equal(t.dialog(),null);
 }],
 ['重复确认不多发保存；保存中invalidate不取消，旧会话结果不覆盖新会话',async()=>{
   const t=setup();await t.start();await t.preview();const first=t.find('确认替换').fire('click');await t.find('确认替换').fire('click');t.api.invalidate();t.setValid(false);
   assert.equal(t.requests.length,3);assert.equal(t.requests[2].signal,undefined);assert.ok(t.dialog());assert.equal(t.open(),false);
   t.requests[2].respond({itinerary:replacement});await first;assert.equal(t.applied.length,0);assert.equal(t.dialog(),null);assert.deepEqual(t.busy,[true,false]);
 }],
 ['关闭或新开使查询和预览作废，晚到响应不能复活旧弹层',async()=>{
   const t=setup();t.open();const oldQuery=t.requests[0];t.api.invalidate();assert.equal(oldQuery.signal.aborted,true);oldQuery.respond(candidates());await settle();assert.equal(t.dialog(),null);
   await t.start();const preview=t.card(0).querySelector('button').fire('click');const oldPreview=t.requests.at(-1);t.api.invalidate();assert.equal(oldPreview.signal.aborted,true);
   await t.start();oldPreview.respond(previewData());await preview;assert.equal(t.section('alt-proposal').hidden,true);assert.equal(t.applied.length,0);
 }],
 ['行程对象已变时的迟到候选不再允许选择',async()=>{
   const t=setup();t.open();t.setValid(false);t.requests[0].respond(candidates());await settle();assert.match(t.section('alt-error').textContent,/行程已变化/);assert.equal(t.names().length,0);assert.equal(t.find('找找附近').disabled,true);
 }],
 ['查询错误可以显式重试；空结果不伪造餐厅，409要求重新打开',async()=>{
   const t=setup();t.open();t.requests[0].respond({detail:'高德暂时不可用'},503);await settle();assert.match(t.section('alt-error').textContent,/高德暂时不可用/);
   const retry=t.find('再找一次').fire('click');const empty=candidates();empty.places=[];t.requests[1].respond(empty);await retry;assert.match(t.section('alt-status').textContent,/没找到附近候选/);
   const again=t.section('alt-search').fire('submit');t.requests[2].respond({detail:'changed'},409);await again;assert.match(t.section('alt-error').textContent,/行程已变化/);assert.equal(t.find('找找附近').disabled,true);
 }],
 ['预览失败不改行程，可以重新选择；apply冲突禁确认但仍可关闭',async()=>{
   const t=setup();await t.start();const first=t.card(0).querySelector('button').fire('click');t.requests[1].respond({detail:'路线暂时没算出'},502);await first;
   assert.match(t.section('alt-error').textContent,/路线暂时没算出/);assert.equal(t.card(0).querySelector('button').disabled,false);assert.equal(t.applied.length,0);
   await t.preview();const applying=t.find('确认替换').fire('click');t.requests.at(-1).respond({detail:'revision changed'},409);await applying;
   assert.equal(t.find('确认替换').disabled,true);assert.equal(t.find('关闭').disabled,false);assert.equal(t.applied.length,0);assert.deepEqual(t.busy,[true,false]);
 }],
 ['网络中断或502保存结果未知，禁止再选选，核对成功才更新主视图',async()=>{
   const t=setup();await t.start();await t.preview();const applying=t.find('确认替换').fire('click');t.requests[2].fail();await applying;
   assert.match(t.section('alt-error').textContent,/结果尚未确认/);assert.equal(t.find('再选选').disabled,true);assert.equal(t.find('核对刚才的替换').hidden,false);assert.equal(t.applied.length,0);
   const checking=t.find('核对刚才的替换').fire('click');assert.equal(t.requests[3].url,'/api/stops/replace-reconcile');assert.deepEqual(t.requests[3].body,{user_id:'private-user',session_id:'private-session'});
   t.requests[3].respond({itinerary:replacement});await checking;assert.equal(t.applied.length,1);assert.deepEqual(t.busy,[true,false,true,false]);assert.equal(t.dialog(),null);
 }],
 ['503后允许重试同提案，接口没有任何前端整份行程或虚构价格',async()=>{
   const t=setup();await t.start();await t.preview();const first=t.find('确认替换').fire('click');t.requests[2].respond({detail:'请核对后重试'},503);await first;
   const second=t.find('确认替换').fire('click');assert.deepEqual(t.requests[3].body,t.requests[2].body);t.requests[3].respond({itinerary:replacement});await second;assert.equal(t.applied.length,1);
   for(const request of t.requests){assert.equal('itinerary' in request.body,false);assert.equal('price' in request.body,false);}
 }],
 ['刷新后没有提案token，pending机器码仍提供核对入口，成功才改主视图并解锁',async()=>{
   const t=setup();t.open();t.requests[0].respond({detail:'此前确认的替换尚待核对'},409,{'X-Trip-Conflict':'replacement_pending'});await settle();
   const recovery=t.find('核对刚才的替换');assert.equal(recovery.hidden,false);assert.equal(t.find('确认替换'),undefined);assert.equal(t.applied.length,0);assert.equal(t.find('找找附近').disabled,true);
   const checking=recovery.fire('click');assert.deepEqual(t.busy,[true]);assert.equal(t.find('关闭').disabled,true);
   assert.equal(t.requests[1].url,'/api/stops/replace-reconcile');assert.deepEqual(t.requests[1].body,{user_id:'private-user',session_id:'private-session'});assert.equal(t.requests[1].signal,undefined);
   t.requests[1].respond({itinerary:replacement});await checking;assert.equal(t.applied.length,1);assert.deepEqual(t.busy,[true,false]);assert.equal(t.dialog(),null);
 }],
 ['pending核对失败可再试，无pending时接收当前行程；不会用中文猜测恢复状态',async()=>{
   const t=setup();t.open();t.requests[0].respond({detail:'任意中文'},409,{'X-Trip-Conflict':'replacement_pending'});await settle();
   const first=t.find('核对刚才的替换').fire('click');t.requests[1].respond({detail:'暂时连不上'},502);await first;assert.equal(t.applied.length,0);assert.equal(t.find('核对刚才的替换').disabled,false);
   const second=t.find('核对刚才的替换').fire('click');t.requests[2].respond({itinerary:initial});await second;assert.equal(t.applied[0],initial);assert.deepEqual(t.busy,[true,false,true,false]);
   const noCode=setup();noCode.open();noCode.requests[0].respond({detail:'此前确认的替换尚待核对'},409);await settle();assert.equal(noCode.find('核对刚才的替换').hidden,true);assert.match(noCode.section('alt-error').textContent,/行程已变化/);
 }],
 ['无提案核对中切换会话不取消请求，迟到结果不覆盖新会话',async()=>{
   const t=setup();t.open();t.requests[0].respond({detail:'pending'},409,{'X-Trip-Conflict':'replacement_pending'});await settle();
   const checking=t.find('核对刚才的替换').fire('click');t.api.invalidate();t.setValid(false);assert.ok(t.dialog());assert.equal(t.requests[1].signal,undefined);
   t.requests[1].respond({itinerary:replacement});await checking;assert.equal(t.applied.length,0);assert.equal(t.dialog(),null);assert.deepEqual(t.busy,[true,false]);
 }],
 ['预览返回pending可核对，评分距离完全相同时按id稳定排序',async()=>{
   const t=setup(),data=candidates();data.places=[{id:'c',name:'第三个',rating:4.5,distance_m:100},{id:'a',name:'第一个',rating:4.5,distance_m:100},{id:'b',name:'第二个',rating:4.5,distance_m:100}];
   await t.start(data);assert.deepEqual(t.names(),['第一个','第二个','第三个']);t.field('候选排序').value='distance';await t.field('候选排序').fire('change');assert.deepEqual(t.names(),['第一个','第二个','第三个']);
   const preview=t.card(0).querySelector('button').fire('click');t.requests[1].respond({detail:'待核对'},409,{'X-Trip-Conflict':'replacement_pending'});await preview;
   assert.equal(t.find('核对刚才的替换').hidden,false);assert.equal(t.applied.length,0);
 }],
 ['关键词上限与后端30一致，超长输入不发出查询',async()=>{
   const t=setup();await t.start();assert.equal(t.field('餐厅关键词').maxLength,30);t.field('餐厅关键词').value='字'.repeat(31);await t.section('alt-search').fire('submit');assert.equal(t.requests.length,1);assert.match(t.section('alt-error').textContent,/最多写 30/);
 }],
 ['同一行程编号被别处换了本站，候选返回id或名称不符就失效',async()=>{
   for(const changed of [{id:'other',name:'原餐厅'},{id:'old',name:'别处已换过的餐厅'}]){
     const t=setup(),data=candidates();data.stop=changed;await t.start(data);
     assert.match(t.section('alt-error').textContent,/行程已变化/);assert.equal(t.names().length,0);assert.equal(t.find('找找附近').disabled,true);assert.equal(t.requests[0].body.stop_id,'old');
   }
 }],
 ['显式餐饮上下文保留口味和人均，不把类别参数交给后台选择',async()=>{
   const t=setup();t.options.kind='dining';await t.start();assert.match(t.dialog().textContent,/这一餐，换个心动的选择/);assert.match(t.dialog().textContent,/不吃辣、花生过敏/);assert.ok(t.field('人均最多'));assert.match(t.card(0).textContent,/人均 ¥200/);
   assert.equal('kind' in t.requests[0].body,false);assert.equal('category_kind' in t.requests[0].body,false);
 }],
 ['景点用景点文案和处计数，不显示餐饮口味、人均筛选或把cost当门票',async()=>{
   const {t,data}=scenicSetup();await t.start(data);
   assert.match(t.dialog().textContent,/附近景点/);assert.match(t.dialog().textContent,/想去什么样的地方/);assert.match(t.section('alt-status').textContent,/2 处/);assert.equal(t.field('人均最多'),undefined);
   assert.doesNotMatch(t.dialog().textContent,/这一餐|菜系|餐厅|口味|人均|花生过敏|不吃辣|¥120/);assert.match(t.section('alt-preferences').textContent,/兴趣：博物馆/);
   assert.match(t.card(0).textContent,/距原景点约 100 米（直线）/);assert.match(t.card(0).textContent,/开放参考/);assert.equal(t.card(0).querySelector('button').textContent,'选这一处，看看变化');
   assert.equal(t.section('alt-list').querySelectorAll('img').length,1);assert.equal('category_kind' in t.requests[0].body,false);
   t.field('候选排序').value='distance';await t.field('候选排序').fire('change');assert.equal(t.requests.length,1);
 }],
 ['景点预览只替换这一站，确认前不保存，确认后按原协议同步',async()=>{
   const {t,data,result}=scenicSetup();await t.start(data);await t.preview(result);
   assert.match(t.section('alt-proposal').textContent,/只替换这一站/);assert.match(t.section('alt-proposal').textContent,/可能赶不上闭馆时间/);assert.doesNotMatch(t.dialog().textContent,/这一餐|餐厅|菜系/);assert.equal(t.requests.length,2);assert.equal(t.applied.length,0);
   const action=t.find('确认替换').fire('click');assert.equal(t.requests[2].url,'/api/stops/replace-apply');assert.deepEqual(t.requests[2].body,{user_id:'private-user',session_id:'private-session',proposal_token:'proposal-one'});
   t.requests[2].respond({itinerary:result.itinerary});await action;assert.equal(t.applied[0],result.itinerary);assert.deepEqual(t.busy,[true,false]);
 }],
 ['查询顶层类别与服务端描述不一致或缺失时，不展示候选或允许替换',async()=>{
   for(const expected of ['dining','sightseeing'])for(const wrong of [expected==='dining'?'sightseeing':'dining',undefined]){
     const {t,data}=expected==='sightseeing'?scenicSetup():{t:setup(),data:candidates()};t.options.kind=expected;
     if(wrong===undefined)delete data.category_kind;else data.category_kind=wrong;
     await t.start(data);assert.match(t.section('alt-error').textContent,/类型.*不一致/);assert.equal(t.names().length,0);assert.equal(t.find('确认替换'),undefined);assert.equal(t.applied.length,0);assert.equal(t.requests.length,1);
   }
 }],
 ['景点或餐饮预览返回错误类别不显示预览也不能保存',async()=>{
   for(const expected of ['dining','sightseeing']){
     const {t,data,result}=expected==='sightseeing'?scenicSetup():{t:setup(),data:candidates(),result:previewData()};t.options.kind=expected;await t.start(data);
     result.category_kind=expected==='dining'?'sightseeing':'dining';await t.preview(result);
     assert.match(t.section('alt-error').textContent,/预览类型.*不一致/);assert.equal(t.section('alt-proposal').hidden,true);assert.equal(t.find('确认替换'),undefined);assert.equal(t.applied.length,0);assert.equal(t.requests.length,2);
   }
 }],
 ['景点核对等待项保留恢复能力，不出现餐饮专用提示',async()=>{
   const {t,result}=scenicSetup();t.open();t.requests[0].respond({detail:'上一次替换需要核对'},409,{'X-Trip-Conflict':'replacement_pending'});await settle();
   assert.match(t.section('alt-status').textContent,/继续选地点/);assert.doesNotMatch(t.dialog().textContent,/餐厅|这一餐|人均/);
   const check=t.find('核对刚才的替换').fire('click');t.requests[1].respond({itinerary:result.itinerary});await check;assert.equal(t.applied[0],result.itinerary);assert.deepEqual(t.busy,[true,false]);
 }],
 ['打开先用通用文案，桌游类别由后台确定，不回退为餐厅或景点',async()=>{
   const {t,data}=boardSetup();t.options.kind='dining';t.open();
   assert.match(t.section('alt-status').textContent,/正在找附近地点/);assert.equal(t.field('人均最多'),undefined);assert.doesNotMatch(t.dialog().textContent,/餐厅|这一餐|景点|菜系|人均/);
   t.requests[0].respond(data);await settle();assert.match(t.dialog().textContent,/附近桌游/);assert.ok(t.field('桌游关键词'));assert.equal(t.field('人均最多'),undefined);
   assert.match(t.section('alt-status').textContent,/1 处/);assert.doesNotMatch(t.dialog().textContent,/餐厅|这一餐|景点|人均|¥99|花生/);
   assert.equal('category' in t.requests[0].body,false);assert.equal('kind' in t.requests[0].body,false);assert.equal(t.requests[0].body.keyword,'');
 }],
 ['通用桌游和书店都能预览确认，种类和价格决定不由前端枚举',async()=>{
   for(const [label,id] of [['桌游','activity_board_games'],['书店','amap_060100']]){
     const {t,data,result}=boardSetup(label,id);await t.start(data);await t.preview(result);assert.match(t.section('alt-proposal').textContent,/只替换这一站/);assert.doesNotMatch(t.dialog().textContent,/这一餐|餐厅|景点/);
     const action=t.find('确认替换').fire('click');t.requests[2].respond({itinerary:result.itinerary});await action;assert.equal(t.applied[0],result.itinerary);assert.deepEqual(t.busy,[true,false]);
   }
 }],
 ['同一弹层后续查询类别漂移会失效，不能通过关键词跨类',async()=>{
   const {t,data}=boardSetup();await t.start(data);t.field('桌游关键词').value='咖啡';const action=t.section('alt-search').fire('submit');
   const drift={...data,category_kind:'dining',category:{...diningCategory}};t.requests[1].respond(drift);await action;
   assert.match(t.section('alt-error').textContent,/类型.*不一致/);assert.equal(t.names().length,0);assert.equal(t.requests.length,2);assert.equal(t.find('确认替换'),undefined);
 }],
 ['通用预览必须绑定首份类别，不能把桌游候选改成同大类的另一活动',async()=>{
   const {t,data,result}=boardSetup();await t.start(data);result.category_kind='activity_escape';result.category={...result.category,id:'activity_escape',label:'密室'};await t.preview(result);
   assert.match(t.section('alt-error').textContent,/预览类型.*不一致/);assert.equal(t.section('alt-proposal').hidden,true);assert.equal(t.applied.length,0);assert.equal(t.find('确认替换'),undefined);
 }],
 ['缺少或无效类别描述不会默认为餐饮，非餐饮价格筛选标志也拒绝',async()=>{
   for(const category of [undefined,{}, {...diningCategory,id:''},{...diningCategory,label:''},{...diningCategory,kind:'guess'}, {id:'activity_board_games',label:'桌游',kind:'other',price_filter:true}]){
     const t=setup(),data=candidates();data.category=category;data.category_kind=category?.id||'dining';await t.start(data);
     assert.match(t.section('alt-error').textContent,/类型无法确认/);assert.equal(t.field('人均最多'),undefined);assert.equal(t.names().length,0);assert.equal(t.applied.length,0);
   }
 }],
];
for(const [name,test] of cases){await test();console.log('通过：'+name);}
console.log(`同类候选与替换离线检查通过：${cases.length} 组。`);
