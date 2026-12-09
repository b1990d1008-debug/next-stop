"""比一比的接口与真实计数协议；智能体全部模拟，不发模型请求。"""

from contextlib import asynccontextmanager
import json
import re
import sqlite3

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import storage
from frontend import main

PAIR = "d123456789"


@pytest.fixture
def compare_client(guide_database, monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "contest")
    monkeypatch.setenv("CONTEST_MODEL", "gemini-4-argon")
    monkeypatch.setenv("CONTEST_MODEL_FAST", "gemini-3.8-flash")
    state = {"events": [], "status": 200, "requests": [], "rates": 0}

    def check_rate(request, user_id=""):
        state["rates"] += 1
        if state.get("rate_error"):
            raise HTTPException(429, "发得有点快，等一分钟再试")

    class Events(httpx.AsyncByteStream):
        async def __aiter__(self):
            for event in state["events"]:
                yield ("data: " + json.dumps(event) + "\n\n").encode()
            if state.get("read_error"):
                raise httpx.ReadError("模拟流中断")

    def respond(request):
        state["requests"].append({"path": request.url.path, "body": json.loads(request.content)})
        if state.get("connect_error"):
            raise httpx.ConnectError("模拟连接失败", request=request)
        if request.url.path.endswith("/sessions"):
            side = "fast" if "-fast/" in request.url.path else "fine"
            return httpx.Response(state["status"], json={"id": "session-" + side})
        return httpx.Response(state["status"], stream=Events())

    @asynccontextmanager
    async def agent(**kwargs):
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond), trust_env=False) as client:
            yield client

    monkeypatch.setattr(main, "_check_rate", check_rate)
    monkeypatch.setattr(main, "agent_http_client", agent)
    with TestClient(main.app) as client:
        yield client, state


def request_body(**changes):
    return {"user_id": f"duel-{PAIR}-fast", "session_id": "session-fast", "message": "测试私有题目",
            "speed": "fast", "pair_id": PAIR, "prompt_key": "p1", **changes}


def rows():
    with storage._connect() as conn:
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute("SELECT * FROM duel_runs")]


def events(response):
    assert response.status_code == 200
    return [json.loads(line[5:]) for line in response.text.splitlines() if line.startswith("data:")]


def saved_event():
    return {"modelVersion": "platform-reported-model", "actions": {"stateDelta": {
        "itinerary": {"id": "test-plan", "stops": [{"name": "测试站", "warnings": []}]},
    }}}


def test_start_creates_independent_users_with_only_web_state(compare_client):
    client, state = compare_client
    first = client.post("/api/compare/start", json={})
    assert first.status_code == 200
    result = first.json()
    assert re.fullmatch(r"d[0-9A-Za-z_-]{9}", result["pair_id"])
    assert set(result["sides"]) == {"fast", "fine"}
    for speed, side in result["sides"].items():
        assert side == {"user_id": f"duel-{result['pair_id']}-{speed}", "session_id": "session-" + speed}
    assert all(r["body"] == {"state": {"ui": "web"}} for r in state["requests"])
    assert state["rates"] == 1
    second = client.post("/api/compare/start", json={}).json()
    assert result["pair_id"] != second["pair_id"]
    assert rows() == []  # 建会话本身不算成绩


def test_start_requires_dual_mode_and_applies_rate_limit(compare_client, monkeypatch):
    client, state = compare_client
    monkeypatch.delenv("CONTEST_MODEL_FAST")
    response = client.post("/api/compare/start", json={})
    assert response.status_code == 404 and response.json()["detail"] == "没有开启快排 / 精排"
    assert state["requests"] == [] and state["rates"] == 0
    monkeypatch.setenv("CONTEST_MODEL_FAST", "gemini-3.8-flash")
    state["rate_error"] = True
    assert client.post("/api/compare/start", json={}).status_code == 429
    assert state["requests"] == []


@pytest.mark.parametrize("failure", ["connect", "http"])
def test_start_connection_error_is_chinese(compare_client, failure):
    client, state = compare_client
    if failure == "connect":
        state["connect_error"] = True
    else:
        state["status"] = 503
    response = client.post("/api/compare/start", json={})
    assert response.status_code == 502
    assert response.json()["detail"].startswith("连不上智能体服务器：")
    assert rows() == []


@pytest.mark.parametrize("changes", [
    {"pair_id": "bad-id"}, {"pair_id": PAIR + "\n"}, {"pair_id": PAIR + "0"},
    {"user_id": "real-user"}, {"user_id": f"duel-{PAIR}-fine"}, {"user_id": "a/b"},
    {"speed": ""}, {"speed": "quick"},
])
def test_invalid_compare_parameters_rejected_before_model(compare_client, changes):
    client, state = compare_client
    response = client.post("/api/chat", json=request_body(**changes))
    assert response.status_code == 400 and response.json()["detail"] == "比一比的参数不对"
    assert state["requests"] == [] and rows() == []


def test_compare_chat_requires_dual_mode(compare_client, monkeypatch):
    client, state = compare_client
    monkeypatch.setenv("MODEL_PROVIDER", "deepseek")
    response = client.post("/api/chat", json=request_body())
    assert response.status_code == 400 and response.json()["detail"] == "比一比的参数不对"
    assert not state["requests"]


@pytest.mark.parametrize("prompt_key,expected", [("p1", "p1"), ("p2", "p2"), ("p3", "p3"),
                                                 ("custom", "custom"), ("我的题目", "custom")])
def test_finished_run_uses_exact_done_and_only_stores_allowed_fields(compare_client, prompt_key, expected):
    client, state = compare_client
    state["events"] = [saved_event()]
    done = events(client.post("/api/chat", json=request_body(prompt_key=prompt_key)))[-1]
    assert done["type"] == "done" and done["ok"] is True
    assert done["model"] == "platform-reported-model"
    record, = rows()
    assert record["pair_id"] == PAIR and record["prompt_key"] == expected
    assert record["ts"] > 0
    for key in ("ok", "seconds", "itinerary_seconds", "tool_calls", "searches", "stops", "warnings", "along", "model", "speed"):
        assert record[key] == done[key]
    assert set(record) == {"id", "ts", "pair_id", "speed", "model", "prompt_key", "ok", "itinerary_seconds",
                           "seconds", "tool_calls", "searches", "stops", "warnings", "along"}
    assert "测试私有题目" not in json.dumps(record, ensure_ascii=False)
    assert state["requests"][0]["body"]["stateDelta"] == {
        "speed": "fast", "temp:stop_edit": None, "temp:stop_edit_proposed": False,
    }


@pytest.mark.parametrize("failure", ["connect", "http", "read", "event", "no_plan"])
def test_failures_are_saved_as_failed_runs(compare_client, failure):
    client, state = compare_client
    if failure == "connect":
        state["connect_error"] = True
    elif failure == "http":
        state["status"] = 503
    elif failure == "read":
        state["events"] = [saved_event()]
        state["read_error"] = True
    elif failure == "event":
        state["events"] = [saved_event(), {"errorMessage": "模拟上游错误"}]
    done = events(client.post("/api/chat", json=request_body()))[-1]
    record, = rows()
    assert done["ok"] is False and record["ok"] == 0
    assert record["seconds"] == done["seconds"]


def test_session_lost_and_normal_chat_do_not_write_results(compare_client):
    client, state = compare_client
    state["status"] = 404
    assert events(client.post("/api/chat", json=request_body())) == [{"type": "session_lost"}]
    assert rows() == []
    state["status"] = 200
    state["events"] = [saved_event()]
    assert events(client.post("/api/chat", json=request_body(user_id="real-user", pair_id="")))[-1]["ok"]
    assert rows() == []


def test_custom_prompt_is_checked_before_forwarding(compare_client):
    client, state = compare_client
    for message in ("", "字" * 201, "https://example.com"):
        assert client.post("/api/chat", json=request_body(message=message)).status_code == 400
    assert state["requests"] == []
    events(client.post("/api/chat", json=request_body(message="  <测试>\u200b 行程  ")))
    assert state["requests"][0]["body"]["newMessage"]["parts"][0]["text"] == "测试 行程"


@pytest.mark.parametrize("message,expected", [
    pytest.param("2026-11-21 下午1点从人民广场出发，喝咖啡，直接排",
                 "2026-11-21 下午1点从人民广场出发，喝咖啡，直接排", id="iso-date"),
    pytest.param("2028-02-29 从人民广场出发", "2028-02-29 从人民广场出发", id="leap-day"),
    pytest.param("2026-11-21 13:00从人民广场出发", "2026-11-21 13:00从人民广场出发", id="date-and-time"),
    pytest.param("2026-11-21 9点从人民广场出发", "2026-11-21 9点从人民广场出发", id="date-and-chinese-hour"),
    pytest.param("2026-11-21 13时30分出发", "2026-11-21 13时30分出发", id="date-and-chinese-minute"),
    pytest.param("2026/11/20 或 2026-11-21 或 2026-11-22 出发",
                 "2026/11/20 或 2026-11-21 或 2026-11-22 出发", id="mixed-date-formats"),
    pytest.param("  <2026-11-21>\u200b  人民广场\n出发  ",
                 "2026-11-21 人民广场出发", id="keep-cleanup"),
    pytest.param("\ue000 2026-11-21 人民广场出发", "\ue000 2026-11-21 人民广场出发", id="literal-marker"),
    pytest.param("2026-11-21" + "字" * 190, "2026-11-21" + "字" * 190, id="exactly-200"),
])
def test_compare_prompt_accepts_valid_iso_dates_without_changing_them(compare_client, message, expected):
    client, state = compare_client
    response = client.post("/api/chat", json=request_body(message=message, prompt_key="custom"))
    assert response.status_code == 200, response.text
    assert state["requests"][0]["body"]["newMessage"]["parts"][0]["text"] == expected
    record, = rows()
    assert record["prompt_key"] == "custom"
    assert "message" not in record


@pytest.mark.parametrize("message", [
    pytest.param("2026-02-29 从人民广场出发", id="non-leap-day"),
    pytest.param("2026-04-31 从人民广场出发", id="invalid-day"),
    pytest.param("2026-13-21 从人民广场出发", id="invalid-month"),
    pytest.param("0000-11-21 从人民广场出发", id="invalid-year"),
    pytest.param("2026-11-2 从人民广场出发", id="incomplete-day"),
    pytest.param("2026-1-21 从人民广场出发", id="incomplete-month"),
    pytest.param("1382026-11-21", id="prefix-digits"),
    pytest.param("2026-11-21138", id="suffix-digits"),
    pytest.param("138-2026-11-21", id="prefix-digits-with-hyphen"),
    pytest.param("2026-11-21-138", id="suffix-digits-with-hyphen"),
    pytest.param("138 2026-11-21", id="prefix-digits-with-space"),
    pytest.param("1 2026-11-21", id="short-prefix-digits-with-space"),
    pytest.param("2026-11-21 138", id="suffix-digits-with-space"),
    pytest.param("138 2026-11-21 123", id="mixed-number-segments"),
    pytest.param("138< 2026-11-21>", id="separated-prefix-after-cleanup"),
    pytest.param("2026-11-21 138点出发", id="number-suffix-is-not-an-hour"),
    pytest.param("138<2026-11-21>", id="prefix-digits-after-cleanup"),
    pytest.param("2026-11-21\u200b138", id="suffix-digits-after-cleanup"),
    pytest.param("2026-11-21 出发，13812345678", id="date-and-mobile"),
    pytest.param("2026-11-21 出发，1-3-8-1-2-3-4-5-6-7-8", id="date-and-separated-mobile"),
    pytest.param("2026-11-21 出发，https://example.com", id="date-and-url"),
    pytest.param("2026-11-21 出发，加我微信", id="date-and-contact-text"),
    pytest.param("2026-11-21" + "字" * 191, id="over-200"),
])
def test_compare_prompt_date_exception_does_not_bypass_existing_rejections(compare_client, message):
    client, state = compare_client
    response = client.post("/api/chat", json=request_body(message=message, prompt_key="custom"))
    assert response.status_code == 400
    assert state["requests"] == []
    assert state["rates"] == 0
    assert rows() == []


def test_compare_prompt_date_exception_does_not_change_public_text_rules():
    with pytest.raises(ValueError, match="不能留联系方式或链接"):
        main.clean_text("2026-11-21", max_len=200, field="推荐语")


def test_config_and_summary_use_stored_results_without_polluting_footprints(compare_client):
    client, state = compare_client
    for n, seconds in enumerate((18, 20, 25)):
        for speed in ("fast", "fine"):
            storage.add_duel_run({"ts": n, "pair_id": f"d{n:09d}", "speed": speed, "model": "reported-" + speed,
                                  "prompt_key": "p1", "ok": True, "itinerary_seconds": seconds,
                                  "seconds": seconds + 2, "tool_calls": 2, "searches": 1,
                                  "stops": 3, "warnings": 0, "along": 0})
    cfg = client.get("/api/config").json()
    assert all(mode["typical_seconds"] == 20.0 for mode in cfg["speeds"])
    summary = client.get("/api/compare/summary").json()
    assert summary["pairs"] == 3 and summary["fast"]["model"] == "reported-fast"
    assert client.get("/api/trips/real-user").json()["pending"] == []


def test_duel_itineraries_and_preferences_are_separate_from_real_user(compare_client, sample_itinerary):
    client, _ = compare_client
    storage.save_profile("real-user", {"diet": "不吃辣"})
    result = client.post("/api/compare/start", json={}).json()
    for speed, side in result["sides"].items():
        assert not storage.get_profile(side["user_id"])
        itinerary = {**sample_itinerary, "id": "duel-plan-" + speed, "date": "2020-01-01"}
        storage.save_itinerary(itinerary, side["session_id"], side["user_id"])
        assert len(client.get("/api/trips/" + side["user_id"]).json()["pending"]) == 1
    assert client.get("/api/trips/real-user").json()["pending"] == []
    assert storage.get_profile("real-user") == {"diet": "不吃辣"}


def test_compare_page_and_assets_are_local_and_uncached(compare_client):
    client, _ = compare_client
    response = client.get("/compare")
    assert response.status_code == 200 and response.headers["cache-control"] == "no-cache"
    assert "同一个问题，两个大脑" in response.text
    for filename in ("compare.js", "compare.css"):
        response = client.get("/static/" + filename)
        assert response.status_code == 200 and response.headers["cache-control"] == "no-cache"
