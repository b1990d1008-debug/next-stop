"""顺路补位和长期记忆（顺路要调高德；没配 AMAP_WEB_KEY 时跳过那个测试）。"""

import asyncio
import os
from types import SimpleNamespace

import pytest

from app import model_config  # noqa: F401  会顺便读取 .env
from app import storage
from app.tools import (
    find_along_route,
    forget_preferences,
    load_profile_callback,
    remember_preferences,
    save_itinerary,
)


def ctx(session_id: str, user_id: str = "pytest-user") -> SimpleNamespace:
    return SimpleNamespace(state={}, session=SimpleNamespace(id=session_id, user_id=user_id))


@pytest.mark.skipif(not os.getenv("AMAP_WEB_KEY"), reason="没有配置 AMAP_WEB_KEY")
def test_along_route_finds_coffee_on_walk():
    c = ctx("pytest-along")
    r = asyncio.run(
        save_itinerary(
            c, date="2026-11-14", start_time="14:00", start_point="久光百货",
            stops=[{"ref": "静安寺", "stay_min": 30}, {"ref": "静安嘉里中心", "stay_min": 30}],
            transport="walking",
        )
    )
    assert "error" not in r, r
    a = asyncio.run(find_along_route(c, to_stop=2, keywords="咖啡"))
    assert "error" not in a, a
    assert a["count"] >= 1
    assert "咖啡" in c.state["itinerary"]["stops"][1]["along"]


def test_memory_merge_load_forget():
    c = ctx("pytest-mem-1")
    remember_preferences(c, interests=["AI Agent"], food="不吃辣")
    remember_preferences(c, interests=["咖啡", "AI Agent"])
    assert c.state["user:profile"]["interests"] == ["AI Agent", "咖啡"]
    c2 = ctx("pytest-mem-2")
    load_profile_callback(c2)
    assert c2.state["user:profile"]["food"] == "不吃辣"
    forget_preferences(c2)
    assert storage.get_profile("pytest-user") == {}
