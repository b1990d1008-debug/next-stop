// 直接展示高德返回的顺序步骤，旧行程不补造地铁口。
(() => {
  "use strict";
  const esc = value => String(value).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const icons = {walk:"步行", entrance:"进站", subway:"地铁", bus:"公交", railway:"铁路", exit:"出站", transfer:"换乘", drive:"打车", ride:"骑行", notice:"提示"};
  function render(travel) {
    if (!travel || travel.error) return "";
    const detailed = Array.isArray(travel.details) ? travel.details.filter(item => item && typeof item.text === "string" && item.text.trim()) : [];
    const legacy = Array.isArray(travel.steps) ? travel.steps.filter(item => typeof item === "string" && item.trim()) : [];
    const items = detailed.length ? detailed : legacy.map(text => ({kind:"", text}));
    if (!items.length) return "";
    const fallback = !detailed.length && travel.mode === "公共交通"
      ? '<p class="travel-detail-note">这份行程未保存地铁口详情，请打开高德导航核对。</p>' : "";
    const rows = items.map(item => `<li>${icons[item.kind] ? `<span class="travel-step-kind">${icons[item.kind]}</span>` : ""}<span>${esc(item.text)}</span></li>`).join("");
    const source = travel.estimated ? "距离按坐标估算，出发前请用导航核对实际走法。" : "路线来自高德，出发前请用导航核对现场通行情况。";
    const hint = travel.mode === "公共交通" ? "上下车 · 换乘 · 步行" : travel.mode || "怎么走";
    return `<details class="travel-details"><summary>查看交通详情<span>${esc(hint)}</span></summary><ol>${rows}</ol>${fallback}<p class="travel-detail-source">${source}</p></details>`;
  }
  window.TGTravel = {render};
})();
