/* 就在附近：点一下用现在的位置，只排走路能到的地方。
   位置只在点了以后取一次；手机给的是 GPS 坐标，先换算成高德坐标（coord.js），再写进发给智能体的那句话。 */
(() => {
  const containers = [...document.querySelectorAll("[data-nearby]")];
  let blocked = false, locating = false, activeLocation = null;
  const node = (tag, text, className = "") => {
    const el = document.createElement(tag);
    if (text != null) el.textContent = text;
    if (className) el.className = className;
    return el;
  };

  function render() {
    for (const container of containers) {
      const main = node("button", null, "nearby-main"), easy = node("button", "轻松逛 2 小时", "nearby-easy");
      const row = node("div", null, "nearby-row");
      main.type = easy.type = "button";
      main.dataset.nearby = "";
      easy.dataset.nearby = "easy";  // 给不想跑远、不想太累的人
      main.append("📍 就在附近玩", node("small", locating ? "正在获取你的位置…" : "用你现在的位置，找走路能到的地方"));
      main.disabled = easy.disabled = blocked || locating;
      row.append(main, easy);
      container.replaceChildren(row, node("p", "只在你点了以后获取一次位置，用来找附近的地方。", "nearby-hint"));
    }
  }
  function setBusy(value) {
    blocked = value;
    if (value) {
      // 开始别的对话后，不让迟到的位置再自动发起排程。
      activeLocation = null;
      locating = false;
    }
    render();
  }
  function say(text) {
    addMsg("error", esc(text));
    if (isMobile()) setTab("chat");  // 手机上提示在"对话"页，切过去才看得见
  }
  function locate(easy) {
    if (busy || blocked || locating) return;
    const request = {};
    activeLocation = request;
    const finish = () => {
      if (activeLocation !== request) return false;
      activeLocation = null;
      locating = false;
      render();
      return true;
    };
    const failed = () => {
      if (!finish()) return;
      say("没拿到你的位置。直接告诉我你在哪也行，比如「我在国家会展中心」。");
    };
    if (!navigator.geolocation) { failed(); return; }
    locating = true;
    render();
    navigator.geolocation.getCurrentPosition(position => {
      if (!finish()) return;
      const {longitude, latitude} = position.coords;
      if (TGCoord.outOfChina(longitude, latitude)) { say("目前只支持中国大陆的城市（地图数据来自高德）。"); return; }
      const [lng, lat] = TGCoord.wgsToGcj(longitude, latitude);
      const hour = new Date().getHours();
      const period = easy ? "2 小时，轻松一点、少走路" : hour < 11 ? "一上午" : hour < 17 ? "一下午" : "一晚上";
      send(`今天我在这里（坐标 ${lng.toFixed(6)},${lat.toFixed(6)}），想就在附近 1 公里内、走路能到的地方玩${period}，直接排`);
    }, failed, {enableHighAccuracy: true, timeout: 8000, maximumAge: 60000});
  }
  document.addEventListener("click", e => {
    const button = e.target.closest("[data-nearby]");
    if (button && button.tagName === "BUTTON") locate(button.dataset.nearby === "easy");
  });
  window.TGNearby = {setBusy};
  render();
})();
