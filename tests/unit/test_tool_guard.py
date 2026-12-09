"""工具参数出错时可纠正，不联网、不调模型、不碰真实数据库。"""

import asyncio
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from google.adk.tools import FunctionTool

from app import storage
from app.tools import amap, itinerary, memory


@pytest.mark.parametrize("field,aliases,value", [
    ("ref", ("id", "place_id", "poi_id", "event_id", "name", "place", "title"), "测试地点"),
    ("stay_min", ("stay", "duration", "duration_min", "minutes"), 60),
    ("note", ("notes", "tip", "reason"), "测试亮点"),
    ("start_at", ("start", "start_time", "time"), "10:00"),
])
def test_stop_aliases_and_formal_field_priority(field, aliases, value):
    for alias in aliases:
        data = {alias: value}
        if field != "ref":
            data["ref"] = "测试地点"
        original = deepcopy(data)
        stops, error = itinerary.normalize_stops([data])
        assert not error and getattr(stops[0], field) == value
        assert data == original
        formal = 30 if field == "stay_min" else "正式值"
        stops, error = itinerary.normalize_stops([{**data, field: formal}])
        assert not error and getattr(stops[0], field) == formal


@pytest.mark.parametrize("value,expected", [("60", 60), (60.0, 60), (60, 60), (None, 0), ("bad", 0), ([], 0), (float("inf"), 0)])
def test_stop_duration(value, expected):
    stops, error = itinerary.normalize_stops([{"ref": "测试地点", "stay_min": value}])
    assert not error and stops[0].stay_min == expected


def test_stop_string_and_existing_model():
    existing = itinerary.Stop(ref="已有地点")
    stops, error = itinerary.normalize_stops(["测试地点", existing])
    assert not error and stops[0].ref == "测试地点" and stops[1] is existing


@pytest.mark.parametrize("bad", [None, {}, [], [123], [{"ref": ""}], [{"ref": "  "}], [{"ref": None}], [{"ref": "地点", "note": []}]])
def test_invalid_stops_never_raise(bad):
    stops, error = itinerary.normalize_stops(bad)
    assert stops == [] and error


def test_missing_ref_reports_index_and_example():
    stops, error = itinerary.normalize_stops(["第一站", {"note": "x"}])
    assert not stops and "第 2 项" in error and "例如" in error


def test_compute_invalid_stops_before_any_lookup(monkeypatch):
    resolve = AsyncMock(side_effect=AssertionError("不应联网"))
    lookup = Mock(side_effect=AssertionError("不应先查出发点"))
    monkeypatch.setattr(itinerary, "resolve_place", resolve)
    monkeypatch.setattr(storage, "get_place", lookup)
    result = asyncio.run(itinerary.compute_itinerary(
        date="2026-11-11", start_time="10:00", start_point="测试起点",
        stops=[{"note": "x"}], itinerary_id="test-id",
    ))
    assert "error" in result
    resolve.assert_not_called()
    lookup.assert_not_called()


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "test.db")
    return SimpleNamespace(state={}, session=SimpleNamespace(id="test-session", user_id="test-user"))


def test_empty_preferences_do_not_write(ctx, monkeypatch):
    save = Mock(side_effect=AssertionError("空偏好不得写库"))
    monkeypatch.setattr(storage, "save_profile", save)
    result = memory.remember_preferences(ctx)
    assert "error" in result and result["remembered"] == {}
    assert "food=" in result["error"]
    assert "user:profile" not in ctx.state
    assert storage.get_profile("test-user") == {}
    save.assert_not_called()


def test_whitespace_does_not_overwrite_existing_preferences(ctx, monkeypatch):
    profile = {"food": "不吃辣"}
    ctx.state["user:profile"] = dict(profile)
    storage.save_profile("test-user", profile)
    save = Mock(side_effect=AssertionError("空偏好不得写库"))
    monkeypatch.setattr(storage, "save_profile", save)
    result = memory.remember_preferences(ctx, interests=" 、，, \t", food="  ")
    assert "error" in result and result["remembered"] == {"饮食": "不吃辣"}
    assert ctx.state["user:profile"] == storage.get_profile("test-user") == profile
    save.assert_not_called()


@pytest.mark.parametrize("interests", ["咖啡、看展", "咖啡，看展", "咖啡,看展", "咖啡 看展"])
def test_string_interests_are_split_and_saved(ctx, interests):
    result = memory.remember_preferences(ctx, interests=interests)
    assert result == {"remembered": {"兴趣": ["咖啡", "看展"]}}
    assert ctx.state["user:profile"] == storage.get_profile("test-user") == {"interests": ["咖啡", "看展"]}


def test_unexpected_search_error_is_returned_and_logged(monkeypatch, caplog):
    monkeypatch.setattr(amap, "_get", AsyncMock(side_effect=RuntimeError("离线测试异常")))
    result = asyncio.run(amap.search_places("咖啡"))
    assert result == {"error": "这一步内部出错了，请换个说法再试一次"}
    assert "search_places" in caplog.text and "RuntimeError" in caplog.text


def test_adk_wrong_preference_name_can_be_corrected(ctx):
    tool = FunctionTool(memory.remember_preferences)
    wrong = asyncio.run(tool.run_async(args={"dietary": ["不吃辣"]}, tool_context=ctx))
    assert "error" in wrong and "user:profile" not in ctx.state
    corrected = asyncio.run(tool.run_async(args={"food": "不吃辣"}, tool_context=ctx))
    assert corrected == {"remembered": {"饮食": "不吃辣"}}
    assert storage.get_profile("test-user") == {"food": "不吃辣"}


def test_adk_missing_stop_ref_does_not_abort(ctx, monkeypatch):
    resolve = AsyncMock(side_effect=AssertionError("不应联网"))
    monkeypatch.setattr(itinerary, "resolve_place", resolve)
    result = asyncio.run(FunctionTool(itinerary.save_itinerary).run_async(args={
        "date": "2026-11-11", "start_time": "10:00", "start_point": "测试起点",
        "stops": [{"ref": "第一站"}, {"note": "x"}],
    }, tool_context=ctx))
    assert "第 2 项" in result["error"] and "例如" in result["error"]
    assert "itinerary" not in ctx.state
    resolve.assert_not_called()
