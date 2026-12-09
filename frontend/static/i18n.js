/* 中英文切换模块（中文 / English），需在 safe-storage.js 之后加载。
   默认中文；切换后保存到 localStorage（iframe 受限时由 safe-storage.js 自动降级到内存），
   更新页面静态文案并通知业务脚本重绘动态内容。 */
(() => {
  const STORAGE_KEY = "tg_lang";
  const listeners = new Set();
  const zhCache = new WeakMap();

  function readStored() {
    try {
      const v = localStorage.getItem(STORAGE_KEY);
      return v === "en" ? "en" : "zh";
    } catch {
      return "zh";
    }
  }

  let current = readStored();
  let switchedOnce = current === "en";

  const STATIC_TEXT = [
    ["[data-app-tagline]", "One sentence, full-day plan in seconds"],
    ['#tabs button[data-tab="chat"]', "Chat"],
    ['#tabs button[data-tab="plan"]', null], // 保留内部 dot span
    ["#show-inspire", "Inspire"],
    ["#to-me span", " Footprints"],
    ["#new-trip", "New Trip"],
    ["#welcome h2", "Where to next?"],
    ["#welcome > p", "Tell me your date, starting point, and interests. I'll plan real places, routes, and events with Amap data."],
    ["#show-making", "See how it's made ›"],
    ['#speed button[data-speed="fast"]', "⚡ Fast"],
    ['#speed button[data-speed="fine"]', "🎯 Detailed"],
    ["#compare-link", "Compare ›"],
    ['.workspace-tools button[data-guide-import]', "Import Guide"],
    ['.workspace-tools button[data-plancheck]', "Check My List"],
    ['.workspace-tools button[data-suggestions]', "Feedback"],
    ["#send", "Send"],
    ["#back-to-mine", "← Back to My Plan"],
    ["#nomap", "Loading map…"],
    [".import-inspire", "Paste a guide to build my plan"],
    ["#editor-section h2", "Editor's Picks"],
    ["#creator-section h2", "Creator Guides"],
    ['#guide-sort button[data-sort="hot"]', "Popular"],
    ['#guide-sort button[data-sort="new"]', "Newest"],
    ["#saved-section h2", "Saved & My Guides"],
    ["#back-to-chat", "Continue Chat / Edit Plan"],
    [".dialog-close", "Close"],
    // me.html
    ["header.top h1", "My Footprints"],
    ['header.top a[href="/"]', "← Back to Planner"],
    ["#sample-banner span", "Sample data — not your own record"],
    ["#leave-sample", "Hide Sample"],
    ["#map-fail", "Map didn't load; your trip records below still work."],
    ["#empty h2", "No footprints yet"],
    ["#empty p.soft", 'After a trip, click "✅ Visited, Save Footprint" on the itinerary page to build your map.'],
    ["#show-sample", "View Sample Footprints"],
    ["#export-poster", "🖼️ Export Poster"],
    ["#print-page", "🖨️ Print / Save PDF"],
    ["#poster-layer > p.soft", "Long-press the image to save on mobile"],
    ["#poster-download", "Download Image"],
    ["#poster-close", "Close"],
    // compare.html
    ["#start", "Start Compare"],
    ['article.side.fast h2', "⚡ Fast"],
    ['article.side.fine h2', "🎯 Detailed"],
    ["#comparison h2", "Side-by-Side Comparison"],
    ["#comparison .footnote", "All numbers are counted by code, not self-reported by the models. Pick what fits your schedule."],
    ["#summary-title", "Cumulative Stats"],
  ];

  const STATIC_HTML = [
    [".random-guide", '🎲 Surprise Me<small>No typing — pick a theme and let me plan</small>'],
    [".plancheck-entry", '📝 Check My Own List<small>You pick the spots, I calculate timing & routes</small>'],
  ];

  const STATIC_PLACEHOLDER = [
    ["#input", "e.g., Tomorrow 10:00 from Jing'an Temple, coffee, art exhibition, and Shanghai dinner around ¥250"],
    ["#prompt", "Or write your own prompt: date, start time, starting point, and what you'd like to do"],
  ];

  const STATIC_ATTRS = [
    ["#buddy", "title", "Choose a travel buddy"],
    ["#new-trip", "title", "Clear and start over"],
    ["#speed .seg", "aria-label", "Speed"],
    [".workspace-tools", "aria-label", "Trip tools"],
    ["#making-studio", "aria-label", "Trip canvas"],
    ["#city", "aria-label", "City"],
    [".dialog-close", "aria-label", "Close"],
    ["#poster-image", "alt", "Footprint poster"],
    ["#poster-download", "download", "my-footprints.png"],
  ];

  const STATIC_LEGEND = ["Walk", "Subway", "Bus", "Drive"];
  const attrCache = new WeakMap();
  let origTitle = null;

  function setTextWithCache(el, enText) {
    if (!el || enText == null) return;
    if (!zhCache.has(el)) zhCache.set(el, el.textContent);
    el.textContent = current === "en" ? enText : zhCache.get(el);
  }

  function setHtmlWithCache(el, enHtml) {
    if (!el) return;
    if (!zhCache.has(el)) zhCache.set(el, el.innerHTML);
    el.innerHTML = current === "en" ? enHtml : zhCache.get(el);
  }

  function setPlaceholderWithCache(el, enText) {
    if (!el) return;
    if (!zhCache.has(el)) zhCache.set(el, el.getAttribute("placeholder") || "");
    el.setAttribute("placeholder", current === "en" ? enText : zhCache.get(el));
  }

  function setAttrWithCache(el, attr, enText) {
    if (!el) return;
    let map = attrCache.get(el);
    if (!map) { map = new Map(); attrCache.set(el, map); }
    if (!map.has(attr)) map.set(attr, el.getAttribute(attr) ?? "");
    el.setAttribute(attr, current === "en" ? enText : map.get(attr));
  }

  function applyStatic() {
    document.documentElement.lang = current === "en" ? "en" : "zh-CN";
    if (origTitle === null) origTitle = document.title;
    if (document.getElementById("duel")) {
      document.title = current === "en" ? "One Prompt, Two Brains · Next Stop" : origTitle;
    } else if (document.getElementById("flymap")) {
      document.title = current === "en" ? "My Footprints" : origTitle;
    }
    const btn = document.getElementById("lang-toggle");
    if (btn) {
      btn.textContent = current === "en" ? "中文" : "EN";
      btn.setAttribute("aria-label", current === "en" ? "切换到中文" : "Switch to English");
    }

    // 品牌名（仅在默认“下一站”时切英文，避免覆盖自定义品牌名）
    const appNameEl = document.querySelector("[data-app-name]");
    if (appNameEl) {
      if (!zhCache.has(appNameEl)) zhCache.set(appNameEl, appNameEl.textContent);
      const orig = zhCache.get(appNameEl);
      if (orig === "下一站") appNameEl.textContent = current === "en" ? "Next Stop" : orig;
    }

    for (const [sel, enText] of STATIC_TEXT) {
      if (enText == null) continue;
      // compare.html 的 header.top h1 与 me.html 不同
      if (sel === "header.top h1" && document.getElementById("duel")) {
        setTextWithCache(document.querySelector(sel), "One Prompt, Two Brains");
        continue;
      }
      document.querySelectorAll(sel).forEach((el) => setTextWithCache(el, enText));
    }

    const subtitle = document.querySelector("header.top .subtitle");
    if (subtitle) {
      setTextWithCache(subtitle, "Same tools & real Amap data. Fast finishes immediately; Detailed double-checks.");
    }

    const planTab = document.querySelector('#tabs button[data-tab="plan"]');
    if (planTab && planTab.firstChild && planTab.firstChild.nodeType === 3) {
      if (!zhCache.has(planTab)) zhCache.set(planTab, planTab.firstChild.textContent);
      planTab.firstChild.textContent = current === "en" ? "Plan" : zhCache.get(planTab);
    }

    const cityLabel = document.getElementById("city-row");
    if (cityLabel && cityLabel.firstChild && cityLabel.firstChild.nodeType === 3) {
      if (!zhCache.has(cityLabel)) zhCache.set(cityLabel, cityLabel.firstChild.textContent);
      cityLabel.firstChild.textContent = current === "en" ? "City " : zhCache.get(cityLabel);
    }

    const communityHeading = document.querySelector(".guide-section-title h2");
    if (communityHeading) setTextWithCache(communityHeading, "Community Guides");

    for (const [sel, enHtml] of STATIC_HTML) {
      document.querySelectorAll(sel).forEach((el) => setHtmlWithCache(el, enHtml));
    }
    for (const [sel, enPh] of STATIC_PLACEHOLDER) {
      document.querySelectorAll(sel).forEach((el) => setPlaceholderWithCache(el, enPh));
    }
    for (const [sel, attr, enVal] of STATIC_ATTRS) {
      document.querySelectorAll(sel).forEach((el) => setAttrWithCache(el, attr, enVal));
    }

    const legendSpans = document.querySelectorAll("#legend > span");
    legendSpans.forEach((span, idx) => {
      const node = span.lastChild;
      if (node && node.nodeType === 3 && STATIC_LEGEND[idx]) {
        if (!zhCache.has(span)) zhCache.set(span, node.textContent);
        node.textContent = current === "en" ? STATIC_LEGEND[idx] : zhCache.get(span);
      }
    });
  }

  function setLang(next) {
    const normalized = next === "en" ? "en" : "zh";
    if (normalized === current) {
      applyStatic();
      return current;
    }
    current = normalized;
    switchedOnce = true;
    try { localStorage.setItem(STORAGE_KEY, current); } catch { /* ignore */ }
    applyStatic();
    listeners.forEach((fn) => {
      try { fn(current); } catch { /* ignore */ }
    });
    return current;
  }

  function bindButton() {
    const btn = document.getElementById("lang-toggle");
    if (btn && !btn.dataset.i18nBound) {
      btn.dataset.i18nBound = "1";
      btn.addEventListener("click", () => setLang(current === "en" ? "zh" : "en"));
    }
    applyStatic();
  }

  const translate = (zh, en) => (current === "en" ? en : zh);
  window.TGI18n = {
    lang: () => current,
    isEn: () => current === "en",
    shouldSendLang: () => switchedOnce || current === "en",
    t: translate,
    tr: translate,
    setLang,
    toggle: () => setLang(current === "en" ? "zh" : "en"),
    applyStatic,
    onChange: (fn) => { listeners.add(fn); return () => listeners.delete(fn); },
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bindButton);
  } else {
    bindButton();
  }
})();
