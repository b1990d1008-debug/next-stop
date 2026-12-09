"""快排 / 精排：两种速度各用哪个模型。纯函数，不 import ADK，网页后台也能用。"""

import os

LABELS = {"fast": "⚡ 快排", "fine": "🎯 精排"}
_PREFIXES = ("openai/", "deepseek/")


def model_prefix() -> str:
    """LiteLLM 使用的模型前缀：DeepSeek 用 deepseek/，比赛平台用 openai/。"""
    provider = os.getenv("MODEL_PROVIDER", "").strip().lower()
    return "deepseek/" if provider == "deepseek" else "openai/"


def strip_model_prefix(name: str) -> str:
    """去掉模型名前面的渠道前缀（openai/ 或 deepseek/）。"""
    value = (name or "").strip()
    for prefix in _PREFIXES:
        if value.startswith(prefix):
            return value[len(prefix):]
    return value


def speed_models() -> dict[str, str]:
    """返回 {"fast": 模型名, "fine": 模型名}；没开双模式时返回 {}。"""
    provider = os.getenv("MODEL_PROVIDER", "").strip().lower()
    if provider == "contest":
        fine = os.getenv("CONTEST_MODEL", "").strip()
        fast = os.getenv("CONTEST_MODEL_FAST", "").strip()
    elif provider == "deepseek":
        fine = os.getenv("DEEPSEEK_MODEL", "").strip()
        fast = os.getenv("DEEPSEEK_MODEL_FAST", "").strip()
    else:
        return {}
    if not fine or not fast:
        return {}
    return {"fast": fast, "fine": fine}


def default_speed() -> str:
    value = os.getenv("SPEED_DEFAULT", "").strip().lower()
    return value if value in LABELS else "fine"


def normalize_speed(value: str) -> str:
    """网页传来的值不认识，就用默认的。"""
    return value if value in LABELS else default_speed()
