/* 规划控：原清单只存给后台，聊天仅接收编号；迟到的保存结果不能替用户发起另一轮。 */
(() => {
  let ui = null, blocked = false, active = null, handingOff = null, version = 0, report = null;
  let hooks = {getContext: () => null, ready: () => Promise.resolve(), canStart: () => true, send: null};
  const kept = new Set();
  const node = (tag, text, className = "") => {
    const el = document.createElement(tag);
    if (text != null) el.textContent = text;
    if (className) el.className = className;
    return el;
  };
  const button = (text, className = "") => {
    const el = node("button", text, className); el.type = "button"; return el;
  };
  const localDate = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const today = () => {
    const parts = new Intl.DateTimeFormat("en-CA", {timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit"}).formatToParts(new Date());
    const get = type => parts.find(p => p.type === type).value;
    return `${get("year")}-${get("month")}-${get("day")}`;
  };
  const context = () => hooks.getContext?.() || {};
  const sameContext = (before, after, allowCreated = false) => before.userId === after.userId &&
    (before.sessionId === after.sessionId || (allowCreated && !before.sessionId)) && before.itinerary === after.itinerary;
  const draftId = value => typeof value === "string" && /^p[A-Za-z0-9_-]{1,79}$/.test(value);
  function askedDiffers(asked, name) {
    if (typeof asked !== "string" || !asked.trim()) return false;
    let place = asked.trim();
    const match = /^([0-9]{1,2})[:：]([0-9]{2})(?=\s|[^0-9])(.+)$/.exec(place);
    if (match && Number(match[1]) < 24 && Number(match[2]) < 60 && match[3].trim()) place = match[3].trim();
    return place !== String(name || "").trim();
  }
  function reason() {
    if (blocked) return "正在处理当前行程，请稍后再体检清单。";
    const result = hooks.canStart?.();
    return result === true ? "" : typeof result === "string" ? result : "请先完成当前操作，再体检清单。";
  }
  function assertReady() {
    const message = reason(); if (message) throw new Error(message);
    const current = context();
    if (!current.userId || !current.sessionId || typeof hooks.send !== "function") throw new Error("聊天还没准备好，请稍后再试。草稿会保留。");
    return current;
  }
  function sync() {
    document.querySelectorAll("[data-plancheck]").forEach(el => { el.disabled = blocked || Boolean(active) || Boolean(handingOff); });
    if (ui) {
      ui.submit.disabled = blocked || Boolean(active) || Boolean(handingOff);
      ui.submit.textContent = active ? "正在保存清单…" : handingOff ? "正在交给下一站…" : "开始体检";
      for (const name of ["city", "date", "time", "start", "lines", "reorder"]) ui[name].disabled = Boolean(active) || Boolean(handingOff);
    }
    if (report) for (const action of report.actions) action.disabled = blocked || Boolean(active) || Boolean(handingOff) || report.readonly;
  }
  function cancelPending(message = "") {
    version++;
    if (active) { active.controller.abort(); active = null; if (ui && message) ui.error.textContent = message; }
    handingOff = null;
    sync();
  }
  function setBusy(value) {
    blocked = Boolean(value);
    if (blocked && (active || handingOff)) cancelPending("当前行程正在处理，旧请求已停止交接。草稿还在，请稍后重新确认。");
    sync();
  }
  function close() {
    cancelPending();
    if (ui?.dialog.open) ui.dialog.close();
  }
  function invalidate() {
    close();
    report = null;
    const host = document.querySelector("#plan-report");
    if (host) { host.replaceChildren(); host.hidden = true; }
  }
  function reset() {
    invalidate();
    if (ui) { ui.dialog.remove(); ui = null; }
    sync();
  }
  function textField(value, min, max, label) {
    const text = String(value || "").trim(), length = [...text].length;
    if (length < min || length > max) throw new Error(`${label}请填 ${min} 到 ${max} 个字。`);
    if (/[\u0000-\u001f\u007f]/.test(text)) throw new Error(`${label}不能包含换行或控制字符。`);
    return text;
  }
  function payload() {
    const city = textField(ui.city.value, 1, 10, "城市"), start = textField(ui.start.value, 1, 30, "出发点");
    const date = ui.date.value, time = ui.time.value, parsed = new Date(date + "T12:00:00Z");
    if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || !Number.isFinite(parsed.getTime()) || parsed.toISOString().slice(0, 10) !== date || date < today()) {
      throw new Error("日期请选择今天或之后的有效日期。");
    }
    if (!/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(time)) throw new Error("出发时间请填有效的 HH:MM，例如 10:00。");
    const lines = ui.lines.value.split(/\r?\n/).map(line => line.trim()).filter(Boolean);
    if (lines.length < 2 || lines.length > 12) throw new Error("清单要写 2 到 12 个地方，每行一个。");
    lines.forEach((line, i) => textField(line, 1, 40, `清单第 ${i + 1} 行`));
    return {city, date, start_time: time, start_point: start, lines, allow_reorder: Boolean(ui.reorder.checked)};
  }
  function apiError(data, status) {
    if (typeof data?.detail === "string" && /[\u3400-\u9fff]/.test(data.detail)) return data.detail;
    if (Array.isArray(data?.detail)) {
      const names = {city: "城市", date: "日期", start_time: "出发时间", start_point: "出发点", lines: "地点清单", allow_reorder: "顺序选项", user_id: "浏览器身份", session_id: "当前会话"};
      const field = data.detail.flatMap(item => item?.loc || []).find(key => names[key]);
      return `${names[field] || "清单内容"}不符合要求，请检查后再试。`;
    }
    return status === 429 ? "清单提交得有点频繁，请稍后再试。" : "清单暂时没存好，请稍后再试。草稿已保留。";
  }
  async function submit(event) {
    event.preventDefault();
    if (active || handingOff) return;
    const state = ui;
    state.error.textContent = "";
    let run;
    try {
      const message = reason(); if (message) throw new Error(message);
      const values = payload(), before = context();
      run = {version: ++version, controller: new AbortController(), state}; active = run; sync();
      await hooks.ready();
      if (active !== run || run.version !== version || ui !== state || !state.dialog.open) return;
      const current = assertReady();
      if (!sameContext(before, current, true)) throw new Error("行程或会话已经变化，草稿还在，请重新确认后再提交。");
      // 等待会话后再固定身份；清单原文不经过模型，也不在网址里传播。
      run.context = current;
      const response = await fetch("/api/plans", {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({...values, user_id: current.userId, session_id: current.sessionId}), signal: run.controller.signal});
      if (active !== run || run.version !== version || !state.dialog.open) return;
      const result = await response.json().catch(() => ({}));
      if (active !== run || run.version !== version || !state.dialog.open) return;
      if (!response.ok) throw new Error(apiError(result, response.status));
      if (!draftId(result?.draft_id)) throw new Error("后台没有返回有效的清单编号，请稍后重试。草稿已保留。");
      if (!sameContext(current, assertReady())) throw new Error("行程或会话已经变化，已保存的旧清单不会自动发送。请重新确认。");
      active = null; handingOff = run; state.dialog.close(); sync();
      await hooks.send(`体检我的清单（清单编号 ${result.draft_id}）`);
      // 聊天是否完成由主页面展示，这里不把成功存清单称为体检通过。
    } catch (error) {
      if ((!run || run.version === version) && ui === state) {
        state.error.textContent = /[\u3400-\u9fff]/.test(error?.message || "") ? error.message : "清单暂时没交接成功，草稿已保留，请再试一次。";
        if (run?.context && sameContext(run.context, context()) && !state.dialog.open) state.dialog.showModal();
      }
    } finally {
      if (active === run) active = null;
      if (handingOff === run) handingOff = null;
      sync();
    }
  }
  function makeUI() {
    const dialog = node("dialog", null, "plancheck-dialog"); dialog.id = "plancheck-dialog"; dialog.setAttribute("aria-labelledby", "plancheck-title");
    const panel = node("div", null, "plancheck-panel"), header = node("div", null, "plancheck-header");
    const title = node("h2", "我来定，你来算"); title.id = "plancheck-title";
    const dismiss = button("关闭", "plancheck-close"); dismiss.addEventListener("click", close); header.append(title, dismiss);
    panel.append(node("p", "我的地点清单", "plancheck-eyebrow"), header,
      node("p", "你定去哪，我来算时间和路线。未明确同意，不替换、删除或增加清单里的地点。", "plancheck-intro"));
    const form = node("form"); form.noValidate = true;
    const field = (parent, labelText, id, tag = "input", attributes = {}) => {
      const label = node("label", labelText, "plancheck-field"), input = node(tag); input.id = "plancheck-" + id;
      for (const [key, value] of Object.entries(attributes)) input.setAttribute(key, String(value));
      label.append(input); parent.append(label); return input;
    };
    const grid = node("div", null, "plancheck-grid"); form.append(grid);
    const city = field(grid, "城市", "city", "input", {type: "text", maxlength: 10, required: ""});
    try { city.value = window.TGGuides?.city?.() || (localStorage.getItem("tg_city") || "").trim().replace(/市$/, "").slice(0, 10) || "上海"; }
    catch { city.value = "上海"; }
    const date = field(grid, "日期", "date", "input", {type: "date", min: today(), required: ""});
    const now = new Date(), selected = new Date(now); if (now.getHours() >= 14) selected.setDate(selected.getDate() + 1);
    date.value = localDate(selected);
    const time = field(grid, "出发时间", "time", "input", {type: "time", required: ""}); time.value = "10:00";
    const start = field(grid, "出发点", "start", "input", {type: "text", maxlength: 30, required: "", placeholder: "酒店、地铁站，或任何一个地点"});
    const lines = field(form, "想去的地方 · 每行一个，按你想去的顺序", "lines", "textarea", {rows: 8, placeholder: "一行写一个地方，按你想去的顺序。\n想固定时间就写在前面，比如：\n12:00 人和馆"});
    const check = node("label", null, "plancheck-check"), reorder = node("input"); reorder.type = "checkbox"; reorder.id = "plancheck-reorder"; reorder.checked = false;
    check.append(reorder, node("span", "顺序可以帮我调，怎么省时间怎么来")); form.append(check);
    form.append(node("p", "写 2–12 行，每行最多 40 字。先保存清单，再由下一站核对地点、路线和营业时间；有疑问会在报告里说明。", "plancheck-note"));
    const error = node("p", "", "plancheck-error"); error.id = "plancheck-error"; error.setAttribute("role", "alert");
    const startButton = button("开始体检", "plancheck-primary"); startButton.type = "submit";
    form.append(error, startButton); panel.append(form); dialog.append(panel); document.body.append(dialog);
    form.addEventListener("submit", submit);
    dialog.addEventListener("cancel", () => cancelPending());
    dialog.addEventListener("close", () => { if (active && !dialog.open) cancelPending(); });
    return {dialog, form, city, date, time, start, lines, reorder, error, submit: startButton};
  }
  function open() {
    if (active || handingOff) return false;
    if (!ui) ui = makeUI();
    const message = reason(); ui.error.textContent = message; ui.date.min = today();
    if (!ui.dialog.open) ui.dialog.showModal();
    sync();
    const isNarrow = Boolean(window.matchMedia?.("(max-width: 680px)")?.matches);
    if (!message && !isNarrow) ui.lines.focus();
    return !message;
  }
  function keepKey(id, current) { return `tg_plan_kept:${current.userId || ""}:${current.sessionId || ""}:${id}`; }
  function isKept(key) {
    if (kept.has(key)) return true;
    try { return sessionStorage.getItem(key) === "1"; } catch { return false; }
  }
  function addFindings(host, rows) {
    if (!Array.isArray(rows) || !rows.length) return;
    const details = node("details", null, "plancheck-found"), summary = node("summary", "核对你写的地点与实际找到的地点"); details.append(summary);
    const list = node("ul");
    for (const row of rows) {
      if (!row || typeof row.asked !== "string") continue;
      const item = node("li"); item.append(node("p", `你写的：${row.asked}`), node("p", `实际找到：${typeof row.found === "string" ? row.found : "未核实"}`));
      if (typeof row.address === "string" && row.address) item.append(node("p", row.address, "plancheck-note")); list.append(item);
    }
    details.append(list); host.append(details);
  }
  function drawReport(result, itinerary, readonly) {
    const host = document.querySelector("#plan-report");
    report = {itinerary, readonly: Boolean(readonly), actions: [], context: context()};
    if (!host) return;
    host.replaceChildren(); host.hidden = !result;
    if (!result) return;
    const state = report, problems = Array.isArray(result.problems) ? result.problems.filter(x => typeof x === "string" && x) : [];
    const failed = typeof result.error === "string" && Boolean(result.error);
    host.className = `plancheck-report ${failed || problems.length ? "plancheck-report-warning" : "plancheck-report-ok"}`;
    host.setAttribute("aria-live", "polite");
    let title = problems.length ? `体检发现 ${problems.length} 个问题` : "体检结果";
    if (failed) title = "清单暂时无法完整排程";
    else if (!problems.length && Number.isFinite(itinerary?.total_travel_min) && itinerary.total_travel_min >= 0) title = `✅ 体检通过：照你的安排走得通，路上一共 ${itinerary.total_travel_min} 分钟。`;
    host.append(node("h3", title));
    if (failed) {
      host.append(node("p", result.error), node("p", "原行程未改。请按提示修改清单，再重新体检。", "plancheck-note"));
      if (!readonly) {
        const edit = button("回到清单修改", "plancheck-secondary");
        edit.addEventListener("click", () => { if (report === state && sameContext(state.context, context()) && !reason()) open(); });
        state.actions.push(edit); host.append(edit);
      }
    }
    if (problems.length) { const list = node("ul"); problems.forEach(problem => list.append(node("li", problem))); host.append(list); }
    addFindings(host, result.asked_vs_found);
    const suggestion = result.suggestion;
    if (failed || !suggestion || !Array.isArray(suggestion.order) || !suggestion.order.every(x => typeof x === "string") || !Number.isFinite(suggestion.saves_min)) { sync(); return; }
    const key = keepKey(result.draft_id, state.context);
    if (isKept(key) && !readonly) return;
    const row = node("div", null, "plancheck-suggestion");
    row.append(node("p", `💡 调一下顺序能少走 ${suggestion.saves_min} 分钟：${suggestion.order.join(" → ")}`));
    if (readonly) { row.append(node("p", "这是参考行程的报告，不能用它修改你的清单。", "plancheck-note")); host.append(row); return; }
    if (!itinerary || !draftId(result.draft_id)) { host.append(row); return; }
    const adopt = button("采用这个顺序", "plancheck-primary"), keep = button("保持我的顺序", "plancheck-secondary"), error = node("p", "", "plancheck-error"); error.setAttribute("role", "alert");
    state.actions.push(adopt, keep);
    const valid = () => report === state && !state.readonly && sameContext(state.context, context()) && context().itinerary === itinerary;
    adopt.addEventListener("click", async () => {
      if (handingOff || active) return;
      const run = version, handoff = {};
      try {
        error.textContent = "";
        if (!valid()) throw new Error("当前行程已经变化，请查看最新体检报告。");
        assertReady(); handingOff = handoff; sync();
        await hooks.ready();
        if (run !== version || !valid()) return;
        assertReady();
        await hooks.send(`采用省时顺序（清单编号 ${result.draft_id}）`);
      } catch (e) { if (report === state) error.textContent = /[\u3400-\u9fff]/.test(e?.message || "") ? e.message : "暂时没交接成功，请再试一次。"; }
      finally { if (handingOff === handoff) handingOff = null; sync(); }
    });
    keep.addEventListener("click", () => {
      if (blocked || handingOff || active || !valid() || reason()) return;
      kept.add(key); try { sessionStorage.setItem(key, "1"); } catch { /* 禁止存储时，本页仍记住选择。 */ }
      row.remove();
    });
    row.append(adopt, keep, error); host.append(row); sync();
  }
  function render(itinerary, {readonly = false} = {}) {
    if (report && (report.itinerary !== itinerary || report.readonly !== Boolean(readonly))) cancelPending();
    drawReport(itinerary?.plan_check || null, itinerary, readonly);
  }
  function renderResult(result, {readonly = false} = {}) { drawReport(result, null, readonly); }
  function configure(options = {}) {
    for (const key of ["getContext", "ready", "canStart", "send"]) if (typeof options[key] === "function") hooks[key] = options[key];
  }
  document.addEventListener("click", event => { if (event.target.closest("[data-plancheck]")) open(); });
  window.TGPlancheck = {open, close, render, renderResult, askedDiffers, setBusy, invalidate, reset, configure};
})();
