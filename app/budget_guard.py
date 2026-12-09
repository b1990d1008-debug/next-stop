"""确定性预算守卫（P0-1）：总价只由程序复算，不靠模型心算；超限时给出可执行的裁剪清单。

与 budget_review 的分工：budget_review 只解读账目、给模型调价目标，不改行程也不下结论；
本模块在行程交付前做最后一道硬校验——复算总价、与记录总计对账、判定是否在容差内，
超限时按价格从高到低列出可裁剪站（锁定/必留站不动）。本模块不查新店、不换站、不保存，
裁剪清单只是给模型和用户的确定性依据；真正换站后必须重新排程并再次复算。
缺价不算免费：只要有未定价的站或交通段，结论就是 uncertain，程序绝不声称预算达标。
"""

import math

TOLERANCE_RATIO = 0.05  # 容差：复算总价不超过预算上限的 105% 才算守住（预算 200 → 210）
_MISMATCH_TOLERANCE = 1.0  # 复算与记录总计允许的分项四舍五入差（元）
_TRAVEL_MODES = ("公共交通", "打车")
_LOCK_FLAGS = ("locked", "must_keep", "pinned", "keep")


def _amount(value):
    # 与 budget_review 同一口径：只有有限、非负的真实数字才是价格，其余一律视为缺价。
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return value if math.isfinite(value) and value >= 0 else None
    except OverflowError:
        return None


def _label(stop, index):
    return {"index": index, **{
        key: stop[key] for key in ("id", "name", "category")
        if isinstance(stop.get(key), str) and stop[key]
    }}


def _is_locked(stop):
    return any(stop.get(flag) for flag in _LOCK_FLAGS)


def recompute(itinerary: dict) -> dict:
    """按站价与交通费逐项复算总价，并与行程自带的记录总计对账。纯函数，不改输入。"""
    stops_total = 0.0
    travel_total = 0.0
    priced_stops, unpriced_stops, unpriced_travel = [], [], []
    stops = itinerary.get("stops")
    for index, stop in enumerate(stops if isinstance(stops, list) else [], 1):
        if not isinstance(stop, dict):
            continue
        price = _amount(stop.get("cost_per_person"))
        if stop.get("kind") == "place":
            if price is None:
                unpriced_stops.append(_label(stop, index))
            else:
                stops_total += price
                priced_stops.append({**_label(stop, index), "cost_per_person": price,
                                      "locked": _is_locked(stop)})
        travel = stop.get("travel")
        if isinstance(travel, dict) and travel.get("mode") in _TRAVEL_MODES:
            fee = _amount(travel.get("fee_yuan"))
            if fee is None:
                unpriced_travel.append({**_label(stop, index), "mode": travel["mode"]})
            else:
                travel_total += fee
    computed = round(round(stops_total, 1) + round(travel_total, 1), 1)
    costs = itinerary.get("costs")
    recorded = _amount(costs.get("total")) if isinstance(costs, dict) else None
    if recorded is None:
        recorded = _amount(itinerary.get("spend_per_person"))
    agree = None
    if recorded is not None:
        agree = abs(computed - round(recorded, 1)) <= _MISMATCH_TOLERANCE
    return {
        "computed_total": computed,
        "stops_total": round(stops_total, 1),
        "travel_total": round(travel_total, 1),
        "recorded_total": recorded,
        "totals_agree": agree,
        "priced_stops": priced_stops,
        "unpriced_stops": unpriced_stops,
        "unpriced_travel": unpriced_travel,
    }


def guard(itinerary: dict, limit, *, tolerance_ratio: float = TOLERANCE_RATIO) -> dict:
    """交付前硬校验：判定 within / within_tolerance / over / uncertain，并给出裁剪清单。"""
    limit_amount = _amount(limit)
    if limit_amount is None or limit_amount <= 0:
        return {"status": "uncertain", "reason": "no_valid_limit", "limit": limit,
                "verdict_zh": "没有有效的预算上限，无法做预算守卫校验。"}
    ceiling = round(limit_amount * (1 + tolerance_ratio), 1)
    sums = recompute(itinerary)
    total = sums["computed_total"]
    certifiable = (
        not sums["unpriced_stops"] and not sums["unpriced_travel"]
        and sums["totals_agree"] is not False
    )
    result = {
        "limit": limit_amount,
        "ceiling": ceiling,
        "tolerance_ratio": tolerance_ratio,
        **sums,
        "certifiable": certifiable,
        "over_by": round(max(0.0, total - limit_amount), 1),
        "over_ceiling_by": round(max(0.0, total - ceiling), 1),
    }
    if not certifiable:
        result["status"] = "uncertain"
        reasons = []
        if sums["unpriced_stops"]:
            reasons.append(f"{len(sums['unpriced_stops'])} 站没有价格")
        if sums["unpriced_travel"]:
            reasons.append(f"{len(sums['unpriced_travel'])} 段交通没有费用")
        if sums["totals_agree"] is False:
            reasons.append(f"复算总价 {total} 元与记录总计 {sums['recorded_total']} 元对不上")
        result["verdict_zh"] = (
            "预算无法确认：" + "、".join(reasons) +
            f"；已复算部分合计 {total} 元，只能作参考，不能声称在 {limit_amount} 元预算内。"
        )
        return result
    if total <= limit_amount:
        result["status"] = "within"
        result["verdict_zh"] = f"预算守卫通过：复算总价 {total} 元，未超过预算 {limit_amount} 元。"
        return result
    if total <= ceiling:
        result["status"] = "within_tolerance"
        result["verdict_zh"] = (
            f"预算守卫通过（容差内）：复算总价 {total} 元，超预算 {result['over_by']} 元，"
            f"仍在容差上限 {ceiling} 元以内。"
        )
        return result
    result["status"] = "over"
    need = result["over_ceiling_by"]
    removable = sorted(
        (s for s in sums["priced_stops"] if not s["locked"]),
        key=lambda s: (-s["cost_per_person"], s["index"]),
    )
    plan, saved = [], 0.0
    for stop in removable:
        if saved >= need:
            break
        saved = round(saved + stop["cost_per_person"], 1)
        plan.append({**stop, "cumulative_saving": saved})
    result["trim_plan"] = plan
    result["trim_feasible"] = saved >= need
    result["verdict_zh"] = (
        f"预算守卫未通过：复算总价 {total} 元，超预算 {result['over_by']} 元，"
        f"也超过容差上限 {ceiling} 元。"
        + (f"按价从高到低裁剪或替换 {len(plan)} 站可省约 {saved} 元（交通费随路线变化，换站后必须重算）。"
           if result["trim_feasible"] else
           f"即使裁掉全部可动站也只能省约 {saved} 元，仍差 {round(need - saved, 1)} 元，需要提高预算或减少必去站。")
    )
    return result
