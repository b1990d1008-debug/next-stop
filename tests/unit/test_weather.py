"""天气预报缺少某天数据时，其它有效日期仍然可用；不调用外部服务。"""

import asyncio
from copy import deepcopy
from unittest.mock import AsyncMock

import pytest

from app.tools import weather


@pytest.fixture
def forecast(monkeypatch):
    data = {"daily": {
        "time": ["2026-11-12", "2026-11-13", "2026-11-14"],
        "weather_code": [0, 3, 61],
        "temperature_2m_min": [0.0, 8.2, 9.2],
        "temperature_2m_max": [12.3, 15.6, 18.1],
        "precipitation_probability_max": [0, 30, 75],
    }}
    monkeypatch.setattr(weather.storage, "cache_get", lambda key: deepcopy(data))

    def reject_network(*args, **kwargs):
        raise AssertionError("离线测试不应发出天气请求")

    monkeypatch.setattr(weather.httpx, "AsyncClient", reject_network)
    monkeypatch.setattr(weather, "_geocode", AsyncMock(return_value={
        "location": "121.47,31.23", "adcode": "310000", "address": "上海市",
    }))
    monkeypatch.setattr(weather, "_amap_weather", AsyncMock(side_effect=reject_network))
    return data


@pytest.mark.parametrize("field", ["weather_code", "temperature_2m_min", "temperature_2m_max"])
def test_incomplete_day_does_not_discard_other_days(forecast, field):
    forecast["daily"][field][1] = None

    result = asyncio.run(weather.get_weather("上海"))

    assert "error" not in result
    assert result["source"] == "Open-Meteo"
    assert result["days"] == [
        {"date": "2026-11-12", "weather": "晴", "temp": "0~12°C", "rain_chance": "0%", "rainy": False},
        {"date": "2026-11-14", "weather": "小雨", "temp": "9~18°C", "rain_chance": "75%", "rainy": True},
    ]
    weather._amap_weather.assert_not_awaited()


def test_null_horizon_day_does_not_break_requested_valid_date(forecast):
    for field in ("weather_code", "temperature_2m_min", "temperature_2m_max"):
        forecast["daily"][field][-1] = None

    result = asyncio.run(weather.get_weather("上海", date="2026-11-13"))

    assert "error" not in result
    assert result["days"] == [
        {"date": "2026-11-13", "weather": "阴", "temp": "8~16°C", "rain_chance": "30%", "rainy": False},
    ]
    weather._amap_weather.assert_not_awaited()


def test_optional_rain_probability_can_still_be_null(forecast):
    forecast["daily"]["precipitation_probability_max"][0] = None

    result = asyncio.run(weather.get_weather("上海", date="2026-11-12"))

    assert result["days"] == [
        {"date": "2026-11-12", "weather": "晴", "temp": "0~12°C", "rain_chance": None, "rainy": False},
    ]


def test_all_incomplete_days_report_no_forecast(forecast):
    forecast["daily"]["weather_code"] = [None, None, None]

    result = asyncio.run(weather.get_weather("上海", date="2026-11-12"))

    assert result["days"] == []
    assert result["tip"] == "暂时查不到天气"
    assert "error" not in result
