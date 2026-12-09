"""高德坏价格按缺资料处理，不能被当作退款或零元参考价。"""

from unittest.mock import AsyncMock

import pytest

from app import storage
from app.tools import amap
from app.tools.itinerary import cost_breakdown


@pytest.mark.parametrize("value", [
    pytest.param(-1, id="negative-number"),
    pytest.param("-1", id="negative-text"),
    pytest.param(float("-inf"), id="negative-infinity"),
    pytest.param("-inf", id="negative-infinity-text"),
    pytest.param(float("inf"), id="infinity"),
    pytest.param(float("nan"), id="not-a-number"),
    pytest.param(True, id="true"),
    pytest.param(False, id="false"),
    pytest.param(10**400, id="overflow-number"),
    pytest.param(10000, id="existing-upper-bound"),
    pytest.param("78574.00", id="property-price"),
    pytest.param(None, id="missing"),
    pytest.param("", id="empty"),
    pytest.param([], id="empty-list"),
    pytest.param({}, id="object"),
    pytest.param("价格待确认", id="unknown-text"),
])
def test_invalid_cost_is_missing_instead_of_a_price(value):
    assert amap._per_person(value) is None


@pytest.mark.parametrize("value,expected", [
    (0, 0.0), ("0", 0.0), ("0.00", 0.0),
    (128.4, 128.4), ("128.40", 128.4), (9999.99, 9999.99),
])
def test_valid_zero_and_reference_prices_are_preserved(value, expected):
    assert amap._per_person(value) == expected


def test_numeric_overflow_does_not_break_the_whole_search_result():
    assert amap._num(10**400) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", [
    pytest.param(-25, id="negative"),
    pytest.param(float("-inf"), id="negative-infinity"),
    pytest.param(True, id="boolean"),
    pytest.param(10**400, id="overflow"),
])
async def test_search_omits_bad_price_before_storage_and_cost_sum(guide_database, monkeypatch, bad):
    def poi(id, cost):
        return {"id": id, "name": "测试店" + id, "location": "121.47,31.23",
                "type": "餐饮服务;中餐厅;中餐厅", "business": {"cost": cost}}

    get = AsyncMock(return_value={"pois": [poi("bad", bad), poi("known", "50.00"), poi("zero", "0")]})
    monkeypatch.setattr(amap, "_get", get)
    result = await amap.search_places("测试餐厅", city="上海")

    assert result["count"] == 3 and "error" not in result
    assert "cost_per_person" not in result["places"][0]
    assert "cost_per_person" not in storage.get_place("bad")
    assert storage.get_place("known")["cost_per_person"] == 50.0
    assert storage.get_place("zero")["cost_per_person"] == 0.0
    assert cost_breakdown(result["places"])["total"] == 50.0
    get.assert_awaited_once()
