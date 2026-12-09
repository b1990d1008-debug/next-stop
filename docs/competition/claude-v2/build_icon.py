"""下一站图标构建脚本（Claude 2026-11-16 原创，v2）。

图形含义：一个站点圆环，带一个指向前方的尖——“下一站”。不含文字，不是首字方块。
同一组几何参数生成：
- frontend/static/brand/mark.svg            透明底矢量图标（顶栏、浏览器标签页）
- frontend/static/brand/mark-512.png        透明底 PNG（材料用）
- frontend/static/brand/favicon-32.png      透明底 PNG（不支持 SVG 图标的浏览器）
- frontend/static/brand/apple-touch-icon.png 180×180 不透明（手机主屏；系统自己裁圆角）

透明 PNG 的做法：同一张 SVG 分别放在白底和黑底上用 Firefox 截图，按两张图的差算出透明度，
不需要额外的 SVG 渲染库。依赖 Pillow（独立虚拟环境，不属于项目依赖）和系统 Firefox。
"""

from __future__ import annotations

import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "frontend" / "static" / "brand"
ACCENT = "#FF6B35"  # 与产品界面 app.css 的 --accent 相同


def pin_path(cx=26.0, cy=32.0, r=21.0, tip=62.0, hole=9.5, tip_round=3.5) -> str:
    """圆环 + 朝右的尖。尖的两条边与圆相切，尖端带小圆角。"""
    a = math.acos(r / (tip - cx))
    x, dy = cx + r * math.cos(a), r * math.sin(a)
    ux, uy = tip - x, dy
    n = math.hypot(ux, uy)
    bx, by = tip - ux / n * tip_round, uy / n * tip_round
    return (
        f"M{x:.2f} {cy - dy:.2f}L{bx:.2f} {cy - by:.2f}Q{tip:g} {cy:g} {bx:.2f} {cy + by:.2f}"
        f"L{x:.2f} {cy + dy:.2f}A{r:g} {r:g} 0 1 1 {x:.2f} {cy - dy:.2f}Z"
        f"M{cx - hole:g} {cy:g}a{hole:g} {hole:g} 0 1 0 {2 * hole:g} 0a{hole:g} {hole:g} 0 1 0 {-2 * hole:g} 0Z"
    )


def mark_svg(color=ACCENT) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" role="img" aria-label="下一站">'
        f'<path fill="{color}" fill-rule="evenodd" d="{pin_path()}"/></svg>\n'
    )


def touch_svg() -> str:
    # 主屏图标：品牌橙底 + 白色图形，四周留白让系统裁圆角后不贴边
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
        f'<rect width="64" height="64" fill="{ACCENT}"/>'
        f'<g transform="translate(32 32) scale(.74) translate(-33.5 -32)"><path fill="#fff" fill-rule="evenodd" d="{pin_path()}"/></g></svg>\n'
    )


def shot(svg: str, size: int, bg: str, work: Path):
    from PIL import Image

    import base64

    page = work / "p.html"
    data = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    page.write_text(
        f'<!doctype html><body style="margin:0;background:{bg}">'
        f'<img style="display:block" width="{size}" height="{size}" src="data:image/svg+xml;base64,{data}">',
        encoding="utf-8",
    )
    png = work / "s.png"
    env = dict(os.environ, HOME=str(work / "home"), MOZ_HEADLESS="1")
    (work / "home").mkdir(exist_ok=True)
    (work / "prof").mkdir(exist_ok=True)
    win = max(size, 640)  # 窗口太小时 Firefox 截图不可靠，统一开大窗口再裁左上角
    subprocess.run(["firefox", "--headless", "--no-remote", "--profile", str(work / "prof"), "--screenshot", str(png),
                    f"--window-size={win},{win}", page.as_uri()], env=env, check=True, timeout=120,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return Image.open(png).convert("RGB").crop((0, 0, size, size))


def transparent_png(svg: str, size: int, work: Path):
    from PIL import Image

    white, black = shot(svg, size, "#fff", work), shot(svg, size, "#000", work)
    out = Image.new("RGBA", (size, size))
    wp, bp, op = white.load(), black.load(), out.load()
    for y in range(size):
        for x in range(size):
            w, b = wp[x, y], bp[x, y]
            alpha = 255 - max(w[i] - b[i] for i in range(3))
            if alpha <= 0:
                op[x, y] = (0, 0, 0, 0)
            else:
                op[x, y] = tuple(min(255, round(b[i] * 255 / alpha)) for i in range(3)) + (alpha,)
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "mark.svg").write_text(mark_svg(), encoding="utf-8")
    work = Path(tempfile.mkdtemp(prefix="nsicon-"))
    try:
        transparent_png(mark_svg(), 512, work).save(OUT / "mark-512.png", optimize=True)
        transparent_png(mark_svg(), 32, work).save(OUT / "favicon-32.png", optimize=True)
        shot(touch_svg(), 180, "#fff", work).save(OUT / "apple-touch-icon.png", optimize=True)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    for f in sorted(OUT.iterdir()):
        print(f.name, f.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
