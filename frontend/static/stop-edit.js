// 单站对话的边界与确认界面；模型返回的是提案，确认成功才替换主时间表。
(() => {
  "use strict";
  let current = null;
  const node = (tag, text, cls) => {
    const el = document.createElement(tag);
    if (text) el.textContent = text;
    if (cls) el.className = cls;
    return el;
  };
  const canonical = value => JSON.stringify(value, function (key, item) {
    if (item && typeof item === "object" && !Array.isArray(item)) {
      return Object.keys(item).sort().reduce((out, name) => { out[name] = item[name]; return out; }, {});
    }
    return item;
  });
  const valid = s => current === s && (!s.ctx.isCurrent || s.ctx.isCurrent());
  async function post(path, body, signal) {
    const response = await fetch(path, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body), ...(signal ? {signal} : {})});
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const error = new Error(typeof data.detail === "string" ? data.detail : "暂时没能完成，请稍后再试。");
      error.status = response.status;
      error.pending = response.headers?.get("X-Trip-Conflict") === "replacement_pending";
      throw error;
    }
    return data;
  }
  function identity(s) { return {user_id: s.ctx.userId, session_id: s.ctx.sessionId}; }
  function message(s, text) { if (current === s) s.status.textContent = text; }
  function controls(s) {
    const locked = s.loading || s.running || s.applying;
    s.exit.disabled = locked || s.uncertain;
    if (s.confirm) s.confirm.disabled = locked || s.stale || s.uncertain;
    if (s.revise) s.revise.disabled = locked || s.uncertain;
    s.recover.disabled = locked;
    s.recover.hidden = !s.uncertain;
    if (s.dialogRecover) { s.dialogRecover.disabled = locked; s.dialogRecover.hidden = !s.uncertain; }
  }
  function closePreview(s) {
    s.dialog?.close(); s.dialog?.remove(); s.dialog = null;
    s.preview = null; s.confirm = null; s.revise = null; s.dialogRecover = null;
  }
  function cancel() {
    const s = current;
    if (!s) return true;
    if (s.running || s.applying) return false;
    if (s.uncertain) { message(s, "请先核对刚才修改的保存结果，再退出或开始其它行程。"); return false; }
    s.controller?.abort();
    if (s.loading) s.ctx.onBusy?.(false);
    closePreview(s);
    s.ctx.host.replaceChildren(); s.ctx.host.hidden = true;
    current = null;
    return true;
  }
  function banner(s) {
    const host = s.ctx.host;
    host.replaceChildren(); host.hidden = false;
    host.className = "stop-edit-bar";
    host.append(node("strong", `只编辑第 ${s.ctx.index + 1} 站 · ${s.ctx.itinerary.stops[s.ctx.index].name}`));
    host.append(node("p", "告诉我想换哪里、待多久或改什么备注。其他地点保留；需要改整天请先退出编辑。"));
    s.status = node("p", "正在核对当前行程…", "stop-edit-status"); s.status.setAttribute("role", "status");
    s.exit = node("button", "退出编辑", "ghost"); s.exit.type = "button"; s.exit.addEventListener("click", cancel);
    s.recover = node("button", "核对刚才的修改", "ghost"); s.recover.type = "button"; s.recover.addEventListener("click", () => apply(s, true));
    host.append(s.status, s.exit, s.recover); controls(s);
  }
  async function begin(ctx) {
    if (!cancel() || !ctx.host || !ctx.itinerary?.stops?.[ctx.index]) return false;
    const s = {ctx, loading: true, running: false, applying: false, uncertain: false, stale: false, token: "", controller: new AbortController()};
    current = s; banner(s); ctx.onBusy?.(true);
    try {
      const stop = ctx.itinerary.stops[ctx.index];
      const data = await post("/api/stops/edit-context", {...identity(s), itinerary_id: ctx.itinerary.id, stop_index: ctx.index, stop_id: stop.id, stop_name: stop.name}, s.controller.signal);
      if (!valid(s)) return false;
      if (!data.edit_token || data.stop_index !== ctx.index || canonical(data.itinerary) !== canonical(ctx.itinerary)) {
        s.stale = true; message(s, "行程已经变化，请刷新后重新点“编辑这一站”。"); return false;
      }
      s.token = data.edit_token;
      message(s, "只修改这一站；方案会先给你预览，确认前原行程不变。");
      ctx.onFocus?.();
      return true;
    } catch (error) {
      if (current !== s || error.name === "AbortError") return false;
      s.uncertain = !!error.pending;
      message(s, error.message || "暂时读不到行程，请退出后重新打开这一站。");
      return false;
    } finally {
      s.loading = false;
      if (current === s) { controls(s); ctx.onBusy?.(false); }
    }
  }
  function request() {
    const s = current;
    if (!s) return null;
    if (!valid(s) || !s.token || s.loading || s.running || s.applying || s.uncertain || s.stale) {
      message(s, s.uncertain ? "请先核对刚才修改的保存结果。" : "当前还不能编辑，请退出后重新打开这一站。"); return null;
    }
    return {edit_token: s.token};
  }
  function startRun(sent) {
    const s = current;
    if (!s || !valid(s) || sent?.edit_token !== s.token || !request()) return false;
    closePreview(s); s.running = true; controls(s); message(s, "正在为这一站准备方案，其他地点保持不变。"); return true;
  }
  function endRun(sent) {
    const s = current;
    if (!s || sent?.edit_token !== s.token) return;
    s.running = false; controls(s);
  }
  function explainExit() {
    if (current) message(current, "请先点“退出编辑”，再使用整天建议、快捷调整或其它入口。当前仍只编辑选中的这一站。");
  }
  function preview(data) {
    const s = current;
    if (!s || !valid(s) || data.edit_token !== s.token || data.stop_index !== s.ctx.index || !data.proposal_token || !data.itinerary?.stops?.[s.ctx.index]) return false;
    closePreview(s); s.preview = data; s.stale = false;
    const dialog = node("dialog", "", "stop-edit-dialog"); s.dialog = dialog;
    const title = node("h2", "这一站的修改预览"); title.id = "stop-edit-preview-title"; dialog.setAttribute("aria-labelledby", title.id);
    const old = s.ctx.itinerary.stops[s.ctx.index], updated = data.itinerary.stops[s.ctx.index];
    dialog.append(title, node("p", "还没有保存。只修改选中的这一站，后面时间可能顺延。"));
    dialog.append(node("p", `原来：${old.name} · 停留 ${old.stay_min} 分钟`));
    dialog.append(node("p", `改为：${updated.name} · 停留 ${updated.stay_min} 分钟`));
    dialog.append(node("p", `本站备注：${updated.note || "（无）"}`));
    dialog.append(node("p", `整天结束：${s.ctx.itinerary.end_time} → ${data.itinerary.end_time}`));
    const timeline = node("ol");
    for (const stop of data.itinerary.stops) timeline.append(node("li", `${stop.start}–${stop.end} ${stop.name}`));
    dialog.append(timeline);
    const warnings = node("div", "", "stop-edit-warnings");
    for (const warning of data.warnings || []) warnings.append(node("p", `提醒：${warning}`));
    dialog.append(warnings);
    s.confirm = node("button", "确认只修改这一站", "guide-primary"); s.confirm.type = "button"; s.confirm.addEventListener("click", () => apply(s, false));
    s.revise = node("button", "继续聊，暂不修改", "ghost"); s.revise.type = "button";
    s.revise.addEventListener("click", () => { if (!s.running && !s.applying && !s.uncertain) { closePreview(s); s.ctx.onFocus?.(); } });
    s.dialogRecover = node("button", "核对刚才的修改", "ghost"); s.dialogRecover.type = "button"; s.dialogRecover.addEventListener("click", () => apply(s, true));
    s.dialogStatus = node("p", "", "stop-edit-status"); s.dialogStatus.setAttribute("role", "status");
    dialog.append(s.dialogStatus, s.confirm, s.revise, s.dialogRecover);
    dialog.addEventListener("cancel", event => { event.preventDefault(); if (!s.running && !s.applying && !s.uncertain) closePreview(s); });
    document.body.append(dialog); controls(s); dialog.showModal();
    message(s, "修改方案已准备好，请先查看时间变化和提醒，再决定是否保存。");
    return true;
  }
  async function apply(s, reconcile) {
    if (!valid(s) || s.loading || s.running || s.applying || (!reconcile && (!s.preview || s.stale || s.uncertain))) return;
    s.applying = true; controls(s); s.ctx.onBusy?.(true);
    try {
      const data = await post(reconcile ? "/api/stops/replace-reconcile" : "/api/stops/replace-apply",
        {...identity(s), ...(!reconcile ? {proposal_token: s.preview.proposal_token} : {})});
      if (!data.itinerary || !Array.isArray(data.itinerary.stops)) throw new Error("保存结果还不能确认，请核对刚才的修改。");
      if (valid(s)) s.ctx.onApplied?.(data.itinerary, {reconciled: reconcile});
      s.applying = false; s.uncertain = false; cancel();
    } catch (error) {
      if (current !== s) return;
      s.uncertain = !!error.pending || !error.status || error.status >= 500;
      s.stale = error.status === 409 && !error.pending;
      const text = s.uncertain ? "保存结果尚未确认，请点“核对刚才的修改”；暂时不要继续改行程。" : error.message;
      message(s, text); if (s.dialogStatus) s.dialogStatus.textContent = text;
    } finally {
      s.applying = false; if (current === s) controls(s);
      // onApplied 会更换主行程对象，解锁不能再依赖 isCurrent。
      s.ctx.onBusy?.(false);
    }
  }
  window.TGStopEdit = {begin, active: () => !!current, cancel, request, startRun, endRun, preview, explainExit};
})();
