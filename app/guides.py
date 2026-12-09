"""把行程转换成可分享的攻略，不加载智能体或访问网络。"""

from copy import deepcopy
import time

from .branding import app_name
from .ids import new_id
from .textsafe import clean_text

TAGS = ["citywalk", "看展", "咖啡", "美食", "夜景", "拍照", "约会", "亲子", "科技", "小众"]


def _minutes(value: str) -> int:
    next_day = value.startswith("次日 ")
    hour, minute = value.removeprefix("次日 ").split(":")
    return int(hour) * 60 + int(minute) + (1440 if next_day else 0)


def make_guide(itinerary: dict, *, title: str, author_name: str, tagline: str, tags: list[str],
               visibility: str, show_start: bool, owner_user_id: str, kind: str = "user",
               guide_id: str | None = None) -> dict:
    """把一份行程变成一条 guides 记录（还没存库）。不合格 raise ValueError(中文原因)。"""
    snapshot = deepcopy(itinerary)
    stops = [s for s in snapshot.get("stops", []) if s.get("kind") in ("place", "event") and s.get("id")]
    if len(stops) < 2:
        raise ValueError("至少要有 2 站才能存成攻略")
    title = clean_text(title, max_len=24, min_len=2, field="标题")
    author_name = clean_text(author_name, max_len=12, min_len=1, field="称呼")
    tagline = clean_text(tagline, max_len=40, field="一句话推荐")
    tags = list(dict.fromkeys(t for t in tags if t in TAGS))[:3]
    if visibility not in ("public", "link"):
        raise ValueError("可见性只能是 public 或 link")
    snapshot["stops"] = stops
    if not show_start:
        first = stops[0]
        snapshot["start"] = {"name": f"{first['name']}附近", "location": first.get("location", ""), "time": first["start"]}
        first_leg = first.pop("travel", None) or {}
        # 第一段顺路店铺同样带坐标，不能泄露原出发区域。
        first.pop("along", None)
        snapshot["total_travel_min"] = snapshot.get("total_travel_min", 0) - (first_leg.get("duration_min") or 0)
        if "costs" in snapshot:
            costs = snapshot["costs"]
            category = {"公共交通": "transport", "打车": "taxi"}.get(first_leg.get("mode"))
            if category:
                costs[category] = round(costs.get(category, 0) - (first_leg.get("fee_yuan") or 0), 1)
            costs["total"] = round(sum(costs.get(key, 0) for key in ("transport", "taxi", "food", "other")), 1)
            # 扣掉第一段车费后，超预算提醒要跟着新的合计走；否则会同时显示“花费 195”和“超预算 5 元”。
            over = snapshot.pop("over_budget", None)
            limit = over.get("limit") if isinstance(over, dict) else None
            # 预算上限看不懂时不猜：旧提醒已经和新合计对不上，宁可不显示。
            if isinstance(limit, (int, float)) and not isinstance(limit, bool) and costs["total"] > limit:
                snapshot["over_budget"] = {"limit": limit, "spend": round(costs["total"]),
                                           "diff": round(costs["total"] - limit)}
    guide_id = guide_id or new_id("g")
    snapshot["id"] = guide_id
    snapshot.pop("from_guide", None)
    snapshot.pop("plan_check", None)
    for stop in stops:
        stop.pop("asked", None)
    start = snapshot["start"]
    recipe = {
        "start_point": {k: v for k, v in start.items() if k != "time"},
        "start_time": start["time"], "transport": snapshot.get("transport", "auto"),
        "stops": [{"ref": s["id"], "name": s["name"], "stay_min": s.get("stay_min", 0), "note": s.get("note", ""),
                   **({"note_source": s["note_source"]} if s.get("note_source") else {})} for s in stops],
    }
    cover = next((s["photo"] for s in stops if s.get("photo")), None)
    if cover and cover.startswith("http://"):
        cover = "https://" + cover[len("http://"):]
    now = time.time()
    return {
        "id": guide_id, "kind": kind, "visibility": visibility, "title": title,
        "author_name": author_name, "tagline": tagline, "city": snapshot["city"], "tags": tags,
        "cover": cover, "stop_count": len(stops),
        "duration_min": _minutes(snapshot["end_time"]) - _minutes(start["time"]),
        "spend_per_person": snapshot.get("spend_per_person", 0), "start_time": start["time"],
        "recipe": recipe, "itinerary": snapshot, "owner_user_id": owner_user_id,
        "uses": 0, "hidden": 0, "created": now, "updated": now,
    }


def guide_card(guide: dict) -> dict:
    """列表只返回明确允许公开的字段。"""
    fields = ("id", "kind", "title", "author_name", "tagline", "tags", "cover", "stop_count",
              "duration_min", "spend_per_person", "uses", "created")
    card = {**{key: deepcopy(guide[key]) for key in fields}, "stops_preview": [
        {"icon": s.get("icon", "📍"), "name": s["name"]} for s in guide["itinerary"]["stops"][:5]
    ]}
    if guide["kind"] == "editor":
        # 种子文件里写死了旧名字；显示时跟着产品名走，改名就不用重建种子
        card["author_name"] = f"{app_name()}编辑部"
    return card


def guide_public(guide: dict) -> dict:
    """详情不暴露所有者、配方和可见性管理字段。"""
    return {**guide_card(guide), "itinerary": deepcopy(guide["itinerary"]), "start_time": guide["start_time"]}


# ---------- 接力明信片 ----------
# 明信片上那一站只带这几项；出发点、路线、停留时间这些都不带。
POSTCARD_PLACE_KEYS = ("id", "name", "icon", "category", "rating", "cost_per_person",
                       "location", "address", "photo", "links")


def postcard_place(stop: dict) -> dict:
    """从行程的一站里挑出明信片要带的信息（快照，以后那一站改了也不影响这张明信片）。"""
    place = {key: deepcopy(stop[key]) for key in POSTCARD_PLACE_KEYS if stop.get(key) not in (None, "", [], {})}
    photo = place.get("photo")
    if isinstance(photo, str) and photo.startswith("http://"):
        place["photo"] = "https://" + photo[len("http://"):]
    return place


def _sender(card: dict) -> str:
    # 管家的开场明信片：改了产品名，寄件人跟着变，不用重建种子文件
    return app_name() if card.get("kind") == "seed" else card["from_name"]


def postcard_public(card: dict, chain: list[dict], guide: dict | None = None) -> dict:
    """对外的明信片。不含寄件人的用户编号、被谁领走这些内部字段。

    chain 是 storage.postcard_chain 的结果（从最早到当前）；guide 是附带的那份攻略（没有或已隐藏就传 None）。
    """
    place = card.get("place") or {}
    return {
        "code": card["code"], "kind": card["kind"], "from_name": _sender(card), "note": card["note"],
        "place": {key: deepcopy(place[key]) for key in POSTCARD_PLACE_KEYS if key in place},
        "depth": card["depth"],
        "chain": [{"from_name": _sender(c), "place_name": (c.get("place") or {}).get("name", "")} for c in chain],
        "guide": {"id": guide["id"], "title": guide["title"]} if guide and not guide.get("hidden") else None,
        "created": card["created"],
    }


def postcard_wall(card: dict) -> dict:
    """大屏上的一条：只有称呼、留言、第几站和地点的名字图标。"""
    place = card.get("place") or {}
    return {"from_name": _sender(card), "note": card["note"], "depth": card["depth"], "created": card["created"],
            "place": {"name": place.get("name", ""), "icon": place.get("icon", "📍")}}
