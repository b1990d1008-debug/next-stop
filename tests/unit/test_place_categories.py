"""通用高德同类规则与基于真实资料的活动细分。"""

import pytest
from frontend import place_categories as categories


@pytest.mark.parametrize("code,label,same,different", [
    ("061205", "书店", "061205", "061204"),
    ("080306", "棋牌室", "080306", "080305"),
    ("080500", "休闲场所", "080501", "080305"),
    ("140100", "博物馆", "140100", "140400"),
])
def test_generic_codes_follow_original_granularity(code, label, same, different):
    result = categories.describe({"typecode": code, "category": "不用于猜测的图标类别", "icon": "🍜"})
    assert result["id"] == "amap_" + code and result["label"] == label
    assert result["_types"] == code
    assert categories.matches({"typecode": same}, result)
    assert not categories.matches({"typecode": different}, result)
    assert not categories.public(result)["price_filter"]


@pytest.mark.parametrize("evidence", [
    {"name": "周末桌游咖啡馆"}, {"tags": "桌面游戏,聚会"}, {"type_full": "体育休闲服务;休闲场所;桌游"},
    {"business": {"tag": "Board Games"}},
])
def test_board_games_use_explicit_metadata_and_allow_compatible_cafe(evidence):
    original = {"typecode": "080306", **evidence}
    result = categories.describe(original)
    assert result["id"] == "activity_board_games" and result["label"] == "桌游"
    assert result["keyword"] == "桌游" and result["_types"] == "050000|080000"
    assert categories.matches({"typecode": "050500", "name": "桌游咖啡"}, result)
    assert categories.matches({"typecode": "080500", "tags": "桌面游戏"}, result)
    assert not categories.matches({"typecode": "080306", "name": "麻将棋牌"}, result)
    assert not categories.matches({"typecode": "080304", "name": "普通酒吧"}, result)
    assert not categories.matches({"typecode": "061205", "name": "桌游销售书店"}, result)
    assert not categories.matches({"name": "桌游", "icon": "🎲"}, result)


@pytest.mark.parametrize("name,identity,keyword", [
    ("密室逃脱体验", "activity_escape_room", "密室"),
    ("剧本杀馆", "activity_scripted_mystery", "剧本杀"),
    ("桌游剧本杀", "activity_board_games_scripted_mystery", "桌游 剧本杀"),
])
def test_other_explicit_activities_and_combined_evidence(name, identity, keyword):
    result = categories.describe({"typecode": "080500", "name": name})
    assert result["id"] == identity and result["keyword"] == keyword
    assert categories.matches({"typecode": "080500", "name": name}, result)
    assert not categories.matches({"typecode": "080500", "name": "普通娱乐场所"}, result)
    if "board_games" in identity:
        assert not categories.matches({"typecode": "080500", "name": "只有桌游"}, result)


def test_broad_unproven_activity_and_future_codes_require_detail():
    assert categories.describe({"typecode": "080000", "name": "休闲中心", "icon": "🎲"}) is None
    assert categories.describe({"typecode": "080000", "name": "桌游中心"})["id"] == "activity_board_games"
    future = {"typecode": "089901", "type_full": "体育休闲服务;新类;未来体验馆"}
    assert categories.describe(future) is None
    result = categories.describe(future, detail_verified=True)
    assert result["label"] == "未来体验馆" and result["_types"] == "089901"
    assert categories.matches({"typecode": "089901"}, result)
    assert not categories.matches({"typecode": "080500"}, result)
    assert categories.describe({"typecode": "089901"}, detail_verified=True) is None


@pytest.mark.parametrize("tags", ["不提供桌游", "no board games", "without board games", "没有桌面游戏"])
def test_explicit_absence_is_not_activity_evidence(tags):
    result = categories.describe({"typecode": "050500", "name": "普通咖啡馆", "tags": tags})
    assert result["id"] == "dining"
    board_games = categories.describe({"typecode": "080306", "name": "桌游馆"})
    assert not categories.matches({"typecode": "050500", "tags": tags}, board_games)


@pytest.mark.parametrize("activity", ["桌游", "密室逃脱", "剧本杀"])
@pytest.mark.parametrize("description", [
    "不再提供{}", "已停止提供{}", "暂停{}", "取消了{}", "{}已取消", "{}目前暂停",
    "{}（暂时关闭）", "{}：不再提供",
])
def test_closed_activity_is_not_a_matching_candidate(activity, description):
    target = categories.describe({"typecode": "080500", "name": activity + "体验馆"})
    # 店名可能没有跟着停办公告修改，不能压过明确的否定资料。
    candidate = {"typecode": "050500", "name": activity + "咖啡馆", "tags": description.format(activity)}
    assert not categories.matches(candidate, target)
    assert categories.describe(candidate)["id"] == "dining"


@pytest.mark.parametrize("description", [
    "no longer offering board games", "board games are unavailable", "escape rooms closed",
    "escape room is no longer available",
])
def test_english_activity_closure_is_not_positive_evidence(description):
    candidate = {"typecode": "050500", "business": {"tag": description}}
    assert categories.describe(candidate)["id"] == "dining"


def test_activity_negation_does_not_discard_other_positive_activity_or_cross_fields():
    candidate = {"typecode": "080500", "name": "桌游密室馆", "tags": ["桌游已取消", "密室逃脱开放"]}
    assert categories.describe(candidate)["id"] == "activity_escape_room"
    board_games = categories.describe({"typecode": "080500", "name": "桌游馆"})
    escape_room = categories.describe({"typecode": "080500", "name": "密室馆"})
    assert not categories.matches(candidate, board_games)
    assert categories.matches(candidate, escape_room)
    assert categories.describe({"typecode": "080500", "name": "无限", "tags": "桌游"})["id"] == "activity_board_games"
    assert categories.describe({"typecode": "080500", "tags": ["桌游", "关闭音乐"]})["id"] == "activity_board_games"


@pytest.mark.parametrize("description,expected", [
    ("不再提供桌游和密室", "dining"),
    ("桌游、密室已取消", "dining"),
    ("停止提供桌游、密室和剧本杀", "dining"),
    ("桌游服务与密室活动已取消", "dining"),
    ("桌游活动已取消，密室开放", "activity_escape_room"),
    ("桌游不再开放，密室开放", "activity_escape_room"),
    ("桌游、密室不提供，剧本杀开放", "activity_scripted_mystery"),
    ("no longer offers board games and escape rooms", "dining"),
    ("board games and escape rooms are unavailable", "dining"),
])
def test_shared_closure_only_applies_to_explicitly_joined_activities(description, expected):
    candidate = {"typecode": "050500", "tags": description}
    assert categories.describe(candidate)["id"] == expected
