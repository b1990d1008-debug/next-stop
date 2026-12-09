"""单站对话只提出修改方案；真正保存由网页确认后的事务完成。"""

from . import storage
from .textsafe import clean_text
from .stop_notes import explicit_user_note
from .tool_guard import user_text
from google.adk.tools import ToolContext

SCOPE_KEY = "temp:stop_edit"
PROPOSED_KEY = "temp:stop_edit_proposed"
ALLOWED_TOOLS = {"get_current_time", "get_weather", "search_places", "find_events", "plan_route", "propose_stop_edit"}


def scope(state):
    value = state.get(SCOPE_KEY)
    return value if isinstance(value, dict) and isinstance(value.get("base"), dict) else None


def guard_tool(tool, args, tool_context):
    """不能借整天保存、攻略或其它写入工具绕过单站限制。"""
    if scope(tool_context.state) and tool.name not in ALLOWED_TOOLS:
        return {"error": "当前只编辑选中的这一站。请使用 propose_stop_edit 提出修改；其它站和全局需求不能修改。需要改整天时请让用户退出单站编辑。"}
    return None


def instruction(state):
    edit = scope(state)
    if not edit:
        return ""
    target = edit["base"]["stops"][edit["index"]]
    return (
        f"\n当前是受限单站编辑：第{edit['index'] + 1}站「{target['name']}」，地点编号 {target.get('id', '')}，"
        f"原停留 {target.get('stay_min', '')} 分钟。只讨论这站的位置、停留时长或备注。"
        "其它站、日期、出发点、交通方式保持不变。可以查询真实地点或活动，再调用 propose_stop_edit。"
        "只用查询返回的真实编号；用户没要求改的字段不填。不调用整天保存、攻略、顺路写入或全局需求/偏好工具。"
        "提案不等于保存，用户在网页预览确认后才改变行程；不能说已经替换。跨多站要求应说明先退出单站编辑。"
    )


def propose_stop_edit(tool_context: ToolContext, ref: str = "", stay_min: int = 0, note: str | None = None) -> dict:
    """提出当前选中站的修改，等待用户预览确认，不保存整天行程。

    Args:
        ref: search_places/find_events 返回的真实地点或活动编号；不换地点就留空。
        stay_min: 这一站停留分钟数；0 表示保持原时长。
        note: 只修改这一站的备注；没要求改备注就不填。
    """
    edit = scope(tool_context.state)
    if not edit:
        return {"error": "请先在网页点“编辑这一站”，再提出单站修改。"}
    if tool_context.state.get(PROPOSED_KEY):
        return {"error": "本轮已有一份单站方案，请等待用户确认或继续提出新要求。"}
    target = edit["base"]["stops"][edit["index"]]
    if not isinstance(ref, str):
        return {"error": "地点编号格式不正确，请使用真实查询结果的编号。"}
    ref = ref.strip()
    if ref and ref != target.get("id") and not storage.get_place(ref) and not storage.get_event(ref):
        return {"error": "没有这个地点或活动的真实资料，请先查询后再选择，不能猜编号。"}
    if isinstance(stay_min, bool) or not isinstance(stay_min, int) or (stay_min != 0 and not 10 <= stay_min <= 1440):
        return {"error": "停留时间请用 10–1440 分钟的整数；不修改就填 0。"}
    try:
        cleaned = clean_text(note, max_len=300, field="本站备注") if note is not None else None
    except ValueError as error:
        return {"error": str(error)}
    if cleaned is not None and not explicit_user_note(cleaned, user_text(tool_context), index=edit["index"]):
        cleaned = None
        if (not ref or ref == target.get("id")) and (not stay_min or stay_min == target.get("stay_min")):
            return {"error": "没有找到你明确要写入的备注原文。请说“本站备注改为：……”；原行程未改变。"}
    choice = {"ref": ref, "stay_min": stay_min, "note": cleaned}
    tool_context.state[PROPOSED_KEY] = True
    return {"stop_edit_choice": choice, "requires_confirmation": True,
            "closing": "正在核对这一站的修改，原行程还没有改变；请查看修改预览后再确认。"}


def after_tool(tool, args, tool_context, tool_response):
    if not scope(tool_context.state):
        return None
    if tool.name == "propose_stop_edit" and isinstance(tool_response, dict) and tool_response.get("stop_edit_choice"):
        tool_context.actions.skip_summarization = True
        return tool_response
    return None
