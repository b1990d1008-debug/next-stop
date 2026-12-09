"""长期记忆：记住用户的偏好（谷歌手册第 7 步的思路）。

- 存在 ADK 的「用户级状态」user:profile 里：同一个用户的所有会话都能看到
  （本机的会话存储是 SQLite，重启也不丢）
- 同时备份到 data/travel.db 的 profiles 表；以后接谷歌云时，可以换成 Memory Bank
- 用户说"忘掉我的偏好"就整个删掉
"""

import logging
import re

from google.adk.agents.callback_context import CallbackContext
from google.adk.tools import ToolContext
from google.genai import types

from .. import storage

PROFILE_KEY = "user:profile"
FIELDS = {
    "interests": "兴趣",
    "food": "饮食",
    "budget": "预算习惯",
    "pace": "节奏",
    "transport": "交通偏好",
    "walking": "能走多远",
    "avoid": "不想去的",
    "notes": "其他",
}


def _user_id(ctx) -> str:
    from .itinerary import _session_ids

    return _session_ids(ctx)[1]


def remember_preferences(
    tool_context: ToolContext,
    interests: list[str] | None = None,
    food: str = "",
    budget: str = "",
    pace: str = "",
    transport: str = "",
    walking: str = "",
    avoid: str = "",
    notes: str = "",
) -> dict:
    """记住用户长期不变的偏好，下次规划自动用上。只记用户明确说过、以后也适用的（比如"我不吃辣""我对 AI 感兴趣"
    "我不爱走路"），不要记这一次才有的安排（比如"这周六去静安寺"）。只传新的或改了的项。

    参数名只有下面 8 个，不要自己造别的名字（比如饮食忌口用 food，不是 dietary）。

    Args:
        interests: 兴趣，例如 ["AI Agent", "咖啡", "看展"]；会和已记住的合并。
        food: 饮食偏好或忌口，例如"不吃辣，海鲜过敏"。
        budget: 预算习惯，例如"人均每天 300 以内"。
        pace: 节奏：轻松 / 适中 / 紧凑。
        transport: 交通偏好，例如"地铁优先，不打车"。
        walking: 能走多远，例如"一次最多走 15 分钟"。
        avoid: 不想去的，例如"人多的网红店"。
        notes: 其他长期偏好。

    Returns:
        现在记住的全部偏好。
    """
    try:
        profile = dict(tool_context.state.get(PROFILE_KEY) or {})
        if isinstance(interests, str):
            interests = re.split(r"[、，,\s]+", interests)
        interests = [it.strip() for it in (interests or []) if it and it.strip()]
        updates = {
            key: value.strip() for key, value in {
                "food": food, "budget": budget, "pace": pace, "transport": transport,
                "walking": walking, "avoid": avoid, "notes": notes,
            }.items() if value and value.strip()
        }
        if not interests and not updates:
            return {
                "error": '没有收到任何偏好内容。请把内容放进这些参数之一：interests（列表）、food、budget、pace、transport、walking、avoid、notes。例如 food="不吃辣"',
                "remembered": {FIELDS[k]: v for k, v in profile.items() if v},
            }
        if interests:
            merged = list(profile.get("interests") or [])
            for it in interests:
                if it and it not in merged:
                    merged.append(it.strip())
            profile["interests"] = merged
        profile.update(updates)
        storage.save_profile(_user_id(tool_context), profile)
        # 先确认落库；否则数据库失败时，网页仍会收到假的“已记住”状态。
        tool_context.state[PROFILE_KEY] = profile
        return {"remembered": {FIELDS[k]: v for k, v in profile.items() if v}}
    except Exception:
        logging.getLogger(__name__).exception("工具 %s 出错", "remember_preferences")
        return {"error": "这一步内部出错了，请换个说法再试一次"}


def forget_preferences(tool_context: ToolContext) -> dict:
    """用户要求"忘掉我的偏好 / 别记我的信息"时调用：删掉记住的全部偏好。"""
    try:
        storage.save_profile(_user_id(tool_context), {})
        tool_context.state[PROFILE_KEY] = {}
        return {"forgotten": True}
    except Exception:
        logging.getLogger(__name__).exception("工具 %s 出错", "forget_preferences")
        return {"error": "这一步内部出错了，请换个说法再试一次"}


def load_profile_callback(callback_context: CallbackContext) -> None:
    """每次智能体开始工作前：会话里还没有偏好、但本机备份里有，就带上。"""
    if callback_context.state.get(PROFILE_KEY):
        return None
    saved = storage.get_profile(_user_id(callback_context))
    if saved:
        callback_context.state[PROFILE_KEY] = saved
    return None


def handle_preference_message(callback_context: CallbackContext) -> types.Content | None:
    """明确、独立的偏好指令由程序执行，避免模型没保存却口头说成功。

    只接下面完整句式；问句、转述、临时要求和混合排程仍交给原来的模型流程。
    放在 load_profile_callback 之后，保留同一用户已有的其它忌口。
    """
    content = callback_context.user_content
    if not content or content.role != "user" or not content.parts:
        return None
    if any(set(part.model_dump(exclude_none=True)) != {"text"} for part in content.parts):
        return None  # 图片、附件或工具内容不能被当成一条独立的文字指令。
    message = "".join(part.text for part in content.parts).strip().rstrip("。.!！").strip()
    message = message.replace(":", "：")
    remember = message in {
        "我不吃辣", "我不能吃辣", "我吃不了辣",
        "记住我不吃辣", "请记住我不吃辣", "记住：我不吃辣", "请记住：我不吃辣",
    }
    forget = message in {
        "忘掉我的偏好", "忘记我的偏好", "清空我的偏好", "别记我的信息",
        "请忘掉我的偏好", "请忘记我的偏好", "请清空我的偏好", "请别记我的信息",
    } or message.lower() in {
        "forget my preferences", "clear my preferences",
        "please forget my preferences", "please clear my preferences",
    }
    if not remember and not forget:
        return None
    en = callback_context.state.get("lang") == "en" or message.isascii()
    if remember:
        old_food = (callback_context.state.get(PROFILE_KEY) or {}).get("food", "")
        text = "Could not save your preferences right now. Please try again later." if en else "这次没能保存偏好，请稍后再试。"
        if isinstance(old_food, str):
            # 只按完整条目去重，不把“不是不吃辣”之类的旧文字误当作已经保存。
            items = [item.strip() for item in re.split(r"[、，,;；\n]", old_food)]
            food = old_food if "不吃辣" in items else "；".join(
                filter(None, [old_food.strip(), "不吃辣"])
            )
            result = remember_preferences(callback_context, food=food)
            if (not result.get("error") and result.get("remembered", {}).get("饮食") == food
                    and (callback_context.state.get(PROFILE_KEY) or {}).get("food") == food):
                text = "Saved: no spicy food." if en else "已记住：不吃辣。"
    else:
        result = forget_preferences(callback_context)
        text = "Could not clear your preferences right now. Please try again later." if en else "这次没能清空偏好，请稍后再试。"
        if (not result.get("error") and result.get("forgotten") is True
                and callback_context.state.get(PROFILE_KEY) == {}):
            text = "Your preferences have been cleared." if en else "已忘掉你的偏好。"
    # 返回 Content 后 ADK 先存状态再发最终事件，不会再让模型流出未经核实的确认。
    return types.Content(role="model", parts=[types.Part(text=text)])
