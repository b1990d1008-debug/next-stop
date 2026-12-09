"""验证 M0 拆分后的计算与保存边界，不访问外部服务或真实数据库。"""

import asyncio
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from app.tools import itinerary as module


def test_compute_itinerary_dict_start_point(monkeypatch):
    monkeypatch.setattr(module, "_resolve_stop", AsyncMock(return_value={
        "kind": "place", "id": "s1", "name": "测试站", "icon": "☕",
        "location": "121.1,31.1", "open_week": "24小时营业", "cost_per_person": 30,
    }))
    monkeypatch.setattr(module, "get_weather", AsyncMock(return_value={"days": []}))
    monkeypatch.setattr(module, "route_between", AsyncMock(return_value={"duration_min": 10}))
    save = Mock()
    monkeypatch.setattr(module.storage, "save_itinerary", save)
    # 字典出发点应该直接使用，不能再去数据库或网络重新查名字。
    monkeypatch.setattr(module.storage, "get_place", Mock(side_effect=AssertionError("不应查询出发点")))
    monkeypatch.setattr(module, "resolve_place", AsyncMock(side_effect=AssertionError("不应解析出发点")))
    start = {"name": "测试起点", "location": "121.0,31.0"}
    stops = [{"ref": "s1", "stay_min": 60, "note": "测试备注"}]
    original = deepcopy((start, stops))
    result = asyncio.run(module.compute_itinerary(
        date="2026-11-11", start_time="10:00", start_point=start,
        stops=stops, itinerary_id="test-id",
    ))
    assert result["start"] == {**start, "time": "10:00"}
    assert result["stops"][0]["start"] == "10:10"
    assert result["end_time"] == "11:10"
    assert result["total_travel_min"] == 10
    assert result["spend_per_person"] == 30
    # 旅伴寄语跟着行程一起算出来：这里没有天气，只有一站咖啡
    assert result["buddy_note"] == "10:10 在测试站坐一会儿，这一天不用赶。"
    assert (start, stops) == original
    save.assert_not_called()


def test_commit_itinerary_ui_modes(monkeypatch):
    save = Mock()
    monkeypatch.setattr(module.storage, "save_itinerary", save)
    itinerary = {
        "id": "test-id", "date": "2026-11-11", "title": "测试行程",
        "start": {"name": "测试起点", "time": "10:00"},
        "stops": [{"name": "测试站", "start": "10:10", "end": "11:10",
                   "kind": "place", "icon": "☕", "warnings": ["测试提醒"]}],
        "end_time": "11:10", "spend_per_person": 30,
    }
    for ui in ("web", "cli"):
        ctx = SimpleNamespace(
            state={"ui": ui, "itinerary_days": {"2026-11-10": "old-id"}},
            session=SimpleNamespace(id="test-session", user_id="test-user"),
        )
        result = module.commit_itinerary(ctx, itinerary)
        save.assert_called_with(itinerary, "test-session", "test-user")
        assert ctx.state["itinerary"] == itinerary
        assert ctx.state["itinerary_days"] == {"2026-11-10": "old-id", "2026-11-11": "test-id"}
        assert result["warnings"] == ["测试站：测试提醒"]
        if ui == "web":
            assert result["shown_on_web_page"] is True
            assert result["summary"] == "10:10 测试站"
            assert "markdown" not in result
        else:
            assert "| 时间 | 安排 |" in result["markdown"]
            assert "测试站" in result["markdown"]
            assert "summary" not in result
    assert save.call_count == 2


def test_budget_limit_reads_the_upper_bound():
    assert module._budget_limit({"budget": "人均 200 元以内"}) == 200
    assert module._budget_limit({"budget": "200-300 元"}) == 300
    assert module._budget_limit({"budget": "人均三百以内"}) is None  # 没有阿拉伯数字就不检查
    assert module._budget_limit({"budget": ""}) is None
    assert module._budget_limit({}) is None
    assert module._budget_limit(None) is None


def test_commit_itinerary_warns_when_over_budget(monkeypatch):
    monkeypatch.setattr(module.storage, "save_itinerary", Mock())
    shown = []  # 每次保存后，行程里给网页看的"超预算"信息

    def run(spend, trip_request):
        itinerary = {
            "id": "test-id", "date": "2026-11-14", "title": "测试行程",
            "start": {"name": "测试起点", "time": "14:00"},
            "stops": [{"name": "测试站", "start": "14:10", "end": "15:10", "kind": "place", "icon": "☕"}],
            "end_time": "15:10", "spend_per_person": spend,
        }
        state = {"ui": "web"}
        if trip_request is not None:
            state["trip_request"] = trip_request
        ctx = SimpleNamespace(state=state, session=SimpleNamespace(id="test-session", user_id="test-user"))
        warnings = module.commit_itinerary(ctx, itinerary)["warnings"]
        shown.append(ctx.state["itinerary"].get("over_budget"))
        return warnings

    # 超了：有且只有一条预算提醒，数字由程序算
    over = run(215.0, {"budget": "人均 200 元以内"})
    assert len(over) == 1 and over[0].startswith("全程人均约 215 元，比预算 200 元高了 15 元")
    # 正好等于、低于预算、没写预算、没有需求卡：都不提醒（快排才能照常收工）
    assert run(200, {"budget": "人均 200 元以内"}) == []
    assert run(180, {"budget": "人均 200 元以内"}) == []
    assert run(999, {"budget": ""}) == []
    assert run(999, None) == []
    # 超了的那一次，行程里带着给网页显示的数字；没超的都不带
    assert shown == [{"limit": 200, "spend": 215, "diff": 15}, None, None, None, None]


def _costed_itinerary():
    return {
        "id": "offline-costs", "date": "2026-11-17", "title": "测试费用",
        "start": {"name": "测试起点", "time": "13:00"},
        "stops": [{"id": "offline-stop", "name": "测试站", "start": "13:10", "end": "14:00",
                   "kind": "place", "icon": "☕", "cost_per_person": 257}],
        "end_time": "14:00", "spend_per_person": 257,
        "costs": {"transport": 3, "taxi": 0, "food": 48, "other": 209, "total": 260},
    }


@pytest.mark.parametrize("limit", [200, 300, None], ids=["over_budget", "within_budget", "no_budget"])
def test_tool_returns_full_costs_without_redefining_legacy_subtotal(monkeypatch, limit):
    save = Mock()
    monkeypatch.setattr(module.storage, "save_itinerary", save)
    itinerary = _costed_itinerary()
    original = deepcopy(itinerary)
    state = {"ui": "web", "trip_request": {"budget": f"人均{limit}元以内" if limit else ""}}
    ctx = SimpleNamespace(state=state, session=SimpleNamespace(id="offline-session", user_id="offline-user"))
    result = module.commit_itinerary(ctx, itinerary)
    assert result["costs"] == original["costs"]
    assert result["spend_per_person"] == 257
    assert "costs.total" in result["cost_note"] and "不含交通" in result["cost_note"]
    assert result.get("budget_limit") == limit
    if limit == 200:
        assert result["over_budget"] == {"limit": 200, "spend": 260, "diff": 60}
        assert "260 元" in result["warnings"][0] and "60 元" in result["warnings"][0]
    else:
        assert "over_budget" not in result and result["warnings"] == []
    # 工具新增解释字段不能混进已保存行程，也不能通过返回值引用改坏它。
    assert set(itinerary) - set(original) <= {"over_budget"}
    assert itinerary["costs"] == original["costs"] and itinerary["spend_per_person"] == 257
    result["costs"]["total"] = 999
    if "over_budget" in result:
        result["over_budget"]["diff"] = 999
        assert itinerary["over_budget"]["diff"] == 60
    assert itinerary["costs"]["total"] == 260
    save.assert_called_once_with(itinerary, "offline-session", "offline-user")


def test_zero_total_is_authoritative_instead_of_falling_back_to_stale_subtotal(monkeypatch):
    monkeypatch.setattr(module.storage, "save_itinerary", Mock())
    itinerary = _costed_itinerary()
    itinerary["costs"] = {key: 0 for key in itinerary["costs"]}
    itinerary["over_budget"] = {"limit": 200, "spend": 260, "diff": 60}
    ctx = SimpleNamespace(state={"ui": "web", "trip_request": {"budget": "人均200元以内"}})
    result = module.commit_itinerary(ctx, itinerary)
    assert result["costs"]["total"] == 0 and result["spend_per_person"] == 257
    assert result["warnings"] == [] and "over_budget" not in result and "over_budget" not in itinerary


@pytest.mark.parametrize("costs", [None, {}, {"food": 257}], ids=["absent", "empty", "no_total"])
def test_legacy_itinerary_does_not_invent_transport_costs(monkeypatch, costs):
    monkeypatch.setattr(module.storage, "save_itinerary", Mock())
    itinerary = _costed_itinerary()
    itinerary.pop("costs")
    if costs is not None:
        itinerary["costs"] = deepcopy(costs)
    original = deepcopy(itinerary)
    ctx = SimpleNamespace(state={"ui": "web", "trip_request": {"budget": "人均200元以内"}})
    result = module.commit_itinerary(ctx, itinerary)
    assert result["spend_per_person"] == 257 and "costs" not in result
    assert "旧行程" in result["cost_note"] and "不含交通" in result["cost_note"]
    assert result["over_budget"] == {"limit": 200, "spend": 257, "diff": 57}
    assert itinerary.get("costs") == original.get("costs")
    assert ("costs" in itinerary) == ("costs" in original)
