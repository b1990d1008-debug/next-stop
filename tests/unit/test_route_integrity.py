"""交通缺失与活动超时的实际计算/保存链路回归；只用离线接口响应。"""

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from app import finish
from app.tools import amap, itinerary


ORIGIN = {"name": "离线起点", "location": "121.30,31.20", "citycode": "021"}
DESTINATION = {"name": "离线目的地", "location": "121.40,31.20", "citycode": "021"}


def route_payload(mode, path):
    return {"route": {"transits" if mode == "transit" else "paths": [path]}}


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["walking", "bicycling", "driving", "transit"])
@pytest.mark.parametrize("duration", [None, "", 0, "0", -1, "bad", "NaN", "Infinity", True, []])
async def test_unreliable_amap_duration_never_becomes_zero_or_one_minute(monkeypatch, mode, duration):
    get = AsyncMock(return_value=route_payload(mode, {"distance": "4000", "cost": {"duration": duration}}))
    monkeypatch.setattr(amap, "_get", get)
    with pytest.raises(amap.AmapError, match="有效的路线用时"):
        await amap.route_between(ORIGIN, DESTINATION, mode)
    assert get.await_count == 1  # 坏时长不循环补搜，也不换一种方式冒充成功。


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["walking", "bicycling", "driving"])
@pytest.mark.parametrize("paths", [None, [], {}, [None], [{}]])
async def test_empty_road_response_is_not_a_successful_short_route(monkeypatch, mode, paths):
    monkeypatch.setattr(amap, "_get", AsyncMock(return_value={"route": {"paths": paths}}))
    with pytest.raises(amap.AmapError):
        await amap.route_between(ORIGIN, DESTINATION, mode)


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["walking", "bicycling", "driving", "transit"])
async def test_real_positive_short_duration_still_succeeds(monkeypatch, mode):
    monkeypatch.setattr(amap, "_get", AsyncMock(return_value=route_payload(mode, {
        "distance": "100", "cost": {"duration": "20"},
    })))
    result = await amap.route_between(ORIGIN, DESTINATION, mode)
    assert result["duration_min"] == 1 and result["distance_m"] == 100
    assert result["source"] == "高德地图" and "error" not in result


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["walking", "transit"])
async def test_missing_distance_is_unknown_not_zero(monkeypatch, mode):
    monkeypatch.setattr(amap, "_get", AsyncMock(return_value=route_payload(mode, {"cost": {"duration": "600"}})))
    result = await amap.route_between(ORIGIN, DESTINATION, mode)
    assert result["duration_min"] == 10 and "distance_m" not in result


@pytest.mark.asyncio
@pytest.mark.parametrize("walk_path", [None, {"distance": "1200", "cost": {"duration": "900"}}])
async def test_no_transit_only_succeeds_when_existing_walking_fallback_is_real(monkeypatch, walk_path):
    get = AsyncMock(side_effect=[{"route": {"transits": []}}, {"route": {"paths": [walk_path] if walk_path else []}}])
    monkeypatch.setattr(amap, "_get", get)
    if walk_path:
        result = await amap.route_between(ORIGIN, DESTINATION, "transit")
        assert result["mode"] == "步行" and result["duration_min"] == 15
    else:
        with pytest.raises(amap.AmapError):
            await amap.route_between(ORIGIN, DESTINATION, "transit")
    assert get.await_count == 2


@pytest.mark.asyncio
async def test_plan_route_returns_existing_error_contract_for_empty_map_response(monkeypatch):
    monkeypatch.setattr(amap, "resolve_place", AsyncMock(side_effect=[ORIGIN, DESTINATION]))
    monkeypatch.setattr(amap, "_get", AsyncMock(return_value={"route": {"paths": []}}))
    result = await amap.plan_route("起点", "终点", mode="walking")
    assert "没有返回可用路线" in result["error"]
    assert "duration_min" not in result


def prepare_plan(monkeypatch, travel, stops=None):
    resolved = stops or [{"kind": "place", "id": "target", **DESTINATION, "open_week": "24小时营业"}]
    monkeypatch.setattr(itinerary, "_resolve_stop", AsyncMock(side_effect=deepcopy(resolved)))
    route = AsyncMock(side_effect=travel) if isinstance(travel, Exception) else AsyncMock(return_value=travel)
    monkeypatch.setattr(itinerary, "route_between", route)
    weather = AsyncMock(return_value={"days": []})
    monkeypatch.setattr(itinerary, "get_weather", weather)
    save = Mock()
    monkeypatch.setattr(itinerary.storage, "save_itinerary", save)
    return route, weather, save


def fast_context():
    return SimpleNamespace(
        state={"speed": "fast", "ui": "web", "itinerary": {"id": "old", "stops": [{"id": "untouched"}]},
               "itinerary_days": {"2026-11-21": "old"}},
        session=SimpleNamespace(id="offline-session", user_id="offline-user"),
        actions=SimpleNamespace(skip_summarization=False),
    )


def assert_no_fast_finish(monkeypatch, ctx, result):
    monkeypatch.setattr(finish, "speed_models", lambda: {"fast": "offline-fast", "fine": "offline-fine"})
    assert finish.finish_after_save(SimpleNamespace(name="save_itinerary"), {}, ctx, result) is None
    assert ctx.actions.skip_summarization is False


@pytest.mark.asyncio
@pytest.mark.parametrize("travel", [None, {}, {"error": "接口失败"}, {"error": "接口失败", "duration_min": 10},
                                   {"duration_min": 0}, {"duration_min": -1}, {"duration_min": True},
                                   {"duration_min": float("nan")}, {"duration_min": float("inf")},
                                   {"duration_min": "10"}, RuntimeError("测试异常")])
async def test_bad_leg_cannot_overwrite_old_itinerary_or_finish_fast(monkeypatch, travel):
    route, weather, save = prepare_plan(monkeypatch, travel)
    ctx = fast_context()
    before = deepcopy(ctx.state)
    result = await itinerary.save_itinerary(ctx, "2026-11-21", "13:50", ORIGIN, [{"ref": "target"}])
    assert "交通资料不足" in result["error"] and "交通用时未确认" in result["warnings"][0]
    assert "stops" not in result and "itinerary_id" not in result
    assert ctx.state == before
    save.assert_not_called()
    weather.assert_not_called()
    route.assert_awaited_once()
    assert_no_fast_finish(monkeypatch, ctx, result)


@pytest.mark.asyncio
async def test_unknown_stop_does_not_skip_its_travel_time(monkeypatch):
    route, _, save = prepare_plan(monkeypatch, {"duration_min": 10}, [
        {"kind": "unknown", "name": "未找到地点", "warnings": ["没找到这个地点"]},
    ])
    ctx = fast_context()
    result = await itinerary.save_itinerary(ctx, "2026-11-21", "13:50", ORIGIN, [{"ref": "target"}])
    assert "error" in result and "没找到这个地点" in str(result["warnings"])
    route.assert_not_called()
    save.assert_not_called()


@pytest.mark.asyncio
async def test_starting_at_first_stop_keeps_explicit_short_coordinate_estimate(monkeypatch):
    prepare_plan(monkeypatch, None)
    monkeypatch.setattr(itinerary, "route_between", amap.route_between)
    get = AsyncMock(side_effect=AssertionError("同一地点不应新增高德请求"))
    monkeypatch.setattr(amap, "_get", get)
    ctx = fast_context()
    result = await itinerary.save_itinerary(ctx, "2026-11-21", "13:50", DESTINATION, [{"ref": "target"}])
    assert "error" not in result and result["warnings"] == []
    travel = ctx.state["itinerary"]["stops"][0]["travel"]
    assert travel["duration_min"] == 1 and travel["estimated"] is True and travel["source"] == "坐标估算"
    get.assert_not_called()


def event(start="14:00", end="14:15"):
    return {"kind": "event", "id": "event", **DESTINATION, "icon": "🎤", "fixed_start": start, "fixed_end": end}


@pytest.mark.asyncio
@pytest.mark.parametrize("start_time,minutes,stay,end,expected", [
    ("13:50", 10, 60, "14:15", "当前停留排到 15:00"),
    ("14:00", 15, 30, "14:15", "到达时已结束"),
    ("14:00", 20, 0, "14:15", "到达时已结束"),
    ("13:50", 14, 0, "14:03", "到达时已结束"),
])
async def test_fixed_event_conflicts_are_visible_and_block_fast_finish(monkeypatch, start_time, minutes, stay, end, expected):
    _, _, save = prepare_plan(monkeypatch, {"duration_min": minutes}, [event(end=end)])
    ctx = fast_context()
    result = await itinerary.save_itinerary(ctx, "2026-11-21", start_time, ORIGIN, [{"ref": "event", "stay_min": stay}])
    assert "error" not in result and any(expected in warning for warning in result["warnings"])
    assert any(expected in warning for warning in ctx.state["itinerary"]["stops"][0]["warnings"])
    assert_no_fast_finish(monkeypatch, ctx, result)
    save.assert_called_once()


@pytest.mark.asyncio
async def test_explicit_overnight_event_keeps_actual_end_instead_of_becoming_ten_minutes(monkeypatch):
    prepare_plan(monkeypatch, {"duration_min": 10}, [event(start="23:00", end="次日 01:00")])
    ctx = fast_context()
    result = await itinerary.save_itinerary(ctx, "2026-11-21", "22:50", ORIGIN, [{"ref": "event"}])
    stop = ctx.state["itinerary"]["stops"][0]
    assert (stop["start"], stop["end"], stop["stay_min"]) == ("23:00", "次日 01:00", 120)
    assert result["warnings"] == []


@pytest.mark.asyncio
async def test_arrival_after_overnight_event_end_still_warns(monkeypatch):
    prepare_plan(monkeypatch, {"duration_min": 80}, [event(start="23:00", end="次日 01:00")])
    ctx = fast_context()
    result = await itinerary.save_itinerary(ctx, "2026-11-21", "23:50", ORIGIN, [{"ref": "event"}])
    assert any("次日 01:00" in warning and "到达时已结束" in warning for warning in result["warnings"])


@pytest.mark.asyncio
@pytest.mark.parametrize("fixed_end", [None, [], "", "25:00", "14:99", "不清楚", "14:00", "13:00"])
async def test_missing_or_invalid_event_end_is_reported_as_unknown(monkeypatch, fixed_end):
    prepare_plan(monkeypatch, {"duration_min": 10}, [event(end=fixed_end)])
    ctx = fast_context()
    result = await itinerary.save_itinerary(ctx, "2026-11-21", "13:50", ORIGIN, [{"ref": "event"}])
    assert "error" not in result and any("结束时间未提供或无法确认" in warning for warning in result["warnings"])
    assert_no_fast_finish(monkeypatch, ctx, result)


@pytest.mark.asyncio
async def test_earlier_end_clock_does_not_invent_an_overnight_event(monkeypatch):
    prepare_plan(monkeypatch, {"duration_min": 10}, [event(start="23:00", end="01:00")])
    ctx = fast_context()
    result = await itinerary.save_itinerary(ctx, "2026-11-21", "22:50", ORIGIN, [{"ref": "event"}])
    assert any("结束时间未提供或无法确认" in warning for warning in result["warnings"])
    assert ctx.state["itinerary"]["stops"][0]["stay_min"] == 60
    assert_no_fast_finish(monkeypatch, ctx, result)


@pytest.mark.asyncio
async def test_end_warning_does_not_silently_change_requested_stay_or_other_stops(monkeypatch):
    prepare_plan(monkeypatch, {"duration_min": 10}, [event(), {
        "kind": "place", "id": "next", "name": "下一站", "location": "121.50,31.20", "open_week": "24小时营业",
    }])
    ctx = fast_context()
    # 这里验证已有手写备注不被时间警告改掉，不再把模型参数当作手写凭证。
    ctx.state["itinerary"] = {"stops": [
        {"id": "event", "note": "原活动备注", "note_source": "user"},
        {"id": "next", "note": "原下一站备注", "note_source": "user"},
    ]}
    result = await itinerary.save_itinerary(ctx, "2026-11-21", "13:50", ORIGIN, [
        {"ref": "event", "stay_min": 60, "note": "原活动备注"},
        {"ref": "next", "stay_min": 30, "note": "原下一站备注"},
    ])
    stops = ctx.state["itinerary"]["stops"]
    assert result["warnings"] and stops[0]["stay_min"] == 60 and stops[0]["end"] == "15:00"
    assert (stops[1]["id"], stops[1]["start"], stops[1]["stay_min"], stops[1]["note"]) == (
        "next", "15:10", 30, "原下一站备注",
    )


async def plan_stored_event(monkeypatch, raw_event, start_time, stay=0):
    # 不替换 _resolve_stop/event_as_stop，覆盖正式活动库进入排程的实际转换链路。
    monkeypatch.setattr(itinerary.storage, "get_event", Mock(return_value=deepcopy(raw_event)))
    monkeypatch.setattr(itinerary, "route_between", AsyncMock(return_value={"duration_min": 10}))
    monkeypatch.setattr(itinerary, "get_weather", AsyncMock(return_value={"days": []}))
    monkeypatch.setattr(itinerary.storage, "save_itinerary", Mock())
    ctx = fast_context()
    result = await itinerary.save_itinerary(ctx, "2026-11-21", start_time, ORIGIN, [
        {"ref": raw_event["id"], "stay_min": stay},
    ])
    return ctx, result


@pytest.mark.asyncio
@pytest.mark.parametrize("start,end", [
    ("2026-11-21T23:00:00+08:00", "2026-11-22T01:00:00+08:00"),
    ("2026-11-21T23:00:00", "2026-11-22T01:00:00"),
    ("2026-11-21T23:00:00+08:00", "2026-11-21T17:00:00Z"),
])
async def test_real_event_conversion_preserves_verified_overnight_dates(monkeypatch, start, end):
    raw = {"id": "event", "title": "离线跨夜活动", "location": DESTINATION["location"], "start": start, "end": end}
    original = deepcopy(raw)
    ctx, result = await plan_stored_event(monkeypatch, raw, "22:50")
    assert "error" not in result and result["warnings"] == []
    stop = ctx.state["itinerary"]["stops"][0]
    assert (stop["start"], stop["end"], stop["stay_min"]) == ("23:00", "次日 01:00", 120)
    assert raw == original


@pytest.mark.asyncio
@pytest.mark.parametrize("end", [
    "2026-11-21T13:00:00+08:00", "2026-11-20T15:00:00+08:00",
    "2026-11-21T14:00:00+08:00", "2026-99-21T15:00:00+08:00",
    "2026-11-21T25:00:00+08:00", "2026-11-21T15:00:00", "15:00", None, [],
])
async def test_real_event_conversion_does_not_accept_invalid_or_unconfirmed_end(monkeypatch, end):
    raw = {"id": "event", "title": "离线活动", "location": DESTINATION["location"],
           "start": "2026-11-21T14:00:00+08:00", "end": end}
    ctx, result = await plan_stored_event(monkeypatch, raw, "13:50")
    assert "error" not in result and any("结束时间未提供或无法确认" in warning for warning in result["warnings"])
    assert ctx.state["itinerary"]["stops"][0]["stay_min"] == 60
    assert_no_fast_finish(monkeypatch, ctx, result)


@pytest.mark.asyncio
async def test_real_same_day_event_conversion_keeps_end_conflict_check(monkeypatch):
    raw = {"id": "event", "title": "离线短场活动", "location": DESTINATION["location"],
           "start": "2026-11-21T14:00:00+08:00", "end": "2026-11-21T14:15:00+08:00"}
    ctx, result = await plan_stored_event(monkeypatch, raw, "13:50", stay=60)
    assert any("活动 14:15 结束，当前停留排到 15:00" in warning for warning in result["warnings"])
    assert_no_fast_finish(monkeypatch, ctx, result)
