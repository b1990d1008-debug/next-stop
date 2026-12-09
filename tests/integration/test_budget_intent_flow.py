"""真实 ADK 回调 → stateDelta → 网页需求卡；离线模型模拟遗漏/写回旧预算。"""

from copy import deepcopy

import pytest
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from pydantic import Field

from app.agent import root_agent
from frontend.main import _translate


APP = "budget_guard_flow"
REVISION = (
    "把这份行程改成人均150元以内，桌游或密室、KTV和晚饭都保留。"
    "超预算优先换最贵的一站；查不到费用请写清楚，实在压不下来就说明超了多少。"
)
DATED_REQUEST = (
    "2026-11-17 13:00 从上海人民广场出发，同学聚会，一共6个人。"
    "想玩桌游或密室、唱KTV、吃一顿晚饭。21:00前结束，地铁和步行，全程人均200元以内，直接排。"
)
OLD = {"destination": "上海", "budget": "人均200元以内", "food": "不吃辣", "interests": ["桌游", "KTV"]}


class _BudgetModel(BaseLlm):
    model: str = "openai/budget-offline"
    replies: list = Field(default_factory=list)
    calls: int = 0

    async def generate_content_async(self, llm_request, stream=False):
        self.calls += 1
        part = self.replies.pop(0) if self.replies else types.Part(text="已收到行程调整。")
        yield LlmResponse(content=types.Content(role="model", parts=[part]))


@pytest.fixture
def isolated_budget(guide_database, monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "contest")
    monkeypatch.setenv("CONTEST_MODEL", "budget-offline")
    monkeypatch.setenv("CONTEST_MODEL_FAST", "budget-offline-fast")


async def _setup(model=None, extra=None):
    service = InMemorySessionService()
    model = model or _BudgetModel()
    agent = root_agent.model_copy(update={"model": model})
    runner = Runner(agent=agent, app_name=APP, session_service=service)
    await service.create_session(
        app_name=APP, user_id="budget-user", session_id="budget-session",
        state={"trip_request": deepcopy(OLD), **(extra or {})},
    )
    return runner, service, model


async def _send(runner, service, message, state_delta=None):
    events, translated = [], []
    async for event in runner.run_async(
        user_id="budget-user", session_id="budget-session",
        new_message=types.Content(role="user", parts=[types.Part(text=message)]),
        state_delta=state_delta or {},
        run_config=RunConfig(streaming_mode=StreamingMode.SSE),
    ):
        serialized = event.model_dump(mode="json", by_alias=True, exclude_none=True)
        events.append(serialized)
        translated.extend(_translate(serialized))
    session = await service.get_session(app_name=APP, user_id="budget-user", session_id="budget-session")
    return events, translated, session.state


@pytest.mark.asyncio
@pytest.mark.parametrize(("message", "limit"), [
    (REVISION, 150), ("全程人均200元以内", 200), (DATED_REQUEST, 200),
    (DATED_REQUEST.replace("2026-11-17 13:00", "2026-11-17\n13:00"), 200),
])
async def test_omitted_model_tool_still_updates_session_and_visible_card(isolated_budget, message, limit):
    runner, service, model = await _setup()
    events, translated, state = await _send(runner, service, message)
    expected = {**OLD, "budget": f"全程人均{limit}元以内"}
    assert state["trip_request"] == expected
    assert any(e.get("actions", {}).get("stateDelta", {}).get("trip_request") == expected for e in events)
    cards = [e["data"] for e in translated if e["type"] == "trip_request"]
    assert cards and cards[-1] == expected
    assert model.calls == 1  # 保护只同步需求，不假装完成排程，也不增加模型调用。


@pytest.mark.asyncio
async def test_old_model_tool_argument_cannot_undo_this_turn_but_next_turn_is_free(isolated_budget):
    model = _BudgetModel(replies=[
        types.Part(function_call=types.FunctionCall(
            name="update_trip_request", args={"budget": "人均200元以内", "transport": "地铁"},
        )),
        types.Part(text="已收到调整。"),
    ])
    runner, service, _ = await _setup(model)
    events, translated, state = await _send(runner, service, REVISION)
    assert state["trip_request"] == {**OLD, "budget": "全程人均150元以内", "transport": "地铁"}
    assert all(item["data"]["budget"] == "全程人均150元以内" for item in translated if item["type"] == "trip_request")
    responses = [
        part["functionResponse"]["response"]
        for event in events for part in event.get("content", {}).get("parts", [])
        if part.get("functionResponse", {}).get("name") == "update_trip_request"
    ]
    assert responses[-1]["trip_request"]["预算"] == "全程人均150元以内"

    model.replies.extend([
        types.Part(function_call=types.FunctionCall(name="update_trip_request", args={"budget": "不限"})),
        types.Part(text="预算已改为不限。"),
    ])
    _, translated, state = await _send(runner, service, "预算不限，其他不变")
    assert state["trip_request"]["budget"] == "不限"
    assert [e["data"] for e in translated if e["type"] == "trip_request"][-1]["budget"] == "不限"


@pytest.mark.asyncio
@pytest.mark.parametrize(("message", "extra"), [
    (REVISION, {"temp:stop_edit": {"base": {"stops": [{"name": "静安寺", "id": "p-offline", "stay_min": 30}]}, "index": 0}}),
    ("清单编号 pl-offline，全程人均150元以内", {}),
    ("攻略编号 ge-offline，全程人均150元以内", {}),
    ("如果天气好，全程人均150元以内", {}),
    ("这家餐厅人均150元以内", {}),
])
async def test_other_scopes_do_not_emit_global_budget_changes(isolated_budget, message, extra):
    runner, service, _ = await _setup(extra=extra)
    events, translated, state = await _send(runner, service, message, state_delta=extra)
    assert state["trip_request"] == OLD
    assert not any(e.get("actions", {}).get("stateDelta", {}).get("trip_request") for e in events)
    assert not any(e["type"] == "trip_request" for e in translated)
