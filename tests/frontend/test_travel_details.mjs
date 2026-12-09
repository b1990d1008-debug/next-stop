import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const source=fs.readFileSync(new URL('../../frontend/static/travel-details.js',import.meta.url),'utf8');
const context=vm.createContext({window:{}});
new vm.Script(source).runInContext(context);
const render=context.window.TGTravel.render;
const detailed={mode:'公共交通',steps:['旧摘要'],details:[
  {kind:'walk',text:'沿真实道路步行 160 米'},
  {kind:'entrance',text:'从测试站 3 号口进站'},
  {kind:'subway',text:'地铁测试线：甲站上车 → 乙站下车'},
  {kind:'transfer',text:'换乘测试公交线'},
  {kind:'bus',text:'乙站上车 → 丙站下车'},
  {kind:'notice',text:'高德未提供出口，请打开导航核对'},
]};
const cases=[
  ['真实顺序与缺口提示完整保留，不再截掉上下车站',()=>{
    const html=render(detailed);let previous=-1;
    for(const item of detailed.details){const pos=html.indexOf(item.text);assert.ok(pos>previous);previous=pos;}
    assert.doesNotMatch(html,/旧摘要|未保存地铁口/);assert.match(html,/<details/);assert.match(html,/查看交通详情/);
  }],
  ['旧行程展示完整摘要，明确没有出口数据',()=>{
    const html=render({mode:'公共交通',steps:['步行 300 米','测试线（甲 → 乙，3 站）']});
    assert.match(html,/测试线（甲 → 乙，3 站）/);assert.match(html,/未保存地铁口详情/);assert.doesNotMatch(html,/号口/);
  }],
  ['短距离估算不冒充高德逐步指引',()=>{
    const html=render({mode:'步行',estimated:true,details:[{kind:'notice',text:'两点距离很近，当前仅按坐标估算'}]});
    assert.match(html,/距离按坐标估算/);assert.doesNotMatch(html,/路线来自高德|上下车 · 换乘/);
  }],
  ['路程失败、没有步骤、异常字段不虚构交通',()=>{
    for(const value of [null,{}, {error:'失败',details:detailed.details},{details:[null,{}, {text:2},{text:'  '}],steps:[null,2]}])assert.equal(render(value),'');
    assert.match(render({mode:'步行',details:{bad:true},steps:['沿街步行']}),/沿街步行/);
  }],
  ['步行打车骑行与未知类别正常显示，文本不能注入网页',()=>{
    for(const kind of ['walk','drive','ride','<img>']){
      const html=render({mode:'步行',details:[{kind,text:'<img src=x onerror="alert(1)"> & 路线'}]});
      assert.doesNotMatch(html,/<img|onerror="/);assert.match(html,/&lt;img/);assert.match(html,/&amp;/);assert.doesNotMatch(html,/地铁口详情/);
    }
  }],
  ['首页先加载模块，每段交通调用展示入口',()=>{
    const index=fs.readFileSync(new URL('../../frontend/static/index.html',import.meta.url),'utf8');
    const app=fs.readFileSync(new URL('../../frontend/static/app.js',import.meta.url),'utf8');
    assert.ok(index.indexOf('/static/travel-details.js')<index.indexOf('/static/app.js'));
    assert.match(app,/window\.TGTravel\?\.render\(tr\)/);
  }],
];
for(const [name,fn] of cases){fn();console.log('✓ '+name);}
console.log(`${cases.length} 组交通详情测试通过`);
