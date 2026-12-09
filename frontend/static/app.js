
const $ = (s) => document.querySelector(s);
const isEn = () => window.TGI18n?.isEn?.() === true;
const tr = (zh, en) => (window.TGI18n?.tr ? window.TGI18n.tr(zh, en) : zh);
const EXAMPLES = [
  { title: "科技周半日游", text: "11月21号下午一点后在国家会展中心，对AI Agent感兴趣，想喝杯咖啡，晚上去外滩吃本帮菜看夜景，坐地铁，直接排" },
  { title: "周末静安寺约会", text: "这周六下午两点从久光百货出发，和女朋友看展、喝咖啡，晚上吃不辣的本帮菜，人均三百以内，直接排" },
  { title: "一个人逛老上海", text: "明天上午十点从人民广场出发，一个人，想逛老街、吃小吃、拍照，走路为主，直接排" },
];
const EXAMPLES_EN = [
  { title: "Tech Week Half-Day", text: "Nov 21 after 13:00 from National Exhibition & Convention Center Shanghai, interested in AI Agent, coffee, and Bund Shanghai dinner + night view by subway. Plan directly." },
  { title: "Jing'an Weekend Date", text: "This Saturday from 14:00 at Jiuguang Department Store, couple outing: art exhibition, coffee, non-spicy Shanghai dinner under 300 RMB per person. Plan directly." },
  { title: "Solo Old Shanghai Walk", text: "Tomorrow from 10:00 at People's Square, solo walking tour: historic streets, lunch, snacks, and photography. Plan directly." },
];
const TRIP_LABELS = { destination: "📍", start_date: "📅", time_window: "⏰", start_point: "🚩", travelers: "👥", budget: "💰", interests: "❤️", food: "🍽", transport: "🚇", pace: "⏱" };
const WEEK = "一二三四五六日";

let userId = localStorage.getItem("tg_user") || (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2));
localStorage.setItem("tg_user", userId);
let sessionId = localStorage.getItem("tg_session") || "";
let busy = false, map = null, overlays = [], markers = [], itinerary = null;
let shown = null, viewingGuide = null;
let speeds = [], speed = "fine";
let lastText = "";
let APP_NAME = "下一站";  // 缺省值；真正的名字来自 /api/config（改名只动 .env 一行）
let hintTimer = null;
let recordingTrip = false;
let lastTripRequest = null, lastProfile = null, lastProfileGreet = false, mapErrorKey = "";
const TIERS = [["省钱", "💰", "Budget"], ["均衡", "⚖️", "Balanced"], ["尽兴", "🎉", "Splurge"]];
const displayAppName = () => (isEn() && APP_NAME === "下一站" ? "Next Stop" : APP_NAME);

function applyBrand(cfg) {
  if (cfg.app_name) APP_NAME = cfg.app_name;
  document.title = isEn() && APP_NAME === "下一站" ? "Next Stop" : APP_NAME;
  document.querySelectorAll("[data-app-name]").forEach(el => { el.textContent = APP_NAME; });
  if (cfg.app_tagline) document.querySelectorAll("[data-app-tagline]").forEach(el => { el.textContent = cfg.app_tagline; });
  window.TGI18n?.applyStatic?.();
  // 顶栏图标是固定的品牌图形（static/brand/mark.svg），改名时不重写它；名字只换文字部分。
}

// 两档共用会话，只把本次选择随消息发给后台。
function renderSpeed() {
  const enabled = speeds.length === 2;
  $("#speed").hidden = !enabled;
  document.querySelectorAll("#speed button").forEach(b => {
    b.classList.toggle("on", b.dataset.speed === speed);
    b.setAttribute("aria-pressed", String(b.dataset.speed === speed));
    b.disabled = busy;
  });
  if (!enabled) return;
  const choice = speeds.find(s => s.key === speed);
  const hint = speed === "fast"
    ? tr("赶时间选它：排好就收工", "In a hurry: finishes right after planning")
    : tr("不着急选它：排完再检查一遍", "More thorough: double-checks after planning");
  const sec = choice?.typical_seconds == null
    ? ""
    : tr(` · 一般 ${choice.typical_seconds} 秒出行程`, ` · ~${choice.typical_seconds}s typical`);
  $("#speed-hint").textContent = hint + sec;
}
function setupSpeed(cfg) {
  speeds = cfg.speeds || [];
  const saved = localStorage.getItem("tg_speed");
  speed = ["fast", "fine"].includes(saved) ? saved : cfg.speed_default === "fast" ? "fast" : "fine";
  renderSpeed();
}
$("#speed").addEventListener("click", e => {
  const button = e.target.closest("[data-speed]");
  if (!button || busy || speeds.length !== 2) return;
  speed = button.dataset.speed;
  localStorage.setItem("tg_speed", speed);
  renderSpeed();
});

// ---------- 小工具 ----------
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
function inline(s) {
  return esc(s)
    .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")
    .replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
}
function md(src) {
  const lines = String(src || "").split("\n");
  let html = "", i = 0;
  const cells = (r) => r.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
  while (i < lines.length) {
    const l = lines[i];
    if (/^\s*\|/.test(l)) {
      const rows = [];
      while (i < lines.length && /^\s*\|/.test(lines[i])) rows.push(lines[i++]);
      const body = rows.filter((r) => !/^\s*\|\s*:?-/.test(r));
      html += "<table>" + body.map((r, k) => "<tr>" + cells(r).map((c) => (k ? `<td>${inline(c)}</td>` : `<th>${inline(c)}</th>`)).join("") + "</tr>").join("") + "</table>";
      continue;
    }
    if (/^\s*[-*]\s+/.test(l)) {
      html += "<ul>";
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) html += "<li>" + inline(lines[i++].replace(/^\s*[-*]\s+/, "")) + "</li>";
      html += "</ul>";
      continue;
    }
    if (l.trim()) html += "<p>" + inline(l) + "</p>";
    i++;
  }
  return html;
}
function addMsg(role, html) {
  $("#welcome")?.remove();
  const div = document.createElement("div");
  div.className = "msg " + role;
  div.innerHTML = html;
  $("#messages").appendChild(div);
  $("#messages").scrollTop = $("#messages").scrollHeight;
  return div;
}
function setTab(tab) {
  $("#layout").dataset.tab = tab;
  document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === tab));
  if (tab === "plan") {
    $("#plan-dot").hidden = true;
    // 地图在隐藏时画的，量不到大小：切过来以后重新按路线缩放
    setTimeout(fitMap, 300);
  }
}
const isMobile = () => matchMedia("(max-width: 820px)").matches;

function canChooseAlternative(stop) {
  // 真实地点统一进入候选面板；具体类别由后台依据高德资料核实。
  return stop?.kind === "place";
}
function openAlternatives(index) {
  if (busy || recordingTrip || viewingGuide || !itinerary) return;
  if (window.TGStopEdit?.cancel() === false) return;
  if (!canChooseAlternative(itinerary.stops[index])) return;
  const current = itinerary, currentSession = sessionId;
  if (!window.TGAlternatives) return;
  return window.TGAlternatives.open({
    userId, sessionId: currentSession, itinerary: current, index,
    isCurrent: () => itinerary === current && sessionId === currentSession && !viewingGuide,
    onBusy: value => {
      busy = value; $("#send").disabled = value;
      renderSpeed(); window.TGGuides?.setBusy(value); window.TGGuideImport?.setBusy(value);
    },
    onApplied: (updated, {reconciled = false} = {}) => {
      itinerary = updated; renderItinerary(updated); renderQuick();
      // 这里收到的是程序重算并保存的真实行程，展示落笔即可，不虚构模型步骤。
      making("begin"); making("feed", {type: "itinerary", data: updated});
      making("finish", {completed: true});
      if ($("#show-making")) $("#show-making").hidden = false;
      const hint = $("#head-hint");
      if (hint) {
        hint.textContent = reconciled
          ? tr("已核对当前行程，时间表和路线已同步。", "Current itinerary verified; timeline and routes are synced.")
          : tr("已替换你选中的这一站，其他地点保留；时间表和路线已更新。", "Replaced this stop while keeping others; timeline and routes updated.");
        hint.hidden = false;
      }
    },
  });
}

function openStopEdit(index) {
  if (busy || recordingTrip || viewingGuide || !itinerary || !sessionId || !itinerary.stops[index] || !window.TGStopEdit) return;
  window.TGAlternatives?.invalidate();
  window.TGPlancheck?.invalidate();
  const current = itinerary, currentSession = sessionId;
  return window.TGStopEdit.begin({
    userId, sessionId: currentSession, itinerary: current, index, host: $("#stop-edit-bar"),
    isCurrent: () => itinerary === current && sessionId === currentSession && !viewingGuide,
    onFocus: () => { if (isMobile()) setTab("chat"); $("#input").focus(); },
    onBusy: value => { busy = value; $("#send").disabled = value; renderSpeed(); window.TGGuides?.setBusy(value); window.TGGuideImport?.setBusy(value); },
    onApplied: (updated, {reconciled = false} = {}) => {
      itinerary = updated; renderItinerary(updated); renderQuick();
      making("begin"); making("feed", {type: "itinerary", data: updated}); making("finish", {completed: true});
      const hint = $("#head-hint");
      if (hint) {
        hint.textContent = reconciled
          ? tr("已核对当前行程。", "Current itinerary verified.")
          : tr("已修改这一站，其他地点保留；时间变化和提醒请看新时间表。", "Updated this stop while keeping others; see the new timeline for timing and reminders.");
        hint.hidden = false;
      }
    },
  });
}

function sendComposer() {
  const editing = window.TGStopEdit?.active(), request = editing ? window.TGStopEdit.request() : null;
  if (editing && !request) return;
  return send($("#input").value, false, request);
}

window.TGGuideImport?.configure({canStart: () => busy || recordingTrip ? tr("正在处理当前行程，请稍后。", "Processing your current trip, please wait.") :
  viewingGuide ? tr("请先回到我的行程，再导入参考攻略。", "Please return to your own plan before importing a guide.") :
  window.TGStopEdit?.active() ? tr("请先退出单站编辑，再导入参考攻略。", "Please exit single-stop editing before importing a guide.") : true});

window.TGPlancheck?.configure({
  getContext: () => ({userId, sessionId, itinerary}),
  ready: () => window.sessionReady,
  canStart: () => busy || recordingTrip ? tr("正在处理当前行程，请稍后。", "Processing your current trip, please wait.") :
    viewingGuide ? tr("请先回到我的行程，再体检自己的清单。", "Please return to your own plan before checking your list.") :
    window.TGStopEdit?.active() ? tr("请先退出单站编辑，再体检整份清单。", "Please exit single-stop editing before checking your list.") : true,
  send: text => send(text),
});

// 制作台是辅助视图：动画出问题也不能阻止正常对话和时间表交付。
function making(method, ...args) {
  try { window.TGMaking?.[method]?.(...args); }
  catch { const container = $("#making-studio"); if (container) container.hidden = true; }
}
$("#show-making")?.addEventListener("click", () => {
  setTab("plan");
  $("#making-studio")?.scrollIntoView?.({block: "start", behavior: "auto"});
});

// ---------- 会话 ----------
async function api(path, opts = {}) {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.status);
  return r.json();
}
async function newSession() {
  window.TGPlancheck?.invalidate();
  const r = await api("/api/session", { method: "POST", body: JSON.stringify({ user_id: userId }) });
  sessionId = r.session_id;
  localStorage.setItem("tg_session", sessionId);
}
async function restore() {
  if (!sessionId) return false;
  try {
    const s = await api(`/api/session/${userId}/${sessionId}`);
    s.messages.forEach((m) => addMsg(m.role, m.role === "user" ? esc(m.text) : md(m.text)));
    if (s.trip_request) renderTrip(s.trip_request);
    if (s.itinerary) { itinerary = s.itinerary; renderItinerary(itinerary); renderQuick(); }
    renderProfile(s.profile, !s.messages.length);
    return true;
  } catch {
    // 会话没了（比如智能体服务器重启过）：下次发消息时开个新的
    sessionId = ""; localStorage.removeItem("tg_session");
    return false;
  }
}

// ---------- 发消息（流式） ----------
async function send(text, retry = false, editRequest = null) {
  // 首次打开时先等恢复/建会话结束，避免同时建出两份会话、刷新后丢掉刚才的对话。
  await window.sessionReady;
  text = (text || "").trim();
  if (!text || (busy && !retry)) return;
  if (recordingTrip) return;
  const runEdit = editRequest && {edit_token: editRequest.edit_token};
  if (runEdit) { if (!window.TGStopEdit?.startRun(runEdit)) return; }
  else if (window.TGStopEdit?.active?.()) { window.TGStopEdit.explainExit?.(); return; }
  else if (window.TGStopEdit?.cancel() === false) return;
  window.TGAlternatives?.invalidate();
  lastText = text;
  // 开始下一轮后旧按钮就失效，避免把之前的失败错当成这次重试。
  document.querySelectorAll(".retry-chat").forEach(b => b.remove());
  window.TGGuides?.leaveForChat();
  busy = true; $("#send").disabled = true;
  renderSpeed();
  const runSpeed = speeds.length === 2 ? speed : "";
  window.TGGuides?.setBusy(true);
  window.TGGuideImport?.setBusy(true);
  window.TGPlancheck?.setBusy(true);
  if (isMobile()) setTab("chat");
  if (!retry) addMsg("user", esc(text));
  $("#input").value = "";
  let lost = false, finished = false, sawError = false, failureText = "";
  const sentAt = Date.now();
  const status = addMsg("status", `<span class="spinner"></span><span>${esc(APP_NAME)}在想…</span>`);
  const steps = [];
  const retryBubbles = [];
  let statusText = `${APP_NAME}在想…`, slowTimer = null, slowLevel = 0;
  // 平台过载时后台会自动重试、换模型，这期间可能一两分钟没有新消息。
  // 15 秒就说明情况并劝不要刷新（刷新会中断这一轮）；45 秒再说明还在等。
  const SLOW_NOTES = ["", "（平台这会儿比较忙，正在自动重试，请不要刷新页面…）", "（平台有点慢，还在等…请不要刷新）"];
  const renderStatus = level => {
    slowLevel = level === true ? 2 : level === false ? 0 : level;
    status.innerHTML = `<span class="spinner"></span><span>${esc(statusText)}${esc(SLOW_NOTES[slowLevel] || "")}</span>`;
  };
  const receivedMessage = () => {
    clearTimeout(slowTimer);
    renderStatus(0);
    slowTimer = setTimeout(() => {
      renderStatus(1);
      slowTimer = setTimeout(() => renderStatus(2), 30000);
    }, 15000);
  };
  receivedMessage();
  const firstPlan = !itinerary;
  making("begin");
  if ($("#show-making")) $("#show-making").hidden = false;
  showPlanning(firstPlan);
  let bubble = null, lastBubble = null, buf = "", planFailure = null;
  try {
    if (!sessionId) await newSession();
    const runLang = window.TGI18n?.shouldSendLang?.() ? window.TGI18n.lang() : "";
    const resp = await fetch("/api/chat", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ user_id: userId, session_id: sessionId, message: text, ...(runSpeed ? {speed: runSpeed} : {}), ...(runLang ? {lang: runLang} : {}), ...(runEdit || {}) }),
    });
    if (!resp.ok) {
      if (resp.status === 404 || resp.status === 400) {
        failureText = "会话失效了，点「新行程」再试一次";
      } else {
        const detail = (await resp.json().catch(() => ({}))).detail;
        failureText = typeof detail === "string" && detail ? detail : `出错了（${resp.status}）`;
      }
      throw new Error(failureText);
    }
    const reader = resp.body.getReader(), dec = new TextDecoder();
    let pending = "";
    const receive = block => {
      const line = block.split("\n").find((x) => x.startsWith("data:"));
      if (!line) return;
      const ev = JSON.parse(line.slice(5));
      making("feed", ev);
      receivedMessage();
      if (ev.type === "status") {
        if (!steps.includes(ev.text)) steps.push(ev.text);
        statusText = `正在${steps.join(" → ")}…`;
        renderStatus(false);
      } else if (ev.type === "text") {
        if (!bubble) { bubble = addMsg("agent", ""); lastBubble = bubble; buf = ""; }
        buf = ev.partial ? buf + ev.text : ev.text;
        bubble.innerHTML = md(buf);
        if (!ev.partial) bubble = null;
        $("#messages").appendChild(status);
        $("#messages").scrollTop = $("#messages").scrollHeight;
      } else if (ev.type === "trip_request") {
        renderTrip(ev.data);
      } else if (ev.type === "itinerary") {
        planFailure = null;
        itinerary = ev.data;
        renderItinerary(ev.data);
        if (isMobile()) $("#plan-dot").hidden = false;
      } else if (ev.type === "profile") {
        renderProfile(ev.data, false);
      } else if (ev.type === "stop_edit_preview") {
        window.TGStopEdit?.preview(ev);
      } else if (ev.type === "plan_check") {
        planFailure = ev.data;
        window.TGPlancheck?.renderResult(ev.data);
        if (isMobile()) $("#plan-dot").hidden = false;
      } else if (ev.type === "session_lost") {
        lost = true;
        if (retry || runEdit) {
          sawError = true;
          addMsg("error", runEdit ? "编辑目标所在会话已失效，请刷新后重新打开这一站；原行程没有被重新排。" : "会话失效了，点「新行程」再试一次");
        }
      } else if (ev.type === "error") {
        sawError = true;
        const errorBubble = addMsg("error", esc(ev.text));
        if (ev.retry) retryBubbles.push(errorBubble);
      } else if (ev.type === "done") {
        finished = true;
        if (ev.speed && ev.itinerary_seconds != null && lastBubble) {
          const info = document.createElement("div");
          info.className = "runinfo";
          const label = speeds.find(s => s.key === ev.speed)?.label || (ev.speed === "fast" ? "⚡ 快排" : "🎯 精排");
          info.textContent = `${label} · ${ev.model} · ${ev.itinerary_seconds} 秒出行程`;
          lastBubble.appendChild(info);
        }
      }
    };
    try {
      for (;;) {
        const { value, done } = await reader.read();
        pending += done ? dec.decode() : dec.decode(value, { stream: true });
        pending = pending.replace(/\r\n/g, "\n");
        let k;
        while (!finished && !lost && (k = pending.indexOf("\n\n")) >= 0) {
          const block = pending.slice(0, k);
          pending = pending.slice(k + 2);
          receive(block);
        }
        if (done && !finished && !lost && pending.trim()) receive(pending);
        if (done || finished || lost) break;
      }
      // 连接结束不代表回答完整；已有后端错误时保留原提示，不重复报错。
      if (!finished && !lost && !sawError) throw new Error("响应提前结束");
    } finally {
      if ((finished || lost) && reader.cancel) await reader.cancel().catch(() => {});
    }
  } catch (e) {
    if (!sawError) {
      const sessionExpired = failureText === "会话失效了，点「新行程」再试一次";
      // 已经等了 20 秒以上才断：多半是平台排队或网关切断了长连接，不是用户的网络；
      // 一开始就连不上才说网络。两种都能点「再试一次」。
      const waitedLong = Date.now() - sentAt > 20000;
      const fallbackText = waitedLong ? "连接在等待中被切断了，多半是比赛平台这会儿比较忙，不是你的网络问题。点「再试一次」。" : "网络断了一下，这次没发成功。";
      const errorBubble = addMsg("error", failureText ? esc(failureText) : fallbackText);
      if (!sessionExpired) retryBubbles.push(errorBubble);
    }
    sawError = true;
  } finally {
    clearTimeout(slowTimer);
    status.remove();
    busy = false; $("#send").disabled = false;
    // 流结束、发送按钮恢复后才允许用户手动重试。
    if (!lost) retryBubbles.forEach(errorBubble => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "retry-chat";
      button.textContent = "再试一次";
      button.addEventListener("click", () => {
        if (busy) return;
        button.remove();
        return send(text, false, runEdit);
      });
      errorBubble.appendChild(button);
    });
    renderSpeed();
    window.TGGuides?.setBusy(false);
    window.TGGuideImport?.setBusy(false);
    window.TGPlancheck?.setBusy(false);
    if (runEdit) window.TGStopEdit?.endRun(runEdit);
    making("finish", {completed: finished, error: sawError, sessionLost: lost});
    $("#plan").classList.remove("updating");
    if (itinerary) renderQuick();
    else if (firstPlan && planFailure) {
      // 缺地点时交付可补正的报告，不能留着骨架屏冒充正在继续排程。
      $("#head").innerHTML = "<h1>先把清单补充完整</h1>";
      for (const id of ["map", "legend", "timeline"]) $("#" + id).hidden = true;
      window.TGPlancheck?.renderResult(planFailure);
    } else if (firstPlan) window.TGGuides?.showInspire(false);
  }
  if (lost && !retry && !runEdit) {
    sessionId = ""; localStorage.removeItem("tg_session");
    return send(text, true);
  }
}

// ---------- 排行程时的占位（骨架屏）----------
function showPlanning(first) {
  window.TGGuides?.showPlan();
  if (first) {
    $("#head").innerHTML = '<h1>正在为你排行程…</h1><span class="updating-badge"><span class="spinner"></span>查天气、找地点、算路线</span>';
    $("#timeline").innerHTML = [0, 1, 2].map(() =>
      `<div class="row"><div><div class="skel skel-line" style="margin-left:auto"></div></div><div class="rail"></div><div><div class="skel skel-card"></div></div></div>`).join("");
  } else {
    $("#plan").classList.add("updating");
  }
}

// ---------- 长期记忆 ----------
const PROFILE_LABELS = { food: "🍽", interests: "❤️", budget: "💰", transport: "🚇", walking: "🚶", pace: "⏱", avoid: "🚫", notes: "📝" };
function renderProfile(p, greet) {
  const chips = [];
  for (const [k, icon] of Object.entries(PROFILE_LABELS)) {
    let v = p?.[k];
    if (!v || (Array.isArray(v) && !v.length)) continue;
    if (Array.isArray(v)) v = v.join("、");
    chips.push(`<span class="chip">${icon} ${esc(v)}</span>`);
  }
  $("#memory").innerHTML = chips.length
    ? `<span class="lbl">🧠 记得你：</span>${chips.join("")}<button id="forget" title="删掉记住的偏好">忘掉</button>`
    : "";
  if (greet && chips.length && $("#welcome")) {
    $("#welcome h2").textContent = "欢迎回来！";
    $("#welcome p").textContent = "我还记得你的偏好（上面紫色的），这次直接按它们来排。说说这次想去哪儿？";
  }
}
$("#memory").addEventListener("click", (e) => { if (e.target.id === "forget") send("忘掉我的偏好"); });

// ---------- 需求卡 ----------
function renderTrip(t) {
  const chips = [];
  for (const [k, icon] of Object.entries(TRIP_LABELS)) {
    let v = t?.[k];
    if (!v || (Array.isArray(v) && !v.length)) continue;
    if (Array.isArray(v)) v = v.join("、");
    if (k === "start_date" && t.end_date && t.end_date !== t.start_date) v += " ~ " + t.end_date;
    chips.push(`<span class="chip">${icon} ${esc(v)}</span>`);
  }
  // 档位：没说就是均衡。点一下就让智能体按新档位重排（数字照样由后台算）
  const tier = TIERS.some(([name]) => name === t?.tier) ? t.tier : "均衡";
  const tiers = chips.length
    ? `<span class="tiers">${TIERS.map(([name, icon]) => `<button type="button" class="tier${name === tier ? " on" : ""}" data-tier="${name}">${icon} ${name}</button>`).join("")}</span>`
    : "";
  $("#trip").innerHTML = chips.join("") + tiers;
}
$("#trip").addEventListener("click", (e) => {
  const button = e.target.closest("[data-tier]");
  if (!button || busy) return;
  send(itinerary ? `换成${button.dataset.tier}档，重新排一遍` : `我想要${button.dataset.tier}档`);
});

// ---------- 行程 ----------
function legText(tr) {
  if (!tr) return "";
  if (tr.error) return "路线没算出来";
  const modes = (tr.path || []).map((p) => p.mode);
  const icon = tr.mode === "步行" ? "🚶" : tr.mode === "打车" ? "🚕" : tr.mode === "骑行" ? "🚲" : modes.includes("subway") ? "🚇" : "🚌";
  let how = tr.mode;
  if (tr.mode === "公共交通") {
    const lines = (tr.steps || []).filter((s) => !s.startsWith("步行")).map((s) => s.split("（")[0]);
    if (lines.length) how = lines.join(" → ");
  }
  let s = `${icon} <b>${esc(how)}</b> ${tr.duration_min ?? "?"} 分钟`;
  if (tr.distance_m) s += ` · ${tr.distance_m >= 1000 ? (tr.distance_m / 1000).toFixed(1) + " 公里" : tr.distance_m + " 米"}`;
  if (tr.fee_yuan) s += ` · ${tr.fee_yuan} 元`;
  if (tr.nav_link) s += ` · <a href="${esc(tr.nav_link)}" target="_blank" rel="noopener">导航</a>`;
  return s;
}
const LINK_NAMES = { "高德地图": "导航", "大众点评": "点评", "小红书": "小红书", "活动页": "活动页" };
const LINK_NAMES_EN = { "高德地图": "Map", "大众点评": "Dianping", "小红书": "RedNote", "活动页": "Event" };
const ALONG_KINDS = [["☕", "咖啡"], ["🍰", "甜品"], ["🍡", "小吃"], ["📚", "书店"]];

function normalizeXhsUrl(raw) {
  if (!raw) return "";
  // 小红书旧路径 /search_result? 会被 301 降级到明文 http://；补上斜杠和来源参数后电脑端直出 200 搜索页
  let url = String(raw).replace("xiaohongshu.com/search_result?", "xiaohongshu.com/search_result/?");
  if (url.includes("xiaohongshu.com/search_result/") && !url.includes("source=")) {
    url += (url.includes("?") ? "&" : "?") + "source=web_search_result_notes";
  }
  return url;
}

function xhsKeywordFromUrl(raw, fallback) {
  try {
    const u = new URL(normalizeXhsUrl(raw));
    const kw = (u.searchParams.get("keyword") || "").trim();
    if (kw) return kw;
  } catch { /* ignore */ }
  return String(fallback || "").trim();
}

function isMobileBrowser() {
  return /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent || "");
}

function renderStopLink(k, v, stopName) {
  const names = isEn() ? LINK_NAMES_EN : LINK_NAMES;
  const label = names[k] || esc(k);
  if (k === "小红书") {
    const href = normalizeXhsUrl(v);
    const kw = xhsKeywordFromUrl(v, stopName);
    return `<a href="${esc(href)}" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer" data-xhs-kw="${esc(kw)}">${label}</a>`;
  }
  return `<a href="${esc(v)}" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">${label}</a>`;
}

function firstPhone(tel) {
  const m = String(tel || "").split(/[;；,，/]/).map((x) => x.trim()).find(Boolean);
  return m ? m.replace(/[^\d+-]/g, "") : "";
}

function renderReservationBar(s, i, readonly) {
  if (!s.reservation_tip) return "";
  const phone = firstPhone(s.tel);
  const telHtml = phone ? `<a href="tel:${esc(phone)}">${tr("📞 拨打电话", "📞 Call")}</a>` : "";
  const tipText = isEn()
    ? `Popular restaurant${s.rating ? ` (Amap rating ${s.rating})` : ""} — booking ahead or online queue recommended.${s.tel ? ` Amap phone: ${s.tel} (confirm with venue).` : " Check Dianping/Amap for booking & queue options."}`
    : s.reservation_tip;
  const btns = readonly ? "" : `
    <button type="button" data-act="reserve-help" data-i="${i}">${tr("帮我准备预约", "Help me book")}</button>
    <button type="button" data-act="reserve-swap" data-i="${i}">${tr("换家更好约的", "Swap easier spot")}</button>`;
  return `<div class="reserve"><span>📅 ${esc(tipText)}</span>${telHtml}${btns}</div>`;
}

// 去第 k 站的那段路：交通方式 + 顺路的店 + "顺路看看"按钮
function legBlock(it, k, readonly = false) {
  const dest = it.stops[k];
  const tr = dest?.travel;
  if (!tr) return "";
  let html = `<div class="leg">${legText(tr)}</div>`;
  html += window.TGTravel?.render(tr) || "";
  const along = Object.entries(dest.along || {}).flatMap(([kw, list]) => list.map((p) => ({ ...p, kw })));
  if (along.length) {
    html += `<div class="along">${along.map((p, j) => `<div class="it" data-along="${k}:${j}">${esc(p.icon || "📍")} 顺路：<b>${esc(p.name)}</b>
      <small>${p.rating ? "评分 " + p.rating + " · " : ""}${p.cost_per_person ? "人均 " + p.cost_per_person + " 元 · " : ""}离路线 ${p.detour_m} 米</small>
      ${p.links?.["高德地图"] ? ` · <a href="${esc(p.links["高德地图"])}" target="_blank" rel="noopener">导航</a>` : ""}</div>`).join("")}</div>`;
  }
  if (!readonly && (tr.distance_m || 0) >= 250) {
    const done = new Set(Object.keys(dest.along || {}));
    const btns = ALONG_KINDS.filter(([, kw]) => !done.has(kw))
      .map(([ico, kw]) => `<button data-along-kw="${kw}" data-k="${k}">${ico} ${kw}</button>`).join("");
    if (btns) html += `<div class="along-btns">顺路看看：${btns}</div>`;
  }
  return html;
}
function alongList(it) {
  return it.stops.flatMap((s) => Object.values(s.along || {}).flat());
}

// 人均花费：有明细就用明细的合计（旧行程没有明细，仍用原来的数）。数字都是后台算的。
function costBadge(it) {
  const total = it.costs ? it.costs.total : it.spend_per_person;
  if (!total) return "";
  return it.costs
    ? `<button type="button" class="badge cost-toggle" id="cost-toggle" aria-expanded="false" title="点开看明细">人均约 ${total} 元 ▾</button>`
    : `<span class="badge">人均约 ${total} 元</span>`;
}
function costDetail(it) {
  const c = it.costs;
  if (!c) return "";
  const parts = [];
  if (c.transport) parts.push(`公共交通 ${c.transport} 元`);
  if (c.taxi) parts.push(`打车 ${c.taxi} 元（整车）`);
  if (c.food) parts.push(`吃喝 ${c.food} 元`);
  if (c.other) parts.push(`其它 ${c.other} 元`);
  parts.push("门票没算进去（地图数据里没有票价，以现场为准）");
  return parts.join(" · ");
}
// 一次打开整天的日历文件，系统确认完成前不宣称已添加。
function addToCalendar() {
  if (busy || recordingTrip || viewingGuide || !itinerary || !sessionId) return;
  clearTimeout(hintTimer);
  const current = itinerary, currentSession = sessionId, hint = $("#head-hint");
  if (!window.TGCalendar) {
    if (hint) { hint.textContent = "日历入口还没加载好，请刷新页面后重试。"; hint.hidden = false; }
    return;
  }
  return window.TGCalendar.start({
    userId, sessionId: currentSession, itinerary: current, busy, recordingTrip, readonly: !!viewingGuide,
    hintElement: hint,
    isCurrent: () => !busy && !recordingTrip && !viewingGuide && itinerary === current && sessionId === currentSession,
  });
}
// 去过了：给这份行程拍一张快照存进「我的足迹」。行程后来改了再点一次，就是换成最新的快照。
// 只有行程的日子已经到了才有这个按钮（按浏览器本地的日期算）。
function todayLocal() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
async function markTrip(button) {
  if (busy || recordingTrip || !itinerary || viewingGuide) return;
  recordingTrip = true;
  const status = $("#trip-status");
  button.disabled = true;
  status.textContent = "";
  try {
    await api("/api/trips", { method: "POST", body: JSON.stringify({ user_id: userId, itinerary_id: itinerary.id }) });
    button.textContent = "已记进足迹 👣";
    status.innerHTML = '<a href="/me">去看看 ›</a>';
  } catch (e) {
    status.textContent = e.message;
    button.disabled = false;
  } finally {
    recordingTrip = false;
  }
}

async function finishDay(button) {
  if (busy || recordingTrip || !itinerary || viewingGuide || !window.TGDayGift) return;
  const trip = itinerary, status = $("#trip-status");
  if (trip.date > todayLocal()) return;
  const places = (trip.stops || []).map(s => s.name).filter(Boolean);
  if (!places.length) { status.textContent = "还没有可记录的地点。"; return; }
  const missing = (trip.stops || []).filter(s => !s.location).length;
  const missingNote = missing ? `\n其中 ${missing} 站缺少地点资料，不会出现在当前足迹小画里。` : "";
  if (!confirm(`确认这份 ${trip.date} 的行程已经玩好了吗？\n\n${places.join(" → ")}\n\n确认后会记进足迹，并把这些地点画成小画。若有没去的站，请先修改行程。${missingNote}`)) return;
  // 保存期间不再启动新排程，避免确认的是旧路线、存下来的却是刚修改的路线。
  recordingTrip = true; busy = true; button.disabled = true; $("#send").disabled = true;
  renderSpeed(); window.TGGuides?.setBusy(true); window.TGGuideImport?.setBusy(true);
  status.textContent = "正在记下这一天…";
  let saved = false;
  try {
    const result = await api("/api/trips", {method: "POST", body: JSON.stringify({user_id: userId, itinerary_id: trip.id})});
    if (!result.trip) throw new Error("足迹结果没有返回，请再试一次。");
    saved = true;
    status.textContent = "已记进足迹。";
    await window.TGDayGift.open(result.trip, {appName: APP_NAME, sample: false});
  } catch (error) {
    status.textContent = saved ? "足迹已保存，小画暂时没画出来。可以再点一次领取。" : (error.message || "没保存成功，请再试一次。");
  } finally {
    recordingTrip = false; busy = false; button.disabled = false; $("#send").disabled = false;
    renderSpeed(); window.TGGuides?.setBusy(false); window.TGGuideImport?.setBusy(false);
  }
}
$("#head").addEventListener("click", (e) => {
  if (e.target.closest("#add-calendar")) { addToCalendar(); return; }
  if (e.target.closest("#mark-trip")) { markTrip(e.target.closest("#mark-trip")); return; }
  if (e.target.closest("#finish-day")) { finishDay(e.target.closest("#finish-day")); return; }
  const toggle = e.target.closest("#cost-toggle");
  if (!toggle) return;
  const detail = $("#cost-detail");
  detail.hidden = !detail.hidden;
  toggle.setAttribute("aria-expanded", String(!detail.hidden));
});

function renderItinerary(it, opts = {readonly: false}) {
  shown = it;
  window.TGGuides?.showPlan();
  $("#plan").classList.remove("updating");
  const d = new Date(it.date + "T00:00:00");
  const w = it.weather;
  $("#head").innerHTML = `
    <h1>${d.getMonth() + 1}/${d.getDate()}（${esc(it.weekday)}）${esc(it.title || "")}</h1>
    ${w ? `<span class="badge ${w.rainy ? "rain" : ""}">${w.rainy ? "☔" : "☀️"} ${esc(w.weather)} ${esc(w.temp)}${w.rain_chance ? tr("，降雨 ", ", rain ") + esc(w.rain_chance) : ""}</span>` : ""}
    <span class="badge">${esc(it.start.time)} → ${esc(it.end_time)}</span>
    ${costBadge(it)}
    <span class="badge">${tr(`路上共 ${it.total_travel_min} 分钟`, `${it.total_travel_min} min travel total`)}</span>
    ${it.over_budget ? `<div class="head-line over-budget">⚠️ ${tr(`人均约 ${it.over_budget.spend} 元，比预算 ${it.over_budget.limit} 元高了 ${it.over_budget.diff} 元`, `Est. ¥${it.over_budget.spend}/person, ¥${it.over_budget.diff} over ¥${it.over_budget.limit} budget`)}</div>` : ""}
    <div class="head-line" id="cost-detail" hidden></div>
    <div class="head-line" id="head-hint" hidden></div>
    ${opts.readonly ? "" : `<button type="button" class="ghost" id="add-calendar">${tr("📅 整天加入日历", "📅 Add Day to Calendar")}</button>`}
    ${!opts.readonly && it.date <= todayLocal() ? `<button type="button" class="ghost" id="mark-trip">${tr("✅ 去过了，记进足迹", "✅ Visited, Save Footprint")}</button><button type="button" class="ghost" id="finish-day">🧵 ${it.date === todayLocal() ? tr("今天玩好了，收下小画", "Done for Today — Collect Card") : tr("补领这天的小画", "Collect Day Card")}</button><span id="trip-status" role="status"></span>` : ""}`;
  $("#cost-detail").textContent = costDetail(it);

  const rows = [];
  rows.push(`<div class="row"><div class="time">${esc(it.start.time)}</div><div class="rail"><div class="num start">${tr("起", "Go")}</div></div>
    <div><div class="start-name">${esc(it.start.name)} ${tr("出发", "Start")}</div>${legBlock(it, 0, opts.readonly)}</div></div>`);

  it.stops.forEach((s, i) => {
    const meta = [];
    if (s.kind === "event") {
      if (s.address) meta.push(esc(s.address));
      if (s.access) meta.push(esc(s.access));
    } else {
      if (s.category) meta.push(esc(s.category));
      if (s.rating) meta.push(tr(`评分 <b>${s.rating}</b>`, `Rating <b>${s.rating}</b>`));
      if (s.cost_per_person) meta.push(tr(`人均 <b>${s.cost_per_person}</b> 元`, `Avg <b>¥${s.cost_per_person}</b>`));
      meta.push(s.hours ? tr(`那天营业 ${esc(s.hours)}`, `Hours ${esc(s.hours)}`) : tr("营业时间以当天为准", "Confirm hours on the day"));
    }
    const links = Object.entries(s.links || {}).map(([k, v]) => renderStopLink(k, v, s.name)).join("");
    const photo = s.photo ? `<img src="${esc(s.photo.replace(/^http:/, "https:"))}" alt="" loading="lazy" onerror="this.remove()">` : "";
    rows.push(`<div class="row" id="stop-${i}">
      <div class="time">${esc(s.start)}<small>${esc(s.end)}</small></div>
      <div class="rail"><div class="num ${s.kind === "event" ? "event" : ""}">${i + 1}</div></div>
      <div>
        <div class="stop" data-i="${i}">
          ${photo}
          <div class="t"><span class="ico">${esc(s.icon || "📍")}</span><span>${esc(s.name)}</span></div>
          <div class="meta">${meta.join(" · ")}</div>
          ${s.note ? `<div class="note">${esc(s.note)}</div>` : ""}
          ${s.asked && window.TGPlancheck?.askedDiffers?.(s.asked, s.name) ? `<div class="meta">${tr("你写的：", "You wrote: ")}${esc(s.asked)}</div>` : ""}
          ${s.wait_min >= 10 ? `<div class="wait">${tr(`早到 ${s.wait_min} 分钟，可以先逛逛`, `Arrive ${s.wait_min} min early — stroll nearby`)}</div>` : ""}
          ${renderReservationBar(s, i, opts.readonly)}
          ${(s.warnings || []).map((x) => `<div class="warn">⚠️ ${esc(x)}</div>`).join("")}
          <div class="bottom"><span class="links">${links}</span>
            ${opts.readonly ? "" : `<span class="acts">
              <button data-act="edit" data-i="${i}">${tr("✏️ 编辑这一站", "✏️ Edit")}</button>
              <button data-act="swap" data-i="${i}">${canChooseAlternative(s) ? tr("挑附近同类", "Nearby Options") : tr("换一家", "Swap")}</button>
              <button data-act="longer" data-i="${i}">${tr("多待半小时", "+30 min")}</button>
              <button data-act="remove" data-i="${i}">${tr("删掉", "Remove")}</button>
            </span>`}</div>
        </div>
        ${legBlock(it, i + 1, opts.readonly)}
      </div></div>`);
  });
  $("#timeline").innerHTML = rows.join("");
  $("#legend").hidden = false;
  drawMap(it);
  window.TGGuides?.renderHead(it, opts);
  window.TGPostcards?.renderTail(it, opts);
  window.TGBuddy?.renderNote(it);
  window.TGPlancheck?.render(it, opts);
}

function renderQuick() {
  const q = isEn()
    ? ["Add a night view spot", "Make it more budget-friendly", "Switch all travel to taxi", "Swap to a more photogenic cafe"]
    : ["晚上再加个夜景", "预算再省一点", "全程改成打车", "换个更出片的咖啡店"];
  $("#quick").innerHTML = `<button type="button" data-random>${tr("🎲 再抽一个", "🎲 Surprise me")}</button>` + q.map((t) => `<button>${t}</button>`).join("");
}

// ---------- 地图 ----------
const LINE_STYLE = {
  walk: { strokeColor: "#8a94a6", strokeStyle: "dashed", strokeDasharray: [8, 6], strokeWeight: 5 },
  subway: { strokeColor: "#2f6fed", strokeWeight: 7 },
  bus: { strokeColor: "#12a150", strokeWeight: 6 },
  drive: { strokeColor: "#f08c00", strokeWeight: 6 },
  ride: { strokeColor: "#12a150", strokeStyle: "dashed", strokeWeight: 5 },
};
const lnglat = (s) => s.split(",").map(Number);
function pin(label, cls) { return `<div class="pin ${cls}">${label}</div>`; }

function drawMap(it) {
  if (!map) return;
  map.remove(overlays); overlays = []; markers = [];
  const add = (o) => { overlays.push(o); return o; };
  it.stops.forEach((s) => {
    for (const seg of s.travel?.path || []) {
      const path = seg.points.split(";").map(lnglat);
      if (path.length > 1) add(new AMap.Polyline({ path, lineJoin: "round", lineCap: "round", showDir: seg.mode !== "walk", ...(LINE_STYLE[seg.mode] || LINE_STYLE.walk) }));
    }
  });
  add(new AMap.Marker({ position: lnglat(it.start.location), content: pin("起", "start"), offset: new AMap.Pixel(-14, -14), zIndex: 120, title: it.start.name }));
  it.stops.forEach((s, i) => {
    if (!s.location) return;
    const m = add(new AMap.Marker({ position: lnglat(s.location), content: pin(i + 1, s.kind === "event" ? "event" : ""), offset: new AMap.Pixel(-14, -14), zIndex: 130, title: s.name }));
    m.on("click", () => focusStop(i, true));
    markers[i] = m;
  });
  for (const p of alongList(it)) {
    if (!p.location) continue;
    add(new AMap.Marker({ position: lnglat(p.location), content: pin(p.icon || "📍", "small"), offset: new AMap.Pixel(-12, -12), zIndex: 110, title: `顺路：${p.name}` }));
  }
  map.add(overlays);
  fitMap();
}

function fitMap() {
  // 地图藏起来的时候（手机上在"对话"页）量不到大小，等切到"行程"页再缩放
  if (!map || !overlays.length || !$("#map").offsetWidth) return;
  map.resize && map.resize();
  map.setFitView(overlays, true, [50, 50, 50, 50]);
}

function focusStop(i, scroll) {
  document.querySelectorAll(".stop.hl").forEach((x) => x.classList.remove("hl"));
  const card = document.querySelector(`.stop[data-i="${i}"]`);
  card?.classList.add("hl");
  if (scroll) card?.scrollIntoView({ behavior: "smooth", block: "center" });
  markers.forEach((m, k) => m && m.setContent(pin(k + 1, (shown.stops[k].kind === "event" ? "event " : "") + (k === i ? "hl" : ""))));
  if (markers[i] && !scroll) map.setCenter(markers[i].getPosition());
}

async function loadMap() {
  try {
    const cfg = await api("/api/config");
    applyBrand(cfg);
    setupSpeed(cfg);
    if (!cfg.amap_js_key) { $("#nomap").textContent = "没有配置高德 JS key，暂时只显示时间线"; return; }
    window._AMapSecurityConfig = { securityJsCode: cfg.amap_security_code };
    await new Promise((ok, fail) => {
      const s = document.createElement("script");
      s.src = `https://webapi.amap.com/maps?v=2.0&key=${encodeURIComponent(cfg.amap_js_key)}`;
      s.onload = ok; s.onerror = fail;
      document.head.appendChild(s);
    });
    map = new AMap.Map("map", { zoom: 11, center: [121.4737, 31.2304], viewMode: "2D" });
    $("#nomap")?.remove();
    if (shown) drawMap(shown);
  } catch {
    $("#nomap").textContent = "地图没加载出来（网络或高德 key 的问题），时间线照常可用";
  }
}

// ---------- 事件 ----------
function renderExamples() {
  const list = isEn() ? EXAMPLES_EN : EXAMPLES;
  if ($("#examples")) {
    $("#examples").innerHTML = list.map((e, i) => `<button class="example" data-i="${i}"><b>${e.title}</b><span>${esc(e.text)}</span></button>`).join("");
  }
}
renderExamples();
$("#examples").addEventListener("click", (e) => {
  const b = e.target.closest(".example");
  const list = isEn() ? EXAMPLES_EN : EXAMPLES;
  if (b && list[b.dataset.i]) send(list[b.dataset.i].text);
});
window.TGI18n?.onChange?.(() => {
  document.title = isEn() && APP_NAME === "下一站" ? "Next Stop" : APP_NAME;
  renderExamples();
  renderSpeed();
  if ($("#quick")?.children.length) renderQuick();
  if (shown) renderItinerary(shown, { readonly: Boolean(viewingGuide) });
});
$("#composer").addEventListener("submit", (e) => { e.preventDefault(); sendComposer(); });
$("#input").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); sendComposer(); } });
$("#quick").addEventListener("click", (e) => { if (e.target.tagName === "BUTTON" && !e.target.hasAttribute("data-random")) send(e.target.textContent); });
$("#tabs").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) setTab(b.dataset.tab); });
$("#back-to-chat").addEventListener("click", () => setTab("chat"));
$("#timeline").addEventListener("click", (e) => {
  const xhsLink = e.target.closest("a[data-xhs-kw]");
  if (xhsLink && isMobileBrowser()) {
    e.preventDefault();
    const kw = xhsLink.dataset.xhsKw || "";
    const card = xhsLink.closest(".stop");
    if (kw && navigator.clipboard?.writeText) navigator.clipboard.writeText(kw).catch(() => {});
    let leftPage = false;
    const onHide = () => { if (document.hidden) leftPage = true; };
    document.addEventListener("visibilitychange", onHide, { once: true });
    // 手机浏览器访问小红书网页搜索会被直接 404，优先尝试唤起小红书 App 搜索页
    location.href = `xhsdiscover://search/result?keyword=${encodeURIComponent(kw)}`;
    setTimeout(() => {
      document.removeEventListener("visibilitychange", onHide);
      if (leftPage || !card) return;
      let box = card.querySelector(".xhs-fallback");
      if (!box) {
        box = document.createElement("div");
        box.className = "xhs-fallback";
        card.appendChild(box);
      }
      const webSearch = `https://m.baidu.com/s?word=${encodeURIComponent("小红书 " + kw)}`;
      box.innerHTML = `<span>未检测到小红书 App（已复制关键词「${esc(kw)}」）：</span>
        <a href="${esc(webSearch)}" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">网页搜小红书笔记</a>
        <button type="button" data-copy-kw="${esc(kw)}">再次复制关键词</button>`;
    }, 1200);
    return;
  }
  const copyBtn = e.target.closest("button[data-copy-kw]");
  if (copyBtn) {
    const kw = copyBtn.dataset.copyKw || "";
    if (kw && navigator.clipboard?.writeText) {
      navigator.clipboard.writeText(kw).then(() => { copyBtn.textContent = "已复制"; }).catch(() => {});
    }
    return;
  }
  const ab = e.target.closest("button[data-along-kw]");
  if (ab) {
    if (viewingGuide || !itinerary) return;
    const k = Number(ab.dataset.k), s = itinerary.stops[k];
    send(`去第${k + 1}站「${s.name}」的路上，顺路找找${ab.dataset.alongKw}`);
    return;
  }
  const ai = e.target.closest(".it[data-along]");
  if (ai && e.target.tagName !== "A") {
    const [k, j] = ai.dataset.along.split(":").map(Number);
    const list = Object.values(shown.stops[k].along || {}).flat();
    const p = list[j];
    if (p?.location && map) { map.setZoomAndCenter(17, lnglat(p.location)); }
    return;
  }
  const b = e.target.closest("button[data-act]");
  if (b) {
    if (viewingGuide || !itinerary) return;
    const s = itinerary.stops[b.dataset.i], n = Number(b.dataset.i) + 1;
    if (b.dataset.act === "edit") { openStopEdit(Number(b.dataset.i)); return; }
    if (b.dataset.act === "swap" && canChooseAlternative(s)) { openAlternatives(Number(b.dataset.i)); return; }
    const msg = isEn() ? {
      swap: `Swap stop ${n} "${s.name}" to another similar place nearby without delaying later stops.`,
      longer: `Stay 30 minutes longer at stop ${n} "${s.name}" and shift later stops.`,
      remove: `Remove stop ${n} "${s.name}" and keep everything else the same.`,
      "reserve-help": `Stop ${n} "${s.name}" is a popular restaurant (planned ${itinerary.date} ${s.start}). Please help me prepare a reservation guide in English: a booking script, how far ahead to book/queue, and the Amap phone number if available.`,
      "reserve-swap": `Stop ${n} "${s.name}" may be hard to book. Please swap it to a well-rated similar restaurant nearby that is easier to book without delaying later stops.`,
    }[b.dataset.act] : {
      swap: `把第${n}站「${s.name}」换成它附近的另一家同类的，别耽误后面的安排`,
      longer: `第${n}站「${s.name}」多待半小时，后面的顺延`,
      remove: `删掉第${n}站「${s.name}」，其它不变`,
      "reserve-help": `第${n}站「${s.name}」是热门餐厅（计划 ${itinerary.date} ${s.start} 到店），请帮我准备预约建议：包含预约话术、建议提前多久订座/取号，以及如果有登记电话也列给我。`,
      "reserve-swap": `第${n}站「${s.name}」可能不好预约，帮我在附近换一家同类型、评价不错且更好约到的餐厅，别耽误后面的安排。`,
    }[b.dataset.act];
    send(msg);
    return;
  }
  const card = e.target.closest(".stop");
  if (card && !e.target.closest("a,button,input,select")) {
    const index = Number(card.dataset.i);
    focusStop(index, false);
    if (!viewingGuide && canChooseAlternative(itinerary?.stops[index])) openAlternatives(index);
  }
});
$("#new-trip").addEventListener("click", async () => {
  if (busy) return;
  if (window.TGStopEdit?.cancel() === false) return;
  window.TGGuideImport?.reset();
  window.TGPlancheck?.reset();
  window.TGAlternatives?.invalidate();
  making("reset");
  localStorage.removeItem("tg_session"); sessionId = ""; location.href = "/";
});

window.sessionReady = (async () => {
  loadMap();
  const ok = await restore();
  if (!ok) {
    // 新访客或会话没了：先开好会话，顺便看看有没有记住的偏好（回头客会看到"欢迎回来"）
    try { await newSession(); await restore(); } catch { /* 智能体服务器没开时，发消息时会提示 */ }
  }
})();
