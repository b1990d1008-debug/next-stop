"""只替换一站的计算约束；路线和营业资料均为离线输入。"""
from copy import deepcopy
import pytest
from fastapi import HTTPException
from frontend import alternatives as alt, place_categories as categories


def itinerary():
    return {"id": "itinerary-test", "date": "2026-11-15", "city": "上海", "transport": "walking", "title": "固定清单",
            "start": {"name": "私人出发点", "location": "121.470000,31.230000", "time": "10:00"},
            "end_time": "12:40", "stops": [
                {"id": "p-first", "name": "先到这里", "kind": "place", "icon": "☕", "location": "121.471000,31.230000",
                 "start": "10:10", "end": "10:40", "stay_min": 30, "travel": {"duration_min": 10}},
                {"id": "p-old", "name": "原餐厅", "kind": "place", "icon": "🍜", "category": "中餐厅", "typecode": "050100", "location": "121.472000,31.230000",
                 "start": "11:00", "end": "12:00", "stay_min": 60, "travel": {"duration_min": 20}, "along": {"咖啡": [{}]}},
                {"id": "e-last", "name": "固定活动", "kind": "event", "icon": "🎤", "location": "121.473000,31.230000",
                 "start": "12:10", "end": "12:40", "stay_min": 30, "travel": {"duration_min": 10}, "along": {"茶": [{}]}}]}


def candidate():
    return {"id": "p-new", "name": "自选餐厅", "icon": "🍜", "category": "中餐厅", "typecode": "050100", "location": "121.474000,31.230000",
            "open_week": "每天 10:00-12:00", "cost_per_person": 300, "links": {}}


def checked_itinerary():
    value = itinerary()
    value["plan_check"] = {
        "draft_id": "offline-checked-plan", "kept_order": True, "problems": [],
        "suggestion": {"order": ["固定活动", "先到这里", "原餐厅"], "saves_min": 15, "total_travel_min": 25},
    }
    for stop in value["stops"]:
        stop["asked"] = f"{stop['start']} {stop['name']}"
        stop["note"] = f"保留{stop['name']}的备注"
    return value


@pytest.fixture
def routes(monkeypatch):
    calls = []
    async def route(a, b, mode, city):
        calls.append((a.get("id", "start"), b["id"], mode, city))
        return {"duration_min": 45 if b["id"] == "p-new" else 20, "mode": "步行", "distance_m": 500}
    monkeypatch.setattr(alt.amap, "route_between", route)
    monkeypatch.setattr(alt.storage, "get_event", lambda _: {"start": "2026-11-15T12:10:00"})
    monkeypatch.setattr(alt.storage, "get_place", lambda _: {"open_week": "每天 00:00-23:59"})
    return calls


@pytest.mark.asyncio
async def test_only_selected_stop_and_two_adjacent_routes_change(routes):
    original = itinerary(); before = deepcopy(original)
    result, warnings = await alt.replacement(original, 1, candidate(), {"trip_request": {"budget": "人均100元以内"}})
    assert original == before
    assert result["stops"][0] == before["stops"][0]
    assert [s["id"] for s in result["stops"]] == ["p-first", "p-new", "e-last"]
    assert [s["name"] for s in result["stops"]] == ["先到这里", "自选餐厅", "固定活动"]
    assert result["stops"][1]["start"] == "11:25"
    assert result["stops"][2]["start"] == "12:45" and result["end_time"] == "13:15"
    assert [s["stay_min"] for s in result["stops"]] == [30, 60, 30]
    assert all(result[k] == before[k] for k in ("start", "date", "city", "transport", "id", "title"))
    assert routes == [("p-first", "p-new", "walking", "上海"), ("p-new", "e-last", "walking", "上海")]
    assert "along" not in result["stops"][1] and "along" not in result["stops"][2]
    assert any("营业" in w or "关门" in w for w in warnings)
    assert any("活动" in w for w in warnings) and any("预算" in w for w in warnings)


@pytest.mark.asyncio
async def test_shorter_route_never_moves_later_stops_earlier(routes, monkeypatch):
    async def short(*args): return {"duration_min": 1, "mode": "步行"}
    monkeypatch.setattr(alt.amap, "route_between", short)
    result, _ = await alt.replacement(itinerary(), 1, candidate())
    assert [(s["start"], s["end"]) for s in result["stops"]] == [(s["start"], s["end"]) for s in itinerary()["stops"]]


@pytest.mark.asyncio
async def test_route_change_invalidates_plan_report_even_when_all_times_stay_same(routes, monkeypatch):
    async def short(*args): return {"duration_min": 1, "mode": "步行"}
    monkeypatch.setattr(alt.amap, "route_between", short)
    original = checked_itinerary(); before = deepcopy(original)
    result, _ = await alt.replacement(original, 1, candidate())
    assert [(s["start"], s["end"]) for s in result["stops"]] == [(s["start"], s["end"]) for s in original["stops"]]
    assert "plan_check" not in result
    assert result["stops"][0] == before["stops"][0]
    assert all("asked" not in stop for stop in result["stops"][1:])
    assert result["stops"][2]["note"] == before["stops"][2]["note"]
    assert original == before


@pytest.mark.asyncio
async def test_failed_replacement_keeps_original_report_and_asked(routes, monkeypatch):
    async def failed(*args): return {"error": "路线暂时不可用"}
    monkeypatch.setattr(alt.amap, "route_between", failed)
    original = checked_itinerary(); before = deepcopy(original)
    with pytest.raises(HTTPException):
        await alt.replacement(original, 1, candidate())
    assert original == before


@pytest.mark.asyncio
@pytest.mark.parametrize("event", [
    None, {}, [], "错误资料",
    {"id": "e-last", "start": "2026-11-15T12:10:00"},
    {"id": "e-last", "end": "2026-11-15T12:40:00"},
    {"id": "e-last", "start": "not-a-time", "end": "2026-11-15T12:40:00"},
    {"id": "e-last", "start": "2026-11-15T12:10:00", "end": None},
    {"id": "other-event", "start": "2026-11-15T12:10:00", "end": "2026-11-15T12:40:00"},
    {"id": "e-last", "start": "2026-11-15", "end": "2026-11-16"},
    {"id": "e-last", "start": "2026-11-15T12:40:00", "end": "2026-11-15T12:10:00"},
    {"id": "e-last", "start": "2026-11-15T12:10:00", "end": "2026-11-15T12:10:00"},
    {"id": "e-last", "start": "2026-11-15T12:10:00", "end": "2026-11-15T12:40:00+08:00"},
])
async def test_untrusted_event_time_always_warns_when_extending_stay(routes, monkeypatch, event):
    monkeypatch.setattr(alt.storage, "get_event", lambda _: event)
    original = itinerary(); before = deepcopy(original)
    updated, warnings = await alt.replacement(original, 2, deepcopy(original["stops"][2]),
                                              stop_patch={"stay_min": 90, "note": None})
    assert "活动固定起止时间尚未核实，请确认" in updated["stops"][2]["warnings"]
    assert any("活动固定起止时间尚未核实" in warning for warning in warnings)
    assert not any("已经结束" in warning or "超过活动固定结束" in warning for warning in warnings)
    assert updated["stops"][2]["end"] == "13:40"
    assert updated["stops"][:2] == before["stops"][:2] and original == before
    assert routes == []


@pytest.mark.asyncio
@pytest.mark.parametrize("start,end", [
    ("2026-11-15T12:10:00", "2026-11-15T12:40:00"),
    ("2026-11-15T12:10:00+08:00", "2026-11-15T12:40:00+08:00"),
    ("2026-11-15T04:10:00Z", "2026-11-15T04:40:00Z"),
])
async def test_complete_event_time_keeps_precise_end_warning(routes, monkeypatch, start, end):
    monkeypatch.setattr(alt.storage, "get_event", lambda _: {"id": "e-last", "start": start, "end": end})
    original = itinerary()
    updated, _ = await alt.replacement(original, 2, deepcopy(original["stops"][2]), stop_patch={"stay_min": 90, "note": None})
    warnings = updated["stops"][2]["warnings"]
    assert "本站停留安排超过活动固定结束时间，请确认是否缩短停留" in warnings
    assert not any("未核实" in warning or "已经结束" in warning for warning in warnings)
    assert routes == []


@pytest.mark.asyncio
async def test_last_stop_requires_only_one_route(routes):
    result, _ = await alt.replacement(itinerary(), 2, candidate())
    assert len(routes) == 1 and result["stops"][:2] == itinerary()["stops"][:2]


@pytest.mark.asyncio
async def test_next_day_times_are_preserved_and_warned(routes):
    it = itinerary()
    for s in it["stops"]:
        s["start"] = alt.clock(alt.minute(s["start"]) + 800)
        s["end"] = alt.clock(alt.minute(s["end"]) + 800)
    it["start"]["time"] = "23:20"
    result, warnings = await alt.replacement(it, 1, candidate())
    assert result["stops"][1]["start"].startswith("次日 ")
    assert any("次日" in w for w in warnings)


@pytest.mark.asyncio
@pytest.mark.parametrize("route", [{"error": "private"}, {}, {"duration_min": -1}, {"duration_min": 0},
                                   {"duration_min": float("nan")}, {"duration_min": float("inf")}, {"duration_min": float("-inf")},
                                   {"duration_min": True}, {"duration_min": False}, {"duration_min": "0"}, None])
async def test_failed_route_is_not_zero_minutes(routes, monkeypatch, route):
    async def failed(*args): return route
    monkeypatch.setattr(alt.amap, "route_between", failed)
    with pytest.raises(HTTPException): await alt.replacement(itinerary(), 1, candidate())


@pytest.mark.asyncio
async def test_existing_zero_route_is_not_reused_when_extending_stop(routes):
    original = itinerary(); original["stops"][2]["travel"]["duration_min"] = 0
    before = deepcopy(original)
    with pytest.raises(HTTPException) as error:
        await alt.replacement(original, 2, deepcopy(original["stops"][2]), stop_patch={"stay_min": 90, "note": None})
    assert error.value.status_code == 422 and "可靠的用时" in error.value.detail
    assert original == before and routes == []


def test_positive_route_duration_rounds_up_without_accepting_zero():
    assert alt._duration({"duration_min": 0.2}) == 1
    assert alt._duration({"duration_min": 1}) == 1


@pytest.mark.parametrize("value", ["25:00", "09:60", "第2日 10:00", "garbage", None, "12:00:00"])
def test_bad_original_clock_is_rejected(value):
    with pytest.raises(HTTPException): alt.minute(value)


@pytest.mark.parametrize("value", ["nan,30", "121,inf", "181,20", "1,2,3", None])
def test_invalid_position_never_used(value):
    assert alt.coordinates(value) is None


def test_missing_rating_is_none_and_privacy_fields_not_public():
    public = alt._public_place({"id": "p", "name": "店", "rating": float("nan"), "cost_per_person": None, "tel": "private", "user_id": "private"})
    assert public["rating"] is None and public["cost_per_person"] is None
    assert "tel" not in public and "user_id" not in public


@pytest.mark.parametrize("place,expected", [
    ({"typecode": "050100", "category": "中餐厅", "icon": "🌳", "name": "公园餐厅"}, "dining"),
    ({"typecode": "110101", "category": "公园广场", "icon": "🍜"}, "sightseeing"),
    ({"typecode": "140100", "category": "博物馆"}, "amap_140100"),
    ({"typecode": "140200", "category": "展览馆"}, "amap_140200"),
    ({"typecode": "140400", "category": "美术馆"}, "amap_140400"),
    ({"typecode": "140600", "category": "科技馆"}, "amap_140600"),
    ({"typecode": "140700", "category": "天文馆"}, "amap_140700"),
    ({"typecode": "141200", "category": "学校", "name": "公园博物馆学校"}, "amap_141200"),
    ({"typecode": "060100", "category": "公园", "name": "购物广场"}, "amap_060100"),
    ({"typecode": "invalid", "category": "中餐厅"}, None),
    ({"typecode": "050１00", "category": "中餐厅"}, None),
    ({"typecode": "110１00", "category": "公园"}, None),
    ({"typecode": 50100, "category": "中餐厅"}, None),
    ({"type": [], "category": "中餐厅"}, None),
    ({"type": {}, "category": "中餐厅"}, None),
    ({"type": "  ", "category": "博物馆"}, None),
    ({"type": "餐饮服务;中餐厅;川菜", "name": "公园"}, None),
    ({"type": "科教文化服务;博物馆;博物馆"}, None),
    ({"category": "公园广场"}, None),
    ({"category": "公园餐厅"}, None),
    ({"category": "购物广场"}, None),
    ({"category": "科教文化服务"}, None),
    ({"category": "餐饮服务;公园广场"}, None),
    ({"name": "科技馆", "icon": "🌳"}, None),
    ({"icon": "🍜"}, None),
])
def test_category_uses_explicit_amap_metadata_not_name_or_icon(place, expected):
    result = categories.describe(place)
    assert (result["id"] if result else None) == expected


@pytest.mark.asyncio
async def test_event_is_never_relabelled_as_place():
    with pytest.raises(HTTPException) as error:
        await alt._category_metadata({"kind": "event", "category": "博物馆", "typecode": "140100"}, "上海")
    assert error.value.status_code == 400


@pytest.mark.asyncio
async def test_sightseeing_replacement_keeps_other_stations_and_typecode(routes):
    original = itinerary()
    original["stops"][1].update(name="原公园", category="公园广场", typecode="110101", icon="🌳")
    selected = candidate()
    selected.update(name="自选博物馆", category="博物馆", typecode="140100", icon="🏛️")
    result, _ = await alt.replacement(original, 1, selected)
    assert result["stops"][0] == original["stops"][0]
    assert result["stops"][1]["name"] == "自选博物馆" and result["stops"][1]["typecode"] == "140100"
    assert [(s["id"], s["name"]) for s in result["stops"][2:]] == [(s["id"], s["name"]) for s in original["stops"][2:]]
    assert [s["stay_min"] for s in result["stops"]] == [s["stay_min"] for s in original["stops"]]
    assert len(routes) == 2
