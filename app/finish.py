"""排好就收工 + 出错自动重试（必要时换另一个模型）。都是挂在智能体上的回调。"""

import logging
import re

from .model_config import backup_model
from .speeds import default_speed, model_prefix, speed_models, strip_model_prefix

SAVE_TOOLS = {"save_itinerary", "use_guide"}
MAX_RETRIES = 2  # 一轮对话里最多救 2 步
OVERRIDE_KEY = "temp:model_override"  # 这一轮剩下的步骤改用哪个模型（只在这一轮里有效）
BACKUP_KEY = "temp:backup_model"  # 这一轮已经改用 DeepSeek 备用模型（只在这一轮里有效）

log = logging.getLogger(__name__)


def reservation_line(itinerary: dict, *, lang: str = "zh") -> str:
    """行程里有高评分热门餐厅时，在收尾提醒提前预约并说明 AI 可以怎么帮忙。"""
    stops = [s for s in (itinerary.get("stops") or []) if s.get("reservation_tip")]
    if not stops:
        return ""
    if lang == "en":
        items = []
        for stop in stops:
            name = stop.get("name") or "this restaurant"
            tel = str(stop.get("tel") or "").strip()
            items.append(f'"{name}" (Amap phone: {tel})' if tel else f'"{name}"')
        return (
            f" Also, {', '.join(items)} is a popular high-rated restaurant — booking ahead or joining the online queue is recommended. "
            "I can help draft a reservation script, suggest when to book, or swap to an easier-to-book option nearby."
        )
    items = []
    for stop in stops:
        name = stop.get("name") or "该餐厅"
        tel = str(stop.get("tel") or "").strip()
        items.append(f"「{name}」（高德登记电话：{tel}）" if tel else f"「{name}」")
    return (
        f"另外，{'、'.join(items)}属于高评分热门餐厅，建议提前预约或线上取号；"
        "需要的话我可以帮你准备预约话术、安排提前提醒，或换成附近更好约的同类餐厅。"
    )


def closing_line(itinerary: dict, *, lang: str = "zh") -> str:
    """行程排好后由程序写的一句收尾（数字都来自行程数据，不经过模型）。"""
    stops = itinerary.get("stops") or []
    start = (itinerary.get("start") or {}).get("time") or ""
    end = itinerary.get("end_time") or ""
    extra = reservation_line(itinerary, lang=lang)
    if lang == "en":
        span = f", {start}–{end}" if start and end else ""
        return (
            f"Your itinerary is ready: {itinerary.get('title') or 'Day Plan'} ({len(stops)} stops{span})."
            f"{extra} "
            "Click any card button to edit or just tell me what you'd like to adjust."
        )
    span = f"，{start}–{end}" if start and end else ""
    return (
        f"行程排好了：{itinerary.get('title') or '这一天'}，共 {len(stops)} 站{span}。"
        f"{extra}"
        "想改哪一站，点卡片上的按钮，或者直接告诉我。"
    )


# 网页上点「围绕这一站，帮我排一天」时发出的那句话（frontend/static/postcard.js）
POSTCARD_MESSAGE = re.compile(
    r"^(?:(.{1,20}?) 给我留了一站「(.+?)」（地点编号 ([A-Za-z0-9_-]+)）"
    r'|(.{1,20}?) left me a stop "([^"]+)" \(place ID ([A-Za-z0-9_-]+)\))'
)


def postcard_line(user_text: str, itinerary: dict, *, lang: str = "zh") -> str:
    """用户是从明信片进来的，而且那一站确实排进了行程：收尾时先说一句。别的情况返回空。"""
    found = POSTCARD_MESSAGE.match((user_text or "").strip())
    if not found:
        return ""
    name, place, place_id = (found[1], found[2], found[3]) if found[1] else (found[4], found[5], found[6])
    if not any(stop.get("id") == place_id for stop in itinerary.get("stops") or []):
        return ""  # 没排进去就不说，不能睁眼说瞎话
    if lang == "en":
        return f'Included "{place}" from {name}\'s postcard. '
    return f"已把 {name} 留给你的「{place}」排进去了。"


def _user_text(tool_context) -> str:
    """用户这一轮发来的那句话。"""
    parts = getattr(getattr(tool_context, "user_content", None), "parts", None) or []
    return "".join(getattr(part, "text", None) or "" for part in parts)


def finish_after_save(tool, args, tool_context, tool_response):
    """快排：行程保存成功、没有任何提醒，就直接收工，不再回到模型。"""
    if tool.name not in SAVE_TOOLS or not speed_models():
        return None
    if (tool_context.state.get("speed") or default_speed()) != "fast":
        return None
    if not isinstance(tool_response, dict) or tool_response.get("error") or tool_response.get("warnings"):
        return None  # 出错或有提醒：交回模型处理
    itinerary = tool_context.state.get("itinerary")
    if not itinerary:
        return None
    tool_context.actions.skip_summarization = True
    lang = "en" if tool_context.state.get("lang") == "en" else "zh"
    closing = postcard_line(_user_text(tool_context), itinerary, lang=lang) + closing_line(itinerary, lang=lang)
    return {**tool_response, "closing": closing}


def _other_model(current: str) -> str:
    """另一档用的模型名；没开双模式、两档是同一个模型、或者不知道现在用的是哪个，就返回空。"""
    name = strip_model_prefix(current)
    if not name:
        return ""
    for candidate in speed_models().values():
        if candidate and candidate != name:
            return candidate
    return ""


async def _ask_once(model, llm_request):
    last = None
    async for response in model.generate_content_async(llm_request, stream=False):
        last = response
    # 仍以最后响应为完整结果；有响应对象但只有空白/思考，也不能冒充重试成功。
    parts = getattr(getattr(last, "content", None), "parts", None) or []
    if not any(
        (part.function_call and (part.function_call.name or "").strip())
        or (not part.thought and (part.text or "").strip())
        for part in parts
    ):
        raise RuntimeError("模型重试没有返回任何结果")
    return last


def make_retry_callback(model):
    """模型调用出错（断流、超时、请求被平台拒绝）：先原样再问一次（不用流式）；
    还不行，就换另一档的模型问，并且这一轮剩下的步骤都用它。两样都不行才把错误交出去。

    为什么要换模型：2026-11-12 晚上，平台的快排模型把所有"带工具调用记录"的请求都拒了（400），
    原样重试没有用；而精排模型接着同一段对话几秒钟就排出来了。
    """

    async def ask_backup(callback_context, llm_request):
        """第三层：比赛平台两档都不行时，用 DeepSeek。本轮剩下的步骤也走它（见 pick_model_callback）。"""
        backup = backup_model()
        if backup is None:
            return None
        deepseek, name = backup
        log.warning("比赛平台的模型都失败了，这一轮改用备用模型 %s", name)
        callback_context.state[BACKUP_KEY] = name
        return await _ask_once(deepseek, llm_request.model_copy(update={"model": f"deepseek/{name}"}))

    async def retry_model_once(callback_context, llm_request, error):
        used = callback_context.state.get("temp:model_retries") or 0
        if used >= MAX_RETRIES:
            return None
        callback_context.state["temp:model_retries"] = used + 1
        log.warning("模型调用出错，自动重试：%s: %s", type(error).__name__, str(error)[:200])
        # 这一轮已经改用 DeepSeek：后面的步骤出错只重试它自己，不再回头撞比赛平台。
        if callback_context.state.get(BACKUP_KEY):
            backup = backup_model()
            if backup is None:
                raise error
            deepseek, name = backup
            return await _ask_once(deepseek, llm_request.model_copy(update={"model": f"deepseek/{name}"}))
        try:
            return await _ask_once(model, llm_request)
        except Exception as again:  # noqa: BLE001 - 第二次失败的原因可能和第一次不一样，都要接住
            # 本轮已经换过模型，后续步骤只重试当前备用，不能再绕回刚失败的原模型。
            # 仍保留同模型重试和两步救援额度；备用也失败时交给已有中文错误恢复。
            if callback_context.state.get(OVERRIDE_KEY):
                # 比赛平台的两档都失败了：最后一层交给 DeepSeek（没配就照旧抛错）
                try:
                    result = await ask_backup(callback_context, llm_request)
                except Exception:  # noqa: BLE001 - 备用也失败，把最初的原因交出去
                    raise again from None
                if result is None:
                    raise
                return result
            other = _other_model(getattr(llm_request, "model", "") or "")
            if not other:
                try:
                    result = await ask_backup(callback_context, llm_request)
                except Exception:  # noqa: BLE001
                    raise again from None
                if result is None:
                    raise
                return result
            log.warning("原模型重试仍失败（%s），这一轮改用 %s", type(again).__name__, other)
            callback_context.state[OVERRIDE_KEY] = other
            try:
                return await _ask_once(model, llm_request.model_copy(update={"model": model_prefix() + other}))
            except Exception as second:  # noqa: BLE001
                try:
                    result = await ask_backup(callback_context, llm_request)
                except Exception:  # noqa: BLE001
                    raise second from None
                if result is None:
                    raise
                return result

    return retry_model_once
