"""单站工具的程序边界；不调用模型或地图。"""
from copy import deepcopy
from types import SimpleNamespace
import pytest
from app import stop_edit
from app.tools import itinerary as schedules
from tests.unit.test_alternatives import itinerary


def context():
    return SimpleNamespace(state={stop_edit.SCOPE_KEY: {"base": itinerary(), "index": 1, "token": "private-token"}},
                           actions=SimpleNamespace(skip_summarization=False))


@pytest.mark.parametrize("name", ["save_itinerary", "use_guide", "find_along_route", "update_trip_request", "remember_preferences", "forget_preferences", "future_write_tool"])
def test_edit_callback_blocks_every_nonquery_write(name):
    ctx = context(); before = deepcopy(ctx.state)
    result = stop_edit.guard_tool(SimpleNamespace(name=name), {}, ctx)
    assert "error" in result and ctx.state == before


def test_queries_allowed_and_ordinary_messages_unchanged():
    for name in stop_edit.ALLOWED_TOOLS:
        assert stop_edit.guard_tool(SimpleNamespace(name=name), {}, context()) is None
    assert stop_edit.guard_tool(SimpleNamespace(name="save_itinerary"), {}, SimpleNamespace(state={})) is None
    assert stop_edit.instruction({}) == ""


def test_proposal_does_not_write_itinerary_and_stops_after_one(monkeypatch):
    ctx = context(); original = deepcopy(ctx.state[stop_edit.SCOPE_KEY]["base"])
    monkeypatch.setattr(stop_edit.storage, "get_place", lambda ref: {"id": ref})
    result = stop_edit.propose_stop_edit(ctx, "known-poi", 45, "想安静坐一会儿")
    assert result["requires_confirmation"] and result["stop_edit_choice"]["stay_min"] == 45
    assert "itinerary" not in ctx.state and ctx.state[stop_edit.SCOPE_KEY]["base"] == original
    assert "error" in stop_edit.propose_stop_edit(ctx, "known-poi")
    assert stop_edit.after_tool(SimpleNamespace(name="propose_stop_edit"), {}, ctx, result) == result
    assert ctx.actions.skip_summarization is True


@pytest.mark.parametrize("kwargs", [{"ref": 123}, {"ref": "invented"}, {"stay_min": True}, {"stay_min": -1}, {"stay_min": 1441}, {"note": "<bad> https://bad.test"}])
def test_invalid_choice_is_rejected_without_consuming_proposal(monkeypatch, kwargs):
    monkeypatch.setattr(stop_edit.storage, "get_place", lambda _: None)
    monkeypatch.setattr(stop_edit.storage, "get_event", lambda _: None)
    ctx = context()
    assert "error" in stop_edit.propose_stop_edit(ctx, **kwargs)
    assert not ctx.state.get(stop_edit.PROPOSED_KEY)


def test_proposal_outside_edit_mode_does_nothing():
    ctx = SimpleNamespace(state={})
    assert "error" in stop_edit.propose_stop_edit(ctx, note="备注")
    assert ctx.state == {}


@pytest.mark.asyncio
async def test_save_and_commit_reject_before_compute_or_storage(monkeypatch):
    def forbidden(*args, **kwargs): raise AssertionError("不能计算或写入全日行程")
    monkeypatch.setattr(schedules, "compute_itinerary", forbidden)
    monkeypatch.setattr(schedules.storage, "save_itinerary", forbidden)
    ctx = context()
    assert "error" in await schedules.save_itinerary(ctx, "2026-11-15", "10:00", "家", [])
    assert "error" in schedules.commit_itinerary(ctx, itinerary())


@pytest.mark.asyncio
async def test_real_adk_runner_keeps_temp_scope_for_tools_but_not_next_message(guide_database, monkeypatch):
    from google.adk.agents import Agent
    from google.adk.models.base_llm import BaseLlm
    from google.adk.models.llm_response import LlmResponse
    from google.adk.runners import Runner
    from google.adk.sessions import InMemorySessionService
    from google.genai import types
    from app import agent

    class OfflineModel(BaseLlm):
        calls: int = 0
        async def generate_content_async(self, llm_request, stream=False):
            self.calls += 1
            if self.calls == 1:
                parts = [types.Part(function_call=types.FunctionCall(name="update_trip_request", args={"destination": "不该改变全局城市"})),
                         types.Part(function_call=types.FunctionCall(name="propose_stop_edit", args={"note": "本站安静休息"}))]
            elif self.calls == 2:
                parts = [types.Part(function_call=types.FunctionCall(name="update_trip_request", args={"destination": "普通消息允许改城市"}))]
            else:
                parts = [types.Part(text="普通轮完成")]
            yield LlmResponse(content=types.Content(role="model", parts=parts))

    model = OfflineModel(model="offline-test")
    scoped = Agent(name="offline_edit", model=model, instruction=agent.build_instruction,
                   tools=[agent.update_trip_request, stop_edit.propose_stop_edit],
                   before_tool_callback=agent.root_agent.before_tool_callback,
                   after_tool_callback=agent.root_agent.after_tool_callback)
    service = InMemorySessionService()
    await service.create_session(app_name="offline", user_id="test-user", session_id="test-session", state={"itinerary": itinerary()})
    runner = Runner(agent=scoped, app_name="offline", session_service=service)
    first = [e async for e in runner.run_async(user_id="test-user", session_id="test-session",
             new_message=types.Content(role="user", parts=[types.Part(text="本站备注改为：本站安静休息")]),
             state_delta=context().state)]
    responses = [p.function_response.response for e in first for p in ((e.content.parts if e.content else []) or []) if p.function_response]
    assert any("error" in result for result in responses)
    assert any(result.get("stop_edit_choice") for result in responses)
    assert model.calls == 1
    saved = await service.get_session(app_name="offline", user_id="test-user", session_id="test-session")
    assert saved.state["itinerary"] == itinerary() and "trip_request" not in saved.state
    assert stop_edit.SCOPE_KEY not in saved.state
    second = [e async for e in runner.run_async(user_id="test-user", session_id="test-session",
              new_message=types.Content(role="user", parts=[types.Part(text="现在退出编辑，改整天需求")]),
              state_delta={stop_edit.SCOPE_KEY: None, stop_edit.PROPOSED_KEY: False})]
    saved = await service.get_session(app_name="offline", user_id="test-user", session_id="test-session")
    assert saved.state["trip_request"]["destination"] == "普通消息允许改城市"
    assert second and model.calls == 3
