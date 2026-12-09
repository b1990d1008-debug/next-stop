"""制作台只接收工具结果的安全摘要，不转发参数、原始错误或私人出发点。"""

import math
import re
from typing import Any


_KNOWN = {
    "get_current_time", "update_trip_request", "get_weather", "search_places",
    "find_events", "save_itinerary", "use_guide", "check_plan", "plan_route",
    "find_along_route", "remember_preferences", "forget_preferences",
}


def tool_result(response: dict) -> dict[str, Any] | None:
    """只有真实 functionResponse 才结束一步；不认识的结构明确留作未确认。"""
    name = response.get("name")
    if not isinstance(name, str) or name not in _KNOWN:
        return None
    call_id = response.get("id")
    if not isinstance(call_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", call_id):
        call_id = ""
    outcome, summary = _summary(name, response.get("response"))
    return {"type": "tool_result", "tool": name, "call_id": call_id,
            "outcome": outcome, "summary": summary}


def _summary(name: str, result: Any) -> tuple[str, str]:
    if not isinstance(result, dict):
        return "warning", "这一步已返回，结果还不能确认"
    if result.get("error") or result.get("ok") is False or result.get("success") is False:
        return "error", "这一步没成功，暂未取得可用结果"
    if name == "check_plan":
        if result.get("already_checked") is True:
            return ("warning" if result.get("problems") or result.get("warnings") else "success",
                    "沿用本轮体检结果，没有重复查询或保存")
        if result.get("checking") is True:
            return "warning", "清单仍在体检，请等待当前结果"
    # 只用已知容器计数，不把工具提供的原文（可能包含密钥、地址）拼进摘要。
    lists = {
        "search_places": ("places", "个候选地点"),
        "find_along_route": ("places", "个顺路候选"),
        "find_events": ("events", "项活动"),
        "get_weather": ("days", "天的天气资料"),
    }
    if name in lists:
        field, label = lists[name]
        values = result.get(field)
        if isinstance(values, list):
            if not values:
                return "empty", "这次没有查到可用结果"
            if not all(isinstance(value, dict) and value for value in values):
                return "warning", "这一步已返回，部分资料还不能确认"
            warning = bool(result.get("warnings") or result.get("notes"))
            return ("warning" if warning else "success",
                    f"已取得 {len(values)} {label}" + ("，有事项需要留意" if warning else ""))
    elif name in {"save_itinerary", "use_guide", "check_plan"}:
        if result.get("itinerary_id") or result.get("shown_on_web_page") is True:
            if result.get("warnings") or result.get("problems"):
                return "warning", "行程已保存，有事项需要留意"
            return "success", "行程已保存，时间与路线结果已返回"
    elif name == "plan_route":
        minutes = result.get("duration_min")
        if (isinstance(minutes, (int, float)) and not isinstance(minutes, bool)
                and math.isfinite(minutes) and minutes >= 0):
            return "success", "这段路线的交通结果已返回"
    elif name == "get_current_time":
        if isinstance(result.get("date"), str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", result["date"]):
            return "success", "当前日期已核对"
    elif name == "update_trip_request":
        if isinstance(result.get("trip_request"), dict):
            if result.get("missing_key_info"):
                return "warning", "需求已更新，还有信息需要补充"
            return "success", "需求已更新"
    elif name == "remember_preferences":
        if isinstance(result.get("remembered"), dict) and result["remembered"]:
            return "success", "偏好已保存"
    elif name == "forget_preferences" and result.get("forgotten") is True:
        return "success", "偏好已清除"
    return "warning", "这一步已返回，结果还不能确认"
