"""小红书链接修复、默认午晚餐时间规则与热门餐厅预约提醒离线单测。"""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from app import finish
from app.tools import amap, itinerary

ROOT = Path(__file__).resolve().parents[2]


def test_xiaohongshu_links_use_trailing_slash_everywhere():
    links = amap._links("武康大楼", "121.43,31.20", "上海")
    assert links["小红书"].startswith("https://www.xiaohongshu.com/search_result/?keyword=")
    for seed_file in ("seed/guides_editor.json", "seed/postcards_seed.json"):
        raw = (ROOT / seed_file).read_text(encoding="utf-8")
        assert "xiaohongshu.com/search_result?keyword=" not in raw
        assert "xiaohongshu.com/search_result/?keyword=" in raw
    app_js = (ROOT / "frontend/static/app.js").read_text(encoding="utf-8")
    assert "xhsdiscover://search/result?keyword=" in app_js
    assert 'rel="noopener noreferrer" referrerpolicy="no-referrer"' in app_js
    assert "normalizeXhsUrl" in app_js


@pytest.mark.parametrize("info,expected", [
    ({"kind": "place", "icon": "🍜", "category": "中餐厅", "type_full": "餐饮服务;中餐厅;本帮菜",
      "rating": 4.8, "cost_per_person": 160, "tel": "021-62480001"}, True),
    ({"kind": "place", "icon": "🍜", "category": "西餐厅", "type_full": "餐饮服务;外国餐厅;西餐厅",
      "rating": 4.3, "cost_per_person": 220, "tel": None}, True),
    ({"kind": "place", "icon": "🍜", "category": "快餐厅", "type_full": "餐饮服务;快餐厅;小吃快餐",
      "rating": 4.9, "cost_per_person": 35, "tel": "021-12345678"}, False),
    ({"kind": "place", "icon": "🍜", "category": "中餐厅", "type_full": "餐饮服务;中餐厅;家常菜",
      "rating": 4.2, "cost_per_person": 90, "tel": "021-12345678"}, False),
    ({"kind": "place", "icon": "☕", "category": "咖啡厅", "type_full": "餐饮服务;咖啡厅;咖啡厅",
      "rating": 4.9, "cost_per_person": 50, "tel": "021-12345678"}, False),
    ({"kind": "event", "icon": "🎤", "rating": 4.9}, False),
])
def test_popular_restaurant_tip_rules(info, expected):
    tip = itinerary.popular_restaurant_tip(info)
    assert bool(tip) is expected
    if expected:
        assert "建议提前预约或线上取号" in tip
        if info.get("tel"):
            assert info["tel"] in tip
        else:
            assert "点评或高德" in tip


def test_compute_and_commit_itinerary_include_reservation_reminder_without_warning(guide_database, monkeypatch):
    monkeypatch.setattr(itinerary.storage, "get_place", Mock(return_value=None))
    monkeypatch.setattr(itinerary, "resolve_place", AsyncMock(
        return_value={"name": "静安寺", "location": "121.445,31.223", "city": "上海", "citycode": "021"},
    ))
    monkeypatch.setattr(itinerary, "_resolve_stop", AsyncMock(return_value={
        "kind": "place", "id": "B0HOTREST", "name": "人和馆(静安寺店)", "icon": "🍜",
        "category": "中餐厅", "type_full": "餐饮服务;中餐厅;上海菜",
        "rating": 4.8, "cost_per_person": 168, "tel": "021-62481234",
        "location": "121.446,31.224", "links": {"小红书": "https://www.xiaohongshu.com/search_result/?keyword=test"},
    }))
    monkeypatch.setattr(itinerary, "route_between", AsyncMock(return_value={"duration_min": 5, "mode": "步行"}))
    monkeypatch.setattr(itinerary, "get_weather", AsyncMock(
        return_value={"days": [{"date": "2026-11-20", "weather": "晴", "temp": "12~19°C"}]},
    ))

    built = asyncio.run(itinerary.compute_itinerary(
        date="2026-11-20", start_time="11:25", start_point="静安寺",
        stops=[{"ref": "B0HOTREST", "stay_min": 75}], city="上海", itinerary_id="test-hot-rest",
    ))
    stop = built["stops"][0]
    assert not stop.get("warnings")
    assert stop["tel"] == "021-62481234"
    assert "热门餐厅（高德评分 4.8）" in stop["reservation_tip"]
    assert "预约提醒：" in itinerary.to_markdown(built)

    ctx = SimpleNamespace(state={}, _invocation_context=SimpleNamespace(session=SimpleNamespace(id="s1", user_id="u1")))
    committed = itinerary.commit_itinerary(ctx, built)
    assert committed["warnings"] == []
    assert committed["reservation_reminders"] == [{
        "name": "人和馆(静安寺店)", "start": "11:30", "tel": "021-62481234", "tip": stop["reservation_tip"],
    }]

    closing = finish.closing_line(built)
    assert "人和馆(静安寺店)" in closing
    assert "021-62481234" in closing
    assert "预约话术" in closing


def test_agent_instruction_includes_default_meal_windows_and_reservation_help(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "offline-dummy")
    from app import agent

    text = agent.INSTRUCTION
    assert "22. 默认饭点与时段衔接" in text
    assert "11:00–12:00" in text and "18:00–19:00" in text
    assert "不要留下超过 90 分钟的空白等待" in text
    assert "23. 热门餐厅预约提醒与协助" in text
    assert "reservation_reminders" in text


def test_amap_multi_tag_restaurant_keeps_dining_icon_and_reservation_tip():
    # 高德常给正餐厅附带甜品/茶艺/小吃副标签，必须以第一主分类为准
    assert amap.icon_for("餐饮服务;中餐厅;上海菜|餐饮服务;甜品店;甜品店") == "🍜"
    assert amap.icon_for("餐饮服务;中餐厅;上海菜|餐饮服务;茶艺馆;茶艺馆") == "🍜"
    assert amap.icon_for("餐饮服务;咖啡厅;咖啡厅|餐饮服务;中餐厅;上海菜") == "☕"

    tip1 = itinerary.popular_restaurant_tip({
        "kind": "place", "icon": "🍜", "category": "中餐厅",
        "type_full": "餐饮服务;中餐厅;上海菜|餐饮服务;甜品店;甜品店",
        "rating": 4.6, "cost_per_person": 130, "tel": "021-63210000",
    })
    assert "热门餐厅（高德评分 4.6）" in tip1 and "021-63210000" in tip1

    tip2 = itinerary.popular_restaurant_tip({
        "kind": "place", "icon": "🍜", "category": "中餐厅",
        "type_full": "餐饮服务;中餐厅;江浙菜|餐饮服务;快餐厅;小吃快餐",
        "rating": 4.6, "cost_per_person": 77,
    })
    assert "热门餐厅（高德评分 4.6）" in tip2
