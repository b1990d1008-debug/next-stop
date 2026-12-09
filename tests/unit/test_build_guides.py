"""精选构建必须保持固定地点、限制候选尝试并避免写出半成品。"""

import asyncio
from copy import deepcopy
import json
from unittest.mock import AsyncMock

import pytest

from scripts import build_guides as build


@pytest.fixture
def recipe():
    return {"id": "ge-test", "title": "测试精选", "tagline": "测试文字", "tags": ["咖啡"],
            "start_point": "测试起点", "start_time": "14:00", "transport": "walking",
            "stops": [{"name": "固定地点", "expect": "固定地点", "stay_min": 40, "note": "固定"},
                      {"search": "咖啡", "near": "固定地点", "stay_min": 50, "note": "歇脚"}]}


def place(id, rating=4.5, distance=10, **extra):
    return {"id": id, "name": id, "rating": rating, "distance_m": distance, "open_week": "24小时营业", **extra}


def test_fixed_name_mismatch_stops_before_routes(recipe, monkeypatch):
    monkeypatch.setattr(build, "search_places", AsyncMock(return_value={"places": [place("另一个地点")]}))
    compute = AsyncMock()
    monkeypatch.setattr(build, "compute_itinerary", compute)
    with pytest.raises(build.BuildError, match="第 1 站.*要求包含 固定地点"):
        asyncio.run(build.build_one(recipe, "2026-11-14"))
    compute.assert_not_called()


def test_rank_filter_and_try_next_candidate(recipe, sample_itinerary, monkeypatch):
    search = AsyncMock(side_effect=[{"places": [place("固定地点")]}, {"places": [
        place("低分", 4.2), place("没时间", open_week=""), place("远", 4.8, 50),
        place("近", 4.8, 10), place("备选", 4.3),
    ]}])
    monkeypatch.setattr(build, "search_places", search)
    chosen = []

    async def compute(**kw):
        chosen.append(kw["stops"][1]["ref"])
        it = deepcopy(sample_itinerary)
        if chosen[-1] == "近":
            it["stops"][1]["warnings"] = ["当天未开门"]
        return it

    monkeypatch.setattr(build, "compute_itinerary", compute)
    guide, rows = asyncio.run(build.build_one(recipe, "2026-11-14"))
    assert chosen == ["近", "远"]
    assert guide["kind"] == "editor" and len(rows) == 2
    assert search.call_args.kwargs["radius_m"] == 1000
    assert search.call_args.kwargs["limit"] == 8


def test_five_candidate_limit(recipe, sample_itinerary, monkeypatch):
    monkeypatch.setattr(build, "search_places", AsyncMock(side_effect=[
        {"places": [place("固定地点")]}, {"places": [place(f"候选{i}") for i in range(8)]},
    ]))
    bad = deepcopy(sample_itinerary)
    bad["stops"][1]["warnings"] = ["未开门"]
    compute = AsyncMock(return_value=bad)
    monkeypatch.setattr(build, "compute_itinerary", compute)
    with pytest.raises(build.BuildError, match="候选均失败"):
        asyncio.run(build.build_one(recipe, "2026-11-14"))
    assert compute.call_count == 5


def test_fixed_warning_is_not_replaced(recipe, sample_itinerary, monkeypatch):
    monkeypatch.setattr(build, "search_places", AsyncMock(side_effect=[
        {"places": [place("固定地点")]}, {"places": [place("咖啡1"), place("咖啡2")]},
    ]))
    bad = deepcopy(sample_itinerary)
    bad["stops"][0]["warnings"] = ["当天关闭"]
    compute = AsyncMock(return_value=bad)
    monkeypatch.setattr(build, "compute_itinerary", compute)
    with pytest.raises(build.BuildError, match="固定地点.*当天关闭"):
        asyncio.run(build.build_one(recipe, "2026-11-14"))
    assert compute.call_count == 1


def test_route_error_cannot_be_published(recipe, sample_itinerary, monkeypatch):
    monkeypatch.setattr(build, "search_places", AsyncMock(side_effect=[
        {"places": [place("固定地点")]}, {"places": [place("咖啡1")]},
    ]))
    sample_itinerary["stops"][1]["travel"] = {"error": "路线服务失败"}
    monkeypatch.setattr(build, "compute_itinerary", AsyncMock(return_value=sample_itinerary))
    with pytest.raises(build.BuildError, match="第 2 站.*路线失败"):
        asyncio.run(build.build_one(recipe, "2026-11-14"))


def test_failed_batch_does_not_touch_existing_output(recipe, tmp_path, monkeypatch):
    source = tmp_path / "recipes.json"
    source.write_text(json.dumps([recipe, recipe]))
    target = tmp_path / "guides_editor.json"
    target.write_text("previous-version")
    monkeypatch.setattr(build, "build_one", AsyncMock(side_effect=[({}, []), build.BuildError("第二份失败")]))
    with pytest.raises(build.BuildError, match="第二份失败"):
        asyncio.run(build.build_all(source, target))
    assert target.read_text() == "previous-version"
    assert not target.with_suffix(".json.tmp").exists()
