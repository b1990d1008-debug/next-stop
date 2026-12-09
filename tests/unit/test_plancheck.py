"""清单体检的离线验收：临时库、假地图资料，不请求模型或高德。"""

import asyncio
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from app import storage, stop_edit, tool_guard
from app.tools import itinerary, plancheck


def message(ctx, text):
    ctx.user_content = SimpleNamespace(parts=[SimpleNamespace(text=text)])


@pytest.mark.parametrize("line,name,time", [
    ("12:00 人和馆", "人和馆", "12:00"), ("9：30外滩", "外滩", "09:30"),
    ("外滩", "外滩", ""), ("25:00 x", "25:00 x", ""), ("2024 咖啡", "2024 咖啡", ""),
    ("0:00 起点", "起点", "00:00"), ("23:59 夜景", "夜景", "23:59"),
    ("12:60 咖啡", "12:60 咖啡", ""), ("123:45 咖啡", "123:45 咖啡", ""),
    ("12:001号店", "12:001号店", ""), ("12:00", "12:00", ""),
    (" 9：30  外滩 ", "外滩", "09:30"),
])
def test_parse_line_preserves_the_exact_asked_text(line, name, time):
    assert plancheck.parse_line(line) == {"asked": line, "name": name, "start_at": time}


def test_best_order_exhaustive_nearest_neighbor_and_stable_tie():
    assert plancheck.best_order("0,0", ["0,3", "0,1", "0,2"]) == [1, 2, 0]
    assert plancheck.best_order("0,0", [f"0,{i}" for i in range(9, 0, -1)]) == list(range(8, -1, -1))
    assert plancheck.best_order("0,0", ["0,1", "0,-1"]) == [0, 1]
    assert plancheck.best_order("0,0", ["0,1"] * 9) == list(range(9))
    assert plancheck.best_order("0,0", []) == []


def test_best_order_precomputes_pairwise_distances_at_eight_stop_boundary(monkeypatch):
    distance = Mock(wraps=plancheck._distance_m)
    monkeypatch.setattr(plancheck, "_distance_m", distance)
    assert plancheck.best_order("0,0", [f"0,{i}" for i in range(8, 0, -1)]) == list(range(7, -1, -1))
    assert distance.call_count == 36


@pytest.mark.parametrize("value", ["nan,31", "121,inf", "181,31", "121,91", "bad", None])
def test_best_order_rejects_unverified_coordinates(value):
    with pytest.raises(ValueError, match="坐标不完整"):
        plancheck.best_order("0,0", [value])


def test_plan_draft_round_trip_owner_isolation_and_collision(guide_database):
    payload = {"lines": ["9：30外滩", "上海博物馆"]}
    storage.save_plan_draft("p-test", "owner-a", payload)
    payload["lines"].append("后来改的")
    assert storage.get_plan_draft("p-test") == {"lines": ["9：30外滩", "上海博物馆"]}
    assert storage.get_plan_draft_for_owner("p-test", "owner-b") is None
    assert storage.get_plan_draft_for_owner("p-test", "") is None
    assert storage.get_plan_draft("not-there") is None
    with pytest.raises(ValueError, match="不能覆盖"):
        storage.save_plan_draft("p-test", "owner-b", {"lines": ["别人的新内容"]})
    storage.save_plan_draft("p-test", "owner-a", {"lines": ["本人更新"]})
    assert storage.get_plan_draft_for_owner("p-test", "owner-a") == {"lines": ["本人更新"]}


@pytest.fixture
def planner(guide_database, monkeypatch):
    monkeypatch.setattr(storage, "_events_synced", True)
    places = {name: {"id": f"poi-{name}", "name": f"{name}真实店", "icon": "☕", "category": "咖啡厅",
                     "location": location, "address": f"{name}地址", "city": "上海"}
              for name, location in (("甲", "0,3"), ("乙", "0,1"), ("丙", "0,2"))}

    async def search(name, **kwargs):
        assert kwargs == {"city": "上海", "limit": 1}
        place = places.get(name)
        if not place:
            return {"places": []}
        storage.save_places([place])
        return {"places": [deepcopy(place)]}

    async def route(a, b, *args):
        duration = abs(float(a["location"].split(",")[1]) - float(b["location"].split(",")[1])) * 10
        return {"duration_min": max(1, duration), "mode": "步行"}

    search_mock, route_mock = AsyncMock(side_effect=search), AsyncMock(side_effect=route)
    monkeypatch.setattr(plancheck, "search_places", search_mock)
    monkeypatch.setattr(plancheck, "resolve_place", AsyncMock(return_value={"name": "真实起点", "location": "0,0"}))
    monkeypatch.setattr(itinerary, "route_between", route_mock)
    monkeypatch.setattr(itinerary, "get_weather", AsyncMock(return_value={"days": []}))
    old = {"id": "old-plan", "date": "2026-11-24", "title": "原行程", "stops": [{"id": "old-stop"}]}
    ctx = SimpleNamespace(state={"ui": "web", "itinerary": deepcopy(old)},
                          session=SimpleNamespace(id="plan-session-001", user_id="owner-a"))
    message(ctx, "体检我的清单（清单编号 p-test）")
    storage.save_itinerary(old, ctx.session.id, ctx.session.user_id)
    draft = {"city": "上海", "date": "2026-11-24", "start_time": "10:00", "start_point": "起点",
             "lines": ["甲", "乙", "丙"], "allow_reorder": False}

    def save(**changes):
        draft.update(changes)
        storage.save_plan_draft("p-test", "owner-a", draft)

    save()
    return SimpleNamespace(ctx=ctx, old=old, draft=draft, save=save, places=places, search=search_mock, route=route_mock)


@pytest.mark.asyncio
async def test_true_compute_keeps_original_order_asked_mapping_and_offers_measured_saving(planner):
    p = planner
    original = deepcopy(p.draft)
    result = await plancheck.check_plan(p.ctx, " p-test ")
    assert "error" not in result and result["problems"] == []
    saved = p.ctx.state["itinerary"]
    assert [s["id"] for s in saved["stops"]] == ["poi-甲", "poi-乙", "poi-丙"]
    assert [s["asked"] for s in saved["stops"]] == ["甲", "乙", "丙"]
    assert result["asked_vs_found"] == [{"asked": x, "found": f"{x}真实店", "address": f"{x}地址"} for x in "甲乙丙"]
    assert result["suggestion"] == {"order": ["乙真实店", "丙真实店", "甲真实店"], "saves_min": 30, "total_travel_min": 30}
    assert saved["plan_check"]["kept_order"] is True
    assert saved["plan_check"]["suggestion"] == result["suggestion"]
    assert storage.get_itinerary(saved["id"]) == saved and storage.get_plan_draft("p-test") == original
    assert p.search.await_count == 3


@pytest.mark.asyncio
@pytest.mark.parametrize("checkbox", [True, False])
async def test_only_authorized_reorder_changes_order_and_keeps_exact_asked_link(planner, checkbox):
    p = planner
    p.save(allow_reorder=checkbox)
    if not checkbox:
        message(p.ctx, "采用省时顺序（清单编号 p-test）")
    result = await plancheck.check_plan(p.ctx, "p-test", use_suggested_order=not checkbox)
    assert "error" not in result and result["suggestion"] is None
    stops = p.ctx.state["itinerary"]["stops"]
    assert [(s["id"], s["asked"]) for s in stops] == [(f"poi-{x}", x) for x in "乙丙甲"]
    assert p.ctx.state["itinerary"]["plan_check"]["kept_order"] is False


@pytest.mark.asyncio
async def test_fixed_time_prevents_checkbox_and_explicit_reorder_and_suggestion(planner, monkeypatch):
    p = planner
    p.save(lines=["甲", "12:00 乙", "丙"], allow_reorder=True)
    message(p.ctx, "采用省时顺序（清单编号 p-test）")
    monkeypatch.setattr(plancheck, "best_order", Mock(side_effect=AssertionError("固定时间不能重排")))
    result = await plancheck.check_plan(p.ctx, "p-test", True)
    assert "error" not in result and result["suggestion"] is None
    stops = p.ctx.state["itinerary"]["stops"]
    assert [s["id"] for s in stops] == ["poi-甲", "poi-乙", "poi-丙"]
    assert stops[1]["asked"] == "12:00 乙" and stops[1]["start"] == "12:00"


@pytest.mark.asyncio
async def test_warnings_report_closed_day_without_removing_or_replacing_the_stop(planner):
    p = planner
    p.save(lines=["甲", "乙"])
    p.places["甲"]["open_week"] = "全年 周一,周三-周日 10:00-18:00开放；周二 全天不开放"
    result = await plancheck.check_plan(p.ctx, "p-test")
    assert "error" not in result and len(result["problems"]) == 1
    assert "第 1 站「甲真实店」" in result["problems"][0]
    assert "不开放" in result["problems"][0] or "不营业" in result["problems"][0]
    assert [s["asked"] for s in p.ctx.state["itinerary"]["stops"]] == ["甲", "乙"]


@pytest.mark.asyncio
async def test_missing_place_reports_every_original_line_without_computing_or_committing(planner, monkeypatch):
    p = planner
    p.save(lines=["甲", "阿斯顿发射点咖啡", "乙"])
    compute = AsyncMock(side_effect=AssertionError("不能给缺失项编时间"))
    monkeypatch.setattr(plancheck, "compute_itinerary", compute)
    before = deepcopy(p.ctx.state)
    result = await plancheck.check_plan(p.ctx, "p-test")
    assert "error" in result and "补正后再排" in result["error"]
    assert [item["asked"] for item in result["asked_vs_found"]] == p.draft["lines"]
    assert [item["found"] for item in result["asked_vs_found"]] == ["甲真实店", "没找到", "乙真实店"]
    assert len(result["problems"]) == 1 and "第 2 站" in result["problems"][0]
    assert result["suggestion"] is None and p.ctx.state == before
    assert storage.get_itinerary("old-plan") == p.old
    compute.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["start", "first_route", "suggested_route", "changed_result"])
async def test_resolution_calculation_or_suggestion_failure_preserves_old_state(planner, monkeypatch, stage):
    p = planner
    if stage == "start":
        monkeypatch.setattr(plancheck, "resolve_place", AsyncMock(side_effect=RuntimeError("offline")))
    elif stage == "first_route":
        p.route.side_effect = RuntimeError("offline")
    elif stage == "suggested_route":
        actual = p.route.side_effect
        async def bad_suggestion(a, b, *args):
            if a["name"] == "真实起点" and b["id"] == "poi-乙":
                raise RuntimeError("offline")
            return await actual(a, b, *args)
        p.route.side_effect = bad_suggestion
    else:
        monkeypatch.setattr(plancheck, "compute_itinerary", AsyncMock(return_value={"stops": [{"id": "different"}]}))
    before = deepcopy(p.ctx.state)
    result = await plancheck.check_plan(p.ctx, "p-test")
    assert "error" in result and p.ctx.state == before
    assert storage.get_itinerary("old-plan") == p.old


@pytest.mark.asyncio
@pytest.mark.parametrize("context", ["other_owner", "missing_identity", "single_stop", "wrong_draft", "no_draft", "denied_adoption"])
async def test_identity_scope_and_consent_rejections_happen_before_search(planner, context):
    p = planner
    kwargs = {}
    if context == "other_owner":
        p.ctx.session.user_id = "owner-b"
    elif context == "missing_identity":
        p.ctx.session = None
    elif context == "single_stop":
        p.ctx.state[stop_edit.SCOPE_KEY] = {"base": {"stops": []}}
    elif context == "wrong_draft":
        message(p.ctx, "体检我的清单（清单编号 p-other）")
    elif context == "no_draft":
        message(p.ctx, "只把第二站多待半小时")
    else:
        message(p.ctx, "不要采用省时顺序（清单编号 p-test）")
        kwargs["use_suggested_order"] = True
    before = deepcopy(p.ctx.state)
    assert "error" in await plancheck.check_plan(p.ctx, "p-test", **kwargs)
    assert p.ctx.state == before
    p.search.assert_not_awaited()


@pytest.mark.asyncio
async def test_duplicate_visits_remain_separate_stops(planner):
    p = planner
    p.save(lines=["甲", "乙", "甲"])
    result = await plancheck.check_plan(p.ctx, "p-test")
    assert "error" not in result
    assert [s["asked"] for s in p.ctx.state["itinerary"]["stops"]] == ["甲", "乙", "甲"]
    assert len(result["asked_vs_found"]) == 3


@pytest.mark.parametrize("tool", ["save_itinerary", "use_guide", "find_along_route", "remember_preferences", "update_trip_request"])
def test_plan_message_guard_denies_mutation_but_does_not_leak_into_ordinary_turn(tool):
    ctx = SimpleNamespace(state={})
    message(ctx, "体检我的清单（清单编号 p-test）")
    assert "error" in tool_guard.guard_plan_tool(SimpleNamespace(name=tool), {}, ctx)
    message(ctx, "帮我换一下咖啡店")
    assert tool_guard.guard_plan_tool(SimpleNamespace(name=tool), {}, ctx) is None


def test_guard_uses_exact_adoption_command_and_matches_the_draft():
    ctx = SimpleNamespace(state={})
    tool = SimpleNamespace(name="check_plan")
    for text in ("不要采用省时顺序（清单编号 p-test）", "体检我的清单（清单编号 p-test）",
                 "采用省时顺序（清单编号 p-other）"):
        message(ctx, text)
        assert "error" in tool_guard.guard_plan_tool(tool, {"draft_id": "p-test", "use_suggested_order": True}, ctx)
    message(ctx, "采用省时顺序（清单编号 p-test）")
    assert tool_guard.guard_plan_tool(tool, {"draft_id": "p-test", "use_suggested_order": True}, ctx) is None


def test_agent_registration_and_single_stop_guard_still_apply():
    from app.agent import INSTRUCTION, guard_scoped_tool, root_agent
    names = [getattr(tool, "__name__", "") for tool in root_agent.tools]
    assert names[names.index("use_guide") + 1] == "check_plan"
    assert "20. 规划控" in INSTRUCTION
    ctx = SimpleNamespace(state={stop_edit.SCOPE_KEY: {"base": {"stops": []}}})
    message(ctx, "体检我的清单（清单编号 p-test）")
    assert "error" in guard_scoped_tool(SimpleNamespace(name="check_plan"), {"draft_id": "p-test"}, ctx)


@pytest.mark.asyncio
@pytest.mark.parametrize("saving", [9, 10, 11])
async def test_saving_suggestion_requires_at_least_ten_real_minutes(planner, monkeypatch, saving):
    real_compute = plancheck.compute_itinerary
    calls = []
    async def measured(**kwargs):
        result = await real_compute(**kwargs)
        calls.append(kwargs)
        result["total_travel_min"] = 60 if len(calls) == 1 else 60 - saving
        return result
    monkeypatch.setattr(plancheck, "compute_itinerary", measured)
    result = await plancheck.check_plan(planner.ctx, "p-test")
    assert len(calls) == 2
    assert bool(result["suggestion"]) is (saving >= 10)
    if result["suggestion"]:
        assert result["suggestion"]["saves_min"] == saving


@pytest.mark.asyncio
async def test_two_places_do_not_trigger_suggestion_computation(planner, monkeypatch):
    planner.save(lines=["甲", "乙"])
    monkeypatch.setattr(plancheck, "best_order", Mock(side_effect=AssertionError("少于三站不建议重排")))
    result = await plancheck.check_plan(planner.ctx, "p-test")
    assert "error" not in result and result["suggestion"] is None and planner.route.await_count == 2


@pytest.mark.asyncio
async def test_real_adk_runner_enforces_plan_scope_and_releases_it_next_turn(planner):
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
                parts = [types.Part(function_call=types.FunctionCall(name="update_trip_request", args={"destination": "不准改"})),
                         types.Part(function_call=types.FunctionCall(name="check_plan", args={"draft_id": "p-test"}))]
            elif self.calls == 2:
                parts = [types.Part(function_call=types.FunctionCall(name="update_trip_request", args={"destination": "北京"}))]
            elif self.calls == 4:
                parts = [types.Part(function_call=types.FunctionCall(name="update_trip_request", args={"destination": "北京"})),
                         types.Part(function_call=types.FunctionCall(name="check_plan", args={"draft_id": "p-test"}))]
            elif self.calls == 6:
                parts = [types.Part(function_call=types.FunctionCall(name="check_plan", args={"draft_id": "p-test", "use_suggested_order": True}))]
            else:
                parts = [types.Part(text="离线测试已结束")]
            yield LlmResponse(content=types.Content(role="model", parts=parts))

    model = OfflineModel(model="offline-test")
    checked = Agent(name="offline_plan", model=model, instruction=agent.build_instruction,
                    tools=[agent.update_trip_request, plancheck.check_plan],
                    before_tool_callback=agent.root_agent.before_tool_callback)
    service = InMemorySessionService()
    await service.create_session(app_name="offline", user_id="owner-a", session_id="plan-session-001", state={"ui": "web"})
    runner = Runner(agent=checked, app_name="offline", session_service=service)
    first = [event async for event in runner.run_async(user_id="owner-a", session_id="plan-session-001",
        new_message=types.Content(role="user", parts=[types.Part(text="体检我的清单（清单编号 p-test）")]))]
    responses = [part.function_response.response for event in first for part in ((event.content.parts if event.content else []) or []) if part.function_response]
    assert sum("error" in result for result in responses) == 2
    assert any(result.get("itinerary_id") for result in responses)
    state = (await service.get_session(app_name="offline", user_id="owner-a", session_id="plan-session-001")).state
    assert "trip_request" not in state and [s["asked"] for s in state["itinerary"]["stops"]] == ["甲", "乙", "丙"]
    assert plancheck.DONE_KEY not in state
    second = [event async for event in runner.run_async(user_id="owner-a", session_id="plan-session-001",
        new_message=types.Content(role="user", parts=[types.Part(text="以后想去北京")]))]
    errors = [part.function_response.response for event in second for part in ((event.content.parts if event.content else []) or [])
              if part.function_response and part.function_response.name == "check_plan"]
    assert len(errors) == 1 and "error" in errors[0]
    assert planner.search.await_count == 3
    state = (await service.get_session(app_name="offline", user_id="owner-a", session_id="plan-session-001")).state
    assert state["trip_request"]["destination"] == "北京" and model.calls == 5
    _ = [event async for event in runner.run_async(user_id="owner-a", session_id="plan-session-001",
        new_message=types.Content(role="user", parts=[types.Part(text="采用省时顺序（清单编号 p-test）")]))]
    state = (await service.get_session(app_name="offline", user_id="owner-a", session_id="plan-session-001")).state
    assert [s["asked"] for s in state["itinerary"]["stops"]] == ["乙", "丙", "甲"]
    assert model.calls == 7 and planner.search.await_count == 6


@pytest.mark.asyncio
async def test_parallel_and_completed_duplicate_calls_do_not_repeat_lookup_or_save(planner, monkeypatch):
    commit = Mock(wraps=plancheck.commit_itinerary)
    monkeypatch.setattr(plancheck, "commit_itinerary", commit)
    results = await asyncio.gather(*(plancheck.check_plan(planner.ctx, "p-test") for _ in range(2)))
    assert sum(bool(result.get("itinerary_id")) for result in results) == 1
    assert sum(bool(result.get("checking")) for result in results) == 1
    assert all("error" not in result for result in results)
    assert planner.search.await_count == 3 and commit.call_count == 1
    first = next(result for result in results if result.get("itinerary_id"))
    before = deepcopy(planner.ctx.state)
    result = await plancheck.check_plan(planner.ctx, "p-test")
    assert result["already_checked"] is True and "error" not in result
    assert "没有重新查询或保存" in result["tip"]
    for key in ("itinerary_id", "problems", "suggestion", "asked_vs_found"):
        assert result[key] == first[key]
    assert planner.search.await_count == 3 and commit.call_count == 1 and planner.ctx.state == before
    result["asked_vs_found"][0]["asked"] = "不能改掉缓存原文"
    first["problems"].append("不能改掉缓存结论")
    again = await plancheck.check_plan(planner.ctx, "p-test")
    assert again["asked_vs_found"][0]["asked"] == "甲" and again["problems"] == []
    assert planner.ctx.state == before and commit.call_count == 1
    assert not plancheck._ACTIVE


@pytest.mark.asyncio
async def test_cancelled_check_releases_inflight_guard_without_writing_plan(planner, monkeypatch):
    started, release = asyncio.Event(), asyncio.Event()
    async def waiting(*args):
        started.set()
        await release.wait()
        return {"name": "真实起点", "location": "0,0"}
    monkeypatch.setattr(plancheck, "resolve_place", waiting)
    before = deepcopy(planner.ctx.state)
    task = asyncio.create_task(plancheck.check_plan(planner.ctx, "p-test"))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not plancheck._ACTIVE and planner.ctx.state == before
    release.set()
    assert "error" not in await plancheck.check_plan(planner.ctx, "p-test")


# ---------- 类别核对（2026-11-16）：写明了类别、地图分类证实跨类时只报告，不排进行程 ----------
CAR = {"id": "poi-car", "name": "阿斯顿·马丁(上海虹桥店)", "typecode": "020000", "type_full": "汽车销售;汽车销售;汽车销售",
       "category": "汽车销售", "address": "吴中路", "location": "0,2", "city": "上海"}
CAFE = {"id": "poi-cafe", "name": "某某咖啡(虹桥天地商场店)", "typecode": "050500", "type_full": "餐饮服务;咖啡厅;咖啡厅",
        "category": "咖啡厅", "address": "申长路虹桥天地商场3层", "location": "0,2", "city": "上海"}


@pytest.mark.asyncio
async def test_category_conflict_is_reported_without_writing_then_recomputed_after_correction(planner, monkeypatch):
    p = planner
    p.places["阿斯顿发射点咖啡"] = deepcopy(CAR)
    p.places["某某咖啡(商场店)"] = deepcopy(CAFE)
    p.save(lines=["甲", "阿斯顿发射点咖啡", "乙"])
    compute = AsyncMock(wraps=plancheck.compute_itinerary)
    monkeypatch.setattr(plancheck, "compute_itinerary", compute)
    before = deepcopy(p.ctx.state)
    result = await plancheck.check_plan(p.ctx, "p-test")
    assert "补正后再排" in result["error"] and "原行程未改变" in result["error"]
    assert [row["asked"] for row in result["asked_vs_found"]] == p.draft["lines"]  # 原文一字不改
    assert [row["found"] for row in result["asked_vs_found"]] == ["甲真实店", "阿斯顿·马丁(上海虹桥店)", "乙真实店"]
    assert len(result["problems"]) == 1
    problem = result["problems"][0]
    assert problem.startswith("第 2 站「阿斯顿发射点咖啡」") and "汽车销售" in problem
    assert "“咖啡”" in problem and "没有排进行程" in problem
    assert result["suggestion"] is None and "itinerary_id" not in result
    assert p.ctx.state == before and storage.get_itinerary("old-plan") == p.old  # 无写入、旧行程不变
    compute.assert_not_awaited()
    p.route.assert_not_awaited()

    # 用户补正那一行后重新提交：正常重算并保存，开在商场里的咖啡店不被误拦
    p.save(lines=["甲", "某某咖啡(商场店)", "乙"])
    fixed = await plancheck.check_plan(p.ctx, "p-test")
    assert "error" not in fixed and fixed["itinerary_id"]
    assert [stop["name"] for stop in p.ctx.state["itinerary"]["stops"]] == ["甲真实店", "某某咖啡(虹桥天地商场店)", "乙真实店"]
    assert not any("对不上" in text for text in fixed["problems"])
    assert compute.await_count >= 1


@pytest.mark.asyncio
async def test_missing_and_conflicting_lines_are_listed_together_in_list_order(planner):
    p = planner
    p.places["汽车咖啡"] = {**deepcopy(CAR), "typecode": "010000", "name": "某某汽车美容",
                        "type_full": "汽车服务;汽车服务相关;汽车服务相关", "category": "汽车服务相关"}
    p.save(lines=["不存在的地方", "甲", "汽车咖啡"])
    before = deepcopy(p.ctx.state)
    result = await plancheck.check_plan(p.ctx, "p-test")
    assert [text[:6] for text in result["problems"]] == ["第 1 站「", "第 3 站「"]
    assert "没找到这个地点" in result["problems"][0] and "对不上" in result["problems"][1]
    assert [row["found"] for row in result["asked_vs_found"]] == ["没找到", "甲真实店", "某某汽车美容"]
    assert p.ctx.state == before and storage.get_itinerary("old-plan") == p.old
    p.route.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("typecode", ["", "abc", "999999"])
async def test_unverifiable_typecode_is_not_blocked_and_not_called_verified(planner, typecode):
    p = planner
    p.places["阿斯顿发射点咖啡"] = {**deepcopy(CAR), "typecode": typecode}
    p.save(lines=["甲", "阿斯顿发射点咖啡"])
    result = await plancheck.check_plan(p.ctx, "p-test")
    # 证实不了就照旧：排进去，并把“你写的 / 实际找到的”对照交给用户确认；结果里不出现“已核实”之类的话
    assert "error" not in result
    assert result["asked_vs_found"][1] == {"asked": "阿斯顿发射点咖啡", "found": "阿斯顿·马丁(上海虹桥店)", "address": "吴中路"}
    assert "核实" not in str(result["problems"]) and "已核实" not in result["tip"]


@pytest.mark.asyncio
async def test_other_owner_cannot_use_the_draft_to_probe_category_reports(planner):
    p = planner
    p.places["阿斯顿发射点咖啡"] = deepcopy(CAR)
    p.save(lines=["甲", "阿斯顿发射点咖啡"])
    p.ctx.session.user_id = "owner-b"
    result = await plancheck.check_plan(p.ctx, "p-test")
    assert result == {"error": "没有这份清单"}
    p.search.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("asked,tags", [
    ("阿斯顿发射点咖啡", "不提供咖啡"),
    ("桌游馆", "桌游已取消"),
])
async def test_negated_category_evidence_preserves_existing_plan(planner, monkeypatch, asked, tags):
    p = planner
    p.places[asked] = {**deepcopy(CAR), "tags": tags}
    p.save(lines=["甲", asked, "乙"])
    compute = AsyncMock(wraps=plancheck.compute_itinerary)
    monkeypatch.setattr(plancheck, "compute_itinerary", compute)
    before = deepcopy(p.ctx.state)
    result = await plancheck.check_plan(p.ctx, "p-test")
    assert "原行程未改变" in result["error"]
    assert result["asked_vs_found"][1]["found"] == CAR["name"]
    assert "汽车销售" in result["problems"][0] and "没有排进行程" in result["problems"][0]
    assert "itinerary_id" not in result and result["suggestion"] is None
    assert p.ctx.state == before and storage.get_itinerary("old-plan") == p.old
    compute.assert_not_awaited()
    p.route.assert_not_awaited()
