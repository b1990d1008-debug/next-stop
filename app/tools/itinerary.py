"""排行程 + 存行程。

分工：模型只决定"去哪几站、按什么顺序、各待多久"；
几点到、路上多久、营业时间对不对得上，都由程序用高德的数据算出来。
这样时间表里的数字不经过模型转述，不会抄错。
"""

import logging
import asyncio
import datetime
import math
import re
from typing import Any

from google.adk.tools import ToolContext
from pydantic import BaseModel, Field

from .. import storage
from ..buddy import buddy_note
from ..budget_guard import guard as budget_guard
from ..budget_review import budget_review
from ..stop_notes import automatic_note, notes_for_save, saved_note
from ..tool_guard import user_text
from .amap import AmapError, _city, resolve_place, route_between, search_places
from .events import event_as_stop, event_window
from .weather import get_weather

WEEK = "一二三四五六日"
# 没说待多久时的默认时长（分钟）
DEFAULT_STAY = {"🍜": 75, "☕": 45, "🖼": 90, "🏞": 60, "🛍": 60, "🍸": 90, "🎤": 60, "📍": 60}
# 比定好的开始时间晚到这么几分钟以内，不算迟到：路程本来就是估的，差一两分钟不值得报警、重排
LATE_OK_MIN = 5


class Stop(BaseModel):
    ref: str = Field(description="地点 id（search_places 返回的 id）、活动 id（find_events 返回的 id），或者地点名")
    stay_min: int = Field(default=0, description="在这里待多少分钟；不填就按类型给默认值，活动按活动时长")
    note: str = Field(default="", description="用户明确要写入本站的备注原文；自动店铺介绍由程序取地图/活动资料生成，不填模型改写、推断的套餐或优惠")
    start_at: str = Field(default="", description="必须几点开始（HH:MM），一般不用填；活动会自动按开始时间")


def normalize_stops(stops) -> tuple[list[Stop], str]:
    """把模型传来的 stops 整理成 Stop 列表；不合格时返回中文原因，不抛异常。"""
    if not isinstance(stops, list) or not stops:
        return [], "stops 不能为空，要一个列表"
    aliases = {
        "ref": ("id", "place_id", "poi_id", "event_id", "name", "place", "title"),
        "stay_min": ("stay", "duration", "duration_min", "minutes"),
        "note": ("notes", "tip", "reason"),
        "start_at": ("start", "start_time", "time"),
    }
    normalized = []
    for n, item in enumerate(stops, 1):
        reason = (
            f'stops 第 {n} 项缺少 ref。每一项都要有 ref（search_places / find_events 返回的 id），'
            '例如 {"ref": "B0FFF9ZV3V", "stay_min": 60, "note": ""}；备注没有资料依据时留空'
        )
        try:
            if isinstance(item, Stop):
                stop = item
            else:
                if isinstance(item, str):
                    data = {"ref": item}
                elif isinstance(item, dict):
                    data = dict(item)
                    for field, names in aliases.items():
                        if field not in data:
                            for name in names:
                                if name in data:
                                    data[field] = data[name]
                                    break
                else:
                    return [], reason
                try:
                    data["stay_min"] = int(data.get("stay_min", 0))
                except (TypeError, ValueError, OverflowError):
                    data["stay_min"] = 0
                stop = Stop(**data)
            if not stop.ref.strip():
                return [], reason
            normalized.append(stop)
        except Exception:
            return [], reason
    return normalized, ""


# ---------- 时间小工具 ----------
def _to_min(hhmm: str) -> int:
    h, m = hhmm.strip().split(":")
    return int(h) * 60 + int(m)


def _to_hm(minutes: int) -> str:
    minutes = int(minutes)
    day, rest = divmod(minutes, 1440)
    text = f"{rest // 60:02d}:{rest % 60:02d}"
    return f"次日 {text}" if day else text


def _round_up_5(minutes: int) -> int:
    return -(-minutes // 5) * 5


def _fixed_time_min(value: Any) -> int | None:
    match = re.fullmatch(r"(?:(次日)\s*)?([0-9]{1,2}):([0-9]{2})", value.strip()) if isinstance(value, str) else None
    if not match:
        return None
    next_day, hour, minute = match.groups()
    if int(hour) > 23 or int(minute) > 59:
        return None
    return int(hour) * 60 + int(minute) + (1440 if next_day else 0)


def _event_end_min(info: dict) -> int | None:
    end = _fixed_time_min(info.get("fixed_end"))
    start = _fixed_time_min(info.get("fixed_start"))
    if end is not None and start is not None and end <= start:
        return None  # 没有明确次日资料时，不能把倒置或同一钟点猜成跨夜活动。
    return end


# ---------- 营业时间 ----------
def _parse_days(spec: str) -> set[int] | None:
    """"周一至周五" → {0,1,2,3,4}；"每天" → 全部；没写日子 → None（表示每天）；写了别的（节假日）→ 空集。"""
    spec = spec.replace("天", "日")
    days: set[int] = set()
    for a, b in re.findall(r"周([一二三四五六日])(?:\s*(?:至|-|到|~)\s*周?([一二三四五六日]))?", spec):
        i, j = WEEK.index(a), WEEK.index(b) if b else WEEK.index(a)
        days.update(range(i, j + 1) if j >= i else [*range(i, 7), *range(0, j + 1)])
    if days:
        return days
    if any(w in spec for w in ("每日", "每周", "全周", "每天")):
        return set(range(7))
    return set() if re.search(r"[一-鿿]", spec) else None


def parse_week_hours(text: str) -> dict[int, list[tuple[int, int]]] | None:
    """高德的一周营业时间 → {星期几: [(开门分钟, 关门分钟)]}。看不懂就返回 None。"""
    if not text:
        return None
    t = text.replace("：", ":").replace("～", "-").replace("~", "-").replace("—", "-").replace("－", "-").replace("–", "-")
    if "24小时" in t:
        return {d: [(0, 1440)] for d in range(7)}
    result: dict[int, list[tuple[int, int]]] = {}
    for seg in re.split(r"[；;\n]", t):
        times = re.findall(r"(\d{1,2}:\d{2})\s*-\s*(次日)?\s*(\d{1,2}:\d{2})", seg)
        if not times:
            continue
        intervals = []
        for a, nextday, b in times:
            s, e = _to_min(a), _to_min(b)
            if nextday or e <= s:
                e += 1440
            intervals.append((s, e))
        days = _parse_days(seg[: seg.find(times[0][0])])
        for d in range(7) if days is None else days:
            result.setdefault(d, []).extend(intervals)
    # 同一天有重叠的时段就合并（高德有时把不同服务的时间都列出来）
    for d, spans in result.items():
        merged: list[tuple[int, int]] = []
        for s, e in sorted(spans):
            if merged and s <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], e))
            else:
                merged.append((s, e))
        result[d] = merged
    return result or None


def _spans_text(spans: list[tuple[int, int]]) -> str:
    if not spans:
        return "不营业"
    if spans == [(0, 1440)]:
        return "全天开放"
    return "，".join(f"{_to_hm(s)}-{_to_hm(e)}" for s, e in spans)


def _hours_for_day(place: dict, date: datetime.date) -> tuple[list[tuple[int, int]] | None, str]:
    """返回（那天的营业时段, 显示用的文字）。"""
    week = parse_week_hours(place.get("open_week", ""))
    if week is not None:
        spans = week.get(date.weekday(), [])
        return spans, _spans_text(spans)
    today = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).date()
    if date == today and place.get("open_today"):
        raw = place["open_today"].split("：", 1)[-1]
        spans = parse_week_hours(raw)
        return (spans or {}).get(date.weekday()), raw
    return None, ""


def _check_hours(spans, start: int, end: int) -> str:
    if spans is None:
        return ""
    if not spans:
        return "那天不营业"
    for s, e in spans:
        if s <= start and end <= e:
            return ""
    for s, e in spans:
        if start < s < end or start < s:
            return f"{_to_hm(s)} 才开门"
        if s <= start < e < end:
            return f"{_to_hm(e)} 关门，待不到 {_to_hm(end)}"
    return "不在营业时间内"


# ---------- 文字版时间表 ----------
def _travel_text(travel: dict | None) -> str:
    if not travel:
        return "—"
    if travel.get("error"):
        return "路线没算出来"
    mode = travel.get("mode", "")
    if mode == "公共交通":
        lines = [s.split("（")[0] for s in travel.get("steps", []) if not s.startswith("步行")]
        mode = " → ".join(lines) or "公共交通"
    text = f"{mode} {travel.get('duration_min', '?')} 分钟"
    if travel.get("fee_yuan") and travel.get("mode") == "打车":
        text += f"（约 {travel['fee_yuan']:g} 元）"
    return text


def _links_text(links: dict) -> str:
    names = {"高德地图": "导航", "大众点评": "点评", "小红书": "小红书", "活动页": "活动页"}
    return " · ".join(f"[{names.get(k, k)}]({v})" for k, v in links.items())


_CASUAL_FOOD_WORDS = ("快餐", "小吃", "咖啡", "茶艺", "甜品", "冷饮", "糕饼", "饮品", "奶茶", "面包", "烘焙", "便利店")


def popular_restaurant_tip(info: dict) -> str:
    """只根据高德真实返回的第一主分类、评分、人均和电话，判断是否为建议提前预约的热门正餐餐厅。"""
    if info.get("kind") != "place" or info.get("icon") != "🍜":
        return ""
    primary_type = str(info.get("type_full") or "").split("|", 1)[0]
    category_text = f"{info.get('category') or ''} {primary_type}"
    if any(word in category_text for word in _CASUAL_FOOD_WORDS):
        return ""
    rating = info.get("rating")
    cost = info.get("cost_per_person")
    has_rating = isinstance(rating, (int, float)) and not isinstance(rating, bool) and math.isfinite(rating)
    has_cost = isinstance(cost, (int, float)) and not isinstance(cost, bool) and math.isfinite(cost)
    is_popular = (has_rating and rating >= 4.5) or (has_rating and has_cost and rating >= 4.3 and cost >= 180)
    if not is_popular:
        return ""
    tel = str(info.get("tel") or "").strip()
    head = f"热门餐厅（高德评分 {rating:g}），建议提前预约或线上取号"
    if tel:
        return f"{head}；高德登记电话：{tel}（以店内为准）。"
    return f"{head}；可先通过点评或高德查看订座与排号方式。"


def to_markdown(it: dict) -> str:
    d = datetime.date.fromisoformat(it["date"])
    head = f"**{d.month}/{d.day}（周{WEEK[d.weekday()]}）{it.get('title') or ''}**"
    w = it.get("weather")
    if w:
        head += f"｜{w['weather']} {w['temp']}" + (f"，降雨 {w['rain_chance']}" if w.get("rain_chance") else "")
    rows = ["| 时间 | 安排 | 去下一站 |", "| --- | --- | --- |"]
    stops = it["stops"]
    first_travel = stops[0].get("travel") if stops else None
    rows.append(f"| {it['start']['time']} | {it['start']['name']} 出发 | {_travel_text(first_travel)} |")
    for i, s in enumerate(stops):
        nxt = stops[i + 1].get("travel") if i + 1 < len(stops) else None
        mark = " ⚠️" if s.get("warnings") else ""
        if s.get("wait_min", 0) >= 10:
            mark += f"（早到 {s['wait_min']} 分钟，可以先逛逛）"
        rows.append(f"| {s['start']}–{s['end']} | {s['icon']} {s['name']}{mark} | {_travel_text(nxt) if nxt else '结束'} |")

    details = []
    for s in stops:
        parts = [f"{s['icon']} **{s['name']}**"]
        if s["kind"] == "event":
            parts += [x for x in (s.get("address"), s.get("access")) if x]
        else:
            if s.get("category"):
                parts.append(s["category"])
            if s.get("rating"):
                parts.append(f"评分 {s['rating']:g}")
            if s.get("cost_per_person"):
                parts.append(f"人均 {s['cost_per_person']:g} 元")
            parts.append(f"那天营业 {s['hours']}" if s.get("hours") else "营业时间以当天为准")
        if s.get("note"):
            parts.append(s["note"])
        if s.get("reservation_tip"):
            parts.append(f"预约提醒：{s['reservation_tip']}")
        if s.get("links"):
            parts.append(_links_text(s["links"]))
        details.append("- " + "｜".join(parts))

    out = [head, "", *rows, ""]
    warns = [f"⚠️ {s['name']}：{'；'.join(s['warnings'])}" for s in stops if s.get("warnings")]
    if warns:
        out += warns + [""]
    out += details
    return "\n".join(out)


# ---------- 工具本体 ----------
async def _resolve_stop(stop: Stop, city: str) -> dict:
    ref = stop.ref.strip()
    event = storage.get_event(ref)
    if event:
        return event_as_stop(event)
    if ref.startswith("gdg-"):
        return {"kind": "unknown", "name": ref, "icon": "🎤",
                "warnings": ["这场 GDG 活动资料尚未核实，请重新查找活动，不能把活动编号当地点搜索"]}
    place = storage.get_place(ref)
    if not place:
        found = await search_places(ref, city=city, limit=1)
        if found.get("places"):
            place = found["places"][0]
    if not place:
        return {"kind": "unknown", "name": ref, "icon": "📍", "warnings": ["没找到这个地点"]}
    return {"kind": "place", **place}


def _session_ids(tool_context: ToolContext) -> tuple[str, str]:
    ic = getattr(tool_context, "_invocation_context", None)
    session = getattr(tool_context, "session", None) or getattr(ic, "session", None)
    session_id = getattr(session, "id", "") or "local"
    user_id = getattr(session, "user_id", "") or getattr(ic, "user_id", "") or "user"
    return session_id, user_id


async def save_itinerary(
    tool_context: ToolContext,
    date: str,
    start_time: str,
    start_point: str,
    stops: list[Stop],
    city: str = "上海",
    transport: str = "auto",
    title: str = "",
) -> dict:
    """排好一天的行程并保存。你只要给出发点、出发时间和按顺序的各站；
    几点到、路上多久、营业时间对不对得上，由程序用高德数据算好。

    用户改行程时（换一站、加一站、删一站、改顺序、改出发时间），改好 stops 再调用一次，整天重新算。

    Args:
        date: 哪天，YYYY-MM-DD。
        start_time: 出发时间，HH:MM。
        start_point: 出发点：地点名、地点 id 或经纬度。
        stops: 按顺序的各站。每站 ref 填 search_places / find_events 返回的 id（没有 id 才填名字），
            stay_min 填待多久（分钟）；用户未指定吃饭时间时，靠合理的站点顺序与停留时长让午饭自然落在
            11:00–12:00 左右、晚饭落在 18:00–19:00 左右，午饭后到晚饭前安排下午活动衔接，不要留超长空档，
            也不要对前面已排满时间的午饭硬填更早的 start_at；
            note 仅逐字填写用户明确要写入的备注，
            例如“第2站备注改为：带水”。已有手写和编辑攻略备注由程序保留；
            自动介绍由程序取地图/活动字段生成，不编造菜品、展览、团购、设施或店铺楼层。
        city: 城市，例如"上海"。
        transport: 交通方式：auto（近的步行、远的公共交通）/ walking / transit / driving（打车）/ bicycling。
        title: 这天的标题，例如"静安寺看展 + 本帮菜"。

    Returns:
        itinerary_id、算好的时间表（markdown，可以直接展示）和需要注意的问题（warnings）。
        costs.total 是已计入交通的费用合计；回复全程花费和预算差额时用它，
        spend_per_person 保留为不含交通的地点人均小计。预算信息见 budget_limit / over_budget；
        budget_review 按已有参考价列出高费用站、缺价项目及有条件的替代价目标，不授权改变用户必留站。
    """
    from ..stop_edit import scope
    if scope(tool_context.state):
        return {"error": "当前只编辑一站，请调用 propose_stop_edit；不能重新保存整天行程。"}
    try:
        stops, reason = normalize_stops(stops)
        if reason:
            return {"error": reason}
        trusted_notes, reason = notes_for_save(stops, tool_context.state, user_text(tool_context),
                                             invocation_id=getattr(tool_context, "invocation_id", ""))
        if reason:
            return {"error": reason}
        session_id, _ = _session_ids(tool_context)
        itinerary = await compute_itinerary(
            date=date, start_time=start_time, start_point=start_point, stops=stops,
            city=city, transport=transport, title=title, itinerary_id=f"{session_id[:12]}-{date}",
            trusted_notes=trusted_notes,
        )
        if "error" in itinerary:
            return itinerary
        return commit_itinerary(tool_context, itinerary)
    except Exception:
        logging.getLogger(__name__).exception("工具 %s 出错", "save_itinerary")
        return {"error": "这一步内部出错了，请换个说法再试一次"}


async def compute_itinerary(
    *, date: str, start_time: str, start_point: str | dict, stops: list, city: str = "上海",
    transport: str = "auto", title: str = "", itinerary_id: str,
    trusted_notes: dict | None = None,
) -> dict:
    """只计算行程，不碰会话、不保存行程；出发信息不对或站点为空时返回错误。"""
    stops, reason = normalize_stops(stops)
    if reason:
        return {"error": reason}
    city = _city(city)
    try:
        day = datetime.date.fromisoformat(date)
        t = _to_min(start_time)
        if isinstance(start_point, dict):
            start = start_point
            if not start.get("name") or not start.get("location"):
                raise ValueError("出发点需要名称和经纬度")
        else:
            start = storage.get_place(start_point.strip()) or await resolve_place(start_point, city)
    except (ValueError, AmapError) as e:
        return {"error": f"出发信息不对：{e}"}
    # 出发点是坐标时，高德会告诉我们它在哪个城市：天气、路线都按它来，不管调用时 city 填了什么
    city = start.get("city") or city

    resolved = await asyncio.gather(*[_resolve_stop(s, city) for s in stops])

    midnight = datetime.datetime.combine(day, datetime.time(), tzinfo=datetime.timezone(datetime.timedelta(hours=8)))
    next_midnight = midnight + datetime.timedelta(days=1)
    event_windows = {}
    event_warnings = []
    for i, (want, info) in enumerate(zip(stops, resolved)):
        if info.get("kind") != "event":
            continue
        window = event_window({"start": info.get("fixed_start_at"), "end": info.get("fixed_end_at")})
        if not window:
            continue
        opening, closing = window
        if closing <= midnight or opening >= next_midnight:
            event_warnings.append(
                f"第 {i + 1} 站「{info.get('name') or want.ref}」：活动固定时间为 "
                f"{opening:%Y-%m-%d %H:%M}–{closing:%Y-%m-%d %H:%M}，与出行日期 {date} 没有重合，请改选日期或场次"
            )
            continue
        relative = tuple(int((value - midnight).total_seconds() // 60) for value in window)
        if relative[1] >= 2880 and not want.stay_min:
            event_warnings.append(f"第 {i + 1} 站「{info.get('name') or want.ref}」：活动跨越多天，请明确当天停留时长，不能把整场结束时间写成次日")
            continue
        event_windows[i] = relative
    if event_warnings:
        return {"error": "活动时间无法用于这份行程，原行程未改变。", "warnings": event_warnings}

    # 每一段路一起算（互不依赖）
    points = [start, *resolved]

    async def leg(a: dict, b: dict) -> dict | None:
        if not a.get("location") or not b.get("location"):
            return None
        try:
            return await route_between(a, b, transport, city)
        except Exception as e:  # 一段算不出来不影响其它段
            return {"error": str(e) or type(e).__name__}

    legs = await asyncio.gather(*[leg(points[i], points[i + 1]) for i in range(len(resolved))])

    # 未知用时会影响这一站及后续全部时刻，不能拿零分钟拼出可保存的整天时间表。
    route_warnings = []
    for i, (info, travel) in enumerate(zip(resolved, legs)):
        minutes = travel.get("duration_min") if isinstance(travel, dict) else None
        if (not isinstance(travel, dict) or travel.get("error") or isinstance(minutes, bool)
                or not isinstance(minutes, (int, float)) or not math.isfinite(minutes) or minutes <= 0):
            route_warnings.append(
                f"第 {i + 1} 站「{info.get('name') or stops[i].ref}」：交通用时未确认，无法可靠计算到达和后续时间"
            )
            route_warnings.extend(f"第 {i + 1} 站：{warning}" for warning in info.get("warnings", []))
    if route_warnings:
        return {"error": "交通资料不足，暂时无法排出可靠时间表；原行程未改变。", "warnings": route_warnings}

    out_stops: list[dict[str, Any]] = []
    total_travel = 0
    for i, (want, info, travel) in enumerate(zip(stops, resolved, legs)):
        warnings = list(info.get("warnings", []))
        minutes = travel["duration_min"]
        total_travel += minutes
        arrive = t + minutes
        target = want.start_at or info.get("fixed_start") or ""
        begin = _round_up_5(arrive)
        fixed_start = event_windows[i][0] if i in event_windows else _fixed_time_min(info.get("fixed_start"))
        if info.get("kind") == "event" and fixed_start is not None:
            requested_start = _fixed_time_min(want.start_at) if want.start_at else None
            if want.start_at and requested_start is None:
                return {"error": "活动的指定开始时间格式不正确，请使用 HH:MM；原行程未改变。"}
            if requested_start is not None and requested_start < fixed_start:
                warnings.append(f"活动固定于 {info.get('fixed_start')} 开始，不能提前到 {want.start_at}，已按真实开场时间安排")
            tm = max(fixed_start, requested_start if requested_start is not None else fixed_start)
            if tm >= arrive - LATE_OK_MIN:
                begin = max(0, tm)
            begin = max(begin, fixed_start)
            late = max(arrive, begin) - fixed_start
            if late > LATE_OK_MIN:
                opening = info.get("fixed_start_at") or info.get("fixed_start")
                warnings.append(f"按当前安排 {_to_hm(max(arrive, begin))} 才参加，比活动固定开始时间 {opening} 晚 {late:g} 分钟，请确认能否参加")
        elif target:
            tm = _to_min(target)
            if tm >= arrive - LATE_OK_MIN:
                begin = tm
            else:
                warnings.append(f"按路程 {_to_hm(arrive)} 才到，比 {target} 晚 {arrive - tm} 分钟")
        fixed_end = (event_windows[i][1] if i in event_windows else _event_end_min(info)) if info.get("kind") == "event" else None
        stay = want.stay_min or (
            fixed_end - begin if fixed_end is not None else DEFAULT_STAY.get(info.get("icon", "📍"), 60)
        )
        stay = max(stay, 10)
        end = begin + stay

        if info.get("kind") == "event":
            if fixed_end is None:
                warnings.append("活动结束时间未提供或无法确认，请核对活动安排")
            elif arrive >= fixed_end or begin >= fixed_end:
                warnings.append(f"活动已于 {_to_hm(fixed_end)} 结束，按当前安排到达时已结束，请调整这一站")
            elif end > fixed_end:
                warnings.append(f"活动 {_to_hm(fixed_end)} 结束，当前停留排到 {_to_hm(end)}，请缩短停留或调整这一站")

        hours_text = ""
        if info.get("kind") == "place":
            spans, hours_text = _hours_for_day(info, day)
            problem = _check_hours(spans, begin, end)
            if problem:
                warnings.append(problem)

        reservation_tip = popular_restaurant_tip(info)
        stop = {
            "index": i + 1,
            "kind": info.get("kind"),
            "id": info.get("id"),
            "name": info.get("name"),
            "icon": info.get("icon", "📍"),
            "category": info.get("category"),
            "typecode": info.get("typecode"),
            "type_full": info.get("type_full"),
            "start": _to_hm(begin),
            "end": _to_hm(end),
            "stay_min": stay,
            "wait_min": begin - arrive if begin > arrive + 4 else 0,
            **(saved_note((trusted_notes or {}).get(i)) or automatic_note(info)),
            "rating": info.get("rating"),
            "cost_per_person": info.get("cost_per_person"),
            "hours": hours_text,
            "address": info.get("address"),
            "tel": info.get("tel"),
            "reservation_tip": reservation_tip,
            "location": info.get("location"),
            "photo": info.get("photo"),
            "access": info.get("access"),
            "links": info.get("links", {}),
            "travel": travel,
            "warnings": warnings,
        }
        out_stops.append({k: v for k, v in stop.items() if v not in (None, "", [], {})})
        if stop.get("note_source") == "user":
            out_stops[-1]["note"] = stop["note"]  # 明确清空也是用户选择，不能下次重新填入。
        t = end

    weather = None
    w = await get_weather(city, date)
    if w.get("days"):
        weather = w["days"][0]

    itinerary = {
        "id": itinerary_id,
        "title": title,
        "date": date,
        "weekday": f"周{WEEK[day.weekday()]}",
        "city": city,
        "transport": transport,
        "weather": weather,
        "start": {"name": start["name"], "location": start["location"], "time": _to_hm(_to_min(start_time))},
        "stops": out_stops,
        "end_time": _to_hm(t),
        "total_travel_min": total_travel,
        "spend_per_person": sum(s.get("cost_per_person") or 0 for s in out_stops),
    }
    itinerary["costs"] = cost_breakdown(out_stops)
    # 旅伴寄语：程序按天气和行程写的一两句话（不经过模型），网页显示在行程头部
    itinerary["buddy_note"] = buddy_note(itinerary)
    return itinerary


FOOD_ICONS = {"🍜", "☕", "🍸"}


def cost_breakdown(stops: list[dict]) -> dict:
    """花费明细由程序算，不过模型的手。门票查不到价格，所以不在里面（网页上会说明）。"""
    costs = {"transport": 0.0, "taxi": 0.0, "food": 0.0, "other": 0.0}
    for stop in stops:
        travel = stop.get("travel") or {}
        fee = travel.get("fee_yuan") or 0
        if travel.get("mode") == "公共交通":
            costs["transport"] += fee
        elif travel.get("mode") == "打车":
            costs["taxi"] += fee  # 整车的价钱，不是每个人的
        per_person = stop.get("cost_per_person") or 0
        if stop.get("icon") in FOOD_ICONS:
            costs["food"] += per_person
        elif stop.get("kind") == "place":
            costs["other"] += per_person
    costs = {key: round(value, 1) for key, value in costs.items()}
    costs["total"] = round(sum(costs.values()), 1)
    return costs


def _budget_limit(trip_request: dict | None) -> int | None:
    """需求卡里写了预算就取出上限（"人均 200 元以内" → 200）；没写或看不出数字就是 None。"""
    numbers = [int(n) for n in re.findall(r"\d{2,5}", str((trip_request or {}).get("budget") or ""))]
    return max(numbers) if numbers else None


def commit_itinerary(tool_context, itinerary: dict) -> dict:
    """统一保存计算结果，让普通排程和照着攻略玩使用相同的会话更新方式。"""
    from ..stop_edit import scope
    if scope(tool_context.state):
        return {"error": "单站方案必须由用户在网页确认后保存，原行程未改变。"}
    session_id, user_id = _session_ids(tool_context)
    date = itinerary["date"]
    out_stops = itinerary["stops"]
    # 用户说了预算就由程序把关：模型自己加总容易算漏（M12 验收时 200 的预算排出了 215）。
    # 超了多少也写进行程里，网页直接显示——就算模型没来得及改（平台卡住时会这样），用户也看得到。
    limit = _budget_limit(tool_context.state.get("trip_request"))
    costs = itinerary.get("costs")
    total = costs.get("total") if isinstance(costs, dict) else None
    has_total = (isinstance(total, (int, float)) and not isinstance(total, bool)
                 and math.isfinite(total) and total >= 0)
    # 明细里的 0 也有效，不能被旧地点小计覆盖；旧行程缺明细才沿用原回退。
    spend = total if has_total else itinerary.get("spend_per_person") or 0
    over = bool(limit and spend > limit)
    if over:
        itinerary["over_budget"] = {"limit": limit, "spend": round(spend), "diff": round(spend - limit)}
    else:
        itinerary.pop("over_budget", None)
    if tool_context.state.get("lang") == "en":
        itinerary["buddy_note"] = buddy_note(itinerary, lang="en")
    storage.save_itinerary(itinerary, session_id, user_id)
    tool_context.state["itinerary"] = itinerary  # 网页（第 4 步）从这里读，画地图和时间线
    days = dict(tool_context.state.get("itinerary_days") or {})
    days[date] = itinerary["id"]
    tool_context.state["itinerary_days"] = days

    warnings = [f"{s['name']}：{'；'.join(s['warnings'])}" for s in out_stops if s.get("warnings")]
    if over:
        warnings.append(
            f"全程人均约 {round(spend)} 元，比预算 {limit} 元高了 {round(spend - limit)} 元："
            "先比较满足保留要求的更低价同类候选；最多自行修正两次，仍超预算就如实说明差额，请用户决定取舍"
        )
    result: dict[str, Any] = {
        "itinerary_id": itinerary["id"],
        "warnings": warnings,
        "end_time": itinerary["end_time"],
        "spend_per_person": itinerary["spend_per_person"],
    }
    reservation_reminders = [
        {k: v for k, v in {
            "name": s["name"], "start": s.get("start"), "tel": s.get("tel"), "tip": s["reservation_tip"],
        }.items() if v}
        for s in out_stops if s.get("reservation_tip")
    ]
    if reservation_reminders:
        result["reservation_reminders"] = reservation_reminders
    if has_total:
        # 工具和网页拿同一份数字，避免模型把旧地点小计当成含交通的合计。
        result["costs"] = dict(costs)
        result["cost_note"] = (
            "回复全程花费和预算差额时使用 costs.total（已计入现有交通费用）。"
            "spend_per_person 只是地点人均小计，不含交通；taxi 是整车估价，门票及缺价格资料的项目未计入。"
        )
    else:
        result["cost_note"] = (
            "这份旧行程没有完整费用明细；spend_per_person 仅为地点人均小计，不含交通，"
            "预算比较沿用该小计，不能声称它是含交通的完整总价。"
        )
    if limit is not None:
        result["budget_limit"] = limit
        result["budget_review"] = budget_review(itinerary, limit)
        # 交付前最后一道硬校验：程序复算总价并与记录总计对账，超限时给出确定性裁剪清单。
        # 与 budget_review 同规矩：结论只进工具结果，不落盘、不改行程。
        guard_result = budget_guard(itinerary, limit)
        result["budget_guard"] = guard_result
        if guard_result["status"] == "over":
            result["warnings"].append(
                guard_result["verdict_zh"]
                + "处理顺序以 budget_guard 的裁剪清单为准：先比较同类低价候选，换站后重新保存，"
                "并以新的 budget_guard 结论为准，不能沿用本次未通过的结论声称已达标。"
            )
    if over:
        result["over_budget"] = dict(itinerary["over_budget"])
    if tool_context.state.get("ui") == "web":
        # 网页会直接画时间线和地图：只给模型一行概要，省得它再抄一遍（也更快）
        result["shown_on_web_page"] = True
        result["summary"] = " → ".join(f"{s['start']} {s['name']}" for s in out_stops)
        # 有提醒时这还是中间方案，不能先要求短答，误导模型跳过既定修正。
        next_step = (
            "这份已保存方案仍有提醒，不是已经处理完毕。先在原有共用最多两次自行修正内处理预算和营业提醒；"
            "优先比较本轮已查候选，换站后仍用 save_itinerary 核对路线和营业。"
            "修正结束或现有资料无法继续解决时，再用2–3句报告实际结果和需要用户决定的取舍。"
            if warnings else
            "时间表已经显示在网页上，回复只说 2–3 句：已保存的站数或时段、费用与提醒、想改哪里。"
        )
        result["tip"] = (
            next_step +
            "全程费用只用 costs.total，旧行程没有该值就明确缺明细。"
            "用户想聚会、地点类别或评分，不能证明店铺适合聚会、有包间或提供某种套餐。"
            "价格比较只针对本次已查候选，不称同类最低；只有人均参考价，不能推断缩短停留就会省钱。"
        )
    else:
        result["markdown"] = to_markdown(itinerary)
    return result
