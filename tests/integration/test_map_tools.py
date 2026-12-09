"""地图和天气工具的真实接口测试（会花几次高德调用额度；没配 AMAP_WEB_KEY 时自动跳过）。

运行：uv run pytest tests/integration/test_map_tools.py -q
"""

import asyncio
import os

import pytest

from app import model_config  # noqa: F401  会顺便读取 .env
from app.tools import get_weather, plan_route, search_places

pytestmark = pytest.mark.skipif(
    not os.getenv("AMAP_WEB_KEY"), reason="没有配置 AMAP_WEB_KEY"
)


def run(coro):
    return asyncio.run(coro)


def test_search_places_near():
    r = run(search_places("咖啡", city="上海", near="国家会展中心", radius_m=1500, limit=3))
    assert "error" not in r, r
    assert r["count"] >= 1
    p = r["places"][0]
    assert p["name"] and p["location"]
    assert "高德地图" in p["links"]


def test_plan_route_auto_walking_and_transit():
    near = run(plan_route("久光百货", "静安寺", mode="auto"))
    assert "error" not in near, near
    assert near["mode"] == "步行" and near["duration_min"] > 0
    far = run(plan_route("静安寺", "国家会展中心", mode="auto"))
    assert "error" not in far, far
    assert far["mode"] == "公共交通" and far["steps"]


def test_weather():
    r = run(get_weather("上海"))
    assert "error" not in r, r
    assert len(r["days"]) >= 3
