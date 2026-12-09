"""SPEC v2.3.2 §14.4：收工与重试回调离线单测。"""

import asyncio
from types import SimpleNamespace

import pytest
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types

import app.finish as finish

ITINERARY = {
    "title": "测试线",
    "stops": [{"name": "A"}, {"name": "B"}, {"name": "C"}],
    "start": {"time": "13:00"},
    "end_time": "18:30",
}


def test_closing_line():
    assert finish.closing_line(ITINERARY) == (
        "行程排好了：测试线，共 3 站，13:00–18:30。"
        "想改哪一站，点卡片上的按钮，或者直接告诉我。"
    )
    # 起止时间不全时省略时间段，避免出现“13:00–”残缺文案
    no_end = {k: v for k, v in ITINERARY.items() if k != "end_time"}
    assert finish.closing_line(no_end) == (
        "行程排好了：测试线，共 3 站。想改哪一站，点卡片上的按钮，或者直接告诉我。"
    )
    # 行程未命名时用“这一天”兜底，避免收尾语出现空白标题
    no_title = {k: v for k, v in ITINERARY.items() if k != "title"}
    assert finish.closing_line(no_title) == (
        "行程排好了：这一天，共 3 站，13:00–18:30。"
        "想改哪一站，点卡片上的按钮，或者直接告诉我。"
    )


@pytest.fixture
def dual_speed(monkeypatch):
    # 隔离本地 .env 配置，固定双模式开启且默认走精排
    monkeypatch.setattr(finish, "speed_models", lambda: {"fast": "f", "fine": "p"})
    monkeypatch.setattr(finish, "default_speed", lambda: "fine")


@pytest.mark.parametrize("tool_name", ["save_itinerary", "use_guide"])
def test_finish_after_save_closes_on_fast(dual_speed, tool_name):
    ctx = SimpleNamespace(
        state={"speed": "fast", "itinerary": ITINERARY},
        actions=SimpleNamespace(skip_summarization=False),
    )
    raw_resp = {"status": "ok"}
    res = finish.finish_after_save(SimpleNamespace(name=tool_name), {}, ctx, raw_resp)
    assert ctx.actions.skip_summarization is True
    assert res == {"status": "ok", "closing": finish.closing_line(ITINERARY)}
    # 不得原地修改工具原响应，防止污染调用方持有的引用
    assert raw_resp == {"status": "ok"}


@pytest.mark.parametrize(
    ("tool_name", "dual_on", "state", "resp"),
    [
        ("save_itinerary", True, {"speed": "fine", "itinerary": ITINERARY}, {"ok": 1}),
        ("save_itinerary", True, {"itinerary": ITINERARY}, {"ok": 1}),
        ("save_itinerary", False, {"speed": "fast", "itinerary": ITINERARY}, {"ok": 1}),
        ("search_places", True, {"speed": "fast", "itinerary": ITINERARY}, {"ok": 1}),
        ("save_itinerary", True, {"speed": "fast", "itinerary": ITINERARY}, {"error": "bad"}),
        ("save_itinerary", True, {"speed": "fast", "itinerary": ITINERARY}, {"warnings": ["w"]}),
        ("save_itinerary", True, {"speed": "fast"}, {"ok": 1}),
        ("save_itinerary", True, {"speed": "fast", "itinerary": ITINERARY}, "not_dict"),
    ],
    ids=["fine", "default_fine", "dual_off", "search_places", "error", "warnings", "no_itinerary", "non_dict"],
)
def test_finish_after_save_skips(monkeypatch, dual_speed, tool_name, dual_on, state, resp):
    if not dual_on:
        monkeypatch.setattr(finish, "speed_models", lambda: {})
    ctx = SimpleNamespace(state=dict(state), actions=SimpleNamespace(skip_summarization=False))
    assert finish.finish_after_save(SimpleNamespace(name=tool_name), {}, ctx, resp) is None
    assert ctx.actions.skip_summarization is False


class _FakeModel:
    def __init__(self, first, second, exc=None):
        self.first, self.second, self.exc = first, second, exc
        self.calls = []

    async def generate_content_async(self, llm_request, stream=None):
        self.calls.append((llm_request, stream))
        if self.exc:
            raise self.exc
        yield self.first
        yield self.second


def test_make_retry_callback():
    first = LlmResponse(content=types.Content(role="model", parts=[types.Part(text="排")]), partial=True)
    second = LlmResponse(content=types.Content(role="model", parts=[types.Part(text="排好了")]))
    req = LlmRequest(model="openai/f", contents=[])
    model = _FakeModel(first, second)
    cb = finish.make_retry_callback(model)

    async def run():
        ctx = SimpleNamespace(state={})
        # 配额内改用非流式重发原请求以规避断流，并取流末尾响应作为完整结果
        for expected_used in (1, 2):
            assert await cb(ctx, req, RuntimeError("eof")) is second
            assert ctx.state["temp:model_retries"] == expected_used
            assert len(model.calls) == expected_used
            assert model.calls[-1][0] is req and model.calls[-1][1] is False

        # 超过最大次数后交还错误，避免无休止调用模型
        assert await cb(ctx, req, RuntimeError("eof")) is None
        assert len(model.calls) == 2

        # 新状态互不共享临时计数，重新拥有重试额度
        fresh = SimpleNamespace(state={})
        assert await cb(fresh, req, RuntimeError("eof")) is second
        assert fresh.state["temp:model_retries"] == 1
        assert len(model.calls) == 3

        # 重试时模型仍抛错需原样上抛，且照常消耗额度以防故障时死循环
        err_cb = finish.make_retry_callback(_FakeModel(first, second, exc=ValueError("boom")))
        err_ctx = SimpleNamespace(state={})
        with pytest.raises(ValueError, match="boom"):
            await err_cb(err_ctx, req, RuntimeError("eof"))
        assert err_ctx.state["temp:model_retries"] == 1

    asyncio.run(run())


@pytest.mark.parametrize("last", [
    LlmResponse(),
    LlmResponse(content=types.Content(role="model", parts=[])),
    LlmResponse(content=types.Content(role="model", parts=[types.Part()])),
    LlmResponse(content=types.Content(role="model", parts=[types.Part(text=" \n\t")])),
    LlmResponse(content=types.Content(role="model", parts=[types.Part(text="还在思考", thought=True)])),
    LlmResponse(content=types.Content(role="model", parts=[
        types.Part(text="还在思考", thought=True), types.Part(text=" "),
    ])),
], ids=["no_content", "empty_parts", "empty_part", "whitespace", "thought", "thought_and_whitespace"])
def test_retry_requires_usable_final_response_even_after_an_earlier_text(last):
    # 前面的文本可能只是片段；不能用它掩盖最后响应为空，再冒充本轮完整交付。
    earlier = LlmResponse(content=types.Content(role="model", parts=[types.Part(text="稍等")]), partial=True)
    model = _FakeModel(earlier, last)
    with pytest.raises(RuntimeError, match="没有返回任何结果"):
        asyncio.run(finish._ask_once(model, LlmRequest(model="openai/f", contents=[])))
    assert len(model.calls) == 1 and model.calls[0][1] is False


@pytest.mark.parametrize("parts", [
    [types.Part(text=" 完整回答 ")],
    [types.Part(function_call=types.FunctionCall(name="search_places", args={"keyword": "咖啡"}))],
    [types.Part(text="思考", thought=True), types.Part(text="已经完成")],
], ids=["text", "tool", "thought_then_text"])
def test_retry_keeps_the_final_text_or_tool_response(parts):
    final = LlmResponse(content=types.Content(role="model", parts=parts), model_version="m-fast")
    model = _FakeModel(LlmResponse(), final)
    assert asyncio.run(finish._ask_once(model, LlmRequest(model="openai/f", contents=[]))) is final


def test_cancelling_retry_does_not_fall_back_or_swallow_cancellation(dual_speed):
    class CancelledModel:
        def __init__(self):
            self.calls = []

        async def generate_content_async(self, llm_request, stream=False):
            self.calls.append(llm_request.model)
            raise asyncio.CancelledError()
            yield  # pragma: no cover

    model, ctx = CancelledModel(), SimpleNamespace(state={})
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(finish.make_retry_callback(model)(ctx, LlmRequest(model="openai/f", contents=[]), RuntimeError("断流")))
    assert model.calls == ["openai/f"]
    assert finish.OVERRIDE_KEY not in ctx.state
