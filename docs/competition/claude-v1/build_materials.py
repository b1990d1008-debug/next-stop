"""下一站参赛材料构建脚本（Claude 2026-11-16 从零制作，v1）。

一份版式描述同时生成：
- 可编辑 PPTX（原生文本框/形状，可在 PowerPoint/Keynote/WPS 里直接改字）；
- 同坐标 HTML，用 Firefox 无头截图得到“设计预览”PNG。注意：设计预览不是 PowerPoint 渲染，
  PPTX 的实际打开效果与 PDF 导出须在装有办公软件的电脑上核验；
- A3 海报：poster.html → 3508×4961 PNG（写入 300DPI）→ 297×420mm PDF。

依赖只用于本脚本，不属于项目运行依赖：python-pptx 1.0.2、Pillow 11.0.0、pypdf 5.1.0，
放在独立虚拟环境里运行；不要加进 pyproject.toml / uv.lock。

用法（在项目根目录）：
  <独立venv>/bin/python docs/competition/claude-v1/build_materials.py [--no-render]
"""

from __future__ import annotations

import argparse
import html
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
PREVIEW = HERE / "preview"
QR_PNG = HERE.parent / "fixed-entry" / "modelscope" / "next-stop-modelscope-qr.png"

# ---------- 视觉体系：车票纸色 + 墨色 + 一个“站点红” ----------
PAPER = "F3EEE4"
CARD = "FFFDF8"
INK = "1A1D27"
RED = "D9412A"
TEAL = "0F6F69"
GRAY = "66645F"
LINE = "D8CFBF"
SOFT = "E9E2D4"

SANS = "Noto Sans CJK SC"
SERIF = "Noto Serif CJK SC"
MONO = "Noto Sans Mono CJK SC"

W, H = 1920, 1080  # 设计坐标；1920px = 13.333in，1pt = 2px


# ---------- 版式元素 ----------
def rect(x, y, w, h, fill, line=None, radius=0, lw=2):
    return {"t": "rect", "x": x, "y": y, "w": w, "h": h, "fill": fill, "line": line, "r": radius, "lw": lw}


def oval(x, y, d, fill, line=None, lw=4):
    return {"t": "oval", "x": x, "y": y, "w": d, "h": d, "fill": fill, "line": line, "lw": lw}


def bar(x, y, w, h, fill):
    """细线用窄矩形画，PowerPoint 与浏览器里粗细一致。"""
    return rect(x, y, w, h, fill)


def text(x, y, w, h, paras, size=20, color=INK, font=SANS, bold=False, align="l", ls=1.25, anchor="t"):
    """paras: 字符串（\n 分段）或 [[(文字, {覆盖样式})...], ...]。"""
    if isinstance(paras, str):
        paras = [[(p, {})] for p in paras.split("\n")]
    return {"t": "text", "x": x, "y": y, "w": w, "h": h, "paras": paras, "size": size, "color": color,
            "font": font, "bold": bold, "align": align, "ls": ls, "anchor": anchor}


def R(s, **kw):
    return (s, kw)


def footer(n, note=""):
    els = [
        bar(96, 1004, 1728, 2, LINE),
        text(96, 1020, 600, 30, "下一站 · AI+Agent 赛道", size=11, color=GRAY),
        text(1524, 1020, 300, 30, f"{n} / 5", size=11, color=GRAY, align="r"),
    ]
    if note:
        els.append(text(560, 1020, 900, 30, note, size=10, color=GRAY, align="c"))
    return els


# ---------- 五页内容 ----------
def slide1():
    els = [rect(0, 0, W, H, PAPER)]
    els += [
        text(96, 80, 900, 40, "下一站  ·  一句话，排好真实的一天", size=14, color=GRAY),
        text(96, 220, 1300, 330, [[R("最近有没有什么")], [R("想去的地方", color=RED), R("？")]],
             size=66, font=SERIF, bold=True, ls=1.15),
        text(100, 560, 1300, 120,
             "说一句日常的话就行，不用学提示词。\n我们现在就交给 AI 去排，稍后一起看生成进展和结果。",
             size=22, color=INK, ls=1.45),
    ]
    # 底部一条“线路”：四个站点
    y = 840
    els.append(bar(96, y - 3, 1728, 6, INK))
    stops = [("你的一句话", RED), ("真实地点", INK), ("真实路线", INK), ("能照着走的一天", TEAL)]
    for i, (label, c) in enumerate(stops):
        cx = 140 + i * 540
        els.append(oval(cx - 22, y - 22, 44, CARD, line=c, lw=8))
        # 两端标签贴着安全边距对齐，文本框不越出画布
        if i == 0:
            els.append(text(96, y + 40, 400, 40, label, size=16, bold=True, color=c, align="l"))
        elif i == len(stops) - 1:
            els.append(text(1424, y + 40, 400, 40, label, size=16, bold=True, color=c, align="r"))
        else:
            els.append(text(cx - 200, y + 40, 400, 40, label, size=16, bold=True, color=c, align="c"))
    els.append(text(1430, 120, 400, 160, "下一站", size=60, font=SERIF, bold=True, color=RED, align="r"))
    els += footer(1)
    return els


def slide2():
    els = [rect(0, 0, W, H, PAPER)]
    els.append(text(96, 80, 1500, 90, "做攻略，最累的不是挑地方", size=38, font=SERIF, bold=True))
    pains = [
        ("十几个页面来回切", "地图、点评、天气、营业时间，各查各的，最后自己拼成一张表。"),
        ("排出来的路走不通", "到了才发现今天闭馆、活动已经散场，路上比想的久。"),
        ("改一处，整天重来", "想换掉一家店，后面的时间全乱，只好从头再排。"),
    ]
    for i, (h1, body) in enumerate(pains):
        y = 230 + i * 230
        els.append(oval(96, y, 72, RED))
        els.append(text(96, y + 8, 72, 60, str(i + 1), size=26, bold=True, color=CARD, align="c", font=SERIF))
        els.append(text(200, y - 2, 760, 50, h1, size=26, bold=True))
        els.append(text(200, y + 58, 760, 110, body, size=18, color=GRAY, ls=1.45))
    # 右侧解法
    els.append(rect(1060, 210, 764, 700, INK, radius=0.04))
    els.append(text(1120, 260, 660, 60, "下一站的做法", size=18, color="BFB7A8"))
    els.append(text(1120, 310, 680, 170, [[R("说一句话，")], [R("得到能照着走的一天", color="F2A493")]],
                    size=30, font=SERIF, bold=True, color=CARD, ls=1.35))
    items = [
        "地点和路线：通过高德查询，逐站对照",
        "地铁怎么坐、走几分钟：逐段真实算路",
        "不满意哪站：只改那站，先预览再确认",
        "营业时间：按可查资料提示，缺失就说明",
        "闭馆、散场、来不及：保存前程序检查",
    ]
    for i, it in enumerate(items):
        y = 515 + i * 76
        els.append(oval(1122, y + 14, 18, "F2A493"))
        els.append(text(1164, y, 640, 60, it, size=17, color=CARD, ls=1.3))
    els += footer(2, "地点/路线数据：高德开放平台；活动：项目活动库。不抓取点评或小红书。")
    return els


def slide3():
    els = [rect(0, 0, W, H, PAPER)]
    els.append(text(96, 80, 1700, 90, "你讲话的时候，AI 在做什么", size=36, font=SERIF, bold=True))
    els.append(text(96, 178, 1700, 50, "智能体自己决定调用哪些工具；能不能保存，由程序按规则把关。", size=18, color=GRAY))
    stages = [
        ("听懂需求", "哪天、哪座城市、\n从哪出发、记住口味", ["get_current_time", "update_trip_request", "remember_preferences"]),
        ("找真实地点", "地点与评分、\n当天活动、天气", ["search_places", "find_events", "get_weather"]),
        ("算真实路线", "地铁/步行逐段算，\n顺路看看什么", ["plan_route", "find_along_route"]),
        ("保存前把关", "排成时间表，\n过不了检查就提醒", ["save_itinerary"]),
    ]
    x0, cw, gap = 96, 405, 36
    y = 260
    els.append(bar(x0 + 40, y + 34, 4 * cw + 3 * gap - 80, 6, INK))
    for i, (h1, body, tools) in enumerate(stages):
        x = x0 + i * (cw + gap)
        last = i == len(stages) - 1
        els.append(oval(x + 4, y + 7, 60, RED if last else CARD, line=RED if last else INK, lw=8))
        els.append(text(x + 4, y + 16, 60, 40, str(i + 1), size=18, bold=True, align="c",
                        color=CARD if last else INK))
        els.append(rect(x, y + 100, cw, 380, CARD, line=LINE, radius=0.05))
        els.append(text(x + 30, y + 130, cw - 60, 50, h1, size=24, bold=True, color=RED if last else INK))
        els.append(text(x + 30, y + 190, cw - 60, 110, body, size=16, color=GRAY, ls=1.45))
        els.append(text(x + 30, y + 320, cw - 60, 140, "\n".join(tools), size=12, color=TEAL, font=MONO, ls=1.5))
    # 规则条
    els.append(text(96, 772, 900, 40, "程序检查，不靠模型自觉：", size=18, bold=True))
    chips = ["当天闭馆会提醒", "活动散场才到会提醒", "交通用时缺失不当0分钟", "晚到超5分钟会提醒", "只用地图真实地点"]
    cx = 96
    for c in chips:
        w = 56 + len(c) * 28
        els.append(rect(cx, 830, w, 60, CARD, line=RED, radius=0.5, lw=3))
        els.append(text(cx, 844, w, 40, c, size=14, color=RED, align="c", bold=True))
        cx += w + 18
    els.append(text(96, 920, 1728, 60,
                    "Google ADK 智能体 · 13 个工具 · 比赛平台 Gemini（精排 gemini-4-argon / 快排 gemini-3.8-flash）· 高德开放平台",
                    size=14, color=GRAY))
    els += footer(3, "工具名为项目代码中的真实函数名（app/agent.py）。")
    return els


def slide4():
    els = [rect(0, 0, W, H, PAPER)]
    els.append(text(96, 80, 1500, 90, "不满意哪一站，就只改哪一站", size=38, font=SERIF, bold=True))
    els.append(rect(1504, 92, 320, 52, CARD, line=GRAY, radius=0.5, lw=2))
    els.append(text(1504, 102, 320, 40, "示意图 · 非实机截图", size=14, color=GRAY, align="c"))

    def column(x, title, rows):
        out = [text(x, 200, 600, 40, title, size=18, bold=True, color=GRAY)]
        out.append(bar(x + 26, 270, 6, 4 * 140 - 60, LINE))
        for i, (tm, name, tag, col) in enumerate(rows):
            y = 260 + i * 140
            out.append(oval(x + 12, y, 34, CARD, line=col, lw=7))
            out.append(text(x + 70, y - 6, 120, 40, tm, size=18, color=GRAY, font=MONO))
            out.append(text(x + 190, y - 8, 420, 44, name, size=22, bold=True, color=col if col != LINE else INK))
            if tag:
                out.append(text(x + 190, y + 50, 420, 40, tag, size=15, color=col if col != LINE else GRAY))
        return out

    els += column(96, "改之前", [
        ("10:00", "第 1 站", "", INK), ("11:30", "第 2 站", "", INK),
        ("13:00", "第 3 站", "想换掉这一家", RED), ("15:00", "第 4 站", "", INK)])
    els.append(text(700, 420, 120, 120, "→", size=60, color=RED, align="c"))
    els += column(820, "确认之后", [
        ("10:00", "第 1 站", "不动", TEAL), ("11:30", "第 2 站", "不动", TEAL),
        ("13:00", "新的第 3 站", "只换这站，前后两段重算路", RED),
        ("15:10", "第 4 站", "路变长就顺延，绝不提前", TEAL)])
    # 右侧步骤
    els.append(rect(1440, 200, 384, 620, INK, radius=0.05))
    steps = [("选", "编辑这一站\n或挑附近同类"),
             ("看", "先出预览：\n新旧地点与时间"),
             ("定", "你点确认才保存，\n冲突由你决定")]
    for i, (k, v) in enumerate(steps):
        y = 250 + i * 190
        els.append(text(1476, y, 80, 70, k, size=34, font=SERIF, bold=True, color="F2A493"))
        els.append(text(1566, y + 8, 240, 150, v, size=14, color=CARD, ls=1.5))
    els.append(text(96, 860, 1728, 100,
                    [[R("同类 = 高德分类 + 明确活动资料：", bold=True), R("博物馆换博物馆；桌游只换资料里明确写着桌游的店。")]],
                    size=18, color=INK, ls=1.4))
    els += footer(4, "时间为示意数字。现场以观众请求的真实结果为准。")
    return els


def slide5():
    els = [rect(0, 0, W, H, PAPER)]
    els.append(text(96, 60, 1700, 80, "它靠不靠谱？证据和缺口都摆出来，再说去哪", size=34, font=SERIF, bold=True))
    cols = [
        ("已经验证", TEAL, [
            "1646 项 Python 离线测试 + 21 份前端脚本通过（2026-11-19）",
            "真实复验：正常清单原序排程；跨类店名只报告、旧行程不变；补正后重算",
            "单次记录：快排 8.52 秒出行程（不保证每次相同）",
        ]),
        ("还没解决", RED, [
            "预算：选店还没压到预算（200 元排出 439 元）",
            "营业时间冲突有时未处理，回复可能误称“已顺延”",
            "iPhone 日历、定位、分享待实测；精排偶有一分钟以上慢响应",
        ]),
    ]
    for i, (h1, col, items) in enumerate(cols):
        x = 96 + i * 456
        els.append(bar(x, 196, 420, 8, col))
        els.append(text(x, 220, 420, 46, h1, size=24, bold=True, color=col))
        y = 290
        for it in items:
            units = sum(1.05 if ord(ch) > 127 else 0.6 for ch in it)
            lines = -(-int(units * 31) // 420)
            els.append(text(x, y, 420, lines * 44 + 4, it, size=15, color=INK, ls=1.45))
            y += lines * 44 + 34
    # 右侧大栏：未来（这页的重点）。每条固定两行高，防止溢出。
    els.append(rect(1032, 196, 792, 600, INK, radius=0.03))
    els.append(text(1076, 224, 700, 40, "下一站，往哪走", size=22, bold=True, color="F2A493"))
    els.append(text(1076, 274, 720, 70, [[R("从一座城，到"), R("每一座你想去的城", color="F2A493")]],
                    size=24, font=SERIF, bold=True, color=CARD, ls=1.2))
    future = [
        ("已有", TEAL, CARD, "全国多城：换个城市，地点、路线、天气都跟着变"),
        ("下一步", RED, CARD, "跨城：查清怎么去和票价，只跳转官方购票，不代付"),
        ("方向", "BFB7A8", INK, "海外：高德没有海外数据，要换国际地图源（尚未实现）"),
        ("方向", "BFB7A8", INK, "愿景：说一句中文，到哪座城都能排出当地真实的一天"),
    ]
    y = 380
    for tag, col, fg, body in future:
        els.append(rect(1076, y + 2, 100, 38, col, radius=0.5))
        els.append(text(1076, y + 7, 100, 30, tag, size=13, bold=True, color=fg, align="c"))
        els.append(text(1204, y, 580, 84, body, size=15, color=CARD, ls=1.4))
        y += 100
    # 结尾邀请 + 体验入口（二维码上沿与深色条对齐，整体留在页脚线之上）
    els.append(rect(96, 842, 1400, 130, INK, radius=0.1))
    els.append(text(140, 880, 1340, 70, [[R("会后扫码，说说你想去哪。", color=CARD), R("  下一站", color="F2A493")]],
                    size=30, font=SERIF, bold=True))
    els.append(rect(1544, 822, 170, 170, CARD, line=GRAY, radius=0.03, lw=2))
    els.append({"t": "image", "x": 1554, "y": 832, "w": 150, "h": 150, "src": str(QR_PNG)})
    els += footer(5)
    return els


SLIDES = [slide1, slide2, slide3, slide4, slide5]


# ---------- PPTX ----------
def build_pptx(path: Path):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.oxml.ns import qn
    from pptx.util import Emu, Pt

    px = 6350  # 1920px → 12192000 EMU
    prs = Presentation()
    prs.slide_width, prs.slide_height = Emu(W * px), Emu(H * px)
    blank = prs.slide_layouts[6]
    prs.core_properties.title = "下一站 · 路演"
    prs.core_properties.author = "下一站"

    def set_font(run, family):
        run.font.name = family
        rpr = run._r.get_or_add_rPr()
        for tag in ("a:ea", "a:cs"):
            el = rpr.find(qn(tag))
            if el is None:
                el = rpr.makeelement(qn(tag), {})
                rpr.append(el)
            el.set("typeface", family)

    for build in SLIDES:
        s = prs.slides.add_slide(blank)
        for e in build():
            box = (Emu(int(e["x"] * px)), Emu(int(e["y"] * px)), Emu(int(e["w"] * px)), Emu(int(e["h"] * px)))
            if e["t"] == "image":
                s.shapes.add_picture(e["src"], *box)
                continue
            if e["t"] in ("rect", "oval"):
                kind = MSO_SHAPE.OVAL if e["t"] == "oval" else (
                    MSO_SHAPE.ROUNDED_RECTANGLE if e.get("r") else MSO_SHAPE.RECTANGLE)
                sh = s.shapes.add_shape(kind, *box)
                if e.get("r"):
                    sh.adjustments[0] = e["r"]
                sh.fill.solid()
                sh.fill.fore_color.rgb = RGBColor.from_string(e["fill"])
                if e.get("line"):
                    sh.line.color.rgb = RGBColor.from_string(e["line"])
                    sh.line.width = Emu(int(e["lw"] * px))
                else:
                    sh.line.fill.background()
                sh.shadow.inherit = False
                continue
            tb = s.shapes.add_textbox(*box)
            tf = tb.text_frame
            tf.word_wrap = True
            tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
            tf.vertical_anchor = MSO_ANCHOR.MIDDLE if e["anchor"] == "m" else MSO_ANCHOR.TOP
            for i, para in enumerate(e["paras"]):
                p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                p.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[e["align"]]
                p.line_spacing = e["ls"] / 1.2  # PowerPoint 单倍行距约等于 1.2 倍字号
                for txt, kw in para:
                    r = p.add_run()
                    r.text = txt
                    r.font.size = Pt(e["size"])
                    r.font.bold = kw.get("bold", e["bold"])
                    r.font.color.rgb = RGBColor.from_string(kw.get("color", e["color"]))
                    set_font(r, kw.get("font", e["font"]))
        # 页面切换：柔和淡入。只用标准 <p:transition>，PowerPoint / Keynote / WPS 都认；
        # 不加元素动画，避免换电脑放映时错位或弹出“修复”提示。
        from lxml import etree
        ns = "http://schemas.openxmlformats.org/presentationml/2006/main"
        sld = s._element
        for old in sld.findall(f"{{{ns}}}transition"):
            sld.remove(old)
        transition = etree.SubElement(sld, f"{{{ns}}}transition", spd="med")
        etree.SubElement(transition, f"{{{ns}}}fade")
    prs.save(path)


# ---------- 同坐标 HTML（设计预览） ----------
def slide_html(els) -> str:
    out = []
    for e in els:
        st = f"left:{e['x']}px;top:{e['y']}px;width:{e['w']}px;height:{e['h']}px;"
        if e["t"] == "image":
            out.append(f'<img src="{Path(e["src"]).as_uri()}" style="{st}image-rendering:pixelated">')
            continue
        if e["t"] in ("rect", "oval"):
            rad = "50%" if e["t"] == "oval" else (f"{e['r'] * min(e['w'], e['h'])}px" if e.get("r") else "0")
            border = f"border:{e['lw']}px solid #{e['line']};" if e.get("line") else ""
            out.append(f'<div style="{st}background:#{e["fill"]};border-radius:{rad};{border}box-sizing:border-box"></div>')
            continue
        paras = []
        for para in e["paras"]:
            runs = "".join(
                f'<span style="color:#{kw.get("color", e["color"])};font-weight:{700 if kw.get("bold", e["bold"]) else 400};'
                f'font-family:\'{kw.get("font", e["font"])}\'">{html.escape(t)}</span>' for t, kw in para)
            paras.append(f"<p>{runs or '&nbsp;'}</p>")
        out.append(
            f'<div class="tx" style="{st}font-size:{e["size"] * 2}px;line-height:{e["ls"]};text-align:'
            f'{dict(l="left", c="center", r="right")[e["align"]]}">{"".join(paras)}</div>')
    return ("<!doctype html><meta charset=utf-8><style>body{margin:0;width:1920px;height:1080px;position:relative;"
            "overflow:hidden}div{position:absolute}.tx p{margin:0}</style>" + "".join(out))


def firefox_shot(html_path: Path, png: Path, w: int, h: int, work: Path):
    prof = work / "ffprof"
    home = work / "ffhome"
    prof.mkdir(parents=True, exist_ok=True)
    home.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, HOME=str(home), MOZ_HEADLESS="1")
    subprocess.run(["firefox", "--headless", "--no-remote", "--profile", str(prof), "--screenshot", str(png),
                    f"--window-size={w},{h}", html_path.as_uri()], env=env, check=True, timeout=180,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-render", action="store_true", help="只生成 PPTX，不调用 Firefox")
    args = ap.parse_args()
    OUT.mkdir(exist_ok=True)
    PREVIEW.mkdir(exist_ok=True)
    build_pptx(OUT / "xiayizhan-roadshow.pptx")
    print("PPTX ->", OUT / "xiayizhan-roadshow.pptx")
    if args.no_render:
        return
    from PIL import Image

    work = Path(tempfile.mkdtemp(prefix="nsbuild-"))
    try:
        for i, build in enumerate(SLIDES, 1):
            hp = work / f"s{i}.html"
            hp.write_text(slide_html(build()), encoding="utf-8")
            png = PREVIEW / f"design-preview-slide-{i}.png"
            firefox_shot(hp, png, W, H, work)
            print("预览 ->", png)
        # 海报
        poster_png = OUT / "xiayizhan-poster-A3.png"
        firefox_shot(HERE / "poster.html", poster_png, 3508, 4961, work)
        im = Image.open(poster_png).convert("RGB")
        if im.size != (3508, 4961):
            sys.exit(f"海报尺寸不对：{im.size}")
        im.save(poster_png, dpi=(300, 300), optimize=True)
        im.save(OUT / "xiayizhan-poster-A3.pdf", resolution=300.0, title="下一站 · A3 海报", author="下一站")
        print("海报 ->", poster_png, OUT / "xiayizhan-poster-A3.pdf")
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
