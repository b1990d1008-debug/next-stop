"""看门狗：模型太久没有输出就掐掉。用假的底层调用，不联网。"""

import asyncio
from types import SimpleNamespace

import pytest
from google.adk.models.lite_llm import LiteLlm

from app import watchdog


def _fake_stream(delays, log):
    """假的 LiteLlm 调用：按给定的间隔依次吐出 0、1、2…；记录有没有被正常关闭。"""

    async def generate(self, llm_request, stream=False):
        try:
            for index, delay in enumerate(delays):
                await asyncio.sleep(delay)
                yield index
        finally:
            log.append("closed")

    return generate


async def _collect(model):
    got = []
    async for item in model.generate_content_async(SimpleNamespace(model="openai/x"), stream=True):
        got.append(item)
    return got


@pytest.fixture
def model(monkeypatch):
    monkeypatch.setenv("MODEL_FIRST_TIMEOUT", "0.15")
    monkeypatch.setenv("MODEL_GAP_TIMEOUT", "0.08")
    return watchdog.WatchedLiteLlm(model="openai/x", api_key="k", api_base="http://example.test")


def test_normal_stream_passes_through(model, monkeypatch):
    log = []
    monkeypatch.setattr(LiteLlm, "generate_content_async", _fake_stream([0.01, 0.01, 0.01], log))
    assert asyncio.run(_collect(model)) == [0, 1, 2]
    assert log == ["closed"]


def test_no_first_output_in_time_is_cut(model, monkeypatch):
    log = []
    monkeypatch.setattr(LiteLlm, "generate_content_async", _fake_stream([0.6], log))
    with pytest.raises(watchdog.ModelStalled, match="Timeout"):
        asyncio.run(_collect(model))
    assert log == ["closed"]  # 卡住的那次调用被关掉了，不会留在后台


def test_long_gap_in_the_middle_is_cut_but_first_piece_arrived(model, monkeypatch):
    log, got = [], []
    monkeypatch.setattr(LiteLlm, "generate_content_async", _fake_stream([0.01, 0.5], log))

    async def run():
        async for item in model.generate_content_async(SimpleNamespace(model="openai/x"), stream=True):
            got.append(item)

    with pytest.raises(watchdog.ModelStalled):
        asyncio.run(run())
    assert got == [0] and log == ["closed"]


def test_first_wait_is_more_patient_than_gaps(model, monkeypatch):
    # 第一段 0.12 秒（没超过 0.15）没事；同样的 0.12 秒放在中间（超过 0.08）就被掐
    monkeypatch.setattr(LiteLlm, "generate_content_async", _fake_stream([0.12], []))
    assert asyncio.run(_collect(model)) == [0]
    monkeypatch.setattr(LiteLlm, "generate_content_async", _fake_stream([0.01, 0.12], []))
    with pytest.raises(watchdog.ModelStalled):
        asyncio.run(_collect(model))


def test_zero_disables_and_bad_values_fall_back(monkeypatch):
    monkeypatch.setenv("MODEL_FIRST_TIMEOUT", "0")
    monkeypatch.setenv("MODEL_GAP_TIMEOUT", "abc")
    assert watchdog.watch_seconds() == (0.0, watchdog.GAP_SECONDS)
    monkeypatch.delenv("MODEL_FIRST_TIMEOUT")
    monkeypatch.delenv("MODEL_GAP_TIMEOUT")
    assert watchdog.watch_seconds() == (60.0, 45.0)
    # 不限时的时候，慢也不掐
    monkeypatch.setenv("MODEL_FIRST_TIMEOUT", "0")
    monkeypatch.setenv("MODEL_GAP_TIMEOUT", "0")
    monkeypatch.setattr(LiteLlm, "generate_content_async", _fake_stream([0.2, 0.2], []))
    slow = watchdog.WatchedLiteLlm(model="openai/x", api_key="k")
    assert asyncio.run(_collect(slow)) == [0, 1]


@pytest.mark.parametrize("value", ["NaN", "nan", "Infinity", "+inf", "-Infinity", "-inf"])
def test_nonfinite_timeout_values_use_defaults(monkeypatch, value):
    monkeypatch.setenv("MODEL_FIRST_TIMEOUT", value)
    monkeypatch.setenv("MODEL_GAP_TIMEOUT", value)
    assert watchdog.watch_seconds() == (watchdog.FIRST_SECONDS, watchdog.GAP_SECONDS)


@pytest.mark.parametrize("value", ["-1", "-0.001", " -30 ", "-1e9"])
def test_negative_timeout_values_use_defaults_instead_of_disabling(monkeypatch, value):
    # 负数以前被当成 0（不限时），等于悄悄关掉保护；只有明确写 0 才不限时。
    monkeypatch.setenv("MODEL_FIRST_TIMEOUT", value)
    monkeypatch.setenv("MODEL_GAP_TIMEOUT", value)
    assert watchdog.watch_seconds() == (watchdog.FIRST_SECONDS, watchdog.GAP_SECONDS)


def test_negative_timeout_still_stops_a_stalled_model(monkeypatch):
    monkeypatch.setenv("MODEL_FIRST_TIMEOUT", "-5")
    monkeypatch.setattr(watchdog, "FIRST_SECONDS", 0.1)  # 默认值临时调小，测试才不用真等 60 秒
    monkeypatch.setattr(LiteLlm, "generate_content_async", _fake_stream([0.6], []))
    model = watchdog.WatchedLiteLlm(model="openai/x", api_key="k")
    with pytest.raises(watchdog.ModelStalled):
        asyncio.run(_collect(model))


@pytest.mark.parametrize("value, expected", [("0", 0.0), ("0.0", 0.0), ("12.5", 12.5), (" 90 ", 90.0)])
def test_valid_timeout_values_are_unchanged(monkeypatch, value, expected):
    monkeypatch.setenv("MODEL_FIRST_TIMEOUT", value)
    monkeypatch.setenv("MODEL_GAP_TIMEOUT", value)
    assert watchdog.watch_seconds() == (expected, expected)


def test_watched_keeps_connection_settings_and_skips_other_types():
    plain = LiteLlm(model="openai/m", api_base="http://example.test/v1", api_key="k", extra_body={"a": 1})
    wrapped = watchdog.watched(plain)
    assert type(wrapped) is watchdog.WatchedLiteLlm and isinstance(wrapped, LiteLlm)
    assert wrapped.model == "openai/m"
    assert wrapped._additional_args == plain._additional_args
    other = object()
    assert watchdog.watched(other) is other
    assert watchdog.watched(wrapped) is wrapped  # 已经套过的不再套一层


def test_stall_goes_through_retry_then_other_model(monkeypatch):
    """卡住 → 看门狗掐掉 → 出错补救：原模型不用流式再问（这次不卡了）→ 拿到结果。"""
    from google.adk.models.llm_request import LlmRequest
    from google.adk.models.llm_response import LlmResponse
    from google.genai import types

    from app import finish

    monkeypatch.setenv("MODEL_FIRST_TIMEOUT", "0.1")
    monkeypatch.setenv("MODEL_GAP_TIMEOUT", "0.1")
    calls = []
    answer = LlmResponse(content=types.Content(role="model", parts=[types.Part(text="answer")]))

    async def generate(self, llm_request, stream=False):
        calls.append(stream)
        await asyncio.sleep(0.5 if stream else 0.01)  # 流式那次卡住，重发的那次正常
        yield answer

    monkeypatch.setattr(LiteLlm, "generate_content_async", generate)
    model = watchdog.WatchedLiteLlm(model="openai/m-fast", api_key="k")
    request = LlmRequest(model="openai/m-fast", contents=[types.Content(role="user", parts=[types.Part(text="hi")])])

    async def run():
        try:
            async for _ in model.generate_content_async(request, stream=True):
                pass
        except Exception as error:  # noqa: BLE001
            return await finish.make_retry_callback(model)(SimpleNamespace(state={}), request, error)

    assert asyncio.run(run()) is answer
    assert calls == [True, False]
