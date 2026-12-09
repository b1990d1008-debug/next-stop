"""独立偏好指令的程序保护：临时 SQLite、真实 ADK 状态，不调用模型或服务。"""

from copy import deepcopy
import re
import sqlite3
from unittest.mock import Mock

import pytest
from google.adk.agents.callback_context import CallbackContext
from google.adk.agents.invocation_context import InvocationContext
from google.adk.sessions import InMemorySessionService, Session
from google.genai import types

from app import storage
from app.tools import memory

USER = "offline-memory-user"
APP = "offline_memory_guard"
OLD = {"food": "海鲜过敏；少糖", "interests": ["AI Agent"], "transport": "地铁优先"}


@pytest.fixture(autouse=True)
def temporary_profiles(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "memory.db")


def content(text, role="user"):
    return types.Content(role=role, parts=[types.Part(text=text)])


def context(message, profile=None):
    state = {} if profile is None else {memory.PROFILE_KEY: deepcopy(profile)}
    session = Session(app_name=APP, user_id=USER, id="offline-session", state=state)
    invocation = InvocationContext(
        invocation_id="offline-invocation", session=session,
        session_service=InMemorySessionService(), user_content=message,
    )
    return CallbackContext(invocation)


def reply_text(reply):
    assert isinstance(reply, types.Content)
    assert reply.role == "model"
    return "".join(part.text or "" for part in reply.parts or [])


@pytest.mark.parametrize("message", [
    "我不吃辣", "我不能吃辣", "我吃不了辣", "请记住我不吃辣", "记住我不吃辣",
    "请记住：我不吃辣", "记住：我不吃辣", "请记住:我不吃辣", "记住:我不吃辣",
    " \t我不吃辣！！。.\n",
])
def test_independent_food_instruction_is_saved(message):
    ctx = context(content(message))
    reply = memory.handle_preference_message(ctx)
    assert reply_text(reply) == "已记住：不吃辣。"
    assert ctx.state[memory.PROFILE_KEY] == storage.get_profile(USER) == {"food": "不吃辣"}
    assert ctx.actions.state_delta[memory.PROFILE_KEY] == {"food": "不吃辣"}


def test_other_food_restrictions_and_preferences_survive_repeated_instruction():
    storage.save_profile(USER, OLD)
    ctx = context(content("我不吃辣"), OLD)
    expected = {**OLD, "food": OLD["food"] + "；不吃辣"}
    for _ in range(2):
        assert reply_text(memory.handle_preference_message(ctx)) == "已记住：不吃辣。"
        assert ctx.state[memory.PROFILE_KEY] == storage.get_profile(USER) == expected
    assert OLD["food"] == "海鲜过敏；少糖"


@pytest.mark.parametrize("old_food", ["不吃辣", "海鲜过敏；不吃辣", "不吃辣，少糖", "海鲜过敏、 不吃辣", "少糖;不吃辣", "少糖,不吃辣", "不吃辣\n少糖"])
def test_existing_complete_food_item_is_not_duplicated(old_food):
    profile = {**OLD, "food": old_food}
    storage.save_profile(USER, profile)
    ctx = context(content("我不吃辣"), profile)
    assert reply_text(memory.handle_preference_message(ctx)) == "已记住：不吃辣。"
    assert ctx.state[memory.PROFILE_KEY] == storage.get_profile(USER) == profile


def test_substring_in_old_food_is_not_mistaken_for_a_saved_item():
    profile = {**OLD, "food": "不是不吃辣"}
    storage.save_profile(USER, profile)
    ctx = context(content("我不吃辣"), profile)
    assert reply_text(memory.handle_preference_message(ctx)) == "已记住：不吃辣。"
    assert ctx.state[memory.PROFILE_KEY] == storage.get_profile(USER) == {**OLD, "food": "不是不吃辣；不吃辣"}


@pytest.mark.parametrize("old_food", [None, ["海鲜过敏"], {"avoid": "辣"}, 123])
def test_invalid_old_food_is_not_overwritten(old_food, monkeypatch):
    profile = {**OLD, "food": old_food}
    storage.save_profile(USER, profile)
    ctx = context(content("我不吃辣"), profile)
    save = Mock(side_effect=AssertionError("不得覆盖无法识别的原偏好"))
    monkeypatch.setattr(storage, "save_profile", save)
    reply = reply_text(memory.handle_preference_message(ctx))
    assert re.search(r"(?:未能|没有|没能|未|没)保存", reply), reply
    assert ctx.state[memory.PROFILE_KEY] == storage.get_profile(USER) == profile
    assert ctx.actions.state_delta == {}
    save.assert_not_called()


@pytest.mark.parametrize("message", [
    "忘掉我的偏好", "忘记我的偏好", "清空我的偏好", "别记我的信息",
    "请忘掉我的偏好", "请忘记我的偏好", "请清空我的偏好", "请别记我的信息",
    "  忘掉我的偏好！。 \n",
])
def test_independent_forget_instruction_clears_all_preferences(message):
    storage.save_profile(USER, OLD)
    ctx = context(content(message), OLD)
    assert reply_text(memory.handle_preference_message(ctx)) == "已忘掉你的偏好。"
    assert ctx.state[memory.PROFILE_KEY] == storage.get_profile(USER) == {}
    assert ctx.actions.state_delta == {memory.PROFILE_KEY: {}}


def test_forgetting_an_empty_profile_is_idempotent():
    ctx = context(content("忘掉我的偏好"))
    for _ in range(2):
        assert reply_text(memory.handle_preference_message(ctx)) == "已忘掉你的偏好。"
        assert ctx.state[memory.PROFILE_KEY] == storage.get_profile(USER) == {}


@pytest.mark.parametrize("message", [
    "朋友说我不吃辣", "他说：我不吃辣", "我说过“我不吃辣”", '"我不吃辣"', "“我不吃辣”",
    "我不吃辣？", "我不吃辣?", "不要记住我不吃辣", "今天我不吃辣",
    "我不吃辣，帮我排明天行程", "我不吃辣。帮我排行程", "我 不吃辣", "记住： 我不吃辣",
    "别忘掉我的偏好", "忘掉我的偏好吗", "忘掉我的偏好？", "请不要清空我的偏好",
    '他说“忘掉我的偏好”', "忘掉我的偏好，再帮我排行程", "我不吃辣。？", "",
], ids=[
    "friend-says", "he-says", "quoted-history", "ascii-quote", "chinese-quote",
    "chinese-question", "ascii-question", "do-not-remember", "only-today",
    "plan-tomorrow", "plan-after-period", "internal-space", "space-after-colon",
    "do-not-forget", "forget-question-word", "forget-question-mark", "do-not-clear",
    "quoted-forget", "forget-and-plan", "mixed-question-mark", "empty",
])
def test_ambiguous_or_mixed_messages_are_left_for_the_agent(message, monkeypatch):
    storage.save_profile(USER, OLD)
    ctx = context(content(message), OLD)
    save = Mock(side_effect=AssertionError("非独立指令不得改偏好"))
    monkeypatch.setattr(storage, "save_profile", save)
    assert memory.handle_preference_message(ctx) is None
    assert ctx.state[memory.PROFILE_KEY] == storage.get_profile(USER) == OLD
    assert ctx.actions.state_delta == {}
    save.assert_not_called()


@pytest.mark.parametrize("message", [
    None,
    types.Content(role="user", parts=[]),
    content("我不吃辣", role="model"),
    content("我不吃辣", role=None),
    types.Content(role="user", parts=[types.Part(text="我不吃辣"),
        types.Part(inline_data=types.Blob(mime_type="image/png", data=b"offline-image"))]),
    types.Content(role="user", parts=[types.Part(text="忘掉我的偏好"),
        types.Part(function_call=types.FunctionCall(name="offline_tool", args={}))]),
    types.Content(role="user", parts=[types.Part(text="我不吃辣"), types.Part()]),
    types.Content(role="user", parts=[types.Part(text="我不吃辣", thought=True)]),
])
def test_only_plain_user_text_is_handled(message, monkeypatch):
    storage.save_profile(USER, OLD)
    ctx = context(message, OLD)
    save = Mock(side_effect=AssertionError("非纯文字不得自动改偏好"))
    monkeypatch.setattr(storage, "save_profile", save)
    assert memory.handle_preference_message(ctx) is None
    assert ctx.state[memory.PROFILE_KEY] == storage.get_profile(USER) == OLD
    assert ctx.actions.state_delta == {}
    save.assert_not_called()


def test_multiple_text_parts_form_one_instruction():
    message = types.Content(role="user", parts=[types.Part(text="请记住："), types.Part(text="我不吃辣")])
    ctx = context(message)
    assert reply_text(memory.handle_preference_message(ctx)) == "已记住：不吃辣。"
    assert storage.get_profile(USER) == {"food": "不吃辣"}


@pytest.mark.parametrize("operation", ["remember", "forget"])
def test_tool_database_failure_preserves_state_and_database(operation, monkeypatch):
    storage.save_profile(USER, OLD)
    ctx = context(content("离线工具测试"), OLD)
    save = Mock(side_effect=sqlite3.OperationalError("offline database failure"))
    monkeypatch.setattr(storage, "save_profile", save)
    result = (memory.remember_preferences(ctx, food="不吃辣") if operation == "remember"
              else memory.forget_preferences(ctx))
    assert "error" in result and "forgotten" not in result and "remembered" not in result
    assert ctx.state[memory.PROFILE_KEY] == storage.get_profile(USER) == OLD
    assert ctx.actions.state_delta == {}
    save.assert_called_once()


@pytest.mark.parametrize("message,verb", [("我不吃辣", "保存"), ("忘掉我的偏好", "清空")])
def test_callback_database_failure_reports_failure_without_new_profile(message, verb, monkeypatch):
    storage.save_profile(USER, OLD)
    ctx = context(content(message), OLD)
    save = Mock(side_effect=sqlite3.OperationalError("offline database failure"))
    monkeypatch.setattr(storage, "save_profile", save)
    reply = reply_text(memory.handle_preference_message(ctx))
    assert re.search(r"(?:未能|没有|没能|未|没)" + verb, reply), reply
    assert "已记住" not in reply and "已忘掉" not in reply
    assert ctx.state[memory.PROFILE_KEY] == storage.get_profile(USER) == OLD
    assert ctx.actions.state_delta == {}
    save.assert_called_once()
