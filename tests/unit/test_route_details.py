"""真实返回字段的交通顺序：模拟高德，不查站口、不调用模型。"""

from copy import deepcopy
from unittest.mock import AsyncMock

import pytest

from app.tools import amap, itinerary


def transit_fixture():
    return {"distance": "9000", "cost": {"duration": "1800", "transit_fee": "5"}, "segments": [
        {"walking": {"distance": "100", "steps": [{"instruction": "沿测试路向前步行100米", "distance": "100", "duration": "120", "polyline": "121.1,31.1;121.2,31.2"}]},
         "entrance": {"name": "2号口", "location": "121.2,31.2"},
         "bus": {"buslines": [
             {"name": "地铁2号线(甲终点--乙终点)", "type": "地铁线路", "departure_stop": {"name": "甲站"}, "arrival_stop": {"name": "乙站"},
              "via_num": "3", "via_stops": [{"name": "途中站"}], "distance": "4000", "duration": "600", "polyline": "121.2,31.2;121.3,31.3"},
             {"name": "不应采用的备选线路", "type": "地铁线路"}]}},
        {"walking": {"distance": "200", "steps": [{"instruction": "沿换乘通道步行200米", "distance": "200"}]},
         "bus": {"buslines": [{"name": "地铁10号线(丙终点--丁终点)", "type": "地铁线路", "departure_stop": {"name": "乙站"}, "arrival_stop": {"name": "丙站"}, "via_num": "2"}]},
         "exit": {"name": "4号口"}},
        {"walking": {"distance": "80", "steps": [{"instruction": "步行80米到达目的地", "distance": "80"}]}}
    ]}


def test_transit_details_preserve_order_true_stops_exits_and_selected_line():
    source = transit_fixture()
    before = deepcopy(source)
    result = amap._transit_details(source)
    assert [item["kind"] for item in result] == ["walk", "entrance", "subway", "walk", "transfer", "subway", "exit", "walk"]
    assert "2号口" in result[1]["text"] and "4号口" in result[6]["text"]
    first = result[2]
    assert first["departure_stop"] == "甲站" and first["arrival_stop"] == "乙站"
    assert first["via_num"] == 3 and first["via_stops"] == ["途中站"]
    assert first["duration_min"] == 10 and first["distance_m"] == 4000
    assert "甲终点--乙终点" in first["text"]  # 不丢上游提供的线路方向文字。
    assert "沿换乘通道步行200米" in result[3]["text"]
    assert "地铁2号线" in result[4]["text"] and "地铁10号线" in result[4]["text"]
    assert "不应采用" not in str(result) and "站内" not in str(result) and "高德未提供" not in str(result)
    assert source == before


@pytest.mark.parametrize("kind,name,line_type", [
    ("subway", "地铁8号线", "地铁线路"), ("bus", "12路", "普通公交"),
])
@pytest.mark.parametrize("raw_count,count,wording", [
    ("0", 0, "中途不停站"), (0, 0, "中途不停站"),
    ("3", 3, "中途停靠 3 站"), (3, 3, "中途停靠 3 站"),
])
def test_transit_summary_and_details_explain_intermediate_stops(kind, name, line_type, raw_count, count, wording):
    # via_num 不包含上、下车站；不能把它写成乘坐的站数或擅自加一。
    source = {"segments": [{"bus": {"buslines": [{
        "name": name, "type": line_type, "departure_stop": {"name": "甲站"},
        "arrival_stop": {"name": "乙站"}, "via_num": raw_count,
    }]}}]}
    before = deepcopy(source)
    assert amap._transit_summary(source) == [f"{name}（甲站 → 乙站，{wording}）"]
    detail = next(row for row in amap._transit_details(source) if row["kind"] == kind)
    assert detail["text"] == f"乘坐{name}：甲站上车 → 乙站下车（{wording}）"
    assert detail["via_num"] == count
    assert source == before


@pytest.mark.parametrize("kind,name,line_type", [
    ("subway", "地铁8号线", "地铁线路"), ("bus", "12路", "普通公交"),
])
@pytest.mark.parametrize("count_field", [
    {}, {"via_num": None}, {"via_num": ""}, {"via_num": []}, {"via_num": True},
    {"via_num": -1}, {"via_num": "bad"}, {"via_num": "1.5"}, {"via_num": "nan"},
])
def test_missing_or_invalid_transit_stop_count_is_not_invented(kind, name, line_type, count_field):
    source = {"segments": [{"bus": {"buslines": [{
        "name": name, "type": line_type, "departure_stop": {"name": "甲站"},
        "arrival_stop": {"name": "乙站"}, **count_field,
    }]}}]}
    before = deepcopy(source)
    assert amap._transit_summary(source) == [f"{name}（甲站 → 乙站）"]
    detail = next(row for row in amap._transit_details(source) if row["kind"] == kind)
    assert detail["text"] == f"乘坐{name}：甲站上车 → 乙站下车"
    assert "via_num" not in detail
    assert source == before


def test_missing_subway_ports_are_explicit_only_at_entry_and_final_exit():
    source = transit_fixture()
    del source["segments"][0]["entrance"]
    del source["segments"][1]["exit"]
    result = amap._transit_details(source)
    assert [item["text"] for item in result if item["kind"] in {"entrance", "exit"}] == [
        "地铁入口高德未提供，请打开导航核实", "地铁出口高德未提供，请打开导航核实"]
    assert len([item for item in result if item["kind"] == "transfer"]) == 1


def test_bus_subway_transfer_does_not_invent_stations_directions_or_ports():
    source = {"segments": [
        {"bus": {"buslines": [{"name": "12路", "type": "普通公交", "departure_stop": {"name": "甲站"}, "arrival_stop": {"name": "乙站"}}]}},
        {"bus": {"buslines": [{"name": "地铁2号线", "type": "地铁线路", "departure_stop": [], "arrival_stop": []}]}, "entrance": [], "exit": []},
    ]}
    result = amap._transit_details(source)
    assert [item["kind"] for item in result] == ["bus", "transfer", "entrance", "subway", "exit"]
    assert "上车站高德未提供" in result[3]["text"] and "下车站高德未提供" in result[3]["text"]
    assert "departure_stop" not in result[3] and "arrival_stop" not in result[3]
    assert "号口" not in str(result) and "方向" not in str(result)


def test_actual_exits_between_subway_segments_are_not_suppressed():
    source = transit_fixture()
    source["segments"][0]["exit"] = {"name": "1号口"}
    source["segments"][1]["entrance"] = {"name": "5号口"}
    result = amap._transit_details(source)
    assert [item["text"] for item in result if item["kind"] in {"entrance", "exit"}] == [
        "地铁入口：2号口", "地铁出口：1号口", "地铁入口：5号口", "地铁出口：4号口"]


def test_railway_and_taxi_keep_actual_boarding_locations():
    result = amap._transit_details({"segments": [
        {"railway": {"name": "离线列车", "trip": "G123", "departure_stop": {"name": "甲火车站"}, "arrival_stop": {"name": "乙火车站"}}},
        {"taxi": {"startname": "乙火车站出租车区", "endname": "目的地", "drivetime": "600", "distance": "3000"}}
    ]})
    assert [item["kind"] for item in result] == ["railway", "transfer", "drive"]
    assert "甲火车站上车" in result[0]["text"] and "乙火车站下车" in result[0]["text"]
    assert result[0]["trip"] == "G123" and "车次 G123" in result[0]["text"]
    assert "出租车区" in result[2]["text"] and result[2]["duration_min"] == 10
    assert result[1]["text"] == "换乘：离线列车 → 打车"


@pytest.mark.parametrize("kind,label", [("walk", "步行"), ("drive", "打车"), ("ride", "骑行")])
def test_road_details_use_real_instructions_and_missing_steps_are_honest(kind, label):
    result = amap._road_details({"steps": [{"instruction": "沿真实道路向左", "step_distance": "150", "cost": {"duration": "60"}}]}, kind)
    assert result == [{"kind": kind, "text": label + "：沿真实道路向左", "distance_m": 150, "duration_min": 1}]
    missing = amap._road_details({"distance": "500", "cost": {"duration": "600"}, "steps": []}, kind)
    assert "500 米" in missing[0]["text"] and "具体走法高德未提供" in missing[0]["text"]
    assert "高德未提供" in amap._road_details({"steps": [{"instruction": []}]}, kind)[0]["text"]


def test_bad_or_absent_optional_metrics_are_not_zero_or_nan():
    result = amap._road_details({"steps": [{"instruction": "沿已有指示走", "distance": "nan", "duration": -1}]}, "walk")
    assert "distance_m" not in result[0] and "duration_min" not in result[0]
    assert amap._transit_details({"segments": []}) == [{"kind": "notice", "text": "交通步骤高德未提供，请打开导航核实"}]


def test_partial_navi_actions_and_walk_duration_are_preserved_without_guessing():
    result = amap._road_details({"steps": [{"road_name": "已有路名", "navi": {"action": "左转", "assistant_action": "过人行横道"}}]}, "walk")
    assert "已有路名" in result[0]["text"] and "左转" in result[0]["text"] and "过人行横道" in result[0]["text"]
    assert "完整指引高德未提供" in result[0]["text"]
    only_duration = amap._transit_details({"segments": [{"walking": {"duration": "120"}}]})
    assert only_duration[0]["kind"] == "walk" and only_duration[0]["duration_min"] == 2
    assert "distance_m" not in only_duration[0]


@pytest.mark.asyncio
async def test_transit_route_adds_details_without_extra_api_calls_or_changing_legacy_fields(monkeypatch):
    calls = []
    async def fake_get(path, params, ttl):
        calls.append((path, params))
        return {"route": {"transits": [transit_fixture()]}}
    monkeypatch.setattr(amap, "_get", fake_get)
    a = {"name": "离线起点", "location": "121.300000,31.200000", "citycode": "021"}
    b = {"name": "离线终点", "location": "121.400000,31.200000", "citycode": "021"}
    result = await amap.route_between(a, b, "transit")
    assert len(calls) == 1 and calls[0][0] == "/v5/direction/transit/integrated"
    assert calls[0][1]["show_fields"] == "cost,polyline,navi"
    assert result["steps"] == amap._transit_summary(transit_fixture())
    assert result["path"] == amap._transit_path(transit_fixture())
    assert result["mode"] == "公共交通" and result["duration_min"] == 30 and result["fee_yuan"] == 5
    assert result["details"] == amap._transit_details(transit_fixture()) and "mode=bus" in result["nav_link"]


@pytest.mark.asyncio
@pytest.mark.parametrize("mode,kind,nav", [("walking", "walk", "walk"), ("bicycling", "ride", "ride"), ("driving", "drive", "car")])
async def test_each_road_mode_keeps_its_own_details_and_navigation(monkeypatch, mode, kind, nav):
    calls = []
    async def fake_get(path, params, ttl):
        calls.append(path)
        return {"route": {"paths": [{"distance": "4000", "cost": {"duration": "600"}, "steps": [{"instruction": "沿真实道路前往目的地"}]}]}}
    monkeypatch.setattr(amap, "_get", fake_get)
    result = await amap.route_between({"name": "甲", "location": "121.30,31.20"}, {"name": "乙", "location": "121.40,31.20"}, mode)
    assert calls == ["/v5/direction/" + mode]
    assert result["details"][0]["kind"] == kind and "沿真实道路" in result["details"][0]["text"]
    assert "mode=" + nav in result["nav_link"]


@pytest.mark.asyncio
async def test_short_coordinate_estimate_does_not_claim_real_instructions(monkeypatch):
    monkeypatch.setattr(amap, "_get", AsyncMock(side_effect=AssertionError("短距离不新增查询")))
    result = await amap.route_between({"name": "甲", "location": "121.300000,31.200000"}, {"name": "乙", "location": "121.300001,31.200001"}, "transit")
    assert result["mode"] == "步行" and "mode=walk" in result["nav_link"]
    assert result["estimated"] is True and result["source"] == "坐标估算"
    assert "按坐标估算" in result["details"][0]["text"] and "高德未提供" in result["details"][0]["text"]


@pytest.mark.asyncio
async def test_compute_itinerary_preserves_entire_transport_details(monkeypatch):
    travel = {"mode": "公共交通", "duration_min": 30, "details": amap._transit_details(transit_fixture()), "nav_link": "https://uri.amap.com/navigation?mode=bus"}
    monkeypatch.setattr(itinerary, "_resolve_stop", AsyncMock(return_value={"kind": "place", "id": "target", "name": "目的地", "location": "121.4,31.2", "open_week": "24小时营业"}))
    monkeypatch.setattr(itinerary, "route_between", AsyncMock(return_value=deepcopy(travel)))
    monkeypatch.setattr(itinerary, "get_weather", AsyncMock(return_value={"days": []}))
    result = await itinerary.compute_itinerary(date="2026-11-15", start_time="10:00", start_point={"name": "起点", "location": "121.3,31.2"}, stops=[{"ref": "target", "stay_min": 30}], itinerary_id="offline-transport")
    assert result["stops"][0]["travel"] == travel
    assert result["stops"][0]["start"] == "10:30"
