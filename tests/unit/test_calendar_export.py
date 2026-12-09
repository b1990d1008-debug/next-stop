"""日历导出：照 docs/SPEC-v2.md §12.1 的测试向量逐行比对，另外用真实攻略数据检查格式。不联网。"""

import datetime
import json
from copy import deepcopy
from pathlib import Path

from app.calendar_export import build_ics

NOW = datetime.datetime(2026, 11, 11, 4, 0, 0, tzinfo=datetime.timezone.utc)

ITINERARY = {"id": "abc123-2026-11-21", "title": "科技周 + 外滩", "date": "2026-11-21", "stops": [
    {"index": 1, "kind": "place", "name": "星巴克(国家会展中心1F店)", "icon": "☕", "start": "13:05", "end": "13:45",
     "note": "先来杯咖啡; 歇一下", "rating": 4.3, "cost_per_person": 30.0, "hours": "08:00-18:00", "address": "诸光路1888号",
     "links": {"高德地图": "https://uri.amap.com/marker?position=121.30,31.19&name=x"},
     "travel": {"mode": "步行", "duration_min": 4}},
    {"index": 2, "kind": "place", "name": "外滩", "icon": "🏞", "start": "23:30", "end": "次日 00:30",
     "travel": {"mode": "公共交通", "duration_min": 65,
                "steps": ["步行 300 米", "地铁2号线（A → B，8 站）", "地铁10号线（B → C，2 站）"]},
     "warnings": ["太晚了"]}]}

# 说明里的 39 行。第 31 行行尾有一个空格（那一行正好 75 字节），不要删。
EXPECTED = [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'PRODID:-//travel-agent//itinerary//ZH',
    'CALSCALE:GREGORIAN',
    'METHOD:PUBLISH',
    'X-WR-CALNAME:科技周 + 外滩',
    'BEGIN:VEVENT',
    'UID:abc123-2026-11-21-1@travel-agent',
    'DTSTAMP:20261111T040000Z',
    'DTSTART:20261121T050500Z',
    'DTEND:20261121T054500Z',
    'SUMMARY:☕ 星巴克(国家会展中心1F店)',
    'LOCATION:星巴克(国家会展中心1F店)（诸光路1888号）',
    'DESCRIPTION:先来杯咖啡\\; 歇一下\\n评分 4.3 · 人均 30 元 · 营',
    ' 业 08:00-18:00\\n怎么去：步行 4 分钟\\n导航：https://uri.amap.co',
    ' m/marker?position=121.30\\,31.19&name=x\\n来自旅行管家',
    'URL:https://uri.amap.com/marker?position=121.30,31.19&name=x',
    'BEGIN:VALARM',
    'ACTION:DISPLAY',
    'DESCRIPTION:该出发去 星巴克(国家会展中心1F店) 了',
    'TRIGGER:-PT14M',
    'END:VALARM',
    'END:VEVENT',
    'BEGIN:VEVENT',
    'UID:abc123-2026-11-21-2@travel-agent',
    'DTSTAMP:20261111T040000Z',
    'DTSTART:20261121T153000Z',
    'DTEND:20261121T163000Z',
    'SUMMARY:🏞 外滩',
    'LOCATION:外滩',
    'DESCRIPTION:怎么去：地铁2号线 → 地铁10号线 65 分钟\\n⚠️ ',
    ' 太晚了\\n来自旅行管家',
    'BEGIN:VALARM',
    'ACTION:DISPLAY',
    'DESCRIPTION:该出发去 外滩 了',
    'TRIGGER:-PT75M',
    'END:VALARM',
    'END:VEVENT',
    'END:VCALENDAR',
]


def _unfold(text: str) -> str:
    return text.replace("\r\n ", "")


def test_matches_the_spec_vector_line_by_line():
    text = build_ics(ITINERARY, app_name="旅行管家", now=NOW)
    lines = text.split("\r\n")
    assert lines[-1] == ""  # 文件以 \r\n 结尾
    assert lines[:-1] == EXPECTED
    assert len(EXPECTED) == 39


def test_no_line_is_longer_than_75_bytes_and_folding_is_reversible():
    text = build_ics(ITINERARY, app_name="旅行管家", now=NOW)
    assert all(len(line.encode("utf-8")) <= 75 for line in text.split("\r\n"))
    flat = _unfold(text)
    assert "DESCRIPTION:怎么去：地铁2号线 → 地铁10号线 65 分钟\\n⚠️ 太晚了\\n来自旅行管家" in flat
    assert ("DESCRIPTION:先来杯咖啡\\; 歇一下\\n评分 4.3 · 人均 30 元 · 营业 08:00-18:00\\n怎么去：步行 4 分钟"
            "\\n导航：https://uri.amap.com/marker?position=121.30\\,31.19&name=x\\n来自旅行管家") in flat
    # URL 的值不转义
    assert "URL:https://uri.amap.com/marker?position=121.30,31.19&name=x" in flat


def test_event_stop_uses_event_page_and_access_note():
    it = {"id": "x", "date": "2026-11-21", "stops": [
        {"index": 1, "kind": "event", "name": "路演", "start": "14:00", "end": "15:00",
         "access": "需要观众通行证", "links": {"活动页": "https://example.test/e/1"}}]}
    flat = _unfold(build_ics(it, app_name="下一站", now=NOW))
    assert "X-WR-CALNAME:下一站" in flat  # 没有标题时用产品名
    assert "SUMMARY:📍 路演" in flat  # 没有图标时用 📍
    assert "DESCRIPTION:需要观众通行证\\n活动页：https://example.test/e/1\\n来自下一站" in flat
    assert "URL:https://example.test/e/1" in flat
    assert "TRIGGER:-PT10M" in flat  # 没有路程：提前 10 分钟


def test_reminder_is_clamped_and_broken_stops_are_skipped():
    it = {"id": "x", "date": "2026-11-21", "stops": [
        {"index": 1, "name": "远的", "start": "10:00", "end": "11:00", "travel": {"mode": "打车", "duration_min": 200}},
        {"index": 2, "name": "路线算失败的", "start": "12:00", "end": "13:00", "travel": {"error": "算不出来"}},
        {"index": 3, "name": "没有时间的", "start": "", "end": ""},
        {"index": 4, "name": "", "start": "14:00", "end": "15:00"}]}
    flat = _unfold(build_ics(it, app_name="旅行管家", now=NOW))
    assert flat.count("BEGIN:VEVENT") == 2  # 没时间、没名字的两站不导出，也不报错
    assert "TRIGGER:-PT120M" in flat  # 最多提前 120 分钟
    assert "怎么去：打车 200 分钟" in flat
    assert flat.count("怎么去") == 1  # 路线出错的那一站不写"怎么去"
    assert "DTSTART:20261121T020000Z" in flat and "DTEND:20261121T030000Z" in flat  # 北京时间 10:00 = UTC 02:00


def test_real_editor_guides_export_cleanly():
    guides = json.loads((Path(__file__).resolve().parents[2] / "seed" / "guides_editor.json").read_text(encoding="utf-8"))
    assert guides
    for guide in guides:
        itinerary = guide["itinerary"]
        text = build_ics(itinerary, app_name="旅行管家", now=NOW)
        lines = text.split("\r\n")
        assert lines[0] == "BEGIN:VCALENDAR" and lines[-2] == "END:VCALENDAR" and lines[-1] == ""
        assert all(len(line.encode("utf-8")) <= 75 for line in lines)
        assert text.count("BEGIN:VEVENT") == text.count("END:VEVENT") == len(itinerary["stops"])
        assert text.count("BEGIN:VALARM") == len(itinerary["stops"])


def test_calendar_includes_identical_ordered_transit_details_and_mode_navigation():
    from app.tools.amap import _transit_details
    from tests.unit.test_route_details import transit_fixture

    it = deepcopy(ITINERARY)
    travel = it["stops"][1]["travel"]
    travel["details"] = _transit_details(transit_fixture())
    travel["nav_link"] = "https://uri.amap.com/navigation?from=121.30,31.20&to=121.40,31.20&mode=bus"
    it["stops"][1]["links"] = {"高德地图": "https://uri.amap.com/marker?position=121.40,31.20"}
    text = build_ics(it, app_name="下一站", now=NOW)
    flat = _unfold(text)
    assert "交通步骤（高德地图）：" in flat
    previous = -1
    for index, detail in enumerate(travel["details"], start=1):
        position = flat.index(f"{index}. {detail['text']}")
        assert position > previous
        previous = position
    assert "2号口" in flat and "4号口" in flat and "甲站上车" in flat and "丙站下车" in flat
    assert "URL:" + travel["nav_link"] in flat
    assert "marker?position=121.40" not in flat
    assert "TRIGGER:-PT75M" in flat  # 提醒和站点时间仍以原行程为准。
    assert all(len(line.encode("utf-8")) <= 75 for line in text.split("\r\n"))


def test_calendar_missing_ports_and_road_instructions_remain_explicit():
    from app.tools.amap import _transit_details, _road_details

    it = deepcopy(ITINERARY)
    it["stops"][0]["travel"]["details"] = _road_details({"distance": "200", "steps": []}, "walk")
    it["stops"][1]["travel"]["details"] = _transit_details({"segments": [{"bus": {"buslines": [{"name": "地铁2号线", "type": "地铁线路"}]}}]})
    flat = _unfold(build_ics(it, app_name="下一站", now=NOW))
    assert "200 米" in flat and "具体走法高德未提供" in flat
    assert "地铁入口高德未提供" in flat and "地铁出口高德未提供" in flat
    assert "上车站高德未提供" in flat and "下车站高德未提供" in flat


def test_details_and_new_navigation_do_not_change_legacy_vector_when_absent_or_empty():
    for value in (None, [], {}, "not a list", [None, {}, {"text": []}]):
        it = deepcopy(ITINERARY)
        for stop in it["stops"]:
            stop["travel"]["details"] = value
            stop["travel"]["nav_link"] = "https://uri.amap.com/navigation?mode=walk"
        assert build_ics(it, app_name="旅行管家", now=NOW).split("\r\n")[:-1] == EXPECTED


def test_transport_detail_text_is_escaped_and_unsafe_navigation_not_exported():
    it = deepcopy(ITINERARY)
    it["stops"][0]["travel"].update(details=[{"kind": "walk", "text": "步行,转弯;继续\\前进\rURL:伪造"}], nav_link="javascript:alert(1)")
    flat = _unfold(build_ics(it, app_name="下一站", now=NOW))
    assert "步行\\,转弯\\;继续\\\\前进\\nURL:伪造" in flat
    assert "javascript:" not in flat and "\rURL:伪造" not in flat
    assert "URL:https://uri.amap.com/marker?position=121.30,31.19&name=x" in flat


def test_failed_route_does_not_export_stale_details_or_navigation():
    it = deepcopy(ITINERARY)
    it["stops"][1]["travel"].update(error="失败", details=[{"kind": "subway", "text": "过期路线"}], nav_link="https://uri.amap.com/navigation?mode=bus")
    flat = _unfold(build_ics(it, app_name="下一站", now=NOW))
    assert "过期路线" not in flat and "mode=bus" not in flat


def test_short_distance_estimate_keeps_honest_source_in_calendar():
    it = deepcopy(ITINERARY)
    it["stops"][0]["travel"].update(estimated=True, source="坐标估算", details=[{"kind": "notice", "text": "当前仅按坐标估算，请打开导航核实"}])
    flat = _unfold(build_ics(it, app_name="下一站", now=NOW))
    assert "交通步骤（坐标估算）：" in flat
    assert "交通步骤（高德地图）：" not in flat
