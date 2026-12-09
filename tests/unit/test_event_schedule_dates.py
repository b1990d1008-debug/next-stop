"""固定场次从临时活动库到整天排程、快排与日历的日期回归；不访问网络。"""

import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app import finish, storage
from app.calendar_export import build_ics, validate_full_day
from app.tools import events, itinerary


@pytest.fixture
def planner(guide_database, monkeypatch):
    monkeypatch.setattr(storage, "_events_synced", True)
    route = AsyncMock(return_value={"duration_min": 10})
    weather = AsyncMock(return_value={"days": []})
    monkeypatch.setattr(itinerary, "route_between", route)
    monkeypatch.setattr(itinerary, "get_weather", weather)
    monkeypatch.setattr(finish, "speed_models", lambda: {"fast": "offline-fast", "fine": "offline-fine"})

    async def run(start, end, *, date="2026-11-21", departure="13:50", stay=0, start_at=""):
        event = {"id": "offline-event", "title": "离线固定活动", "location": "121.4,31.2",
                 "start": start, "end": end}
        with storage._connect() as connection:
            connection.execute("INSERT OR REPLACE INTO events (id,city,date,data,source_file) VALUES (?,?,?,?,?)",
                               (event["id"], "上海", str(start)[:10], json.dumps(event), "offline"))
        old = {"id": "offline-old", "date": date, "title": "已有行程", "stops": [{"id": "old-stop"}]}
        storage.save_itinerary(old, "offline-session", "offline-user")
        ctx = SimpleNamespace(state={"ui": "web", "speed": "fast", "itinerary": deepcopy(old),
                                     "itinerary_days": {date: old["id"]}},
                              session=SimpleNamespace(id="offline-session", user_id="offline-user"),
                              actions=SimpleNamespace(skip_summarization=False))
        before = deepcopy(ctx.state)
        result = await itinerary.save_itinerary(ctx, date, departure,
            {"name": "离线起点", "location": "121.3,31.2"},
            [{"ref": event["id"], "stay_min": stay, "start_at": start_at}])
        closing = finish.finish_after_save(SimpleNamespace(name="save_itinerary"), {}, ctx, result)
        return event, ctx, before, result, closing

    return run, route, weather


@pytest.mark.asyncio
@pytest.mark.parametrize("date", ["2026-11-20", "2026-11-22"])
async def test_fixed_event_cannot_be_moved_to_another_date_without_warning(planner, date):
    run, route, weather = planner
    _, ctx, before, result, closing = await run("2026-11-21T14:00:00+08:00", "2026-11-21T15:00:00+08:00", date=date)
    assert "error" in result and "没有重合" in result["warnings"][0]
    assert "2026-11-21 14:00" in result["warnings"][0] and date in result["warnings"][0]
    assert ctx.state == before and storage.get_itinerary("offline-old") == before["itinerary"]
    assert closing is None and not ctx.actions.skip_summarization
    route.assert_not_called()
    weather.assert_not_called()


@pytest.mark.asyncio
async def test_event_ending_at_midnight_has_no_overlap_with_next_day(planner):
    run, route, _ = planner
    _, ctx, before, result, _ = await run("2026-11-20T23:00:00+08:00", "2026-11-21T00:00:00+08:00", departure="00:00")
    assert "没有重合" in result["warnings"][0] and ctx.state == before
    route.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("start,end,departure,expected_start,expected_end,utc", [
    ("2026-11-21T06:00:00Z", "2026-11-21T07:00:00Z", "13:50", "14:00", "15:00", "20261121T060000Z"),
    ("2026-11-20T23:00:00Z", "2026-11-21T00:00:00Z", "06:50", "07:00", "08:00", "20261120T230000Z"),
    ("2026-11-21T15:00:00+09:00", "2026-11-21T16:00:00+09:00", "13:50", "14:00", "15:00", "20261121T060000Z"),
    ("2026-11-21T14:00:00", "2026-11-21T15:00:00", "13:50", "14:00", "15:00", "20261121T060000Z"),
])
async def test_source_timezone_is_preserved_through_saved_plan_and_calendar(planner, start, end, departure, expected_start, expected_end, utc):
    run, route, _ = planner
    event, ctx, _, result, closing = await run(start, end, departure=departure)
    assert "error" not in result and result["warnings"] == [] and closing
    saved = ctx.state["itinerary"]
    stop = saved["stops"][0]
    assert (stop["start"], stop["end"], stop["stay_min"]) == (expected_start, expected_end, 60)
    assert storage.get_itinerary(saved["id"]) == saved
    validate_full_day(saved)
    assert "DTSTART:" + utc in build_ics(saved, app_name="下一站")
    source = events.event_as_stop(event)
    assert source["fixed_start_at"].endswith("+08:00") and source["fixed_start"] == expected_start
    route.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("date,departure,start,end,stay,utc,late", [
    ("2026-11-21", "22:50", "23:00", "次日 01:00", 120, "20261121T150000Z", False),
    ("2026-11-22", "00:00", "00:10", "01:00", 50, "20261121T161000Z", True),
])
async def test_true_overnight_event_keeps_actual_intersection_with_plan_day(planner, date, departure, start, end, stay, utc, late):
    run, _, _ = planner
    _, ctx, _, result, closing = await run("2026-11-21T23:00:00+08:00", "2026-11-22T01:00:00+08:00", date=date, departure=departure)
    assert "error" not in result
    stop = ctx.state["itinerary"]["stops"][0]
    assert (stop["start"], stop["end"], stop["stay_min"]) == (start, end, stay)
    assert bool(result["warnings"]) is late and bool(closing) is not late
    if late:
        assert any("晚 70 分钟" in warning for warning in result["warnings"])
    assert "DTSTART:" + utc in build_ics(ctx.state["itinerary"], app_name="下一站")


@pytest.mark.asyncio
@pytest.mark.parametrize("requested,expected_start,expected_stay,warning", [
    ("13:00", "14:00", 60, "不能提前到 13:00"),
    ("14:30", "14:30", 30, "晚 30 分钟"),
])
async def test_start_at_cannot_change_real_event_opening(planner, requested, expected_start, expected_stay, warning):
    run, _, _ = planner
    _, ctx, _, result, closing = await run("2026-11-21T14:00:00+08:00", "2026-11-21T15:00:00+08:00", departure="12:50", start_at=requested)
    stop = ctx.state["itinerary"]["stops"][0]
    assert (stop["start"], stop["end"], stop["stay_min"]) == (expected_start, "15:00", expected_stay)
    assert any(warning in item for item in result["warnings"]) and closing is None


@pytest.mark.asyncio
async def test_actual_event_keeps_existing_five_minute_lateness_tolerance(planner):
    run, route, _ = planner
    route.return_value = {"duration_min": 15}
    _, ctx, _, result, closing = await run("2026-11-21T14:00:00+08:00", "2026-11-21T15:00:00+08:00")
    assert result["warnings"] == [] and closing
    assert ctx.state["itinerary"]["stops"][0]["start"] == "14:00"


@pytest.mark.asyncio
async def test_multiday_event_does_not_export_the_day_after_tomorrow_as_tomorrow(planner):
    run, route, _ = planner
    _, ctx, before, result, closing = await run("2026-11-21T14:00:00+08:00", "2026-11-23T15:00:00+08:00")
    assert "error" in result and "活动跨越多天" in result["warnings"][0]
    assert ctx.state == before and closing is None
    route.assert_not_called()


@pytest.mark.asyncio
async def test_multiday_event_with_explicit_short_stay_does_not_need_an_invented_end(planner):
    run, _, _ = planner
    _, ctx, _, result, _ = await run("2026-11-21T14:00:00+08:00", "2026-11-23T15:00:00+08:00", stay=60)
    assert "error" not in result and result["warnings"] == []
    assert ctx.state["itinerary"]["stops"][0]["end"] == "15:00"


@pytest.mark.parametrize("value", [None, {}, {"start": "2026-11-21", "end": "2026-11-22"},
    {"start": "2026-11-21T14:00:00Z", "end": "2026-11-21T15:00:00"},
    {"start": "2026-11-21T14:00:00+08:00", "end": "2026-11-21T13:00:00+08:00"}])
def test_shared_event_window_does_not_guess_invalid_source_data(value):
    assert events.event_window(value) is None
