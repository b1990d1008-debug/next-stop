"""把已有费用变成预算调整依据；不查店、不改站、不把缺价当免费。"""

import math


def _amount(value):
    # 只使用程序已有的有效数字，字符串、布尔值和坏价格都不能成为省钱依据。
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return value if math.isfinite(value) and value >= 0 else None
    except OverflowError:
        return None  # 旧资料中的异常大整数也只能记作缺价，不能打断整个预算反馈。


def _stop_label(stop, index):
    # 原顺序编号可以区分同一地点的两次到访，不能仅按地点 id 去重。
    return {"index": index, **{
        key: stop[key] for key in ("id", "name", "category")
        if isinstance(stop.get(key), str) and stop[key]
    }}


def budget_review(itinerary: dict, limit: int) -> dict:
    """只解读这份行程的预算；替代价目标始终带“其余费用不变”的条件。"""
    costs = itinerary.get("costs")
    costs = costs if isinstance(costs, dict) else {}
    total = _amount(costs.get("total"))
    has_total = total is not None
    if not has_total:
        total = _amount(itinerary.get("spend_per_person"))
    over = total is not None and total > limit
    result = {
        "limit": limit,
        "recorded_total": total,
        "total_basis": "costs.total" if has_total else "spend_per_person",
        "over_by": round(max(0, total - limit), 1) if total is not None else None,
        "priced_stops": [],
        "unpriced_stops": [],
        "unpriced_travel": [],
    }
    known_food, known_other = 0, 0
    stops = itinerary.get("stops")
    for index, stop in enumerate(stops if isinstance(stops, list) else [], 1):
        if not isinstance(stop, dict):
            continue
        label = _stop_label(stop, index)
        price = _amount(stop.get("cost_per_person"))
        if price is not None:
            if stop.get("icon") in ("🍜", "☕", "🍸"):
                known_food += price
            elif stop.get("kind") == "place":
                known_other += price
        if price is None:
            result["unpriced_stops"].append(label)
        elif stop.get("kind") == "place":
            item = {**label, "cost_per_person": price}
            # 旧小计缺交通，不能据此给“全程能达标”的单站价位。
            # 总计还小于本站价时资料不一致，也不生成这种目标。
            if over and has_total and total >= price:
                remaining = round(total - price, 1)
                item["other_recorded_costs"] = remaining
                item["replacement_price_ceiling"] = round(limit - remaining, 1)
            result["priced_stops"].append(item)
        travel = stop.get("travel")
        if isinstance(travel, dict) and travel.get("mode") in ("公共交通", "打车"):
            if _amount(travel.get("fee_yuan")) is None:
                result["unpriced_travel"].append({**label, "mode": travel["mode"]})

    result["priced_stops"].sort(key=lambda stop: -stop["cost_per_person"])
    # 与现有账目一样先分项四舍五入，不能把正常小数舍入误判为矛盾。
    known_subtotal = round(round(known_food, 1) + round(known_other, 1), 1)
    inconsistent = has_total and known_subtotal > round(total, 1)
    if inconsistent:
        result["known_stop_costs_exceed_total"] = True
        for item in result["priced_stops"]:
            item.pop("other_recorded_costs", None)
            item.pop("replacement_price_ceiling", None)
    result["guidance"] = (
        "高德人均参考价不是最终账单；打车是整车估价，未按人数分摊。"
        "priced_stops 只按已有参考价排序，不代表获准替换。先核对用户指定保留的地点、活动和玩法；"
        "朋友卡必留站和用户清单不得自行替换。预算调整先比较本轮已查到的同类候选，"
        "没有更便宜且符合要求的真实候选就说明限制，不用重复保存同一方案。"
        "replacement_price_ceiling 仅是假定其他站及当前交通费用不变时的替代价目标；"
        "负数表示在这个假定下只换此站仍不够，0也不表示存在免费店。换站后必须重算路线和总计。"
        "缺价格资料和门票仍可能增加实际花费；已有0元参考字段也不能证明实际免费。"
        "比较只针对本次已查候选；没有小时费率或套餐资料，不能推断缩短停留就会省钱。"
        "遵守现有最多两次自行修正的上限；仍超预算就报实际合计和差额，请用户决定取舍。"
    )
    if not has_total:
        result["guidance"] += "当前只有旧地点小计，缺完整交通明细；须重算才能判断全程预算，不能补造费用。"
    elif inconsistent:
        result["guidance"] += "现有分站参考价合计高于记录总计，资料不一致，不能据此推导替代价目标或声称预算达标。"
    return result
