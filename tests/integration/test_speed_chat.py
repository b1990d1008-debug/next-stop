"""双模式的网页协议和计数检查；智能体响应全部模拟，不调用模型或网络。"""

from contextlib import asynccontextmanager
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from frontend import main


@pytest.fixture
def chat_client(monkeypatch, guide_database):
    monkeypatch.setenv("MODEL_PROVIDER", "contest")
    monkeypatch.setenv("CONTEST_MODEL", "gemini-4-argon")
    monkeypatch.setenv("CONTEST_MODEL_FAST", "gemini-3.8-flash")
    monkeypatch.setenv("SPEED_DEFAULT", "fine")
    monkeypatch.setattr(main, "_check_rate", lambda request, user_id="": None)
    state = {"events": [], "status": 200, "requests": []}

    class Events(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b": heartbeat\n\ndata: invalid-json\n\n"
            for event in state["events"]:
                yield ("data: " + json.dumps(event) + "\n\n").encode()
            if state.get("read_error"):
                raise httpx.ReadError("模拟流中断")

    def agent_response(request):
        state["requests"].append({"url": str(request.url), "payload": json.loads(request.content) if request.content else None})
        if state.get("connect_error"):
            raise httpx.ConnectError("模拟连接失败", request=request)
        if request.method == "GET":
            return httpx.Response(state["status"], json=state["session"])
        return httpx.Response(state["status"], stream=Events())

    @asynccontextmanager
    async def fake_agent_client(**kwargs):
        async with httpx.AsyncClient(transport=httpx.MockTransport(agent_response), trust_env=False) as client:
            yield client

    monkeypatch.setattr(main, "agent_http_client", fake_agent_client)
    with TestClient(main.app) as client:
        yield client, state


def chat(client, **extra):
    response = client.post("/api/chat", json={
        "user_id": "test-speed-user", "session_id": "test-speed-session", "message": "请排一份行程", **extra,
    })
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    return [json.loads(line[5:]) for line in response.text.splitlines() if line.startswith("data:")]


def itinerary_event(stops=None):
    return {"actions": {"stateDelta": {"itinerary": {"id": "test-itinerary", "stops": stops or [{"name": "测试地点"}]}}}}


def tool_event(name, call_id=None):
    call = {"name": name}
    if call_id is not None:
        call["id"] = call_id
    return {"content": {"parts": [{"functionCall": call}]}}


def test_dual_mode_payload_real_model_and_deduplicated_metrics(chat_client):
    client, state = chat_client
    state["events"] = [
        {"modelVersion": "platform-reported-model"},
        tool_event("get_weather", "weather-1"),
        tool_event("search_places", "search-1"),
        tool_event("search_places", "search-1"),
        tool_event("search_places"),
        tool_event("search_places"),
        itinerary_event([{"warnings": ["测试提醒"], "along": {}}, {"along": {"咖啡": [{}, {}], "书店": [{}]}}]),
        {"content": {"parts": [{"text": "排好了"}]}},
    ]

    messages = chat(client, speed="fast")

    payload = state["requests"][0]["payload"]
    assert payload["stateDelta"] == {"speed": "fast", "temp:stop_edit": None, "temp:stop_edit_proposed": False}
    assert payload["newMessage"] == {"role": "user", "parts": [{"text": "请排一份行程"}]}
    assert payload["streaming"] is True
    assert state["requests"][0]["url"].endswith("/run_sse")
    statuses = [m for m in messages if m["type"] == "status"]
    assert statuses[0] == {"type": "status", "text": "查天气", "tool": "get_weather", "call_id": "weather-1"}
    assert len(statuses) == 5
    assert statuses[-1]["call_id"] == ""
    assert [m["text"] for m in messages if m["type"] == "text"] == ["排好了"]
    done = messages[-1]
    assert done["type"] == "done" and done["ok"] is True
    assert done["speed"] == "fast" and done["model"] == "platform-reported-model"
    assert (done["tool_calls"], done["searches"], done["stops"], done["warnings"], done["along"]) == (4, 3, 2, 1, 3)
    assert done["itinerary_seconds"] is not None and done["seconds"] >= done["itinerary_seconds"] >= 0


def test_same_session_can_change_speed_without_changing_message(chat_client):
    client, state = chat_client
    state["events"] = [itinerary_event()]
    for speed in ("fast", "fine", "fast"):
        done = chat(client, speed=speed)[-1]
        assert done["speed"] == speed
        assert done["model"] == {"fast": "gemini-3.8-flash", "fine": "gemini-4-argon"}[speed]
    requests = [r["payload"] for r in state["requests"]]
    assert [p["stateDelta"]["speed"] for p in requests] == ["fast", "fine", "fast"]
    assert len({p["sessionId"] for p in requests}) == 1
    assert len({p["userId"] for p in requests}) == 1


@pytest.mark.parametrize("requested", ["", "unknown"])
def test_invalid_or_missing_speed_uses_configured_default(chat_client, monkeypatch, requested):
    client, state = chat_client
    monkeypatch.setenv("SPEED_DEFAULT", "fast")
    state["events"] = [itinerary_event()]
    done = chat(client, speed=requested)[-1]
    assert state["requests"][0]["payload"]["stateDelta"] == {"speed": "fast", "temp:stop_edit": None, "temp:stop_edit_proposed": False}
    assert done["speed"] == "fast" and done["model"] == "gemini-3.8-flash"


def test_single_mode_leaves_upstream_payload_and_done_without_speed(chat_client, monkeypatch):
    client, state = chat_client
    monkeypatch.setenv("MODEL_PROVIDER", "deepseek")
    state["events"] = [{"modelVersion": "returned-but-not-public"}, itinerary_event()]
    done = chat(client, speed="fast")[-1]
    payload = state["requests"][0]["payload"]
    assert payload["stateDelta"] == {"temp:stop_edit": None, "temp:stop_edit_proposed": False}
    assert "speed" not in payload
    assert "speed" not in done and "model" not in done
    assert done["ok"] is True


@pytest.mark.parametrize("error_path", ["http", "connect", "read", "event"])
def test_errors_are_counted_and_always_finish_with_failed_done(chat_client, error_path):
    client, state = chat_client
    state["events"] = [itinerary_event()]
    if error_path == "http":
        state["status"] = 503
    elif error_path == "connect":
        state["connect_error"] = True
    elif error_path == "read":
        state["read_error"] = True
    else:
        state["events"].append({"errorMessage": "模拟工具失败"})

    messages = chat(client, speed="fast")

    assert any(m["type"] == "error" for m in messages)
    assert all(m["retry"] is True for m in messages if m["type"] == "error")
    assert messages[-1]["type"] == "done" and messages[-1]["ok"] is False
    assert messages[-1]["speed"] == "fast"


def test_lost_session_preserves_retry_signal_without_done(chat_client):
    client, state = chat_client
    state["status"] = 404
    assert chat(client, speed="fast") == [{"type": "session_lost"}]


def test_no_itinerary_is_not_success(chat_client):
    client, state = chat_client
    state["events"] = [{"content": {"parts": [{"text": "你好"}]}}]
    done = chat(client, speed="fine")[-1]
    assert done["ok"] is False and done["itinerary_seconds"] is None
    assert done["stops"] == 0


def test_config_has_speed_labels_without_loading_model_or_requiring_key(chat_client, monkeypatch):
    client, _ = chat_client
    monkeypatch.delenv("CONTEST_API_KEY", raising=False)
    result = client.get("/api/config").json()
    assert result["speed_default"] == "fine"
    assert result["speeds"] == [
        {"key": "fast", "label": "⚡ 快排", "model": "gemini-3.8-flash", "typical_seconds": None},
        {"key": "fine", "label": "🎯 精排", "model": "gemini-4-argon", "typical_seconds": None},
    ]
    assert "CONTEST_API_KEY" not in result
    monkeypatch.setenv("CONTEST_MODEL_FAST", "gemini-4-argon")
    same_models = client.get("/api/config").json()["speeds"]
    assert [mode["key"] for mode in same_models] == ["fast", "fine"]
    assert all(mode["model"] == "gemini-4-argon" for mode in same_models)


def test_fast_closing_is_streamed_and_restored_after_refresh(chat_client):
    client, state = chat_client
    closing = "行程排好了：测试线，共 1 站。想改哪一站，点卡片上的按钮，或者直接告诉我。"
    saved = itinerary_event()
    saved["content"] = {"parts": [{"functionResponse": {
        "name": "save_itinerary", "response": {"id": "test-itinerary", "closing": closing},
    }}]}
    state["events"] = [saved]
    streamed = chat(client, speed="fast")
    assert [m for m in streamed if m["type"] == "text"] == [{"type": "text", "text": closing, "partial": False}]
    assert streamed[-1]["ok"] is True and streamed[-1]["stops"] == 1
    state["session"] = {
        "events": [
            {"author": "user", "content": {"parts": [{"text": "请排一份行程"}]}},
            {"partial": True, "content": {"parts": [{"text": "尚未完整的回答"}]}},
            saved,
            {"content": {"parts": [{"functionResponse": {"response": {"closing": 123}}}]}},
        ],
        "state": saved["actions"]["stateDelta"],
    }
    response = client.get("/api/session/test-speed-user/test-speed-session")
    assert response.status_code == 200
    assert response.json()["messages"] == [
        {"role": "user", "text": "请排一份行程"},
        {"role": "agent", "text": closing},
    ]
    assert response.json()["itinerary"]["id"] == "test-itinerary"
