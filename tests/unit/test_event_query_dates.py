"""真实临时活动库 → 查询窗口 → 北京时间展示；不访问活动站点或模型。"""

import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from app import storage
from app.tools import events, itinerary


_CACHED_GDG = events._gdg_events


@pytest.fixture
def radar(guide_database, monkeypatch):
    monkeypatch.setattr(storage, "_events_synced", True)
    remote = AsyncMock(return_value=[])
    monkeypatch.setattr(events, "_gdg_events", remote)

    def add(start, end, *, identity="offline-event", city="上海"):
        event = {"id": identity, "title": "离线活动 " + identity, "city": city,
                 "start": start, "end": end, "location": "121.4,31.2"}
        with storage._connect() as connection:
            connection.execute("INSERT INTO events (id,city,date,data,source_file) VALUES (?,?,?,?,?)",
                (identity, city, str(start)[:10], json.dumps(event), "offline"))
        return event

    return add, remote


@pytest.mark.asyncio
@pytest.mark.parametrize("start,end,expected", [
    ("2026-11-21T06:00:00Z", "2026-11-21T07:00:00Z", "14:00-15:00"),
    ("2026-11-21T15:00:00+09:00", "2026-11-21T16:00:00+09:00", "14:00-15:00"),
    ("2026-11-21T14:00:00", "2026-11-21T15:00:00", "14:00-15:00"),
])
async def test_sqlite_query_and_stop_adapter_use_the_same_beijing_time(radar, start, end, expected):
    add, remote = radar
    source = add(start, end)
    result = await events.find_events("2026-11-21", start_time="14:00", end_time="15:00")
    assert result["count"] == 1 and result["events"][0]["time"] == expected
    stored = storage.get_event(result["events"][0]["id"])
    assert stored == source
    stop = events.event_as_stop(stored)
    assert (stop["fixed_start"], stop["fixed_end"]) == ("14:00", "15:00")
    assert "notes" not in result
    remote.assert_awaited_once_with("上海")


@pytest.mark.asyncio
async def test_utc_previous_date_is_found_on_its_real_beijing_day(radar):
    add, _ = radar
    source = add("2026-11-20T23:00:00Z", "2026-11-21T00:00:00Z")
    assert storage.query_events("上海", "2026-11-20") == [source]
    assert storage.query_events("上海", "2026-11-21") == []  # 原API默认语义保留。
    result = await events.find_events("2026-11-21", start_time="07:00", end_time="08:00")
    assert result["events"][0]["time"] == "07:00-08:00"
    assert (await events.find_events("2026-11-20"))["count"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("day,start,end,expected", [
    ("2026-11-21", "22:00", "24:00", "23:00-次日 01:00"),
    ("2026-11-21", "23:00", "01:00", "23:00-次日 01:00"),
    ("2026-11-21", "23:00", "00:00", "23:00-次日 01:00"),
    ("2026-11-22", "00:00", "02:00", "前一日 23:00-01:00"),
])
async def test_overnight_activity_keeps_real_dates_in_query_and_display(radar, day, start, end, expected):
    add, _ = radar
    add("2026-11-21T23:00:00+08:00", "2026-11-22T01:00:00+08:00")
    result = await events.find_events(day, start_time=start, end_time=end)
    assert result["count"] == 1 and result["events"][0]["time"] == expected
    if start == "23:00":
        assert "2026-11-22 " + end in result["notes"][0] and "跨午夜" in result["notes"][0]


@pytest.mark.asyncio
async def test_explicit_query_across_midnight_includes_next_day_opening(radar):
    add, _ = radar
    add("2026-11-22T00:30:00+08:00", "2026-11-22T01:30:00+08:00")
    result = await events.find_events("2026-11-21", start_time="22:00", end_time="02:00")
    assert result["count"] == 1 and result["events"][0]["time"] == "次日 00:30-次日 01:30"
    assert "跨午夜" in result["notes"][0]


@pytest.mark.asyncio
@pytest.mark.parametrize("start,end,query_start,query_end", [
    ("2026-11-20T23:00:00+08:00", "2026-11-21T00:00:00+08:00", "", ""),
    ("2026-11-22T00:00:00+08:00", "2026-11-22T01:00:00+08:00", "", ""),
    ("2026-11-21T14:00:00+08:00", "2026-11-21T15:00:00+08:00", "15:00", "16:00"),
    ("2026-11-21T16:00:00+08:00", "2026-11-21T17:00:00+08:00", "15:00", "16:00"),
])
async def test_touching_window_boundaries_is_not_an_overlap(radar, start, end, query_start, query_end):
    add, _ = radar
    add(start, end)
    result = await events.find_events("2026-11-21", start_time=query_start, end_time=query_end)
    assert result["count"] == 0 and "error" not in result


@pytest.mark.asyncio
async def test_actual_time_sorting_and_city_filter_survive_source_timezone_difference(radar):
    add, _ = radar
    add("2026-11-21T06:00:00Z", "2026-11-21T07:00:00Z", identity="later")
    add("2026-11-21T13:00:00+08:00", "2026-11-21T14:00:00+08:00", identity="earlier")
    add("2026-11-21T12:00:00+08:00", "2026-11-21T13:00:00+08:00", identity="other-city", city="北京")
    result = await events.find_events("2026-11-21")
    assert [item["id"] for item in result["events"]] == ["earlier", "later"]


@pytest.mark.asyncio
async def test_multiday_activity_displays_full_source_date_instead_of_inventing_tomorrow(radar):
    add, _ = radar
    add("2026-11-19T14:00:00+08:00", "2026-11-23T15:00:00+08:00")
    result = await events.find_events("2026-11-21")
    assert result["events"][0]["time"] == "2026-11-19 14:00-2026-11-23 15:00"


@pytest.mark.asyncio
@pytest.mark.parametrize("start,end", [
    ("2026-11-21T14:00:00+08:00", None),
    ("2026-11-21T14:00:00Z", "2026-11-21T15:00:00"),
    ("2026-11-21T14:00:00+08:00", "2026-11-21T13:00:00+08:00"),
    ("2026-11-21", "2026-11-22"),
])
async def test_unknown_event_times_are_not_guessed_or_presented_as_confirmed(radar, start, end):
    add, _ = radar
    add(start, end)
    result = await events.find_events("2026-11-21")
    assert result["count"] == 0 and "error" not in result
    assert any("固定起止时间尚未核实" in note for note in result["notes"])


@pytest.mark.asyncio
@pytest.mark.parametrize("day,start,end", [
    ("not-a-date", "", ""), ("2026-11-21", "24:00", ""),
    ("2026-11-21", "14:00", "14:00"), ("2026-11-21", "14:60", ""),
])
async def test_invalid_query_returns_clear_error_before_any_remote_call(radar, day, start, end):
    _, remote = radar
    result = await events.find_events(day, start_time=start, end_time=end)
    assert "日期或时间段不正确" in result["error"]
    remote.assert_not_awaited()


@pytest.mark.asyncio
async def test_cached_gdg_uses_the_same_utc_overnight_and_unknown_time_rules(radar, monkeypatch):
    monkeypatch.setattr(events, "_gdg_events", _CACHED_GDG)
    storage.cache_set("gdg:603", {"results": [
        {"id": 1, "title": "UTC跨午夜样例", "start_date": "2026-11-20T15:00:00Z", "end_date": "2026-11-20T17:00:00Z"},
        {"id": 2, "title": "未带时区沿用北京时间", "start_date": "2026-11-21T00:30:00", "end_date": "2026-11-21T01:30:00"},
        {"id": 3, "title": "结束未知", "start_date": "2026-11-21T00:30:00", "end_date": None},
    ]}, 3600)
    result = await events.find_events("2026-11-21", start_time="00:00", end_time="02:00")
    assert [(item["id"], item["time"]) for item in result["events"]] == [
        ("gdg-1", "前一日 23:00-01:00"), ("gdg-2", "00:30-01:30")]
    assert any("固定起止时间尚未核实" in note for note in result["notes"])
    assert storage.get_event("gdg-1")["start"] == "2026-11-20T15:00:00Z"
    assert storage.get_event("gdg-1")["source"].startswith("GDG")
    assert storage.get_event("gdg-3") is None


@pytest.mark.asyncio
async def test_gdg_returned_id_resolves_as_event_and_missing_location_preserves_old_plan(radar, monkeypatch):
    monkeypatch.setattr(events, "_gdg_events", _CACHED_GDG)
    storage.cache_set("gdg:603", {"results": [{"id": 7, "title": "待核实地点的真实来源样例",
        "start_date": "2026-11-21T06:00:00Z", "end_date": "2026-11-21T07:00:00Z",
        "static_url": "https://gdg.community.dev/events/offline-example/"}]}, 3600)
    found = await events.find_events("2026-11-21")
    candidate = found["events"][0]
    assert candidate["id"] == "gdg-7" and "地点待核实" in candidate["location_status"]
    assert candidate["url"] == "https://gdg.community.dev/events/offline-example/"
    search, route, weather = (AsyncMock(side_effect=AssertionError("本测试不能查询外部接口")) for _ in range(3))
    monkeypatch.setattr(itinerary, "search_places", search)
    monkeypatch.setattr(itinerary, "route_between", route)
    monkeypatch.setattr(itinerary, "get_weather", weather)
    stop = await itinerary._resolve_stop(itinerary.Stop(ref=candidate["id"]), "上海")
    assert stop["kind"] == "event" and stop["fixed_start"] == "14:00" and stop["location"] is None
    old = {"id": "old-plan", "date": "2026-11-21", "stops": [{"id": "old-stop"}]}
    storage.save_itinerary(old, "offline-session", "offline-user")
    ctx = SimpleNamespace(state={"itinerary": deepcopy(old)}, session=SimpleNamespace(id="offline-session", user_id="offline-user"))
    before = deepcopy(ctx.state)
    result = await itinerary.save_itinerary(ctx, "2026-11-21", "13:30",
        {"name": "离线起点", "location": "121.3,31.2"}, [{"ref": candidate["id"]}])
    assert "原行程未改变" in result["error"] and any("活动地点坐标尚未核实" in text for text in result["warnings"])
    assert ctx.state == before and storage.get_itinerary("old-plan") == old
    search.assert_not_awaited()
    route.assert_not_awaited()
    weather.assert_not_awaited()


@pytest.mark.asyncio
async def test_gdg_snapshot_does_not_duplicate_or_keep_removed_events(radar, monkeypatch):
    add, _ = radar
    local = add("2026-11-21T14:00:00+08:00", "2026-11-21T15:00:00+08:00")
    monkeypatch.setattr(events, "_gdg_events", _CACHED_GDG)
    source = {"id": 9, "title": "快照样例", "start_date": "2026-11-21T14:00:00", "end_date": "2026-11-21T15:00:00"}
    storage.cache_set("gdg:603", {"results": [source]}, 3600)
    for _ in range(2):
        result = await events.find_events("2026-11-21")
        assert sorted(item["id"] for item in result["events"]) == ["gdg-9", "offline-event"]
    storage.cache_set("gdg:603", {"results": []}, 3600)
    result = await events.find_events("2026-11-21")
    assert [item["id"] for item in result["events"]] == ["offline-event"]
    assert storage.get_event("gdg-9") is None and storage.get_event("offline-event") == local
    search = AsyncMock(side_effect=AssertionError("不能把GDG编号当地点搜索"))
    monkeypatch.setattr(itinerary, "search_places", search)
    missing = await itinerary._resolve_stop(itinerary.Stop(ref="gdg-9"), "上海")
    assert "资料尚未核实" in missing["warnings"][0]
    search.assert_not_awaited()


@pytest.mark.asyncio
async def test_gdg_refresh_failure_does_not_silently_reuse_the_database_copy(radar, monkeypatch):
    add, _ = radar
    add("2026-11-21T14:00:00+08:00", "2026-11-21T15:00:00+08:00")
    monkeypatch.setattr(events, "_gdg_events", _CACHED_GDG)
    storage.cache_set("gdg:603", {"results": [{"id": 11, "title": "过去查到的活动",
        "start_date": "2026-11-21T14:00:00", "end_date": "2026-11-21T15:00:00"}]}, 3600)
    assert (await events.find_events("2026-11-21"))["count"] == 2
    assert storage.get_event("gdg-11")
    monkeypatch.setattr(events, "_gdg_events", AsyncMock(side_effect=httpx.TimeoutException("offline timeout")))
    result = await events.find_events("2026-11-21")
    assert [item["id"] for item in result["events"]] == ["offline-event"]
    assert any("未使用旧 GDG 资料" in note for note in result["notes"])


@pytest.mark.parametrize("location", ["nan,31.2", "121.4,Infinity", "200,31.2", "121.4", {}])
def test_invalid_event_coordinates_are_explicitly_unverified(location):
    stop = events.event_as_stop({"id": "offline-location", "title": "地点资料样例", "location": location,
                                "start": "2026-11-21T14:00:00", "end": "2026-11-21T15:00:00"})
    assert stop["location"] is None and "活动地点坐标尚未核实" in stop["warnings"][0]
