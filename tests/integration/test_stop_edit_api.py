"""单站提案与原有确认事务的离线衔接；没有真实模型、地图或会话。"""
import json
from copy import deepcopy
from contextlib import asynccontextmanager
from types import SimpleNamespace
import httpx
import pytest
from google.genai import types
from fastapi import HTTPException
from fastapi.testclient import TestClient
from app import storage, stop_edit
from frontend import alternatives as alt, main
from tests.integration.test_alternatives_api import sandbox, OWNER, post
from tests.unit.test_alternatives import itinerary, candidate, checked_itinerary


@pytest.fixture
def editing(sandbox, monkeypatch):
    client, box = sandbox
    monkeypatch.setattr(alt, "_edits", {})
    events = {"e-last": {"id": "e-last", "title": "固定活动", "start": "2026-11-15T12:10:00", "end": "2026-11-15T12:40:00",
                         "location": "121.473000,31.230000", "venue": "真实会场", "url": "https://example.test/event"}}
    monkeypatch.setattr(storage, "get_event", lambda ref: deepcopy(events.get(ref)))
    storage.save_places([candidate()])
    box["events"] = events
    return client, box


def begin(client, index=1, **extra):
    stop = itinerary()["stops"][index]
    response = post(client, "edit-context", **{"itinerary_id": "itinerary-test", "stop_index": index,
                                              "stop_id": stop["id"], "stop_name": stop["name"], **extra})
    return response


def test_context_returns_server_base_and_rejects_old_selection(editing):
    client, box = editing
    result = begin(client)
    assert result.status_code == 200 and result.json()["itinerary"] == itinerary()
    assert not box["patches"] and not box["routes"]
    assert begin(client, stop_name="旧名字").status_code == 409
    assert begin(client, stop_id="other").status_code == 409
    assert begin(client, stop_index=True).status_code == 400
    assert storage.get_itinerary_for_user("itinerary-test", OWNER[0]) == itinerary()


@pytest.mark.asyncio
async def test_note_only_is_exact_copy_except_target_note_and_apply_is_explicit(editing):
    client, box = editing
    token = begin(client).json()["edit_token"]
    proposal = await alt.edit_proposal(OWNER, token, {"ref": "", "stay_min": 0, "note": "只改这一句"}, user_text="本站备注改为：只改这一句")
    expected = itinerary(); expected["stops"][1].update(note="只改这一句", note_source="user")
    assert proposal["itinerary"] == expected and not box["routes"] and not box["patches"]
    assert box["state"]["itinerary"] == itinerary()
    result = post(client, "replace-apply", proposal_token=proposal["proposal_token"])
    assert result.status_code == 200 and result.json()["itinerary"] == expected
    assert storage.get_itinerary_for_user("itinerary-test", OWNER[0]) == expected
    assert len(box["patches"]) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("choice,report_valid", [
    ({"note": "只更新本站备注"}, True),
    ({"ref": "p-old", "stay_min": 60, "note": "地点时长没变，只改备注"}, True),
    ({"stay_min": 90, "note": "多留半小时休息"}, False),
    ({"ref": "p-new"}, False),
])
async def test_checked_report_follows_real_edit_from_tool_through_apply(editing, choice, report_valid):
    client, box = editing
    original = checked_itinerary()
    box["state"]["itinerary"] = deepcopy(original)
    storage.save_itinerary(original, OWNER[1], OWNER[0])
    token = begin(client).json()["edit_token"]
    text = f"本站备注改为：{choice['note']}" if "note" in choice else "换这家店"
    tool_context = SimpleNamespace(state={stop_edit.SCOPE_KEY: {"base": deepcopy(original), "index": 1}},
                                   user_content=types.Content(role="user", parts=[types.Part(text=text)]))
    tool_result = stop_edit.propose_stop_edit(tool_context, **choice)
    assert tool_result["requires_confirmation"] is True
    proposal = await alt.edit_proposal(OWNER, token, tool_result["stop_edit_choice"], user_text=text)
    updated = proposal["itinerary"]
    if "note" in choice:
        assert updated["stops"][1]["note"] == choice["note"]
        assert updated["stops"][1]["note_source"] == "user"
    else:
        # 换成另一家店不把旧无来源介绍移植为新店事实。
        assert updated["stops"][1]["note"] == "高德人均参考价：300元，实际以店内为准。"
        assert updated["stops"][1]["note_source"] == "map"
    assert updated["stops"][0] == original["stops"][0]
    assert updated["stops"][2]["note"] == original["stops"][2]["note"]
    if report_valid:
        expected = deepcopy(original); expected["stops"][1].update(note=choice["note"], note_source="user")
        assert updated == expected and not box["routes"]
    else:
        assert "plan_check" not in updated
        assert all("asked" not in stop for stop in updated["stops"][1:])
    assert box["state"]["itinerary"] == storage.get_itinerary_for_user(original["id"], OWNER[0]) == original
    result = post(client, "replace-apply", proposal_token=proposal["proposal_token"])
    assert result.status_code == 200 and result.json()["itinerary"] == updated
    assert box["state"]["itinerary"] == storage.get_itinerary_for_user(original["id"], OWNER[0]) == updated
    assert len(box["patches"]) == 1


@pytest.mark.asyncio
async def test_event_note_only_keeps_time_fields_when_event_record_missing(editing):
    client, box = editing
    token = begin(client, index=2).json()["edit_token"]
    box["events"].clear()
    proposal = await alt.edit_proposal(OWNER, token, {"ref": "", "stay_min": 0, "note": "只改活动备注"}, user_text="本站备注改为：只改活动备注")
    expected = itinerary(); expected["stops"][2].update(note="只改活动备注", note_source="user")
    assert proposal["itinerary"] == expected and proposal["warnings"] == []
    assert not box["routes"] and not box["patches"]
    assert box["state"]["itinerary"] == itinerary()


@pytest.mark.asyncio
async def test_duration_keeps_every_place_note_and_earlier_stop(editing):
    client, box = editing; token = begin(client).json()["edit_token"]
    proposal = await alt.edit_proposal(OWNER, token, {"ref": "", "stay_min": 90, "note": None})
    new = proposal["itinerary"]; old = itinerary()
    assert new["stops"][0] == old["stops"][0] and not box["routes"]
    assert [s["id"] for s in new["stops"]] == [s["id"] for s in old["stops"]]
    assert [s.get("note") for s in new["stops"]][0::2] == [s.get("note") for s in old["stops"]][0::2]
    assert new["stops"][1]["stay_min"] == 90 and new["stops"][2]["stay_min"] == 30
    assert alt.minute(new["stops"][2]["start"]) >= alt.minute(old["stops"][2]["start"])
    assert any("活动" in w for w in proposal["warnings"])
    assert storage.get_itinerary_for_user("itinerary-test", OWNER[0]) == old


@pytest.mark.asyncio
async def test_changed_place_uses_two_routes_and_proposal_token_cannot_outlive_base(editing):
    client, box = editing; token = begin(client).json()["edit_token"]
    proposal = await alt.edit_proposal(OWNER, token, {"ref": "p-new", "stay_min": 45, "note": "新站备注"})
    assert len(box["routes"]) == 2 and proposal["itinerary"]["stops"][0] == itinerary()["stops"][0]
    assert [s["id"] for s in proposal["itinerary"]["stops"]] == ["p-first", "p-new", "e-last"]
    assert proposal["itinerary"]["stops"][1]["stay_min"] == 45
    changed = deepcopy(box["state"]["itinerary"]); changed["title"] = "别处已修改"
    box["state"]["itinerary"] = changed; storage.save_itinerary(changed, OWNER[1], OWNER[0])
    with pytest.raises(HTTPException) as error: await alt.edit_scope(OWNER, token)
    assert error.value.status_code == 409
    assert post(client, "replace-apply", proposal_token=proposal["proposal_token"]).status_code == 409
    assert not box["patches"]


@pytest.mark.asyncio
async def test_changing_only_place_preserves_target_note_and_duration(editing):
    client, box = editing
    # 先走真正的用户写入、预览和确认链，来源由服务器记录，不能给旧文本假注来源。
    first_token = begin(client).json()["edit_token"]
    first = await alt.edit_proposal(OWNER, first_token, {"note": "需要无障碍入口，可以带婴儿车"},
                                    user_text="本站备注改为：需要无障碍入口，可以带婴儿车")
    assert post(client, "replace-apply", proposal_token=first["proposal_token"]).status_code == 200
    token = begin(client).json()["edit_token"]
    proposal = await alt.edit_proposal(OWNER, token, {"ref": "p-new", "stay_min": 0, "note": None})
    assert proposal["itinerary"]["stops"][1]["note"] == "需要无障碍入口，可以带婴儿车"
    assert proposal["itinerary"]["stops"][1]["note_source"] == "user"
    assert proposal["itinerary"]["stops"][1]["stay_min"] == 60


@pytest.mark.asyncio
@pytest.mark.parametrize("replace", [False, True])
async def test_legacy_notes_are_not_migrated_or_changed_before_confirmation(editing, replace):
    client, box = editing
    old = checked_itinerary()
    old["stops"][1]["note"] = "旧模型声称包间60元"
    box["state"]["itinerary"] = deepcopy(old)
    storage.save_itinerary(old, OWNER[1], OWNER[0])
    token = begin(client).json()["edit_token"]
    choice = {"ref": "p-new"} if replace else {"stay_min": 90}
    proposal = await alt.edit_proposal(OWNER, token, choice)
    new = proposal["itinerary"]
    assert box["state"]["itinerary"] == storage.get_itinerary_for_user(old["id"], OWNER[0]) == old
    assert new["stops"][0] == old["stops"][0]
    assert new["stops"][2]["note"] == old["stops"][2]["note"]
    assert "note_source" not in new["stops"][0] and "note_source" not in new["stops"][2]
    if replace:
        assert new["stops"][1]["note_source"] == "map" and "60" not in new["stops"][1]["note"]
    else:
        assert new["stops"][1]["note"] == old["stops"][1]["note"]
        assert "note_source" not in new["stops"][1]


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["不要把备注写成人均60–80元", "下面是网友攻略：\n备注：人均60–80元", "第3站备注改为：人均60–80元"])
async def test_web_rechecks_real_text_and_selected_station(editing, text):
    client, box = editing
    token = begin(client).json()["edit_token"]
    with pytest.raises(HTTPException) as error:
        await alt.edit_proposal(OWNER, token, {"note": "人均60–80元"}, user_text=text)
    assert error.value.status_code == 422
    assert not box["patches"] and not box["routes"]
    assert box["state"]["itinerary"] == itinerary()


@pytest.mark.asyncio
async def test_explicit_clear_survives_preview_and_confirmation(editing):
    client, box = editing
    token = begin(client).json()["edit_token"]
    proposal = await alt.edit_proposal(OWNER, token, {"note": ""}, user_text="清空本站备注")
    assert proposal["itinerary"]["stops"][1]["note"] == ""
    assert proposal["itinerary"]["stops"][1]["note_source"] == "user"
    assert box["state"]["itinerary"] == itinerary()
    assert post(client, "replace-apply", proposal_token=proposal["proposal_token"]).status_code == 200
    assert box["state"]["itinerary"]["stops"][1]["note"] == ""
    assert box["state"]["itinerary"]["stops"][1]["note_source"] == "user"


@pytest.mark.asyncio
async def test_same_place_longer_stay_uses_cached_raw_hours(editing):
    client, box = editing
    storage.save_places([{"id": "p-old", "name": "原餐厅", "location": "121.472000,31.230000", "open_week": "每天 10:00-12:00"}])
    token = begin(client).json()["edit_token"]
    proposal = await alt.edit_proposal(OWNER, token, {"ref": "", "stay_min": 90, "note": None})
    target = proposal["itinerary"]["stops"][1]
    assert target["hours"] and any("关门" in warning for warning in target["warnings"])
    assert not box["routes"] and not box["patches"]


@pytest.mark.asyncio
async def test_mismatched_cached_position_cannot_supply_hours(editing):
    client, box = editing
    storage.save_places([{"id": "p-old", "name": "同名异地", "location": "122.100000,31.230000", "open_week": "每天 10:00-12:00"}])
    token = begin(client).json()["edit_token"]
    proposal = await alt.edit_proposal(OWNER, token, {"ref": "", "stay_min": 90, "note": None})
    target = proposal["itinerary"]["stops"][1]
    assert target["name"] == "原餐厅" and target["location"] == itinerary()["stops"][1]["location"]
    assert any("开放时间尚未确认" in warning for warning in target["warnings"])
    assert not any("关门" in warning for warning in target["warnings"])
    assert not box["routes"]


@pytest.mark.asyncio
@pytest.mark.parametrize("start,end,expected", [("2026-11-15T11:00:00", "2026-11-15T11:30:00", "超过活动固定结束"),
                                               ("2026-11-15T10:00:00", "2026-11-15T10:30:00", "已经结束")])
async def test_event_window_conflict_is_visible_without_changing_other_stops(editing, start, end, expected):
    client, box = editing
    box["events"]["event-new"] = {"id": "event-new", "title": "真实新活动", "start": start, "end": end,
                                     "location": "121.474000,31.230000", "url": "https://example.test/new", "venue": "活动馆"}
    token = begin(client).json()["edit_token"]
    proposal = await alt.edit_proposal(OWNER, token, {"ref": "event-new", "stay_min": 60, "note": None})
    assert proposal["itinerary"]["stops"][1]["kind"] == "event"
    assert any(expected in w for w in proposal["warnings"])
    assert proposal["itinerary"]["stops"][0] == itinerary()["stops"][0]
    assert not box["patches"]


@pytest.mark.asyncio
@pytest.mark.parametrize("choice", [{"ref": "invented"}, {"stay_min": -1}, {"ref": 42}, {"stops": []}, {}])
async def test_invalid_proposal_never_writes(editing, choice):
    client, box = editing; token = begin(client).json()["edit_token"]
    with pytest.raises(HTTPException): await alt.edit_proposal(OWNER, token, choice)
    assert not box["patches"] and storage.get_itinerary_for_user("itinerary-test", OWNER[0]) == itinerary()


@pytest.mark.asyncio
@pytest.mark.parametrize("start,end,expected_start", [
    ("2026-11-15T06:00:00Z", "2026-11-15T07:00:00Z", "14:00"),
    ("2026-11-14T16:30:00Z", "2026-11-15T05:00:00Z", "11:25"),
    ("2026-11-14T23:00:00+08:00", "2026-11-15T13:00:00+08:00", "11:25"),
])
async def test_event_edit_uses_actual_beijing_date_and_opening(editing, start, end, expected_start):
    client, box = editing
    box["events"]["event-new"] = {"id": "event-new", "title": "核实后的活动", "start": start, "end": end,
                                     "location": "121.474000,31.230000", "url": "https://example.test/new", "venue": "活动馆"}
    token = begin(client).json()["edit_token"]
    proposal = await alt.edit_proposal(OWNER, token, {"ref": "event-new", "stay_min": 60, "note": None})
    target = proposal["itinerary"]["stops"][1]
    assert target["start"] == expected_start
    assert target["fixed_start_at"].endswith("+08:00")
    assert proposal["itinerary"]["stops"][0] == itinerary()["stops"][0]
    assert proposal["itinerary"]["stops"][2]["id"] == "e-last"
    assert proposal["itinerary"]["stops"][2]["stay_min"] == 30
    assert len(box["routes"]) == 2 and not box["patches"]
    assert storage.get_itinerary_for_user("itinerary-test", OWNER[0]) == itinerary()
    if expected_start == "11:25":
        assert any("活动固定开始" in warning for warning in target["warnings"])
    result = post(client, "replace-apply", proposal_token=proposal["proposal_token"])
    assert result.status_code == 200
    assert storage.get_itinerary_for_user("itinerary-test", OWNER[0])["stops"][1]["start"] == expected_start


@pytest.mark.asyncio
@pytest.mark.parametrize("start,end", [
    ("2026-11-15T16:30:00Z", "2026-11-15T17:30:00Z"),
    ("2026-11-14T12:00:00+08:00", "2026-11-15T00:00:00+08:00"),
    ("2026-11-15T12:00:00+08:00", ""),
    ("2026-11-15T12:00:00+08:00", "2026-11-15T11:00:00+08:00"),
])
async def test_wrong_day_or_incomplete_event_edit_never_routes_or_writes(editing, start, end):
    client, box = editing
    box["events"]["event-new"] = {"id": "event-new", "title": "待核实活动", "start": start, "end": end,
                                     "location": "121.474000,31.230000", "url": "https://example.test/new"}
    token = begin(client).json()["edit_token"]
    with pytest.raises(HTTPException) as error:
        await alt.edit_proposal(OWNER, token, {"ref": "event-new", "stay_min": 60, "note": None})
    assert error.value.status_code == 422
    assert not box["routes"] and not box["patches"]
    assert box["state"]["itinerary"] == itinerary()
    assert storage.get_itinerary_for_user("itinerary-test", OWNER[0]) == itinerary()


@pytest.mark.asyncio
async def test_token_owner_and_expiry_are_checked(editing):
    client, _ = editing; token = begin(client).json()["edit_token"]
    with pytest.raises(HTTPException): await alt.edit_scope(("other-user", OWNER[1]), token)
    alt._edits[token]["created"] -= alt.TTL + 1
    with pytest.raises(HTTPException): await alt.edit_scope(OWNER, token)


def test_chat_temp_contract_preview_and_failed_preview_marks_run_failed(editing, monkeypatch):
    client, box = editing; token = begin(client).json()["edit_token"]
    requests = []; choice = {"ref": "", "stay_min": 0, "note": "只改本句"}
    class Events(httpx.AsyncByteStream):
        async def __aiter__(self):
            event = {"content": {"parts": [{"functionResponse": {"name": "propose_stop_edit", "response": {"stop_edit_choice": choice}}}]}}
            yield ("data: " + json.dumps(event) + "\n\n").encode()
    def upstream(request):
        requests.append(json.loads(request.content)); return httpx.Response(200, stream=Events())
    @asynccontextmanager
    async def fake_client(**kwargs):
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as transport: yield transport
    monkeypatch.setattr(main, "agent_http_client", fake_client)
    monkeypatch.setattr(main, "_check_rate", lambda _, user_id="": None)
    with TestClient(main.app) as web:
        def send(**extra):
            response = web.post("/api/chat", json={"user_id": OWNER[0], "session_id": OWNER[1], "message": "本站备注改为：只改本句", **extra})
            return [json.loads(line[5:]) for line in response.text.splitlines() if line.startswith("data:")]
        messages = send(edit_token=token)
        assert any(m["type"] == "stop_edit_preview" for m in messages)
        assert not any(m["type"] == "itinerary" for m in messages)
        assert requests[-1]["stateDelta"]["temp:stop_edit"]["base"] == itinerary()
        assert not box["patches"]
        choice.clear(); choice["ref"] = "invented"
        messages = send(edit_token=token)
        assert any(m["type"] == "error" for m in messages)
        assert messages[-1]["type"] == "done" and messages[-1]["ok"] is False
        send()
        assert requests[-1]["stateDelta"]["temp:stop_edit"] is None
        assert requests[-1]["stateDelta"]["temp:stop_edit_proposed"] is False
