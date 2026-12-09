"""用户清单只做体检，避免模型沿普通排程规则擅自改站。"""

import re

_DRAFT = re.compile(r"(?:清单编号|draft\s+ID)\s+([A-Za-z0-9_-]+)", re.IGNORECASE)
_ADOPT = re.compile(
    r"(?:采用省时顺序（清单编号 ([A-Za-z0-9_-]+)）|Use the time-saving order \(draft ID ([A-Za-z0-9_-]+)\))",
    re.IGNORECASE,
)


def user_text(context) -> str:
    parts = getattr(getattr(context, "user_content", None), "parts", None) or []
    return "".join(getattr(part, "text", None) or "" for part in parts).strip()


def plan_request(context) -> list[str]:
    return list(dict.fromkeys(_DRAFT.findall(user_text(context))))


def adopts_order(context, draft_id: str) -> bool:
    match = _ADOPT.fullmatch(user_text(context))
    return bool(match and (match[1] or match[2]) == draft_id)


def guard_plan_tool(tool, args, tool_context):
    drafts = plan_request(tool_context)
    if not drafts:
        return None
    if len(drafts) != 1:
        return {"error": "请一次体检一份清单，原行程未改变。"}
    if tool.name == "get_current_time":
        return None
    if tool.name != "check_plan":
        return {"error": "这是用户自己的清单，只能调用 check_plan 体检；不能自行换地点、删站、加站或修改全局需求。"}
    if not isinstance(args, dict) or not isinstance(args.get("draft_id"), str) or args["draft_id"].strip() != drafts[0]:
        return {"error": "请使用用户这次给出的清单编号，不要改查其它清单。"}
    if args.get("use_suggested_order") and not adopts_order(tool_context, drafts[0]):
        return {"error": "用户尚未采用省时顺序，请把 use_suggested_order 设为 False，保持清单原顺序。"}
    return None
