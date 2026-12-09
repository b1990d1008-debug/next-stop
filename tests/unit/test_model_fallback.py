"""模型出错时的自动补救：原模型再问一次，还不行就换另一档的模型。全部用假模型，不联网。"""

import asyncio
from types import SimpleNamespace

import pytest
from google.adk.agents import Agent
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from app import finish
from app import model_config


@pytest.fixture
def dual(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "contest")
    monkeypatch.setenv("CONTEST_MODEL", "m-fine")
    monkeypatch.setenv("CONTEST_MODEL_FAST", "m-fast")
    monkeypatch.delenv("SPEED_DEFAULT", raising=False)


class _Picky:
    """假模型：点名的那个模型一律报错，别的模型正常回答。"""

    def __init__(self, broken: str):
        self.broken = broken
        self.calls: list[tuple[str, bool]] = []

    async def generate_content_async(self, llm_request, stream=False):
        self.calls.append((llm_request.model, stream))
        if llm_request.model == self.broken:
            raise ValueError("400 请求无效")
        yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text="ok")]),
                          model_version=llm_request.model.removeprefix("openai/"))


def _request(model: str) -> LlmRequest:
    return LlmRequest(model=model, contents=[types.Content(role="user", parts=[types.Part(text="hi")])])


def test_falls_back_to_the_other_model_and_remembers_it(dual):
    model = _Picky(broken="openai/m-fast")
    callback = finish.make_retry_callback(model)
    ctx = SimpleNamespace(state={})
    request = _request("openai/m-fast")

    response = asyncio.run(callback(ctx, request, RuntimeError("第一次就失败了")))

    assert response.model_version == "m-fine"
    # 顺序：原模型不用流式再问一次 → 换另一档的模型
    assert model.calls == [("openai/m-fast", False), ("openai/m-fine", False)]
    assert ctx.state[finish.OVERRIDE_KEY] == "m-fine"
    assert ctx.state["temp:model_retries"] == 1
    assert request.model == "openai/m-fast"  # 原请求不被改动


def test_same_model_retry_success_does_not_switch(dual):
    model = _Picky(broken="openai/别的")
    ctx = SimpleNamespace(state={})
    response = asyncio.run(finish.make_retry_callback(model)(ctx, _request("openai/m-fine"), RuntimeError("断流")))
    assert response.model_version == "m-fine"
    assert model.calls == [("openai/m-fine", False)]
    assert finish.OVERRIDE_KEY not in ctx.state


@pytest.mark.parametrize("first, backup", [("m-fast", "m-fine"), ("m-fine", "m-fast")])
def test_later_backup_failure_does_not_return_to_the_failed_original(dual, first, backup):
    class LaterFailure:
        def __init__(self):
            self.calls = []
            self.fail_backup = False

        async def generate_content_async(self, llm_request, stream=False):
            self.calls.append((llm_request.model, stream))
            if llm_request.model == "openai/" + first:
                raise ValueError("原模型已失败")
            if self.fail_backup:
                raise ValueError("备用后续重试失败")
            yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text="结果")]))

    model, ctx = LaterFailure(), SimpleNamespace(state={})
    callback = finish.make_retry_callback(model)
    asyncio.run(callback(ctx, _request("openai/" + first), RuntimeError("第一次断流")))
    model.fail_backup = True
    # 已经切到备用后，仍允许原有一次非流式重试，但不能再回头问已失败的原模型。
    with pytest.raises(ValueError, match="备用后续重试失败"):
        asyncio.run(callback(ctx, _request("openai/" + backup), RuntimeError("后续断流")))
    assert model.calls == [("openai/" + first, False), ("openai/" + backup, False),
                           ("openai/" + backup, False)]
    assert ctx.state[finish.OVERRIDE_KEY] == backup
    assert ctx.state["temp:model_retries"] == 2


def test_later_backup_retry_can_still_succeed(dual):
    model, ctx = _Picky(broken="openai/m-fast"), SimpleNamespace(state={})
    callback = finish.make_retry_callback(model)
    asyncio.run(callback(ctx, _request("openai/m-fast"), RuntimeError("第一次断流")))
    result = asyncio.run(callback(ctx, _request("openai/m-fine"), RuntimeError("备用短暂断流")))
    assert result.model_version == "m-fine"
    assert model.calls == [("openai/m-fast", False), ("openai/m-fine", False), ("openai/m-fine", False)]
    assert ctx.state[finish.OVERRIDE_KEY] == "m-fine"


@pytest.mark.parametrize("backup_result", ["error", "empty"])
def test_runner_stops_after_backup_retry_failure_and_next_turn_starts_fresh(dual, backup_result):
    class LaterFailure(BaseLlm):
        model: str = "openai/m-fine"
        calls: list = []

        async def generate_content_async(self, llm_request, stream=False):
            self.calls.append((llm_request.model, stream))
            if any(c.role == "user" and any(p.text == "下一轮" for p in c.parts or [])
                   for c in llm_request.contents):
                yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text="新一轮完成")]))
                return
            if llm_request.model == "openai/m-fast":
                raise ValueError("原模型已失败")
            if any(p.function_response for c in llm_request.contents for p in c.parts or []):
                if backup_result == "empty" and not stream:
                    yield LlmResponse()
                    return
                raise ValueError("备用后续重试失败")
            yield LlmResponse(content=types.Content(role="model", parts=[
                types.Part(function_call=types.FunctionCall(name="look_up", args={})),
            ]))

    def look_up() -> dict:
        """查一下。"""
        return {"ok": True}

    model = LaterFailure()
    model.calls.clear()
    agent = Agent(name="t", model=model, instruction="x", tools=[look_up],
                  before_model_callback=model_config.pick_model_callback,
                  on_model_error_callback=finish.make_retry_callback(model))

    async def run():
        service = InMemorySessionService()
        runner = Runner(agent=agent, app_name="a", session_service=service)
        await service.create_session(app_name="a", user_id="u", session_id="s")
        expected = "没有返回任何结果" if backup_result == "empty" else "备用后续重试失败"
        with pytest.raises((RuntimeError, ValueError), match=expected):
            async for _ in runner.run_async(
                user_id="u", session_id="s", state_delta={"speed": "fast"},
                new_message=types.Content(role="user", parts=[types.Part(text="开始")]),
                run_config=RunConfig(streaming_mode=StreamingMode.SSE),
            ):
                pass
        assert model.calls == [
            ("openai/m-fast", True), ("openai/m-fast", False), ("openai/m-fine", False),
            ("openai/m-fine", True), ("openai/m-fine", False),
        ]
        session = await service.get_session(app_name="a", user_id="u", session_id="s")
        assert not any(key.startswith("temp:") for key in session.state)
        texts = []
        async for event in runner.run_async(
            user_id="u", session_id="s", state_delta={"speed": "fast"},
            new_message=types.Content(role="user", parts=[types.Part(text="下一轮")]),
            run_config=RunConfig(streaming_mode=StreamingMode.SSE),
        ):
            texts.extend(p.text for p in (event.content.parts if event.content else []) if p.text)
        assert texts == ["新一轮完成"]
        assert model.calls[-1] == ("openai/m-fast", True)

    asyncio.run(run())


def test_no_other_model_means_the_error_goes_up(monkeypatch, dual):
    # 两档配成同一个模型：没有可换的，重试失败就原样上抛
    monkeypatch.setenv("CONTEST_MODEL_FAST", "m-fine")
    model = _Picky(broken="openai/m-fine")
    with pytest.raises(ValueError, match="400"):
        asyncio.run(finish.make_retry_callback(model)(SimpleNamespace(state={}), _request("openai/m-fine"), RuntimeError("x")))
    assert model.calls == [("openai/m-fine", False)]
    # 没开双模式也一样
    monkeypatch.setenv("MODEL_PROVIDER", "deepseek")
    model = _Picky(broken="openai/m-fast")
    with pytest.raises(ValueError):
        asyncio.run(finish.make_retry_callback(model)(SimpleNamespace(state={}), _request("openai/m-fast"), RuntimeError("x")))


def test_both_models_broken_raises_the_second_error(dual):
    class _AllBroken(_Picky):
        async def generate_content_async(self, llm_request, stream=False):
            self.calls.append((llm_request.model, stream))
            raise ValueError("坏了：" + llm_request.model)
            yield  # pragma: no cover

    model = _AllBroken(broken="")
    with pytest.raises(ValueError, match="m-fine"):
        asyncio.run(finish.make_retry_callback(model)(SimpleNamespace(state={}), _request("openai/m-fast"), RuntimeError("x")))
    assert [m for m, _ in model.calls] == ["openai/m-fast", "openai/m-fine"]


def test_pick_model_callback_honours_the_override(dual):
    request = SimpleNamespace(model="原值")
    model_config.pick_model_callback(SimpleNamespace(state={"speed": "fast", "temp:model_override": "m-fine"}), request)
    assert request.model == "openai/m-fine"
    request = SimpleNamespace(model="原值")
    model_config.pick_model_callback(SimpleNamespace(state={"speed": "fast"}), request)
    assert request.model == "openai/m-fast"


@pytest.mark.parametrize("retry_result", ["error", "empty_stream", "empty_content", "whitespace", "thought"])
def test_whole_turn_keeps_using_the_fallback_model(dual, retry_result):
    """真实 Runner＋假模型：重试没有可交付内容就换备用，后面步骤继续用备用。"""

    class _Scripted(BaseLlm):
        model: str = "openai/m-fine"
        seen: list = []

        async def generate_content_async(self, llm_request, stream=False):
            self.seen.append((llm_request.model, stream))
            results = sum(1 for c in llm_request.contents for p in (c.parts or []) if p.function_response)
            if llm_request.model == "openai/m-fast" and results:
                if not stream and retry_result != "error":
                    if retry_result != "empty_stream":
                        parts = {"empty_content": [], "whitespace": [types.Part(text=" \t")],
                                 "thought": [types.Part(text="内部思考", thought=True)]}[retry_result]
                        yield LlmResponse(content=types.Content(role="model", parts=parts))
                    return
                raise ValueError("400 请求无效")  # 模拟平台：带着工具结果的请求被快排模型拒绝
            if results == 0:
                part = types.Part(function_call=types.FunctionCall(name="look_up", args={}))
            elif results == 1:
                part = types.Part(function_call=types.FunctionCall(name="look_up", args={}))
            else:
                part = types.Part(text="排好了")
            yield LlmResponse(content=types.Content(role="model", parts=[part]),
                              model_version=llm_request.model.removeprefix("openai/"))

    def look_up() -> dict:
        """查一下。"""
        return {"ok": True}

    llm = _Scripted()
    llm.seen.clear()
    agent = Agent(name="t", model=llm, instruction="x", tools=[look_up],
                  before_model_callback=model_config.pick_model_callback,
                  on_model_error_callback=finish.make_retry_callback(llm))

    async def run():
        service = InMemorySessionService()
        runner = Runner(agent=agent, app_name="a", session_service=service)
        await service.create_session(app_name="a", user_id="u", session_id="s")
        texts, versions = [], []
        async for event in runner.run_async(
            user_id="u", session_id="s",
            new_message=types.Content(role="user", parts=[types.Part(text="go")]),
            state_delta={"speed": "fast"}, run_config=RunConfig(streaming_mode=StreamingMode.SSE),
        ):
            if event.model_version:
                versions.append(event.model_version)
            for part in (event.content.parts if event.content else []):
                if part.text:
                    texts.append(part.text)
        session = await service.get_session(app_name="a", user_id="u", session_id="s")
        return texts, versions, session.state

    texts, versions, state = asyncio.run(run())
    assert texts == ["排好了"]
    # 第 1 步快排正常；第 2 步快排被拒 → 原模型再问（仍被拒）→ 换精排；第 3 步直接用精排，不再试快排
    assert llm.seen == [
        ("openai/m-fast", True),
        ("openai/m-fast", True), ("openai/m-fast", False), ("openai/m-fine", False),
        ("openai/m-fine", True),
    ]
    assert versions == ["m-fast", "m-fine", "m-fine"]
    assert "temp:model_override" not in state and "temp:model_retries" not in state  # 只在这一轮里有效


@pytest.mark.parametrize("backup", ["empty", "error", "disabled"])
@pytest.mark.parametrize("empty_response", [False, True], ids=["empty_stream", "empty_content"])
def test_empty_retry_and_failed_backup_never_return_success(monkeypatch, dual, backup, empty_response):
    class EmptyModel:
        def __init__(self):
            self.calls = []

        async def generate_content_async(self, llm_request, stream=False):
            self.calls.append((llm_request.model, stream))
            if llm_request.model == "openai/m-fine" and backup == "error":
                raise ValueError("备用模型也失败")
            if empty_response:
                yield LlmResponse(content=types.Content(role="model", parts=[]))
            return

    if backup == "disabled":
        monkeypatch.setenv("CONTEST_MODEL_FAST", "m-fine")
    model, ctx = EmptyModel(), SimpleNamespace(state={})
    model_name = "m-fine" if backup == "disabled" else "m-fast"
    expected = "备用模型也失败" if backup == "error" else "没有返回任何结果"
    with pytest.raises((RuntimeError, ValueError), match=expected):
        asyncio.run(finish.make_retry_callback(model)(ctx, _request("openai/" + model_name), RuntimeError("首次失败")))
    assert model.calls == ([("openai/m-fine", False)] if backup == "disabled" else [
        ("openai/m-fast", False), ("openai/m-fine", False),
    ])
    assert ctx.state["temp:model_retries"] == 1


def test_deepseek_dual_mode_falls_back_with_deepseek_prefix(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-v4-pro")
    monkeypatch.setenv("DEEPSEEK_MODEL_FAST", "deepseek-flash")
    model = _Picky(broken="deepseek/deepseek-flash")
    ctx = SimpleNamespace(state={})
    response = asyncio.run(
        finish.make_retry_callback(model)(ctx, _request("deepseek/deepseek-flash"), RuntimeError("暂时出错")),
    )
    assert response.model_version == "deepseek/deepseek-v4-pro"
    assert model.calls == [("deepseek/deepseek-flash", False), ("deepseek/deepseek-v4-pro", False)]
    assert ctx.state[finish.OVERRIDE_KEY] == "deepseek-v4-pro"
