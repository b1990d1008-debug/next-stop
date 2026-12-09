"""§14.4 的中文错误与收尾句协议；不连接智能体。"""

import logging

import pytest

from frontend.main import _friendly_error, _translate


@pytest.mark.parametrize("raw", [
    "MidStreamFallbackError: internal detail",
    "APIConnectionError: internal detail",
    "Timeout: internal detail",
    "RateLimit: internal detail",
    "ServiceUnavailable: internal detail",
    "InternalServerError: internal detail",
    "overloaded: internal detail",
])
def test_platform_error_is_chinese_and_retryable(raw):
    result = _friendly_error(raw)
    assert result["type"] == "error" and result["retry"] is True
    assert result["text"].startswith("平台刚才断了一下")
    assert raw not in result["text"]


def test_unknown_error_does_not_leak_details():
    assert _friendly_error("Unexpected English details") == {
        "type": "error", "retry": True, "text": "出了点问题，这次没排完。请再试一次。",
    }


@pytest.mark.parametrize("field", ["errorMessage", "errorCode", "error"])
def test_event_error_is_logged_and_translated(field, caplog):
    raw = "MidStreamFallbackError: platform detail"
    with caplog.at_level(logging.WARNING):
        messages = _translate({field: raw})
    assert messages == [_friendly_error(raw)]
    assert raw in caplog.text


def test_adk_api_error_does_not_forward_details_or_stacktrace():
    messages = _translate({
        "error": "RuntimeError: private upstream detail",
        "error_details": {"error_type": "RuntimeError", "error_message": "private message",
                          "stacktrace": "private server stack"},
    })
    assert messages == [_friendly_error("RuntimeError")]
    assert "private" not in str(messages) and "error_details" not in str(messages)


@pytest.mark.parametrize("response", [{}, {"closing": None}, {"closing": 123}, "invalid", None])
def test_tool_without_string_closing_does_not_add_reply(response):
    messages = _translate({"content": {"parts": [
        {"functionResponse": {"name": "save_itinerary", "response": response}},
    ]}})
    assert [message for message in messages if message["type"] == "text"] == []
    assert messages[0]["type"] == "tool_result"
    assert messages[0]["outcome"] == "warning"


def test_closing_is_emitted_after_itinerary_and_keeps_profile():
    event = {
        "actions": {"stateDelta": {"itinerary": {"stops": [1]}, "user:profile": {"food": "不辣"}}},
        "content": {"parts": [{"functionResponse": {"name": "use_guide", "response": {"closing": "行程排好了"}}}]},
    }
    assert _translate(event) == [
        {"type": "itinerary", "data": {"stops": [1]}},
        {"type": "profile", "data": {"food": "不辣"}},
        {"type": "tool_result", "tool": "use_guide", "call_id": "", "outcome": "warning",
         "summary": "这一步已返回，结果还不能确认"},
        {"type": "text", "text": "行程排好了", "partial": False},
    ]
