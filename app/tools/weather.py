"""天气工具：Open-Meteo（免费、不用注册，能查未来 16 天）。

地点的坐标用高德查。Open-Meteo 连不上时，退回高德天气（只有未来 4 天左右）。
"""

import logging
import json
from typing import Any

import httpx

from .. import storage
from .amap import COORD_RE, AmapError, _city, _geocode, _get, resolve_place

# Open-Meteo 的天气代码（WMO 标准）→ 中文
WEATHER_CODES = {
    0: "晴",
    1: "晴转多云",
    2: "多云",
    3: "阴",
    45: "雾",
    48: "雾",
    51: "小毛毛雨",
    53: "毛毛雨",
    55: "毛毛雨",
    56: "冻毛毛雨",
    57: "冻毛毛雨",
    61: "小雨",
    63: "中雨",
    65: "大雨",
    66: "冻雨",
    67: "冻雨",
    71: "小雪",
    73: "中雪",
    75: "大雪",
    77: "雪粒",
    80: "阵雨",
    81: "阵雨",
    82: "强阵雨",
    85: "阵雪",
    86: "阵雪",
    95: "雷阵雨",
    96: "雷阵雨伴冰雹",
    99: "雷阵雨伴冰雹",
}
RAIN_CODES = {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99}


async def _open_meteo(location: str) -> list[dict]:
    lng, lat = location.split(",")
    params = {
        "latitude": lat,
        "longitude": lng,
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "timezone": "Asia/Shanghai",
        "forecast_days": 16,
    }
    cache_key = "openmeteo:" + json.dumps(params, sort_keys=True)
    data = storage.cache_get(cache_key)
    if data is None:
        async with httpx.AsyncClient(timeout=12) as client:
            resp = await client.get("https://api.open-meteo.com/v1/forecast", params=params)
        resp.raise_for_status()
        data = resp.json()
        storage.cache_set(cache_key, data, 3 * 3600)
    d = data["daily"]
    days = []
    for i, date in enumerate(d["time"]):
        code = d["weather_code"][i]
        low = d["temperature_2m_min"][i]
        high = d["temperature_2m_max"][i]
        # 预报末尾可能还没有完整数据，只跳过这一天，保留其余有效预报。
        if code is None or low is None or high is None:
            continue
        rain = d["precipitation_probability_max"][i]
        days.append(
            {
                "date": date,
                "weather": WEATHER_CODES.get(code, "未知"),
                "temp": f"{round(low)}~{round(high)}°C",
                "rain_chance": f"{rain}%" if rain is not None else None,
                "rainy": code in RAIN_CODES or (rain or 0) >= 60,
            }
        )
    return days


async def _amap_weather(adcode: str) -> list[dict]:
    data = await _get(
        "/v3/weather/weatherInfo", {"city": adcode, "extensions": "all"}, ttl=3 * 3600
    )
    casts = ((data.get("forecasts") or [{}])[0]).get("casts") or []
    return [
        {
            "date": c["date"],
            "weather": c["dayweather"] if c["dayweather"] == c["nightweather"] else f"{c['dayweather']}转{c['nightweather']}",
            "temp": f"{c['nighttemp']}~{c['daytemp']}°C",
            "rainy": "雨" in c["dayweather"] + c["nightweather"],
        }
        for c in casts
    ]


async def get_weather(city: str = "上海", date: str = "") -> dict:
    """查天气预报（今天起 16 天以内）。安排户外活动前先查；下雨就多安排室内的。

    Args:
        city: 城市或具体地点，例如"上海""杭州西湖"；也可以直接给坐标"经度,纬度"。
        date: 哪一天，格式 YYYY-MM-DD；留空就返回未来 7 天。

    Returns:
        每天的天气、气温、降雨概率，以及是否可能下雨（rainy）。
    """
    try:
        try:
            by_coord = bool(COORD_RE.match(city or ""))
            # 给的是坐标：直接用这个点查天气，地名用"某某附近"
            place = await resolve_place(city) if by_coord else await _geocode(city)
            source = "Open-Meteo"
            try:
                days = await _open_meteo(place["location"])
            except (httpx.HTTPError, KeyError, ValueError):
                if not place.get("adcode"):
                    raise
                days = await _amap_weather(place["adcode"])
                source = "高德天气"
        except (AmapError, httpx.HTTPError, KeyError, ValueError) as e:
            return {"error": str(e) or type(e).__name__}

        label = place["name"] if by_coord else place.get("address") or _city(city)
        result: dict[str, Any] = {"place": label, "source": source}
        if date:
            picked = [d for d in days if d["date"] == date]
            if not picked:
                result["tip"] = (
                    f"{date} 还查不到预报（目前能查到 {days[0]['date']} 到 {days[-1]['date']}）"
                    if days
                    else "暂时查不到天气"
                )
            result["days"] = picked
        else:
            result["days"] = days[:7]
        return result
    except Exception:
        logging.getLogger(__name__).exception("工具 %s 出错", "get_weather")
        return {"error": "这一步内部出错了，请换个说法再试一次"}
