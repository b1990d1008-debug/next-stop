/* 攻略保存对话框的离线状态测试：加载真实攻略/明信片脚本，接口和 DOM 全部模拟。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {fileURLToPath} from 'node:url';
const root = fileURLToPath(new URL('../../', import.meta.url));
const sources = ['guides.js', 'postcard.js'].map(name => [name, fs.readFileSync(root + 'frontend/static/' + name, 'utf8')]);
const deferred = () => { let resolve, reject; const promise = new Promise((yes, no) => { resolve = yes; reject = no; }); return {promise, resolve, reject}; };
const flush = async () => { for (let i = 0; i < 8; i++) await new Promise(setImmediate); };
class Element {
  constructor(tag = 'div') { this.tag = tag; this.id = ''; this.children = []; this.listeners = {}; this.dataset = {}; this.attributes = {}; this._html = ''; this._text = ''; this.open = false; this.value = ''; this.classList = {add(){}, remove(){}, toggle(){}}; }
  set innerHTML(html) {
    this._html = String(html); this.children = [];
    const stack = [this];
    for (const match of this._html.matchAll(/<(\/?)([\w-]+)([^>]*)>/g)) {
      if (match[1]) { if (stack.length > 1) stack.pop(); continue; }
      const el = new Element(match[2]);
      for (const attr of match[3].matchAll(/([\w-]+)(?:="([^"]*)")?/g)) {
        el.setAttribute(attr[1], attr[2] || '');
        if (['id','type','name','value'].includes(attr[1])) el[attr[1]] = attr[2] || '';
      }
      stack.at(-1).append(el);
      if (!['input','img','br','hr'].includes(el.tag)) stack.push(el);
    }
  }
  get innerHTML() { return this._html; }
  set textContent(text) { this._text = String(text); this.children = []; this._html = ''; }
  get textContent() { return this._text + this.children.map(n => typeof n === 'string' ? n : n.textContent).join(''); }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this._html = ''; this._text = ''; this.children = [...nodes]; }
  find(id) { if (this.id === id) return this; for (const child of this.children) { if (typeof child === 'string') continue; const found = child.find(id); if (found) return found; } return null; }
  querySelector(selector) { if (selector.startsWith('#')) return this.find(selector.slice(1)); return this.querySelectorAll(selector)[0] || null; }
  querySelectorAll(selector) {
    const matches = el => selector === 'button[type="submit"]' ? el.tag === 'button' && el.type === 'submit'
      : selector === '[data-guide-tag][aria-pressed="true"]' ? el.attributes['data-guide-tag'] != null && el.attributes['aria-pressed'] === 'true' : false;
    return this.children.flatMap(child => typeof child === 'string' ? [] : [...(matches(child) ? [child] : []), ...child.querySelectorAll(selector)]);
  }
  setAttribute(key, value) { this.attributes[key] = value; }
  getAttribute(key) { return this.attributes[key]; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  fire(type, event) { return Promise.all((this.listeners[type] || []).map(fn => fn(event))); }
  showModal() { this.open = true; }
  close() { this.open = false; }
  focus() {}
  select() {}
  reportValidity() { return true; }
}
const storage = () => { const data = new Map(); return {getItem: k => data.get(k) ?? null, setItem: (k, v) => data.set(k, String(v)), removeItem: k => data.delete(k)}; };
function setup() {
  const staticIds = ['guide-dialog','guide-dialog-content','city','show-inspire','back-to-mine','guide-sort','guide-bar','guide-play','envelope','envelope-card','received','guide-notice','inspire','editor-section','creator-section','editor-guides','creator-guides','user-guides','saved-section','saved-guides'];
  const nodes = new Map(staticIds.map(id => { const node = new Element(); node.id = id; return [id, node]; }));
  const content = nodes.get('guide-dialog-content'), dialog = nodes.get('guide-dialog');
  const close = new Element('button');
  dialog.querySelector = selector => selector === '.dialog-close' ? close : content.querySelector(selector);
  dialog.querySelectorAll = selector => content.querySelectorAll(selector);
  const get = selector => nodes.get(selector.slice(1)) || content.find(selector.slice(1));
  const document = new Element(); document.querySelector = get; document.querySelectorAll = () => []; document.createElement = tag => new Element(tag);
  const pending = [], requests = [], controls = {tags:null}; const context = vm.createContext({console, document, $: get,
    localStorage: storage(), sessionStorage: storage(),
    navigator: {}, location: {pathname:'/'}, history:{replaceState(){}}, addEventListener(){},
    sessionReady: new Promise(() => {}), busy:false, viewingGuide:null, shown:null,
    itinerary:{title:'我的行程',date:'2026-11-14',stops:[{kind:'place',id:'Btest',name:'测试站'}]},
    userId:'offline-user',sessionId:'offline-session',APP_NAME:'旅行管家',
    esc: value => String(value ?? '').replace(/[&<>"']/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),
    FormData: class { constructor(form){ this.values=form.values; } get(k){return this.values[k] ?? '';} has(k){return Object.hasOwn(this.values,k);} },
    isMobile:()=>false,setTab(){},renderItinerary(){},confirm:()=>true,matchMedia:()=>({matches:true}),
    api: (path, options) => { requests.push({path,options});if(options?.method==='POST'){const task=deferred();pending.push({path,...task});return task.promise;} if(path==='/api/guides?limit=1' && controls.tags)return controls.tags.promise;return Promise.resolve({tags:['咖啡'],guides:[]}); },
  }); context.window=context;
  sources.forEach(([name,source])=>new vm.Script(source,{filename:name}).runInContext(context));
  const click = async(selector,dataset={})=> { await document.fire('click',{target:{closest:q=>q===selector?{dataset}:null}});await flush(); };
  const submitGuide = async() => { const form=get('#guide-publish');form.values={title:'攻略',author_name:'小旅',tagline:''};await dialog.fire('submit',{preventDefault(){},target:form,submitter:{value:'public'}});await flush(); };
  return {context, get, content, dialog, pending, requests, controls, click, submitGuide};
}
const guideResult = {id:'goffline',url:'https://offline.test/g/goffline',card:{id:'goffline',title:'旧攻略',kind:'user',duration_min:120,stop_count:2,author_name:'小旅',stops_preview:[]}};

const cases = [
  ['当前表单正常保存、记本地攻略并刷新列表', async () => {
    const t=setup();await t.click('#save-guide');const form=t.get('#guide-publish');await t.submitGuide();
    assert.equal(form.dataset.saving,'true');assert.ok(form.querySelectorAll('button[type="submit"]').every(b=>b.disabled));
    t.pending[0].resolve(guideResult);await flush();
    assert.match(t.content.innerHTML,/存好了！/);assert.match(t.content.innerHTML,/\/api\/qr\?path=/);
    assert.deepEqual(JSON.parse(t.context.localStorage.getItem('tg_my_guides')),['goffline']);
    assert.ok(t.requests.some(r=>r.path.includes('kinds=user')));
  }],
  ['当前表单失败保留内容、显示错误并允许再提交', async () => {
    const t=setup();await t.click('#save-guide');const form=t.get('#guide-publish');await t.submitGuide();
    t.pending[0].reject(new Error('模拟提交失败'));await flush();
    assert.equal(t.get('#guide-publish'),form);assert.equal(t.get('#publish-error').textContent,'模拟提交失败');
    assert.equal(form.dataset.saving,undefined);assert.ok(form.querySelectorAll('button[type="submit"]').every(b=>!b.disabled));
    assert.equal(t.context.localStorage.getItem('tg_my_guides'),null);
  }],
  ...['关闭','明信片','新攻略'].map(mode=>[`${mode}后旧保存成功不换画面，但仍记录已保存攻略`,async()=>{
    const t=setup();await t.click('#save-guide');await t.submitGuide();t.dialog.close();
    if(mode==='明信片')await t.click('[data-postcard-kind]',{postcardKind:'friend'});
    if(mode==='新攻略')await t.click('#save-guide');
    const html=t.content.innerHTML, postcard=t.get('#postcard-form'), form=t.get('#guide-publish');
    t.pending[0].resolve(guideResult);await flush();
    assert.equal(t.content.innerHTML,html);assert.equal(t.get('#postcard-form'),postcard);assert.equal(t.get('#guide-publish'),form);
    assert.equal(t.dialog.open,mode!=='关闭');
    assert.deepEqual(JSON.parse(t.context.localStorage.getItem('tg_my_guides')),['goffline']);
    assert.ok(t.requests.some(r=>r.path.includes('kinds=user')));
  }]),
  ...['关闭','新攻略'].map(mode=>[`${mode}后旧保存失败不显示过期错误`,async()=>{
    const t=setup();await t.click('#save-guide');await t.submitGuide();t.dialog.close();
    if(mode==='新攻略')await t.click('#save-guide');
    const form=t.get('#guide-publish'), error=t.get('#publish-error');
    t.pending[0].reject(new Error('过期请求失败'));await flush();
    assert.equal(t.get('#guide-publish'),form);assert.equal(error.textContent,'');
    if(mode==='新攻略')assert.equal(form.dataset.saving,undefined);
  }]),
  ['旧标签请求失败不写入新表单',async()=>{
    const t=setup(), old=deferred();t.controls.tags=old;await t.click('#save-guide');t.dialog.close();
    t.controls.tags=null;await t.click('#save-guide');
    old.reject(new Error('旧标签请求失败'));await flush();assert.equal(t.get('#publish-error').textContent,'');
  }],
  ['旧标签响应不重置新表单已选标签',async()=>{
    const t=setup(), old=deferred();t.controls.tags=old;await t.click('#save-guide');t.dialog.close();
    t.controls.tags=null;await t.click('#save-guide');
    const tags=t.get('#guide-tags');tags.children[0].setAttribute('aria-pressed','true');
    old.resolve({tags:['咖啡']});await flush();assert.equal(tags.children[0].getAttribute('aria-pressed'),'true');
  }],
  ...['复制','分享'].map(action=>[`${action}迟到反馈不写入另一份成功页`,async()=>{
    const t=setup(), pending=deferred();
    t.context.navigator.clipboard={writeText:()=>pending.promise};t.context.navigator.share=()=>pending.promise;
    await t.click('#save-guide');await t.submitGuide();t.pending[0].resolve(guideResult);await flush();
    const operation=t.get(action==='复制'?'#copy-guide':'#share-guide').fire('click',{});
    t.dialog.close();await t.click('#save-guide');await t.submitGuide();t.pending[1].resolve({...guideResult,id:'gsecond'});await flush();
    const status=t.get('#guide-share-status');
    if(action==='复制')pending.resolve();else pending.reject(new Error('旧分享失败'));
    await operation;await flush();assert.equal(status.textContent,'');
  }]),
];
const failures=[];
for(const [name,test] of cases){try{await test();console.log('PASS:',name);}catch(error){failures.push(name);console.log('FAIL:',name,'-',error.message);}}
assert.deepEqual(failures,[],`${failures.length}/${cases.length} 攻略弹窗状态测试失败`);
console.log(`${cases.length} 项攻略保存异步状态检查通过（全离线）。`);
