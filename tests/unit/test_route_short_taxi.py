"""很近的两站不打车：一公里以内改成步行。用假的高德返回，不联网。"""

import asyncio

from app.tools import amap


def _run(a, b, mode, monkeypatch):
    asked = []

    async def fake_get(path, params, ttl=None):
        asked.append(path)
        return {"route": {"taxi_cost": "27", "paths": [{"distance": "900", "cost": {"duration": "600"}, "steps": []}]}}

    monkeypatch.setattr(amap, "_get", fake_get)
    result = asyncio.run(amap.route_between(a, b, mode=mode, city="上海"))
    return asked, result


def test_driving_between_neighbours_becomes_walking(monkeypatch):
    bund = {"name": "外滩", "location": "121.490060,31.242896"}
    deck = {"name": "外滩-观景平台", "location": "121.492127,31.238516"}  # 直线约 500 米
    asked, result = _run(bund, deck, "driving", monkeypatch)
    assert asked == ["/v5/direction/walking"]
    assert result["mode"] == "步行" and "fee_yuan" not in result


def test_driving_far_away_stays_driving(monkeypatch):
    expo = {"name": "国家会展中心", "location": "121.302000,31.190000"}
    bund = {"name": "外滩", "location": "121.490060,31.242896"}  # 直线约 18 公里
    asked, result = _run(expo, bund, "driving", monkeypatch)
    assert asked == ["/v5/direction/driving"]
    assert result["mode"] == "打车" and result["fee_yuan"] == 27
