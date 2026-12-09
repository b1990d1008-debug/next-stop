/* 旅行画布只随真实结果展开；镜头与光轨是呈现方式，不代表额外的工具进度。 */
(() => {
  const MAX_RECORDS = 32;
  const LABELS = {
    get_current_time: "看时间", update_trip_request: "整理需求", get_weather: "查天气",
    search_places: "找地点", find_events: "找活动", plan_route: "算路线",
    save_itinerary: "排行程", find_along_route: "找顺路小店", use_guide: "参考攻略", check_plan: "体检清单",
    remember_preferences: "保存偏好", forget_preferences: "清除偏好",
  };
  const STATES = {running: "正在处理", success: "已返回", empty: "暂无结果", warning: "有提醒", error: "未成功", unknown: "未收到返回"};
  const media = typeof window.matchMedia === "function" ? window.matchMedia("(prefers-reduced-motion: reduce)") : null;
  let shell = null, ui = null, run = null, serial = 0, motion = true, expanded = true, viewVisible = true;

  function node(tag, text, cls) {
    const el = document.createElement(tag);
    if (text != null) el.textContent = text;
    if (cls) el.className = cls;
    return el;
  }
  const safeText = (value, max = 180) => typeof value === "string" ? value.replace(/[\u0000-\u001f\u007f]/g, " ").slice(0, max) : "";
  const label = tool => LABELS[tool] || "处理资料";
  const keyOf = ev => typeof ev.call_id === "string" && ev.call_id ? `${ev.tool || ""}\u0000${ev.call_id}` : null;
  function button(text, cls, callback) {
    const b = node("button", text, cls); b.type = "button"; b.addEventListener("click", callback); return b;
  }
  function animateAllowed() { return viewVisible && motion && !media?.matches && !document.hidden && expanded && !!run && !run.error && !run.sessionLost && (run.active || run.completed); }
  function syncMotion() {
    if (!shell) return;
    shell.classList.toggle("making-still", !animateAllowed());
    if (!animateAllowed()) {
      // 中断或主动关闭后不补播旧动画；没有定时器会在下一轮回写旧界面。
      [...ui.stops.children, ...ui.activity.children].forEach(el => {
        el.classList.remove("is-arriving"); el.classList.remove("is-revised"); el.classList.remove("is-new");
      });
      ui.paper.classList.remove("is-camera");
    }
    ui.motion.textContent = motion ? "关闭动效" : "开启动效";
    ui.motion.setAttribute("aria-pressed", String(motion));
  }
  function mount(container) {
    const next = container || document.getElementById("making-studio");
    if (!next) return false;
    if (shell === next && ui) return true;
    if (shell) { shell.replaceChildren(); shell.hidden = true; }
    shell = next;
    shell.classList.add("making-studio");
    const header = node("div", null, "making-header"), title = node("div");
    title.append(node("span", "下一站 · 旅行画布", "making-eyebrow"));
    const heading = node("h2", "正在接住你的想法…", "making-title");
    title.append(heading);
    const actions = node("div", null, "making-actions");
    const motionButton = button("关闭动效", "making-control", () => { motion = !motion; syncMotion(); });
    const collapse = button("收起过程", "making-control", () => {
      expanded = !expanded; body.hidden = !expanded;
      collapse.textContent = expanded ? "收起过程" : "展开过程";
      collapse.setAttribute("aria-expanded", String(expanded)); syncMotion();
    });
    collapse.setAttribute("aria-expanded", String(expanded));
    actions.append(motionButton, collapse); header.append(title, actions);
    const body = node("div", null, "making-body");
    const board = node("div", null, "making-board");
    const caption = node("p", "每一束光，都落在真实返回的地点上", "making-caption making-stage-caption");
    const activity = node("div", null, "making-activity");
    activity.setAttribute("aria-label", "当前操作");
    const paper = node("div", null, "making-paper");
    const sceneLabel = node("span", "旅程 · 正在成形", "making-scene-label");
    const routeTitle = node("h3", "让下一站，\n有一点期待。", "making-paper-title");
    const routeNote = node("p", "等待真实行程返回，再展开地点与时间。", "making-paper-note");
    const stops = node("ol", null, "making-stops");
    const more = node("p", "", "making-more");
    paper.append(sceneLabel, routeTitle, routeNote, stops, more);
    board.append(caption, paper, activity);
    const log = node("details", null, "making-log");
    const logTitle = node("summary", "查看本次操作记录");
    const records = node("div", null, "making-records");
    const dropped = node("p", "", "making-caption");
    log.append(logTitle, records, dropped);
    const status = node("p", "", "making-status"); status.setAttribute("role", "status"); status.setAttribute("aria-live", "polite");
    body.append(board, status, log);
    shell.replaceChildren(header, body);
    ui = {heading, body, collapse, motion: motionButton, activity, paper, sceneLabel, routeTitle, routeNote, stops, more, logTitle, records, dropped, status};
    body.hidden = !expanded; syncMotion(); return true;
  }
  function brush(text) {
    const el = node("span", null, "making-brush"); el.setAttribute("aria-hidden", "true");
    const pen = node("span", null, "making-brush-pen");
    pen.append(node("span", "", "making-brush-handle"), node("span", "", "making-brush-ferrule"), node("span", "", "making-brush-tip"));
    el.append(pen, node("span", text, "making-brush-label")); return el;
  }
  function ink() {
    const el = node("span", "", "making-ink"); el.setAttribute("aria-hidden", "true"); return el;
  }
  function reconcile(parent, desired) {
    // 不重新插入未变化的元素：并行事件到来时，正在写的笔和卡片继续原来的动作。
    const keep = new Set(desired);
    [...parent.children].forEach(el => { if (!keep.has(el)) el.remove(); });
    desired.forEach((el, i) => {
      if (parent.children[i] !== el) parent.insertBefore(el, parent.children[i] || null);
    });
  }
  function displayRecord(record) {
    let item = record.el;
    if (!item) {
      item = node("details", null, "making-record");
      record.title = node("summary"); record.detail = node("p");
      item.append(record.title, record.detail); record.el = item;
      ui.records.append(item);
    }
    item.dataset.state = record.state;
    record.title.textContent = `${record.label} · ${STATES[record.state]}`;
    record.detail.textContent = record.summary;
  }
  function addRecord(ev, state, summary) {
    const record = {id: ++run.sequence, tool: safeText(ev.tool, 80), key: keyOf(ev), label: label(ev.tool), state, summary};
    run.records.push(record);
    if (record.key) {
      run.seen.add(record.key);
      // 正常排程远少于这个数；限制异常事件流的常驻内存。
      if (run.seen.size > 512) run.seen.delete(run.seen.values().next().value);
    }
    if (run.records.length > MAX_RECORDS) {
      const old = run.records.shift(); old.el?.remove(); run.dropped++;
    }
    displayRecord(record);
    return record;
  }
  function paintActivity(arriving = null) {
    const pending = run.records.filter(r => r.state === "running");
    const visible = pending.slice(0, 3), desired = [];
    visible.forEach(r => {
      if (!r.activity) {
        r.activity = node("div", null, "making-work is-new");
        r.activity.append(brush(r.label), node("span", `${r.label}中`, "making-work-text"));
      }
      desired.push(r.activity);
    });
    if (pending.length > visible.length) {
      run.pendingHint ||= node("span", "", "making-caption making-pending-hint");
      run.pendingHint.textContent = `还有 ${pending.length - visible.length} 项处理中`;
      desired.push(run.pendingHint);
    }
    if (arriving) {
      const tag = arriving.activity || node("div");
      tag.className = "making-result is-arriving";
      tag.dataset.state = arriving.state;
      tag.replaceChildren(brush(arriving.label), node("span", `${arriving.label} · ${STATES[arriving.state]}`, "making-result-label"), node("p", arriving.summary, "making-written"), ink());
      arriving.activity = tag; run.latestResult = tag;
    }
    if (run.latestResult) desired.push(run.latestResult);
    else if (!visible.length) {
      run.idleHint ||= node("p", "", "making-caption making-idle");
      run.idleHint.textContent = run.active ? "画笔已备好，等一份真实资料。" : "本轮操作已结束，记录留在下方。";
      desired.push(run.idleHint);
    }
    reconcile(ui.activity, desired);
    ui.logTitle.textContent = `查看本次操作记录（${run.records.length + run.dropped} 项）`;
    ui.dropped.textContent = run.dropped ? `仅展示最近 ${MAX_RECORDS} 项；更早的 ${run.dropped} 项已省略。` : "";
    syncMotion();
  }
  function paintItinerary(data) {
    const stops = Array.isArray(data?.stops) ? data.stops.filter(s => s && typeof s.name === "string") : [];
    const occurrences = new Map();
    const visible = stops.slice(0, 6).map((stop, index) => {
      // 同名地点可以重复出现；优先地点编号，其次名称和坐标，重复站再按出现次数区分。
      // 这些身份只留在内存，用于复用纸卡；不输出坐标或工具参数。
      const identity = safeText(stop.id, 128) || `${safeText(stop.name, 500)}\u0000${safeText(stop.location, 100)}`;
      const occurrence = (occurrences.get(identity) || 0) + 1; occurrences.set(identity, occurrence);
      return {key: `${identity}\u0000${occurrence}`, name: safeText(stop.name, 120), time: /^(?:次日 )?(?:[01]\d|2[0-3]):[0-5]\d$/.test(stop.start || "") ? stop.start : "", index};
    });
    const signature = JSON.stringify([stops.length, visible]);
    // 顺路推荐、价格等后台补充不改变此处纸卡，不能让已画好的同一站反复重播。
    if (signature === run.planSignature) return;
    run.planSignature = signature;
    run.hasItinerary = true; run.revisions++;
    ui.routeTitle.textContent = run.revisions === 1 ? "下一站，渐渐清晰。" : "把下一站，再打磨一遍。";
    ui.sceneLabel.textContent = stops.length ? `已收到 ${stops.length} 个地点` : "行程已返回";
    ui.routeNote.textContent = "依照行程顺序展开 · 光轨是制作示意，不是导航路线";
    if (!run.cameraUsed && visible.length) {
      // 首份真实地点只轻推一次镜头；补店、改时间、顺路信息不会让整幅画布再飞入。
      run.cameraUsed = true;
      ui.paper.dataset.cameraVersion = "1";
      if (animateAllowed()) ui.paper.classList.add("is-camera");
    }
    const next = new Map(), desired = [];
    let drawingOrder = 0;
    visible.forEach(stop => {
      const previous = run.cards.get(stop.key);
      const fingerprint = JSON.stringify([stop.name, stop.time, stop.index]);
      const item = previous?.el || node("li", null, "making-stop");
      if (previous?.fingerprint !== fingerprint) {
        // 实际修改只换这一站的墨迹和画笔，外层纸卡保持原位；新站才有纸片落下动作。
        const number = node("span", String(stop.index + 1).padStart(2, "0"), "making-stop-number");
        const content = node("div", null, "making-stop-content");
        content.append(node("span", stop.time, "making-stop-time"), node("strong", stop.name, "making-written"));
        item.replaceChildren(brush("写下这一站"), number, content, ink());
        item.style.setProperty("--making-order", drawingOrder++);
        if (previous) {
          item.classList.remove("is-arriving"); item.classList.add("is-revised");
        } else item.classList.add("is-arriving");
        item.dataset.drawVersion = String((Number(item.dataset.drawVersion) || 0) + 1);
      }
      next.set(stop.key, {el: item, fingerprint}); desired.push(item);
    });
    reconcile(ui.stops, desired); run.cards = next;
    ui.more.textContent = stops.length > 6 ? `另有 ${stops.length - 6} 站，完整内容在下方行程中。` : stops.length ? "" : "这份返回里暂时没有可展示的地点，请查看行程区。";
    ui.status.textContent = "已收到行程，完整内容已交给你；本轮仍在继续。";
    ui.heading.textContent = "行程已落笔，继续完善中";
    syncMotion();
  }
  function end({completed = false, error = false, sessionLost = false} = {}) {
    if (!run || !ui) return;
    run.active = false;
    run.completed = run.completed || completed;
    run.error = run.error || error;
    run.sessionLost = run.sessionLost || sessionLost;
    run.records.filter(r => r.state === "running").forEach(r => {
      r.state = "unknown"; r.summary = "本轮结束前没有收到这项操作的返回，不能确认完成。"; displayRecord(r);
    });
    if (run.sessionLost) {
      ui.heading.textContent = "会话需要重新连接";
      ui.status.textContent = "本轮已停下；是否重新发送，请看对话区的提示。";
    } else if (run.error || !run.completed) {
      ui.heading.textContent = "这次制作中断了";
      ui.status.textContent = run.hasItinerary ? "已经收到的行程仍可查看；这次回复未完整结束。" : "尚未完整结束，请看对话区的提示。";
    } else {
      ui.heading.textContent = run.hasItinerary ? "这份行程，制作完成" : "本次回复已结束";
      ui.status.textContent = run.hasItinerary ? "可以查看完整行程，也可以展开本次操作记录。" : "本轮没有生成新行程；已返回的结果保留在操作记录中。";
    }
    paintActivity();
  }
  function begin(options = {}) {
    if (!mount(options.container)) return;
    run = {serial: ++serial, sequence: 0, records: [], seen: new Set(), dropped: 0, active: true, completed: false, hasItinerary: false, revisions: 0, error: false, sessionLost: false, cards: new Map(), planSignature: null, cameraUsed: false};
    shell.hidden = !viewVisible; ui.records.replaceChildren(); ui.stops.replaceChildren(); ui.activity.replaceChildren();
    ui.logTitle.textContent = "查看本次操作记录"; ui.dropped.textContent = ""; ui.more.textContent = "";
    ui.heading.textContent = "正在接住你的想法…";
    ui.paper.classList.remove("is-camera"); ui.paper.dataset.cameraVersion = "0";
    ui.sceneLabel.textContent = "旅程 · 正在成形";
    ui.routeTitle.textContent = "让下一站，\n有一点期待。";
    ui.routeNote.textContent = "等待真实行程返回，再展开地点与时间。";
    ui.status.textContent = "已开始本次回复，等待实际操作返回。";
    paintActivity();
  }
  function feed(ev) {
    if (!run?.active || !ui || !ev || typeof ev !== "object") return;
    if (ev.type === "status") {
      if (keyOf(ev) && run.seen.has(keyOf(ev))) return;
      addRecord(ev, "running", "操作已经开始，还在等待返回。");
      ui.heading.textContent = run.hasItinerary ? `继续${label(ev.tool)}，把行程完善好` : `${label(ev.tool)}，落笔之前先查清楚`;
      paintActivity();
    } else if (ev.type === "tool_result") {
      const key = keyOf(ev), outcome = ["success", "empty", "warning", "error"].includes(ev.outcome) ? ev.outcome : "warning";
      const candidates = run.records.filter(r => r.state === "running" && (key ? r.key === key : !r.key && r.tool === ev.tool));
      if (key && run.seen.has(key) && !candidates.length) return;
      const summary = safeText(ev.summary) || "已收到操作返回，请结合行程查看。";
      // 缺编号的并行返回无法可靠归到某次开始，只单独展示收到的结果。
      const record = candidates.length === 1 ? candidates[0] : addRecord(ev, outcome, summary);
      record.state = outcome; record.summary = summary; displayRecord(record); paintActivity(record);
      ui.status.textContent = `已收到「${record.label}」的返回，结果见本次操作记录。`;
    } else if (ev.type === "trip_request") {
      ui.status.textContent = "需求已更新，正在继续处理。";
    } else if (ev.type === "itinerary") {
      paintItinerary(ev.data);
    } else if (ev.type === "error") {
      run.error = true;
      ui.status.textContent = "收到异常提示，请查看对话区。";
      syncMotion();
    } else if (ev.type === "session_lost") {
      end({sessionLost: true});
    } else if (ev.type === "done") {
      // ok 表示本轮是否产生行程；普通聊天的 ok=false 不是失败。
      end({completed: true});
    }
  }
  function reset() {
    run = null; serial++;
    if (shell) { shell.replaceChildren(); shell.hidden = true; }
    ui = null; shell = null;
  }
  function setVisible(value) {
    // 攻略预览/灵感不是本轮行程；暂藏而不清记录，返回时也不重播旧动画。
    viewVisible = Boolean(value);
    if (shell) { shell.hidden = !viewVisible || !run; syncMotion(); }
    return !!shell && !shell.hidden;
  }
  if (media?.addEventListener) media.addEventListener("change", syncMotion);
  // 切到后台就终止装饰动效，回到页面不补播旧镜头。
  document.addEventListener?.("visibilitychange", syncMotion);
  window.TGMaking = {begin, feed, finish: end, reset, setVisible};
})();
