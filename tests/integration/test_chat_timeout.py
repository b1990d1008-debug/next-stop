"""模型太久没回应时，网页后台给的提示不能让人以为是服务器没开。用假的智能体连接，不联网。"""

import json
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient

from frontend import main, session_guard


def _chat(client, **extra) -> list[dict]:
    response = client.post("/api/chat", json={"user_id": "test-user", "session_id": "test-session", "message": "你好", **extra})
    assert response.status_code == 200
    return [json.loads(line[5:]) for line in response.text.splitlines() if line.startswith("data:")]


@pytest.mark.parametrize(
    "error, expected_start",
    [
        (httpx.ReadTimeout("太久没有数据"), "平台太久没有回应"),
        (httpx.ConnectError("连不上"), "连不上智能体服务器（ConnectError）"),
    ],
)
def test_timeout_and_connection_errors_read_differently(monkeypatch, error, expected_start):
    def agent_response(request: httpx.Request) -> httpx.Response:
        raise error

    monkeypatch.setattr(main, "agent_http_client",
                        lambda **kwargs: httpx.AsyncClient(transport=httpx.MockTransport(agent_response), trust_env=False))
    monkeypatch.setattr(main, "_rate", {}, raising=False)
    with TestClient(main.app) as client:
        messages = _chat(client)
    errors = [m for m in messages if m["type"] == "error"]
    assert len(errors) == 1 and errors[0]["text"].startswith(expected_start) and errors[0]["retry"] is True
    assert messages[-1]["type"] == "done" and messages[-1]["ok"] is False


@pytest.fixture
def upstream_events(monkeypatch, guide_database):
    state = {"events": [], "requests": [], "prefix": ""}

    def response(request):
        state["requests"].append(request)
        wire = state["prefix"] + "".join("data: " + json.dumps(event) + "\n\n" for event in state["events"])
        return httpx.Response(200, content=wire.encode())

    monkeypatch.setattr(main, "agent_http_client",
                        lambda **kwargs: httpx.AsyncClient(transport=httpx.MockTransport(response), trust_env=False))
    monkeypatch.setattr(main, "_check_rate", lambda request, user_id="": None)
    monkeypatch.setattr(session_guard, "_busy", set())
    monkeypatch.setattr(session_guard, "_blocked", {})
    with TestClient(main.app) as client:
        yield client, state


@pytest.mark.parametrize("events", [
    [],
    [{"modelVersion": "offline-model", "usageMetadata": {"totalTokenCount": 10}}],
    [{"content": {"parts": [{"text": "内部思考", "thought": True}]}}],
    [{"content": {"parts": [{"text": " \n\t"}]}}],
    [{"content": {"parts": []}}],
], ids=["empty", "metadata", "hidden_thought", "whitespace", "empty_content"])
def test_200_without_displayable_reply_is_retryable_and_releases_lock(upstream_events, events):
    client, state = upstream_events
    state["events"] = events
    state["prefix"] = ": heartbeat\n\ndata: invalid-json\n\n"
    messages = _chat(client)
    errors = [message for message in messages if message["type"] == "error"]
    assert len(errors) == 1 and errors[0]["retry"] is True and "再试一次" in errors[0]["text"]
    assert messages[-1]["type"] == "done" and messages[-1]["ok"] is False
    assert len(state["requests"]) == 1  # 只提示手动重试，没有新增自动请求。
    assert not session_guard._busy


@pytest.mark.parametrize("field", ["error", "errorMessage", "errorCode"])
@pytest.mark.parametrize("saved_first", [False, True])
def test_upstream_failure_is_translated_once_and_never_marks_saved_partial_as_success(upstream_events, field, saved_first):
    client, state = upstream_events
    if saved_first:
        state["events"].append({"actions": {"stateDelta": {"itinerary": {"id": "offline-trip", "stops": []}}}})
    state["events"].append({field: "RuntimeError: private upstream detail",
                            "error_details": {"stacktrace": "private stack"}})
    messages = _chat(client)
    errors = [message for message in messages if message["type"] == "error"]
    assert len(errors) == 1 and errors[0]["retry"] is True
    assert "private" not in json.dumps(messages) and "error_details" not in json.dumps(messages)
    assert messages[-1]["type"] == "done" and messages[-1]["ok"] is False
    assert not session_guard._busy


@pytest.mark.parametrize("event, kind", [
    ({"content": {"parts": [{"text": "你准备几点出发？"}]}}, "text"),
    ({"actions": {"stateDelta": {"user:profile": {}}}}, "profile"),
    ({"actions": {"stateDelta": {"trip_request": {"city": "上海"}}}}, "trip_request"),
    ({"actions": {"stateDelta": {"itinerary": {"id": "offline-trip", "stops": []}}}}, "itinerary"),
    ({"content": {"parts": [{"functionResponse": {"name": "check_plan", "response": {
        "error": "清单里有地点需要补正", "draft_id": "offline-plan", "problems": ["第2站没找到"],
        "asked_vs_found": [{"asked": "测试站", "found": "没找到"}],
    }}}]}}, "plan_check"),
], ids=["clarification", "cleared_profile", "request_card", "itinerary", "plan_report"])
def test_displayable_non_chat_results_are_not_misclassified_as_empty(upstream_events, event, kind):
    client, state = upstream_events
    state["events"] = [event]
    messages = _chat(client)
    assert any(message["type"] == kind for message in messages)
    assert not any(message["type"] == "error" for message in messages)
    assert messages[-1]["type"] == "done"
    assert not session_guard._busy


def test_stop_edit_preview_without_text_is_a_delivered_result(upstream_events, monkeypatch):
    client, state = upstream_events
    choice = {"ref": "", "stay_min": 0, "note": "只改备注"}
    state["events"] = [{"content": {"parts": [{"functionResponse": {
        "name": "propose_stop_edit", "response": {"stop_edit_choice": choice},
    }}]}}]
    preview = {"type": "stop_edit_preview", "proposal_token": "offline-proposal", "warnings": []}
    monkeypatch.setattr(main, "edit_scope", AsyncMock(return_value={"stop_index": 0}))
    monkeypatch.setattr(main, "edit_proposal", AsyncMock(return_value=preview))
    messages = _chat(client, edit_token="offline-edit")
    assert preview in messages and not any(message["type"] == "error" for message in messages)
    assert messages[-1]["type"] == "done" and messages[-1]["ok"] is False  # 仅提案，没有保存新行程。
    assert not session_guard._busy
