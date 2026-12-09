"""高德地图工具：找地点、算路线。

用的是高德开放平台的 Web 服务接口（.env 里的 AMAP_WEB_KEY）。
每个结果都来自高德的真实数据，并附上导航、大众点评、小红书的链接。
"""

import logging
import asyncio
import datetime
import json
import math
import os
import re
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx

from .. import storage

BASE = "https://restapi.amap.com"
COORD_RE = re.compile(r"^\s*(\d{2,3}\.\d+)\s*,\s*(\d{1,2}\.\d+)\s*$")
DAY = 24 * 3600

# 大众点评网页搜索的城市编号（只放确定的几个，其它城市不给点评链接）
DIANPING_CITY = {"上海": 1, "北京": 2}

MODE_NAMES = {
    "walking": "步行",
    "transit": "公共交通",
    "driving": "打车",
    "bicycling": "骑行",
}
NAV_MODES = {"walking": "walk", "transit": "bus", "driving": "car", "bicycling": "ride"}


class AmapError(RuntimeError):
    pass


# 高德个人开发者每秒能调的次数很少（超了会报 CUQPS_HAS_EXCEEDED_THE_LIMIT），
# 所以所有请求排队：每秒最多 AMAP_QPS 个；万一还是超了，等一下自动重试
AMAP_QPS = max(1, int(os.getenv("AMAP_QPS", "3")))
QPS_CODES = {"10019", "10020", "10021", "10022", "10014"}
_recent: list[float] = []
_locks: dict[int, asyncio.Lock] = {}


@dataclass
class _RequestLock:
    lock: asyncio.Lock
    users: int = 0


# 只保留正在请求或等待的键，最后一个调用退出后删除，不随搜索量永久增长。
_request_locks: dict[tuple[asyncio.AbstractEventLoop, str], _RequestLock] = {}


@asynccontextmanager
async def _same_request(cache_key: str):
    identity = (asyncio.get_running_loop(), cache_key)
    entry = _request_locks.get(identity)
    if entry is None:
        entry = _RequestLock(asyncio.Lock())
        _request_locks[identity] = entry
    entry.users += 1
    try:
        # 取消等待者只结束它自己的等待；取消持锁者会正常释放锁，让下一位继续。
        async with entry.lock:
            yield
    finally:
        entry.users -= 1
        if entry.users == 0:
            _request_locks.pop(identity, None)


async def _wait_turn() -> None:
    loop = asyncio.get_running_loop()
    lock = _locks.setdefault(id(loop), asyncio.Lock())
    async with lock:
        while True:
            now = time.monotonic()
            _recent[:] = [t for t in _recent if now - t < 1.0]
            if len(_recent) < AMAP_QPS:
                _recent.append(now)
                return
            await asyncio.sleep(1.0 - (now - _recent[0]) + 0.02)


async def _get(path: str, params: dict[str, Any], ttl: float) -> dict:
    """调高德接口；结果按 ttl 秒缓存。缓存的键里不含密钥。"""
    key = os.getenv("AMAP_WEB_KEY", "").strip()
    if not key:
        raise AmapError("没有配置 AMAP_WEB_KEY（在项目的 .env 里填）")
    cache_key = "amap:" + path + "?" + json.dumps(params, sort_keys=True, ensure_ascii=False)
    hit = storage.cache_get(cache_key)
    if hit is not None:
        return hit
    async with _same_request(cache_key):
        # 同批查询可能都在冷缓存时进入；排到自己后先复用前一位的成功结果。
        hit = storage.cache_get(cache_key)
        if hit is not None:
            return hit
        for attempt in range(4):
            await _wait_turn()
            # 高德走国内直连，避免继承不可用的系统代理；不影响模型或其它服务的连接配置。
            async with httpx.AsyncClient(timeout=12, trust_env=False) as client:
                resp = await client.get(BASE + path, params={**params, "key": key})
            resp.raise_for_status()
            data = resp.json()
            if not isinstance(data, dict):
                raise AmapError("高德接口返回的数据格式不对")
            if str(data.get("status")) == "1":
                storage.cache_set(cache_key, data, ttl)
                return data
            if str(data.get("infocode")) in QPS_CODES and attempt < 3:
                await asyncio.sleep(0.4 * (attempt + 1))  # 太快了：歇一下再试
                continue
            raise AmapError(f"高德接口出错：{data.get('info')}（{data.get('infocode')}）")
        raise AmapError("高德接口太忙，请稍后再试")


def _city(city: str) -> str:
    return (city or "上海").strip().removesuffix("市") or "上海"


def _num(value: Any) -> float | None:
    try:
        return float(value) if value not in (None, "", []) else None
    except (TypeError, ValueError, OverflowError):
        return None


MAX_PER_PERSON = 10000  # 元。再贵的餐厅人均也到不了这个数


def _per_person(value: Any) -> float | None:
    """人均消费。高德有些地点的 cost 填的其实是房价（实测：上海蟠龙新天地是 78574），
    那不是人均，当作没有数据，免得页面上出现"人均 78574 元"。"""
    # 坏价格是缺资料，不是退款；布尔值也不能变成人均0元或1元。
    if isinstance(value, bool):
        return None
    cost = _num(value)
    return cost if cost is not None and math.isfinite(cost) and 0 <= cost < MAX_PER_PERSON else None


def _distance_m(a: str, b: str) -> float:
    """两个"经度,纬度"之间的直线距离（米）。"""
    lng1, lat1 = map(float, a.split(","))
    lng2, lat2 = map(float, b.split(","))
    rad = math.radians
    h = (
        math.sin(rad(lat2 - lat1) / 2) ** 2
        + math.cos(rad(lat1)) * math.cos(rad(lat2)) * math.sin(rad(lng2 - lng1) / 2) ** 2
    )
    return 2 * 6371000 * math.asin(math.sqrt(h))


async def _geocode(address: str, city: str = "") -> dict:
    """地址 → 坐标（用的是"基础 LBS"额度，比搜索额度多得多）。"""
    params = {"address": address}
    if city:
        params["city"] = city
    data = await _get("/v3/geocode/geo", params, ttl=30 * DAY)
    geos = data.get("geocodes") or []
    if not geos:
        raise AmapError(f"找不到「{address}」")
    g = geos[0]
    return {
        "name": address,
        "location": g["location"],
        "address": g.get("formatted_address", ""),
        "adcode": g.get("adcode", ""),
        "citycode": g.get("citycode", ""),
    }


def _text(value: Any) -> str:
    """高德没有数据的字段给的是空列表 []，不是空字符串：只认非空的文字。"""
    return value.strip() if isinstance(value, str) else ""


def _first_name(items: Any) -> str:
    first = items[0] if isinstance(items, list) and items else None
    return _text(first.get("name")) if isinstance(first, dict) else ""


async def _regeo(location: str) -> dict | None:
    """坐标 → "某某附近"和所在的城市（逆地理编码）。认不出地名时返回 None。"""
    data = await _get(
        "/v3/geocode/regeo", {"location": location, "extensions": "all", "radius": 300}, ttl=7 * DAY
    )
    regeo = data.get("regeocode") if isinstance(data.get("regeocode"), dict) else {}
    part = regeo.get("addressComponent") if isinstance(regeo.get("addressComponent"), dict) else {}
    address = _text(regeo.get("formatted_address"))
    # 从小到大找一个能叫出口的名字：所在的大院 / 商场，最近的地点，街道，最后才是整串地址
    name = _first_name(regeo.get("aois")) or _first_name(regeo.get("pois")) or _text(part.get("township")) or address
    if not name:
        return None
    # 直辖市的 city 是空列表，城市名在 province 里
    city = (_text(part.get("city")) or _text(part.get("province"))).removesuffix("市")
    place = {"name": name + "附近", "location": location, "citycode": _text(part.get("citycode")),
             "city": city, "address": address, "adcode": _text(part.get("adcode"))}
    return {k: v for k, v in place.items() if v}


async def resolve_place(place: str, city: str = "上海") -> dict:
    """把地点名或"经度,纬度"变成坐标。给的是坐标时，顺便查出它在哪个城市、附近叫什么。"""
    city = _city(city)
    if COORD_RE.match(place or ""):
        lng, lat = COORD_RE.match(place).groups()
        location = f"{lng},{lat}"
        try:
            found = await _regeo(location)
        except (AmapError, httpx.HTTPError, json.JSONDecodeError):
            found = None  # 查不出地名不要紧：退回老办法，名字就用这串坐标
        if found:
            return found
        city_info = await _geocode(city)
        return {"name": place.strip(), "location": location, "citycode": city_info["citycode"]}
    data = await _get(
        "/v5/place/text",
        {"keywords": place, "region": city, "city_limit": "true", "page_size": 1},
        ttl=30 * DAY,
    )
    pois = data.get("pois") or []
    if pois:
        p = pois[0]
        return {
            "name": p.get("name", place),
            "location": p["location"],
            "address": p.get("address", ""),
            "adcode": p.get("adcode", ""),
            "citycode": p.get("citycode", ""),
        }
    return await _geocode(place, city)


def _links(name: str, location: str, city: str) -> dict:
    links = {
        "高德地图": f"https://uri.amap.com/marker?position={location}&name={quote(name)}&src=travel-agent&callnative=0",
        # 带上城市与末尾斜杠：不同城市的同名店不会混在一起，且避免小红书 301 降级到明文 http://
        "小红书": f"https://www.xiaohongshu.com/search_result/?keyword={quote(f'{city} {name}')}",
    }
    cid = DIANPING_CITY.get(city)
    if cid:
        links["大众点评"] = f"https://www.dianping.com/search/keyword/{cid}/0_{quote(name)}"
    return links


def icon_for(type_full: str) -> str:
    """按高德的类型给一个图标（和指令里的图标一致）。优先按第一主分类判断，避免副标签抢走餐厅图标。"""
    t = type_full or ""
    primary = t.split("|", 1)[0].strip()
    if any(w in primary for w in ("咖啡", "茶艺", "甜品", "冷饮", "糕饼")):
        return "☕"
    if "KTV" in primary:
        return "🎤"  # 唱歌算玩不算吃喝：花费明细里它归在"其它"，不和饭钱酒钱混在一起
    if any(w in primary for w in ("酒吧", "夜总会", "迪厅")):
        return "🍸"
    if primary.startswith("餐饮服务"):
        return "🍜"
    if any(w in primary for w in ("美术馆", "博物馆", "展览", "科技馆", "图书馆", "文化宫", "艺术")) or primary.startswith("科教文化服务"):
        return "🖼"
    if primary.startswith("风景名胜") or "公园" in primary:
        return "🏞"
    if primary.startswith("购物服务"):
        return "🛍"
    if any(w in primary for w in ("剧场", "剧院", "音乐厅", "演出", "影剧院", "电影院")):
        return "🎤"
    if any(w in t for w in ("咖啡", "茶艺", "甜品", "冷饮", "糕饼")):
        return "☕"
    if "KTV" in t:
        return "🎤"
    if any(w in t for w in ("酒吧", "夜总会", "迪厅")):
        return "🍸"
    if "餐饮服务" in t:
        return "🍜"
    return "📍"


# 搜索词本身就说明了要找的是什么（高德有时把餐厅归到"购物"），图标不明确时按搜索词来
QUERY_ICONS = [
    ("☕", ("咖啡", "茶", "甜品", "奶茶", "下午茶", "cafe", "coffee")),
    ("🍸", ("酒吧", "bar", "清吧", "livehouse", "夜店")),
    ("🎤", ("ktv", "k歌", "唱歌")),
    ("🍜", ("菜", "餐", "饭", "面", "火锅", "烧烤", "小吃", "美食", "早午餐", "brunch", "料理", "烤鸭", "饺", "包子")),
    ("🖼", ("展", "美术馆", "博物馆", "画廊", "艺术", "书店")),
    ("🏞", ("公园", "景点", "夜景", "江边", "古镇")),
]


def icon_from_query(keywords: str) -> str | None:
    k = (keywords or "").lower()
    for icon, words in QUERY_ICONS:
        if any(w in k for w in words):
            return icon
    return None


def _today_label() -> str:
    now = datetime.datetime.now(ZoneInfo("Asia/Shanghai"))
    return f"{now.strftime('%m-%d')} 周{'一二三四五六日'[now.weekday()]}"


def _place(p: dict, city: str) -> dict:
    # 这个地点在哪个城市以高德给的为准（按坐标在别的城市找地方时，传进来的 city 可能还是默认的上海）
    city = _text(p.get("cityname")).removesuffix("市") or city
    biz = p.get("business") or {}
    types = (p.get("type") or "").split(";")
    photos = p.get("photos") or []
    open_today = biz.get("opentime_today")
    place = {
        "id": p.get("id"),
        "name": p.get("name"),
        # 类型取中间那一级，例如"咖啡厅""中餐厅""美术馆"
        "category": types[1] if len(types) > 1 else types[0],
        "typecode": _text(p.get("typecode")),  # 同类替换保留高德分类，不能靠店名或图标猜。
        "type_full": _text(p.get("type")),  # 保留具体活动分类，不能只用中级类别把桌游等混成休闲场所。
        "icon": icon_for(p.get("type") or ""),
        "address": p.get("address") or None,
        "district": p.get("adname") or None,
        "business_area": biz.get("business_area") or None,
        "location": p.get("location"),
        "city": city,
        # 算公交 / 地铁路线要用：有了它，哪怕调用时城市填错了，路线也按地点真正所在的城市算
        "citycode": _text(p.get("citycode")) or None,
        "distance_m": int(p["distance"]) if p.get("distance") else None,
        "rating": _num(biz.get("rating")),
        "cost_per_person": _per_person(biz.get("cost")),
        # 高德给的是"查询当天"的营业时间，标上是哪天，免得被当成出行那天的
        "open_today": f"{_today_label()}：{open_today}" if open_today else None,
        "open_week": biz.get("opentime_week") or None,
        "tel": biz.get("tel") or None,
        "tags": biz.get("tag") or None,
        "photo": photos[0].get("url") if photos else None,
        "links": _links(p.get("name", ""), p.get("location", ""), city),
    }
    return {k: v for k, v in place.items() if v not in (None, "", [])}


async def search_places(
    keywords: str,
    city: str = "上海",
    near: str = "",
    radius_m: int = 1500,
    limit: int = 5,
) -> dict:
    """找真实的地点（餐厅、咖啡、景点、展馆、商场、书店……），带评分、人均、营业时间、地址和链接。

    推荐任何具体地点之前都要先用它查，不要自己编店名。

    Args:
        keywords: 要找什么，例如"咖啡""本帮菜""美术馆""书店"，也可以是具体店名。
        city: 城市，例如"上海"。
        near: 在哪附近找：地点名（如"静安寺""国家会展中心"）或经纬度"121.45,31.22"。留空就在整个城市里找。
        radius_m: 在 near 附近多少米以内找，默认 1500。
        limit: 最多返回几个，默认 5，最多 10。

    Returns:
        places 列表。每个地点有：名字、类型、地址、坐标、距离（米）、评分（5 分制）、
        人均（元）、营业时间（open_today 是查询当天的，open_week 是一周的）、标签、照片、
        链接（高德地图 / 大众点评 / 小红书）。没有的字段就不出现。
    """
    try:
        city = _city(city)
        limit = max(1, min(int(limit or 5), 10))
        try:
            center = None
            if near:
                center = await resolve_place(near, city)
                data = await _get(
                    "/v5/place/around",
                    {
                        "location": center["location"],
                        "keywords": keywords,
                        "radius": max(100, min(int(radius_m or 1500), 30000)),
                        "sortrule": "weight",
                        "show_fields": "business,photos",
                        "page_size": limit,
                    },
                    ttl=7 * DAY,
                )
            else:
                data = await _get(
                    "/v5/place/text",
                    {
                        "keywords": keywords,
                        "region": city,
                        "city_limit": "true",
                        "show_fields": "business,photos",
                        "page_size": limit,
                    },
                    ttl=7 * DAY,
                )
        except (AmapError, httpx.HTTPError) as e:
            return {"error": str(e) or type(e).__name__}
        pois = data.get("pois") or []
        # 这批地点到底在哪个城市：按坐标找的，用坐标所在的城市；否则看高德返回的第一条；都没有才用传进来的
        city = (center or {}).get("city") or (_text(pois[0].get("cityname")).removesuffix("市") if pois else "") or city
        places = [_place(p, city) for p in pois][:limit]
        query_icon = icon_from_query(keywords)
        if query_icon:
            for p in places:
                if p["icon"] in ("📍", "🛍") and query_icon != "🛍":
                    p["icon"] = query_icon
        storage.save_places(places)  # 保留地点本身的城市，城市交界处的店不能被搜索中心覆盖
        result = {"keywords": keywords, "city": city, "count": len(places), "places": places, "source": "高德地图"}
        if center:
            result["near"] = center["name"]
        if not places:
            result["tip"] = "没找到，换个关键词或扩大范围再试"
        return result
    except Exception:
        logging.getLogger(__name__).exception("工具 %s 出错", "search_places")
        return {"error": "这一步内部出错了，请换个说法再试一次"}


def _short_line(name: str) -> str:
    """"地铁2号线(浦东1号2号航站楼--蟠祥路)" → "地铁2号线"。"""
    return re.sub(r"\(.*\)$", "", name or "").strip()


def _transit_summary(transit: dict) -> list[str]:
    steps = []
    for seg in transit.get("segments") or []:
        walk = seg.get("walking") or {}
        if walk.get("distance") and int(walk["distance"]) > 0:
            steps.append(f"步行 {walk['distance']} 米")
        lines = (seg.get("bus") or {}).get("buslines") or []
        if lines:
            line = lines[0]
            text = _short_line(line.get("name", ""))
            dep = (line.get("departure_stop") or {}).get("name")
            arr = (line.get("arrival_stop") or {}).get("name")
            if dep and arr:
                text += f"（{dep} → {arr}"
                via_num = _route_number(line.get("via_num"))
                if via_num is not None and via_num.is_integer():
                    via_text = "中途不停站" if via_num == 0 else f"中途停靠 {int(via_num)} 站"
                    text += f"，{via_text}"
                text += "）"
            steps.append(text)
        railway = seg.get("railway") or {}
        if railway.get("name"):
            steps.append(railway["name"])
    return steps


def _route_dict(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _route_items(value: Any) -> list[dict]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _route_number(value: Any) -> float | None:
    number = _num(value)
    return number if not isinstance(value, bool) and number is not None and math.isfinite(number) and number >= 0 else None


def _route_minutes(route: dict) -> int:
    # 缺失或坏时长不能靠默认值变成“1 分钟”；真实不足一分钟的路段仍按一分钟显示。
    seconds = _route_number(_route_dict(route.get("cost")).get("duration"))
    if seconds is None or seconds <= 0:
        raise AmapError("高德未提供有效的路线用时，暂时无法计算这段交通")
    return max(1, round(seconds / 60))


def _detail_metrics(value: dict) -> dict:
    result = {}
    distance = _route_number(value.get("step_distance", value.get("distance")))
    duration = _route_number(_route_dict(value.get("cost")).get("duration", value.get("duration")))
    if distance is not None:
        result["distance_m"] = distance
    if duration is not None:
        result["duration_min"] = round(duration / 60, 1)
    return result


def _road_details(path: dict, kind: str) -> list[dict]:
    """只采用这次算路已有的指示；没有指示时不根据坐标猜走法。"""
    label = {"walk": "步行", "ride": "骑行", "drive": "打车"}[kind]
    details = []
    for step in _route_items(path.get("steps")):
        instruction = _text(step.get("instruction"))
        road = _text(step.get("road_name")) or _text(step.get("road"))
        navi = _route_dict(step.get("navi"))
        actions = [_text(navi.get(key)) or _text(step.get(key)) for key in ("action", "assistant_action")]
        actions = list(dict.fromkeys(action for action in actions if action))
        metrics = _detail_metrics(step)
        if instruction:
            text = f"{label}：{instruction}"
        elif actions:
            text = f"{label}：" + (f"道路 {road}；" if road else "") + "导航动作 " + "，".join(actions) + "；完整指引高德未提供"
        elif road:
            text = f"{label}道路：{road}；具体走法高德未提供"
        else:
            text = f"{label}具体走法高德未提供"
        details.append({"kind": kind, "text": text, **metrics})
    if not details:
        metrics = _detail_metrics(path)
        facts = []
        if "distance_m" in metrics:
            facts.append(f"{metrics['distance_m']:g} 米")
        if "duration_min" in metrics:
            facts.append(f"约 {metrics['duration_min']:g} 分钟")
        text = label + (" " + "，".join(facts) if facts else "") + "；具体走法高德未提供，请打开导航核实"
        details.append({"kind": kind, "text": text, **metrics})
    return details


def _transit_vehicles(segment: dict) -> list[tuple[str, dict]]:
    vehicles = []
    lines = _route_items(_route_dict(segment.get("bus")).get("buslines"))
    if lines and lines[0]:
        line = lines[0]  # 与既有 steps/path 选择同一备选线路，不能把备选线路误当换乘。
        category = _text(line.get("type")) + " " + _text(line.get("name"))
        kind = "subway" if "地铁" in category or "轨道交通" in category else "bus"
        vehicles.append((kind, line))
    railway = _route_dict(segment.get("railway"))
    if railway:
        vehicles.append(("railway", railway))
    taxi = _route_dict(segment.get("taxi"))
    if taxi:
        vehicles.append(("drive", taxi))
    return vehicles


def _transit_details(transit: dict) -> list[dict]:
    """按高德 segments 顺序保留步行、站口、乘车与换乘；不补搜或臆测出口。"""
    segments = _route_items(transit.get("segments"))
    rides = [(index, kind, line) for index, segment in enumerate(segments)
             for kind, line in _transit_vehicles(segment)]
    details, ride_index = [], 0
    for index, segment in enumerate(segments):
        walking = _route_dict(segment.get("walking"))
        if walking and (walking.get("steps") or any(value > 0 for value in _detail_metrics(walking).values())):
            details.extend(_road_details(walking, "walk"))
        for kind, line in _transit_vehicles(segment):
            previous = rides[ride_index - 1] if ride_index else None
            following = rides[ride_index + 1] if ride_index + 1 < len(rides) else None
            line_name = _text(line.get("name")) or _text(line.get("trip"))
            if previous and (previous[1] != kind or _text(previous[2].get("name")) != line_name):
                labels = {"subway": "地铁", "bus": "公交", "railway": "火车", "drive": "打车"}
                previous_name = _text(previous[2].get("name")) or _text(previous[2].get("trip")) or labels[previous[1]]
                details.append({"kind": "transfer", "text": f"换乘：{previous_name} → {line_name or labels[kind]}"})
            if kind == "subway":
                entrance = _text(_route_dict(segment.get("entrance")).get("name"))
                previous_exit = _text(_route_dict(segments[previous[0]].get("exit")).get("name")) if previous else ""
                if entrance:
                    details.append({"kind": "entrance", "text": f"地铁入口：{entrance}"})
                elif not previous or previous[1] != "subway" or previous_exit:
                    details.append({"kind": "entrance", "text": "地铁入口高德未提供，请打开导航核实"})
            if kind == "drive":
                start, end = _text(line.get("startname")), _text(line.get("endname"))
                metrics = _detail_metrics({**line, "duration": line.get("drivetime")})
                text = f"打车：{start or '上车点高德未提供'} → {end or '下车点高德未提供'}"
                details.append({"kind": "drive", "text": text, **metrics})
            else:
                departure = _text(_route_dict(line.get("departure_stop")).get("name"))
                arrival = _text(_route_dict(line.get("arrival_stop")).get("name"))
                label = {"subway": "地铁", "bus": "公交", "railway": "火车"}[kind]
                text = f"乘坐{line_name or label + '（线路名称高德未提供）'}："
                text += (f"{departure}上车" if departure else "上车站高德未提供") + " → "
                text += f"{arrival}下车" if arrival else "下车站高德未提供"
                detail = {"kind": kind, "text": text, **_detail_metrics(line)}
                trip = _text(line.get("trip")) if kind == "railway" else ""
                if trip:
                    detail["trip"] = trip
                    if trip not in line_name:
                        detail["text"] += f"（车次 {trip}）"
                for field, value in (("line", line_name), ("departure_stop", departure), ("arrival_stop", arrival)):
                    if value:
                        detail[field] = value
                via_num = _route_number(line.get("via_num"))
                if via_num is not None and via_num.is_integer():
                    detail["via_num"] = int(via_num)
                    via_text = "中途不停站" if via_num == 0 else f"中途停靠 {int(via_num)} 站"
                    detail["text"] += f"（{via_text}）"
                via_stops = [_text(stop.get("name")) for stop in _route_items(line.get("via_stops") or line.get("via_stop"))]
                if any(via_stops):
                    detail["via_stops"] = [name for name in via_stops if name]
                details.append(detail)
            if kind == "subway":
                exit_name = _text(_route_dict(segment.get("exit")).get("name"))
                following_entrance = _text(_route_dict(segments[following[0]].get("entrance")).get("name")) if following else ""
                if exit_name:
                    details.append({"kind": "exit", "text": f"地铁出口：{exit_name}"})
                elif not following or following[1] != "subway" or following_entrance:
                    details.append({"kind": "exit", "text": "地铁出口高德未提供，请打开导航核实"})
            ride_index += 1
    return details or [{"kind": "notice", "text": "交通步骤高德未提供，请打开导航核实"}]


def _nav_link(a: dict, b: dict, mode: str) -> str:
    return ("https://uri.amap.com/navigation?"
            f"from={a['location']},{quote(a['name'])}&to={b['location']},{quote(b['name'])}"
            f"&mode={NAV_MODES[mode]}&src=travel-agent&coordinate=gaode&callnative=0")


async def plan_route(
    origin: str,
    destination: str,
    mode: str = "auto",
    city: str = "上海",
) -> dict:
    """算两地之间怎么走、路上要多久。安排行程时，每两站之间都用它查一次。

    Args:
        origin: 出发地：地点名或经纬度"121.45,31.22"。
        destination: 目的地：地点名或经纬度。
        mode: auto（默认：1.2 公里内步行，更远坐公共交通）/ walking 步行 / transit 公共交通 /
            driving 打车 / bicycling 骑行。
        city: 城市，例如"上海"。

    Returns:
        出发地、目的地、方式、距离（米）、用时（分钟）、怎么走（地铁几号线、步行多少米）、
        费用（公交票价或打车价，元）和高德导航链接。
    """
    try:
        city = _city(city)
        try:
            a = await resolve_place(origin, city)
            b = await resolve_place(destination, city)
            result = await route_between(a, b, mode, city)
            result.pop("path", None)  # 路线坐标只给网页画图用，不塞给模型
            return result
        except (AmapError, httpx.HTTPError, KeyError, ValueError) as e:
            return {"error": str(e) or type(e).__name__}
    except Exception:
        logging.getLogger(__name__).exception("工具 %s 出错", "plan_route")
        return {"error": "这一步内部出错了，请换个说法再试一次"}


def _thin(points: list[str], keep: int = 120) -> list[str]:
    """路线点太多时隔几个取一个（首尾保留），给网页画线够用了。"""
    if len(points) <= keep:
        return points
    step = len(points) / keep
    return [points[int(i * step)] for i in range(keep)] + [points[-1]]


def _join_polylines(chunks: list[str]) -> str:
    pts: list[str] = []
    for c in chunks:
        for p in (c or "").split(";"):
            if p and (not pts or pts[-1] != p):
                pts.append(p)
    return ";".join(_thin(pts))


def _poly(x: Any) -> str:
    """高德的 polyline 有时是字符串，有时是 {"polyline": "..."}。"""
    return x.get("polyline", "") if isinstance(x, dict) else (x or "")


def _transit_path(transit: dict) -> list[dict]:
    path = []
    for seg in transit.get("segments") or []:
        walk = seg.get("walking") or {}
        if walk.get("steps"):
            pts = _join_polylines([_poly(s.get("polyline")) for s in walk["steps"]])
            if pts:
                path.append({"mode": "walk", "points": pts})
        lines = (seg.get("bus") or {}).get("buslines") or []
        if lines:
            line = lines[0]
            name = _short_line(line.get("name", ""))
            kind = "subway" if ("地铁" in (line.get("type") or "") or "号线" in name) else "bus"
            pts = _join_polylines([_poly(line.get("polyline"))])
            if pts:
                path.append({"mode": kind, "name": name, "points": pts})
    return path


async def route_between(a: dict, b: dict, mode: str = "auto", city: str = "上海") -> dict:
    """a、b 是带 name 和 location（"经度,纬度"）的地点；返回和 plan_route 一样的结果，
    另外带 path（画地图用的路线坐标，按步行 / 地铁 / 公交 / 驾车分段）。"""
    city = _city(city)
    mode = (mode or "auto").strip().lower()
    straight = _distance_m(a["location"], b["location"])
    if straight < 80:
        return {
            "from": a["name"], "to": b["name"], "mode": "步行", "distance_m": round(straight),
            "duration_min": 1, "source": "坐标估算", "estimated": True,
            "path": [{"mode": "walk", "points": f"{a['location']};{b['location']}"}],
            "details": [{"kind": "notice", "text": "两点距离很近，当前仅按坐标估算；具体步行走法高德未提供，请打开导航核实"}],
            "nav_link": _nav_link(a, b, "walking"),
        }
    if mode not in MODE_NAMES:
        mode = "walking" if straight < 1200 else "transit"
    if mode == "driving" and straight < 1000:
        # 一公里以内打车反而绕路又堵：M6 验收时，外滩边上两站之间被排成"打车 48 分钟、8.5 公里"
        mode = "walking"
    base = {"origin": a["location"], "destination": b["location"], "show_fields": "cost,polyline,navi"}
    result: dict[str, Any] = {"from": a["name"], "to": b["name"]}

    if mode == "transit":
        citycode = a.get("citycode") or (await _geocode(city))["citycode"]
        data = await _get(
            "/v5/direction/transit/integrated",
            {**base, "city1": citycode, "city2": b.get("citycode") or citycode},
            ttl=DAY,
        )
        transits = (data.get("route") or {}).get("transits") or []
        if not transits:
            mode = "walking"  # 太近了坐不了车，就走过去
        else:
            t = transits[0]
            if not isinstance(t, dict):
                raise AmapError("高德返回的公共交通路线资料不完整")
            cost = _route_dict(t.get("cost"))
            result.update(
                duration_min=_route_minutes(t),
                steps=_transit_summary(t),
                path=_transit_path(t),
                details=_transit_details(t),
            )
            distance = _route_number(t.get("distance"))
            if distance is not None:
                result["distance_m"] = round(distance)
            if _num(cost.get("transit_fee")):
                result["fee_yuan"] = _num(cost.get("transit_fee"))

    if mode in ("walking", "bicycling", "driving"):
        data = await _get(f"/v5/direction/{mode}", base, ttl=DAY)
        route = _route_dict(data.get("route"))
        paths = route.get("paths")
        if not isinstance(paths, list) or not paths or not isinstance(paths[0], dict):
            raise AmapError("高德没有返回可用路线，暂时无法计算这段交通")
        path = paths[0]
        minutes = _route_minutes(path)
        pts = _join_polylines([_poly(s.get("polyline")) for s in path.get("steps") or []])
        result.update(
            duration_min=minutes,
            path=[{"mode": {"walking": "walk", "bicycling": "ride", "driving": "drive"}[mode], "points": pts}] if pts else [],
            details=_road_details(path, {"walking": "walk", "bicycling": "ride", "driving": "drive"}[mode]),
        )
        distance = _route_number(path.get("distance"))
        if distance is not None:
            result["distance_m"] = round(distance)
        if mode == "driving" and _num(route.get("taxi_cost")):
            result["fee_yuan"] = _num(route.get("taxi_cost"))

    result["mode"] = MODE_NAMES[mode]
    result["nav_link"] = _nav_link(a, b, mode)
    result["source"] = "高德地图"
    return result
