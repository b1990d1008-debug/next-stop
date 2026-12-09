/* 比较页只展示后台计数；断线时不能自行编造一份 done 成绩。 */
const $ = selector => document.querySelector(selector);
const SPEEDS = ["fast", "fine"];
const LABEL = {fast: "⚡ 快排", fine: "🎯 精排"};
const PRESETS = [
  ["p1", "周末下午", "这周六下午 1 点从人民广场出发，想喝咖啡、逛一个展、晚饭吃本帮菜，晚上 8 点前结束，直接排"],
  ["p2", "科技周一天", "11月21号上午在国家会展中心逛科技周，对 AI Agent 感兴趣，下午去附近吃饭喝咖啡，傍晚结束，直接排"],
  ["p3", "带爸妈", "明天上午 10 点从静安寺出发，带爸妈轻松逛半天，少走路，午饭吃清淡点，直接排"],
];
const state = {promptKey: "custom", running: false, models: {}, sides: {}};
const text = (node, value) => { node.textContent = value == null ? "" : String(value); };
const fmt = value => value == null ? "—" : `${Number(value).toFixed(1)} 秒`;
const metric = value => value == null ? "—" : String(value);
function element(tag, value, className = "") {
  const node = document.createElement(tag);
  text(node, value);
  node.className = className;
  return node;
}
async function requireOk(response) {
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(body.detail || `请求失败（${response.status}）`);
  }
  return response;
}
function setBusy(busy) {
  state.running = busy;
  $("#start").disabled = busy;
  $("#prompt").disabled = busy;
  document.querySelectorAll(".preset").forEach(button => { button.disabled = busy; });
  text($("#start"), busy ? "正在比…" : "开始比一比");
}
function renderPresets() {
  PRESETS.forEach(([key, label, prompt]) => {
    const button = element("button", label, "preset");
    button.type = "button";
    button.addEventListener("click", () => {
      if (state.running) return;
      $("#prompt").value = prompt;
      state.promptKey = key;
      document.querySelectorAll(".preset").forEach(b => b.classList.toggle("on", b === button));
    });
    $("#presets").append(button);
  });
  $("#prompt").addEventListener("input", () => {
    if (state.running) return;
    state.promptKey = "custom";
    document.querySelectorAll(".preset").forEach(button => button.classList.remove("on"));
  });
}
function renderClock(side) {
  const until = side.stoppedAt ?? performance.now();
  text($(`#clock-${side.speed}`), `${((until - side.started) / 1000).toFixed(1)} 秒`);
}
function stopClock(side) {
  side.stoppedAt ??= performance.now();
  if (side.timer != null) clearInterval(side.timer);
  side.timer = null;
  renderClock(side);
}
function renderSide(side) {
  const speed = side.speed;
  renderClock(side);
  text($(`#count-${speed}`), `已经动手 ${side.count} 次`);
  $(`#statuses-${speed}`).replaceChildren(...side.statuses.map(value => element("div", value, "status-item")));
  const result = $(`#result-${speed}`);
  result.replaceChildren();
  const failed = Boolean(side.failed || side.error || side.done?.ok === false);
  result.classList.toggle("failed", failed);
  $(`#clock-${speed}`).classList.toggle("ready", Boolean(side.itinerary) && !failed);
  if (failed) {
    result.append(element("div", "这一次没排出来"));
    if (side.error) result.append(element("small", side.error));
  } else if (side.itinerary) {
    const stops = side.itinerary.stops || [];
    result.append(element("div", "行程", "result-title"));
    stops.forEach(stop => result.append(element("div",
      `${stop.start || "—"}–${stop.end || "—"} ${stop.icon || "📍"} ${stop.name || ""}${stop.warnings?.length ? " ⚠️" : ""}`, "stop")));
    result.append(element("div", `${stops.length} 站 · 路上 ${side.itinerary.total_travel_min ?? "—"} 分钟`, "result-foot"));
  }
  text($(`#answer-${speed}`), side.text);
  text($(`#found-${speed}`), side.itinerary && !failed ? "出行程" : "");
  text($(`#model-${speed}`), side.done?.model || state.models[speed] || "—");
}
function processMessage(side, message) {
  if (message.type === "status") {
    side.count++;
    side.statuses.push(message.text || "");
    side.statuses = side.statuses.slice(-4);
  } else if (message.type === "itinerary") {
    // 秒表只定格一次，但精排之后修订的行程仍要刷新到页面。
    stopClock(side);
    side.itinerary = message.data || {};
  } else if (message.type === "text" && !message.partial) {
    side.text = (message.text || "").trim().split(/\n\s*\n/).filter(Boolean).at(-1) || "";
  } else if (message.type === "error") {
    side.error = message.text || "";
    side.failed = true;
    stopClock(side);
  } else if (message.type === "session_lost") {
    side.error = "会话已失效，请重新开始";
    side.sessionLost = true;
    stopClock(side);
  } else if (message.type === "done") {
    side.done = message;
    stopClock(side);
  }
  renderSide(side);
}
async function readSse(response, side) {
  await requireOk(response);
  if (!response.body) throw new Error("没有收到回复，请重新开始");
  const reader = response.body.getReader(), decoder = new TextDecoder();
  let buffer = "";
  function consume() {
    let match;
    while ((match = /\r?\n\r?\n/.exec(buffer))) {
      const block = buffer.slice(0, match.index);
      buffer = buffer.slice(match.index + match[0].length);
      const data = block.split(/\r?\n/).filter(line => line.startsWith("data:")).map(line => line.slice(5)).join("\n");
      if (data) processMessage(side, JSON.parse(data));
      if (side.done || side.sessionLost) break;
    }
  }
  try {
    for (;;) {
      const {value, done} = await reader.read();
      buffer += decoder.decode(value, {stream: !done});
      // 最后一条即使没带空行，也不能把真实的 done 丢掉。
      if (done && buffer.trim()) buffer += "\n\n";
      consume();
      if (done || side.done || side.sessionLost) break;
    }
  } finally {
    if (side.done || side.sessionLost) await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
  if (!side.done && !side.sessionLost) throw new Error(side.error || "连接提前结束，没有收到完成结果");
}
async function sendSide(speed, pair, prompt, promptKey) {
  const side = state.sides[speed];
  try {
    const response = await fetch("/api/chat", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({...pair.sides[speed], message: prompt, speed, pair_id: pair.pair_id, prompt_key: promptKey}),
    });
    await readSse(response, side);
  } catch (error) {
    side.error = error instanceof TypeError ? "网络断了一下，请重新开始" : error.message || "连接失败，请重新开始";
  } finally {
    stopClock(side);
    renderSide(side);
  }
}
function tableAt(host, rows) {
  const table = element("table", ""), head = element("tr", "");
  ["项目", LABEL.fast, LABEL.fine].forEach(value => head.append(element("th", value)));
  table.append(head);
  rows.forEach(values => {
    const row = element("tr", "");
    values.forEach(value => row.append(element("td", value)));
    table.append(row);
  });
  host.replaceChildren(table);
}
function comparison() {
  const fast = state.sides.fast.done, fine = state.sides.fine.done;
  if (!fast || !fine) return;
  let headline;
  if (fast.ok && fine.ok) {
    const a = fast.itinerary_seconds, b = fine.itinerary_seconds;
    headline = a == null || b == null ? "两边都排出来了，时间数据暂缺"
      : a < b ? `⚡ 快排先出行程，快了 ${(b - a).toFixed(1)} 秒`
      : a > b ? `这一次 🎯 精排反而先出，快了 ${(a - b).toFixed(1)} 秒`
      : "这一次两边出行程用时相同（按 0.1 秒计）";
  } else if (fast.ok || fine.ok) {
    headline = `这一次只有 ${fast.ok ? LABEL.fast : LABEL.fine} 排出来了`;
  } else headline = "这一次两边都没排出来，换道题再试";
  text($("#comparison-headline"), headline);
  tableAt($("#comparison-table"), [
    ["出行程用时", fmt(fast.itinerary_seconds), fmt(fine.itinerary_seconds)],
    ["全部说完用时", fmt(fast.seconds), fmt(fine.seconds)],
    ...[["动手几次（调工具）", "tool_calls"], ["其中查地点 / 活动", "searches"],
      ["排了几站", "stops"], ["顺路推荐几家", "along"], ["⚠️ 提醒几条", "warnings"]]
      .map(([label, key]) => [label, metric(fast[key]), metric(fine[key])]),
  ]);
  $("#comparison").hidden = false;
}
function renderSummary(summary) {
  const pairs = summary.pairs || 0, fast = summary.fast, fine = summary.fine;
  text($("#summary-title"), pairs < 3 ? "累计成绩" : `到现在比了 ${pairs} 场`);
  text($("#summary-note"), pairs < 3 ? `比满 3 场，这里会出现累计成绩（现在 ${pairs} 场）。` : "");
  if (pairs < 3) { $("#summary-table").replaceChildren(); return; }
  tableAt($("#summary-table"), [
    ["模型", fast.model, fine.model],
    ["出行程用时（中位数）", fmt(fast.median_seconds), fmt(fine.median_seconds)],
    ...[["平均查几次", "avg_searches"], ["平均排几站", "avg_stops"],
      ["平均顺路推荐", "avg_along"], ["平均 ⚠️ 提醒", "avg_warnings"]]
      .map(([label, key]) => [label, metric(fast[key]), metric(fine[key])]),
    ["成功率", `${fast.ok}/${fast.runs}`, `${fine.ok}/${fine.runs}`],
  ]);
}
let summaryRequest = 0;
async function loadSummary() {
  const request = ++summaryRequest;
  try {
    const summary = await (await requireOk(await fetch("/api/compare/summary"))).json();
    // 上一场的慢请求可能最后才返回，只采用最新一次刷新的结果。
    if (request === summaryRequest) renderSummary(summary);
  } catch {
    if (request === summaryRequest) text($("#summary-note"), "累计成绩暂时没加载出来，请刷新再试。");
  }
}
async function startDuel() {
  if (state.running) return;
  const prompt = $("#prompt").value.trim(), promptKey = state.promptKey;
  text($("#form-error"), "");
  if (!prompt) { text($("#form-error"), "先出一道题，再开始比一比"); return; }
  if ([...prompt].length > 200) { text($("#form-error"), "题目最多 200 字"); return; }
  setBusy(true);
  $("#comparison").hidden = true;
  const started = performance.now();
  SPEEDS.forEach(speed => {
    const side = {speed, started, stoppedAt: null, count: 0, statuses: [], text: "", error: "", itinerary: null, done: null};
    state.sides[speed] = side;
    renderSide(side);
    side.timer = setInterval(() => renderClock(side), 100);
  });
  try {
    const response = await requireOk(await fetch("/api/compare/start", {
      method: "POST", headers: {"Content-Type": "application/json"}, body: "{}",
    }));
    const pair = await response.json();
    await Promise.all(SPEEDS.map(speed => sendSide(speed, pair, prompt, promptKey)));
    comparison();
  } catch (error) {
    text($("#form-error"), error instanceof TypeError ? "网络断了一下，请重新开始" : error.message || "开始失败，请再试一次");
  } finally {
    SPEEDS.forEach(speed => stopClock(state.sides[speed]));
    // 成绩刷新不影响下一场的操作；不在刷新期间再扣住按钮。
    const summary = loadSummary();
    setBusy(false);
    await summary;
  }
}
renderPresets();
$("#start").addEventListener("click", startDuel);
loadSummary();
fetch("/api/config").then(requireOk).then(cfg => cfg.json()).then(cfg => {
  (cfg.speeds || []).forEach(item => {
    if (!SPEEDS.includes(item.key)) return;
    state.models[item.key] = item.model;
    // 配置可能迟到，不能覆盖刚收到的真实模型名。
    if (!state.sides[item.key]?.done) text($(`#model-${item.key}`), item.model);
  });
  if (!cfg.speeds?.length) text($("#form-error"), "没有开启快排 / 精排");
}).catch(() => {
  if (!state.running) text($("#form-error"), "模型信息暂时没加载出来，请刷新再试。");
});
