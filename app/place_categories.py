"""高德分类与有明确资料依据的活动细分；不通过图标推断玩法。"""

import json
import re
from pathlib import Path

_CATALOG = json.loads((Path(__file__).resolve().parents[1] / "seed" / "amap_categories.json").read_text())["categories"]
_CODE = re.compile(r"[0-9]{6}")
_NEGATED_BEFORE = re.compile(
    r"(?:无|没有|未提供|不提供|不含|不玩|非|"
    r"不再(?:提供|开放|经营|开展)?|(?:暂停|停止)(?:提供|开放|经营|开展)?|取消(?:了)?|"
    r"\bno(?:\s+longer(?:\s+(?:offer(?:s|ing)?|provid(?:es?|ing)))?)?|\bwithout)\s*[:：]?\s*$", re.I,
)
_NEGATED_AFTER = re.compile(
    r"^\s*(?:活动|服务|项目|体验)?\s*[(（:：]?\s*(?:(?:已(?:经)?|现已|暂时|目前)\s*)?"
    r"(?:取消|暂停|停办|关闭|停止(?:提供|开放|经营)?|不再(?:提供|开放|经营)|不提供|未开放|"
    r"(?:\b(?:is|are)\s+)?(?:unavailable|not\s+available|no\s+longer\s+available|cancelled|canceled|closed)\b)", re.I,
)
_ACTIVITY_JOIN = re.compile(r"(?:活动|服务|项目|体验)?\s*(?:(?:、|,|，|/|和|与|及|以及|&|\band\b)\s*)?", re.I)
_ACTIVITIES = (
    ("board_games", "桌游", re.compile(r"桌游|桌面游戏|\bboard[\s-]*games?\b", re.I)),
    ("escape_room", "密室", re.compile(r"密室(?:逃脱)?|\bescape[\s-]*rooms?\b", re.I)),
    ("scripted_mystery", "剧本杀", re.compile(r"剧本杀", re.I)),
)


def typecode(place):
    value = place.get("typecode")
    return value if isinstance(value, str) and _CODE.fullmatch(value) else None


def _evidence(place):
    parts = [place.get(key) for key in ("type", "type_full", "category", "name", "tags")]
    business = place.get("business")
    if isinstance(business, dict):
        parts.append(business.get("tag"))
    # 不拼接独立字段，以免店名末尾的词意外否定下一字段的活动。
    return [text for value in parts for text in (value if isinstance(value, list) else [value])
            if isinstance(text, str)]


def _activities(place):
    evidence = {item[0]: [] for item in _ACTIVITIES}
    for text in _evidence(place):
        mentions = sorted((match.start(), match.end(), item[0])
                          for item in _ACTIVITIES for match in item[2].finditer(text))
        groups = []
        for mention in mentions:
            # “桌游和密室已取消”共用一个说明；有谓语隔开的两句仍分别判断。
            if groups and _ACTIVITY_JOIN.fullmatch(text[groups[-1][-1][1]:mention[0]]):
                groups[-1].append(mention)
            else:
                groups.append([mention])
        for group in groups:
            start, end = group[0][0], group[-1][1]
            negated = bool(_NEGATED_BEFORE.search(text[max(0, start - 48):start])
                           or _NEGATED_AFTER.search(text[end:end + 48]))
            for _, _, activity in group:
                evidence[activity].append(negated)
    # 明确停办说明优先于可能过时的店名；只排除对应活动，不波及其他玩法。
    return tuple(item for item in _ACTIVITIES if evidence[item[0]] and not any(evidence[item[0]]))


def _label(place, code):
    if code in _CATALOG:
        return _CATALOG[code][-1]
    full = place.get("type") or place.get("type_full")
    if not isinstance(full, str):
        return None
    parts = [p.strip() for p in full.split(";") if p.strip()]
    return parts[-1] if parts and len(parts[-1]) <= 40 else None


def describe(place, *, detail_verified=False):
    """已知代码取官方层级；未来代码只接受本轮核实过的高德详情。"""
    code = typecode(place)
    if not code or (code not in _CATALOG and not detail_verified):
        return None
    label = _label(place, code)
    if not label:
        return None
    activities = _activities(place) if code.startswith(("05", "08")) else ()
    if activities:
        names = [item[1] for item in activities]
        return {"id": "activity_" + "_".join(item[0] for item in activities), "label": " / ".join(names),
                "kind": "other", "keyword": " ".join(names), "price_filter": False,
                "source": "高德分类＋明确活动标签", "_types": "050000|080000", "_prefix": None,
                "_activities": tuple(item[0] for item in activities)}
    if code.startswith("05"):
        identity, label, kind, prefix, search = "dining", "餐饮", "dining", "05", "050000"
    elif code.startswith("11"):
        identity, label, kind, prefix, search = "sightseeing", "景点", "sightseeing", "11", "110000"
    else:
        # 仅有整个大类，不能据此声称同一种活动。详情补查仍是大类时由调用方解释。
        if code.endswith("0000"):
            return None
        prefix = code[:4] if code.endswith("00") else code
        identity, kind, search = "amap_" + code, "other", code
    return {"id": identity, "label": label, "kind": kind, "keyword": "", "price_filter": kind == "dining",
            "source": "高德分类", "_types": search, "_prefix": prefix, "_activities": ()}


def matches(place, category):
    code = typecode(place)
    if not code:
        return False
    activities = category.get("_activities") or ()
    if activities:
        found = {item[0] for item in _activities(place)}
        return code.startswith(("05", "08")) and set(activities) <= found
    return code.startswith(category["_prefix"])


def public(category):
    return {key: category[key] for key in ("id", "label", "kind", "keyword", "price_filter", "source")}
