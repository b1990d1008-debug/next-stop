/* 接力明信片：收到的信封、行程末尾的「最后一站」、寄出。
   明信片上的称呼和留言是别人写的，一律用 textContent 放进页面，不拼 HTML。 */
(() => {
  const envelope = $("#envelope"), face = $("#envelope-card");
  const dialog = $("#guide-dialog"), content = $("#guide-dialog-content");
  const GONE = "这张明信片不存在或已被收回";
  let current = null;  // 信封里正在看的那一张；关掉信封时把它收下
  const node = (tag, text, className = "") => {
    const el = document.createElement(tag);
    if (text != null) el.textContent = text;
    if (className) el.className = className;
    return el;
  };
  const button = (text, className, data = {}) => {
    const b = node("button", text, className);
    b.type = "button";
    Object.assign(b.dataset, data);
    return b;
  };

  // ---------- 收到的那一张：只记在这个浏览器里 ----------
  function received() {
    try {
      const v = JSON.parse(localStorage.getItem("tg_received") || "null");
      return v && typeof v.code === "string" && typeof v.from_name === "string" && typeof v.place?.name === "string" ? v : null;
    } catch { return null; }
  }
  function keep(card) {
    localStorage.setItem("tg_received", JSON.stringify({
      code: card.code, from_name: card.from_name, depth: card.depth,
      place: {id: card.place.id, name: card.place.name, icon: card.place.icon || "📍"},
    }));
    renderReceived();
  }
  function forget() {
    localStorage.removeItem("tg_received");
    renderReceived();
  }
  // 聊天区顶上的小标签：点它重新打开那张明信片
  function renderReceived() {
    const got = received();
    $("#received").replaceChildren(...(got ? [button(`🍫 ${got.from_name} 留给你：${got.place.name}`, "received-tag")] : []));
    markStops();
  }
  // 行程里哪一站是别人留给我的，就在名字旁边标出来。只标"我的行程"，看别人的攻略时不标。
  function markStops() {
    document.querySelectorAll(".pc-badge").forEach(el => el.remove());
    const got = received();
    if (!got || !got.place.id || viewingGuide || !itinerary || shown !== itinerary) return;
    itinerary.stops.forEach((s, i) => {
      if (s.id !== got.place.id) return;
      document.querySelector(`.stop[data-i="${i}"] .t span:last-child`)?.append(node("span", `🍫 ${got.from_name} 留给你的`, "pc-badge"));
    });
  }

  // ---------- 信封 ----------
  function chainText(card) {
    let names = (card.chain || []).map(c => c.from_name);
    if (names.length > 5) names = [...names.slice(0, 2), "…", ...names.slice(-2)];
    return [...names, "你"].join(" → ");
  }
  // 明信片的正文：信封拆开后的那一面，和寄出成功后的预览，长得一样
  function cardBody(card, titleId = "") {
    const place = card.place, parts = [];
    const icon = node("div", place.icon || "📍", "pc-photo pc-photo-icon");
    if (place.photo) {
      const img = node("img", null, "pc-photo");
      img.alt = "";
      img.addEventListener("error", () => img.replaceWith(icon));
      img.src = String(place.photo).replace(/^http:/, "https:");
      parts.push(img);
    } else parts.push(icon);
    const name = node("h3", `${place.icon || "📍"} ${place.name}`, "pc-name");
    if (titleId) name.id = titleId;
    parts.push(name);
    const facts = [];
    if (place.category) facts.push(place.category);
    if (place.rating) facts.push(`评分 ${place.rating}`);
    if (place.cost_per_person) facts.push(`人均 ${place.cost_per_person} 元`);
    if (facts.length) parts.push(node("p", facts.join(" · "), "pc-meta"));
    const quote = node("blockquote", null, "pc-note");
    quote.append(node("p", `“${card.note}”`), node("footer", `—— ${card.from_name}`));
    parts.push(quote);
    if (card.depth >= 2) {
      parts.push(node("p", `这份心意已经传了 ${card.depth} 站`, "pc-depth"), node("p", chainText(card), "pc-chain"));
    }
    return parts;
  }
  function closeButton() {
    const b = button("×", "envelope-close", {envelopeAct: "keep"});
    b.setAttribute("aria-label", "关闭");
    return b;
  }
  function frontFace(card) {
    const title = node("h3", card.kind === "seed" ? `${card.from_name}给你留了一站`
      : card.kind === "next" ? `上一位旅行者 ${card.from_name} 给你留了一站`
      : `${card.from_name} 把 TA 的最后一站留给了你`, "pc-name");
    title.id = "envelope-title";
    return [closeButton(), node("div", "🍫", "envelope-icon"), title, button("拆开", "guide-primary envelope-main", {envelopeAct: "open"})];
  }
  function backFace(card) {
    const main = button("围绕这一站，帮我排一天", "guide-primary envelope-main", {envelopeAct: "plan"});
    main.disabled = busy;
    const parts = [closeButton(), ...cardBody(card, "envelope-title"), main];
    // data-open-guide 由攻略那边的代码接手：打开这份只读的行程
    if (card.guide) parts.push(button("看看 TA 的完整行程", "ghost envelope-second", {envelopeAct: "keep", openGuide: card.guide.id}));
    parts.push(button("先收下，稍后再说", "envelope-later", {envelopeAct: "keep"}));
    return parts;
  }
  function showEnvelope(card, side = "front") {
    current = card;
    face.classList.remove("flip-out", "flip-in");
    face.replaceChildren(...(side === "front" ? frontFace(card) : backFace(card)));
    if (!envelope.open) envelope.showModal();
  }
  function showGone(text) {
    current = null;
    const title = node("h3", text, "pc-name");
    title.id = "envelope-title";
    face.classList.remove("flip-out", "flip-in");
    face.replaceChildren(node("div", "🍫", "envelope-icon"), title, button("知道了", "guide-primary envelope-main", {envelopeAct: "keep"}));
    if (!envelope.open) envelope.showModal();
  }
  // 翻面：先转到侧面（看不见），换内容，再转回来，一共 0.5 秒
  function flipToBack() {
    const card = current;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) { showEnvelope(card, "back"); return; }
    face.classList.add("flip-out");
    setTimeout(() => {
      if (current !== card) return;  // 翻到一半被关掉了
      showEnvelope(card, "back");
      face.classList.add("flip-in");
      setTimeout(() => face.classList.remove("flip-in"), 260);
    }, 250);
  }
  // 不管怎么关（按钮、×、Esc），这张明信片都算收下了：顶上留个小标签，随时能再打开
  function dismiss() {
    if (current) keep(current);
    current = null;
    if (envelope.open) envelope.close();
    // 从朋友的链接进来的：关掉以后地址改回首页，刷新就不会再弹一次
    if (location.pathname.startsWith("/p/")) history.replaceState(null, "", "/");
  }
  function planAround(card) {
    const dateWord = new Date().getHours() < 14 ? "今天" : "明天";
    send(`${card.from_name} 给我留了一站「${card.place.name}」（地点编号 ${card.place.id}），帮我围绕它排${dateWord}的行程，把这一站排进去，直接排`);
  }
  async function reopen() {
    const got = received();
    if (!got) return;
    try { showEnvelope(await api(`/api/postcards/${encodeURIComponent(got.code)}`), "back"); }
    catch (e) {
      if (e.message === GONE) { forget(); showGone(GONE); }
      else showGone("明信片暂时打不开，请稍后再试。");
    }
  }
  envelope.addEventListener("close", dismiss);
  envelope.addEventListener("click", e => {
    const act = e.target.closest("[data-envelope-act]")?.dataset.envelopeAct;
    if (!act) return;
    if (act === "open") { if (current) flipToBack(); return; }
    const card = current;
    dismiss();
    if (act === "plan" && card) planAround(card);
  });

  // ---------- 行程末尾的「最后一站」 ----------
  function setBusy(value) {
    document.querySelectorAll('[data-postcard-kind], [data-postcard-surprise], [data-envelope-act="plan"]').forEach(b => { b.disabled = value; });
  }
  function renderTail(it, opts) {
    if (opts.readonly) return;
    const actions = node("div", null, "last-stop-actions");
    actions.append(
      button("寄给朋友", "guide-primary", {postcardKind: "friend"}),
      button("留给下一位", "ghost", {postcardKind: "next"}),
      button("让管家再给我补一站惊喜 →", "last-stop-more", {postcardSurprise: ""}),
    );
    const card = node("div", null, "last-stop");
    card.append(node("b", "🍫 最后一站，留给谁？"),
      node("p", "这趟行程里你最想推荐的一站，可以寄给朋友，也可以留给下一位来的旅行者。"), actions);
    const rail = node("div", null, "rail"), body = node("div"), row = node("div", null, "row");
    rail.append(node("div", "🍫", "num last"));
    body.append(card);
    row.append(node("div"), rail, body);
    $("#timeline").append(row);
    markStops();
    setBusy(busy);
  }

  // ---------- 寄出 ----------
  function openSend(kind) {
    if (busy || viewingGuide || !itinerary) return;
    const got = received();
    // 只有地点能寄；活动有固定的日期，过了就没意义了
    const places = itinerary.stops.map((s, i) => [s, i + 1]).filter(([s]) => s.kind === "place" && s.id);
    const title = node("h2", "把哪一站寄出去？");
    title.id = "guide-dialog-title";
    const form = node("form");
    form.id = "postcard-form";
    form.dataset.kind = kind;
    if (got) form.append(node("p", `你接的是 ${got.from_name} 的那一站，这将是这场接力的第 ${got.depth + 1} 站`, "pc-relay"));
    const list = node("div", null, "pc-stops");
    list.setAttribute("role", "radiogroup");
    list.setAttribute("aria-labelledby", "guide-dialog-title");
    places.forEach(([s, n], k) => {
      const label = node("label", null, "pc-stop"), radio = node("input");
      radio.type = "radio";
      radio.name = "stop";
      radio.value = String(n);
      radio.checked = k === places.length - 1;
      label.append(radio, node("span", `${s.icon || "📍"} ${s.name}`));
      list.append(label);
    });
    if (!places.length) list.append(node("p", "这份行程里没有可以寄的地点", "guide-error"));
    const name = node("input"), nameLabel = node("label", "你的称呼");
    name.name = "from_name";
    name.maxLength = 12;
    name.required = true;
    name.value = (localStorage.getItem("tg_nickname") || "").slice(0, 12);
    nameLabel.append(name);
    const note = node("textarea"), noteLabel = node("label", "写一句话"), counter = node("span", "0/60", "pc-count");
    note.name = "note";
    note.maxLength = 60;
    note.minLength = 2;
    note.required = true;
    note.rows = 2;
    note.placeholder = "比如：这家的生煎一定要蘸醋";
    note.addEventListener("input", () => { counter.textContent = `${note.value.length}/60`; });
    noteLabel.append(note, counter);
    form.append(list, nameLabel, noteLabel);
    if (kind === "friend") {
      const check = node("label", null, "guide-check"), box = node("input");
      box.type = "checkbox";
      box.name = "attach_guide";
      box.checked = true;
      check.append(box, "附上我的完整行程，朋友可以照着玩");
      form.append(check, node("small", "朋友看到的行程从第一站开始，看不到你的出发点。"));
    } else {
      form.append(node("small", "留言会被下一位旅行者看到，也可能出现在现场大屏上。"));
    }
    const error = node("p", "", "guide-error"), submit = node("button", "寄出", "guide-primary");
    error.id = "postcard-error";
    error.setAttribute("role", "alert");
    submit.type = "submit";
    submit.disabled = !places.length;
    form.append(error, submit);
    content.replaceChildren(title, form);
    dialog.showModal();
  }
  // 附带的那份行程也是自己发的：记进「我的攻略」，以后能在灵感页里找到并删除
  function rememberGuide(id) {
    let ids = [];
    try {
      const saved = JSON.parse(localStorage.getItem("tg_my_guides") || "[]");
      if (Array.isArray(saved)) ids = saved.filter(x => typeof x === "string" && x !== id);
    } catch { /* 存坏了就重新记 */ }
    localStorage.setItem("tg_my_guides", JSON.stringify([...ids, id].slice(-30)));
  }
  function showSent(result, kind) {
    const card = result.postcard;
    const title = node("h2", "寄出去了！"), preview = node("div", null, "pc-preview");
    title.id = "guide-dialog-title";
    preview.append(...cardBody(card));
    const parts = [title, preview];
    if (result.depth >= 2) parts.push(node("p", `你是这场接力的第 ${result.depth} 站 🎉`, "pc-depth"));
    if (kind === "friend") {
      const qr = node("img", null, "guide-qr"), link = node("input"), linkLabel = node("label", "明信片链接");
      qr.alt = "明信片二维码";
      qr.src = `/api/qr?path=${encodeURIComponent("/p/" + result.code)}`;
      link.readOnly = true;
      link.value = result.url;
      linkLabel.append(link);
      const status = node("p", "", "pc-share-status"), actions = node("div", null, "guide-share-actions");
      status.setAttribute("role", "status");
      const copy = button("复制链接", "ghost");
      copy.addEventListener("click", async () => {
        try { await navigator.clipboard.writeText(result.url); status.textContent = "链接已复制"; }
        catch { link.focus(); link.select(); status.textContent = "链接已选中，请复制。"; }
      });
      actions.append(copy);
      if (navigator.share) {
        const share = button("分享", "guide-primary");
        share.addEventListener("click", async () => {
          try { await navigator.share({title: `${card.from_name} 给你留了一站：${card.place.name}`, url: result.url}); }
          catch (e) { if (e.name !== "AbortError") status.textContent = "分享没成功，可以复制链接发给朋友。"; }
        });
        actions.append(share);
      }
      parts.push(node("p", "把它发给朋友。TA 打开就能看到你留的这一站。"), qr, linkLabel, actions, status);
    } else {
      parts.push(node("p", `已放进接力队列。下一位打开${APP_NAME}的人会收到它。`));
    }
    content.replaceChildren(...parts);
  }
  dialog.addEventListener("submit", async e => {
    if (e.target.id !== "postcard-form") return;
    e.preventDefault();
    const form = e.target, submit = form.querySelector('button[type="submit"]'), error = $("#postcard-error");
    if (form.dataset.saving || busy || viewingGuide || !itinerary) return;
    const values = new FormData(form), got = received(), kind = form.dataset.kind;
    const fromName = String(values.get("from_name") || "").trim();
    form.dataset.saving = "true";
    submit.disabled = true;
    error.textContent = "";
    try {
      const result = await api("/api/postcards", {method: "POST", body: JSON.stringify({
        user_id: userId, session_id: sessionId, stop_index: Number(values.get("stop")),
        from_name: fromName, note: values.get("note"), kind,
        parent_code: got ? got.code : "", attach_guide: values.has("attach_guide"),
      })});
      localStorage.setItem("tg_nickname", fromName);
      if (result.postcard.guide) rememberGuide(result.postcard.guide.id);
      // 只消费本次提交的接力，不能清掉等待期间另一标签新收到的那张。
      if (got && received()?.code === got.code) forget();
      else renderReceived();
      // 共享弹层已关闭或换了表单时，迟到的成功页不能覆盖新内容。
      if (dialog.open && content.querySelector("#postcard-form") === form) showSent(result, kind);
    } catch (err) {
      error.textContent = err.message;
      delete form.dataset.saving;
      submit.disabled = false;
    }
  });
  document.addEventListener("click", e => {
    const kindButton = e.target.closest("[data-postcard-kind]");
    if (kindButton) { openSend(kindButton.dataset.postcardKind); return; }
    if (e.target.closest("[data-postcard-surprise]")) {
      if (!busy && !viewingGuide && itinerary) send("在最后再加一站惊喜：离最后一站近、评分高的，类型你来挑，其它不变");
      return;
    }
    if (e.target.closest(".received-tag")) reopen();
  });

  window.TGPostcards = {renderTail, setBusy};

  // ---------- 进门时：朋友的链接，或者给新来的人发一张 ----------
  window.sessionReady.then(async () => {
    renderReceived();
    const path = location.pathname;
    if (path.startsWith("/p/")) {
      let code = "";
      try { code = decodeURIComponent(path.slice(3)); } catch { /* 地址写坏了，当作不存在 */ }
      if (!code) { showGone(GONE); return; }
      try {
        showEnvelope(await api(`/api/postcards/${encodeURIComponent(code)}`));
        // 已经从朋友那里收到一张了，就不再从接力队列里领（留给别的新来的人）
        localStorage.setItem("tg_welcome_card", "1");
      } catch (e) { showGone(e.message === GONE ? GONE : "明信片暂时打不开，请稍后再试。"); }
      return;
    }
    const chatting = () => busy || Boolean(document.querySelector("#messages .msg"));
    if (path.startsWith("/g/") || localStorage.getItem("tg_welcome_card") || chatting()) return;
    try {
      const {postcard} = await api("/api/postcards/claim", {method: "POST", body: JSON.stringify({user_id: userId})});
      if (!postcard) return;
      // 领到了，但用户已经开始聊了：不弹出来打断，先收在顶上的小标签里
      if (chatting()) keep(postcard);
      else showEnvelope(postcard);
    } catch { /* 领不到就算了，不打扰用户 */ }
    finally { localStorage.setItem("tg_welcome_card", "1"); }
  });
})();
