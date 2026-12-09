"""制作台的真实完成事件：结果含义、隐私和旧计数协议。"""

import json

import pytest

from frontend.main import _translate
from frontend.making import tool_result
from frontend.runmeter import RunMeter


def response(name, result, call_id="call-1"):
    return {"name": name, "id": call_id, "response": result}


@pytest.mark.parametrize("name,result,outcome", [
    ("search_places", {"places": [{"name": "地点"}]}, "success"),
    ("find_along_route", {"places": []}, "empty"),
    ("find_events", {"events": [{"id": "x"}], "notes": ["限制"]}, "warning"),
    ("get_weather", {"days": []}, "empty"),
    ("get_weather", {"days": [{"date": "2026-11-15"}]}, "success"),
    ("save_itinerary", {"itinerary_id": "x", "warnings": []}, "success"),
    ("use_guide", {"itinerary_id": "x", "warnings": ["营业冲突"]}, "warning"),
    ("plan_route", {"duration_min": 0}, "success"),
    ("plan_route", {"duration_min": float("nan")}, "warning"),
    ("plan_route", {"duration_min": True}, "warning"),
    ("get_current_time", {"date": "2026-11-15"}, "success"),
    ("update_trip_request", {"trip_request": {}, "missing_key_info": ["日期"]}, "warning"),
    ("remember_preferences", {"remembered": {"饮食": "不辣"}}, "success"),
    ("forget_preferences", {"forgotten": True}, "success"),
    ("forget_preferences", {"forgotten": False}, "warning"),
    ("search_places", {"places": [None]}, "warning"),
    ("search_places", {"error": "API secret"}, "error"),
    ("search_places", {"places": [], "ok": False}, "error"),
    ("save_itinerary", {"closing": "口头说排好了"}, "warning"),
    ("save_itinerary", None, "warning"),
])
def test_completion_describes_actual_result(name, result, outcome):
    event = tool_result(response(name, result))
    assert event["outcome"] == outcome
    assert event["call_id"] == "call-1"
    assert set(event) == {"type", "tool", "call_id", "outcome", "summary"}


def test_private_result_and_arguments_never_enter_summary():
    private = "PRIVATE_SENTINEL_家门牌_密钥_账号"
    raw = response("search_places", {"places": [{"name": private}], "near": private, "warnings": [private]})
    raw["args"] = {"user_id": private}
    encoded = json.dumps(tool_result(raw), ensure_ascii=False)
    assert private not in encoded
    assert "1 个候选地点" in encoded
    assert tool_result(response(private, {"error": private})) is None
    assert tool_result(response("search_places", {}, "not an id\n"))["call_id"] == ""


def test_starts_results_closing_and_metrics_remain_independent():
    meter = RunMeter(clock=lambda: 0)
    start = {"content": {"parts": [{"functionCall": {
        "name": "save_itinerary", "id": "c1", "args": {"start_point": "PRIVATE"},
    }}]}}
    end = {"actions": {"stateDelta": {"itinerary": {"stops": []}}}, "content": {"parts": [
        {"functionResponse": response("save_itinerary", {"itinerary_id": "x", "closing": "排好了"}, "c1")},
        {"text": "内部推理", "thought": True},
    ]}}
    messages = _translate(start) + _translate(end)
    assert [m["type"] for m in messages] == ["status", "itinerary", "tool_result", "text"]
    assert messages[-1] == {"type": "text", "text": "排好了", "partial": False}
    assert "PRIVATE" not in json.dumps(messages)
    for message in messages:
        meter.feed(message)
    assert meter.tool_calls == 1
    assert meter.result()["ok"] is True


def test_empty_response_and_error_never_invent_a_success():
    events = _translate({"content": {"parts": [
        {"functionResponse": response("get_weather", {"error": "private error"}, "a")},
        {"functionResponse": response("get_weather", {"days": []}, "b")},
    ]}})
    assert [m["outcome"] for m in events] == ["error", "empty"]
    assert "private error" not in json.dumps(events)
