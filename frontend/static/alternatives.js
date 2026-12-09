/* 同类替换：查询和预览可以作废，确认送出后等结果，避免把未知状态说成没保存。 */
(() => {
  let active = null;
  const el = (tag, value, cls = "") => {
    const node = document.createElement(tag);
    if (value != null) node.textContent = String(value);
    if (cls) node.className = cls;
    return node;
  };
  const button = (value, cls = "alt-secondary") => {const b = el("button", value, cls); b.type = "button"; return b;};
  const str = v => typeof v === "string" ? v : "";
  const number = v => (typeof v === "number" || (typeof v === "string" && /^\d+(\.\d+)?$/.test(v))) && Number.isFinite(Number(v)) ? Number(v) : null;
  const score = p => {const n = number(p.rating); return n > 0 && n <= 5 ? n : null;};
  const cost = p => {const n = number(p.cost_per_person); return n != null && n >= 0 ? n : null;};
  const distance = p => {const n = number(p.distance_m); return n != null && n >= 0 ? n : null;};
  const texts = value => typeof value === "string" ? [value] : Array.isArray(value) ? value.filter(v => typeof v === "string") : [];
  function readCategory(result) {
    const c = result.category;
    if (!c || !str(c.id).trim() || !str(c.label).trim() || result.category_kind !== c.id
      || !["dining", "sightseeing", "other"].includes(c.kind) || typeof c.price_filter !== "boolean"
      || (c.price_filter && c.kind !== "dining")) return null;
    return {id: c.id, label: c.label.trim(), kind: c.kind, price_filter: c.price_filter};
  }
  const safePhoto = value => {
    try {
      const url = new URL(value);
      if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) return "";
      // 高德照片有时仍返回 http；与主行程一样升级协议，加载失败就回退占位。
      url.protocol = "https:";
      return url.href;
    }
    catch {return "";}
  };
  function current(state) {
    if (active !== state || state.closed) return false;
    try {return state.context.isCurrent?.() !== false;} catch {return false;}
  }
  function remove(state) {
    if (state.closed) return;
    state.closed = true; state.sequence++;
    state.controller?.abort();
    if (active === state) active = null;
    if (state.dialog.open) state.dialog.close();
    state.dialog.remove();
  }
  function invalidate() {
    if (!active) return;
    if (active.applying) {active.invalidateAfter = true; return;}
    remove(active);
  }
  async function post(path, body, signal) {
    const response = await fetch(path, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body), ...(signal ? {signal} : {})});
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const error = new Error(typeof data.detail === "string" ? data.detail : `暂时没完成（${response.status}），请重试。`);
      error.status = response.status;
      error.code = response.headers?.get?.("X-Trip-Conflict") || "";
      throw error;
    }
    return data;
  }
  function open(context) {
    if (active?.applying) return false;
    invalidate();
    if (!context?.itinerary?.stops?.[context.index] || context.isCurrent?.() === false) return false;
    // 第一份响应前不猜类别；桌游等活动标签由后台核对真实地点后决定。
    let category = null, dining = false, sightseeing = false, priceFilter = false, placeName = "地点";
    const stop = context.itinerary.stops[context.index];
    const dialog = el("dialog", null, "alt-dialog"); dialog.setAttribute("aria-labelledby", "alt-heading"); dialog.setAttribute("data-kind", "loading");
    const header = el("header", null, "alt-header"), heading = el("h2", "这一站，再找个喜欢的选择"); heading.id = "alt-heading";
    const close = button("关闭"); header.append(heading, close);
    const anchor = el("p", `围绕「${str(stop.name)}」找附近${placeName}`, "alt-anchor");
    const content = el("div", null, "alt-content"), browse = el("section"), proposal = el("section", null, "alt-proposal"); proposal.hidden = true;
    const form = el("form", null, "alt-search"), keywordLabel = el("label", null, "alt-field"), keywordCaption = el("span", "想找什么样的地方？"), keyword = el("input");
    keyword.type = "text"; keyword.maxLength = 30; keyword.placeholder = "地点名称或感兴趣的关键词"; keyword.setAttribute("aria-label", "地点关键词"); keywordLabel.append(keywordCaption, keyword);
    const radiusLabel = el("label", "附近范围", "alt-field"), radius = el("select"); radius.setAttribute("aria-label", "附近范围");
    for (const [value, label] of [[1500, "1.5 公里"], [3000, "3 公里"]]) {const option = el("option", label); option.value = String(value); radius.append(option);}
    radius.value = "1500"; radiusLabel.append(radius);
    const search = button("找找附近", "alt-primary"); search.type = "submit"; form.append(keywordLabel, radiusLabel, search);
    const preferences = el("p", "", "alt-preferences"); preferences.hidden = true;
    const localFilters = el("div", null, "alt-filters"), sortLabel = el("label", "排序", "alt-field"), sort = el("select"); sort.setAttribute("aria-label", "候选排序");
    for (const [value, label] of [["rating", "评分优先"], ["distance", "距离优先"]]) {const option = el("option", label); option.value = value; sort.append(option);}
    sort.value = "rating"; sortLabel.append(sort);
    const budgetLabel = el("label", "人均最多（元）", "alt-field"), budget = el("input"); budget.type = "number"; budget.min = "0"; budget.step = "1"; budget.placeholder = "不限"; budget.setAttribute("aria-label", "人均最多"); budgetLabel.append(budget);
    localFilters.append(sortLabel);
    const filterNote = el("p", "排序只针对这批高德同类候选。", "alt-note");
    const status = el("p", `正在找附近${placeName}…`, "alt-status"); status.setAttribute("role", "status");
    const error = el("p", "", "alt-error"); error.setAttribute("role", "alert");
    const retry = button("再找一次"); retry.hidden = true;
    const recovery = button("核对刚才的替换", "alt-primary"); recovery.hidden = true;
    const list = el("div", null, "alt-list");
    const source = el("p", "候选来自高德地图当前返回结果，并非周边全部地点排名，也不是小红书评价。", "alt-source");
    browse.append(form, preferences, localFilters, filterNote, list, source);
    content.append(status, error, retry, recovery, browse, proposal); dialog.append(header, anchor, content); document.body.appendChild(dialog);
    const state = {context, dialog, closed: false, applying: false, invalidateAfter: false, sequence: 0, controller: null, query: null, preview: null, stale: false, choices: []};
    active = state;
    const identity = () => ({user_id: context.userId, session_id: context.sessionId});
    const clearIssue = () => {error.textContent = ""; retry.hidden = true;};
    const sameCategory = c => c && (!category || ["id", "label", "kind", "price_filter"].every(key => category[key] === c[key]));
    function showCategory(c) {
      category = c; dining = c.kind === "dining"; sightseeing = c.kind === "sightseeing";
      priceFilter = dining && c.price_filter; placeName = c.label;
      dialog.setAttribute("data-kind", c.kind);
      heading.textContent = dining ? "这一餐，换个心动的选择" : sightseeing ? "这一站，换个心动的风景" : `附近${placeName}，再挑个喜欢的`;
      anchor.textContent = `围绕「${str(stop.name)}」找附近${placeName}`;
      keywordCaption.textContent = dining ? "想吃什么？" : sightseeing ? "想去什么样的地方？" : `想找什么样的${placeName}？`;
      keyword.placeholder = dining ? "菜系、店名或感兴趣的关键词" : sightseeing ? "公园、展馆或感兴趣的关键词" : `${placeName}名称或感兴趣的关键词`;
      keyword.setAttribute("aria-label", `${placeName}关键词`);
      localFilters.replaceChildren(sortLabel, ...(priceFilter ? [budgetLabel] : []));
      filterNote.textContent = priceFilter ? "排序只针对这批高德候选；填写预算后，只显示人均已知且符合的店。" : `排序只针对这批高德${placeName}候选。`;
      source.textContent = `候选来自高德地图当前返回结果，并非周边全部${placeName}排名，也不是小红书评价。${dining ? "人均和营业时间仅供参考，以店内当天为准。" : sightseeing ? "开放时间仅供参考，以现场当天为准；门票请向景点核实。" : "费用、预约和营业安排请向场所核实。"}`;
    }
    const stale = () => {
      state.stale = true; state.query = null; state.preview = null;
      state.choices.forEach(b => {b.disabled = true;});
      proposal.querySelectorAll("button").forEach(b => {b.disabled = true;});
      search.disabled = true; radius.disabled = true; retry.hidden = true;
      recovery.hidden = true;
      error.textContent = `行程已变化，这次选择已失效。请关闭后从当前行程重新打开${placeName}。`;
    };
    function pending(message) {
      // 刷新会丢掉内存里的提案；是否还有待核对操作，只认后端稳定错误码。
      state.recoveryRequired = true; state.query = null; state.preview = null;
      state.choices.forEach(b => {b.disabled = true;});
      browse.hidden = true; proposal.hidden = true; retry.hidden = true;
      search.disabled = true; radius.disabled = true; recovery.hidden = false;
      error.textContent = message || "上一次替换还需要核对。";
      status.textContent = `先核对你刚才确认的替换，再继续选${placeName}。`;
    }
    const alive = revision => {
      if (state.sequence !== revision || active !== state || state.closed) return false;
      if (!current(state)) {stale(); return false;}
      return true;
    };
    function begin() {
      state.controller?.abort(); state.controller = new AbortController(); return ++state.sequence;
    }
    function renderList() {
      list.replaceChildren(); state.choices = [];
      if (!state.query) return;
      const cap = !priceFilter || budget.value.trim() === "" ? null : number(budget.value);
      if (priceFilter && budget.value.trim() && (cap == null || cap < 0)) {status.textContent = "请填写 0 或以上的人均预算，或清空表示不限。"; return;}
      const candidates = state.query.places.filter(p => cap == null || (cost(p) != null && cost(p) <= cap));
      const less = (a, b) => (a == null ? Infinity : a) - (b == null ? Infinity : b);
      const byId = (a, b) => str(a.id) < str(b.id) ? -1 : str(a.id) > str(b.id) ? 1 : 0;
      candidates.sort((a, b) => (sort.value === "distance"
        ? less(distance(a), distance(b)) || less(score(a) == null ? null : -score(a), score(b) == null ? null : -score(b))
        : less(score(a) == null ? null : -score(a), score(b) == null ? null : -score(b)) || less(distance(a), distance(b))) || byId(a, b));
      status.textContent = candidates.length ? `这批候选里有 ${candidates.length} ${dining ? "家" : "处"}${cap == null ? "" : "符合人均筛选"}，选一${dining ? "家" : "处"}先看看行程怎么变。` : cap == null ? "这次没找到附近候选。可以换个关键词，或扩大到 3 公里再找。" : "这批候选里没有人均已知且符合预算的店。可以放宽或清空预算。";
      for (const p of candidates) {
        const card = el("article", null, "alt-card"), media = el("div", null, "alt-photo"), fallback = el("span", dining ? "这一餐，等你发现" : sightseeing ? "下一处风景，等你发现" : "下一份乐趣，等你发现", "alt-photo-empty");
        media.append(fallback); const photo = safePhoto(p.photo);
        if (photo) {const img = el("img"); img.src = photo; img.alt = `${str(p.name)}的地点照片`; img.loading = "lazy"; img.referrerPolicy = "no-referrer"; img.addEventListener("load", () => {fallback.hidden = true;}); img.addEventListener("error", () => {img.remove(); fallback.hidden = false;}); media.append(img);}
        const body = el("div", null, "alt-card-body"), name = el("h3", str(p.name) || `未命名${placeName}`), facts = el("div", null, "alt-facts");
        facts.append(el("span", score(p) == null ? "暂无评分" : `${score(p)} 分`, "alt-rating"));
        // 高德人均不是门票价，景点候选不展示或据此筛选费用。
        if (priceFilter) facts.append(el("span", cost(p) == null ? "人均未知" : `人均 ¥${cost(p)}`));
        const metres = distance(p), dist = metres == null ? "距离未知" : metres < 1000 ? `${Math.round(metres)} 米` : `${(metres/1000).toFixed(1)} 公里`;
        body.append(name, facts, el("p", metres == null ? `距原${placeName}：距离未知` : `距原${placeName}约 ${dist}（直线）`, "alt-distance"));
        const tags = [...new Set([...texts(p.category), ...texts(p.tags)])].filter(Boolean).slice(0, 6);
        if (tags.length) {const chips = el("div", null, "alt-tags"); tags.forEach(tag => chips.append(el("span", tag))); body.append(chips);}
        if (str(p.address)) body.append(el("p", p.address, "alt-address"));
        if (str(p.open_today) || str(p.open_week)) body.append(el("p", `${sightseeing ? "开放" : "营业"}参考：${str(p.open_today) || str(p.open_week)}`, "alt-hours"));
        const choose = button(dining ? "选这家，看看变化" : "选这一处，看看变化", "alt-primary"); choose.disabled = state.stale;
        choose.addEventListener("click", () => preview(p)); state.choices.push(choose); body.append(choose); card.append(media, body); list.append(card);
      }
    }
    async function query() {
      if (state.applying || state.stale || state.recoveryRequired || !current(state)) return;
      if ([...keyword.value.trim()].length > 30) {error.textContent = "关键词最多写 30 个字。"; return;}
      const revision = begin(); state.query = null; state.preview = null; clearIssue(); list.replaceChildren(); proposal.hidden = true; browse.hidden = false;
      search.disabled = true; status.textContent = `正在找附近${placeName}…`;
      try {
        const result = await post("/api/stops/alternatives", {...identity(), itinerary_id: context.itinerary.id, stop_index: context.index, ...(str(stop.id) ? {stop_id: stop.id} : {}), radius_m: Number(radius.value), keyword: keyword.value.trim()}, state.controller.signal);
        if (!alive(revision)) return;
        if (str(result.stop?.id) !== str(stop.id) || str(result.stop?.name) !== str(stop.name)) {stale(); return;}
        const resolvedCategory = readCategory(result);
        if (!sameCategory(resolvedCategory)) {stale(); error.textContent = "候选类型无法确认或与原类别不一致，不能继续替换。请关闭后重新打开。"; return;}
        if (!str(result.query_token) || !Array.isArray(result.places)) throw new Error("候选结果不完整，请再找一次。");
        showCategory(resolvedCategory);
        state.query = {...result, places: result.places.filter(p => p && str(p.id))};
        const prefs = result.preferences || {}, fields = dining ? [["口味", prefs.food], ["兴趣", prefs.interests], ["预算", prefs.budget]] : [["兴趣", prefs.interests]];
        const known = fields.map(([name, value]) => {const valueText = texts(value).join("、"); return valueText ? `${name}：${valueText}` : "";}).filter(Boolean);
        preferences.textContent = known.length ? `已保存偏好（供你选${dining ? "店" : placeName}参考）：${known.join("；")}` : ""; preferences.hidden = !known.length;
        // 偏好可能含“不吃辣/过敏”等否定句，只显示参考，不自动变成搜索词。
        renderList();
      } catch (e) {if (alive(revision) && e.name !== "AbortError") {if (e.code === "replacement_pending") pending(e.message); else if (e.status === 409) stale(); else {error.textContent = e.message || `附近${placeName}没找出来，请再试一次。`; retry.hidden = false; status.textContent = "这次查询没有完成。";}}}
      finally {if (active === state && state.sequence === revision && !state.stale && !state.recoveryRequired) search.disabled = false;}
    }
    async function preview(place) {
      if (state.applying || state.stale || !state.query || !current(state)) return;
      const revision = begin(); clearIssue(); state.preview = null;
      state.choices.forEach(b => {b.disabled = true;}); status.textContent = dining ? "正在检查换店后的路线和时间…" : "正在检查换站后的路线和时间…";
      try {
        const result = await post("/api/stops/replace-preview", {...identity(), query_token: state.query.query_token, place_id: place.id}, state.controller.signal);
        if (!alive(revision)) return;
        if (!category || !sameCategory(readCategory(result))) {stale(); error.textContent = `替换预览类型与原${placeName}不一致，不能保存。请关闭后重新打开。`; return;}
        if (!str(result.proposal_token) || !result.itinerary || !Array.isArray(result.itinerary.stops)) throw new Error(`${dining ? "换店" : "换站"}预览不完整，请重新选一次。`);
        state.preview = result; browse.hidden = true; proposal.hidden = false; proposal.replaceChildren();
        proposal.append(el("h3", dining ? "只替换这一餐，先看看变化" : "只替换这一站，先看看变化"));
        const change = el("div", null, "alt-change"); change.append(el("div", `原来：${str(result.change?.old_name) || str(stop.name)}`), el("div", `换成：${str(result.change?.new_name) || str(place.name)}`));
        proposal.append(change, el("p", `原结束 ${str(context.itinerary.end_time) || "未记录"} → 新结束 ${str(result.itinerary.end_time) || "未记录"}`, "alt-end"));
        const warnings = [...texts(result.warnings)];
        const warningBox = el("div", null, warnings.length ? "alt-warnings" : "alt-notice");
        warningBox.append(el("strong", warnings.length ? "这些提醒需要你决定" : "本次检查没有返回冲突提醒"));
        if (warnings.length) {const ul = el("ul"); warnings.forEach(w => ul.append(el("li", w))); warningBox.append(ul);}
        proposal.append(warningBox);
        const timeline = el("ol", null, "alt-preview-stops");
        result.itinerary.stops.forEach(s => timeline.append(el("li", `${str(s.start) || "时间待确认"}${str(s.end) ? "–"+s.end : ""}  ${str(s.name)}`)));
        proposal.append(timeline, el("p", "确认后只替换这一站，后续时间按预览顺延。其余地点不会自动改选。", "alt-note"));
        const actions = el("div", null, "alt-proposal-actions"), back = button("再选选"), confirm = button("确认替换", "alt-primary"), reconcile = button("核对刚才的替换");
        reconcile.hidden = true; state.uncertain = false;
        back.addEventListener("click", () => {if (state.applying || state.uncertain) return; state.preview = null; proposal.hidden = true; browse.hidden = false; clearIssue(); renderList();});
        confirm.addEventListener("click", () => apply(confirm, back, reconcile));
        reconcile.addEventListener("click", () => apply(confirm, back, reconcile, true));
        actions.append(back, confirm, reconcile); proposal.append(actions); status.textContent = "这只是预览，还没有替换原行程。"; confirm.focus();
      } catch (e) {if (alive(revision) && e.name !== "AbortError") {if (e.code === "replacement_pending") pending(e.message); else if (e.status === 409) stale(); else {error.textContent = e.message || "没能检查替换后的行程，请重新选一次。"; status.textContent = "原行程还未替换。";}}}
      finally {if (active === state && state.sequence === revision && !state.stale && !state.recoveryRequired) state.choices.forEach(b => {b.disabled = false;});}
    }
    async function apply(confirm, back, reconcile, checking = false) {
      if (state.applying || state.stale || !state.preview || !current(state)) return;
      state.applying = true; close.disabled = true; confirm.disabled = true; back.disabled = true; reconcile.disabled = true; clearIssue();
      status.textContent = checking ? "正在核对刚才的替换…" : "正在保存替换，请稍等…";
      try {
        context.onBusy?.(true);
        // 不传 AbortSignal：保存已经送出，关闭弹层不能把它误说成已撤销。
        const result = await post(checking ? "/api/stops/replace-reconcile" : "/api/stops/replace-apply", checking ? identity() : {...identity(), proposal_token: state.preview.proposal_token});
        if (!result.itinerary || !Array.isArray(result.itinerary.stops)) throw new Error("保存返回不完整，替换结果尚未确认。请重试确认。");
        if (current(state) && !state.invalidateAfter) context.onApplied?.(result.itinerary, {reconciled: checking});
        remove(state);
      } catch (e) {
        if (active === state && !state.closed) {
          if (e.code === "replacement_pending") pending(e.message);
          else if (e.status === 409) stale();
          else {
            state.uncertain = !e.status || e.status >= 500 || checking;
            reconcile.hidden = !state.uncertain;
            error.textContent = e.status ? e.message : "连接中断或返回不完整，替换结果尚未确认。请先核对刚才的替换。";
            status.textContent = state.uncertain ? `结果尚未确认，先核对后再选别的${placeName}。` : "本次替换未完成，可以重试。";
          }
        }
      } finally {
        state.applying = false; context.onBusy?.(false);
        if (state.invalidateAfter) remove(state);
        else if (active === state && !state.closed) {close.disabled = false; confirm.disabled = state.stale; back.disabled = state.stale || state.uncertain; reconcile.disabled = state.stale;}
      }
    }
    async function recoverPending() {
      if (state.applying || state.stale || !state.recoveryRequired || !current(state)) return;
      state.applying = true; close.disabled = true; recovery.disabled = true; clearIssue();
      status.textContent = "正在核对刚才的替换…";
      try {
        context.onBusy?.(true);
        // 此入口没有提案 token，只能让后端恢复此前已确认的操作，不能创建新替换。
        const result = await post("/api/stops/replace-reconcile", identity());
        if (!result.itinerary || !Array.isArray(result.itinerary.stops)) throw new Error("核对结果还不完整，请再核对一次。");
        if (current(state) && !state.invalidateAfter) context.onApplied?.(result.itinerary, {reconciled: true});
        remove(state);
      } catch (e) {
        if (active === state && !state.closed) {
          if (e.status === 409 && e.code !== "replacement_pending") stale();
          else {pending(e.message || "这次还没核对好，请再试一次。"); recovery.hidden = false;}
        }
      } finally {
        state.applying = false; context.onBusy?.(false);
        if (state.invalidateAfter) remove(state);
        else if (active === state && !state.closed) {close.disabled = false; recovery.disabled = state.stale;}
      }
    }
    close.addEventListener("click", () => {if (!state.applying) remove(state);});
    dialog.addEventListener("cancel", event => {event.preventDefault(); if (!state.applying) remove(state); else status.textContent = "替换正在保存，请等结果返回后再关闭。";});
    dialog.addEventListener("close", () => {if (!state.applying) remove(state);});
    form.addEventListener("submit", event => {event.preventDefault(); return query();});
    radius.addEventListener("change", query); sort.addEventListener("change", renderList); budget.addEventListener("input", renderList); retry.addEventListener("click", query);
    recovery.addEventListener("click", recoverPending);
    try {dialog.showModal();} catch {remove(state); throw new Error("当前浏览器暂时打不开选店窗口，请用 Safari 再试。");}
    query();
    return true;
  }
  window.TGAlternatives = {open, invalidate};
})();
