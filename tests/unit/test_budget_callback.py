"""真实 ADK 回调链配假模型/地图结果：候选对照只在本轮辅助，不改变权限。"""

from copy import deepcopy
from unittest.mock import Mock

import pytest
from google.adk.agents import Agent
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.tools import ToolContext
from google.genai import types

from app import agent, budget_candidates, finish, stop_edit
from app.tools import itinerary as schedules


def _plan():
    return {
        "id": "offline-budget-callback", "date": "2026-11-18", "city": "上海",
        "title": "离线回调行程", "start": {"name": "离线起点", "time": "13:00"},
        "end_time": "15:15", "spend_per_person": 120,
        "costs": {"transport": 0, "taxi": 0, "food": 0, "other": 120, "total": 120},
        "stops": [{
            "id": "offline-current", "name": "离线原KTV", "kind": "place", "city": "上海",
            "typecode": "080302", "type_full": "体育休闲服务;娱乐场所;KTV",
            "category": "KTV", "location": "121.401,31.2", "cost_per_person": 120,
            "rating": 4.5, "start": "13:15", "end": "15:15", "stay_min": 120,
            "travel": {"mode": "步行"},
        }],
    }


QUERY = {"keywords": "KTV", "city": "上海", "near": "离线起点", "radius_m": 1000}


def _search_result():
    return {
        "source": "高德地图", "city": "上海",
        "places": [{
            "id": "offline-cheaper", "name": "离线低价KTV", "city": "上海",
            "typecode": "080302", "type_full": "体育休闲服务;娱乐场所;KTV",
            "location": "121.402,31.2", "cost_per_person": 30, "rating": 4.4,
            "open_today": "10:00-22:00", "distance_m": 200,
        }],
    }


class ScriptedModel(BaseLlm):
    """脚本只发工具请求；记录实际收到的结果，不自行制造候选对照。"""

    model: str = "offline-budget-callback-model"
    script: list = []
    seen: list = []
    calls: int = 0

    async def generate_content_async(self, llm_request, stream=False):
        self.seen.append(deepcopy(llm_request.contents))
        assert self.calls < len(self.script), "回调不应产生额外的模型调用"
        step = self.script[self.calls]
        self.calls += 1
        if isinstance(step, str):
            part = types.Part(text=step)
        else:
            part = types.Part(function_call=types.FunctionCall(name=step[0], args=step[1]))
        yield LlmResponse(content=types.Content(role="model", parts=[part]))


def _responses(events, name):
    return [part.function_response.response
            for event in events
            for part in (event.content.parts if event.content else []) or []
            if part.function_response and part.function_response.name == name]


def _last_result_seen(model, name):
    return [part.function_response.response
            for content in model.seen[-1]
            for part in content.parts or []
            if part.function_response and part.function_response.name == name][-1]


@pytest.fixture
def callbacks(guide_database, monkeypatch):
    monkeypatch.setattr(finish, "speed_models", lambda: {"fast": "offline-fast", "fine": "offline-fine"})
    calls = []

    def search_places(keywords: str, city: str, near: str, radius_m: int) -> dict:
        """返回固定离线地点资料，不访问地图。"""
        calls.append("search")
        return _search_result()

    def save_itinerary(tool_context: ToolContext) -> dict:
        """保存固定的已计算离线行程，不调用路线接口。"""
        calls.append("save")
        return schedules.commit_itinerary(tool_context, _plan())

    def use_guide(tool_context: ToolContext) -> dict:
        """照着固定离线攻略保存，以验证同一收尾回调。"""
        calls.append("guide")
        return schedules.commit_itinerary(tool_context, _plan())

    async def create(script, state):
        model = ScriptedModel(script=script)
        wrapped = Agent(
            name="offline_budget_callbacks", model=model, instruction="只执行离线测试脚本。",
            tools=[search_places, save_itinerary, use_guide],
            before_tool_callback=agent.guard_scoped_tool,
            after_tool_callback=agent.finish_scoped_tool,
        )
        service = InMemorySessionService()
        await service.create_session(app_name="offline", user_id="test-user", session_id="test-session", state=state)
        runner = Runner(agent=wrapped, app_name="offline", session_service=service)
        return model, runner, service

    return create, calls


async def _run(runner, text="按离线资料排一天", state_delta=None):
    return [event async for event in runner.run_async(
        user_id="test-user", session_id="test-session",
        new_message=types.Content(role="user", parts=[types.Part(text=text)]),
        state_delta=state_delta,
    )]


@pytest.mark.asyncio
@pytest.mark.parametrize("save_tool", ["save_itinerary", "use_guide"])
async def test_search_candidates_reach_model_after_warned_save_and_expire_next_turn(callbacks, save_tool):
    create, calls = callbacks
    model, runner, service = await create(
        [("search_places", QUERY), (save_tool, {}), "先检查同类低价候选",
         (save_tool, {}), "新一轮没有查询，不冒用旧候选"],
        {"speed": "fast", "ui": "web", "trip_request": {"budget": "全程人均100元以内"}},
    )
    first = await _run(runner)
    result = _responses(first, save_tool)[0]
    assert result["warnings"] and "closing" not in result
    assert result["costs"]["total"] == 120 and result["over_budget"]["diff"] == 20
    known = result["budget_review"]["known_candidates"]
    assert len(known) == 1 and known[0]["id"] == "offline-current"
    assert known[0]["candidates"][0]["id"] == "offline-cheaper"
    assert known[0]["candidates"][0]["reference_price_difference"] == 90
    assert _last_result_seen(model, save_tool)["budget_review"]["known_candidates"] == known
    # 有提醒必须还能回到模型，候选只是参考，不能偷偷把便宜站保存进去。
    assert model.calls == 3
    session = await service.get_session(app_name="offline", user_id="test-user", session_id="test-session")
    assert session.state["itinerary"] == {**_plan(), "over_budget": {"limit": 100, "spend": 120, "diff": 20}}
    assert budget_candidates.KEY not in session.state

    second = await _run(runner, "下一条消息只检查原行程")
    second_result = _responses(second, save_tool)[0]
    assert not second_result["budget_review"].get("known_candidates")
    assert not _last_result_seen(model, save_tool)["budget_review"].get("known_candidates")
    assert model.calls == 5 and calls.count("search") == 1
    session = await service.get_session(app_name="offline", user_id="test-user", session_id="test-session")
    assert budget_candidates.KEY not in session.state


@pytest.mark.asyncio
@pytest.mark.parametrize("save_tool", ["save_itinerary", "use_guide"])
async def test_fast_save_without_warnings_still_closes_without_extra_model_turn(callbacks, save_tool):
    create, _ = callbacks
    model, runner, _ = await create(
        [("search_places", QUERY), (save_tool, {})],
        {"speed": "fast", "ui": "web", "trip_request": {"budget": "全程人均200元以内"}},
    )
    result = _responses(await _run(runner), save_tool)[0]
    assert result["warnings"] == []
    assert result["closing"] == finish.closing_line(_plan())
    assert not result["budget_review"].get("known_candidates")
    assert model.calls == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("scope", ["single_stop", "plan"])
async def test_restricted_flows_do_not_collect_budget_candidates_or_save_whole_day(callbacks, monkeypatch, scope):
    create, calls = callbacks
    remember = Mock(wraps=budget_candidates.remember_search)
    review = Mock(wraps=budget_candidates.with_budget_candidates)
    monkeypatch.setattr(budget_candidates, "remember_search", remember)
    monkeypatch.setattr(budget_candidates, "with_budget_candidates", review)
    original = _plan()
    state = {"speed": "fast", "ui": "web", "itinerary": original,
             "trip_request": {"budget": "全程人均100元以内"}}
    model, runner, service = await create(
        [("search_places", QUERY), ("save_itinerary", {}), "原行程未改变"], state,
    )
    delta = {stop_edit.SCOPE_KEY: {"base": original, "index": 0}} if scope == "single_stop" else None
    text = "只讨论这一站" if scope == "single_stop" else "请体检清单编号 offline-draft"
    events = await _run(runner, text, state_delta=delta)
    assert "error" in _responses(events, "save_itinerary")[0]
    assert "save" not in calls
    assert calls.count("search") == (1 if scope == "single_stop" else 0)
    remember.assert_not_called()
    review.assert_not_called()
    saved = await service.get_session(app_name="offline", user_id="test-user", session_id="test-session")
    assert saved.state["itinerary"] == original
    assert budget_candidates.KEY not in saved.state
    assert model.calls == 3
