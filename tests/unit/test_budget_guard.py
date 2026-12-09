"""确定性预算守卫：程序复算总价、容差判定与裁剪清单；缺价或账目对不上时绝不声称达标。"""

from copy import deepcopy

import pytest

from app.budget_guard import guard, recompute


def _itinerary():
    # 与 test_budget_review 同一份账目：站价 141+68+48，交通 3，总计 260。
    return {
        "id": "budget-guard-test", "date": "2026-11-18", "title": "离线守卫检查",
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


def test_recompute_matches_recorded_total_and_does_not_mutate():
    itinerary = _itinerary()
    original = deepcopy(itinerary)
    sums = recompute(itinerary)
    assert sums["computed_total"] == 260
    assert sums["stops_total"] == 257
    assert sums["travel_total"] == 3
    assert sums["totals_agree"] is True
    assert itinerary == original


def test_within_budget_passes():
    result = guard(_itinerary(), 300)
    assert result["status"] == "within"
    assert result["certifiable"] is True
    assert "未超过预算" in result["verdict_zh"]


def test_within_tolerance_passes_with_ceiling_210_for_limit_200():
    itinerary = _itinerary()
    itinerary["stops"][0]["cost_per_person"] = 91  # 站价合计 207 + 交通 3 = 210
    itinerary["costs"]["total"] = 210
    itinerary["costs"]["other"] = 159
    result = guard(itinerary, 200)
    assert result["computed_total"] == 210
    assert result["ceiling"] == 210
    assert result["status"] == "within_tolerance"


def test_over_budget_gives_trim_plan_cheapest_first_by_saving():
    result = guard(_itinerary(), 200)
    assert result["status"] == "over"
    assert result["over_by"] == 60
    assert result["over_ceiling_by"] == 50
    # 只需动最贵的一站（141）就够压回容差内。
    assert [s["id"] for s in result["trim_plan"]] == ["test-a"]
    assert result["trim_plan"][0]["cumulative_saving"] == 141
    assert result["trim_feasible"] is True


def test_locked_stop_is_never_in_trim_plan():
    itinerary = _itinerary()
    itinerary["stops"][0]["locked"] = True
    result = guard(itinerary, 200)
    assert result["status"] == "over"
    # 锁定站不出现在清单里；只动 test-b（68）就够压回容差（需省 50），贪心到此为止。
    assert [s["id"] for s in result["trim_plan"]] == ["test-b"]
    assert result["trim_plan"][0]["cumulative_saving"] == 68
    assert result["trim_feasible"] is True


def test_trim_infeasible_when_only_locked_expensive_stop():
    itinerary = _itinerary()
    itinerary["stops"][0]["must_keep"] = True
    itinerary["stops"][1]["cost_per_person"] = 10
    itinerary["stops"][2]["cost_per_person"] = 10
    itinerary["costs"]["total"] = 164
    itinerary["spend_per_person"] = 161
    result = guard(itinerary, 100)
    assert result["status"] == "over"
    assert result["trim_feasible"] is False
    assert "仍差" in result["verdict_zh"]


def test_unpriced_stop_makes_result_uncertain():
    itinerary = _itinerary()
    itinerary["stops"][1]["cost_per_person"] = None
    result = guard(itinerary, 300)
    assert result["status"] == "uncertain"
    assert result["certifiable"] is False
    assert "不能声称" in result["verdict_zh"]


def test_unpriced_travel_makes_result_uncertain():
    itinerary = _itinerary()
    itinerary["stops"][1]["travel"]["fee_yuan"] = None
    result = guard(itinerary, 300)
    assert result["status"] == "uncertain"
    assert result["unpriced_travel"][0]["id"] == "test-b"


def test_recorded_total_mismatch_is_uncertain_not_pass():
    itinerary = _itinerary()
    itinerary["costs"]["total"] = 999
    result = guard(itinerary, 300)
    assert result["status"] == "uncertain"
    assert result["totals_agree"] is False
    assert "对不上" in result["verdict_zh"]


@pytest.mark.parametrize("bad", [None, "", "200", True, -5, float("nan"), float("inf")],
                         ids=["missing", "empty", "text", "bool", "negative", "nan", "infinite"])
def test_invalid_limit_is_uncertain(bad):
    result = guard(_itinerary(), bad)
    assert result["status"] == "uncertain"
    assert result["reason"] == "no_valid_limit"


def test_taxi_fee_counts_as_whole_car_amount():
    itinerary = _itinerary()
    itinerary["stops"][0]["travel"] = {"mode": "打车", "fee_yuan": 40}
    itinerary["costs"]["total"] = 300
    itinerary["costs"]["taxi"] = 40
    itinerary["costs"]["transport"] = 43
    sums = recompute(itinerary)
    assert sums["travel_total"] == 43
    assert sums["computed_total"] == 300
    assert sums["totals_agree"] is True


def test_repeated_visits_counted_separately():
    itinerary = _itinerary()
    itinerary["stops"].append(deepcopy(itinerary["stops"][0]))
    itinerary["costs"]["total"] = 401
    sums = recompute(itinerary)
    assert sums["computed_total"] == 401
    assert len(sums["priced_stops"]) == 4


# ---- 接入 commit_itinerary：守卫结论只进工具结果（与 budget_review 同规矩），不落盘 ----

from types import SimpleNamespace
from unittest.mock import Mock

from app.tools import itinerary as _schedules


def test_commit_attaches_guard_verdict_and_warning_when_over(monkeypatch):
    save = Mock()
    monkeypatch.setattr(_schedules.storage, "save_itinerary", save)
    ctx = SimpleNamespace(
        state={"ui": "web", "trip_request": {"budget": "全程人均200元以内"}},
        session=SimpleNamespace(id="test-session", user_id="test-user"),
    )
    result = _schedules.commit_itinerary(ctx, _itinerary())
    verdict = result["budget_guard"]
    assert verdict["status"] == "over"
    assert verdict["computed_total"] == 260
    assert [s["id"] for s in verdict["trim_plan"]] == ["test-a"]
    assert any("预算守卫未通过" in warning for warning in result["warnings"])
    assert "budget_guard" not in save.call_args.args[0]


def test_commit_without_budget_has_no_guard(monkeypatch):
    monkeypatch.setattr(_schedules.storage, "save_itinerary", Mock())
    ctx = SimpleNamespace(state={"ui": "web"},
                          session=SimpleNamespace(id="test-session", user_id="test-user"))
    result = _schedules.commit_itinerary(ctx, _itinerary())
    assert "budget_guard" not in result
