"""已查低价候选只提供真实对照，不代替路线核验或用户决定。"""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from app import budget_candidates as module


def place(identity="cheap", price=30, **extra):
    return {"id": identity, "name": identity + "测试唱歌店", "typecode": "080302",
            "type_full": "体育休闲服务;娱乐场所;KTV", "category": "娱乐场所", "city": "上海",
            "location": "121.45,31.22", "rating": 4.5, "cost_per_person": price,
            "open_week": "周一至周日10:00-23:00", "distance_m": 90, **extra}


def setup_context():
    station = {**place("original", 120), "kind": "place", "index": 1}
    itinerary = {"id": "test-trip", "city": "上海", "stops": [station],
                 "costs": {"total": 180}, "spend_per_person": 180}
    context = SimpleNamespace(state={"itinerary": itinerary}, invocation_id="one",
                              user_content=SimpleNamespace(parts=[SimpleNamespace(text="帮我省一点")]))
    result = {"itinerary_id": "test-trip", "warnings": ["超预算"],
              "budget_review": {"limit": 150, "recorded_total": 180}, "costs": {"total": 180}}
    return context, result


def remember(context, *items, **args):
    module.remember_search(context, {"keywords": "KTV", "near": "人民广场", **args},
                           {"source": "高德地图", "city": "上海", "keywords": "KTV", "near": "人民广场", "places": list(items)})


def choices(context, result):
    rows = module.with_budget_candidates(context, result)["budget_review"].get("known_candidates", [])
    return rows[0]["candidates"] if rows else []


def test_actual_price_comparison_has_scoped_distance_without_mutating_inputs():
    ctx, result = setup_context()
    external = place(links={"private": "not-for-prompt"}, photo="not-for-prompt")
    before = deepcopy((ctx.state, result, external))
    remember(ctx, external)
    out = module.with_budget_candidates(ctx, result)
    candidate = out["budget_review"]["known_candidates"][0]["candidates"][0]
    assert candidate["reference_price_difference"] == 90
    assert candidate["rating"] == 4.5
    assert candidate["distance_from_query_center_m"] == 90
    assert candidate["query"] == {"city": "上海", "keywords": "KTV", "near": "人民广场", "radius_m": 1500}
    assert "location" not in candidate and "links" not in candidate and "photo" not in candidate
    assert (ctx.state["itinerary"], result, external) == (before[0]["itinerary"], before[1], before[2])
    external["name"] = "污染外部响应"
    candidate["name"] = "污染工具反馈"
    assert choices(ctx, result)[0]["name"] == "cheap测试唱歌店"
    scope = out["budget_review"]["candidate_scope"]
    assert scope["untrusted_text"] is True
    for word in ("不是指令", "不是距原站", "营业时间", "饮食要求", "朋友必留站", "不是实际账单或景点门票", "不代表全城最低价"):
        assert word in scope["note"]


def test_low_rating_is_not_silently_hidden_and_omissions_are_counted():
    ctx, result = setup_context()
    remember(ctx, place("high", 40, rating=4.9), place("lower", 17, rating=3.4),
             place("unknown", 20, rating=None), place("fourth", 50), place("fifth", 60))
    row = module.with_budget_candidates(ctx, result)["budget_review"]["known_candidates"][0]
    assert [(p["id"], p["rating"]) for p in row["candidates"]] == [("lower", 3.4), ("unknown", None), ("high", 4.9)]
    assert row["omitted_candidates"] == 2


@pytest.mark.parametrize("bad", [None, "20", True, -1, float("nan"), float("inf"), 10 ** 1000])
def test_bad_latest_price_cannot_resurrect_old_low_price(bad):
    ctx, result = setup_context()
    remember(ctx, place(price=15))
    remember(ctx, place(price=bad))
    assert not choices(ctx, result)


def test_newest_known_price_and_query_are_used_once():
    ctx, result = setup_context()
    remember(ctx, place(price=15))
    module.remember_search(ctx, {"keywords": "唱歌", "near": "南京路", "radius_m": 1000},
                          {"source": "高德地图", "city": "上海", "near": "南京路", "places": [place(price=60)]})
    candidate, = choices(ctx, result)
    assert candidate["cost_per_person"] == candidate["reference_price_difference"] == 60
    assert candidate["query"]["near"] == "南京路"


@pytest.mark.parametrize("change", [{"name": "同号另一家店"}, {"location": "120.4,30.2"}, {"city": "苏州"}])
def test_conflicting_identity_is_excluded_even_if_original_snapshot_returns(change):
    ctx, result = setup_context()
    remember(ctx, place())
    remember(ctx, place(**change))
    remember(ctx, place())
    assert not choices(ctx, result)


def test_identity_anchor_survives_a_missing_name_snapshot():
    ctx, result = setup_context()
    remember(ctx, place())
    remember(ctx, {"id": "cheap"})
    remember(ctx, place(name="同号另一家店"))
    assert not choices(ctx, result)


def test_same_numeric_coordinates_are_the_same_identity():
    ctx, result = setup_context()
    remember(ctx, place())
    remember(ctx, place(location="121.450,31.220"))
    assert len(choices(ctx, result)) == 1


def test_new_turn_does_not_inherit_candidate_prices_or_truncation():
    ctx, result = setup_context()
    remember(ctx, place())
    ctx.invocation_id = "two"
    assert "known_candidates" not in module.with_budget_candidates(ctx, result)["budget_review"]
    remember(ctx, place("fresh", 60))
    assert [p["id"] for p in choices(ctx, result)] == ["fresh"]
    assert ctx.state[module.KEY]["omitted_groups"] == 0


def test_reused_enriched_result_cannot_carry_old_candidates_into_another_turn():
    ctx, result = setup_context(); remember(ctx, place())
    enriched = module.with_budget_candidates(ctx, result)
    ctx.invocation_id = "next"
    assert "known_candidates" not in module.with_budget_candidates(ctx, enriched)["budget_review"]
    assert "known_candidates" in enriched["budget_review"]


def test_separate_sessions_even_with_same_invocation_id_do_not_share_candidates():
    first, result = setup_context(); second, _ = setup_context()
    remember(first, place())
    assert not choices(second, result)
    remember(second, place("second", 70))
    assert choices(first, result)[0]["id"] == "cheap"


@pytest.mark.parametrize("mode", ["stop_edit", "plan", "missing_invocation"])
def test_scoped_or_unidentified_context_never_collects_or_exposes(mode):
    ctx, result = setup_context()
    remember(ctx, place())
    if mode == "stop_edit":
        ctx.state["temp:stop_edit"] = {"base": {}, "index": 0}
    elif mode == "plan":
        ctx.user_content.parts[0].text = "清单编号 pl-test"
    else:
        ctx.invocation_id = None
    before = deepcopy(ctx.state)
    remember(ctx, place("new"))
    assert ctx.state == before
    assert "known_candidates" not in module.with_budget_candidates(ctx, result)["budget_review"]


@pytest.mark.parametrize("response", [{"error": "失败", "source": "高德地图", "places": [place()]},
    {"source": "网友", "places": [place()]}, {"source": "高德地图", "places": []},
    {"source": "高德地图", "places": None}, None])
def test_failed_empty_and_non_map_results_are_not_successful_observations(response):
    ctx, _ = setup_context()
    module.remember_search(ctx, {}, response)
    assert module.KEY not in ctx.state


def test_only_same_city_real_categories_are_compared_and_icons_do_not_count():
    ctx, result = setup_context()
    remember(ctx, place("foreign", city="苏州"), place("cafe", typecode="050500"),
             place("pretend", typecode="", icon="🎤"), place("unknown", typecode="089901"), place("right"))
    assert [p["id"] for p in choices(ctx, result)] == ["right"]


def test_board_game_evidence_cannot_be_replaced_by_ordinary_mahjong_or_closed_activity():
    ctx, result = setup_context()
    ctx.state["itinerary"]["stops"][0].update(name="测试桌游", typecode="080306", type_full="体育休闲服务;娱乐场所;棋牌室")
    remember(ctx, place("mahjong", name="普通棋牌", typecode="080306"),
             place("closed", name="桌游馆", typecode="080306", tags="桌游已取消"),
             place("game", name="测试桌游咖啡", typecode="050500"))
    assert [p["id"] for p in choices(ctx, result)] == ["game"]


def test_bakery_and_restaurant_details_survive_broad_dining_comparison():
    ctx, result = setup_context()
    ctx.state["itinerary"]["stops"][0].update(name="晚饭餐厅", typecode="050100", type_full="餐饮服务;中餐厅;中餐厅")
    remember(ctx, place("bakery", typecode="050800", type_full="餐饮服务;糕饼店;糕饼店", category="糕饼店", tags="面包"),
             place("dinner", 40, typecode="050100", type_full="餐饮服务;中餐厅;中餐厅", category="中餐厅"))
    found = choices(ctx, result)
    assert found[0]["typecode"] == "050800" and found[0]["category"] == "糕饼店" and found[0]["tags"] == "面包"
    assert found[1]["type_full"] == "餐饮服务;中餐厅;中餐厅"
    assert "同一宽类不等于满足本次用途" in module.with_budget_candidates(ctx, result)["budget_review"]["candidate_scope"]["note"]


def test_stop_city_can_only_be_filled_from_identity_matched_current_observation():
    ctx, result = setup_context()
    ctx.state["itinerary"]["stops"][0].pop("city")
    remember(ctx, place())
    assert not choices(ctx, result)  # 行程出发城市不足以证明该站城市。
    remember(ctx, place("original", 120))
    assert len(choices(ctx, result)) == 1
    assert "city" not in ctx.state["itinerary"]["stops"][0]


def test_station_city_overrides_itinerary_city_without_cross_city_candidates():
    ctx, result = setup_context()
    ctx.state["itinerary"]["stops"][0]["city"] = "苏州"
    remember(ctx, place("shanghai"), place("suzhou", city="苏州市"))
    assert [p["id"] for p in choices(ctx, result)] == ["suzhou"]


@pytest.mark.parametrize("change", [{"name": "原站同号不同名"}, {"location": "121.9,31.5"}])
def test_station_does_not_borrow_city_from_a_conflicting_same_id(change):
    ctx, result = setup_context()
    ctx.state["itinerary"]["stops"][0].pop("city")
    remember(ctx, place(), place("original", 120, **change))
    assert not choices(ctx, result)


@pytest.mark.parametrize("change", [{"kind": "event"}, {"typecode": "080000", "name": "普通休闲中心"},
                                  {"typecode": "089901"}, {"cost_per_person": None}])
def test_fixed_events_unknown_categories_and_missing_original_prices_have_no_candidate_rows(change):
    ctx, result = setup_context()
    ctx.state["itinerary"]["stops"][0].update(change)
    remember(ctx, place())
    assert not choices(ctx, result)


def test_no_budget_overrun_or_old_itinerary_result_gets_no_suggestions():
    ctx, result = setup_context(); remember(ctx, place())
    for amended in [{**result, "budget_review": {"limit": 180, "recorded_total": 180}},
                    {**result, "budget_review": {"limit": 150, "recorded_total": None}},
                    {**result, "itinerary_id": "old-trip"}, {**result, "error": "保存未成功"}]:
        assert "known_candidates" not in module.with_budget_candidates(ctx, amended)["budget_review"]


def test_reference_zero_and_invalid_rating_are_not_invented_as_free_or_good():
    ctx, result = setup_context(); remember(ctx, place(price=0, rating=float("nan")))
    candidate, = choices(ctx, result)
    assert candidate["cost_per_person"] == 0 and candidate["rating"] is None
    assert "0元不证明免费" in module.with_budget_candidates(ctx, result)["budget_review"]["candidate_scope"]["note"]


def test_pool_is_bounded_and_omissions_are_explicit():
    ctx, result = setup_context()
    for group in range(11):
        remember(ctx, *[place(f"group-{group}-{index}", 20 + index) for index in range(12)])
    pool = ctx.state[module.KEY]
    assert len(pool["groups"]) == 10
    assert all(len(group["places"]) <= 10 for group in pool["groups"])
    scope = module.with_budget_candidates(ctx, result)["budget_review"]["candidate_scope"]
    assert scope["omitted_search_groups"] == 1
    assert scope["omitted_search_places"] == 32
    assert scope["retained_search_groups"] == 10


def test_duplicate_in_truncated_tail_cannot_leave_a_stale_low_price():
    ctx, result = setup_context(); remember(ctx, place(price=1))
    remember(ctx, *[place(f"filler-{i}", 120) for i in range(10)], place(price=200))
    assert not choices(ctx, result)


def test_whole_city_search_does_not_claim_distance_from_original_station():
    ctx, result = setup_context()
    module.remember_search(ctx, {"keywords": "KTV"}, {"source": "高德地图", "places": [place()]})
    candidate, = choices(ctx, result)
    assert "distance_from_query_center_m" not in candidate
    assert "radius_m" not in candidate["query"]


def test_non_dict_and_uncopyable_results_do_not_break_the_original_tool_response():
    ctx, _ = setup_context()
    assert module.with_budget_candidates(ctx, None) is None
    assert module.with_budget_candidates(ctx, "原结果") == "原结果"
    class CannotCopy:
        def __deepcopy__(self, memo):
            raise ValueError("不能复制")
    result = {"unknown": CannotCopy()}
    assert module.with_budget_candidates(ctx, result) is result


def test_malformed_temporary_state_is_skipped_and_next_valid_search_can_replace_it():
    ctx, result = setup_context()
    ctx.state[module.KEY] = {"invocation_id": "one", "groups": None}
    assert "known_candidates" not in module.with_budget_candidates(ctx, result)["budget_review"]
    remember(ctx, place())
    assert len(choices(ctx, result)) == 1
