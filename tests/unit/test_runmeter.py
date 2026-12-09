"""计数器只使用模拟消息和假时钟，不调用外部服务。"""

from frontend.runmeter import RunMeter


def clock(*values):
    return iter(values).__next__


def test_counts_tools_and_searches():
    meter = RunMeter(clock=clock(0, 0))
    for tool in ("get_weather", "search_places", "search_places"):
        meter.feed({"type": "status", "tool": tool})
    result = meter.result()
    assert result["tool_calls"] == 3
    assert result["searches"] == 2


def test_duplicate_call_id_is_counted_once_but_empty_ids_are_separate():
    meter = RunMeter(clock=clock(0, 0))
    for call_id in ("same-call", "same-call", "", ""):
        meter.feed({"type": "status", "tool": "search_places", "call_id": call_id})
    result = meter.result()
    assert result["tool_calls"] == 3
    assert result["searches"] == 3


def test_records_first_itinerary_seconds_and_total_seconds():
    meter = RunMeter(clock=clock(0, 12.34, 20.0))
    meter.feed({"type": "itinerary", "data": {"stops": [{}]}})
    result = meter.result()
    assert result["itinerary_seconds"] == 12.3
    assert result["seconds"] == 20.0
    assert result["ok"] is True


def test_later_itinerary_updates_counts_without_resetting_first_seconds():
    meter = RunMeter(clock=clock(0, 12.34, 20.0))
    meter.feed({"type": "itinerary", "data": {"stops": [{}]}})
    meter.feed({"type": "itinerary", "data": {"stops": [{}, {}, {}]}})
    result = meter.result()
    assert result["itinerary_seconds"] == 12.3
    assert result["stops"] == 3


def test_counts_stops_warnings_and_along():
    meter = RunMeter(clock=clock(0, 1, 2))
    meter.feed({"type": "itinerary", "data": {"stops": [
        {"warnings": ["提示一", "提示二"]}, {"along": {"咖啡": [{}, {}, {}], "书店": [{}]}},
    ]}})
    result = meter.result()
    assert result["stops"] == 2
    assert result["warnings"] == 2
    assert result["along"] == 4


def test_along_counts_places_across_stops_and_ignores_empty_categories():
    meter = RunMeter(clock=clock(0, 1, 2))
    meter.feed({"type": "itinerary", "data": {"stops": [
        {}, {"along": None}, {"along": {}}, {"along": {"咖啡": []}},
        {"along": {"咖啡": [{}, {}], "书店": [{}]}}, {"along": {"小吃": [{}, {}]}},
    ]}})
    assert meter.result()["along"] == 5


def test_error_marks_even_an_itinerary_as_failed():
    meter = RunMeter(clock=clock(0, 1, 2))
    meter.feed({"type": "itinerary", "data": {"stops": [{}]}})
    meter.feed({"type": "error", "text": "发生错误"})
    assert meter.result()["ok"] is False


def test_no_itinerary_is_not_successful():
    result = RunMeter(clock=clock(0, 2)).result()
    assert result["ok"] is False
    assert result["itinerary_seconds"] is None
    assert result["stops"] == 0


def test_raw_event_uses_platform_reported_model():
    meter = RunMeter(clock=clock(0))
    meter.feed_raw({"modelVersion": "gemini-3.8-flash"})
    assert meter.model == "gemini-3.8-flash"
