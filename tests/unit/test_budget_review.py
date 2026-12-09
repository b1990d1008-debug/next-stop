"""超预算诊断使用实际账目，给有条件的调价目标，不擅自改行程。"""

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.budget_review import budget_review
from app.tools import itinerary as module


def _itinerary():
    return {
        "id": "budget-review-test", "date": "2026-11-18", "title": "离线预算检查",
        "start": {"name": "测试起点", "time": "13:00"}, "end_time": "19:00",
        "spend_per_person": 257,
        "costs": {"transport": 3, "taxi": 0, "food": 48, "other": 209, "total": 260},
        "stops": [
            {"id": "test-a", "name": "测试游戏站", "kind": "place", "category": "娱乐",
             "start": "13:10", "end": "15:10", "cost_per_person": 141,
             "travel": {"mode": "步行"}},
            {"id": "test-b", "name": "测试唱歌站", "kind": "place", "category": "KTV",
             "start": "15:20", "end": "17:20", "cost_per_person": 68,
             "travel": {"mode": "公共交通", "fee_yuan": 3}},
            {"id": "test-c", "name": "测试晚饭站", "kind": "place", "category": "餐厅",
             "start": "17:30", "end": "19:00", "cost_per_person": 48,
             "travel": {"mode": "步行"}},
        ],
    }


def test_over_budget_gives_a_price_target_using_total_including_transport():
    itinerary = _itinerary()
    original = deepcopy(itinerary)
    result = budget_review(itinerary, 150)
    assert (result["recorded_total"], result["over_by"], result["total_basis"]) == (260, 110, "costs.total")
    first = result["priced_stops"][0]
    assert first == {
        "index": 1, "id": "test-a", "name": "测试游戏站", "category": "娱乐", "cost_per_person": 141,
        "other_recorded_costs": 119, "replacement_price_ceiling": 31,
    }
    # 只改晚饭在当前其他费用不变的假定下不够；不能把负数截成0，暗示有免费餐厅。
    last = result["priced_stops"][-1]
    assert last["other_recorded_costs"] == 212
    assert last["replacement_price_ceiling"] == -62
    assert "当前交通费用不变" in result["guidance"]
    assert "0也不表示存在免费店" in result["guidance"]
    assert itinerary == original
    result["priced_stops"][0]["name"] = "改动诊断不改行程"
    assert itinerary == original


def test_cost_order_keeps_original_stop_numbers_and_repeated_visits():
    itinerary = _itinerary()
    itinerary["stops"] = [itinerary["stops"][2], itinerary["stops"][0], deepcopy(itinerary["stops"][0])]
    result = budget_review(itinerary, 150)
    assert [(s["index"], s["id"]) for s in result["priced_stops"]] == [(2, "test-a"), (3, "test-a"), (1, "test-c")]


@pytest.mark.parametrize("bad", [None, "", "30", True, -1, float("nan"), float("inf"), 10**1000],
                         ids=["missing", "empty", "text", "bool", "negative", "nan", "infinite", "oversized"])
def test_missing_or_invalid_price_never_becomes_a_free_alternative(bad):
    itinerary = _itinerary()
    itinerary["stops"][0]["cost_per_person"] = bad
    itinerary["stops"][1]["travel"]["fee_yuan"] = bad
    result = budget_review(itinerary, 150)
    assert result["unpriced_stops"] == [{"index": 1, "id": "test-a", "name": "测试游戏站", "category": "娱乐"}]
    assert result["unpriced_travel"] == [{"index": 2, "id": "test-b", "name": "测试唱歌站", "category": "KTV", "mode": "公共交通"}]
    assert all(stop["id"] != "test-a" for stop in result["priced_stops"])
    assert result["recorded_total"] == 260  # 诊断不改写已有账目，也不替坏数据编一个新合计。


def test_reference_zero_remains_distinct_from_unknown_and_is_not_claimed_free():
    itinerary = _itinerary()
    itinerary["stops"][0]["cost_per_person"] = 0
    itinerary["stops"][1]["travel"]["fee_yuan"] = 0
    result = budget_review(itinerary, 150)
    assert result["unpriced_stops"] == result["unpriced_travel"] == []
    assert result["priced_stops"][-1]["cost_per_person"] == 0
    assert "0元参考字段也不能证明实际免费" in result["guidance"]


def test_events_and_required_stops_are_not_given_replacement_permission():
    itinerary = _itinerary()
    itinerary["stops"].append({"id": "test-event", "name": "测试活动", "kind": "event", "cost_per_person": 300})
    result = budget_review(itinerary, 150)
    assert all(stop["id"] != "test-event" for stop in result["priced_stops"])
    assert "不代表获准替换" in result["guidance"]
    assert "朋友卡必留站和用户清单不得自行替换" in result["guidance"]
    assert "最多两次" in result["guidance"]


def test_unpriced_activity_and_taxi_are_visible_without_treating_walking_as_missing_fare():
    itinerary = _itinerary()
    itinerary["stops"].append({"id": "test-event", "name": "测试活动", "kind": "event", "travel": {"mode": "打车"}})
    result = budget_review(itinerary, 150)
    assert result["unpriced_stops"] == [{"index": 4, "id": "test-event", "name": "测试活动"}]
    assert result["unpriced_travel"] == [{"index": 4, "id": "test-event", "name": "测试活动", "mode": "打车"}]


@pytest.mark.parametrize("costs", [None, {}, {"total": "260"}, {"total": True}, {"total": -1}, {"total": float("inf")}])
def test_legacy_subtotal_never_produces_a_full_trip_replacement_ceiling(costs):
    itinerary = _itinerary()
    itinerary["costs"] = costs
    result = budget_review(itinerary, 150)
    assert result["recorded_total"] == 257
    assert result["total_basis"] == "spend_per_person"
    assert result["over_by"] == 107
    assert all("replacement_price_ceiling" not in stop for stop in result["priced_stops"])
    assert "缺完整交通明细" in result["guidance"]


def test_missing_total_stays_unknown_instead_of_becoming_zero():
    itinerary = _itinerary()
    itinerary.pop("costs")
    itinerary.pop("spend_per_person")
    result = budget_review(itinerary, 150)
    assert result["recorded_total"] is None and result["over_by"] is None
    assert all("replacement_price_ceiling" not in stop for stop in result["priced_stops"])


@pytest.mark.parametrize("total", [0, 150])
def test_valid_zero_and_exact_budget_do_not_trigger_replacement(total):
    itinerary = _itinerary()
    itinerary["costs"]["total"] = total
    result = budget_review(itinerary, 150)
    assert result["recorded_total"] == total and result["over_by"] == 0
    assert result["total_basis"] == "costs.total"
    assert all("replacement_price_ceiling" not in stop for stop in result["priced_stops"])


def test_fractional_amounts_do_not_use_the_whole_yuan_warning_for_price_targets():
    itinerary = _itinerary()
    itinerary["costs"]["total"] = 260.4
    result = budget_review(itinerary, 150)
    assert result["over_by"] == 110.4
    assert result["priced_stops"][0]["replacement_price_ceiling"] == 30.6


def test_inconsistent_known_stop_costs_disable_price_targets_without_rewriting_total():
    itinerary = _itinerary()
    itinerary["costs"]["total"] = 200
    result = budget_review(itinerary, 150)
    assert result["known_stop_costs_exceed_total"] is True
    assert result["recorded_total"] == 200
    assert all("replacement_price_ceiling" not in stop for stop in result["priced_stops"])
    assert "资料不一致" in result["guidance"]
    assert itinerary["costs"]["total"] == 200  # 只报告，不迁移或篡改旧账。


def test_normal_cost_rounding_does_not_look_like_inconsistent_details():
    itinerary = _itinerary()
    itinerary["stops"] = [
        {"id": "test-a", "kind": "place", "icon": "🍜", "cost_per_person": 10.04},
        {"id": "test-b", "kind": "place", "icon": "📍", "cost_per_person": 20.04},
    ]
    itinerary["costs"] = module.cost_breakdown(itinerary["stops"])
    result = budget_review(itinerary, 25)
    assert result["recorded_total"] == 30
    assert "known_stop_costs_exceed_total" not in result
    assert result["priced_stops"][0]["replacement_price_ceiling"] == 15


def test_commit_supplies_diagnosis_without_persisting_it_or_changing_stops(monkeypatch):
    save = Mock()
    monkeypatch.setattr(module.storage, "save_itinerary", save)
    itinerary = _itinerary()
    original = deepcopy(itinerary)
    ctx = SimpleNamespace(state={"ui": "web", "trip_request": {"budget": "全程人均150元以内"}},
                          session=SimpleNamespace(id="test-session", user_id="test-user"))
    result = module.commit_itinerary(ctx, itinerary)
    assert result["budget_review"]["priced_stops"][0]["replacement_price_ceiling"] == 31
    assert result["warnings"][0].startswith("全程人均约 260 元，比预算 150 元高了 110 元")
    assert "满足保留要求" in result["warnings"][0] and "最多自行修正两次" in result["warnings"][0]
    assert "budget_review" not in ctx.state["itinerary"]
    assert "budget_review" not in save.call_args.args[0]
    assert itinerary["stops"] == original["stops"] and itinerary["costs"] == original["costs"]
    assert "costs.total" in result["tip"] and "不能证明店铺适合聚会" in result["tip"]
    assert "不是最终账单" in result["budget_review"]["guidance"]
    assert "未按人数分摊" in result["budget_review"]["guidance"]


def test_commit_without_budget_does_not_add_a_new_diagnosis(monkeypatch):
    monkeypatch.setattr(module.storage, "save_itinerary", Mock())
    ctx = SimpleNamespace(state={"ui": "web"}, session=SimpleNamespace(id="test-session", user_id="test-user"))
    result = module.commit_itinerary(ctx, _itinerary())
    assert "budget_review" not in result
