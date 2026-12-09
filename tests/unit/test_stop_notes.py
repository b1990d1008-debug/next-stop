"""备注只能来自真实资料或明确的用户手写指令，不调用外部服务。"""
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from google.genai import types

from app import stop_edit
from app.stop_notes import TARGETS_KEY, automatic_note, explicit_user_note
from app.tools import itinerary as schedules


def context(text="", old=None):
    return SimpleNamespace(state={"ui": "web", **({"itinerary": old} if old else {})},
                           session=SimpleNamespace(id="notes-session", user_id="notes-user"),
                           user_content=types.Content(role="user", parts=[types.Part(text=text)]))


@pytest.fixture
def scheduling(monkeypatch):
    place = {"kind": "place", "id": "p1", "name": "地图店", "location": "121.1,31.1"}
    monkeypatch.setattr(schedules, "_resolve_stop", AsyncMock(side_effect=lambda stop, city: {**place, "id": stop.ref}))
    monkeypatch.setattr(schedules, "route_between", AsyncMock(return_value={"duration_min": 10}))
    monkeypatch.setattr(schedules, "get_weather", AsyncMock(return_value={"days": []}))
    monkeypatch.setattr(schedules.storage, "save_itinerary", lambda *a, **k: None)
    return place


async def save(ctx, stops):
    return await schedules.save_itinerary(ctx, "2026-11-17", "10:00", "start", stops)


@pytest.mark.asyncio
async def test_compute_drops_model_prices_packages_and_claimed_source(scheduling):
    result = await schedules.compute_itinerary(date="2026-11-17", start_time="10:00",
        start_point={"name": "起点", "location": "121.0,31.0"}, itinerary_id="notes",
        stops=[{"ref": "p1", "note": "六个人平摊只要60元，还送饮料", "note_source": "user"}])
    assert not result["stops"][0].get("note")
    assert not result["stops"][0].get("note_source")


@pytest.mark.asyncio
async def test_compute_uses_map_reference_without_discount_invention(scheduling):
    scheduling.update(cost_per_person=120, rating=4.6, category="桌游")
    result = await schedules.compute_itinerary(date="2026-11-17", start_time="10:00",
        start_point={"name": "起点", "location": "121.0,31.0"}, itinerary_id="notes",
        stops=[{"ref": "p1", "note": "人均只需60元，带酒免费"}])
    stop = result["stops"][0]
    assert "高德" in stop["note"] and "120" in stop["note"] and "参考" in stop["note"]
    assert "60" not in stop["note"] and "免费" not in stop["note"]
    assert stop["note_source"] == "map"


@pytest.mark.asyncio
async def test_handwritten_note_survives_later_reorder(scheduling, monkeypatch):
    monkeypatch.setattr(schedules.storage, "get_place", lambda ref: {"id": ref, "name": "起点", "location": "121.0,31.0"})
    ctx = context("只把第1站备注改为：到门口先确认开放情况，其他不改。")
    await save(ctx, [{"ref": "p1", "note": "到门口先确认开放情况"}, {"ref": "p2"}])
    original = deepcopy(ctx.state["itinerary"])
    assert original["stops"][0]["note"] == "到门口先确认开放情况"
    assert original["stops"][0]["note_source"] == "user"
    ctx.user_content = types.Content(role="user", parts=[types.Part(text="改成先去第二站")])
    await save(ctx, [{"ref": "p2"}, {"ref": "p1", "note": "模型擅自写的套餐"}])
    assert ctx.state["itinerary"]["stops"][1]["note"] == original["stops"][0]["note"]
    assert ctx.state["itinerary"]["stops"][1]["note_source"] == "user"


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["不要把备注写成人均60–80元", "别人说有包间", "如果便宜就备注：人均60–80元", "攻略说：备注：人均60–80元",
    "下面是网友攻略：\n备注：人均60–80元", "如果还有余钱；本站备注改为：人均60–80元"])
async def test_user_quotes_negation_and_conditions_do_not_authorize_note(scheduling, monkeypatch, text):
    monkeypatch.setattr(schedules.storage, "get_place", lambda ref: {"id": ref, "name": "起点", "location": "121.0,31.0"})
    ctx = context(text)
    await save(ctx, [{"ref": "p1", "note": "人均60–80元"}])
    assert not ctx.state["itinerary"]["stops"][0].get("note")


def test_stop_edit_does_not_accept_model_only_note():
    ctx = context("把本站多留半小时")
    ctx.state[stop_edit.SCOPE_KEY] = {"base": {"stops": [{"id": "p1", "stay_min": 30}]}, "index": 0}
    result = stop_edit.propose_stop_edit(ctx, stay_min=60, note="包间6人平摊不到60元")
    assert result["stop_edit_choice"]["note"] is None


@pytest.mark.parametrize("info,expected", [
    ({"kind": "event", "access": "需会议通行证"}, {"note": "活动资料：需会议通行证", "note_source": "event"}),
    ({"kind": "event", "category": "活动"}, {"note": ""}),
    ({"kind": "place", "cost_per_person": 0}, {"note": "高德人均参考价：0元，实际以店内为准。", "note_source": "map"}),
    ({"kind": "place", "rating": 4.5}, {"note": "高德评分：4.5。", "note_source": "map"}),
    ({"kind": "place", "category": "咖啡厅"}, {"note": "高德分类：咖啡厅。", "note_source": "map"}),
    ({"kind": "place", "cost_per_person": True, "rating": float("nan")}, {"note": ""}),
    ({"kind": "place", "cost_per_person": -1, "rating": 9}, {"note": ""}),
    ({"kind": "place", "note": "免费包间", "tags": "包含免费饮料"}, {"note": ""}),
])
def test_automatic_notes_only_use_supported_real_fields(info, expected):
    before = deepcopy(info)
    assert automatic_note(info) == expected
    assert info.keys() == before.keys()


@pytest.mark.parametrize("text,note,index,expected", [
    ("只把这一站备注改为：到门口先确认开放情况，其他不改。", "到门口先确认开放情况", 2, True),
    ("本站备注改为：「如果下雨就带伞」", "如果下雨就带伞", 0, True),
    ("第3站备注：带水", "带水", 2, True),
    ("第三站备注：带水", "带水", 1, False),
    ("清空第3站备注", "", 2, True),
    ("清空第3站备注", "", 1, False),
    ("不要清空本站备注", "", 1, False),
    ("备注改为：要带伞。", "要带伞。", 1, True),
    ("本站备注改为：带水。", "带水", 1, True),
    ("本站备注改为：带水。", "带水。", 1, True),
    ("本站备注改为：「带水。」。", "带水。", 1, True),
    ("本站备注改为：「带水。」。", "带水", 1, False),
    ("只把这一站备注改为：「带水。」，其他不改。", "带水。", 1, True),
])
def test_explicit_intent_and_selected_station(text, note, index, expected):
    assert explicit_user_note(note, text, index=index) is expected


@pytest.mark.asyncio
async def test_note_station_binds_original_ref_when_model_reorders(scheduling, monkeypatch):
    monkeypatch.setattr(schedules.storage, "get_place", lambda ref: {"id": ref, "name": "起点", "location": "121.0,31.0"})
    old = {"stops": [{"id": "p1", "note": "旧模型套餐"}, {"id": "p2"}]}
    ctx = context("第1站备注改为：带水", old)
    await save(ctx, [{"ref": "p2", "note": "带水"}, {"ref": "p1", "note": "带水"}])
    assert not ctx.state["itinerary"]["stops"][0].get("note")
    assert ctx.state["itinerary"]["stops"][1]["note"] == "带水"
    assert ctx.state["itinerary"]["stops"][1]["note_source"] == "user"
    assert old["stops"][0] == {"id": "p1", "note": "旧模型套餐"}


@pytest.mark.asyncio
async def test_unselected_multi_stop_note_is_not_assigned_to_every_place(scheduling, monkeypatch):
    monkeypatch.setattr(schedules.storage, "get_place", lambda ref: {"id": ref, "name": "起点", "location": "121.0,31.0"})
    ctx = context("本站备注改为：带水")
    result = await save(ctx, [{"ref": "p1", "note": "带水"}, {"ref": "p2", "note": "带水"}])
    assert "第几站" in result["error"]
    assert "itinerary" not in ctx.state


@pytest.mark.asyncio
async def test_explicit_clear_is_retained_without_reviving_automatic_note(scheduling, monkeypatch):
    scheduling.update(cost_per_person=90)
    monkeypatch.setattr(schedules.storage, "get_place", lambda ref: {"id": ref, "name": "起点", "location": "121.0,31.0"})
    ctx = context("清空第1站备注", {"stops": [{"id": "p1", "note": "手写带水", "note_source": "user"}, {"id": "p2"}]})
    await save(ctx, [{"ref": "p1"}, {"ref": "p2"}])
    assert ctx.state["itinerary"]["stops"][0]["note"] == ""
    assert ctx.state["itinerary"]["stops"][0]["note_source"] == "user"
    assert ctx.state["itinerary"]["stops"][1]["note_source"] == "map"
    ctx.user_content = types.Content(role="user", parts=[types.Part(text="换个顺序")])
    await save(ctx, [{"ref": "p2"}, {"ref": "p1", "note": "套餐只要60元"}])
    assert ctx.state["itinerary"]["stops"][1]["note"] == ""


def test_single_stop_scope_rejects_note_addressed_to_another_station():
    ctx = context("第三站备注改为：带水")
    ctx.state[stop_edit.SCOPE_KEY] = {"base": {"stops": [{"id": "p1", "stay_min": 30}]}, "index": 0}
    result = stop_edit.propose_stop_edit(ctx, note="带水")
    assert "error" in result and not ctx.state.get(stop_edit.PROPOSED_KEY)


@pytest.mark.asyncio
@pytest.mark.parametrize("ordinal", [1, 3])
async def test_repeated_place_only_changes_addressed_visit(scheduling, monkeypatch, ordinal):
    monkeypatch.setattr(schedules.storage, "get_place", lambda ref: {"id": ref, "name": "起点", "location": "121.0,31.0"})
    old = {"stops": [{"id": "p1", "note": "进门看展", "note_source": "user"},
                     {"id": "p2"}, {"id": "p1", "note": "离场取包", "note_source": "user"}]}
    ctx = context(f"第{ordinal}站备注改为：确认开门", old)
    result = await save(ctx, [{"ref": "p1", "note": "确认开门"}, {"ref": "p2"}, {"ref": "p1", "note": "确认开门"}])
    assert "error" not in result
    notes = [stop.get("note") for stop in ctx.state["itinerary"]["stops"]]
    assert notes == (["确认开门", None, "离场取包"] if ordinal == 1 else ["进门看展", None, "确认开门"])
    assert old["stops"][0]["note"] == "进门看展" and old["stops"][2]["note"] == "离场取包"


@pytest.mark.asyncio
async def test_model_paraphrase_does_not_save_or_claim_manual_note_done(scheduling, monkeypatch):
    monkeypatch.setattr(schedules.storage, "get_place", lambda ref: {"id": ref, "name": "起点", "location": "121.0,31.0"})
    old = {"stops": [{"id": "p1", "note": "旧记录"}]}
    ctx = context("第1站备注改为：到门口先确认开放情况", old)
    result = await save(ctx, [{"ref": "p1", "note": "这家肯定开放，直接进门"}])
    assert "原文" in result["error"] and ctx.state["itinerary"] == old


@pytest.mark.asyncio
@pytest.mark.parametrize("new_refs", [["p2", "p1"], ["p1", "p2", "p1", "p1"]])
async def test_changed_repeated_visits_with_user_notes_keeps_old_plan(scheduling, new_refs):
    old = {"stops": [{"id": "p1", "note": "上午取票", "note_source": "user"},
                     {"id": "p2"}, {"id": "p1", "note": "下午取行李", "note_source": "user"}]}
    ctx = context("调整重复到访", old)
    result = await save(ctx, [{"ref": ref} for ref in new_refs])
    assert "到访次数" in result["error"] and ctx.state["itinerary"] == old


@pytest.mark.asyncio
async def test_cleared_repeated_visit_notes_do_not_block_later_removal(scheduling, monkeypatch):
    monkeypatch.setattr(schedules.storage, "get_place", lambda ref: {"id": ref, "name": "起点", "location": "121.0,31.0"})
    ctx = context("去掉一次重复站", {"stops": [
        {"id": "p1", "note": "", "note_source": "user"}, {"id": "p2"},
        {"id": "p1", "note": "", "note_source": "user"}]})
    result = await save(ctx, [{"ref": "p2"}, {"ref": "p1"}])
    assert "error" not in result and ctx.state["itinerary"]["stops"][1]["note"] == ""


@pytest.mark.asyncio
async def test_target_identity_stays_fixed_within_turn_and_resets_next_turn(scheduling, monkeypatch):
    monkeypatch.setattr(schedules.storage, "get_place", lambda ref: {"id": ref, "name": "起点", "location": "121.0,31.0"})
    ctx = context("第1站备注改为：带水", {"stops": [{"id": "p1", "note": "旧手写", "note_source": "user"}, {"id": "p2"}]})
    ctx.invocation_id = "turn-1"
    await save(ctx, [{"ref": "p2", "note": "带水"}, {"ref": "p1", "note": "带水"}])
    await save(ctx, [{"ref": "p2", "note": "带水"}, {"ref": "p1", "note": "带水"}])
    assert not ctx.state["itinerary"]["stops"][0].get("note")
    assert ctx.state["itinerary"]["stops"][1]["note"] == "带水"
    assert ctx.state[TARGETS_KEY] == {"invocation_id": "turn-1", "refs": ["p1", "p2"]}
    # 下一条消息的“第1站”就是当前排在第一的p2，旧本轮身份不能泄漏进来。
    ctx.invocation_id = "turn-2"
    ctx.user_content = types.Content(role="user", parts=[types.Part(text="第1站备注改为：带伞")])
    await save(ctx, [{"ref": "p2", "note": "带伞"}, {"ref": "p1", "note": "带伞"}])
    assert [stop["note"] for stop in ctx.state["itinerary"]["stops"]] == ["带伞", "带水"]
    assert ctx.state[TARGETS_KEY] == {"invocation_id": "turn-2", "refs": ["p2", "p1"]}
