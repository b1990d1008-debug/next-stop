/* 足迹海报：一张 1080×1440 的图。
   draw(canvas, data, mapCanvas)：
   - 有 mapCanvas（TGFlyMap.snapshot 拿到的深色地图画面，上面已经有飞线）→ 用它铺满当底；
   - 没有（拿不到地图画面时）→ 改用星空底，自己把飞线画出来。两种都能导出。 */
(function () {
  const W = 1080, H = 1440;
  const COLORS = ["#7cc4ff", "#ffd166", "#ff8fab", "#9be564", "#c9a7ff", "#ff9f5a"];
  const FONT = '"PingFang SC","Microsoft YaHei","Noto Sans SC",sans-serif';
  const SOFT = "#9fb3e8";
  const INK = "rgba(8,12,34,0.94)";
  const TAU = Math.PI * 2;

  // 固定种子的伪随机：同样的数据每次画出同样的星空
  function rand(seed) {
    let s = seed;
    return () => (s = (s * 16807) % 2147483647) / 2147483647;
  }
  // 太长就截断，末尾加 …
  function fit(ctx, text, maxW) {
    if (ctx.measureText(text).width <= maxW) return text;
    let t = text;
    while (t.length > 1 && ctx.measureText(t + "…").width > maxW) t = t.slice(0, -1);
    return t + "…";
  }
  function dots(d) { return (d || "").replace(/-/g, "."); }
  function points(trip) {
    return (trip.stops || [])
      .map(s => String(s.location || "").split(",").map(Number))
      .filter(p => p.length === 2 && isFinite(p[0]) && isFinite(p[1]) && (p[0] || p[1]));
  }
  // 圆角矩形（不用 ctx.roundRect，老一点的手机浏览器没有）
  function box(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.arcTo(x + w, y, x + w, y + h, r);
    ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r);
    ctx.arcTo(x, y, x + w, y, r);
    ctx.closePath();
  }

  // 底 A：深色地图铺满，上下各压一层渐变，字才看得清
  function mapBackground(ctx, mapCanvas) {
    ctx.fillStyle = "#0b1026"; ctx.fillRect(0, 0, W, H);
    const s = Math.max(W / mapCanvas.width, H / mapCanvas.height);
    const dw = mapCanvas.width * s, dh = mapCanvas.height * s;
    ctx.drawImage(mapCanvas, (W - dw) / 2, (H - dh) / 2, dw, dh);
    let g = ctx.createLinearGradient(0, 0, 0, 380);
    g.addColorStop(0, INK); g.addColorStop(0.55, "rgba(8,12,34,0.72)"); g.addColorStop(1, "rgba(8,12,34,0)");
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, 380);
    g = ctx.createLinearGradient(0, 850, 0, 990);
    g.addColorStop(0, "rgba(8,12,34,0)"); g.addColorStop(1, INK);
    ctx.fillStyle = g; ctx.fillRect(0, 850, W, 140);
    ctx.fillStyle = INK; ctx.fillRect(0, 990, W, H - 990);
  }

  // 底 B：星空 + 自己画的飞线（只画去得最多的那座城市）
  function starBackground(ctx, trips, city) {
    const bg = ctx.createLinearGradient(0, 0, 0, H);
    bg.addColorStop(0, "#0d1330"); bg.addColorStop(1, "#1d2a5c");
    ctx.fillStyle = bg; ctx.fillRect(0, 0, W, H);
    const r = rand(20261121);
    ctx.fillStyle = "#fff";
    for (let i = 0; i < 140; i++) {
      const alpha = 0.15 + r() * 0.45, sx = r() * W, sy = r() * H, sr = 0.6 + r() * 1.2;
      ctx.globalAlpha = alpha;
      ctx.beginPath(); ctx.arc(sx, sy, sr, 0, TAU); ctx.fill();
    }
    ctx.globalAlpha = 1;

    const X = 72, Y = 350, BW = 936, BH = 600, PAD = 70;
    ctx.fillStyle = "rgba(255,255,255,0.04)"; ctx.strokeStyle = "rgba(255,255,255,0.10)"; ctx.lineWidth = 2;
    box(ctx, X, Y, BW, BH, 28); ctx.fill(); ctx.stroke();
    const lines = trips.map((t, i) => ({
      color: COLORS[i % COLORS.length],
      pts: (!city || t.city === city) ? points(t) : [],
    }));
    const all = lines.flatMap(l => l.pts);
    if (!all.length) {
      ctx.fillStyle = SOFT; ctx.font = `400 32px ${FONT}`; ctx.textAlign = "center";
      ctx.fillText("还没有带坐标的地点", X + BW / 2, Y + BH / 2);
      ctx.textAlign = "left";
      return;
    }
    // 经度按纬度压一下，不然上海会被横向拉宽
    const lat0 = all.reduce((s, p) => s + p[1], 0) / all.length;
    const k = Math.cos(lat0 * Math.PI / 180);
    const xs = all.map(p => p[0] * k), ys = all.map(p => p[1]);
    const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
    // 最小跨度 0.004 度（约 400 米）：只有一个点或点挤在一起时不会被放得巨大
    const spanX = Math.max(maxX - minX, 0.004), spanY = Math.max(maxY - minY, 0.004);
    const scale = Math.min((BW - 2 * PAD) / spanX, (BH - 2 * PAD) / spanY);
    const midX = (minX + maxX) / 2, midY = (minY + maxY) / 2;
    const px = p => [X + BW / 2 + (p[0] * k - midX) * scale, Y + BH / 2 - (p[1] - midY) * scale];
    for (const l of lines) {
      if (!l.pts.length) continue;
      const q = l.pts.map(px);
      ctx.strokeStyle = l.color; ctx.lineWidth = 4; ctx.lineJoin = "round"; ctx.lineCap = "round";
      ctx.shadowColor = l.color; ctx.shadowBlur = 14; ctx.globalAlpha = 0.85;
      ctx.beginPath();
      q.forEach((p, i) => {
        if (!i) return ctx.moveTo(p[0], p[1]);
        // 和网页地图上一样的弧线：控制点 = 中点朝垂直方向偏出去 0.22 倍的距离
        const a = q[i - 1];
        ctx.quadraticCurveTo((a[0] + p[0]) / 2 + (p[1] - a[1]) * 0.22, (a[1] + p[1]) / 2 - (p[0] - a[0]) * 0.22, p[0], p[1]);
      });
      ctx.stroke();
      ctx.globalAlpha = 1;
      for (const p of q) {
        ctx.shadowBlur = 14; ctx.fillStyle = l.color;
        ctx.beginPath(); ctx.arc(p[0], p[1], 9, 0, TAU); ctx.fill();
        ctx.shadowBlur = 0; ctx.fillStyle = "#fff";
        ctx.beginPath(); ctx.arc(p[0], p[1], 3, 0, TAU); ctx.fill();
      }
      ctx.shadowBlur = 0;
    }
  }

  function draw(canvas, data, mapCanvas) {
    const stats = data.stats || {}, trips = data.trips || [];
    const app = data.app_name || "下一站";
    const city = (stats.cities && stats.cities[0] && stats.cities[0].name) || "";
    const many = (stats.cities || []).length > 1;
    canvas.width = W; canvas.height = H;
    const ctx = canvas.getContext("2d");

    // 1 底
    if (mapCanvas && mapCanvas.width && mapCanvas.height) mapBackground(ctx, mapCanvas);
    else starBackground(ctx, trips, city);

    // 2 标题
    ctx.textBaseline = "alphabetic"; ctx.textAlign = "left";
    ctx.fillStyle = SOFT; ctx.font = `500 30px ${FONT}`;
    ctx.fillText(`${app} · 我的足迹${data.sample ? "（示例）" : ""}`, 72, 110);
    ctx.fillStyle = "#fff"; ctx.font = `800 96px ${FONT}`;
    ctx.fillText(fit(ctx, many ? "我的足迹" : `${city || "我的"}足迹`, 936), 72, 230);
    ctx.fillStyle = SOFT; ctx.font = `400 32px ${FONT}`;
    const d1 = dots(stats.first_date), d2 = dots(stats.last_date);
    ctx.fillText(d1 && d2 && d1 !== d2 ? `${d1} – ${d2}` : (d1 || d2 || ""), 72, 290);

    // 3 四个数字
    const km = Number(stats.km || 0);
    const nums = [
      [stats.trips || 0, "次出行"],
      [stats.places || 0, "个地方"],
      [km >= 100 ? Math.round(km) : km, "公里"],
      [(stats.cities || []).length, "座城市"],
    ];
    ctx.textAlign = "center";
    nums.forEach(([n, cap], i) => {
      const cx = 72 + 936 * (i + 0.5) / 4;
      ctx.fillStyle = "#fff"; ctx.font = `800 72px ${FONT}`; ctx.fillText(String(n), cx, 1060);
      ctx.fillStyle = SOFT; ctx.font = `400 28px ${FONT}`; ctx.fillText(cap, cx, 1106);
    });

    // 4 去的都是什么地方
    const icons = (stats.icons || []).slice(0, 6).map(x => `${x.icon} ×${x.count}`).join("    ");
    ctx.fillStyle = "rgba(255,255,255,0.9)"; ctx.font = `400 34px ${FONT}`;
    ctx.fillText(icons, W / 2, 1172);

    // 5 最近 3 次
    ctx.textAlign = "left";
    trips.slice(0, 3).forEach((t, i) => {
      const y = 1240 + i * 50;
      ctx.fillStyle = COLORS[i % COLORS.length];
      ctx.beginPath(); ctx.arc(84, y - 11, 9, 0, TAU); ctx.fill();
      ctx.fillStyle = "#fff"; ctx.font = `500 32px ${FONT}`;
      const n = t.stop_count != null ? t.stop_count : (t.stops || []).length;
      ctx.fillText(fit(ctx, `${dots(t.date).slice(5)} ${t.weekday || ""}  ${t.title || ""} · ${n} 站`, 890), 110, y);
    });
    if (trips.length > 3) {
      ctx.fillStyle = SOFT; ctx.font = `400 28px ${FONT}`;
      ctx.fillText(`…还有 ${trips.length - 3} 次`, 110, 1380);
    }

    // 6 落款
    ctx.fillStyle = "rgba(255,255,255,0.45)"; ctx.font = `400 24px ${FONT}`;
    ctx.fillText(`用「${app}」规划 · 地图和地点数据来自高德地图`, 72, 1414);
  }

  window.TGPoster = { draw, W, H };
})();
