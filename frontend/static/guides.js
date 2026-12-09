/* 攻略视图与我的行程分开保存，预览和收藏不能覆盖正在规划的内容。 */
(() => {
  let tags = [], sort = "hot", viewRequest = 0, listRequest = 0, drawing = false;
  let listCity = null, activeDraw = null;
  const dialog = $("#guide-dialog");
  // 城市：灵感页最上面选，记在浏览器里。攻略和随机主题按它来；没选过就是上海。
  const city = () => (localStorage.getItem("tg_city") || "").trim().replace(/市$/, "").slice(0, 10) || "上海";
  function applyCity() {
    $("#city").value = city();
    // 那三个示例说的都是上海的地方：换了城市就不显示（聊过天以后欢迎区已经没有了）
    const examples = $("#examples");
    if (examples) examples.hidden = city() !== "上海";
  }
  const readIds = (store, key) => {
    try {
      const value = JSON.parse(store.getItem(key) || "[]");
      return Array.isArray(value) ? [...new Set(value.filter(x => typeof x === "string"))] : [];
    } catch { return []; }
  };
  function remember(key, id) {
    const ids = readIds(localStorage, key).filter(x => x !== id);
    localStorage.setItem(key, JSON.stringify([...ids, id].slice(-30)));
  }
  function notice(text = "") {
    $("#guide-notice").textContent = text;
    $("#guide-notice").hidden = !text;
  }
  function showMaking(visible) {
    let shown = false;
    try { shown = window.TGMaking?.setVisible?.(visible) === true; }
    catch { const studio = $("#making-studio"); if (studio) studio.hidden = true; }
    const entry = $("#show-making");
    if (entry) entry.hidden = !shown;
  }
  function showPlan() {
    $("#inspire").hidden = true;
    $("#back-to-mine").hidden = true;
    for (const id of ["head", "map", "timeline"]) $("#" + id).hidden = false;
    showMaking(!viewingGuide);
  }
  function closePreview() {
    ++viewRequest;
    viewingGuide = null;
    $("#guide-bar").hidden = true;
    $("#guide-play").hidden = true;
    notice();
    // 离开深链接预览后，刷新应恢复自己的行程。
    if (location.pathname.startsWith("/g/")) history.replaceState(null, "", "/");
  }
  function returnToMine(switchTab = true) {
    closePreview();
    if (itinerary) renderItinerary(itinerary);
    else showInspire(false);
    if (switchTab && isMobile()) setTab("plan");
  }
  function showInspire(switchTab = true) {
    window.TGPlancheck?.invalidate();
    window.TGPlancheck?.render(null);
    closePreview();
    shown = null;
    $("#inspire").hidden = false;
    $("#back-to-mine").hidden = !itinerary;
    for (const id of ["head", "map", "legend", "timeline"]) $("#" + id).hidden = true;
    showMaking(false);
    if (map) { map.remove(overlays); overlays = []; markers = []; }
    if (switchTab && isMobile()) setTab("plan");
    loadInspire();
  }
  function leaveForChat() {
    returnToMine(false);
    showPlan();
  }
  function setBusy(value) {
    window.TGPlancheck?.setBusy(value || drawing);
    window.TGPersonas?.setBusy(value || drawing);
    window.TGPostcards?.setBusy(value);
    window.TGNearby?.setBusy(value);
    document.querySelectorAll("[data-random]").forEach(b => b.disabled = value || drawing);
    document.querySelectorAll("#show-inspire, #back-to-mine, [data-open-guide], [data-delete-guide], #save-guide, #guide-bar button, #guide-play button")
      .forEach(b => b.disabled = value);
  }
  function cardHTML(g, mine = false, clickable = true) {
    const badge = {editor: "编辑精选", creator: "达人"}[g.kind];
    const hours = Math.round(g.duration_min / 6) / 10;
    const cover = g.cover
      ? `<img src="${esc(g.cover)}" alt="" loading="lazy" onerror="this.remove()">`
      : "";
    const previews = (g.stops_preview || []).slice(0, 3).map(s => `${s.icon || "📍"} ${s.name}`).join(" → ");
    return `<article class="guide-card">
      <${clickable ? `button type="button" data-open-guide="${esc(g.id)}"` : "div"} class="guide-card-open">
        <span class="guide-cover"><span aria-hidden="true">${esc(g.stops_preview?.[0]?.icon || "📍")}</span>${cover}${badge ? `<span class="guide-kind">${badge}</span>` : ""}</span>
        <span class="guide-card-body"><b class="guide-title">${esc(g.title)}</b>
          <span class="guide-meta">${esc(g.stop_count)} 站 · 约 ${hours} 小时${g.spend_per_person ? ` · 人均 ${esc(g.spend_per_person)} 元` : ""}</span>
          <span class="guide-preview">${esc(previews)}</span>
          <span class="guide-by"><span>by ${esc(g.author_name)}</span>${g.uses ? `<span>${esc(g.uses)} 人照着玩</span>` : ""}</span>
        </span>
      </${clickable ? "button" : "div"}>
      ${mine ? `<button type="button" class="guide-delete" data-delete-guide="${esc(g.id)}">删除</button>` : ""}
    </article>`;
  }
  async function loadInspire() {
    const request = ++listRequest;
    const selectedCity = city();
    // 城市已换时不能继续展示上一城的卡片；个人收藏不按城市过滤，保留原样。
    if (listCity !== selectedCity) {
      listCity = null;
      $("#editor-section").hidden = true;
      $("#creator-section").hidden = true;
      $("#editor-guides").innerHTML = "";
      $("#creator-guides").innerHTML = "";
      $("#user-guides").innerHTML = `<p class="guide-empty">正在加载${esc(selectedCity)}的攻略…</p>`;
    }
    const mine = readIds(localStorage, "tg_my_guides");
    const ids = [...new Set([...readIds(localStorage, "tg_saved_guides"), ...mine])].slice(-30);
    const where = encodeURIComponent(selectedCity);
    try {
      const [editor, creator, users, saved] = await Promise.all([
        api(`/api/guides?kinds=editor&city=${where}`), api(`/api/guides?kinds=creator&city=${where}`),
        api(`/api/guides?kinds=user&sort=${sort}&city=${where}`),
        ids.length ? api(`/api/guides?ids=${encodeURIComponent(ids.join(","))}`) : Promise.resolve({guides: []}),
      ]);
      if (request !== listRequest || selectedCity !== city()) return;
      listCity = selectedCity;
      tags = editor.tags;
      $("#editor-section").hidden = !editor.guides.length;  // 这个城市没有编辑精选：整节不显示
      $("#editor-guides").innerHTML = editor.guides.map(g => cardHTML(g)).join("");
      $("#creator-section").hidden = !creator.guides.length;
      $("#creator-guides").innerHTML = creator.guides.map(g => cardHTML(g)).join("");
      $("#user-guides").innerHTML = users.guides.length ? users.guides.map(g => cardHTML(g)).join("")
        : '<p class="guide-empty">还没有人发布攻略。排好行程后点「存成攻略」，你就是第一个。</p>';
      $("#saved-section").hidden = !ids.length;
      $("#saved-guides").innerHTML = saved.guides.map(g => cardHTML(g, mine.includes(g.id))).join("")
        || '<p class="guide-empty">收藏的攻略已被收回。</p>';
      setBusy(busy);
    } catch (e) {
      if (request !== listRequest || selectedCity !== city()) return;
      if (listCity !== selectedCity) {
        $("#user-guides").innerHTML = '<p class="guide-empty">攻略暂时没加载出来，请稍后再试。</p>';
      }
      if (!$("#inspire").hidden) notice(`攻略加载失败：${e.message}`);
    }
  }
  async function openGuide(id) {
    if (busy || drawing) return;
    const request = ++viewRequest;
    notice();
    try {
      const g = await api(`/api/guides/${encodeURIComponent(id)}`);
      if (request !== viewRequest) return;
      viewingGuide = g;
      remember("tg_saved_guides", g.id);
      renderItinerary(g.itinerary, {readonly: true});
      $("#guide-play").hidden = true;
      $("#guide-bar").innerHTML = `<button type="button" class="ghost" data-guide-back>← 返回</button>
        <div class="guide-heading"><b>《${esc(g.title)}》 by ${esc(g.author_name)}</b><p>${esc(g.tagline)}</p>
        <small>这是示例日期的安排。点「照着玩」按你的日期重新算。</small></div>
        <button type="button" class="guide-primary" data-guide-play>照着玩</button>`;
      $("#guide-bar").hidden = false;
      if (isMobile()) setTab("plan");
      $("#plan").scrollTop = 0;
    } catch (e) {
      if (request !== viewRequest) return;
      showInspire();
      notice(e.message === "没有这份攻略" ? "这份攻略不存在或已被收回" : `攻略加载失败：${e.message}`);
    }
  }
  function localDate(d) {
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  }
  function playForm() {
    if (!viewingGuide || busy) return;
    const now = new Date(), selected = new Date(now);
    if (now.getHours() >= 14) selected.setDate(selected.getDate() + 1);
    $("#guide-play").innerHTML = `<label>日期<input name="date" type="date" min="${localDate(now)}" value="${localDate(selected)}" required></label>
      <label>出发时间<input name="time" type="time" value="${esc(viewingGuide.start_time)}" required></label>
      <label class="guide-start">出发点<input name="start" type="text" maxlength="30" placeholder="不填就按攻略的出发点"></label>
      <button type="submit" class="guide-primary">开始排</button>`;
    $("#guide-play").hidden = false;
  }
  function renderHead(it, opts) {
    if (opts.readonly) return;
    if (it.from_guide) {
      const g = it.from_guide;
      $("#head h1").insertAdjacentHTML("afterend", `<button type="button" class="guide-source" data-open-guide="${esc(g.id)}">照着《${esc(g.title)}》by ${esc(g.author_name)} 玩</button>`);
    }
    $("#head").insertAdjacentHTML("beforeend", '<button type="button" class="ghost" id="save-guide">存成攻略</button>');
    setBusy(busy);
  }
  async function publishForm() {
    if (busy || viewingGuide || !itinerary) return;
    const d = new Date(itinerary.date + "T00:00:00");
    const title = itinerary.title || `${d.getMonth() + 1}月${d.getDate()}日的上海行程`;
    const content = $("#guide-dialog-content");
    content.innerHTML = `<h2 id="guide-dialog-title">存成攻略</h2><form id="guide-publish">
      <label>标题<input name="title" maxlength="24" value="${esc(title.slice(0, 24))}" required></label>
      <label>你的称呼<input name="author_name" maxlength="12" value="${esc(localStorage.getItem("tg_nickname") || "")}" required></label>
      <label>一句话推荐（可不填）<input name="tagline" maxlength="40" placeholder="比如：傍晚到外滩，灯刚亮的时候最好看"></label>
      <fieldset><legend>标签（最多选 3 个）</legend><div id="guide-tags"></div></fieldset>
      <label class="guide-check"><input name="show_start" type="checkbox">公开我的出发点</label>
      <small>不勾的话，别人看到的是从第一站出发，看不到你住哪。</small>
      <p class="guide-error" id="publish-error" role="alert"></p>
      <div class="guide-publish-actions"><button type="submit" class="ghost" name="visibility" value="link">只发给朋友（生成链接）</button>
      <button type="submit" class="guide-primary" name="visibility" value="public">公开给所有人参考</button></div></form>`;
    dialog.showModal();
    const form = $("#guide-publish"), tagList = $("#guide-tags"), error = $("#publish-error");
    const current = () => dialog.open && $("#guide-publish") === form;
    try {
      if (!tags.length) tags = (await api("/api/guides?limit=1")).tags;
      if (!current()) return;
      tagList.innerHTML = tags.map(t => `<button type="button" data-guide-tag="${esc(t)}" aria-pressed="false">${esc(t)}</button>`).join("");
    } catch (e) { if (current()) error.textContent = e.message; }
  }
  async function publish(e) {
    e.preventDefault();
    const form = e.target;
    if (form.dataset.saving || !itinerary || viewingGuide || busy) return;
    const error = $("#publish-error");
    const current = () => dialog.open && $("#guide-publish") === form;
    const values = new FormData(form);
    const visibility = e.submitter?.value;
    if (!["public", "link"].includes(visibility)) return;
    form.dataset.saving = "true";
    form.querySelectorAll('button[type="submit"]').forEach(b => b.disabled = true);
    error.textContent = "";
    const author = values.get("author_name");
    try {
      const result = await api("/api/guides", {method: "POST", body: JSON.stringify({
        user_id: userId, session_id: sessionId, title: values.get("title"), author_name: author,
        tagline: values.get("tagline"), visibility, show_start: values.has("show_start"),
        tags: [...form.querySelectorAll('[data-guide-tag][aria-pressed="true"]')].map(b => b.dataset.guideTag),
      })});
      localStorage.setItem("tg_nickname", author);
      remember("tg_my_guides", result.id);
      loadInspire();
      // 保存已经完成，仍记进本机列表；旧请求不能盖掉后来打开的攻略或明信片。
      if (!current()) return;
      $("#guide-dialog-content").innerHTML = `<h2 id="guide-dialog-title">存好了！</h2>${cardHTML(result.card, false, false)}
        <p>${visibility === "public" ? "已放进「大家的攻略」，新来的人能看到。" : "只有拿到链接的人能看到。"}</p>
        <img class="guide-qr" src="/api/qr?path=${encodeURIComponent('/g/' + result.id)}" alt="攻略二维码">
        <label>攻略链接<input id="guide-share-url" readonly value="${esc(result.url)}"></label>
        <div class="guide-share-actions"><button type="button" class="ghost" id="copy-guide">复制链接</button>
        ${navigator.share ? '<button type="button" class="guide-primary" id="share-guide">分享</button>' : ""}</div>
        <p id="guide-share-status" role="status"></p>`;
      const link = $("#guide-share-url"), status = $("#guide-share-status");
      $("#copy-guide").addEventListener("click", async () => {
        try { await navigator.clipboard.writeText(result.url); status.textContent = "链接已复制"; }
        catch { link.focus(); link.select(); status.textContent = "链接已选中，请复制。"; }
      });
      $("#share-guide")?.addEventListener("click", async () => {
        try { await navigator.share({title: result.card.title, url: result.url}); }
        catch (error) { if (error.name !== "AbortError") status.textContent = "分享没成功，可以复制链接发给朋友。"; }
      });
    } catch (failure) {
      if (!current()) return;
      error.textContent = failure.message;
      delete form.dataset.saving;
      form.querySelectorAll('button[type="submit"]').forEach(b => b.disabled = false);
    }
  }
  async function deleteGuide(id) {
    if (busy || !confirm("删除这份攻略？")) return;
    try {
      await api(`/api/guides/${encodeURIComponent(id)}?user_id=${encodeURIComponent(userId)}`, {method: "DELETE"});
      for (const key of ["tg_my_guides", "tg_saved_guides"]) {
        localStorage.setItem(key, JSON.stringify(readIds(localStorage, key).filter(x => x !== id)));
      }
      await loadInspire();
    } catch (e) { notice(e.message); }
  }
  function endDraw(draw) {
    if (draw.timer != null) clearInterval(draw.timer);
    if (draw.delay != null) clearTimeout(draw.delay);
    draw.timer = draw.delay = null;
    // 取消动画也要结束它正在等待的 Promise，旧任务才会正常收尾。
    const resume = draw.resume;
    draw.resume = null;
    if (resume) resume();
    if (activeDraw !== draw) return;
    draw.button.innerHTML = draw.original;
    draw.button.classList.remove("random-picked");
    activeDraw = null;
    drawing = false;
    setBusy(busy);
  }
  async function randomGuide(button) {
    if (busy || drawing) return;
    const draw = {button, original: button.innerHTML, city: city(), timer: null, delay: null, resume: null};
    activeDraw = draw;
    drawing = true;
    setBusy(busy);
    const current = () => activeDraw === draw && draw.city === city();
    try {
      const {themes} = await api(`/api/inspire/themes?city=${encodeURIComponent(draw.city)}`);
      if (!current()) return;
      const recent = readIds(sessionStorage, "tg_recent_themes").slice(-3);
      const choices = themes.filter(t => !recent.includes(t.id));
      if (!choices.length) throw new Error("暂时没有新的主题，请稍后再试");
      const theme = choices[Math.floor(Math.random() * choices.length)];
      if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
        await new Promise(resolve => {
          draw.resume = resolve;
          let count = 0;
          draw.timer = setInterval(() => {
            if (!current()) { endDraw(draw); return; }
            const frame = themes[Math.floor(Math.random() * themes.length)];
            button.textContent = `${frame.emoji} ${frame.title}`;
            if (++count === 8) {
              clearInterval(draw.timer);
              draw.timer = null;
              button.textContent = `${theme.emoji} ${theme.title}`;
              button.classList.add("random-picked");
              draw.delay = setTimeout(resolve, 240);
            }
          }, 120);
        });
      }
      if (!current()) return;
      sessionStorage.setItem("tg_recent_themes", JSON.stringify([...recent, theme.id].slice(-3)));
      const fixed = theme.fixed_date ? new Date(theme.fixed_date + "T00:00:00") : null;
      const dateWord = fixed ? `${fixed.getMonth() + 1}月${fixed.getDate()}号` : new Date().getHours() < 14 ? "今天" : "明天";
      endDraw(draw);
      await send(dateWord + theme.prompt);
    } catch (e) { if (current()) addMsg("error", esc(e.message)); }
    finally { endDraw(draw); }
  }
  $("#show-inspire").addEventListener("click", () => { if (!busy) showInspire(); });
  function cityChanged() {
    if (activeDraw) endDraw(activeDraw);
    applyCity();
    notice();
    loadInspire();
  }
  $("#city").addEventListener("change", e => {
    localStorage.setItem("tg_city", e.target.value.trim());
    cityChanged();
  });
  window.addEventListener("storage", e => {
    if (e.storageArea === localStorage && (e.key === "tg_city" || e.key === null)) cityChanged();
  });
  applyCity();
  $("#back-to-mine").addEventListener("click", () => { if (!busy) returnToMine(); });
  $("#guide-sort").addEventListener("click", e => {
    const b = e.target.closest("[data-sort]");
    if (!b) return;
    sort = b.dataset.sort;
    $("#guide-sort").querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b));
    loadInspire();
  });
  $("#guide-bar").addEventListener("click", e => {
    if (e.target.closest("[data-guide-back]")) returnToMine();
    if (e.target.closest("[data-guide-play]")) playForm();
  });
  $("#guide-play").addEventListener("submit", e => {
    e.preventDefault();
    if (!viewingGuide || busy || !e.target.reportValidity()) return;
    const values = new FormData(e.target), g = viewingGuide;
    const start = values.get("start").trim();
    const suffix = start ? `从${start}出发` : "出发，出发点按攻略";
    send(`照着攻略「${g.title}」玩（攻略编号 ${g.id}），${values.get("date")} ${values.get("time")} ${suffix}`);
  });
  dialog.querySelector(".dialog-close").addEventListener("click", () => dialog.close());
  dialog.addEventListener("submit", e => { if (e.target.id === "guide-publish") publish(e); });
  dialog.addEventListener("click", e => {
    const b = e.target.closest("[data-guide-tag]");
    if (!b) return;
    const selected = b.getAttribute("aria-pressed") === "true";
    if (!selected && dialog.querySelectorAll('[data-guide-tag][aria-pressed="true"]').length >= 3) return;
    b.setAttribute("aria-pressed", String(!selected));
  });
  document.addEventListener("click", e => {
    const random = e.target.closest("[data-random]");
    if (random) { randomGuide(random); return; }
    const remove = e.target.closest("[data-delete-guide]");
    if (remove) { deleteGuide(remove.dataset.deleteGuide); return; }
    const open = e.target.closest("[data-open-guide]");
    if (open) { if (dialog.open) dialog.close(); openGuide(open.dataset.openGuide); return; }
    if (e.target.closest("#save-guide")) publishForm();
  });
  window.TGGuides = {showPlan, showInspire, leaveForChat, renderHead, setBusy, city};
  // 先恢复自己的会话，再显示深链接；迟到的会话响应不能盖掉预览。
  const entryPath = location.pathname;
  window.sessionReady.then(async () => {
    if (viewRequest || busy) return;
    if (entryPath.startsWith("/g/")) {
      loadInspire();
      try { await openGuide(decodeURIComponent(entryPath.slice(3))); }
      catch { showInspire(); notice("这份攻略不存在或已被收回"); }
    } else if (itinerary) { renderItinerary(itinerary); loadInspire(); }
    else showInspire(false);
  });
})();
