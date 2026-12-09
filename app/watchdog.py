"""模型调用的"看门狗"：太久没有任何输出，就掐掉这一次调用，交给出错补救（app/finish.py）去重试或换模型。

为什么需要：2026-11-12 晚上，比赛平台的模型有时一卡就是三四分钟（一个字都不返回，也不报错），
网页只能干等到 240 秒超时。实测同一个请求重新发一次，往往几十秒就回来了。
"""

import asyncio
import math
import os

from google.adk.models.lite_llm import LiteLlm

FIRST_SECONDS = 60.0  # 发出后等第一段输出，最多等多久
GAP_SECONDS = 45.0  # 两段输出之间，最多隔多久


class ModelStalled(TimeoutError):
    """模型太久没有输出。名字里带 Timeout，网页后台会把它当成平台问题，提示用户再试一次。"""


def _seconds(name: str, default: float) -> float:
    """可以用环境变量调整；只有明确写 0 才表示这一项不限时。写错了（不是数字、负数、无穷大）就用默认值。"""
    try:
        value = float(os.getenv(name, "").strip() or default)
        # 负数不能当成 0：那样会悄悄关掉超时保护，模型卡住时网页只能干等。
        return value if math.isfinite(value) and value >= 0 else default
    except ValueError:
        return default


def watch_seconds() -> tuple[float, float]:
    return _seconds("MODEL_FIRST_TIMEOUT", FIRST_SECONDS), _seconds("MODEL_GAP_TIMEOUT", GAP_SECONDS)


class WatchedLiteLlm(LiteLlm):
    """和 LiteLlm 完全一样，只是每一段输出都限时。"""

    async def generate_content_async(self, llm_request, stream=False):
        first, gap = watch_seconds()
        requested = getattr(llm_request, "model", "") or ""
        if self.model.startswith("openai/") and requested.startswith("deepseek/"):
            from .model_config import backup_model

            backup = backup_model()
            if backup is not None:
                responses = backup[0].generate_content_async(llm_request, stream=stream)
            else:
                responses = super().generate_content_async(llm_request, stream=stream)
        else:
            responses = super().generate_content_async(llm_request, stream=stream)
        limit = first
        try:
            while True:
                try:
                    # limit 为 0 表示不限时
                    response = await asyncio.wait_for(anext(responses), limit or None)
                except StopAsyncIteration:
                    return
                except asyncio.TimeoutError:
                    raise ModelStalled(f"Timeout：模型 {limit:g} 秒没有任何输出") from None
                yield response
                limit = gap
        finally:
            await responses.aclose()


def watched(model):
    """给 LiteLlm 模型套上看门狗；别的类型（比如谷歌原生接口）原样返回。连接参数原封不动。"""
    if type(model) is not LiteLlm:
        return model
    return WatchedLiteLlm(model=model.model, **model._additional_args)
