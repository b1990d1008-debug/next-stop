"""大模型开关：用 .env 里的 MODEL_PROVIDER 选择旅行管家的"大脑"。

- deepseek（未设置渠道时的默认值）：DeepSeek，国内直连，保留作备用
- contest（当前项目选择）：比赛平台，通过 OpenAI 兼容接口调用 gemini-4-argon；
  在 .env 填 CONTEST_API_BASE、CONTEST_API_KEY、CONTEST_MODEL
- gemini：谷歌原生接口，需要谷歌凭证，与比赛平台入口不同

智能体本身（ADK）不关心用的是哪家模型：换模型只改 .env，不改代码。
"""

import os
from pathlib import Path

from dotenv import load_dotenv

from .speeds import default_speed, model_prefix, speed_models

# LiteLLM 一加载就会去 GitHub 下载模型价格表；国内常常连不上，会卡住很久。
# 改用它自带的那份（必须在加载 LiteLLM 之前设置）。
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")

# 项目根目录的 .env（app/ 的上一层）。已经设置过的环境变量不会被覆盖。
load_dotenv(Path(__file__).resolve().parent.parent / ".env")


def _need(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"请先在项目的 .env 里填写 {name}")
    return value


def provider_name() -> str:
    return os.getenv("MODEL_PROVIDER", "deepseek").strip().lower() or "deepseek"


def _client_retries() -> int:
    """模型客户端自己的静默重试次数，默认 0；可用 MODEL_CLIENT_RETRIES 调整。
    不是 0–5 的整数就用默认值，避免写错变成无限等待。"""
    try:
        value = int(os.getenv("MODEL_CLIENT_RETRIES", "").strip() or 0)
    except ValueError:
        return 0
    return value if 0 <= value <= 5 else 0


def backup_model():
    """第三层兜底用的 DeepSeek（国内直连，平时不用）：只有同时配了 DEEPSEEK_API_KEY、并且当前主模型
    是比赛平台时才有。比赛平台两档都失败时，finish.py 才会用它；回复里会标明是备用模型。
    返回 (模型对象, 显示名)；没配或不适用返回 None。"""
    if provider_name() != "contest":
        return None
    key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not key:
        return None
    from google.adk.models.lite_llm import LiteLlm

    name = os.getenv("DEEPSEEK_MODEL", "").strip() or "deepseek-flash"
    model = LiteLlm(
        model=f"deepseek/{name}",
        api_key=key,
        api_base=os.getenv("DEEPSEEK_BASE_URL", "").strip() or "https://api.deepseek.com",
        extra_body={"thinking": {"type": "disabled"}},  # 和原有 DeepSeek 配置一致：回答快、调工具更稳
        max_retries=0,
    )
    return model, name


def pick_model_callback(callback_context, llm_request):
    """每次调用大模型之前：按这条消息带来的 speed 换模型。

    同一个会话里可以随时换；没开双模式时什么都不做。
    """
    # 这一轮比赛平台两档都失败、已经改用 DeepSeek 备用模型（app/finish.py）：后面的步骤接着用，
    # 不再回去撞同样过载的比赛平台。只在这一轮有效，下一轮重新从用户选的那一档开始。
    backup = callback_context.state.get("temp:backup_model")
    if backup:
        llm_request.model = f"deepseek/{backup}"
        return None
    models = speed_models()
    if not models:
        return None
    prefix = model_prefix()
    # 这一轮里某一步已经因为出错换过模型（app/finish.py）：后面的步骤接着用它，不再回去撞同一个错
    override = callback_context.state.get("temp:model_override")
    if override:
        llm_request.model = prefix + override
        return None
    speed = callback_context.state.get("speed") or default_speed()
    llm_request.model = prefix + models.get(speed, models["fine"])
    return None


def build_model():
    """按 MODEL_PROVIDER 返回 ADK 能用的模型对象。"""
    provider = provider_name()

    if provider == "deepseek":
        from google.adk.models.lite_llm import LiteLlm

        model = os.getenv("DEEPSEEK_MODEL", "").strip() or "deepseek-flash"
        return LiteLlm(
            model=f"deepseek/{model}",
            api_key=_need("DEEPSEEK_API_KEY"),
            api_base=os.getenv("DEEPSEEK_BASE_URL", "").strip() or "https://api.deepseek.com",
            # 关掉深度思考：回答快很多，调用工具也更稳（求职小助手里验证过）
            extra_body={"thinking": {"type": "disabled"}},
            max_retries=_client_retries(),
        )

    if provider == "contest":
        from google.adk.models.lite_llm import LiteLlm

        return LiteLlm(
            model=f"openai/{_need('CONTEST_MODEL')}",
            api_base=_need("CONTEST_API_BASE"),
            api_key=_need("CONTEST_API_KEY"),
            # 平台过载（429/5xx）时 openai 客户端默认静默重试 2 次，每次要等十几秒，
            # 网页上却什么提示也没有。重试交给 app/finish.py：它会原样再问一次，再换另一档模型。
            max_retries=_client_retries(),
        )

    if provider == "gemini":
        from google.adk.models import Gemini
        from google.genai import types

        return Gemini(
            model=os.getenv("GEMINI_MODEL", "").strip() or "gemini-3.8-flash",
            retry_options=types.HttpRetryOptions(attempts=3),
        )

    raise RuntimeError(
        f"MODEL_PROVIDER={provider} 不认识，只能填 deepseek / contest / gemini"
    )
