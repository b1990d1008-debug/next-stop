"""活动雷达和排行程的真实接口测试（会花几次高德额度；没配 AMAP_WEB_KEY 时跳过）。"""

import asyncio
import os
from types import SimpleNamespace

import pytest

from app import model_config  # noqa: F401  会顺便读取 .env
from app.tools import find_events, save_itinerary, search_places

pytestmark = pytest.mark.skipif(not os.getenv("AMAP_WEB_KEY"), reason="没有配置 AMAP_WEB_KEY")


def run(coro):
    return asyncio.run(coro)


def test_find_events_ai_agent_on_hackathon_day():
    r = run(find_events("2026-11-21", ["AI Agent"], start_time="13:00"))
    assert r["count"] >= 1
    ids = [e["id"] for e in r["events"]]
    assert "hk26-1121-pitch" in ids  # 黑客松 AI+Agent 路演


def test_save_itinerary_computes_times():
    cafe = run(search_places("咖啡", near="国家会展中心", limit=1))["places"][0]
    ctx = SimpleNamespace(state={}, session=SimpleNamespace(id="test-session", user_id="tester"))
    r = run(
        save_itinerary(
            ctx,
            date="2026-11-21",
            start_time="13:30",
            start_point="国家会展中心",
            stops=[
                {"ref": "hk26-1121-pitch", "stay_min": 60, "note": "看路演"},
                {"ref": cafe["id"], "stay_min": 40},
            ],
        )
    )
    assert "error" not in r, r
    it = ctx.state["itinerary"]
    assert it["stops"][0]["start"] == "14:00"  # 活动按开始时间
    assert it["stops"][0]["end"] == "15:00"
    assert it["stops"][1]["start"] >= "15:00"
    assert "| 时间 | 安排 |" in r["markdown"]
