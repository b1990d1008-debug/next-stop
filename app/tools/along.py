"""顺路补位：在两站之间的路上找店（咖啡、小吃、书店……），不用绕路。

做法：沿着高德给的真实路线（步行那几段）画一条几十米宽的窄带，
用高德的"多边形搜索"在窄带里找店，再算每家店离路线多远。
"""

import logging
import math
from typing import Any

import httpx
from google.adk.tools import ToolContext

from .. import storage
from .amap import AmapError, _get, _place, icon_from_query

DAY = 24 * 3600
M_PER_DEG_LAT = 110540.0


def _to_xy(points: list[tuple[float, float]], lat0: float, lng0: float) -> list[tuple[float, float]]:
    k = 111320.0 * math.cos(math.radians(lat0))
    return [((lng - lng0) * k, (lat - lat0) * M_PER_DEG_LAT) for lng, lat in points]


def _to_lnglat(xy: list[tuple[float, float]], lat0: float, lng0: float) -> list[tuple[float, float]]:
    k = 111320.0 * math.cos(math.radians(lat0))
    return [(x / k + lng0, y / M_PER_DEG_LAT + lat0) for x, y in xy]


def _simplify(xy: list[tuple[float, float]], max_points: int = 16) -> list[tuple[float, float]]:
    """均匀抽点，首尾保留，去掉挨得太近的点。"""
    pts = [xy[0]]
    for p in xy[1:]:
        if math.dist(p, pts[-1]) > 20:
            pts.append(p)
    if len(pts) > max_points:
        step = (len(pts) - 1) / (max_points - 1)
        pts = [pts[round(i * step)] for i in range(max_points)]
    return pts


def _corridor(xy: list[tuple[float, float]], r: float) -> list[tuple[float, float]]:
    """沿折线两边各外扩 r 米，围成一个闭合多边形。"""
    left, right = [], []
    n = len(xy)
    for i in range(n):
        x0, y0 = xy[max(i - 1, 0)]
        x1, y1 = xy[min(i + 1, n - 1)]
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / length, dx / length
        x, y = xy[i]
        left.append((x + nx * r, y + ny * r))
        right.append((x - nx * r, y - ny * r))
    ring = left + right[::-1]
    return ring + [ring[0]]


def _dist_to_route(p: tuple[float, float], xy: list[tuple[float, float]]) -> float:
    best = float("inf")
    for (x1, y1), (x2, y2) in zip(xy, xy[1:]):
        dx, dy = x2 - x1, y2 - y1
        seg = dx * dx + dy * dy
        t = 0.0 if seg == 0 else max(0.0, min(1.0, ((p[0] - x1) * dx + (p[1] - y1) * dy) / seg))
        best = min(best, math.hypot(p[0] - (x1 + t * dx), p[1] - (y1 + t * dy)))
    return best


def _parse(points: str) -> list[tuple[float, float]]:
    out = []
    for item in (points or "").split(";"):
        if "," in item:
            lng, lat = item.split(",")[:2]
            out.append((float(lng), float(lat)))
    return out


async def find_along_route(
    tool_context: ToolContext,
    to_stop: int,
    keywords: str = "咖啡",
    radius_m: int = 120,
    limit: int = 4,
) -> dict:
    """顺路补位：在去第 to_stop 站的路上（上一站 → 第 to_stop 站）找路边的店，不用绕路。
    要先用 save_itinerary 排好行程才能用。找到的店会显示在网页地图和时间线上。

    Args:
        to_stop: 去第几站的那段路（从 1 开始；1 表示从出发点到第 1 站）。
        keywords: 找什么，例如"咖啡""小吃""甜品""书店""便利店"。
        radius_m: 离路线多少米以内算顺路，默认 120。
        limit: 最多返回几家，默认 4。

    Returns:
        路边的店：名字、类型、评分、人均、离路线多少米、链接；按评分和离路线远近排序。
    """
    try:
        itinerary = tool_context.state.get("itinerary")
        if not itinerary or not itinerary.get("stops"):
            return {"error": "还没有排好的行程，先调用 save_itinerary"}
        stops = itinerary["stops"]
        if not 1 <= int(to_stop) <= len(stops):
            return {"error": f"to_stop 要在 1 到 {len(stops)} 之间"}
        stop = stops[int(to_stop) - 1]
        path = (stop.get("travel") or {}).get("path") or []
        walk_parts = [p for p in path if p.get("mode") in ("walk", "ride")]
        parts = walk_parts or path
        routes = [pts for pts in (_parse(p.get("points", "")) for p in parts) if len(pts) >= 2]
        if not routes:
            return {"error": "这段路没有路线数据（可能太近了）"}

        radius = max(50, min(int(radius_m or 120), 400))
        # 最长的两段最值得找（省高德额度）
        routes.sort(key=lambda pts: -len(pts))
        lng0, lat0 = routes[0][0]
        found: dict[str, dict[str, Any]] = {}
        try:
            for pts in routes[:2]:
                xy = _simplify(_to_xy(pts, lat0, lng0))
                if len(xy) < 2:
                    continue
                ring = _to_lnglat(_corridor(xy, radius), lat0, lng0)
                polygon = "|".join(f"{lng:.6f},{lat:.6f}" for lng, lat in ring)
                data = await _get(
                    "/v5/place/polygon",
                    {"polygon": polygon, "keywords": keywords, "show_fields": "business,photos", "page_size": 15},
                    ttl=7 * DAY,
                )
                for poi in data.get("pois") or []:
                    loc = poi.get("location", "")
                    if not loc or poi.get("id") in found:
                        continue
                    lng, lat = map(float, loc.split(","))
                    detour = _dist_to_route(_to_xy([(lng, lat)], lat0, lng0)[0], xy)
                    if detour > radius * 1.5:
                        continue
                    place = _place(poi, itinerary.get("city", "上海"))
                    if place["icon"] in ("📍", "🛍"):
                        place["icon"] = icon_from_query(keywords) or place["icon"]
                    place["detour_m"] = round(detour)
                    found[poi["id"]] = place
        except (AmapError, httpx.HTTPError, ValueError) as e:
            return {"error": str(e) or type(e).__name__}

        ranked = sorted(found.values(), key=lambda p: (-(p.get("rating") or 0), p["detour_m"]))[: max(1, min(int(limit or 4), 8))]
        storage.save_places(ranked)

        # 记进行程，网页会把它们画在地图和时间线上
        along = dict(stop.get("along") or {})
        along[keywords] = [
            {k: p.get(k) for k in ("id", "name", "icon", "category", "rating", "cost_per_person", "location", "detour_m", "open_week", "links")}
            for p in ranked
        ]
        stop["along"] = along
        tool_context.state["itinerary"] = itinerary
        session_id, user_id = _ids(tool_context)
        storage.save_itinerary(itinerary, session_id, user_id)

        return {
            "leg": f"{'出发点' if to_stop == 1 else stops[int(to_stop) - 2]['name']} → {stop['name']}",
            "keywords": keywords,
            "count": len(ranked),
            "places": [
                {k: v for k, v in {
                    "id": p["id"], "name": p["name"], "rating": p.get("rating"),
                    "cost_per_person": p.get("cost_per_person"), "detour_m": p["detour_m"],
                }.items() if v is not None}
                for p in ranked
            ],
            "tip": "想把其中一家加进行程，就在 save_itinerary 的 stops 里插到这一站前面" if ranked else "这段路上没找到，换个关键词或把 radius_m 调大",
        }
    except Exception:
        logging.getLogger(__name__).exception("工具 %s 出错", "find_along_route")
        return {"error": "这一步内部出错了，请换个说法再试一次"}


def _ids(tool_context: ToolContext) -> tuple[str, str]:
    from .itinerary import _session_ids

    return _session_ids(tool_context)
