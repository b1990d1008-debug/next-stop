"""清单体检用：用户那一行写明了类别（如“咖啡”），高德找到的地点却被官方分类证实是另一大类。

只在“能证实”时才报告，证实不了一律放行，不替用户换店：
- 不比较名字像不像，不设相似度阈值；简称、分店名照常通过。
- 高德分类代码缺失、格式不对或不在官方表里：无法证实，不拦，也不声称已核实。
- 地点自己的名称 / 分类 / 标签里有那一类的正面证据（例如带咖啡区的书店）：不算跨类；明确否定或停办不能当作兼容证据。
- 一行里同时出现别的类别词（“咖啡博物馆”“公园路咖啡馆”）：几种大类都算对得上，不凭一个词定类。
"""

import re

from .place_categories import (
    _ACTIVITIES, _ACTIVITY_JOIN, _CATALOG, _CODE, _NEGATED_AFTER, _NEGATED_BEFORE, _evidence,
)

# 会触发核对的“明确类别”：这些词本身就是在说去哪一类地方。(给用户看的叫法, 识别词, 对得上的高德大类)
_CLAIMS = (
    ("咖啡", re.compile(r"咖啡|coffee|\bcaf[eé]\b", re.I), ("05",)),
    ("餐饮", re.compile(r"餐厅|餐馆|饭馆|火锅|烧烤|面馆|菜馆|茶餐厅|奶茶|甜品"), ("05",)),
    *((label, pattern, ("05", "08")) for _, label, pattern in _ACTIVITIES),
)
# 只放宽、不触发：这些词常是另一类地点或路名、分店名的一部分，出现时把对应大类也算作对得上。
_ALSO_OK = (
    (re.compile(r"博物馆|美术馆|艺术馆|展览馆|纪念馆|科技馆|天文馆|图书馆|大学|学院|学校"), ("14", "11")),
    (re.compile(r"公园|乐园|景区|古镇|寺|庙|塔"), ("11",)),
    (re.compile(r"广场"), ("11", "06")),
    (re.compile(r"书店|书城|商场|购物中心|百货|市集|超市|中心"), ("06", "14")),
    (re.compile(r"酒店|宾馆|民宿|客栈"), ("10",)),
    (re.compile(r"酒吧|KTV|影院|电影院|剧场|剧院|棋牌", re.I), ("08",)),
)


def _codes(place: dict) -> list[str] | None:
    """高德一个地点可能带多个分类（竖线分开）。每个都必须是官方表里的六位代码，否则视为无法证实。"""
    raw = place.get("typecode")
    if not isinstance(raw, str) or not raw.strip():
        return None
    codes = [part.strip() for part in raw.split("|")]
    if any(not _CODE.fullmatch(code) or code not in _CATALOG for code in codes):
        return None
    return codes


def _label(code: str) -> str:
    names = _CATALOG[code]
    return names[0] if names[0] == names[-1] else f"{names[0]}·{names[-1]}"


def _positive_claims(place: dict) -> set[str]:
    """明确停办优先于旧店名；否定只影响对应类别，不波及其它正面业态。"""
    evidence = {label: [] for label, _, _ in _CLAIMS}
    for text in _evidence(place):
        mentions = sorted((match.start(), match.end(), label)
                          for label, pattern, _ in _CLAIMS for match in pattern.finditer(text))
        groups = []
        for mention in mentions:
            # 沿用同类面板的并列与否定规则，避免“咖啡和桌游已取消”仍留下咖啡证据。
            if groups and _ACTIVITY_JOIN.fullmatch(text[groups[-1][-1][1]:mention[0]]):
                groups[-1].append(mention)
            else:
                groups.append([mention])
        for group in groups:
            start, end = group[0][0], group[-1][1]
            negated = bool(_NEGATED_BEFORE.search(text[max(0, start - 48):start])
                           or _NEGATED_AFTER.search(text[end:end + 48]))
            for _, _, label in group:
                evidence[label].append(negated)
    return {label for label, states in evidence.items() if states and not any(states)}


def category_conflict(asked_name: str, place: dict) -> dict | None:
    """证实跨类时返回 {"asked_kind", "found_label"}；对得上或证实不了都返回 None。"""
    if not isinstance(asked_name, str) or not isinstance(place, dict):
        return None
    claims = [(label, pattern, allowed) for label, pattern, allowed in _CLAIMS if pattern.search(asked_name)]
    if not claims:
        return None
    codes = _codes(place)
    if codes is None:
        return None
    allowed = {prefix for _, _, prefixes in claims for prefix in prefixes}
    allowed.update(prefix for pattern, prefixes in _ALSO_OK if pattern.search(asked_name) for prefix in prefixes)
    if any(code[:2] in allowed for code in codes):
        return None
    positive = _positive_claims(place)
    if any(label in positive for label, _, _ in claims):
        return None
    return {"asked_kind": "、".join(label for label, _, _ in claims), "found_label": " / ".join(_label(code) for code in codes)}
