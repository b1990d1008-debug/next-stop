"""清单类别核对：只在高德分类能证实跨类时报告；证实不了一律放行。不请求模型或高德。"""

import pytest

from app.place_match import category_conflict

CAR = {"id": "poi-car", "name": "阿斯顿·马丁(上海虹桥店)", "typecode": "020000", "type_full": "汽车销售;汽车销售;汽车销售",
       "category": "汽车销售", "address": "吴中路", "location": "0,2", "city": "上海"}
CAFE = {"id": "poi-cafe", "name": "某某咖啡(虹桥天地商场店)", "typecode": "050500", "type_full": "餐饮服务;咖啡厅;咖啡厅",
        "category": "咖啡厅", "address": "申长路虹桥天地商场3层", "location": "0,2", "city": "上海"}


def place(name="某地", typecode="", **more):
    return {"id": "poi-x", "name": name, "typecode": typecode, "location": "0,2", "city": "上海", **more}


def test_coffee_asked_but_car_dealer_major_class_is_a_proven_conflict():
    conflict = category_conflict("阿斯顿发射点咖啡", CAR)
    assert conflict == {"asked_kind": "咖啡", "found_label": "汽车销售"}
    # 具体到品牌的小类同样能证实
    assert category_conflict("阿斯顿发射点咖啡", {**CAR, "typecode": "021500"})["found_label"] == "汽车销售·法拉利销售"


@pytest.mark.parametrize("asked,found", [
    ("某某咖啡(商场店)", CAFE),                                            # 开在商场里的咖啡店：看分类，不看地址
    ("某某咖啡", place("某某咖啡", "050100")),                              # 餐饮大类内不细分
    ("桌游咖啡", place("猫头鹰桌游咖啡", "050500")),                         # 桌游咖啡在餐饮类
    ("桌游咖啡", place("猫头鹰桌游吧", "080300", tags="桌游,聚会")),          # 或在休闲类
    ("咖啡博物馆", place("上海咖啡文化馆", "140100")),                       # 词组合：博物馆也对得上
    ("公园路咖啡馆", place("公园路街心花园", "110100")),                     # 词组合：公园也对得上，不凭一个词定类
    ("公园路咖啡馆", place("公园路咖啡馆", "050500")),
    ("书店里的咖啡", place("某某书店", "061205", tags="图书,咖啡")),         # 书店带咖啡：分类与标签都说明合理
    ("手冲咖啡", place("某某咖啡器具", "060400")),                           # 地点名称自己提到咖啡，不算证实跨类
    ("火锅", place("某某火锅(人民广场店)", "050100")),
])
def test_matching_or_merely_uncertain_results_are_not_blocked(asked, found):
    assert category_conflict(asked, found) is None


@pytest.mark.parametrize("typecode", ["", None, "abc", "02000", "999999", "020000|bad", 20000])
def test_missing_bad_or_unknown_typecode_cannot_prove_anything(typecode):
    assert category_conflict("阿斯顿发射点咖啡", {**CAR, "typecode": typecode}) is None


def test_multiple_typecodes_need_every_code_outside_the_asked_class():
    assert category_conflict("某某咖啡", place("某某综合体", "050500|060100")) is None
    assert category_conflict("某某咖啡", place("某某车行", "020000|010000"))["found_label"] == "汽车销售 / 汽车服务·汽车服务相关"


@pytest.mark.parametrize("asked", ["阿斯顿发射点", "外滩", "上海博物馆东馆", "人民公园", "静安寺"])
def test_lines_without_an_explicit_claim_are_never_judged(asked):
    assert category_conflict(asked, CAR) is None  # 没写明类别：照旧只展示对照，不拦


def test_board_game_claim_outside_dining_and_leisure_is_reported_but_plain_chess_room_is_not():
    assert category_conflict("狼人杀桌游", {**CAR})["asked_kind"] == "桌游"
    assert category_conflict("狼人杀桌游", place("老王棋牌室", "080300")) is None  # 同在休闲类：无法证实跨类，不拦


@pytest.mark.parametrize("asked,tags", [
    ("阿斯顿发射点咖啡", "不提供咖啡"),
    ("阿斯顿发射点咖啡", "咖啡已取消"),
    ("阿斯顿发射点咖啡", "no coffee"),
    ("阿斯顿发射点咖啡", "coffee is unavailable"),
    ("桌游馆", "桌游已取消"),
    ("密室体验馆", "密室目前暂停"),
    ("剧本杀馆", "不再提供剧本杀"),
    ("桌游咖啡", "咖啡、桌游和密室已取消"),
    ("咖啡", "no longer offers coffee and board games"),
])
def test_negated_or_closed_services_do_not_override_proven_cross_category(asked, tags):
    assert category_conflict(asked, {**CAR, "tags": tags}) is not None


def test_closed_service_tag_takes_precedence_over_an_old_shop_name():
    candidate = {**CAR, "name": "汽车咖啡馆", "tags": "咖啡服务已取消"}
    assert category_conflict("阿斯顿发射点咖啡", candidate) is not None


@pytest.mark.parametrize("asked,candidate", [
    ("咖啡", place("某某书店", "061205", tags="图书、咖啡")),
    ("桌游咖啡", place("某某书店", "061205", tags=["桌游已取消", "咖啡开放"])),
    ("桌游咖啡", place("某某书店", "061205", tags="咖啡已取消，桌游开放")),
    ("咖啡", place("无限", "061205", tags="咖啡")),
    ("咖啡", place("某某书店", "061205", tags=["咖啡", "关闭音乐"])),
])
def test_positive_composite_evidence_and_independent_fields_remain_compatible(asked, candidate):
    assert category_conflict(asked, candidate) is None


def test_negation_does_not_turn_this_guard_into_strict_same_category_filtering():
    assert category_conflict("咖啡", {**CAFE, "tags": "咖啡服务暂时关闭"}) is None
    assert category_conflict("咖啡", {**CAR, "typecode": "999999", "tags": "不提供咖啡"}) is None
