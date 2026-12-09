// 单站编辑真实脚本的离线状态测试；接口、DOM 都是隔离替身。
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const source=fs.readFileSync(new URL('../../frontend/static/stop-edit.js',import.meta.url),'utf8');
const initial={id:'it-one',date:'2026-11-15',end_time:'18:00',stops:[{id:'a',name:'原景点',stay_min:60,start:'10:00',end:'11:00'},{id:'b',name:'满意餐厅',stay_min:90,start:'12:00',end:'13:30'}]};
const changed={...initial,end_time:'18:30',stops:[{...initial.stops[0],name:'新景点',stay_min:90,note:'新备注'},{...initial.stops[1],start:'12:30',end:'14:00'}]};
const data=()=>({edit_token:'edit-one',itinerary:initial,stop_index:0,stop:{id:'a',name:'原景点'}});
const proposal=()=>({type:'stop_edit_preview',edit_token:'edit-one',proposal_token:'proposal-one',stop_index:0,itinerary:changed,warnings:['活动可能迟到','本站费用未知']});
const settle=async()=>{for(let i=0;i<8;i++)await Promise.resolve();};
function setup(){
  const nodes=[],requests=[],busy=[],applied=[];let valid=true,focus=0;
  class Element{
    constructor(tag){this.tagName=tag;this.className='';this._text='';this.children=[];this.listeners={};this.attrs={};this.disabled=false;this.hidden=false;nodes.push(this);}
    set textContent(value){this._text=String(value);this.children=[];}get textContent(){return this._text+this.children.map(x=>x.textContent).join('');}
    set innerHTML(value){throw new Error('禁止HTML:'+value);}
    append(...children){children.forEach(child=>{child.parent=this;this.children.push(child);});}
    replaceChildren(...children){this.children.forEach(child=>child.parent=null);this.children=[];this._text='';this.append(...children);}
    setAttribute(k,v){this.attrs[k]=v;}addEventListener(k,fn){(this.listeners[k]||=[]).push(fn);}
    async fire(k){if(this.disabled&&k==='click')return;for(const fn of this.listeners[k]||[])await fn({preventDefault(){}});}
    showModal(){this.open=true;}close(){this.open=false;}
    remove(){if(this.parent)this.parent.children=this.parent.children.filter(x=>x!==this);this.parent=null;}
  }
  const document={body:new Element('body'),createElement:tag=>new Element(tag)};
  const host=new Element('div');document.body.append(host);
  const context=vm.createContext({document,AbortController,fetch:(url,opts)=>new Promise((resolve,reject)=>requests.push({url,body:JSON.parse(opts.body),signal:opts.signal,
    respond(body,status=200,headers={}){resolve({ok:status<400,status,headers:{get:k=>headers[k]||null},json:async()=>body});},fail(){reject(new TypeError('模拟断网'));}}))});context.window=context;
  new vm.Script(source,{filename:'stop-edit.js'}).runInContext(context);
  const options={userId:'private-user',sessionId:'private-session',itinerary:initial,index:0,host,isCurrent:()=>valid,onBusy:value=>busy.push(value),
    onFocus:()=>focus++,onApplied:(it,meta)=>{applied.push({it,meta});valid=false;}};
  const connected=node=>node===document.body||node.parent&&connected(node.parent);
  const t={api:context.TGStopEdit,host,nodes,requests,busy,applied,options,setValid:v=>valid=v,
    find:text=>nodes.findLast(n=>connected(n)&&n.textContent===text),dialog:()=>nodes.findLast(n=>connected(n)&&n.tagName==='dialog'),
    focus:()=>focus,async begin(body=data()){const promise=context.TGStopEdit.begin(options);requests.at(-1).respond(body);return await promise;},
    preview(){const request=context.TGStopEdit.request();assert.equal(context.TGStopEdit.startRun(request),true);assert.equal(context.TGStopEdit.preview(proposal()),true);context.TGStopEdit.endRun(request);}};
  return t;
}
const cases=[
 ['进入编辑只读服务器快照，不发送模型或保存；原资料不可信替换基线',async()=>{
   const t=setup();assert.equal(await t.begin(),true);assert.deepEqual(t.requests[0].body,{user_id:'private-user',session_id:'private-session',itinerary_id:'it-one',stop_index:0,stop_id:'a',stop_name:'原景点'});
   assert.match(t.host.textContent,/只编辑第 1 站/);assert.equal(t.api.request().edit_token,'edit-one');assert.equal(t.focus(),1);assert.deepEqual(t.busy,[true,false]);assert.equal(t.applied.length,0);
 }],
 ['同编号但服务器其它站变化也拒绝进入，不能用旧页面提案',async()=>{
   const t=setup();const d=data();d.itinerary={...initial,stops:[initial.stops[0],{...initial.stops[1],name:'别处改过'}]};
   assert.equal(await t.begin(d),false);assert.equal(t.api.request(),null);assert.match(t.host.textContent,/当前还不能编辑|行程已经变化/);assert.equal(t.requests.length,1);
 }],
 ['字段键顺序不同仍视为同一快照，私有编号不显示',async()=>{
   const t=setup(),d=data();d.itinerary={stops:initial.stops,end_time:initial.end_time,date:initial.date,id:initial.id};assert.equal(await t.begin(d),true);
   assert.doesNotMatch(t.host.textContent,/private-user|private-session|edit-one|it-one/);
 }],
 ['预览展示全日变化与冲突，不确认不写；继续聊保留目标',async()=>{
   const t=setup();await t.begin();t.preview();assert.equal(t.requests.length,1);assert.equal(t.applied.length,0);
   assert.match(t.dialog().textContent,/原景点/);assert.match(t.dialog().textContent,/新景点/);assert.match(t.dialog().textContent,/18:00 → 18:30/);assert.match(t.dialog().textContent,/活动可能迟到/);
   await t.find('继续聊，暂不修改').fire('click');assert.equal(t.dialog(),undefined);assert.equal(t.api.active(),true);assert.equal(t.api.request().edit_token,'edit-one');
 }],
 ['发送期间不能退出或确认，结束后才可以确认',async()=>{
   const t=setup();await t.begin();const sent=t.api.request();assert.equal(t.api.startRun(sent),true);t.api.preview(proposal());
   assert.equal(t.api.cancel(),false);assert.equal(t.find('确认只修改这一站').disabled,true);await t.find('确认只修改这一站').fire('click');assert.equal(t.requests.length,1);
   t.api.endRun(sent);assert.equal(t.find('确认只修改这一站').disabled,false);
 }],
 ['确认只传提案token；保存中不能关闭，返回后才改主图并解锁',async()=>{
   const t=setup();await t.begin();t.preview();const save=t.find('确认只修改这一站').fire('click');assert.equal(t.api.cancel(),false);assert.equal(t.requests.length,2);
   assert.deepEqual(t.requests[1].body,{user_id:'private-user',session_id:'private-session',proposal_token:'proposal-one'});assert.equal(t.requests[1].signal,undefined);assert.equal(t.applied.length,0);
   t.requests[1].respond({itinerary:changed});await save;assert.equal(t.applied[0].it,changed);assert.equal(t.applied[0].meta.reconciled,false);assert.equal(t.api.active(),false);assert.equal(t.dialog(),undefined);assert.deepEqual(t.busy,[true,false,true,false]);
 }],
 ['断网保存结果未知，禁止继续确认/退出/发送，核对成功才解除',async()=>{
   const t=setup();await t.begin();t.preview();const save=t.find('确认只修改这一站').fire('click');t.requests[1].fail();await save;
   assert.equal(t.find('确认只修改这一站').disabled,true);assert.equal(t.find('退出编辑').disabled,true);assert.equal(t.api.cancel(),false);assert.equal(t.api.request(),null);assert.equal(t.applied.length,0);
   await t.find('确认只修改这一站').fire('click');assert.equal(t.requests.length,2);
   const check=t.find('核对刚才的修改').fire('click');assert.equal(t.requests[2].url,'/api/stops/replace-reconcile');t.requests[2].respond({itinerary:initial});await check;
   assert.equal(t.applied[0].it,initial);assert.equal(t.applied[0].meta.reconciled,true);assert.equal(t.api.active(),false);
 }],
 ['刷新重开遇待核对机器码，无编辑token也能恢复且不称已替换',async()=>{
   const t=setup();const opening=t.api.begin(t.options);t.requests[0].respond({detail:'之前修改待核对'},409,{'X-Trip-Conflict':'replacement_pending'});await opening;
   assert.equal(t.api.request(),null);assert.equal(t.find('核对刚才的修改').hidden,false);assert.equal(t.api.cancel(),false);
   const check=t.find('核对刚才的修改').fire('click');t.requests[1].respond({itinerary:initial});await check;assert.equal(t.applied[0].meta.reconciled,true);
 }],
 ['普通409过期不是保存成功，不会靠中文猜测有待核对',async()=>{
   const t=setup();await t.begin();t.preview();const save=t.find('确认只修改这一站').fire('click');t.requests[1].respond({detail:'行程已变化'},409);await save;
   assert.equal(t.find('确认只修改这一站').disabled,true);assert.equal(t.find('核对刚才的修改').hidden,true);assert.equal(t.api.cancel(),true);assert.equal(t.applied.length,0);
 }],
 ['关闭或新会话让迟到上下文/预览失效，不重新打开旧弹层',async()=>{
   const t=setup();const opening=t.api.begin(t.options);const old=t.requests[0];assert.equal(t.api.cancel(),true);assert.equal(old.signal.aborted,true);
   old.respond(data());await opening;assert.equal(t.api.active(),false);assert.equal(t.host.hidden,true);
   await t.begin();t.setValid(false);assert.equal(t.api.preview(proposal()),false);assert.equal(t.api.request(),null);assert.equal(t.dialog(),undefined);
 }],
 ['新一轮对话废弃上一份提案，错token或错站序预览被忽略',async()=>{
   const t=setup();await t.begin();t.preview();assert.ok(t.dialog());const req=t.api.request();assert.equal(t.api.startRun(req),true);assert.equal(t.dialog(),undefined);
   assert.equal(t.api.preview({...proposal(),edit_token:'old-token'}),false);assert.equal(t.api.preview({...proposal(),stop_index:1}),false);t.api.endRun(req);assert.equal(t.applied.length,0);
 }],
 ['保存晚到新会话不覆盖主图，但最终解锁；显示字段不解释HTML',async()=>{
   const t=setup();await t.begin();t.preview();const save=t.find('确认只修改这一站').fire('click');t.setValid(false);t.requests[1].respond({itinerary:changed});await save;
   assert.equal(t.applied.length,0);assert.equal(t.busy.at(-1),false);assert.equal(t.api.active(),false);
   const safe=setup();await safe.begin();safe.api.preview({...proposal(),warnings:['<script>不能执行</script>']});assert.match(safe.dialog().textContent,/<script>/);assert.equal(safe.nodes.filter(n=>n.tagName==='script').length,0);
 }],
];
for(const [name,test] of cases){await test();console.log('通过：'+name);}
console.log(`单站编辑前端离线测试：${cases.length} 组通过`);
