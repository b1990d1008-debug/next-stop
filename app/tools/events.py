"""活动雷达：按兴趣和时间找活动。

两个来源：
- 本地活动库（seed/*.json → SQLite events 表）：虹桥国际科技周论坛和同期活动、黑客松现场安排
- GDG（谷歌开发者社区）上海的公开活动接口，实时查（6 小时缓存），连不上就跳过
"""

import logging
import datetime
import json
import math
import re
from typing import Any

import httpx

from .. import storage
from .amap import _city

# GDG 各城市分会的编号（gdg.community.dev 上查到的）
GDG_CHAPTERS = {"上海": 603}

# 兴趣词 → 同义词。用户说"AI Agent"，就同时匹配"智能体""Agent"等
SYNONYMS = {
    "ai": ["ai", "人工智能", "大模型", "智能体", "agent", "机器学习", "生成式", "gemini", "llm"],
    "agent": ["agent", "智能体", "agentic"],
    "智能体": ["agent", "智能体", "agentic"],
    "人工智能": ["ai", "人工智能", "大模型"],
    "机器人": ["机器人", "具身", "硬件"],
    "创业": ["创业", "投资", "融资", "founder", "出海"],
    "投资": ["投资", "融资", "资本", "创业"],
    "开发": ["开发者", "黑客松", "hackathon", "编程", "coding", "gdg", "devfest"],
    "黑客松": ["黑客松", "hackathon", "开发者"],
    "汽车": ["汽车", "出行", "自动驾驶"],
    "医疗": ["医疗", "药", "生命", "健康"],
    "芯片": ["芯片", "半导体", "算力"],
    "艺术": ["艺术", "音乐", "设计", "体验"],
}


def _words(interests: list[str]) -> list[str]:
    words: set[str] = set()
    for raw in interests or []:
        it = raw.strip().lower()
        if not it:
            continue
        words.add(it)
        for key, syns in SYNONYMS.items():
            if key in it:
                words.update(syns)
    return sorted(words)


def _score(event: dict, words: list[str]) -> int:
    title = event.get("title", "").lower()
    rest = " ".join([event.get("description", ""), " ".join(event.get("tags", []))]).lower()
    return sum(2 if w in title else 1 for w in words if w in title or w in rest)


def _event_datetime(value: Any) -> datetime.datetime | None:
    if not isinstance(value, str) or len(value) < 16 or value[10] not in "T ":
        return None
    try:
        return datetime.datetime.fromisoformat(value)
    except (TypeError, ValueError, OverflowError):
        return None


def event_window(event: dict) -> tuple[datetime.datetime, datetime.datetime] | None:
    """活动完整起止统一为北京时间；缺失、倒置或时区口径混用时不猜。"""
    if not isinstance(event, dict):
        return None
    start, end = (_event_datetime(event.get(key)) for key in ("start", "end"))
    try:
        if not start or not end or (start.tzinfo is None) != (end.tzinfo is None) or end <= start:
            return None
        beijing = datetime.timezone(datetime.timedelta(hours=8))
        # 项目内未带时区的活动沿用北京时间，明确带时区的资料按实际偏移转换。
        return tuple(value.replace(tzinfo=beijing) if value.tzinfo is None else value.astimezone(beijing)
                     for value in (start, end))
    except (TypeError, ValueError, OverflowError):
        return None


def _event_end_hm(event: dict) -> str:
    window = event_window(event)
    if not window:
        return ""
    start, end = window
    days = (end.date() - start.date()).days
    if days not in (0, 1):
        return ""  # 钟点显示只表达当日或次日；完整日期仍保留给排程核对。
    return ("次日 " if days else "") + end.strftime("%H:%M")


def _event_location(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        lng, lat = map(float, value.split(","))
        if math.isfinite(lng) and math.isfinite(lat) and -180 <= lng <= 180 and -90 <= lat <= 90:
            return value
    except (TypeError, ValueError):
        pass
    return None


def _query_window(date: str, start: str, end: str) -> tuple[datetime.datetime, datetime.datetime]:
    day = datetime.date.fromisoformat(date)

    def minutes(value: str, *, ending: bool = False) -> int:
        if ending and value == "24:00":
            return 1440
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,2}:[0-9]{2}", value):
            raise ValueError("时间格式不正确")
        hour, minute = map(int, value.split(":"))
        if hour >= 24 or minute >= 60:
            raise ValueError("时间超出范围")
        return hour * 60 + minute

    begin, finish = minutes(start or "00:00"), minutes(end or "24:00", ending=True)
    if begin == finish:
        raise ValueError("时间段不能为空")
    if finish < begin:
        finish += 1440
    midnight = datetime.datetime.combine(day, datetime.time(), datetime.timezone(datetime.timedelta(hours=8)))
    return midnight + datetime.timedelta(minutes=begin), midnight + datetime.timedelta(minutes=finish)


def _time_label(value: datetime.datetime, day: datetime.date) -> str:
    days = (value.date() - day).days
    prefix = {0: "", 1: "次日 ", -1: "前一日 "}.get(days, value.strftime("%Y-%m-%d "))
    return prefix + value.strftime("%H:%M")


async def _gdg_events(city: str) -> list[dict]:
    chapter = GDG_CHAPTERS.get(city)
    if not chapter:
        return []
    cache_key = f"gdg:{chapter}"
    data = storage.cache_get(cache_key)
    if data is None:
        url = f"https://gdg.community.dev/api/event_slim/for_chapter/{chapter}/"
        params = {
            "status": "Live",
            "include_cohosted_events": "true",
            "visible_on_parent_chapter_only": "true",
            "order": "start_date",
            "page_size": 20,
        }
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.get(url, params=params)
        resp.raise_for_status()
        data = resp.json()
        storage.cache_set(cache_key, data, 6 * 3600)
    out = []
    for e in data.get("results") or []:
        out.append(
            {
                "id": f"gdg-{e['id']}",
                "title": e.get("title", ""),
                # 保留来源日期和时区，统一交给 event_window 核对；缺失结束时间不能编造。
                "start": e.get("start_date"),
                "end": e.get("end_date"),
                "city": city,
                "venue": "见活动页",
                "tags": ["GDG", "谷歌开发者社区", "开发者", "AI"],
                "description": (e.get("description_short") or "")[:200],
                "access": "按活动页报名",
                "url": e.get("static_url") or e.get("url") or f"https://gdg.community.dev/gdg-shanghai/",
                "source": "GDG 上海（gdg.community.dev，实时）",
            }
        )
    storage.save_events([event for event in out if event_window(event)], source_file=cache_key)
    return out


async def find_events(
    date: str,
    interests: list[str] | None = None,
    city: str = "上海",
    start_time: str = "",
    end_time: str = "",
    keyword: str = "",
    limit: int = 6,
) -> dict:
    """活动雷达：找某天、某个时间段里和兴趣相关的活动（论坛、展会体验、黑客松、技术社区活动），排进行程空档。

    Args:
        date: 哪天，YYYY-MM-DD。
        interests: 兴趣，例如 ["AI Agent", "创业"]，用来给活动排序。
        city: 城市，例如"上海"。
        start_time: 时间段开始，HH:MM，例如"14:00"；留空表示全天。
        end_time: 时间段结束，HH:MM；早于开始时间表示次日，24:00 表示当天午夜。
        keyword: 只要标题或介绍里有这个词的活动（可选）。
        limit: 最多返回几个，默认 6。

    Returns:
        events 列表：活动 id、标题、开始结束时间、场馆位置、标签、嘉宾、入场要求、活动链接。
        排进行程时用活动 id。
    """
    try:
        try:
            query_start, query_end = _query_window(date, start_time, end_time)
        except (TypeError, ValueError, OverflowError):
            return {"error": "日期或时间段不正确，请用 YYYY-MM-DD 和 HH:MM；开始和结束不能相同。"}
        city = _city(city)
        words = _words(interests or [])
        notes = []
        gdg = []
        try:
            gdg = await _gdg_events(city)
        except (httpx.HTTPError, ValueError, KeyError):
            notes.append("GDG 活动接口暂时连不上，本次未使用旧 GDG 资料，只查了本地活动库")
        # SQLite 的 date 是来源 start 的日期前缀，可能是 UTC 或前夜；不能用它直接排除候选。
        # GDG 编号只使用本次成功取得的来源快照，避免与存库副本重复或继续展示已撤下的场次。
        events = [event for event in storage.query_events(city, date, include_other_dates=True)
                  if not isinstance(event, dict) or not str(event.get("id", "")).startswith("gdg-")]
        events += gdg

        picked = []
        unverified = False
        for e in events:
            window = event_window(e)
            if not window:
                unverified = True
                continue
            opening, closing = window
            if opening >= query_end or closing <= query_start:
                continue
            if keyword and keyword.lower() not in (e["title"] + e.get("description", "")).lower():
                continue
            picked.append((_score(e, words), opening, e, closing))
        if words:
            matched = [p for p in picked if p[0] > 0]
            picked = matched or picked
        picked.sort(key=lambda x: (-x[0], x[1]))

        out: list[dict[str, Any]] = []
        for _, opening, e, closing in picked[: max(1, min(int(limit or 6), 15))]:
            item = {
                "id": e["id"],
                "title": e["title"],
                "time": f"{_time_label(opening, query_start.date())}-{_time_label(closing, query_start.date())}",
                "place": " ".join(x for x in (e.get("venue"), e.get("room")) if x),
                "tags": e.get("tags", []),
                "speakers": e.get("speakers", [])[:3],
                "access": e.get("access"),
                "url": e.get("url"),
            }
            if not _event_location(e.get("location")):
                item["location_status"] = "地点待核实，暂不能直接排程；请先查看活动页"
            out.append({k: v for k, v in item.items() if v})
        result = {"date": date, "city": city, "count": len(out), "events": out}
        if query_end.date() > query_start.date() and end_time and end_time != "24:00":
            notes.append(f"按北京时间 {query_start:%Y-%m-%d %H:%M} 至 {query_end:%Y-%m-%d %H:%M} 查询（跨午夜）")
        if unverified:
            notes.append("部分活动的固定起止时间尚未核实，未列入可安排的场次")
        if not out:
            result["tip"] = "这个时间段没找到相关活动，可以放宽时间或换个兴趣词"
        if any("论坛" in e.get("tags", []) for e in out):
            notes.append("科技周论坛场次要「会议通行证」；普通观众通行证可以去黑客松、灵感闪聊、AI 沉浸体验等开放区域")
        if notes:
            result["notes"] = notes
        return result
    except Exception:
        logging.getLogger(__name__).exception("工具 %s 出错", "find_events")
        return {"error": "这一步内部出错了，请换个说法再试一次"}


def event_as_stop(event: dict) -> dict:
    """把活动转成行程里一站需要的信息。"""
    window = event_window(event)
    source_start = _event_datetime(event.get("start"))
    if source_start and source_start.tzinfo is not None:
        source_start = source_start.astimezone(datetime.timezone(datetime.timedelta(hours=8)))
    fixed_start = source_start.strftime("%H:%M") if source_start else ""
    location = _event_location(event.get("location"))
    return {
        "kind": "event",
        "id": event["id"],
        "name": event["title"],
        "icon": "🎤",
        "category": "活动",
        "location": location,
        **({"warnings": ["活动地点坐标尚未核实，暂时不能排进行程，请先查看活动页"]} if not location else {}),
        "address": " ".join(x for x in (event.get("venue"), event.get("room")) if x),
        "fixed_start": fixed_start,
        "fixed_end": _event_end_hm(event),
        **({"fixed_start_at": window[0].isoformat(), "fixed_end_at": window[1].isoformat()} if window else {}),
        "access": event.get("access"),
        "links": {"活动页": event["url"]} if event.get("url") else {},
    }


if __name__ == "__main__":  # 手动试一下：uv run python -m app.tools.events
    import asyncio

    print(json.dumps(asyncio.run(find_events("2026-11-21", ["AI Agent"], start_time="13:00")), ensure_ascii=False, indent=1))
