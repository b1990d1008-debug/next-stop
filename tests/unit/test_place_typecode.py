"""高德分类沿真实解析、缓存和行程计算传递；只用离线输入与临时库。"""

from copy import deepcopy
from unittest.mock import AsyncMock

import pytest

from app import storage
from app.tools import amap, itinerary


def poi(**extra):
    return {"id": "B0TYPECODE", "name": "离线解析样本", "type": "餐饮服务;中餐厅;四川菜",
            "location": "121.470000,31.230000", "cityname": "上海市", "business": {}, **extra}


@pytest.mark.parametrize("code", ["050100", "110101", "140100", "140200", "140400", "140600", "140700", "060100", "110101|050100"])
def test_amap_parser_preserves_supplied_typecode_without_reclassifying_text(code):
    original = poi(typecode=code)
    before = deepcopy(original)
    parsed = amap._place(original, "上海")
    baseline = amap._place(poi(), "上海")
    assert parsed["typecode"] == code
    assert parsed["type_full"] == original["type"]
    # 新增字段不能反过来改已有分类文字和图标，尤其不能靠名称补出分类代码。
    assert parsed["category"] == baseline["category"] == "中餐厅"
    assert parsed["icon"] == baseline["icon"] == "🍜"
    assert "kind" not in parsed and original == before


@pytest.mark.parametrize("extra", [{}, {"typecode": None}, {"typecode": ""}, {"typecode": []}, {"typecode": 50100}])
def test_missing_or_nontext_amap_typecode_is_not_invented(extra):
    parsed = amap._place(poi(**extra), "上海")
    assert "typecode" not in parsed
    assert parsed["category"] == "中餐厅" and parsed["icon"] == "🍜"


@pytest.mark.asyncio
async def test_computed_stops_preserve_cache_typecode_kind_and_category(guide_database, monkeypatch):
    raw = [
        poi(id="B0TYPEFOOD", typecode="050100"),
        poi(id="B0TYPESCENIC", name="景点离线样本", type="风景名胜;公园广场;公园", typecode="110101"),
        poi(id="B0TYPEMUSEUM", name="场馆离线样本", type="科教文化服务;博物馆;博物馆", typecode="140100"),
        poi(id="B0TYPELEGACY", name="旧缓存无代码样本", type="风景名胜;公园广场;公园"),
    ]
    places = [amap._place(record, "上海") for record in raw]
    storage.save_places(places)
    original_cache = {place["id"]: storage.get_place(place["id"]) for place in places}
    weather = AsyncMock(return_value={"days": []})
    route = AsyncMock(return_value={"duration_min": 5, "distance_m": 200, "mode": "步行"})
    search = AsyncMock(side_effect=AssertionError("已缓存地点不应再搜索"))
    resolve = AsyncMock(side_effect=AssertionError("字典出发点不应请求解析"))
    monkeypatch.setattr(itinerary, "get_weather", weather)
    monkeypatch.setattr(itinerary, "route_between", route)
    monkeypatch.setattr(itinerary, "search_places", search)
    monkeypatch.setattr(itinerary, "resolve_place", resolve)

    result = await itinerary.compute_itinerary(
        date="2026-11-15", start_time="10:00",
        start_point={"name": "离线出发点", "location": "121.460000,31.230000"},
        # 即使调用参数夹带伪分类，也只接受从地点缓存解析出的原始代码。
        stops=[{"ref": place["id"], "stay_min": 30, "typecode": "999999"} for place in places],
        city="上海", transport="walking", itinerary_id="typecode-offline-itinerary",
    )

    assert "error" not in result
    assert [stop["id"] for stop in result["stops"]] == [place["id"] for place in places]
    for stop, place in zip(result["stops"], places):
        assert stop["kind"] == "place"
        assert stop["type_full"] == place["type_full"]
        assert stop["category"] == place["category"] and stop["icon"] == place["icon"]
        if "typecode" in place:
            assert stop["typecode"] == place["typecode"]
        else:
            assert "typecode" not in stop
        assert storage.get_place(place["id"]) == original_cache[place["id"]]
    assert result["total_travel_min"] == 20
    assert result["stops"][0]["start"] == "10:05" and result["end_time"] == "12:20"
    assert route.await_count == len(places)
    weather.assert_awaited_once_with("上海", "2026-11-15")
    search.assert_not_awaited()
    resolve.assert_not_awaited()
