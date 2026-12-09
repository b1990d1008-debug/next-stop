"""我的足迹：把行程拍成快照、做成给网页用的卡片、算统计。纯函数，不加载智能体、不联网。

为什么要拍快照：行程表里同一条记录会被后来的修改覆盖；足迹是"当时真的去了什么"，不能跟着变。
"""

import datetime
import math
from collections import Counter
from copy import deepcopy

from .ids import new_id

WEEK = "一二三四五六日"


def _number(value) -> float | None:
    """是数字就返回它（True / False 不算数字）。"""
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _whole(value: float) -> int:
    """四舍五入成整数。不用 round：它遇到 .5 会往偶数靠（454.5 会变成 454）。"""
    return math.floor(value + 0.5)


def make_trip(itinerary: dict, *, user_id: str, now: float) -> dict:
    """把一份行程变成一条足迹记录（还没存库）。"""
    date = itinerary["date"]
    return {
        "id": new_id("t", 9), "user_id": user_id, "itinerary_id": itinerary["id"], "date": date,
        "city": itinerary.get("city") or "", "title": itinerary.get("title") or f"{date} 的行程",
        "data": deepcopy(itinerary), "rating": 0, "note": "", "created": now, "updated": now,
    }


def trip_card(trip: dict) -> dict:
    """给网页和海报用的精简版。不带出发点：那可能是用户的家。"""
    itinerary = trip.get("data") or {}
    every_stop = itinerary.get("stops") or []
    stops = [
        {"name": s.get("name") or "", "icon": s.get("icon") or "", "start": s.get("start") or "",
         "end": s.get("end") or "", "location": s["location"]}
        for s in every_stop if s.get("location")
    ]
    # 路程把所有站都算上，包括没有坐标、画不到地图上的那几站
    meters = sum(_number((s.get("travel") or {}).get("distance_m")) or 0 for s in every_stop)
    spend = _number((itinerary.get("costs") or {}).get("total"))
    if spend is None:
        spend = _number(itinerary.get("spend_per_person")) or 0
    return {
        "id": trip["id"], "date": trip["date"], "weekday": itinerary.get("weekday") or "",
        "city": trip.get("city") or "", "title": trip.get("title") or "",
        "rating": trip.get("rating") or 0, "note": trip.get("note") or "",
        "stops": stops, "stop_count": len(stops), "km": round(meters / 1000, 1),
        "travel_min": _number(itinerary.get("total_travel_min")) or 0, "spend": _whole(spend),
    }


def footprint_stats(cards: list[dict]) -> dict:
    """足迹页顶上的那几个数字。没有足迹时全是 0。"""
    stops = [s for card in cards for s in card["stops"]]
    cities = Counter(card["city"] for card in cards if card.get("city"))
    icons = Counter(s["icon"] for s in stops if s.get("icon"))
    dates = sorted(card["date"] for card in cards if card.get("date"))
    return {
        "trips": len(cards),
        "places": len({s["name"] for s in stops}),
        "km": round(sum(card["km"] for card in cards), 1),
        "travel_hours": round(sum(card["travel_min"] for card in cards) / 60, 1),
        "spend": _whole(sum(card["spend"] for card in cards)),
        # 次数多的在前；一样多的按名字排，这样每次打开顺序都一样
        "cities": [{"name": name, "count": count}
                   for name, count in sorted(cities.items(), key=lambda item: (-item[1], item[0]))],
        "icons": [{"icon": icon, "count": count}
                  for icon, count in sorted(icons.items(), key=lambda item: (-item[1], item[0]))[:6]],
        "first_date": dates[0] if dates else "", "last_date": dates[-1] if dates else "",
    }


def sample_trips(guides: list[dict], today: datetime.date) -> list[dict]:
    """「看看示例足迹」用：把前 5 份编辑精选当成最近 5 个星期各玩了一次。

    攻略里都是高德的真实地点，所以不算假数据；但页面上必须标明"示例"。
    """
    editors = sorted((g for g in guides if g.get("kind") == "editor"), key=lambda g: g["id"])[:5]
    trips = []
    for i, guide in enumerate(editors):
        day = today - datetime.timedelta(days=7 * (i + 1))
        itinerary = {**guide["itinerary"], "date": day.isoformat(), "weekday": "周" + WEEK[day.weekday()]}
        trip = make_trip(itinerary, user_id="sample", now=0)
        trip.update(id="sample-" + guide["id"], title=guide["title"])
        trips.append(trip)
    return trips
