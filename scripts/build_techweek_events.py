"""生成活动库：2026 虹桥国际科技周（论坛议程 + 同期活动）和黑客松现场安排。

数据来源：
- 论坛议程：https://www.hongqiaotechweek.com/new_conference_agenda/（11/20）、_2（11/21）、_3（11/22）
- 同期活动和场馆：https://www.hongqiaotechweek.com/events/
- 黑客松：飞书《虹桥国际科技周黑客松参赛指南》

议程有变化时重新运行：
    uv run python scripts/build_techweek_events.py
结果写到 seed/events_techweek_2026.json。
"""

import datetime
import html
import json
import re
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "seed" / "events_techweek_2026.json"
SITE = "https://www.hongqiaotechweek.com"
GUIDE = "https://scn11bez11y3.feishu.cn/wiki/JYO4wJr6biNJD1knicUcxk4vnfb"

VENUE = {
    "city": "上海",
    "venue": "国家会展中心（上海）",
    "address": "上海市青浦区崧泽大道333号",
    "location": "121.302183,31.189991",  # 高德坐标
}
TRACKS = {
    "人工智能": "ai",
    "智能基础设施": "infra",
    "未来出行与能源": "mobility",
    "生命科学与健康": "life",
    "智能工业": "industry",
    "创业生态": "startup",
}
DAYS = [
    ("new_conference_agenda", "2026-11-20"),
    ("new_conference_agenda_2", "2026-11-21"),
    ("new_conference_agenda_3", "2026-11-22"),
]
SKIP_TITLES = {"主席开场", "开场致辞", "总结致辞", "主持人开场", "闭幕致辞", "主持人致辞"}
FORUM_ACCESS = "论坛需「会议通行证」（Conference Pass）；普通观众通行证进不了论坛场次"
OPEN_ACCESS = "所有观众（需先在科技周官网登记参观，领观众通行证）"
FETCHED = datetime.date.today().isoformat()

# 标题里出现这些词，就加上对应的兴趣标签
KEYWORD_TAGS = {
    "AI": ["AI", "人工智能", "大模型", "智能体", "Agent", "Agentic", "机器学习", "生成式"],
    "AI Agent": ["智能体", "Agent", "Agentic"],
    "机器人": ["机器人", "具身"],
    "创业投资": ["创业", "投资", "融资", "资本", "出海"],
    "芯片算力": ["芯片", "半导体", "算力", "数据中心"],
    "汽车出行": ["汽车", "出行", "自动驾驶", "低空"],
    "医疗健康": ["医疗", "药", "生命", "健康", "医药"],
}


def _lines(page_html: str) -> list[str]:
    s = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", page_html)
    text = html.unescape(re.sub(r"(?s)<[^>]+>", "\n", s))
    return [line.strip() for line in text.split("\n") if line.strip()]


START = re.compile(r"^(\d{1,2}:\d{2})\s*-$")
TIME = re.compile(r"^\d{1,2}:\d{2}$")


def _is_item_start(lines: list[str], i: int) -> bool:
    return (
        i + 2 < len(lines)
        and bool(START.match(lines[i]))
        and bool(TIME.match(lines[i + 1]))
        and lines[i + 2] in TRACKS
    )


def _tags_for(text: str, base: list[str]) -> list[str]:
    tags = list(base)
    low = text.lower()
    for tag, words in KEYWORD_TAGS.items():
        if any(w.lower() in low for w in words) and tag not in tags:
            tags.append(tag)
    return tags


def _iso(date: str, hhmm: str) -> str:
    h, m = hhmm.split(":")
    return f"{date}T{int(h):02d}:{m}:00+08:00"


def parse_agenda(page_html: str, date: str, page: str) -> list[dict]:
    lines = _lines(page_html)
    events, i = [], 0
    while i < len(lines):
        if not _is_item_start(lines, i):
            i += 1
            continue
        start, end, track, title = START.match(lines[i]).group(1), lines[i + 1], lines[i + 2], lines[i + 3]
        desc, speakers, j = "", [], i + 4
        while j < len(lines) and not _is_item_start(lines, j) and j - i < 60:
            if lines[j].startswith("- ") and not desc:
                desc = lines[j][2:].strip()
            elif lines[j].endswith(" -") and j + 2 < len(lines):
                speakers.append(f"{lines[j][:-2].strip()}（{lines[j + 1]} {lines[j + 2]}）")
                j += 2
            j += 1
        i = j
        if title in SKIP_TITLES:
            continue
        events.append(
            {
                "id": f"tw26-{date[5:7]}{date[8:]}-{TRACKS[track]}-{start.replace(':', '')}",
                "title": title,
                "start": _iso(date, start),
                "end": _iso(date, end),
                **VENUE,
                "room": f"{track}主题舞台",
                "tags": _tags_for(title + " " + desc, [track, "虹桥国际科技周", "论坛"]),
                "description": desc[:300],
                "speakers": speakers[:6],
                "access": FORUM_ACCESS,
                "url": f"{SITE}/{page}/",
                "register_url": SITE,
                "source": f"虹桥国际科技周官网议程（{FETCHED} 抓取）",
            }
        )
    # 同一时间同一赛道有重复 id 时加序号
    seen: dict[str, int] = {}
    for e in events:
        n = seen.get(e["id"], 0)
        seen[e["id"]] = n + 1
        if n:
            e["id"] += f"-{n + 1}"
    return events


# 同期活动：展期三天每天都开（具体开放时间以现场为准，这里按 10:00–17:00 记）
SIDE_EVENTS = [
    ("spark", "灵感闪聊 Spark Talk", "1.1 号馆 1A54", "自主发起或加入小规模主题讨论：发布话题、吸引同好，深度圆桌对话。", ["交流", "创业投资", "AI"]),
    ("founders", "她创方集 Founders Fest", "2.1 号馆 2B60", "科技创业者与投资人的开放交流平台，联动女性企业家网络（WEN）。", ["交流", "创业投资"]),
    ("immersive", "AI 沉浸体验 Immersive Tech Arena", "2.1 号馆 2A39", "AI 生成旋律、人机即兴合奏，以及 AI 辅助生成的画作、设计和交互装置。", ["AI", "体验", "艺术"]),
    ("showcase", "创在上海 Innovation Showcase", "2.1 号馆", "本地科技企业和创业公司的最新成果：智能硬件、软件解决方案。", ["展览", "创业投资", "AI"]),
    ("music", "音乐互动体验 Experience Music", "2.1 号馆", "看 AI 怎么改变音乐生产：AI 生成旋律演示、人机即兴合奏。", ["AI", "体验", "音乐"]),
]

# 黑客松：每天一条赛道（飞书参赛指南）
HACKATHON_DAYS = [
    ("2026-11-20", "AI+出海", ["出海", "创业投资"]),
    ("2026-11-21", "AI+Agent", ["AI Agent", "智能体"]),
    ("2026-11-22", "AI+硬件", ["机器人", "硬件"]),
]


def side_events() -> list[dict]:
    out = []
    for date in ("2026-11-20", "2026-11-21", "2026-11-22"):
        for key, title, room, desc, tags in SIDE_EVENTS:
            out.append(
                {
                    "id": f"tw26-{date[5:7]}{date[8:]}-{key}",
                    "title": title,
                    "start": _iso(date, "10:00"),
                    "end": _iso(date, "17:00"),
                    **VENUE,
                    "room": room,
                    "tags": tags + ["虹桥国际科技周", "同期活动"],
                    "description": desc + "（开放时间以现场为准）",
                    "access": OPEN_ACCESS,
                    "url": f"{SITE}/events/",
                    "register_url": SITE,
                    "source": f"虹桥国际科技周官网同期活动（{FETCHED} 抓取）",
                }
            )
        track, tags = next((t, g) for d, t, g in HACKATHON_DAYS if d == date)
        base = {**VENUE, "room": "1.1 号馆 1E11", "access": OPEN_ACCESS, "url": GUIDE, "register_url": SITE}
        hk_tags = ["黑客松", "AI", "开发者", "虹桥国际科技周"] + tags
        out += [
            {
                "id": f"hk26-{date[5:7]}{date[8:]}-expo-am",
                "title": f"黑客松 {track} 赛道游园会（上午场）",
                "start": _iso(date, "10:30"),
                "end": _iso(date, "12:30"),
                **base,
                "tags": hk_tags,
                "description": f"围观 {track} 赛道参赛作品现场演示，观众打分选出下午路演项目。",
                "source": "飞书《虹桥国际科技周黑客松参赛指南》",
            },
            {
                "id": f"hk26-{date[5:7]}{date[8:]}-pitch",
                "title": f"黑客松 {track} 赛道路演 + 下午游园会",
                "start": _iso(date, "14:00"),
                "end": _iso(date, "16:00"),
                **base,
                "tags": hk_tags,
                "description": "入围项目 4 分钟介绍 + 2 分钟问答；其余项目继续在展区展示。",
                "source": "飞书《虹桥国际科技周黑客松参赛指南》",
            },
            {
                "id": f"hk26-{date[5:7]}{date[8:]}-awards",
                "title": f"黑客松 {track} 赛道颁奖",
                "start": _iso(date, "16:30"),
                "end": _iso(date, "17:00"),
                **base,
                "tags": hk_tags,
                "description": "公布一二三等奖和「游园会之星」。",
                "source": "飞书《虹桥国际科技周黑客松参赛指南》",
            },
        ]
    return out


def main() -> None:
    events = []
    with httpx.Client(timeout=30, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"}) as client:
        for page, date in DAYS:
            resp = client.get(f"{SITE}/{page}/")
            resp.raise_for_status()
            day = parse_agenda(resp.text, date, page)
            print(f"{date}：论坛 {len(day)} 场")
            events += day
    events += side_events()
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(events, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"共 {len(events)} 条，写到 {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
