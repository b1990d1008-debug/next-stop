"""M8私有清单入口、会话锁和结果事件；只使用临时数据库及假会话。"""
from datetime import datetime, timedelta
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app import storage
from frontend import main, session_guard


@pytest.fixture
def client(guide_database, monkeypatch):
    monkeypatch.setattr(main, "get_session_state", AsyncMock(return_value={}))
    monkeypatch.setattr(main, "_quotas", {})
    monkeypatch.setattr(main, "_quota_date", "")
    monkeypatch.setattr(session_guard, "_busy", set())
    monkeypatch.setattr(session_guard, "_blocked", {})
    with TestClient(main.app) as web:
        yield web


def submit(client, **changes):
    return client.post("/api/plans", json={
        "user_id": "plan-owner", "session_id": "plan-session", "city": "上海",
        "date": (datetime.now(ZoneInfo("Asia/Shanghai")) + timedelta(days=1)).date().isoformat(),
        "start_time": "10:00", "start_point": "人民广场", "lines": ["上海博物馆", "12:00 人和馆", "外滩"],
        "allow_reorder": False, **changes,
    })


def test_create_preserves_cleaned_private_lines_and_exact_reorder_choice(client):
    result = submit(client, lines=[" 上海博物馆 ", "", "9：30外滩", "  "], allow_reorder=True)
    assert result.status_code == 200 and set(result.json()) == {"draft_id"}
    draft_id = result.json()["draft_id"]
    payload = storage.get_plan_draft_for_owner(draft_id, "plan-owner")
    assert payload["lines"] == ["上海博物馆", "9：30外滩"]
    assert payload["allow_reorder"] is True and payload["start_point"] == "人民广场"
    assert storage.get_plan_draft_for_owner(draft_id, "other-owner") is None
    assert client.get("/api/plans/" + draft_id).status_code == 404


@pytest.mark.parametrize("changes,part", [
    ({"lines": ["外滩"]}, "清单要写 2 到 12 个地方"),
    ({"lines": [" ", ""]}, "清单要写 2 到 12 个地方"),
    ({"lines": ["外滩"] * 13}, "清单要写 2 到 12 个地方"),
    ({"lines": ["外滩", "https://example.com"]}, "清单第 2 行"),
    ({"lines": ["外滩", "长" * 41]}, "清单第 2 行"),
    ({"date": "2000-01-01"}, "不能早于今天"),
    ({"date": "2030-02-30"}, "日期格式不对"),
    ({"date": "20300101"}, "日期格式不对"),
    ({"start_time": "9:00"}, "出发时间格式不对"),
    ({"start_time": "24:00"}, "出发时间格式不对"),
    ({"start_time": "10:60"}, "出发时间格式不对"),
    ({"city": ""}, "城市"),
    ({"start_point": ""}, "出发点"),
])
def test_invalid_draft_is_rejected_before_session_or_write(client, changes, part):
    response = submit(client, **changes)
    assert response.status_code == 422 and part in response.json()["detail"]
    main.get_session_state.assert_not_awaited()
    with storage._connect() as connection:
        assert connection.execute("SELECT count(*) FROM plan_drafts").fetchone()[0] == 0


@pytest.mark.parametrize("value", ["false", 1, None])
def test_reorder_permission_is_a_real_boolean(client, value):
    assert submit(client, allow_reorder=value).status_code == 422
    main.get_session_state.assert_not_awaited()


def test_invalid_identity_and_unavailable_session_cannot_create_draft(client, monkeypatch):
    assert submit(client, user_id="../bad").status_code == 400
    main.get_session_state.assert_not_awaited()
    monkeypatch.setattr(main, "get_session_state", AsyncMock(return_value=None))
    assert submit(client).status_code == 404
    with storage._connect() as connection:
        assert connection.execute("SELECT count(*) FROM plan_drafts").fetchone()[0] == 0


def test_busy_pending_replacement_and_single_stop_scope_are_rejected(client, monkeypatch):
    owner = ("plan-owner", "plan-session")
    session_guard._busy.add(owner)
    assert submit(client).status_code == 409
    main.get_session_state.assert_not_awaited()
    session_guard._busy.clear(); session_guard._blocked[owner] = "pending"
    assert submit(client).status_code == 409
    session_guard._blocked.clear()
    monkeypatch.setattr(main, "get_session_state", AsyncMock(return_value={"temp:stop_edit": {"base": {}}}))
    assert submit(client).status_code == 409
    assert not session_guard._busy


def test_plan_quota_twenty_is_separate_from_publication_quota(client):
    for _ in range(20):
        assert submit(client).status_code == 200
    assert submit(client).status_code == 429
    with storage._connect() as connection:
        assert connection.execute("SELECT count(*) FROM plan_drafts").fetchone()[0] == 20
    assert all(key[1] == "plan" for key in main._quotas)


def test_check_failure_has_own_report_without_fabricated_itinerary_or_private_metadata():
    result = {"error": "有地点没找到", "draft_id": "p1234567", "problems": ["第二站未找到"],
              "asked_vs_found": [{"asked": "离线未知站", "found": "没找到", "address": ""}],
              "owner_user_id": "PRIVATE-OWNER", "session_id": "PRIVATE-SESSION", "payload": {"private": True}}
    messages = main._translate({"content": {"parts": [{"functionResponse": {"name": "check_plan", "response": result}}]}})
    assert [message["type"] for message in messages] == ["tool_result", "plan_check"]
    assert messages[0]["outcome"] == "error"
    assert set(messages[1]["data"]) == {"error", "draft_id", "problems", "asked_vs_found"}
    assert "PRIVATE" not in str(messages)


def test_success_uses_saved_itinerary_event_without_duplicate_report():
    itinerary = {"id": "plan", "plan_check": {"problems": []}}
    messages = main._translate({"actions": {"stateDelta": {"itinerary": itinerary}}, "content": {"parts": [
        {"functionResponse": {"name": "check_plan", "response": {"itinerary_id": "plan", "problems": []}}}
    ]}})
    assert [message["type"] for message in messages] == ["itinerary", "tool_result"]
    assert messages[-1]["outcome"] == "success"


@pytest.mark.parametrize("result,outcome,summary", [
    ({"checking": True, "draft_id": "p1234567"}, "warning", "清单仍在体检"),
    ({"already_checked": True, "itinerary_id": "plan", "problems": []}, "success", "没有重复查询或保存"),
    ({"already_checked": True, "itinerary_id": "plan", "problems": ["闭馆"]}, "warning", "沿用本轮体检结果"),
])
def test_repeated_check_does_not_replace_report_with_failure_or_fake_another_save(result, outcome, summary):
    result["asked_vs_found"] = [{"asked": "PRIVATE-RAW-LINE", "found": "地点"}]
    messages = main._translate({"content": {"parts": [
        {"functionResponse": {"name": "check_plan", "response": result}}
    ]}})
    assert [message["type"] for message in messages] == ["tool_result"]
    assert messages[0]["outcome"] == outcome
    assert summary in messages[0]["summary"]
    assert "PRIVATE" not in str(messages)
