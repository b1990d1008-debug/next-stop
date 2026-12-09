"""下一站 A3 海报 v2 构建脚本（Claude 2026-11-16 从零重新构思）。

主视觉：深色底上一个大圆（放大的“站点圆环”），圆里是一张抽象的城市示意图；
一句话（橙色气泡）变成一条橙色线路，穿过示意图上的几个站点，最后到达右下角的
“下一站”——留给体验二维码的圆环。插画是艺术示意，不是真实地图或路线。

输出：
- poster-v2.svg                    可编辑矢量源（文字仍是文字，可导入 Penpot / Inkscape 等继续编辑）
- out/xiayizhan-poster-v2-A3.png   3508×4961，300DPI
- out/xiayizhan-poster-v2-A3.pdf   297×420mm（嵌入上面的 300DPI 图）

依赖：Pillow（独立虚拟环境，不属于项目依赖）、系统 Firefox、Noto Sans/Serif CJK SC 字体。
用法：<独立venv>/bin/python docs/competition/claude-v2/build_poster.py [--svg-only]
"""

from __future__ import annotations

import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_icon import pin_path  # noqa: E402  图标与海报共用同一个图形

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
W, H = 3508, 4961

NAVY = "#141826"
CREAM = "#F4EEE2"
PAPER = "#F8F3E9"   # 圆内示意图的底色（街道）
BLOCK = ["#EEE6D7", "#EAE1D0", "#F1EADD", "#E6DCCA"]
PARK = "#D3E2CF"
TREE = "#B5CFB3"
WATER = "#BCDAD6"
WATER_LINE = "#9FC8C3"
GLYPH = "#CDBFA6"   # 地标线稿
ACCENT = "#FF6B35"
GOLD = "#F6B93B"
SOFT = "#B9B6AE"    # 深底上的次要文字

SERIF = "'Noto Serif CJK SC','Source Han Serif SC',serif"
SANS = "'Noto Sans CJK SC','Source Han Sans SC',sans-serif"

CX, CY, R = 2170, 2880, 1480          # 大圆
QX, QY, QR = 2900, 4260, 420          # 二维码圆环（中心线半径）


def rounded_path(pts, radius):
    """折线拐角换成圆弧，得到地铁图那种线形。"""
    d = [f"M{pts[0][0]:.1f} {pts[0][1]:.1f}"]
    for i in range(1, len(pts) - 1):
        p0, p1, p2 = pts[i - 1], pts[i], pts[i + 1]
        v1 = (p0[0] - p1[0], p0[1] - p1[1])
        v2 = (p2[0] - p1[0], p2[1] - p1[1])
        l1, l2 = math.hypot(*v1), math.hypot(*v2)
        cosang = max(-1, min(1, (v1[0] * v2[0] + v1[1] * v2[1]) / (l1 * l2)))
        ang = math.acos(cosang)
        cut = min(radius / math.tan(ang / 2), l1 / 2, l2 / 2)
        r = cut * math.tan(ang / 2)
        a = (p1[0] + v1[0] / l1 * cut, p1[1] + v1[1] / l1 * cut)
        b = (p1[0] + v2[0] / l2 * cut, p1[1] + v2[1] / l2 * cut)
        sweep = 1 if v1[0] * v2[1] - v1[1] * v2[0] < 0 else 0
        d.append(f"L{a[0]:.1f} {a[1]:.1f}A{r:.1f} {r:.1f} 0 0 {sweep} {b[0]:.1f} {b[1]:.1f}")
    d.append(f"L{pts[-1][0]:.1f} {pts[-1][1]:.1f}")
    return "".join(d)


def text(x, y, s, size, fill=CREAM, family=SANS, weight=400, anchor="start", spacing=0, opacity=1, extra=""):
    ls = f' letter-spacing="{spacing}"' if spacing else ""
    op = f' fill-opacity="{opacity}"' if opacity != 1 else ""
    return (f'<text x="{x}" y="{y}" font-family="{family}" font-size="{size}" font-weight="{weight}" '
            f'fill="{fill}" text-anchor="{anchor}"{ls}{op}{extra}>{s}</text>')


def pill(cx, y, title, caption=None, align="middle", caption_gap=78):
    """站点标签：深色胶囊里一行标题；下面可带一行小字。align 决定以 cx 为中点还是右端。"""
    size, pad, h = 76, 46, 118
    w = len(title) * size + pad * 2
    x = cx - w / 2 if align == "middle" else cx - w
    out = [f'<rect x="{x:.0f}" y="{y}" width="{w}" height="{h}" rx="{h / 2}" fill="{NAVY}"/>',
           text(x + w / 2, y + 86, title, size, CREAM, SANS, 700, "middle")]
    if caption:
        ax = cx if align == "middle" else cx - 8
        out.append(text(ax, y + h + caption_gap, caption, 46, NAVY, SANS, 500, "middle" if align == "middle" else "end",
                        opacity=.82))
    return "".join(out)


def city_map():
    """圆里的抽象城市：斜向街区、一条河、一片公园、几处地标线稿。全部是装饰，不对应真实地点。"""
    rnd = random.Random(20261116)
    out = [f'<rect x="{CX - R}" y="{CY - R}" width="{2 * R}" height="{2 * R}" fill="{PAPER}"/>']
    # 街区：整体转一个角度，留出的缝就是街道
    ang, cw, ch, gap = -14, 318, 236, 40
    out.append(f'<g transform="rotate({ang} {CX} {CY})">')
    park_cells = {(-2, -2), (-1, -2), (-2, -1)}
    skip = {(-3, 1), (2, 2), (-1, -3)}
    for i in range(-6, 7):
        for j in range(-8, 9):
            if (i, j) in skip:
                continue
            x, y = CX + i * cw + gap / 2, CY + j * ch + gap / 2
            fill = PARK if (i, j) in park_cells else rnd.choice(BLOCK)
            # 偶尔把一格拆成两小块，街区才不呆板
            if (i, j) not in park_cells and rnd.random() < .22:
                half = (cw - gap) / 2 - gap / 4
                out.append(f'<rect x="{x:.0f}" y="{y:.0f}" width="{half:.0f}" height="{ch - gap}" rx="16" fill="{fill}"/>')
                out.append(f'<rect x="{x + half + gap / 2:.0f}" y="{y:.0f}" width="{half:.0f}" height="{ch - gap}" rx="16" fill="{rnd.choice(BLOCK)}"/>')
            else:
                out.append(f'<rect x="{x:.0f}" y="{y:.0f}" width="{cw - gap}" height="{ch - gap}" rx="16" fill="{fill}"/>')
    # 公园里的树
    for (i, j) in sorted(park_cells):
        for _ in range(4):
            tx = CX + i * cw + rnd.uniform(70, cw - 70)
            ty = CY + j * ch + rnd.uniform(70, ch - 70)
            out.append(f'<circle cx="{tx:.0f}" cy="{ty:.0f}" r="{rnd.choice([26, 32, 38])}" fill="{TREE}"/>')
    out.append("</g>")
    # 河：一条宽带子，里面两道细水纹
    river = "M3760 3080C3260 3170 2960 3420 2740 3760S2360 4260 2240 4560"
    out.append(f'<path d="{river}" fill="none" stroke="{PAPER}" stroke-width="290"/>')
    out.append(f'<path d="{river}" fill="none" stroke="{WATER}" stroke-width="230"/>')
    for off in (-52, 44):
        out.append(f'<path d="{river}" fill="none" stroke="{WATER_LINE}" stroke-width="7" stroke-dasharray="120 90" '
                   f'stroke-linecap="round" transform="translate({off} {off * .55:.0f})"/>')
    # 地标线稿：只表示“这里有个去处”，不画任何真实建筑
    g = f'fill="none" stroke="{GLYPH}" stroke-width="13" stroke-linecap="round" stroke-linejoin="round"'
    # 带柱廊的房子
    out.append(f'<g {g} transform="translate(1040 2330)"><path d="M0 120L170 0L340 120Z"/>'
               f'<path d="M40 160V330M120 160V330M220 160V330M300 160V330M-10 370H350"/></g>')
    # 高楼
    out.append(f'<g {g} transform="translate(2700 3210)"><path d="M0 330V70L90 0L180 70V330M-30 330H210M60 120H120M60 190H120M60 260H120"/></g>')
    # 一杯热饮
    out.append(f'<g {g} transform="translate(1010 3300)"><path d="M0 60H170V150A70 70 0 0 1 100 220H70A70 70 0 0 1 0 150ZM170 90H200A40 40 0 0 1 200 170H170"/>'
               f'<path d="M50 0C30 -30 80 -40 60 -75M110 0C90 -30 140 -40 120 -75"/></g>')
    # 拱桥似的弧线
    out.append(f'<g {g} transform="translate(2440 1560)"><path d="M0 150C60 20 220 20 280 150M-40 150H320M70 150V96M140 150V62M210 150V96"/></g>')
    return "".join(out)


def build_svg() -> str:
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
         "<title>下一站 · A3 海报 v2</title>",
         f'<defs><clipPath id="disc"><circle cx="{CX}" cy="{CY}" r="{R}"/></clipPath></defs>',
         f'<rect width="{W}" height="{H}" fill="{NAVY}"/>']

    # ---------- 大圆与示意图 ----------
    o.append(f'<g clip-path="url(#disc)">{city_map()}</g>')
    o.append(f'<circle cx="{CX}" cy="{CY}" r="{R + 44}" fill="none" stroke="{CREAM}" stroke-opacity=".28" stroke-width="5"/>')

    # ---------- 线路：从气泡出发，穿过大圆，到二维码圆环 ----------
    route_pts = [(1100, 1560), (1380, 1560), (1860, 2040), (2900, 2040), (3180, 2320), (3180, 2700),
                 (2900, 2980), (1700, 2980), (1420, 3260), (1420, 3500), (1700, 3780), (2420, 3780), (QX, QY)]
    route = rounded_path(route_pts, 150)
    o.append(f'<g clip-path="url(#disc)"><path d="{route}" fill="none" stroke="{PAPER}" stroke-width="104" stroke-linejoin="round"/></g>')
    o.append(f'<path d="{route}" fill="none" stroke="{ACCENT}" stroke-width="62" stroke-linejoin="round" stroke-linecap="round"/>')

    # 站点
    def station(x, y, fill=PAPER):
        return f'<circle cx="{x}" cy="{y}" r="56" fill="{fill}" stroke="{NAVY}" stroke-width="26"/>'

    o.append(station(2250, 2040))
    o.append(pill(2250, 1790, "查真实地点", None))
    o.append(text(2250, 2190, "高德查询，逐站对照", 46, NAVY, SANS, 500, "middle", opacity=.82))

    o.append(station(3180, 2510))
    o.append(pill(3070, 2451, "算真实路线", "逐段算；缺用时不当 0 分钟", align="end", caption_gap=72))

    # “程序把关”：线上一个打勾的实心圆
    o.append(f'<circle cx="2200" cy="2980" r="66" fill="{NAVY}"/>'
             f'<path d="M2170 2982L2192 3006L2234 2956" fill="none" stroke="{CREAM}" stroke-width="15" stroke-linecap="round" stroke-linejoin="round"/>')
    o.append(pill(2200, 2752, "程序把关", None))
    o.append(text(2200, 3126, "闭馆、散场、来不及，保存前先提醒", 46, NAVY, SANS, 500, "middle", opacity=.82))

    # “只改这一站”：原来的站变成虚线，新的站是金色
    o.append(f'<circle cx="1950" cy="3945" r="56" fill="none" stroke="{NAVY}" stroke-opacity=".55" stroke-width="12" stroke-dasharray="26 20"/>')
    o.append(f'<path d="M2030 3930C2075 3900 2075 3850 2030 3822" fill="none" stroke="{NAVY}" stroke-opacity=".6" stroke-width="10" stroke-linecap="round"/>'
             f'<path d="M2058 3812L2026 3819L2036 3850" fill="none" stroke="{NAVY}" stroke-opacity=".6" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/>')
    o.append(station(1950, 3780, GOLD))
    o.append(pill(1950, 3496, "只改这一站", None))
    o.append(text(1950, 4092, "先预览，你确认才保存", 46, NAVY, SANS, 500, "middle", opacity=.82))
    o.append(text(1950, 4156, "其他站不动", 46, NAVY, SANS, 500, "middle", opacity=.82))

    # ---------- 二维码圆环（“下一站”留给来看海报的人） ----------
    o.append(f'<circle cx="{QX}" cy="{QY}" r="{QR}" fill="{CREAM}" stroke="{ACCENT}" stroke-width="62"/>')
    side = 500
    o.append(f'<rect x="{QX - side / 2}" y="{QY - side / 2}" width="{side}" height="{side}" rx="26" fill="none" stroke="{NAVY}" '
             f'stroke-opacity=".5" stroke-width="7" stroke-dasharray="30 22"/>')
    o.append(text(QX, QY - 34, "体验二维码", 58, NAVY, SANS, 700, "middle"))
    o.append(text(QX, QY + 44, "链接核验后放入", 46, NAVY, SANS, 500, "middle", opacity=.75))
    o.append(text(QX, QY + 108, "（现在还没有）", 40, NAVY, SANS, 400, "middle", opacity=.6))

    # ---------- 左上：品牌、主标题、气泡 ----------
    o.append(text(W - 210, 318, "AI+Agent 赛道 · 旅行规划智能体", 50, CREAM, SANS, 400, "end", spacing=8, opacity=.7))
    o.append(f'<g transform="translate(196 262) scale(4.6)"><path fill="{ACCENT}" fill-rule="evenodd" d="{pin_path()}"/></g>')
    o.append(text(520, 520, "下一站", 300, CREAM, SERIF, 700, spacing=14))
    o.append(f'<text x="210" y="880" font-family="{SERIF}" font-size="196" font-weight="700" fill="{CREAM}">'
             f'说<tspan fill="{ACCENT}">一句话</tspan>，</text>')
    o.append(text(210, 1130, "排好能照着走的一天。", 196, CREAM, SERIF, 700))

    # 气泡（一句话），线路从它的右边长出来
    o.append(f'<rect x="210" y="1360" width="890" height="400" rx="96" fill="{ACCENT}"/>')
    o.append(text(300, 1530, "最近有没有什么", 96, NAVY, SANS, 700))
    o.append(text(300, 1666, "想去的地方？", 96, NAVY, SANS, 700))
    o.append(text(214, 1868, "现场说一句日常的话，", 50, CREAM, SANS, 400, opacity=.78))
    o.append(text(214, 1942, "看它调用真实工具排出来。", 50, CREAM, SANS, 400, opacity=.78))

    # ---------- 左下：一次真实测试（小字，近看） ----------
    bx, by = 210, 3740
    o.append(f'<rect x="{bx}" y="{by - 58}" width="64" height="10" fill="{ACCENT}"/>')
    o.append(text(bx, by + 20, "一次真实测试", 54, CREAM, SANS, 700))
    for k, line in enumerate(["出行日 11-17 周二", "人民广场出发 →", "上海博物馆东馆 →", "外滩 → 武康大楼"]):
        o.append(text(bx, by + 110 + k * 70, line, 46, CREAM, SANS, 400, opacity=.86))
    o.append(text(bx, by + 110 + 4 * 70 + 16, "它提醒：东馆当天不开放", 46, ACCENT, SANS, 700))
    o.append(text(bx, by + 110 + 5 * 70 + 26, "单次记录，不代表每份", 38, CREAM, SANS, 400, opacity=.6))
    o.append(text(bx, by + 110 + 5 * 70 + 80, "行程都无误", 38, CREAM, SANS, 400, opacity=.6))

    # ---------- 底部：行动号召与小字 ----------
    o.append(f'<text x="210" y="4516" font-family="{SERIF}" font-size="118" font-weight="700" fill="{CREAM}">'
             f'扫码说说，<tspan fill="{ACCENT}">你最近想去哪？</tspan></text>')
    o.append(text(210, 4618, "Google ADK 智能体 · 13 个工具 · 比赛平台 Gemini · 高德开放平台查询地点与路线", 42, CREAM, SANS, 400, opacity=.68))
    o.append(text(210, 4682, "营业时间按可查资料提示，缺失会说明；不抓取点评或小红书。", 42, CREAM, SANS, 400, opacity=.68))
    o.append(text(210, 4746, "圆内插画为艺术示意，不是真实地图或路线。", 42, CREAM, SANS, 400, opacity=.68))
    o.append("</svg>")
    return "\n".join(o)


def render(svg_path: Path, png: Path):
    work = Path(tempfile.mkdtemp(prefix="nsposter-"))
    try:
        (work / "home").mkdir()
        (work / "prof").mkdir()
        env = dict(os.environ, HOME=str(work / "home"), MOZ_HEADLESS="1")
        subprocess.run(["firefox", "--headless", "--no-remote", "--profile", str(work / "prof"), "--screenshot", str(png),
                        f"--window-size={W},{H}", svg_path.as_uri()], env=env, check=True, timeout=240,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main():
    svg_path = HERE / "poster-v2.svg"
    svg_path.write_text(build_svg(), encoding="utf-8")
    print("SVG ->", svg_path)
    if "--svg-only" in sys.argv:
        return
    from PIL import Image

    OUT.mkdir(exist_ok=True)
    png = OUT / "xiayizhan-poster-v2-A3.png"
    render(svg_path, png)
    im = Image.open(png).convert("RGB")
    if im.size != (W, H):
        sys.exit(f"海报尺寸不对：{im.size}")
    im.save(png, dpi=(300, 300), optimize=True)
    im.save(OUT / "xiayizhan-poster-v2-A3.pdf", resolution=300.0, title="下一站 · A3 海报 v2", author="下一站")
    print("海报 ->", png)


if __name__ == "__main__":
    main()
