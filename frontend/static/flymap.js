/* 足迹飞线图：深色地图 + 发光弧线 + 发光圆点（照着用户给的参考图做）。
   只用高德 JS API 2.0 自带的东西（Polyline、CircleMarker、自带的深色底图），不加任何新脚本。 */
(function () {
  const COLORS = ["#7cc4ff", "#ffd166", "#ff8fab", "#9be564", "#c9a7ff", "#ff9f5a"];
  const LINK = "#9ff3ff";                  // 城市和城市之间的大弧线
  const STYLE = "amap://styles/darkblue";  // 高德自带的「极夜蓝」底图
  const STEPS = 24;                        // 一条弧线切成多少小段

  function points(trip) {
    return (trip.stops || [])
      .map(s => String(s.location || "").split(",").map(Number))
      .filter(p => p.length === 2 && isFinite(p[0]) && isFinite(p[1]) && (p[0] || p[1]));
  }
  function middle(pts) {
    return [pts.reduce((s, p) => s + p[0], 0) / pts.length, pts.reduce((s, p) => s + p[1], 0) / pts.length];
  }
  // 自己把弧线上的点算出来，再用普通折线画。
  // 不用高德的 AMap.BezierCurve：它在地图拉远时创建、再放大以后会变成直线（Claude 实测过）。
  function curve(a, b, bend) {
    // 控制点：两点连线的中点，朝垂直方向偏出去（bend × 两点的距离）
    const cx = (a[0] + b[0]) / 2 - (b[1] - a[1]) * bend, cy = (a[1] + b[1]) / 2 + (b[0] - a[0]) * bend;
    const out = [];
    for (let i = 0; i <= STEPS; i++) {
      const t = i / STEPS, u = 1 - t;
      out.push([u * u * a[0] + 2 * u * t * cx + t * t * b[0], u * u * a[1] + 2 * u * t * cy + t * t * b[1]]);
    }
    return out;
  }
  // 一条发光的弧线 = 底下一条又粗又淡的 + 上面一条又细又亮的
  function arc(map, a, b, color, bend, bold) {
    const path = curve(a, b, bend);
    const glow = new AMap.Polyline({ path, strokeColor: color, strokeWeight: bold ? 11 : 8, strokeOpacity: 0.16, lineJoin: "round", lineCap: "round", zIndex: 40, bubble: true });
    const core = new AMap.Polyline({ path, strokeColor: color, strokeWeight: bold ? 2.4 : 1.8, strokeOpacity: 0.95, lineJoin: "round", lineCap: "round", zIndex: 41, bubble: true });
    map.add([glow, core]);
    return [glow, core];
  }
  // 一个发光的点 = 一圈淡淡的光晕 + 中间一个白芯
  function dot(map, p, color) {
    const halo = new AMap.CircleMarker({ center: p, radius: 9, fillColor: color, fillOpacity: 0.22, strokeWeight: 0, zIndex: 50, bubble: true });
    const core = new AMap.CircleMarker({ center: p, radius: 3.5, fillColor: "#ffffff", fillOpacity: 1, strokeColor: color, strokeWeight: 2, strokeOpacity: 0.9, zIndex: 51, bubble: true });
    map.add([halo, core]);
    return [halo, core];
  }

  // trips：足迹卡片，从新到旧（和接口返回的顺序一样）。
  // avoid：四边留白 [上, 下, 左, 右]（像素），不传就是四边各 50。
  function draw(map, trips, avoid) {
    const pad = avoid || [50, 50, 50, 50];
    const groups = trips.map((t, i) => {
      const color = COLORS[i % COLORS.length], pts = points(t), items = [];
      for (let k = 1; k < pts.length; k++) items.push(...arc(map, pts[k - 1], pts[k], color, 0.22, false));
      pts.forEach(p => items.push(...dot(map, p, color)));
      return { items, pts, city: t.city || "" };
    });
    // 换了城市：从上一次出行的中心画一条大弧线到这一次的中心（按时间从旧到新）
    const links = [];
    const old2new = groups.filter(g => g.pts.length).reverse();
    for (let k = 1; k < old2new.length; k++) {
      const a = old2new[k - 1], b = old2new[k];
      if (a.city && b.city && a.city !== b.city) links.push(...arc(map, middle(a.pts), middle(b.pts), LINK, 0.18, true));
    }
    const all = groups.flatMap(g => g.items).concat(links);
    // 第二个参数 true = 不要动画，直接跳过去（从全国跳到一条街时，动画又慢又晕）
    const fitAll = () => { if (all.length) map.setFitView(all, true, pad); };
    fitAll();
    return {
      count: all.length,
      // 只看第 i 次出行；传 null 恢复全部
      focus(i) {
        groups.forEach((g, k) => g.items.forEach(o => (i == null || k === i ? o.show() : o.hide())));
        links.forEach(o => (i == null ? o.show() : o.hide()));
        if (i == null) fitAll();
        else if (groups[i] && groups[i].items.length) map.setFitView(groups[i].items, true, [60, 60, 60, 60]);
      },
      clear() { map.remove(all); },
    };
  }

  // 给海报用：在屏幕外另开一张 3:4 的深色地图，画好飞线后把画面拷出来。
  // 返回 Promise：成功是一张 1080×1440 的 canvas；任何一步不行就是 null（海报会改用星空底）。
  function snapshot(trips) {
    return new Promise(resolve => {
      const dpr = window.devicePixelRatio || 1;
      const box = document.createElement("div");
      // 按屏幕倍率缩小容器，这样地图画布正好是 1080×1440 个真实像素（3 倍屏的手机也不会爆内存）
      box.style.cssText = `position:fixed;left:-99999px;top:0;width:${1080 / dpr}px;height:${1440 / dpr}px`;
      document.body.appendChild(box);
      let done = false, map = null;
      const finish = canvas => {
        if (done) return;
        done = true;
        resolve(canvas);
        setTimeout(() => { try { map && map.destroy(); } catch (e) {} box.remove(); }, 0);
      };
      try {
        // preserveDrawingBuffer：让地图画面可以被拷出来（默认拷出来是空白）
        map = new AMap.Map(box, { mapStyle: STYLE, viewMode: "2D", zoom: 11, center: [121.47, 31.23], WebGLParams: { preserveDrawingBuffer: true } });
      } catch (e) { return finish(null); }
      map.on("complete", () => {
        // 上面留给标题、下面留给数字：飞线落在海报 360–840 这一段里
        draw(map, trips, [360 / dpr, 600 / dpr, 70 / dpr, 70 / dpr]);
        setTimeout(() => {
          try {
            const src = box.querySelector("canvas");
            const copy = document.createElement("canvas");
            copy.width = src.width; copy.height = src.height;
            const ctx = copy.getContext("2d");
            ctx.drawImage(src, 0, 0);
            // 抽 4 个点看看是不是真的有画面（全透明 = 没拷到）
            const seen = [[0.5, 0.5], [0.2, 0.3], [0.8, 0.7], [0.3, 0.8]].some(([x, y]) =>
              ctx.getImageData(Math.floor(copy.width * x), Math.floor(copy.height * y), 1, 1).data[3] > 0);
            finish(seen ? copy : null);
          } catch (e) { finish(null); }
        }, 3000);   // 等底图的路网和文字画出来
      });
      setTimeout(() => finish(null), 12000);   // 12 秒还没好就放弃
    });
  }

  window.TGFlyMap = { draw, snapshot, STYLE, COLORS };
})();
