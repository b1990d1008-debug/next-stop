// 建议只投递给项目维护者。草稿和重试编号只保留在当前页面内存中。
(() => {
  "use strict";
  const CATEGORIES = ["功能建议", "遇到问题", "其它"];
  const RECEIVED = "建议已收到，仅项目维护者可查看。";
  const UNCERTAIN = "这次发送结果尚未确认，内容已保留。请重试发送；相同内容会沿用原编号，避免重复记录。";
  const TIMEOUT_MS = 15000;
  let active = null;
  const draft = {category: CATEGORIES[0], body: "", id: "", fingerprint: "", message: "", tone: "", uncertain: false};

  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function fingerprint(category, body) { return JSON.stringify([category, body.trim()]); }

  function newId() {
    if (typeof window.crypto?.randomUUID === "function") {
      const id = window.crypto.randomUUID();
      if (/^[A-Za-z0-9_-]{16,80}$/.test(id)) return id;
    }
    if (typeof window.crypto?.getRandomValues === "function") {
      const bytes = window.crypto.getRandomValues(new Uint8Array(24));
      return Array.from(bytes, value => value.toString(16).padStart(2, "0")).join("");
    }
    throw new Error("无法建立提交编号");
  }

  function showMessage(state, message, tone = "") {
    draft.message = message; draft.tone = tone;
    state.status.textContent = message;
    state.status.setAttribute("data-state", tone);
    state.status.setAttribute("role", tone === "error" ? "alert" : "status");
  }

  function capture(state, editing = false) {
    draft.category = state.category.value;
    draft.body = state.body.value;
    const changed = draft.id && fingerprint(draft.category, draft.body) !== draft.fingerprint;
    if (changed) {
      const wasUncertain = draft.uncertain;
      draft.id = ""; draft.fingerprint = ""; draft.uncertain = false;
      if (editing) showMessage(state, wasUncertain ? "修改后会作为一条新建议发送；刚才那条仍可能已收到。" : "");
    } else if (editing && !draft.uncertain) {
      showMessage(state, "");
    }
    const count = [...draft.body.trim()].length;
    state.counter.textContent = `${count} / 2000 字`;
    state.counter.setAttribute("data-over", count > 2000 ? "true" : "false");
    if (!state.busy) state.send.textContent = draft.id ? "重试发送" : "发送建议";
  }

  function close(state) {
    if (active !== state || state.closed) return false;
    if (state.busy) {
      showMessage(state, "正在发送，请等结果后再关闭。");
      return false;
    }
    capture(state);
    state.closed = true;
    active = null;
    if (state.dialog.open) state.dialog.close();
    state.dialog.remove();
    try { if (state.returnFocus?.isConnected !== false) state.returnFocus?.focus?.(); } catch { /* 原入口可能已移除。 */ }
    return true;
  }

  function setBusy(state, value) {
    state.busy = value;
    state.form.setAttribute("aria-busy", String(value));
    for (const node of [state.category, state.body, state.send, state.cancel]) node.disabled = value;
    state.send.textContent = value ? "正在发送…" : draft.id ? "重试发送" : "发送建议";
  }

  function errorMessage(status) {
    if (status === 400 || status === 422) return "建议暂未通过检查。请检查分类，填写 2 到 2000 字的普通文字后重试。";
    if (status === 409) return "这次提交编号发生冲突，内容已保留。请再发送一次。";
    if (status === 429) return "发送有点频繁，内容已保留，请稍后再试。";
    return UNCERTAIN;
  }

  async function submit(state) {
    if (active !== state || state.closed || state.busy) return;
    capture(state);
    const body = draft.body.trim(), category = draft.category;
    if (!CATEGORIES.includes(category) || [...body].length < 2 || [...body].length > 2000) {
      showMessage(state, "请选择分类，并填写 2 到 2000 字的建议。", "error");
      state.body.focus();
      return;
    }
    const signature = fingerprint(category, body);
    try {
      if (!draft.id || draft.fingerprint !== signature) draft.id = newId();
    } catch {
      showMessage(state, "浏览器暂时无法建立提交编号，内容已保留。请稍后再试。", "error");
      return;
    }
    draft.fingerprint = signature;
    const submissionId = draft.id, sequence = ++state.sequence;
    const controller = new AbortController();
    let timeout;
    setBusy(state, true);
    showMessage(state, "正在发送，请稍候…");
    try {
      const result = await Promise.race([
        (async () => {
          const response = await fetch("/api/suggestions", {
            method: "POST", headers: {"Content-Type": "application/json"}, credentials: "omit",
            cache: "no-store", referrerPolicy: "no-referrer", signal: controller.signal,
            body: JSON.stringify({submission_id: submissionId, category, body}),
          });
          if (!response.ok) {
            const error = new Error("请求未确认成功"); error.status = response.status; throw error;
          }
          const data = await response.json();
          if (!data || Array.isArray(data) || data.ok !== true) throw new Error("响应未确认成功");
          return data;
        })(),
        new Promise((resolve, reject) => {
          timeout = setTimeout(() => { controller.abort(); reject(new Error("发送结果待确认")); }, TIMEOUT_MS);
        }),
      ]);
      if (active !== state || state.closed || sequence !== state.sequence || result.ok !== true) return;
      capture(state);
      if (fingerprint(draft.category, draft.body) === signature) {
        draft.body = ""; state.body.value = "";
        draft.id = ""; draft.fingerprint = ""; draft.uncertain = false;
        capture(state);
        showMessage(state, RECEIVED, "success");
      } else {
        // 正常界面发送时不可编辑；仍保护脚本或输入法造成的字段变化。
        showMessage(state, RECEIVED + " 你刚修改的内容还未发送。", "success");
      }
    } catch (error) {
      if (active !== state || state.closed || sequence !== state.sequence) return;
      capture(state);
      const status = Number(error?.status);
      draft.uncertain = ![400, 409, 422, 429].includes(status);
      if (status === 409) { draft.id = ""; draft.fingerprint = ""; }
      const editedWhileSending = fingerprint(draft.category, draft.body) !== signature;
      showMessage(state, draft.uncertain && editedWhileSending
        ? "刚才发送的结果尚未确认。当前修改还未发送，再发送会作为一条新建议。"
        : errorMessage(status), "error");
    } finally {
      clearTimeout(timeout);
      if (active === state && !state.closed && sequence === state.sequence) setBusy(state, false);
    }
  }

  function open(returnFocus = document.activeElement) {
    if (active && !active.closed) {
      if (!active.dialog.open) active.dialog.showModal();
      (active.busy ? active.dialog : active.body).focus();
      return true;
    }
    const dialog = element("dialog", null, "suggestion-dialog");
    dialog.setAttribute("aria-labelledby", "suggestion-heading");
    dialog.setAttribute("aria-describedby", "suggestion-privacy");
    const heading = element("h2", "建议箱"); heading.id = "suggestion-heading";
    const intro = element("p", "仅项目维护者可查看，不会公开展示。无需填写姓名或联系方式。", "suggestion-intro"); intro.id = "suggestion-privacy";
    const form = element("form", null, "suggestion-form"); form.noValidate = true;
    const categoryLabel = element("label", "建议类型", "suggestion-field"), category = element("select");
    category.setAttribute("aria-label", "建议类型");
    for (const value of CATEGORIES) { const option = element("option", value); option.value = value; category.append(option); }
    category.value = draft.category; categoryLabel.append(category);
    const bodyLabel = element("label", "想告诉我们什么？", "suggestion-field"), body = element("textarea");
    body.rows = 7; body.maxLength = 4000; // 最多 2000 个 Unicode 字符；emoji 可能占两个 UTF-16 单元。
    body.placeholder = "希望增加的功能，或刚才遇到的问题…";
    body.setAttribute("aria-label", "建议内容"); body.value = draft.body; bodyLabel.append(body);
    const counter = element("p", "", "suggestion-counter");
    const status = element("p", "", "suggestion-status"); status.setAttribute("aria-live", "polite");
    const note = element("p", "关闭后仍保留本页草稿；刷新页面后会清空。", "suggestion-note");
    const actions = element("div", null, "suggestion-actions"), cancel = element("button", "取消", "suggestion-secondary"), send = element("button", "发送建议", "suggestion-primary");
    cancel.type = "button"; send.type = "submit"; actions.append(cancel, send);
    form.append(categoryLabel, bodyLabel, counter, status, note, actions); dialog.append(heading, intro, form);
    const state = {dialog, form, category, body, counter, status, cancel, send, returnFocus, busy: false, closed: false, sequence: 0};
    active = state;
    const edited = () => { if (active === state && !state.closed) capture(state, true); };
    category.addEventListener("change", edited);
    body.addEventListener("input", edited);
    form.addEventListener("submit", event => { event.preventDefault(); return submit(state); });
    cancel.addEventListener("click", () => close(state));
    dialog.addEventListener("cancel", event => { event.preventDefault(); close(state); });
    dialog.addEventListener("close", () => {
      if (state.closed) return;
      if (state.busy) {
        if (!dialog.open) dialog.showModal();
        showMessage(state, "正在发送，请等结果后再关闭。");
      } else close(state);
    });
    document.body.appendChild(dialog);
    capture(state);
    showMessage(state, draft.message, draft.tone);
    dialog.showModal(); body.focus();
    return true;
  }

  document.addEventListener("click", event => {
    const trigger = event.target?.closest?.("[data-suggestions]");
    if (!trigger || trigger.disabled || trigger.getAttribute?.("aria-disabled") === "true") return;
    event.preventDefault(); open(trigger);
  });
  window.TGSuggestions = {open};
})();
