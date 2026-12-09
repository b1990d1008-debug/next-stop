"""2026-11-13 修的几处小问题：晚到几分钟不报警、KTV 不算吃喝、快排收尾句提明信片。全部离线。"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from app import finish
from app.tools import amap
from app.tools import itinerary as module


# ---------- 晚到几分钟以内不报警 ----------
def plan(monkeypatch, route_minutes, **stop):
    monkeypatch.setattr(module, "_resolve_stop", AsyncMock(return_value={
        "kind": "place", "id": "s1", "name": "测试站", "icon": "🖼", "location": "121.1,31.1", "open_week": "24小时营业"}))
    monkeypatch.setattr(module, "get_weather", AsyncMock(return_value={"days": []}))
    monkeypatch.setattr(module, "route_between", AsyncMock(return_value={"duration_min": route_minutes}))
    monkeypatch.setattr(module.storage, "get_place", Mock(return_value=None))
    result = asyncio.run(module.compute_itinerary(
        date="2026-11-14", start_time="10:00", start_point={"name": "测试起点", "location": "121.0,31.0"},
        stops=[{"ref": "s1", "stay_min": 60, **stop}], itinerary_id="test-id"))
    return result["stops"][0]


@pytest.mark.parametrize("route_minutes", [8, 10, 11, 15])
def test_a_few_minutes_late_is_not_a_warning(monkeypatch, route_minutes):
    """定好 10:10 开始：早到就等，晚到 5 分钟以内也按 10:10 算，不报警（路程本来就是估的）。"""
    stop = plan(monkeypatch, route_minutes, start_at="10:10")
    assert stop["start"] == "10:10" and "warnings" not in stop


def test_more_than_five_minutes_late_still_warns(monkeypatch):
    stop = plan(monkeypatch, 16, start_at="10:10")
    assert stop["warnings"] == ["按路程 10:16 才到，比 10:10 晚 6 分钟"]
    assert stop["start"] == "10:20"
    assert module.LATE_OK_MIN == 5


def test_event_one_minute_late_no_longer_blocks_the_fast_finish(monkeypatch):
    """M6 验收时：活动 14:00 开始、按路程 14:01 到，出了 ⚠️，快排因此没收工、多等了一分钟。"""
    monkeypatch.setattr(module, "_resolve_stop", AsyncMock(return_value={
        "kind": "event", "id": "e1", "name": "测试活动", "icon": "🎤", "location": "121.1,31.1",
        "fixed_start": "14:00", "fixed_end": "16:00"}))
    monkeypatch.setattr(module, "get_weather", AsyncMock(return_value={"days": []}))
    monkeypatch.setattr(module, "route_between", AsyncMock(return_value={"duration_min": 21}))
    monkeypatch.setattr(module.storage, "get_place", Mock(return_value=None))
    result = asyncio.run(module.compute_itinerary(
        date="2026-11-21", start_time="13:40", start_point={"name": "测试起点", "location": "121.0,31.0"},
        stops=[{"ref": "e1"}], itinerary_id="test-id"))
    stop = result["stops"][0]
    assert (stop["start"], stop["end"]) == ("14:00", "16:00") and "warnings" not in stop


# ---------- KTV 不算吃喝 ----------
def test_ktv_is_singing_not_eating():
    assert amap.icon_for("体育休闲服务;娱乐场所;KTV") == "🎤"
    assert amap.icon_for("体育休闲服务;娱乐场所;酒吧") == "🍸"
    assert amap.icon_for("体育休闲服务;娱乐场所;夜总会") == "🍸"
    assert amap.icon_from_query("KTV") == "🎤" and amap.icon_from_query("去唱歌") == "🎤"
    assert amap.icon_from_query("清吧") == "🍸"
    stops = [
        {"kind": "place", "icon": "🎤", "cost_per_person": 80},   # KTV
        {"kind": "place", "icon": "🍸", "cost_per_person": 120},  # 酒吧：喝的，算吃喝
        {"kind": "place", "icon": "🍜", "cost_per_person": 76},
    ]
    assert module.cost_breakdown(stops) == {"transport": 0.0, "taxi": 0.0, "food": 196.0, "other": 80.0, "total": 276.0}


# ---------- 快排收尾句：从明信片来的，提一句 ----------
MESSAGE = "旅行管家 给我留了一站「武康大楼」（地点编号 B00155ITJ1），帮我围绕它排明天的行程，把这一站排进去，直接排"
ITINERARY = {"title": "武康路老洋房慢调漫步之旅", "start": {"time": "10:00"}, "end_time": "15:15",
             "stops": [{"id": "B00155ITJ1", "name": "武康大楼"}, {"id": "B0OTHER", "name": "某咖啡"}]}


def test_postcard_line_only_when_the_stop_really_made_it_in():
    assert finish.postcard_line(MESSAGE, ITINERARY) == "已把 旅行管家 留给你的「武康大楼」排进去了。"
    friend = "小 鱼 给我留了一站「外滩家宴·上海菜(外滩豫园店)」（地点编号 B0L1NUX1KY），帮我围绕它排今天的行程，把这一站排进去，直接排"
    assert finish.postcard_line(friend, {"stops": [{"id": "B0L1NUX1KY"}]}) == "已把 小 鱼 留给你的「外滩家宴·上海菜(外滩豫园店)」排进去了。"
    # 没排进去：不说
    assert finish.postcard_line(MESSAGE, {"stops": [{"id": "B0OTHER"}]}) == ""
    assert finish.postcard_line(MESSAGE, {}) == ""
    # 别的话：不说
    # 这句话是网页拼出来的固定格式，开头就是寄件人（最多 20 个字）；埋在一大段话中间的不算
    long_talk = "我昨天在朋友圈看到一段话觉得挺有意思的想问问你怎么看，原话是：" + MESSAGE
    for text in ("换成省钱档，重新排一遍", "", None, long_talk, "某人 给我留了一站「没有编号的地方」，直接排"):
        assert finish.postcard_line(text, ITINERARY) == ""


@pytest.fixture
def fast_mode(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "contest")
    monkeypatch.setenv("CONTEST_MODEL", "fine-model")
    monkeypatch.setenv("CONTEST_MODEL_FAST", "fast-model")


def context(text):
    return SimpleNamespace(state={"speed": "fast", "itinerary": ITINERARY}, actions=SimpleNamespace(skip_summarization=False),
                           user_content=SimpleNamespace(parts=[SimpleNamespace(text=text)]))


def test_fast_finish_mentions_the_postcard_first(fast_mode):
    ctx = context(MESSAGE)
    result = finish.finish_after_save(SimpleNamespace(name="save_itinerary"), {}, ctx, {"itinerary_id": "x", "warnings": []})
    assert ctx.actions.skip_summarization is True
    assert result["closing"] == "已把 旅行管家 留给你的「武康大楼」排进去了。" + finish.closing_line(ITINERARY)
    assert result["closing"].endswith("想改哪一站，点卡片上的按钮，或者直接告诉我。")


def test_fast_finish_is_unchanged_for_ordinary_messages(fast_mode):
    for ctx in (context("明天下午从人民广场出发，喝咖啡、逛展，直接排"), context(None),
                SimpleNamespace(state={"speed": "fast", "itinerary": ITINERARY}, actions=SimpleNamespace(skip_summarization=False))):
        result = finish.finish_after_save(SimpleNamespace(name="save_itinerary"), {}, ctx, {"itinerary_id": "x"})
        assert result["closing"] == finish.closing_line(ITINERARY)
