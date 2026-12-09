"""把行程导出成日历文件（iCalendar / .ics）。纯函数，只用标准库。

手机日历、macOS 日历、Apple Watch 都认这个格式：每一站是一个日程，带"该出发了"的提醒。
格式细节照 RFC 5545，规则见 docs/SPEC-v2.md §12.1。
"""

import datetime
from urllib.parse import urlsplit

# 行程里的时间都是北京时间；日历文件里统一写成 UTC，手机会按自己的时区显示。
_BEIJING = datetime.timezone(datetime.timedelta(hours=8))
_UTC = datetime.timezone.utc
_LINE_LIMIT = 75  # RFC 5545：一行最多 75 个字节


def _escape(text: object) -> str:
    """文字类字段里的特殊符号要转义，否则日历软件会把逗号、分号当成分隔符。"""
    return (
        str(text)
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def _fold(line: str) -> list[str]:
    """超过 75 字节就折行；续行以一个空格开头。按字符累加字节数，不会把一个汉字切成两半。"""
    out, current, size = [], "", 0
    for ch in line:
        n = len(ch.encode("utf-8"))
        if size + n > _LINE_LIMIT:
            out.append(current)
            current, size = " ", 1  # 续行标记的那个空格也算进 75 字节
        current += ch
        size += n
    out.append(current)
    return out


def _when(date: str, hm: str) -> datetime.datetime | None:
    """"13:05" 或 "次日 00:30" → 带时区的时间；看不懂就返回 None（那一站不导出）。"""
    try:
        days = 0
        hm = str(hm).strip()
        if hm.startswith("次日"):
            days, hm = 1, hm[2:].strip()
        hour, minute = hm.split(":")
        day = datetime.date.fromisoformat(date) + datetime.timedelta(days=days)
        return datetime.datetime(day.year, day.month, day.day, int(hour), int(minute), tzinfo=_BEIJING)
    except (TypeError, ValueError):
        return None


def _utc(moment: datetime.datetime) -> str:
    return moment.astimezone(_UTC).strftime("%Y%m%dT%H%M%SZ")


def _how_to_get_there(travel: dict | None) -> str:
    if not travel or travel.get("error"):
        return ""
    how = str(travel.get("mode") or "")
    if how == "公共交通":
        # "地铁2号线（A → B，8 站）" 只留线路名，日历里看着清楚
        lines = [str(step).split("（")[0] for step in travel.get("steps") or [] if not str(step).startswith("步行")]
        how = " → ".join(lines) or how
    minutes = travel.get("duration_min")
    return f"{how} {minutes} 分钟" if how and minutes is not None else ""


def _traffic_details(travel: dict) -> list[str]:
    if travel.get("error") or not isinstance(travel.get("details"), list):
        return []
    return [item["text"].replace("\r\n", "\n").replace("\r", "\n").strip()
            for item in travel["details"]
            if isinstance(item, dict) and isinstance(item.get("text"), str) and item["text"].strip()]


def _route_navigation(travel: dict) -> str:
    value = travel.get("nav_link")
    if not isinstance(value, str) or any(ord(char) < 32 for char in value):
        return ""
    try:
        url = urlsplit(value)
        return value if url.scheme == "https" and url.netloc == "uri.amap.com" and url.path == "/navigation" else ""
    except ValueError:
        return ""


def _number(value: object) -> str:
    """4.30 → 4.3，30.0 → 30。"""
    try:
        return f"{float(value):g}"
    except (TypeError, ValueError):
        return str(value)


def _event(itinerary: dict, stop: dict, position: int, *, app_name: str, stamp: str) -> list[str]:
    start = _when(itinerary.get("date", ""), stop.get("start", ""))
    end = _when(itinerary.get("date", ""), stop.get("end", ""))
    name = str(stop.get("name") or "").strip()
    if not start or not end or not name:
        return []
    travel = stop.get("travel") or {}
    links = stop.get("links") or {}

    description = []
    if stop.get("note"):
        description.append(str(stop["note"]))
    facts = []
    if stop.get("rating"):
        facts.append(f"评分 {_number(stop['rating'])}")
    if stop.get("cost_per_person"):
        facts.append(f"人均 {_number(stop['cost_per_person'])} 元")
    if stop.get("hours"):
        facts.append(f"营业 {stop['hours']}")
    if facts:
        description.append(" · ".join(facts))
    how = _how_to_get_there(travel)
    if how:
        description.append(f"怎么去：{how}")
    traffic_details = _traffic_details(travel)
    if traffic_details:
        description.append("交通步骤（坐标估算）：" if travel.get("estimated") else "交通步骤（高德地图）：")
        description.extend(f"{index}. {text}" for index, text in enumerate(traffic_details, start=1))
    if stop.get("access"):
        description.append(str(stop["access"]))
    description.extend(f"⚠️ {warning}" for warning in stop.get("warnings") or [])
    link = ""
    route_navigation = _route_navigation(travel) if traffic_details else ""
    if route_navigation:
        link = route_navigation
        description.append(f"导航：{link}")
    elif links.get("高德地图"):
        link = str(links["高德地图"])
        description.append(f"导航：{link}")
    elif links.get("活动页"):
        link = str(links["活动页"])
        description.append(f"活动页：{link}")
    description.append(f"来自{app_name}")

    location = name + (f"（{stop['address']}）" if stop.get("address") else "")
    try:
        on_the_way = int(travel.get("duration_min") or 0)
    except (TypeError, ValueError):
        on_the_way = 0
    remind = max(10, min(120, on_the_way + 10))  # 提前"路上时间 + 10 分钟"提醒，最少 10、最多 120

    lines = [
        "BEGIN:VEVENT",
        f"UID:{itinerary.get('id', 'itinerary')}-{stop.get('index', position)}@travel-agent",
        f"DTSTAMP:{stamp}",
        f"DTSTART:{_utc(start)}",
        f"DTEND:{_utc(end)}",
        f"SUMMARY:{_escape((stop.get('icon') or '📍') + ' ' + name)}",
        f"LOCATION:{_escape(location)}",
        f"DESCRIPTION:{_escape(chr(10).join(description))}",
    ]
    if link:
        lines.append(f"URL:{link}")  # URL 的值不转义
    lines += [
        "BEGIN:VALARM",
        "ACTION:DISPLAY",
        f"DESCRIPTION:{_escape('该出发去 ' + name + ' 了')}",
        f"TRIGGER:-PT{remind}M",
        "END:VALARM",
        "END:VEVENT",
    ]
    return lines


def validate_full_day(itinerary: dict) -> None:
    """整天导入不能悄悄略过坏站点；旧的纯文本导出规则保持兼容。"""
    stops = itinerary.get("stops") if isinstance(itinerary, dict) else None
    if not isinstance(stops, list) or not stops:
        raise ValueError("这份行程还没有可加入日历的站点。")
    identifiers = set()
    for position, stop in enumerate(stops, start=1):
        if not isinstance(stop, dict):
            raise ValueError(f"第 {position} 站资料不完整，请先修正行程再加入日历。")
        name = stop.get("name")
        start = _when(itinerary.get("date", ""), stop.get("start", ""))
        end = _when(itinerary.get("date", ""), stop.get("end", ""))
        if not isinstance(name, str) or not name.strip() or not start or not end or end <= start:
            raise ValueError(f"第 {position} 站缺少有效名称或起止时间，暂不能完整导入整天行程。请先修正这一站。")
        identifier = str(stop.get("index", position))
        if identifier in identifiers:
            raise ValueError("行程站序有重复，可能导致日历漏掉站点，请先重新排好再加入日历。")
        identifiers.add(identifier)


def build_ics(itinerary: dict, *, app_name: str, now: datetime.datetime | None = None) -> str:
    """把一份行程变成 iCalendar（.ics）文本。每一站一个日程，带"该出发了"的提醒。"""
    stamp = _utc(now or datetime.datetime.now(_UTC))
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//travel-agent//itinerary//ZH",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_escape(itinerary.get('title') or app_name)}",
    ]
    for position, stop in enumerate(itinerary.get("stops") or [], start=1):
        lines += _event(itinerary, stop, position, app_name=app_name, stamp=stamp)
    lines.append("END:VCALENDAR")
    return "\r\n".join(piece for line in lines for piece in _fold(line)) + "\r\n"
