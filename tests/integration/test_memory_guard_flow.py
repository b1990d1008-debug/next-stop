"""真实 ADK 回调、会话和网页事件串联；假模型与临时库，不访问服务。"""

import asyncio
from copy import deepcopy
from unittest.mock import Mock

import pytest
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from pydantic import Field

from app import model_config, storage
from app.agent import root_agent, handle_scoped_preferences
from app.tools import memory
from frontend.main import _translate


APP_NAME = "memory_guard_test"
PROFILE_KEY = memory.PROFILE_KEY
ORIGINAL = {"food": "芒果过敏", "interests": ["胶片摄影"], "pace": "轻松"}


class _RecordingModel(BaseLlm):
    model: str = "openai/guard-fine"
    seen: list = Field(default_factory=list)

    async def generate_content_async(self, llm_request, stream=False):
        self.seen.append({
            "model": llm_request.model,
            "instruction": str(llm_request.config.system_instruction),
            "stream": stream,
        })
        yield LlmResponse(
            content=types.Content(role="model", parts=[types.Part(text="离线模型收到规划请求。")]),
            model_version=llm_request.model.removeprefix("openai/"),
        )


@pytest.fixture
def offline_memory(guide_database, monkeypatch):
    # 只覆盖当前测试进程的两档名称；不读取、修改 .env，也不构建另一真实模型。
    monkeypatch.setenv("MODEL_PROVIDER", "contest")
    monkeypatch.setenv("CONTEST_MODEL", "guard-fine")
    monkeypatch.setenv("CONTEST_MODEL_FAST", "guard-fast")
    monkeypatch.delenv("SPEED_DEFAULT", raising=False)


def _runner(model=None):
    model = model if model is not None else _RecordingModel()
    service = InMemorySessionService()
    # 用产品本身的指令、工具和回调，只有模型替换成不会联网的假实现。
    agent = root_agent.model_copy(update={"model": model})
    return Runner(agent=agent, app_name=APP_NAME, session_service=service), service, model


async def _send(runner, service, user, session, message, speed="fast"):
    raw, messages = [], []
    async for event in runner.run_async(
        user_id=user,
        session_id=session,
        new_message=types.Content(role="user", parts=[types.Part(text=message)]),
        state_delta={"speed": speed},
        run_config=RunConfig(streaming_mode=StreamingMode.SSE),
    ):
        serialized = event.model_dump(mode="json", by_alias=True, exclude_none=True)
        raw.append(serialized)
        messages.extend(_translate(serialized))
    saved = await service.get_session(app_name=APP_NAME, user_id=user, session_id=session)
    return raw, messages, saved.state


def _texts(messages):
    return [item["text"] for item in messages if item["type"] == "text"]


def _profiles(messages):
    return [item["data"] for item in messages if item["type"] == "profile"]


def test_root_agent_installs_guard_after_loading_and_keeps_speed_callback():
    assert root_agent.before_agent_callback == [
        memory.load_profile_callback,
        handle_scoped_preferences,
    ]
    assert root_agent.before_model_callback is model_config.pick_model_callback


@pytest.mark.asyncio
async def test_stop_edit_food_request_does_not_change_global_preferences(offline_memory, sample_itinerary):
    from app.stop_edit import SCOPE_KEY, PROPOSED_KEY
    storage.save_profile("scoped-food", deepcopy(ORIGINAL))
    runner, service, model = _runner()
    await service.create_session(app_name=APP_NAME, user_id="scoped-food", session_id="editing")
    events = [event async for event in runner.run_async(
        user_id="scoped-food", session_id="editing",
        new_message=types.Content(role="user", parts=[types.Part(text="我不吃辣")]),
        state_delta={SCOPE_KEY: {"base": sample_itinerary, "index": 0}, PROPOSED_KEY: False},
    )]
    assert events and len(model.seen) == 1
    assert "受限单站编辑" in model.seen[0]["instruction"]
    assert storage.get_profile("scoped-food") == ORIGINAL


@pytest.mark.parametrize("speed", ["fast", "fine"])
def test_remember_uses_tool_then_new_sessions_inherit_without_user_leak(offline_memory, monkeypatch, speed):
    storage.save_profile("memory-a", deepcopy(ORIGINAL))
    remember = Mock(wraps=memory.remember_preferences)
    monkeypatch.setattr(memory, "remember_preferences", remember)

    async def run():
        runner, service, model = _runner()
        await service.create_session(app_name=APP_NAME, user_id="memory-a", session_id="first")
        _, messages, state = await _send(runner, service, "memory-a", "first", "我不吃辣", speed=speed)

        assert model.seen == []
        remember.assert_called_once()
        expected = {**ORIGINAL, "food": "芒果过敏；不吃辣"}
        assert remember.call_args.kwargs == {"food": expected["food"]}
        assert _texts(messages) == ["已记住：不吃辣。"]
        assert _profiles(messages)[-1] == expected
        assert state[PROFILE_KEY] == expected
        assert storage.get_profile("memory-a") == expected

        second = await service.create_session(app_name=APP_NAME, user_id="memory-a", session_id="second")
        assert second.state[PROFILE_KEY] == expected
        _, messages, state = await _send(runner, service, "memory-a", "second", "帮我安排下午的行程", speed=speed)
        assert _texts(messages) == ["离线模型收到规划请求。"]
        assert state[PROFILE_KEY] == expected
        assert model.seen[-1]["model"] == f"openai/guard-{speed}"
        assert model.seen[-1]["stream"] is True
        assert str(expected) in model.seen[-1]["instruction"]

        # 换一套空的 ADK 会话存储，仍可从项目临时数据库恢复同一用户的偏好。
        restored_runner, restored_service, _ = _runner(model)
        await restored_service.create_session(app_name=APP_NAME, user_id="memory-a", session_id="restored")
        other_speed = "fine" if speed == "fast" else "fast"
        _, messages, state = await _send(
            restored_runner, restored_service, "memory-a", "restored", "再安排一份轻松行程", speed=other_speed,
        )
        assert state[PROFILE_KEY] == expected
        assert _profiles(messages)[-1] == expected
        assert model.seen[-1]["model"] == f"openai/guard-{other_speed}"
        assert str(expected) in model.seen[-1]["instruction"]

        await service.create_session(app_name=APP_NAME, user_id="memory-b", session_id="another-user")
        _, messages, state = await _send(runner, service, "memory-b", "another-user", "帮我安排下午的行程")
        assert not state.get(PROFILE_KEY)
        assert _profiles(messages) == []
        assert storage.get_profile("memory-b") == {}
        assert "芒果过敏" not in model.seen[-1]["instruction"]
        assert "胶片摄影" not in model.seen[-1]["instruction"]
        assert len(model.seen) == 3
        remember.assert_called_once()

        # 同一次真实 Runner 流程收尾：清空以后，新会话不再继承，模型调用数不增加。
        _, messages, state = await _send(runner, service, "memory-a", "second", "忘掉我的偏好", speed=speed)
        assert _texts(messages) == ["已忘掉你的偏好。"]
        assert _profiles(messages) == [{}]
        assert state[PROFILE_KEY] == {}
        assert storage.get_profile("memory-a") == {}
        after_forget = await service.create_session(app_name=APP_NAME, user_id="memory-a", session_id="after-forget")
        assert not after_forget.state.get(PROFILE_KEY)
        assert len(model.seen) == 3

    asyncio.run(run())


@pytest.mark.parametrize("speed", ["fast", "fine"])
def test_forget_uses_tool_and_clears_current_new_and_restored_sessions(offline_memory, monkeypatch, speed):
    storage.save_profile("memory-a", deepcopy(ORIGINAL))
    storage.save_profile("memory-b", {"food": "花生过敏"})
    forget = Mock(wraps=memory.forget_preferences)
    monkeypatch.setattr(memory, "forget_preferences", forget)

    async def run():
        runner, service, model = _runner()
        await service.create_session(
            app_name=APP_NAME, user_id="memory-a", session_id="first", state={PROFILE_KEY: deepcopy(ORIGINAL)},
        )
        _, messages, state = await _send(runner, service, "memory-a", "first", "忘掉我的偏好", speed=speed)
        assert model.seen == []
        forget.assert_called_once()
        assert _texts(messages) == ["已忘掉你的偏好。"]
        assert _profiles(messages) == [{}]
        assert state[PROFILE_KEY] == {}
        assert storage.get_profile("memory-a") == {}
        assert storage.get_profile("memory-b") == {"food": "花生过敏"}

        second = await service.create_session(app_name=APP_NAME, user_id="memory-a", session_id="second")
        assert not second.state.get(PROFILE_KEY)
        restored_runner, restored_service, _ = _runner(model)
        await restored_service.create_session(app_name=APP_NAME, user_id="memory-a", session_id="restored")
        _, messages, state = await _send(
            restored_runner, restored_service, "memory-a", "restored", "帮我安排下午的行程",
        )
        assert _texts(messages) == ["离线模型收到规划请求。"]
        assert not state.get(PROFILE_KEY)
        assert "芒果过敏" not in model.seen[-1]["instruction"]
        assert "胶片摄影" not in model.seen[-1]["instruction"]
        assert len(model.seen) == 1

    asyncio.run(run())


@pytest.mark.parametrize(("message", "failure"), [
    ("我不吃辣", "这次没能保存偏好，请稍后再试。"),
    ("忘掉我的偏好", "这次没能清空偏好，请稍后再试。"),
])
def test_storage_failure_does_not_emit_false_profile_or_call_model(offline_memory, monkeypatch, message, failure):
    storage.save_profile("memory-a", deepcopy(ORIGINAL))
    save = Mock(side_effect=OSError("离线模拟数据库不可写"))
    monkeypatch.setattr(storage, "save_profile", save)

    async def run():
        runner, service, model = _runner()
        # 先装载原偏好，避免把 load_profile 的合法恢复事件误认为失败操作的新状态。
        await service.create_session(
            app_name=APP_NAME, user_id="memory-a", session_id="first", state={PROFILE_KEY: deepcopy(ORIGINAL)},
        )
        raw, messages, state = await _send(runner, service, "memory-a", "first", message)
        save.assert_called_once()
        assert model.seen == []
        assert _texts(messages) == [failure]
        assert _profiles(messages) == []
        assert all(PROFILE_KEY not in event.get("actions", {}).get("stateDelta", {}) for event in raw)
        assert state[PROFILE_KEY] == ORIGINAL
        assert storage.get_profile("memory-a") == ORIGINAL
        second = await service.create_session(app_name=APP_NAME, user_id="memory-a", session_id="second")
        assert second.state[PROFILE_KEY] == ORIGINAL

    asyncio.run(run())
