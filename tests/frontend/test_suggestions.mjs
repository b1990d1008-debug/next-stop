// 建议箱离线行为：模拟 DOM 和网络，不投递真实建议。
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const source=fs.readFileSync(new URL('../../frontend/static/suggestions.js',import.meta.url),'utf8');
const success=()=>({ok:true,status:200,json:async()=>({ok:true,message:'建议已收到，仅项目维护者可查看。'})});
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return {promise,resolve,reject};};
const flush=async()=>{for(let i=0;i<12;i++)await Promise.resolve();};

function setup({responses=[],noCrypto=false,uuid=true}={}){
  let document,idNumber=0,timerNumber=0;
  class Element{
    constructor(tag){this.tagName=tag;this.className='';this.children=[];this.parentElement=null;this.attrs={};this.events={};this._text='';this.value='';this.open=false;this.disabled=false;this.isConnected=false;this.showCount=0;}
    set textContent(value){this._text=String(value);this.children=[];}
    get textContent(){return this._text+this.children.map(child=>child.textContent).join('');}
    set innerHTML(value){throw new Error('禁止写 innerHTML');}
    append(...children){for(const child of children){child.parentElement=this;child.isConnected=this.isConnected;this.children.push(child);}}
    appendChild(child){this.append(child);return child;}
    remove(){if(this.parentElement)this.parentElement.children=this.parentElement.children.filter(child=>child!==this);this.isConnected=false;this.parentElement=null;}
    setAttribute(name,value){this.attrs[name]=String(value);}
    getAttribute(name){return this.attrs[name]??null;}
    addEventListener(type,handler){(this.events[type]||=[]).push(handler);}
    fire(type,extra={}){const event={target:this,prevented:false,preventDefault(){this.prevented=true;},...extra};const values=(this.events[type]||[]).map(handler=>handler(event));return {event,done:Promise.all(values)};}
    matches(selector){return selector.startsWith('.')?this.className.split(' ').includes(selector.slice(1)):selector.startsWith('[')?Object.hasOwn(this.attrs,selector.slice(1,-1)):this.tagName===selector;}
    closest(selector){for(let node=this;node;node=node.parentElement)if(node.matches(selector))return node;return null;}
    querySelector(selector){for(const child of this.children){if(child.matches(selector))return child;const found=child.querySelector(selector);if(found)return found;}return null;}
    querySelectorAll(selector){return this.children.flatMap(child=>[...(child.matches(selector)?[child]:[]),...child.querySelectorAll(selector)]);}
    showModal(){assert.equal(this.open,false);this.open=true;this.showCount++;}
    close(){this.open=false;this.fire('close');}
    focus(){document.activeElement=this;}
  }
  const requests=[],timers=new Map(),queue=[...responses],events={};
  const body=new Element('body');body.isConnected=true;
  document={body,activeElement:null,createElement:tag=>new Element(tag),addEventListener(type,handler){(events[type]||=[]).push(handler);}};
  const forbidden=()=>{throw new Error('不得记录草稿、导航或输出日志');};
  const crypto=noCrypto?undefined:{
    ...(uuid?{randomUUID(){return `00000000-0000-4000-8000-${String(++idNumber).padStart(12,'0')}`;}}:{}),
    getRandomValues(bytes){idNumber++;for(let i=0;i<bytes.length;i++)bytes[i]=(i+idNumber)%256;return bytes;}
  };
  const context=vm.createContext({document,crypto,AbortController,Uint8Array,
    fetch(url,options){assert.equal(url,'/api/suggestions');requests.push({url,options,body:JSON.parse(options.body)});const next=queue.shift();return Promise.resolve().then(()=>next?typeof next==='function'?next():next:success());},
    setTimeout(callback,ms){const id=++timerNumber;timers.set(id,{callback,ms});return id;},clearTimeout(id){timers.delete(id);},
    localStorage:{getItem:forbidden,setItem:forbidden,removeItem:forbidden},location:{assign:forbidden},console:{log:forbidden,warn:forbidden,error:forbidden}});
  context.window=context;new vm.Script(source,{filename:'suggestions.js'}).runInContext(context);
  const dialog=()=>body.querySelector('.suggestion-dialog');
  const get=selector=>dialog().querySelector(selector);
  return {api:context.TGSuggestions,document,requests,queue,timers,Element,dialog,get,
    open(){return context.TGSuggestions.open();},
    input(text){get('textarea').value=text;get('textarea').fire('input');},
    category(value){get('select').value=value;get('select').fire('change');},
    submit(){return get('form').fire('submit').done;},
    cancel(){return get('.suggestion-secondary').fire('click');},
    escape(){return dialog().fire('cancel');},
    status(){return get('.suggestion-status').textContent;},
    timeout(){for(const [id,timer] of [...timers]){timers.delete(id);assert.equal(timer.ms,15000);timer.callback();}},
    delegate(target){const event={target,prevented:false,preventDefault(){this.prevented=true;}};for(const handler of events.click||[])handler(event);return event;}
  };
}

const cases=[
  ['全局入口和代理按钮只创建一份弹窗，不读取身份或自动发送',async()=>{
    const t=setup(),trigger=new t.Element('button'),child=new t.Element('span');trigger.setAttribute('data-suggestions','');trigger.append(child);t.document.body.append(trigger);
    assert.equal(t.delegate(child).prevented,true);const first=t.dialog();assert.ok(first.open);assert.match(first.textContent,/仅项目维护者可查看/);assert.match(first.textContent,/无需填写姓名或联系方式/);
    assert.equal(t.open(),true);assert.equal(t.dialog(),first);assert.equal(t.document.body.querySelectorAll('dialog').length,1);assert.equal(t.requests.length,0);
    assert.deepEqual(t.get('select').children.map(option=>option.value),['功能建议','遇到问题','其它']);
    t.cancel();assert.equal(t.dialog(),null);assert.equal(t.document.activeElement,trigger);
    trigger.disabled=true;assert.equal(t.delegate(child).prevented,false);assert.equal(t.dialog(),null);
  }],
  ['明确收到 ok 才成功，POST 只有编号分类正文，不采用服务端消息拼 HTML',async()=>{
    const t=setup({responses:[{ok:true,status:200,json:async()=>({ok:true,message:'<img onerror=private>'})}]});t.open();t.category('遇到问题');t.input('  地图没有显示  ');await t.submit();
    assert.equal(t.requests.length,1);const r=t.requests[0];assert.deepEqual(Object.keys(r.body).sort(),['body','category','submission_id']);assert.equal(r.body.body,'地图没有显示');assert.equal(r.body.category,'遇到问题');assert.match(r.body.submission_id,/^[A-Za-z0-9_-]{16,80}$/);
    assert.equal(r.options.method,'POST');assert.equal(r.options.credentials,'omit');assert.equal(r.options.referrerPolicy,'no-referrer');assert.equal(r.options.cache,'no-store');
    assert.equal(t.status(),'建议已收到，仅项目维护者可查看。');assert.equal(t.get('textarea').value,'');assert.doesNotMatch(t.dialog().textContent,/private|<img/);assert.equal(t.timers.size,0);
  }],
  ['本地验证分类和 2–2000 字，空白和超长不发送，emoji 按字符计数',async()=>{
    const t=setup();t.open();for(const text of ['','  ','一','字'.repeat(2001)]){t.input(text);await t.submit();assert.equal(t.requests.length,0);assert.match(t.status(),/2 到 2000 字/);}
    t.input('有效建议');t.category('未知');await t.submit();assert.equal(t.requests.length,0);
    t.category('功能建议');t.input('🙂'.repeat(2000));assert.equal(t.get('.suggestion-counter').textContent,'2000 / 2000 字');await t.submit();assert.equal(t.requests.length,1);assert.equal([...t.requests[0].body.body].length,2000);
  }],
  ['发送中函数状态挡住双点和人为解除禁用，关闭与 Escape 不能开启第二个请求',async()=>{
    const pending=deferred(),t=setup({responses:[()=>pending.promise]});t.open();t.input('希望增加这个功能');const original=t.dialog(),first=t.submit();await flush();
    assert.equal(t.requests.length,1);assert.equal(t.get('textarea').disabled,true);t.get('.suggestion-primary').disabled=false;await t.submit();assert.equal(t.requests.length,1);
    t.cancel();assert.equal(t.dialog(),original);assert.equal(t.escape().event.prevented,true);assert.ok(original.open);t.open();assert.equal(t.dialog(),original);
    original.close();assert.ok(original.open);assert.equal(t.document.body.querySelectorAll('dialog').length,1);assert.equal(t.requests.length,1);
    pending.resolve(success());await first;assert.match(t.status(),/建议已收到/);assert.equal(t.get('textarea').disabled,false);t.cancel();assert.equal(t.dialog(),null);
  }],
  ['关闭和 Escape 保留本页草稿，重开恢复分类正文而不发网络',async()=>{
    const t=setup();t.open();t.category('其它');t.input('尚未完成的草稿');assert.equal(t.escape().event.prevented,true);assert.equal(t.dialog(),null);t.open();assert.equal(t.get('select').value,'其它');assert.equal(t.get('textarea').value,'尚未完成的草稿');assert.equal(t.requests.length,0);
  }],
  ['网络失败保留草稿与编号，关闭重开后同内容显式重试去重',async()=>{
    const t=setup({responses:[()=>{throw new Error('private network detail');}]});t.open();t.category('遇到问题');t.input('地图加载失败');await t.submit();assert.match(t.status(),/结果尚未确认/);assert.doesNotMatch(t.status(),/private/);const first=t.requests[0].body;
    t.cancel();t.open();assert.equal(t.get('textarea').value,'地图加载失败');assert.match(t.status(),/结果尚未确认/);assert.equal(t.requests.length,1);await t.submit();assert.deepEqual(t.requests[1].body,first);assert.match(t.status(),/建议已收到/);
  }],
  ['15 秒超时不自动重试，Abort 不能宣称没保存，重试沿用原编号',async()=>{
    const pending=deferred(),t=setup({responses:[()=>pending.promise]});t.open();t.input('超时后的建议');const sent=t.submit();await flush();t.timeout();await sent;
    assert.equal(t.requests[0].options.signal.aborted,true);assert.match(t.status(),/结果尚未确认/);assert.equal(t.requests.length,1);assert.equal(t.get('textarea').value,'超时后的建议');assert.equal(t.get('.suggestion-primary').disabled,false);
    await t.submit();assert.equal(t.requests.length,2);assert.equal(t.requests[0].body.submission_id,t.requests[1].body.submission_id);
    pending.resolve(success());await flush();assert.equal(t.status(),'建议已收到，仅项目维护者可查看。');
  }],
  ['旧请求迟到不能清掉关闭重开后的新草稿或改写新结果',async()=>{
    const old=deferred(),t=setup({responses:[()=>old.promise]});t.open();t.input('最初的建议');const sent=t.submit();await flush();t.timeout();await sent;t.cancel();t.open();t.input('后来修改的建议');
    const before=t.status();old.resolve(success());await flush();assert.equal(t.get('textarea').value,'后来修改的建议');assert.equal(t.status(),before);await t.submit();assert.notEqual(t.requests[0].body.submission_id,t.requests[1].body.submission_id);
  }],
  ['修改正文或分类会分配新编号；明确成功后下一条也使用新编号',async()=>{
    const t=setup({responses:[()=>{throw new Error('network');},()=>{throw new Error('network');}]});t.open();t.input('原本的内容');await t.submit();t.input('修改后的内容');assert.match(t.status(),/新建议/);await t.submit();t.category('其它');await t.submit();
    assert.equal(new Set(t.requests.map(r=>r.body.submission_id)).size,3);t.input('下一条新的建议');await t.submit();assert.equal(new Set(t.requests.map(r=>r.body.submission_id)).size,4);
  }],
  ['HTTP 错误只给本地中文，不回显后端内部信息，正文保持完整',async()=>{
    for(const status of [400,422,429,500,503]){let read=0;const t=setup({responses:[{ok:false,status,json:async()=>{read++;return {detail:'private path and token'};}}]});t.open();t.input('希望保留的内容');await t.submit();assert.equal(read,0);assert.equal(t.get('textarea').value,'希望保留的内容');assert.doesNotMatch(t.status(),/private|path|token|已收到/);assert.match(t.status(),/检查|频繁|尚未确认/);assert.equal(t.get('.suggestion-primary').disabled,false);}
  }],
  ['明确 409 编号冲突不丢内容，下次用户点击才换编号重新提交',async()=>{
    const t=setup({responses:[{ok:false,status:409}]});t.open();t.input('编号冲突时的内容');await t.submit();assert.match(t.status(),/编号发生冲突/);assert.equal(t.requests.length,1);await t.submit();assert.notEqual(t.requests[0].body.submission_id,t.requests[1].body.submission_id);assert.match(t.status(),/建议已收到/);
  }],
  ['坏 JSON、缺少 ok、字符串 true、ok=false 和数组不能当作成功',async()=>{
    for(const value of [null,{},[],true,{ok:'true'},{ok:false},'json-error']){const t=setup({responses:[{ok:true,status:200,json:async()=>{if(value==='json-error')throw new Error('private json');return value;}}]});t.open();t.input('响应需要确认');await t.submit();assert.match(t.status(),/结果尚未确认/);assert.equal(t.get('textarea').value,'响应需要确认');await t.submit();assert.equal(t.requests[0].body.submission_id,t.requests[1].body.submission_id);}
  }],
  ['XSS 正文仅进入 textarea.value 和 POST JSON，不进入 HTML、网址或日志',async()=>{
    const attack='<img src=x onerror=alert(1)> & 私密正文',t=setup({responses:[()=>{throw new Error('network');}]});t.open();t.input(attack);t.cancel();t.open();assert.equal(t.get('textarea').value,attack);assert.doesNotMatch(t.dialog().textContent,/<img|私密正文/);await t.submit();assert.equal(t.requests[0].body.body,attack);assert.equal(t.requests[0].url,'/api/suggestions');assert.doesNotMatch(t.status(),/<img|私密正文/);
  }],
  ['没有安全随机数时不发送；randomUUID 不可用时仍可用随机字节编号',async()=>{
    const no=setup({noCrypto:true});no.open();no.input('原内容不丢');await no.submit();assert.equal(no.requests.length,0);assert.match(no.status(),/无法建立提交编号/);assert.equal(no.get('textarea').value,'原内容不丢');
    const fallback=setup({uuid:false});fallback.open();fallback.input('随机字节生成编号');await fallback.submit();assert.match(fallback.requests[0].body.submission_id,/^[0-9a-f]{48}$/);
  }],
  ['发送过程中脚本改变字段，不会在旧请求成功时误清新草稿',async()=>{
    const pending=deferred(),t=setup({responses:[()=>pending.promise]});t.open();t.input('正在发送的原稿');const sent=t.submit();await flush();t.input('发送中新增的草稿');pending.resolve(success());await sent;assert.equal(t.get('textarea').value,'发送中新增的草稿');assert.match(t.status(),/刚修改的内容还未发送/);await t.submit();assert.notEqual(t.requests[0].body.submission_id,t.requests[1].body.submission_id);
  }],
  ['发送中改字段后旧请求失败，不误导新草稿仍会用旧编号',async()=>{
    const pending=deferred(),t=setup({responses:[()=>pending.promise]});t.open();t.input('旧内容提交中');const sent=t.submit();await flush();t.input('当前新内容');pending.reject(new Error('private'));await sent;assert.match(t.status(),/当前修改还未发送/);assert.equal(t.get('textarea').value,'当前新内容');await t.submit();assert.notEqual(t.requests[0].body.submission_id,t.requests[1].body.submission_id);
  }],
  ['已关闭弹窗的迟到输入事件不能覆盖新弹窗草稿或重试编号',async()=>{
    const t=setup({responses:[()=>{throw new Error('network');}]});t.open();t.input('旧弹窗草稿');const oldBody=t.get('textarea'),oldForm=t.get('form');t.cancel();t.open();t.input('新弹窗建议');await t.submit();const id=t.requests[0].body.submission_id;
    oldBody.value='迟到的旧内容';oldBody.fire('input');await oldForm.fire('submit').done;assert.equal(t.requests.length,1);assert.equal(t.get('textarea').value,'新弹窗建议');await t.submit();assert.equal(t.requests[1].body.submission_id,id);assert.equal(t.requests[1].body.body,'新弹窗建议');
  }],
];

for(const [name,test]of cases){await test();console.log('通过：'+name);}
console.log(`建议箱前端离线测试：${cases.length} 组通过（没有投递真实建议）`);
