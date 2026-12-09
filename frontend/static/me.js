/* 我的足迹页：四个数字、飞线地图、待记录、时间线、导出海报。
   标题和感想是用户写的，一律用 textContent 放进页面，不拼 HTML。 */
(() => {
  const $ = s => document.querySelector(s);
  let userId = localStorage.getItem("tg_user") || "";  // 没有就显示空状态，不在这一页新建
  const EMPTY = {sample: false, stats: null, trips: [], pending: []};
  let data = EMPTY, config = {}, appName = "下一站";
  let amapScript = null, map = null, mapReady = null, fly = null, focused = null;
  let mapGeneration = 0, cancelMapReady = null;
  const opened = new Set();   // 展开了时间表的足迹编号
  const tables = new Map();   // 足迹编号 → 时间表里的各站（第一次展开时才去取）
  const saves = new Map();    // 同一足迹的评分、感想按操作顺序保存
  const failedSaves = new Map();  // 失败的字段保留原错误，重试成功或主动取消前不刷新卡片
  let loadGeneration = 0, editGeneration = 0, refreshWanted = false, restoring = false;

  const node = (tag, text, className = "") => {
    const el = document.createElement(tag);
    if (text != null) el.textContent = text;
    if (className) el.className = className;
    return el;
  };
  const button = (text, className) => {
    const b = node("button", text, className);
    b.type = "button";
    return b;
  };
  async function api(path, opts = {}) {
    const r = await fetch(path, {headers: {"Content-Type": "application/json"}, ...opts});
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `出错了（${r.status}）`);
    return r.json();
  }
  const tripUrl = trip => `/api/trips/${encodeURIComponent(userId)}/${encodeURIComponent(trip.id)}`;
  const colorOf = i => TGFlyMap.COLORS[i % TGFlyMap.COLORS.length];

  // ---------- 取数据 ----------
  function hasEdits() {
    return saves.size > 0 || failedSaves.size > 0 || Boolean($("#timeline").querySelector("input"));
  }
  function waitForEdits() {
    $("#load-error").textContent = "先完成当前评分或感想的编辑；保存成功后会自动更新足迹，未保存的文字会保留。";
  }
  function refreshAfterReturn() {
    if (!refreshWanted || restoring) return;
    if (hasEdits()) { waitForEdits(); return; }
    refreshWanted = false;
    restoring = true;
    void load({restored: true}).finally(() => {
      restoring = false;
      refreshAfterReturn();
    });
  }
  async function load({restored = false} = {}) {
    const generation = ++loadGeneration, editsAtRequest = editGeneration;
    if (!restored) refreshWanted = false;
    // 第一次看空足迹后可能在规划页才创建浏览器身份，回来时重新读取。
    const owner = restored ? localStorage.getItem("tg_user") || "" : userId;
    $("#load-error").textContent = "";
    try {
      const latest = owner ? await api(`/api/trips/${encodeURIComponent(owner)}`, {cache: "no-store"}) : EMPTY;
      if (generation !== loadGeneration) return;
      // 网络等待期间又开始编辑，不用旧读取结果覆盖输入，也不在保存前应用它。
      if (restored && (hasEdits() || editsAtRequest !== editGeneration)) {
        refreshWanted = true;
        waitForEdits();
        return;
      }
      userId = owner;
      data = latest;
    } catch (e) {
      if (generation !== loadGeneration) return;
      if (restored) {
        refreshWanted = false;
        const retry = button("重新读取足迹", "pill");
        retry.addEventListener("click", () => { refreshWanted = true; refreshAfterReturn(); });
        $("#load-error").replaceChildren(node("span", `足迹暂时没更新：${e.message}。原记录和编辑已保留。`), retry);
        return;
      }
      data = EMPTY;
      $("#load-error").textContent = `足迹没加载出来：${e.message}。请刷新再试。`;
    }
    reset();
  }
  // 换了一批数据（重新拉、切到示例）：展开的时间表和地图上的"只看这一次"都作废
  function reset() {
    focused = null;
    opened.clear();
    tables.clear();
    failedSaves.clear();
    render();
  }

  // ---------- 整页 ----------
  function render() {
    const has = data.trips.length > 0;
    $("#sample-banner").hidden = !data.sample;
    for (const id of ["numbers", "map-box", "export"]) $("#" + id).hidden = !has;
    $("#empty").hidden = has;
    if (has) renderNumbers();
    renderPending();
    $("#timeline").replaceChildren(...data.trips.map((trip, i) => tripCard(trip, i)));
    if (has) drawMap();
    else closeMap();
  }
  function renderNumbers() {
    const s = data.stats;
    $("#nums").replaceChildren(...[[s.trips, "次出行"], [s.places, "个地方"], [s.km, "公里"], [s.cities.length, "座城市"]].map(([n, label]) => {
      const cell = node("div", null, "num");
      cell.append(node("b", String(n)), node("span", label));
      return cell;
    }));
    $("#icons").textContent = s.icons.map(x => `${x.icon} ×${x.count}`).join("　");
    $("#totals").textContent = `路上一共 ${s.travel_hours} 小时` + (s.spend ? ` · 人均大约花了 ¥${s.spend}` : "");
  }

  // ---------- 飞线地图 ----------
  function loadAmap() {
    if (!amapScript) amapScript = new Promise((ok, fail) => {
      window._AMapSecurityConfig = {securityJsCode: config.amap_security_code};
      const s = document.createElement("script");
      s.src = `https://webapi.amap.com/maps?v=2.0&key=${encodeURIComponent(config.amap_js_key)}`;
      s.onload = ok;
      s.onerror = () => { amapScript = null; s.remove(); fail(new Error("高德脚本没加载出来")); };  // 下次再试
      document.head.appendChild(s);
    });
    return amapScript;
  }
  // 地图只在有足迹（那一块看得见）的时候才建。返回 Promise：画好了给地图，建不了给 null。
  function openMap() {
    const generation = mapGeneration;
    if (!mapReady) mapReady = (async () => {
      if (!config.amap_js_key) return null;
      await loadAmap();
      if (generation !== mapGeneration) return null;  // 脚本加载期间已离开，不再创建旧地图
      // resizeEnable：手机横过来、窗口拉大时地图跟着变，不会留一块空白
      const mine = map = new AMap.Map("flymap", {mapStyle: TGFlyMap.STYLE, viewMode: "2D", zoom: 11, center: [121.47, 31.23], resizeEnable: true});
      // 15 秒还没好：先告诉用户不用等。不放弃——网慢或页面在后台时，晚一点画出来了照样用
      return new Promise(ok => {
        let done = false;
        const late = setTimeout(() => { if (map === mine) $("#map-fail").hidden = false; }, 15000);
        const finish = value => {
          if (done) return;
          done = true;
          clearTimeout(late);
          mine.off("complete", complete);
          if (cancelMapReady === cancel) cancelMapReady = null;
          ok(value);
        };
        const complete = () => finish(generation === mapGeneration ? mine : null);
        const cancel = () => finish(null);
        cancelMapReady = cancel;
        mine.on("complete", complete);
      });
    })().catch(() => null);
    return mapReady;
  }
  // 足迹清空时那一块会藏起来：把地图拆掉，下次有足迹再重新建。
  // 不能留着：地图在藏起来的容器里初始化到一半会一直卡住，之后再也画不出来。
  function closeMap() {
    mapGeneration++;
    if (cancelMapReady) cancelMapReady();
    if (map) { try { map.destroy(); } catch (e) { /* 拆不掉也不影响下面的记录 */ } }
    map = mapReady = fly = null;
    $("#map-fail").hidden = true;
  }
  async function drawMap() {
    const trips = data.trips, ready = openMap();
    const mine = await ready;
    if (trips !== data.trips || ready !== mapReady) return;  // 等的时候数据换了，或地图已经拆了：让后来的那一次去画
    $("#map-fail").hidden = Boolean(mine);
    if (!mine) { mapReady = null; return; }  // 这次没建成，下次重新拉数据时再试
    if (fly) fly.clear();
    fly = TGFlyMap.draw(mine, trips);
    if (focused != null) fly.focus(focused);
  }

  // ---------- 待记录：日子已经过了、还没记进足迹的行程 ----------
  function skipped() {
    try {
      const saved = JSON.parse(localStorage.getItem("tg_pending_hidden") || "[]");
      return Array.isArray(saved) ? saved.filter(x => typeof x === "string") : [];
    } catch { return []; }
  }
  function renderPending() {
    const hidden = skipped();
    const list = data.sample ? [] : data.pending.filter(p => !hidden.includes(p.itinerary_id));
    $("#pending").hidden = !list.length;
    $("#pending").replaceChildren(node("h2", "这些行程的日子已经过了，去过吗？"), ...list.map(p => {
      const row = node("div", null, "pending-row"), went = button("去过了", "pill"), no = button("没去", "pill");
      const error = node("p", "", "error");
      went.addEventListener("click", async () => {
        went.disabled = true;
        try {
          await api("/api/trips", {method: "POST", body: JSON.stringify({user_id: userId, itinerary_id: p.itinerary_id})});
          await load();
        } catch (e) { error.textContent = e.message; went.disabled = false; }
      });
      no.addEventListener("click", () => {
        localStorage.setItem("tg_pending_hidden", JSON.stringify([...skipped(), p.itinerary_id].slice(-200)));
        renderPending();
      });
      row.append(node("span", `${p.date} ${p.weekday} · ${p.title} · ${p.stop_count} 站`), went, no, error);
      return row;
    }));
  }

  // ---------- 时间线上的一张卡片 ----------
  function updateTable(i, trip) {
    if (data.trips[i] !== trip) return;
    const card = $("#timeline").children[i];
    if (!card) return;
    // 只改时间表，不能把同一张卡片里正在输入的感想一起拆掉。
    card.querySelector(".trip-table")?.remove();
    card.querySelector(".trip-actions")?.children[0]?.setAttribute("aria-expanded", String(opened.has(trip.id)));
    if (opened.has(trip.id)) card.append(tableBlock(trip));
  }
  async function save(trip, i, patch, error) {
    editGeneration++;
    const queue = saves.get(trip.id) || {tail: Promise.resolve(), pending: 0, ratings: []};
    saves.set(trip.id, queue);
    queue.pending++;
    if (patch.rating != null) queue.ratings.push(patch);
    const saving = queue.tail.then(async () => {
      try {
        error.textContent = "";
        const saved = (await api(tripUrl(trip), {method: "POST", body: JSON.stringify(patch)})).trip;
        if (data.trips[i] === trip) {
          const failed = failedSaves.get(trip.id);
          Object.keys(patch).forEach(key => failed?.delete(key));
          if (failed && !failed.size) failedSaves.delete(trip.id);
          Object.assign(trip, saved);
          // 不重画整张卡片；用户可能正在输入下一句感想。
          const wrap = $("#timeline").children[i]?.querySelector(".hearts");
          if (wrap) [...wrap.children].forEach((heart, n) => {
            heart.textContent = n < trip.rating ? "♥" : "♡";
            heart.className = n < trip.rating ? "heart on" : "heart";
          });
          const note = $("#timeline").children[i]?.querySelector(".trip-note");
          if (patch.note != null && note && !note.querySelector("input")) note.replaceWith(noteBlock(trip, i));
        }
        return true;
      } catch (e) {
        if (data.trips[i] === trip) {
          const failed = failedSaves.get(trip.id) || new Set();
          Object.keys(patch).forEach(key => failed.add(key));
          failedSaves.set(trip.id, failed);
        }
        error.textContent = e.message;
        return false;
      }
    });
    queue.tail = saving;
    return saving.finally(() => {
      queue.ratings = queue.ratings.filter(value => value !== patch);
      if (!--queue.pending) saves.delete(trip.id);
      refreshAfterReturn();
    });
  }
  function hearts(trip, i, error) {
    const wrap = node("span", null, "hearts");
    for (let n = 1; n <= 5; n++) {
      const b = button(n <= trip.rating ? "♥" : "♡", n <= trip.rating ? "heart on" : "heart");
      b.setAttribute("aria-label", `${n} 颗心`);
      // 再点一次同一颗：改回没打分
      b.addEventListener("click", () => {
        const rating = saves.get(trip.id)?.ratings.at(-1)?.rating ?? trip.rating;
        return save(trip, i, {rating: rating === n ? 0 : n}, error);
      });
      wrap.append(b);
    }
    return wrap;
  }
  function noteBlock(trip, i) {
    const wrap = node("div", null, "trip-note");
    const show = button(trip.note || "一句话记一下…", trip.note ? "note-text" : "note-text empty");
    show.addEventListener("click", () => {
      const input = node("input"), error = node("p", "", "error");
      let pending = 0, revision = 0, lastValue = null;
      input.maxLength = 60;
      input.value = trip.note;
      input.placeholder = "一句话记一下…";
      input.setAttribute("aria-label", "感想");
      input.addEventListener("keydown", e => {
        if (e.key === "Enter" && !e.isComposing) input.blur();
        if (e.key === "Escape") { input.value = trip.note; input.blur(); }
      });
      // 回车和点别处都走这里；没改就原样放回去
      const persist = async () => {
        if (data.trips[i] !== trip) return;
        const value = input.value.trim();
        if (pending && value === lastValue) return;  // 同一份输入重复失焦，不重复保存
        if (!pending && value === trip.note) {
          const failed = failedSaves.get(trip.id);
          failed?.delete("note");
          if (failed && !failed.size) failedSaves.delete(trip.id);
          wrap.replaceWith(noteBlock(trip, i));
          refreshAfterReturn();
          return;
        }
        const current = ++revision;
        pending++;
        lastValue = value;
        const ok = await save(trip, i, {note: value}, error);
        pending--;
        if (data.trips[i] !== trip || current !== revision) return;
        if (ok && input.value.trim() === value && document.activeElement !== input) {
          wrap.replaceWith(noteBlock(trip, i));
        }
        refreshAfterReturn();
      };
      input.addEventListener("blur", persist);
      wrap.replaceChildren(input, error);
      input.focus();
    });
    wrap.append(show);
    return wrap;
  }
  function tableBlock(trip) {
    const block = node("div", null, "trip-table");
    for (const s of tables.get(trip.id) || []) {
      const row = node("div", `${s.start}–${s.end} ${s.icon || "📍"} ${s.name}`);
      if (s.note) row.append(node("small", s.note));
      block.append(row);
    }
    return block;
  }
  async function toggleTable(trip, i, error) {
    if (opened.has(trip.id)) { opened.delete(trip.id); updateTable(i, trip); return; }
    if (!tables.has(trip.id)) {
      // 示例直接用卡片里的各站；自己的足迹去后台取当时的整份快照
      if (data.sample) tables.set(trip.id, trip.stops);
      else {
        try {
          const result = await api(tripUrl(trip));
          if (data.trips[i] !== trip) return;  // 返回前已刷新，不缓存旧快照的详情
          tables.set(trip.id, result.itinerary.stops || []);
        }
        catch (e) { error.textContent = e.message; return; }
      }
    }
    opened.add(trip.id);
    updateTable(i, trip);
  }
  function tripCard(trip, i) {
    const card = node("article", null, "card trip" + (focused === i ? " focused" : ""));
    card.style.setProperty("--c", colorOf(i));
    const error = node("p", "", "error"), head = node("div", null, "trip-head"), actions = node("div", null, "trip-actions");
    head.append(node("span", null, "trip-dot"), node("span", `${trip.date} ${trip.weekday} · ${trip.city}`));
    const table = button("看时间表", "pill");
    table.setAttribute("aria-expanded", String(opened.has(trip.id)));
    table.addEventListener("click", () => toggleTable(trip, i, error));
    actions.append(table);
    const gift = button(data.sample ? "看看示例小画" : "收下这一天", "pill");
    gift.addEventListener("click", async () => {
      if (gift.disabled) return;
      gift.disabled = true;
      error.textContent = "";
      try { await window.TGDayGift.open(trip, {appName, sample: data.sample}); }
      catch (e) { error.textContent = e.message || "小画没生成出来，请再试一次。"; }
      finally { gift.disabled = false; }
    });
    actions.append(gift);
    card.append(head, node("h3", trip.title),
      node("p", trip.stops.map(s => `${s.icon || "📍"} ${s.name}`).join(" → "), "trip-stops"),
      node("p", `${trip.stop_count} 站 · ${trip.km} 公里 · 路上 ${trip.travel_min} 分钟`, "soft trip-facts"));
    // 示例不是自己的记录：不能打心、写感想、删除
    if (!data.sample) {
      head.append(hearts(trip, i, error));
      card.append(noteBlock(trip, i));
      const remove = button("删除", "pill");
      remove.addEventListener("click", async () => {
        if (!confirm("把这次出行从足迹里删掉？")) return;
        try { await api(tripUrl(trip), {method: "DELETE"}); await load(); }
        catch (e) { error.textContent = e.message; }
      });
      actions.append(remove);
    }
    card.append(actions, error);
    if (opened.has(trip.id)) card.append(tableBlock(trip));
    // 点卡片的空白处：地图上只看这一次；再点一次恢复全部
    card.addEventListener("click", e => {
      if (e.target.closest("button, input, a")) return;
      focused = focused === i ? null : i;
      if (fly) fly.focus(focused);
      [...$("#timeline").children].forEach((el, k) => el.classList.toggle("focused", k === focused));
    });
    return card;
  }

  // ---------- 导出 ----------
  async function exportPoster() {
    const b = $("#export-poster"), label = b.textContent, poster = {app_name: appName, sample: data.sample, stats: data.stats, trips: data.trips};
    b.textContent = "正在生成海报…";
    b.disabled = true;
    $("#export-error").textContent = "";
    try {
      // 地图能用：在屏幕外另开一张深色地图、画好飞线、把画面拷出来（3–5 秒）；不能用就用星空底
      const shot = window.AMap ? await TGFlyMap.snapshot(data.trips) : null;
      const canvas = document.createElement("canvas");
      let url;
      TGPoster.draw(canvas, poster, shot);
      try { url = canvas.toDataURL("image/png"); }
      catch (e) {
        // 个别浏览器不让导出带地图画面的图：改用星空底再画一次
        TGPoster.draw(canvas, poster, null);
        url = canvas.toDataURL("image/png");
      }
      $("#poster-image").src = url;
      $("#poster-download").href = url;
      $("#poster-layer").hidden = false;
    } catch (e) { $("#export-error").textContent = "海报没生成出来，请再试一次。"; }
    finally { b.textContent = label; b.disabled = false; }
  }
  $("#export-poster").addEventListener("click", exportPoster);
  $("#print-page").addEventListener("click", () => window.print());
  $("#poster-close").addEventListener("click", () => { $("#poster-layer").hidden = true; });
  $("#show-sample").addEventListener("click", async () => {
    const generation = ++loadGeneration;
    refreshWanted = false;
    $("#sample-error").textContent = "";
    try {
      const sample = await api("/api/trips-sample");
      if (generation !== loadGeneration) return;
      data = sample;
      reset();
    } catch (e) { if (generation === loadGeneration) $("#sample-error").textContent = `示例没加载出来：${e.message}`; }
  });
  $("#leave-sample").addEventListener("click", load);
  window.addEventListener("pageshow", event => {
    if (!event.persisted) return;  // 正常首次加载已经读过，只有浏览器恢复旧页面才补读
    refreshWanted = true;
    refreshAfterReturn();
  });

  (async () => {
    // 先拿配置（地图的 key、产品名），拿不到也照常显示记录
    config = await api("/api/config").catch(() => ({}));
    if (config.app_name) appName = config.app_name;
    await load();
  })();
})();
