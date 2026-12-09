"""接力明信片：存取、领取、接力链、对外的数据形状、种子和管理命令。全部用临时库，不联网、不调用大模型。"""

import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from app import storage
from app.guides import POSTCARD_PLACE_KEYS, postcard_place, postcard_public, postcard_wall
from app.tools import amap
from scripts import admin
from scripts import build_guides as build

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def database(tmp_path, monkeypatch):
    """空的临时库，也不导入种子：这里的测试要自己说了算库里有什么。"""
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(storage, "SEED_DIR", tmp_path)
    for flag in ("_events_synced", "_guides_synced", "_postcards_synced"):
        monkeypatch.setattr(storage, flag, False)
    return tmp_path


def card(code, **changes):
    base = dict(code=code, kind="next", from_name="小鱼", note="这家的生煎一定要蘸醋",
                place={"id": "B0TEST", "name": "测试生煎", "icon": "🍜"}, city="上海",
                owner_user_id="owner-" + code, depth=1, created=1.0)
    return {**base, **changes}


# ---------- 存取 ----------
def test_save_and_get_keeps_the_place_snapshot(database):
    storage.save_postcard(card("abc23456", guide_id="g1234567"))
    got = storage.get_postcard("abc23456")
    assert got["place"] == {"id": "B0TEST", "name": "测试生煎", "icon": "🍜"}
    assert (got["kind"], got["depth"], got["opened"], got["hidden"]) == ("next", 1, 0, 0)
    assert got["guide_id"] == "g1234567" and got["claimed_by"] is None
    assert storage.get_postcard("nothere1") is None


def test_hidden_card_is_still_readable_from_storage(database):
    """收回以后库里还在（管理员能恢复）；对外的接口那一层负责返回 404。"""
    storage.save_postcard(card("abc23456"))
    assert storage.set_postcard_hidden("abc23456", True)
    assert storage.get_postcard("abc23456")["hidden"] == 1
    assert storage.list_postcards() == []
    assert [c["code"] for c in storage.list_postcards(include_hidden=True)] == ["abc23456"]
    assert not storage.set_postcard_hidden("nothere1", True)


# ---------- 领取 ----------
def test_claim_skips_own_card_and_takes_the_oldest(database):
    storage.save_postcard(card("mine2345", owner_user_id="me", created=1.0))
    assert storage.claim_next_postcard("me") is None  # 自己留的不会发回给自己
    storage.save_postcard(card("later234", owner_user_id="other", created=3.0))
    storage.save_postcard(card("early234", owner_user_id="other", created=2.0))
    got = storage.claim_next_postcard("visitor")
    assert got["code"] == "mine2345" and got["claimed_by"] == "visitor" and got["claimed_at"]
    # 再领一次，还是同一张，队列不会被同一个人领空
    assert storage.claim_next_postcard("visitor")["code"] == "mine2345"
    assert storage.claim_next_postcard("second")["code"] == "early234"
    assert storage.claim_next_postcard("third")["code"] == "later234"
    assert storage.claim_next_postcard("fourth") is None


def test_claim_never_hands_out_friend_seed_or_hidden_cards(database):
    storage.save_postcard(card("friend23", kind="friend"))
    storage.save_postcard(card("seed-1", kind="seed", depth=0))
    storage.save_postcard(card("hidden23"))
    storage.set_postcard_hidden("hidden23", True)
    assert storage.claim_next_postcard("visitor") is None


# ---------- 接力链 ----------
def test_chain_runs_from_the_first_sender_to_the_current_card(database):
    storage.save_postcard(card("first234", from_name="阿哲", place={"name": "武康大楼"}))
    storage.save_postcard(card("second23", from_name="Mia", parent_code="first234", depth=2, place={"name": "咖啡店"}))
    storage.save_postcard(card("third234", from_name="小鱼", parent_code="second23", depth=3, kind="friend"))
    chain = storage.postcard_chain("third234")
    assert [c["code"] for c in chain] == ["first234", "second23", "third234"]
    assert [c["depth"] for c in chain] == [1, 2, 3]
    assert [c["code"] for c in storage.postcard_chain("third234", limit=2)] == ["second23", "third234"]
    assert storage.postcard_chain("nothere1") == []
    # 中间那张被收回：还算在链里，只是不再显示名字
    storage.set_postcard_hidden("second23", True)
    assert [c["from_name"] for c in storage.postcard_chain("third234")] == ["阿哲", "一位旅行者", "小鱼"]


def test_chain_does_not_loop_forever(database):
    storage.save_postcard(card("loop2345", parent_code="loop3456"))
    storage.save_postcard(card("loop3456", parent_code="loop2345"))
    assert len(storage.postcard_chain("loop2345")) == 2


# ---------- 对外的数据 ----------
def test_public_card_has_only_the_allowed_fields(database, monkeypatch):
    monkeypatch.delenv("APP_NAME", raising=False)
    place = {"id": "B0TEST", "name": "测试生煎", "icon": "🍜", "category": "中餐厅", "rating": 4.6,
             "cost_per_person": 35, "location": "121.4,31.2", "address": "某路 1 号",
             "photo": "https://example.test/a.jpg", "links": {"高德地图": "https://example.test/nav"},
             "travel": {"origin": "私人起点"}, "open_week": "全天", "tel": "不该出现"}
    stored = card("abc23456", place=place, kind="friend", parent_code="first234", depth=2, guide_id="g1234567",
                  claimed_by="someone", claimed_at=5.0, opened=3, hidden=0)
    chain = [card("first234", from_name="阿哲", place={"name": "武康大楼"}), stored]
    guide = {"id": "g1234567", "title": "小鱼的行程", "hidden": 0, "owner_user_id": "owner"}
    public = postcard_public(stored, chain, guide)
    assert set(public) == {"code", "kind", "from_name", "note", "place", "depth", "chain", "guide", "created"}
    assert set(public["place"]) == set(POSTCARD_PLACE_KEYS)
    assert public["chain"] == [{"from_name": "阿哲", "place_name": "武康大楼"}, {"from_name": "小鱼", "place_name": "测试生煎"}]
    assert public["guide"] == {"id": "g1234567", "title": "小鱼的行程"}
    text = json.dumps(public, ensure_ascii=False)
    for secret in ("owner", "claimed", "someone", "私人起点", "不该出现", "opened", "hidden", "parent_code"):
        assert secret not in text
    # 附带的攻略没有了或被隐藏：不再给入口
    assert postcard_public(stored, chain)["guide"] is None
    assert postcard_public(stored, chain, {**guide, "hidden": 1})["guide"] is None


def test_seed_sender_follows_the_product_name(monkeypatch):
    seed = card("seed-1", kind="seed", depth=0, from_name="旅行管家")
    child = card("child234", parent_code="seed-1")
    monkeypatch.delenv("APP_NAME", raising=False)
    assert postcard_public(seed, [seed])["from_name"] == "下一站"
    monkeypatch.setenv("APP_NAME", "下一站")
    assert postcard_public(seed, [seed])["from_name"] == "下一站"
    assert postcard_public(child, [seed, child])["chain"][0]["from_name"] == "下一站"
    assert postcard_wall(seed)["from_name"] == "下一站"
    # 用户自己写的称呼不动，哪怕碰巧和旧名字一样
    assert postcard_public(card("user2345", from_name="旅行管家"), [])["from_name"] == "旅行管家"


def test_place_snapshot_drops_route_and_private_parts():
    stop = {"kind": "place", "id": "B0TEST", "name": "测试生煎", "icon": "🍜", "category": "中餐厅",
            "rating": 4.6, "cost_per_person": None, "location": "121.4,31.2", "address": "",
            "photo": "http://example.test/a.jpg", "links": {"高德地图": "https://example.test/nav"},
            "start": "18:00", "end": "19:00", "stay_min": 60, "note": "我自己的备注",
            "travel": {"origin": "私人起点", "duration_min": 20}, "along": {"咖啡": [{"name": "楼下的店"}]}}
    place = postcard_place(stop)
    assert set(place) == {"id", "name", "icon", "category", "rating", "location", "photo", "links"}
    assert place["photo"] == "https://example.test/a.jpg"  # 网页是 https，图片也要是
    place["links"]["高德地图"] = "改了"
    assert stop["links"]["高德地图"] == "https://example.test/nav"  # 是快照，不是同一份


def test_wall_item_shows_no_more_than_name_note_and_place():
    item = postcard_wall(card("abc23456", depth=2, place={"id": "B0TEST", "name": "测试生煎", "icon": "🍜", "location": "121.4,31.2"}))
    assert item == {"from_name": "小鱼", "note": "这家的生煎一定要蘸醋", "depth": 2, "created": 1.0,
                    "place": {"name": "测试生煎", "icon": "🍜"}}


# ---------- 高德数据里的怪数字 ----------
def test_property_price_is_not_a_per_person_cost():
    """实测：高德给「上海蟠龙新天地」的 cost 是 78574（房价），不能显示成人均。"""
    assert amap._per_person("78574.00") is None
    assert amap._per_person("128.00") == 128.0
    assert amap._per_person(None) is None and amap._per_person("") is None
    poi = {"id": "B0X", "name": "某商业街", "type": "购物服务;特色商业街;特色商业街", "location": "121.2,31.1",
           "business": {"cost": "78574.00", "rating": "4.7"}}
    place = amap._place(poi, "上海")
    assert "cost_per_person" not in place and place["rating"] == 4.7
    poi["business"]["cost"] = "76"
    assert amap._place(poi, "上海")["cost_per_person"] == 76.0


# ---------- 种子明信片 ----------
SEED_TABLE = [
    ("seed-1", "外白渡桥", "傍晚站在桥上往东看，陆家嘴正好亮灯。这一站送给你。"),
    ("seed-2", "武康大楼", "街对面的转角是最好的机位，下午四点光线最柔。这一站送给你。"),
    ("seed-3", "蟠龙新天地", "离会展中心不远，逛完展来这儿吃晚饭、看古镇亮灯。这一站送给你。"),
]


def test_seed_file_matches_the_spec_table():
    cards = json.loads((ROOT / "seed/postcards_seed.json").read_text(encoding="utf-8"))
    assert [(c["code"], c["note"]) for c in cards] == [(code, note) for code, _, note in SEED_TABLE]
    spec = (ROOT / "docs/SPEC-v2.md").read_text(encoding="utf-8")
    for seed, (code, expect, note) in zip(cards, SEED_TABLE):
        assert f"| `{code}` | {expect} | {note} |" in spec
        assert (seed["kind"], seed["from_name"], seed["depth"], seed["owner_user_id"]) == ("seed", "旅行管家", 0, "")
        place = seed["place"]
        assert expect in place["name"] and set(place) <= set(POSTCARD_PLACE_KEYS)
        assert place["id"] and place["location"] and place["links"]["高德地图"].startswith("https://")
        assert place.get("cost_per_person", 0) < amap.MAX_PER_PERSON


def test_seed_cards_load_into_an_empty_database(guide_database):
    seeds = storage.list_postcards(kinds=["seed"])
    assert sorted(c["code"] for c in seeds) == ["seed-1", "seed-2", "seed-3"]
    assert storage.list_postcards() == []  # 默认的列表里没有种子
    assert storage.wall_stats()["postcards_total"] == 0


def test_recalled_seed_stays_recalled_after_a_restart(guide_database, monkeypatch):
    """每个进程启动后都会重新导入种子；管理员收回的那张不能因此又被发出去。"""
    assert len(storage.list_postcards(kinds=["seed"])) == 3  # 第一次用到时导入种子
    assert storage.set_postcard_hidden("seed-2", True)
    storage.bump_postcard_opened("seed-1")
    monkeypatch.setattr(storage, "_postcards_synced", False)  # 相当于重启了一次
    assert sorted(c["code"] for c in storage.list_postcards(kinds=["seed"])) == ["seed-1", "seed-3"]
    assert storage.get_postcard("seed-2")["hidden"] == 1 and storage.get_postcard("seed-1")["opened"] == 1


def found(name):
    return {"places": [{"id": "B0" + name, "name": name, "icon": "🏞", "location": "121.4,31.2", "rating": 4.8,
                        "open_week": "全天", "links": {"高德地图": "https://example.test/nav"}}]}


def test_build_postcards_writes_real_place_snapshots(tmp_path, monkeypatch):
    search = AsyncMock(side_effect=[found("外白渡桥"), found("武康大楼"), found("上海蟠龙新天地")])
    monkeypatch.setattr(build, "search_places", search)
    target = tmp_path / "postcards_seed.json"
    asyncio.run(build.build_postcards(target))
    cards = json.loads(target.read_text(encoding="utf-8"))
    assert [c["place"]["name"] for c in cards] == ["外白渡桥", "武康大楼", "上海蟠龙新天地"]
    assert all("open_week" not in c["place"] for c in cards)
    assert [call.args[0] for call in search.call_args_list] == ["外白渡桥", "武康大楼", "蟠龙新天地"]
    assert all(call.kwargs == {"city": "上海", "limit": 1} for call in search.call_args_list)


def test_build_postcards_stops_on_a_wrong_place(tmp_path, monkeypatch):
    monkeypatch.setattr(build, "search_places", AsyncMock(side_effect=[found("外白渡桥"), found("另一栋楼")]))
    target = tmp_path / "postcards_seed.json"
    target.write_text("previous-version")
    with pytest.raises(build.BuildError, match="seed-2.*要求包含 武康大楼.*另一栋楼"):
        asyncio.run(build.build_postcards(target))
    assert target.read_text() == "previous-version"
    assert not target.with_suffix(".json.tmp").exists()


def test_build_script_can_do_postcards_only(monkeypatch):
    guides, postcards = AsyncMock(), AsyncMock()
    monkeypatch.setattr(build, "build_all", guides)
    monkeypatch.setattr(build, "build_postcards", postcards)
    monkeypatch.setattr(build, "load_dotenv", lambda path: None)
    assert build.main(["postcards"]) == 0
    guides.assert_not_called()
    postcards.assert_called_once()
    assert build.main([]) == 0
    guides.assert_called_once()


# ---------- 管理命令 ----------
def test_admin_can_list_hide_and_show_postcards(database, capsys):
    storage.save_postcard(card("abc23456", owner_user_id="private-owner", claimed_by="private-claimer", claimed_at=2.0))
    storage.save_postcard(card("friend23", kind="friend", created=2.0))
    assert admin.main(["postcards", "list"]) == 0
    output = capsys.readouterr().out.splitlines()
    assert output[0].split("\t") == ["code", "kind", "depth", "hidden", "opened", "claimed", "from_name", "place", "note"]
    assert "abc23456\tnext\t1\t0\t0\t1\t小鱼\t测试生煎\t这家的生煎一定要蘸醋" in output
    assert "private" not in "\n".join(output)  # 不打印谁寄的、谁领的
    assert admin.main(["postcards", "hide", "abc23456"]) == 0
    assert storage.get_postcard("abc23456")["hidden"] == 1
    assert admin.main(["postcards", "show", "abc23456"]) == 0
    assert storage.get_postcard("abc23456")["hidden"] == 0
    assert admin.main(["postcards", "hide", "nothere1"]) == 1


# ---------- 智能体指令和网页文字 ----------
def test_instruction_rule_15_is_copied_from_the_spec(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "offline-dummy")
    from app import agent

    spec = (ROOT / "docs/SPEC-v2.md").read_text(encoding="utf-8")
    rule = spec.split("### 7.6 ", 1)[1].split("```\n", 1)[1].split("\n```", 1)[0]
    assert rule.startswith("15. 明信片：") and rule in agent.INSTRUCTION
    assert agent.INSTRUCTION.index("14. 攻略") < agent.INSTRUCTION.index(rule) < agent.INSTRUCTION.index("16. 工具返回")


def test_page_script_keeps_the_fixed_wording():
    script = (ROOT / "frontend/static/postcard.js").read_text(encoding="utf-8")
    # 智能体靠这两句话认出"明信片"和"补一站"，一个字都不能改
    assert ("`${card.from_name} 给我留了一站「${card.place.name}」（地点编号 ${card.place.id}），"
            "帮我围绕它排${dateWord}的行程，把这一站排进去，直接排`") in script
    assert '"在最后再加一站惊喜：离最后一站近、评分高的，类型你来挑，其它不变"' in script
    for text in (
        "🍫 最后一站，留给谁？", "这趟行程里你最想推荐的一站，可以寄给朋友，也可以留给下一位来的旅行者。",
        "寄给朋友", "留给下一位", "让管家再给我补一站惊喜 →",
        "把哪一站寄出去？", "你的称呼", "写一句话", "比如：这家的生煎一定要蘸醋",
        "附上我的完整行程，朋友可以照着玩", "朋友看到的行程从第一站开始，看不到你的出发点。",
        "留言会被下一位旅行者看到，也可能出现在现场大屏上。", "这份行程里没有可以寄的地点",
        "你接的是 ${got.from_name} 的那一站，这将是这场接力的第 ${got.depth + 1} 站", '"寄出"',
        "把它发给朋友。TA 打开就能看到你留的这一站。", "已放进接力队列。下一位打开${APP_NAME}的人会收到它。",
        "你是这场接力的第 ${result.depth} 站 🎉",
        "${card.from_name} 把 TA 的最后一站留给了你", "上一位旅行者 ${card.from_name} 给你留了一站",
        "${card.from_name}给你留了一站", '"拆开"',
        "这份心意已经传了 ${card.depth} 站", "围绕这一站，帮我排一天", "看看 TA 的完整行程", "先收下，稍后再说",
        "这张明信片不存在或已被收回", "🍫 ${got.from_name} 留给你：${got.place.name}", "🍫 ${got.from_name} 留给你的",
    ):
        assert text in script, text
    # 别人写的称呼和留言只能当文字放进页面；产品名跟着配置走，不写死
    assert "innerHTML" not in script and "旅行管家" not in script
    page = (ROOT / "frontend/static/index.html").read_text(encoding="utf-8")
    assert page.index('id="received"') < page.index('id="memory"')
    assert page.index("/static/personas.js") < page.index("/static/postcard.js")
