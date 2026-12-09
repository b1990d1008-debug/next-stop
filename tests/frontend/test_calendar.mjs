// 离线核对点击与设备分流，不模拟或宣称 iPhone 系统已经导入。
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const source = fs.readFileSync(new URL('../../frontend/static/calendar.js', import.meta.url), 'utf8');
const iphone = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Version/18.0 Mobile Safari/604.1';
const desktop = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Version/18.0 Safari/605.1.15';
const itinerary = {id:'it-one', date:'2026-11-15', stops:[{name:'地点一'}, {name:'地点二'}, {name:'地点三'}]};

function setup({ua=iphone, platform='iPhone', touches=5, failNavigation=false, noHint=false}={}) {
  class Element {
    constructor(tag) { this.tagName=tag;this.children=[];this.className='';this.hidden=true;this.attrs={};this.events={};this._text=''; }
    set textContent(value) { this._text=String(value);this.children=[]; }
    get textContent() { return this._text+this.children.map(child=>child.textContent).join(''); }
    set innerHTML(value) { throw new Error('禁止拼入 HTML：'+value); }
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) { this.children=[];this._text='';this.append(...children); }
    setAttribute(key,value) { this.attrs[key]=value; }
    addEventListener(type,handler) { (this.events[type]||=[]).push(handler); }
    fire(type) { for(const handler of this.events[type]||[]) handler({preventDefault(){}}); }
    querySelector(selector) {
      for(const child of this.children) {
        if(selector.startsWith('.')?child.className.split(' ').includes(selector.slice(1)):child.tagName===selector) return child;
        const found=child.querySelector(selector);if(found)return found;
      }
      return null;
    }
  }
  const navigations=[],errors=[],document={createElement:tag=>new Element(tag)};
  let current=true,insideClick=false,fail=failNavigation,networkCalls=0,timerCalls=0;
  const host=new Element('div');
  const context=vm.createContext({document,encodeURIComponent,navigator:{userAgent:ua,platform,maxTouchPoints:touches},
    location:{assign(url){navigations.push({url,insideClick});if(fail)throw new Error('模拟导航受限');}},
    fetch(){networkCalls++;throw new Error('不得先发网络请求');},
    setTimeout(){timerCalls++;throw new Error('不得定时重试或隐藏提示');}});
  context.window=context;
  new vm.Script(source,{filename:'calendar.js'}).runInContext(context);
  const options={userId:'private-user',sessionId:'private-session',itinerary,busy:false,recordingTrip:false,readonly:false,
    isCurrent:()=>current,hintElement:noHint?null:host,onError:error=>errors.push(error)};
  return {host,options,navigations,errors,api:context.TGCalendar,
    start(){insideClick=true;try{return context.TGCalendar.start(options);}finally{insideClick=false;}},
    download(){insideClick=true;try{host.querySelector('button').fire('click');}finally{insideClick=false;}},
    setCurrent(value){current=value;},setFail(value){fail=value;},
    networkCalls:()=>networkCalls,timerCalls:()=>timerCalls};
}

const cases=[
  ['iPhone 一次点击同步打开整份 inline 文件，不逐站请求或等待 fetch',()=>{
    const t=setup(),result=t.start();
    assert.equal(result.status,'opened');assert.equal(result.mode,'inline');assert.equal(typeof result.then,'undefined');
    assert.deepEqual(t.navigations,[{url:'/api/calendar/private-user/private-session.ics',insideClick:true}]);
    assert.equal(t.networkCalls(),0);assert.equal(t.timerCalls(),0);
    assert.equal(t.host.hidden,false);assert.match(t.host.textContent,/系统界面确认添加全部日程/);assert.match(t.host.textContent,/网页无法确认是否保存/);
    assert.equal(t.host.querySelector('.calendar-status').attrs.role,'status');
  }],
  ['iPad 桌面 UA 的 MacIntel 多触点仍 inline；普通 Mac 下载',()=>{
    const ipad=setup({ua:desktop,platform:'MacIntel',touches:5});assert.equal(ipad.start().mode,'inline');assert.doesNotMatch(ipad.navigations[0].url,/\?/);
    const mac=setup({ua:desktop,platform:'MacIntel',touches:0});assert.equal(mac.start().mode,'download');assert.match(mac.navigations[0].url,/\.ics\?dl=1$/);
    const oneTouch=setup({ua:desktop,platform:'MacIntel',touches:1});assert.equal(oneTouch.start().mode,'download');
  }],
  ['传统 iPad/iPod inline，安卓和 Windows 下载同一整天文件',()=>{
    for(const ua of ['Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X)','Mozilla/5.0 (iPod touch; CPU iPhone OS 15_0 like Mac OS X)']){
      const t=setup({ua,platform:'',touches:0});assert.equal(t.start().mode,'inline');assert.doesNotMatch(t.navigations[0].url,/dl=/);
    }
    for(const ua of ['Mozilla/5.0 (Linux; Android 14) Chrome/120','Mozilla/5.0 (Windows NT 10.0) Chrome/120']){
      const t=setup({ua,platform:'',touches:0});assert.equal(t.start().mode,'download');assert.match(t.navigations[0].url,/\?dl=1$/);
    }
  }],
  ['微信优先说明换 Safari，没有导航、虚构保存或定时重试',()=>{
    for(const config of [{ua:iphone+' MicroMessenger/8.0'},{ua:desktop+' MicroMessenger/8.0',platform:'MacIntel',touches:5}]){
      const t=setup(config),result=t.start();assert.equal(result.status,'wechat');assert.equal(t.navigations.length,0);
      assert.match(t.host.textContent,/Safari/);assert.match(t.host.textContent,/系统界面确认/);assert.equal(t.host.querySelector('button'),null);
      assert.equal(t.timerCalls(),0);assert.equal(t.networkCalls(),0);
    }
  }],
  ['处理中、保存中、只读、无行程/站点/身份、旧会话都不发起导出',()=>{
    for(const change of [o=>o.busy=true,o=>o.recordingTrip=true,o=>o.readonly=true,o=>o.itinerary=null,
      o=>o.itinerary={stops:[]},o=>o.itinerary={stops:{}},o=>o.userId='',o=>o.sessionId='  ']){
      const t=setup();change(t.options);assert.equal(t.start().status,'blocked');assert.equal(t.navigations.length,0);assert.equal(t.errors.length,0);
    }
    const t=setup();t.setCurrent(false);assert.equal(t.start().status,'blocked');assert.equal(t.navigations.length,0);assert.match(t.host.textContent,/行程已变化/);
  }],
  ['持续提示含版本差异和文件帮助，不保证系统菜单或手表自动同步',()=>{
    const t=setup();t.start();
    assert.equal(t.host.querySelector('summary').textContent,'没出现系统添加界面？');
    assert.match(t.host.textContent,/不同 iOS/);assert.match(t.host.textContent,/可能只下载/);assert.match(t.host.textContent,/部分版本可能没有/);
    assert.match(t.host.textContent,/重复导入可能出现重复日程/);assert.doesNotMatch(t.host.textContent,/已成功|已保存到|自动同步|一定会|webcal:|订阅日历/);
    assert.equal(t.timerCalls(),0);
  }],
  ['帮助仅主动点击才下载；下载仍同步且沿用同一整天文件',()=>{
    const t=setup();t.start();const button=t.host.querySelector('button');
    t.host.querySelector('summary').fire('click');assert.equal(t.navigations.length,1);
    t.download();assert.deepEqual(t.navigations[1],{url:'/api/calendar/private-user/private-session.ics?dl=1',insideClick:true});
    assert.equal(t.host.querySelector('button'),button);assert.match(t.host.textContent,/网页无法确认是否保存/);
    assert.equal(t.networkCalls(),0);assert.equal(t.timerCalls(),0);
  }],
  ['帮助下载再次核对当前行程、只读和处理状态，旧入口不能下载',()=>{
    for(const change of [t=>t.setCurrent(false),t=>t.options.readonly=true,t=>t.options.busy=true,t=>t.options.recordingTrip=true]){
      const t=setup();t.start();change(t);t.download();assert.equal(t.navigations.length,1);assert.equal(t.host.querySelector('button'),null);
    }
  }],
  ['初次导航异常给中文和 error 状态，并报告给主页面',()=>{
    const t=setup({failNavigation:true}),result=t.start();assert.equal(result.status,'error');assert.equal(t.errors.length,1);
    assert.match(t.errors[0].message,/导航受限/);assert.match(t.host.textContent,/没能打开日历文件/);assert.doesNotMatch(t.host.textContent,/已发起/);
  }],
  ['帮助下载异常也报告，不显示已成功；主按钮可以显式重试',()=>{
    const t=setup();t.start();t.setFail(true);t.download();assert.equal(t.errors.length,1);assert.match(t.host.textContent,/没能打开日历文件/);
    t.setFail(false);assert.equal(t.start().status,'opened');assert.equal(t.navigations.length,3);assert.equal(t.errors.length,1);
  }],
  ['网址只含编码身份和会话，不含地点私人文字、不运行 HTML',()=>{
    const t=setup();t.options.userId='a/b?secret';t.options.sessionId='s&other';t.options.itinerary={stops:[{name:'<img onerror=alert(1)>'}]};t.start();
    assert.equal(t.navigations[0].url,'/api/calendar/a%2Fb%3Fsecret/s%26other.ics');assert.doesNotMatch(t.host.textContent,/secret|s&other|<img|private-/);
  }],
  ['没有提示容器时仍同步导出；重复点击只保留一份帮助，不新增网络',()=>{
    const missing=setup({noHint:true});assert.equal(missing.start().status,'opened');assert.equal(missing.navigations.length,1);
    const t=setup();t.start();t.start();assert.equal(t.host.children.length,2);assert.equal(t.navigations.length,2);assert.equal(t.networkCalls(),0);
  }],
];

for(const [name,test] of cases){test();console.log('通过：'+name);}
console.log(`日历前端离线测试：${cases.length} 组通过（非 iPhone 实机验收）`);
