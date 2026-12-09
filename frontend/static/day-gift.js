/* 当天小画：只用已确认足迹里的地点顺序，本地画成手帐，不上传图片或读取定位。 */
(() => {
  const PAPER = "#fbf4e5", INK = "#263d40", RED = "#c9583d", BLUE = "#347a82", GOLD = "#cb9a3b";
  const FONT = '-apple-system,"PingFang SC","Microsoft YaHei",sans-serif';
  let active = null, generation = 0;
  const text = value => typeof value === "string" ? value.replace(/[\u0000-\u001f\u007f]/g, " ").trim() : "";
  function prepare(trip, options = {}) {
    // 不携带整份行程，避免出发点、感想或内部编号进入图片和系统分享。
    const stops = (Array.isArray(trip?.stops) ? trip.stops : []).filter(s => s && text(s.name)).map(s => ({name: text(s.name), icon: text(s.icon)}));
    if (!stops.length) throw new Error("这份足迹还没有可画的地点，先确认去过的行程吧。");
    const rawDate = text(trip.date);
    return {date: /^\d{4}-\d{2}-\d{2}$/.test(rawDate) ? rawDate : "日期未记录", city: text(trip.city),
      appName: text(options.appName) || "下一站", sample: options.sample === true, stops, pages: Math.ceil(stops.length / 4)};
  }
  function hash(value) {
    let n = 2166136261;
    for (const c of value) n = Math.imul(n ^ c.codePointAt(0), 16777619);
    return n >>> 0;
  }
  function lines(ctx, value, width) {
    const out = []; let line = "";
    for (const c of [...value]) {
      if (line && ctx.measureText(line + c).width > width) {out.push(line); line = "";}
      line += c;
    }
    if (line) out.push(line);
    return out;
  }
  function label(ctx, value, x, y, size = 24, color = INK, align = "left") {
    ctx.font = `500 ${size}px ${FONT}`; ctx.fillStyle = color; ctx.textAlign = align;
    ctx.fillText(value, x, y);
  }
  function stroke(ctx, points, color = INK, width = 4) {
    ctx.beginPath(); points.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
    ctx.strokeStyle = color; ctx.lineWidth = width; ctx.lineCap = "round"; ctx.lineJoin = "round"; ctx.stroke();
  }
  function circle(ctx, x, y, r, fill, edge) {
    ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2);
    if (fill) {ctx.fillStyle = fill; ctx.fill();}
    if (edge) {ctx.strokeStyle = edge; ctx.lineWidth = 3; ctx.stroke();}
  }
  function kind(stop) {
    const s = stop.name + stop.icon;
    if (/桥/.test(s)) return "bridge";
    if (/咖啡|茶|☕/.test(s)) return "coffee";
    if (/餐|菜|饭|食|面|小吃|🍜|🍽|🍲|🍔/.test(s)) return "food";
    if (/园|绿地|山|湖|🌳|🌿/.test(s)) return "park";
    if (/展|博物|美术|艺术|剧|🎨|🎭/.test(s)) return "art";
    return "city";
  }
  // 原创纸上小景是类别意象，不假装复原建筑外形或提供地理底图。
  function illustration(ctx, type, x, y) {
    ctx.save(); ctx.translate(x, y);
    circle(ctx, 0, -4, 77, "#f2dfb9");
    if (type === "bridge") {
      for (let i = 0; i < 3; i++) {
        ctx.beginPath(); ctx.moveTo(-105, 55 + i * 12); ctx.bezierCurveTo(-40, 40 + i * 12, 35, 73 + i * 12, 110, 54 + i * 12); ctx.strokeStyle = BLUE; ctx.lineWidth = 3; ctx.stroke();
      }
      stroke(ctx, [[-110,32],[110,32]], INK, 8);
      stroke(ctx, [[-90,28],[-90,-55],[90,-55],[90,28]], RED, 6);
      stroke(ctx, [[-90,-55],[-45,28],[0,-55],[45,28],[90,-55]], RED, 4);
      stroke(ctx, [[-105,-65],[-77,-65]], INK); stroke(ctx, [[77,-65],[105,-65]], INK);
    } else if (type === "coffee") {
      ctx.fillStyle = PAPER; ctx.fillRect(-57,-35,104,78); ctx.strokeStyle = INK; ctx.lineWidth = 4; ctx.strokeRect(-57,-35,104,78);
      ctx.beginPath(); ctx.arc(49,0,24,-Math.PI/2,Math.PI/2); ctx.stroke();
      stroke(ctx, [[-78,55],[80,55]], BLUE, 7);
      for (const a of [-24,3,30]) {ctx.beginPath();ctx.moveTo(a,-48);ctx.bezierCurveTo(a-18,-65,a+18,-75,a,-92);ctx.strokeStyle=RED;ctx.lineWidth=3;ctx.stroke();}
      circle(ctx,-6,3,17,RED); label(ctx,"慢",-6,10,21,PAPER,"center");
    } else if (type === "food") {
      ctx.beginPath();ctx.ellipse(0,9,87,20,0,0,Math.PI*2);ctx.fillStyle=PAPER;ctx.fill();ctx.strokeStyle=INK;ctx.lineWidth=4;ctx.stroke();
      ctx.beginPath();ctx.moveTo(-85,10);ctx.quadraticCurveTo(-62,82,0,76);ctx.quadraticCurveTo(62,82,85,10);ctx.fillStyle=RED;ctx.fill();ctx.stroke();
      for (let a=-50;a<50;a+=24) stroke(ctx,[[a,-3],[a+15,22]],GOLD,5);
      stroke(ctx,[[26,-74],[76,10]],INK,5);stroke(ctx,[[46,-77],[91,4]],INK,5);
      stroke(ctx,[[-27,83],[27,83]],INK,6);
    } else if (type === "park") {
      stroke(ctx,[[-80,74],[94,74]],BLUE,3);
      for (const [a,b,r] of [[-48,-10,44],[36,-34,53]]) {
        stroke(ctx,[[a,67],[a,b-6]],INK,6);circle(ctx,a,b,r,BLUE);circle(ctx,a-18,b-20,r*.65,"#73a18a");
        stroke(ctx,[[a,b+25],[a,b-18]],PAPER,3);stroke(ctx,[[a,b+4],[a-19,b-9]],PAPER,3);
      }
      circle(ctx,85,-70,16,GOLD);
    } else if (type === "art") {
      ctx.save();ctx.rotate(-.08);ctx.fillStyle=RED;ctx.fillRect(-84,-68,124,141);ctx.fillStyle=PAPER;ctx.fillRect(-75,-59,106,123);
      ctx.fillStyle=BLUE;ctx.fillRect(-58,-4,71,49);circle(ctx,-36,-25,24,GOLD);stroke(ctx,[[-64,46],[13,-33]],INK,3);ctx.restore();
      stroke(ctx,[[63,65],[98,-67]],INK,9);stroke(ctx,[[98,-67],[103,-82]],RED,12);
    } else {
      for (const [a,h,c] of [[-94,91,BLUE],[-29,142,RED],[36,107,GOLD]]) {
        ctx.fillStyle=c;ctx.fillRect(a,64-h,55,h);ctx.fillStyle=PAPER;
        for(let row=0;row<Math.floor((h-19)/26);row++) for(let col=0;col<2;col++) ctx.fillRect(a+11+col*23,78-h+row*26,9,12);
      }
      stroke(ctx,[[-109,70],[109,70]],INK,4);circle(ctx,90,-65,16,GOLD);
    }
    ctx.restore();
  }
  function draw(canvas, trip, options = {}, page = 0) {
    const data = prepare(trip, options);
    if (!Number.isInteger(page) || page < 0 || page >= data.pages) throw new Error("找不到这一页小画。");
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("当前浏览器暂时不能画图，请换 Safari 再试。");
    const subset = data.stops.slice(page*4,page*4+4);
    ctx.font=`500 40px ${FONT}`;
    const names = subset.map(s=>lines(ctx,s.name,390));
    const heights = [0,1].map(row => Math.max(380,...names.slice(row*2,row*2+2).map(n=>286+n.length*50)));
    ctx.font=`500 27px ${FONT}`;
    const cityLines = lines(ctx, data.city || "这一天的旅行", 550);
    const top = 295 + Math.max(0,cityLines.length-1)*32;
    const rowCount = Math.ceil(subset.length/2);
    const height = top + heights.slice(0,rowCount).reduce((s,h)=>s+h+45,0)+230;
    // Safari 对超大画布有限制；异常输入明确报错，不截掉真实地点。
    if (height > 6000) throw new Error("地点名称太长，暂时画不下。足迹记录仍已保存。");
    canvas.width=1200;canvas.height=height;
    ctx.fillStyle=PAPER;ctx.fillRect(0,0,1200,height);
    const seed=hash(data.date+data.city+data.stops.map(s=>s.name).join("|"));
    ctx.fillStyle="#eadfc9";
    for(let i=0;i<460;i++){const a=hash(`${seed}:${i}`);ctx.fillRect(28+a%1140,24+(a>>>9)%(height-48),1+(a%2),1);}
    ctx.strokeStyle="#e3d4b9";ctx.lineWidth=1;
    for(let y=38;y<height;y+=38){ctx.beginPath();ctx.moveTo(24,y);ctx.lineTo(1176,y);ctx.stroke();}
    label(ctx,"把今天，缝进风景里",80,108,54,INK);
    cityLines.forEach((s,i)=>label(ctx,s,83,159+i*32,27,BLUE));
    label(ctx,"一条彩线 · 一份只属于这一天的礼物",83,205+(cityLines.length-1)*32,24,INK);
    ctx.save();ctx.translate(1005,144);ctx.rotate(.10);circle(ctx,0,0,87,null,RED);circle(ctx,0,0,77,null,RED);
    label(ctx,data.sample?"示例足迹":"旅行留念",0,-24,26,RED,"center");label(ctx,data.date,0,11,22,RED,"center");label(ctx,`${page+1} / ${data.pages}`,0,43,20,RED,"center");ctx.restore();
    const boxes=subset.map((s,i)=>({x:i<2?(i?650:80):(i===2?650:80),y:top+(i<2?0:heights[0]+45),h:heights[Math.floor(i/2)]}));
    // 连线按行程顺序绕过贴纸，空间只是手帐排版，不声称真实道路。
    ctx.save();ctx.strokeStyle=RED;ctx.lineWidth=7;ctx.lineCap="round";ctx.setLineDash([14,8]);ctx.beginPath();
    boxes.forEach((b,i)=>{const x=b.x+235,y=b.y-18;if(!i)ctx.moveTo(x,y);else{const old=boxes[i-1];ctx.bezierCurveTo(old.x+235,old.y-64,x,y-64,x,y);}});ctx.stroke();ctx.restore();
    boxes.forEach((b,i)=>{
      ctx.save();ctx.translate(b.x+235,b.y+b.h/2);ctx.rotate(((hash(subset[i].name+data.date)%7)-3)*.004);ctx.translate(-235,-b.h/2);
      ctx.shadowColor="#61472920";ctx.shadowBlur=14;ctx.shadowOffsetY=7;ctx.fillStyle=i%2?"#f8e8cd":"#fffdf5";ctx.fillRect(0,0,470,b.h);ctx.shadowColor="transparent";
      ctx.strokeStyle="#d3bb96";ctx.lineWidth=2;ctx.strokeRect(8,8,454,b.h-16);
      ctx.fillStyle="#dfb16399";ctx.fillRect(160,-13,150,30);
      label(ctx,String(page*4+i+1).padStart(2,"0"),28,57,39,RED);
      label(ctx,"这一站，收进回忆",122,51,22,BLUE);
      illustration(ctx,kind(subset[i]),235,153);
      ctx.save();ctx.setLineDash([5,7]);stroke(ctx,[[25,253],[445,253]],"#ccb797",2);ctx.restore();
      names[i].forEach((s,j)=>label(ctx,s,235,306+j*50,40,INK,"center"));
      ctx.restore();
    });
    const foot=height-145;
    label(ctx,subset.length===1&&data.stops.length===1?"一站也值得，认真收藏。":"走过的日常，也可以是珍藏。",600,foot,31,INK,"center");
    label(ctx,data.sample?"示例 · 不是你的出行记录":"依你确认去过的行程制作",600,foot+43,22,BLUE,"center");
    label(ctx,"地点意象与连线为艺术示意，不是导航地图或 GPS 轨迹",600,foot+79,20,INK,"center");
    label(ctx,data.appName+" · 送给你",600,foot+111,20,INK,"center");
    return {data,width:1200,height,page};
  }
  const element=(tag,value,cls)=>{const el=document.createElement(tag);if(value!=null)el.textContent=value;if(cls)el.className=cls;return el;};
  const button=(value,cls)=>{const el=element("button",value,cls);el.type="button";return el;};
  function release() {
    generation++;
    if(!active)return;
    if(active.url)URL.revokeObjectURL(active.url);
    const old=active;active=null;
    if(old.dialog.open)old.dialog.close();
    old.dialog.remove();
  }
  async function open(trip, options={}) {
    const data=prepare(trip,options);
    release();
    const dialog=element("dialog",null,"day-gift-dialog");
    dialog.setAttribute("aria-labelledby","day-gift-heading");
    const header=element("div",null,"day-gift-header"), heading=element("h2",data.sample?"示例小画":"收下这一天的小画");heading.id="day-gift-heading";
    const close=button("关闭","day-gift-secondary");close.addEventListener("click",release);header.append(heading,close);
    const intro=element("p",data.sample?"这是示例，不是你的出行记录。":"把这份足迹里可记录的地点，缝进这页手帐。","day-gift-intro");
    const image=element("img",null,"day-gift-image");image.alt="当天地点连成的手帐小画";image.hidden=true;
    const status=element("p","正在画你的小画…","day-gift-status");status.setAttribute("role","status");
    const paging=element("div",null,"day-gift-paging"),prev=button("上一页","day-gift-secondary"),next=button("下一页","day-gift-secondary"),counter=element("span");
    paging.append(prev,counter,next);paging.hidden=data.pages===1;
    const actions=element("div",null,"day-gift-actions"),download=element("a","保存这一页","day-gift-primary"),share=button("分享这一页","day-gift-secondary"),retry=button("重新画这一页","day-gift-secondary");
    download.hidden=true;share.hidden=true;retry.hidden=true;actions.append(download,share,retry);
    const hint=element("p","iPhone 可长按图片保存。地点意象与连线是艺术示意，不是导航地图或 GPS 轨迹。","day-gift-help");
    dialog.append(header,intro,image,status,paging,actions,hint);document.body.appendChild(dialog);
    const state={dialog,url:null,page:0,file:null,busy:false};active=state;
    dialog.addEventListener("cancel",event=>{event.preventDefault();release();});
    dialog.addEventListener("close",()=>{if(active===state)release();});
    dialog.showModal();
    async function renderPage(page){
      const revision=++generation;state.busy=true;state.page=page;state.file=null;
      prev.disabled=true;next.disabled=true;download.hidden=true;share.hidden=true;retry.hidden=true;
      status.textContent="正在画你的小画…";image.hidden=true;
      if(state.url){URL.revokeObjectURL(state.url);state.url=null;}
      try{
        const canvas=document.createElement("canvas");draw(canvas,data,options,page);
        const blob=await new Promise((resolve,reject)=>canvas.toBlob(value=>value?resolve(value):reject(new Error("图片暂时没生成出来，请再试一次。")),"image/png"));
        if(active!==state||revision!==generation)return;
        state.url=URL.createObjectURL(blob);image.src=state.url;image.hidden=false;
        image.alt=`${data.sample?"示例：":""}${data.date}，${data.stops.slice(page*4,page*4+4).map(s=>s.name).join("、")}的手帐小画，第${page+1}页`;
        const filename=`${data.sample?"示例-":""}旅行小画-${data.date}-${page+1}.png`;
        download.href=state.url;download.download=filename;download.hidden=false;
        if(typeof File!=="undefined"&&navigator.share&&navigator.canShare){
          try{const file=new File([blob],filename,{type:"image/png"});if(navigator.canShare({files:[file]})){state.file=file;share.hidden=false;}}catch{}
        }
        counter.textContent=`第 ${page+1} / ${data.pages} 页`;
        status.textContent=data.pages>1?"地点较多，已做成多页手帐。可以逐页查看、保存。":"小画做好了，送给今天的你。";
      }catch(error){if(active===state&&revision===generation){status.textContent=error.message||"小画没生成出来，请再试一次。";retry.hidden=false;}}
      finally{if(active===state&&revision===generation){state.busy=false;prev.disabled=page===0;next.disabled=page===data.pages-1;}}
    }
    prev.addEventListener("click",()=>{if(!state.busy&&state.page>0)return renderPage(state.page-1);});
    next.addEventListener("click",()=>{if(!state.busy&&state.page<data.pages-1)return renderPage(state.page+1);});
    retry.addEventListener("click",()=>renderPage(state.page));
    share.addEventListener("click",async()=>{
      if(!state.file||state.busy)return;share.disabled=true;
      try{await navigator.share({files:[state.file],title:data.sample?"示例旅行小画":"送给今天的你"});}
      catch(error){if(error.name!=="AbortError")status.textContent="系统分享暂时不可用，可以保存图片后自行发送。";}
      finally{share.disabled=false;}
    });
    await renderPage(0);
  }
  window.TGDayGift={open,draw,prepare};
})();
