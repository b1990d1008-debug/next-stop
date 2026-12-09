"""接力明信片的接口：寄出、打开、领取、大屏数据。用临时库和模拟的会话，不需要智能体服务器，不联网。"""

from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient

from app import storage
from app.guides import POSTCARD_PLACE_KEYS
from app.ids import ALPHABET
from frontend import main
from scripts import admin

GONE = {"detail": "这张明信片不存在或已被收回"}


@pytest.fixture
def client(guide_database, sample_itinerary, monkeypatch):
    # 第三站是活动：用来测"活动不能当明信片"
    sample_itinerary["stops"].append({"kind": "event", "id": "ev-one", "name": "测试活动", "icon": "🎤",
                                      "start": "16:30", "end": "17:30"})
    monkeypatch.setattr(main, "get_session_state", AsyncMock(return_value={"itinerary": sample_itinerary}))
    monkeypatch.setattr(main, "_public_url", lambda request: "https://example.test")
    monkeypatch.setattr(main, "_quotas", {})
    monkeypatch.setattr(main, "_quota_date", "")
    monkeypatch.delenv("APP_NAME", raising=False)
    with TestClient(main.app) as client:
        yield client


def send(client, **changes):
    return client.post("/api/postcards", json={
        "user_id": "test-owner", "session_id": "test-session", "stop_index": 2, "from_name": "小鱼",
        "note": "这家的生煎一定要蘸醋", "kind": "friend", "parent_code": "", "attach_guide": False, **changes,
    })


def claim(client, user_id):
    return client.post("/api/postcards/claim", json={"user_id": user_id})


def reset_quota(monkeypatch):
    monkeypatch.setattr(main, "_quotas", {})


# ---------- 寄出和打开 ----------
def test_send_to_friend_then_open(client):
    response = send(client, stop_index=1)
    assert response.status_code == 200
    result = response.json()
    code = result["code"]
    assert len(code) == 8 and set(code) <= set(ALPHABET)
    assert result["url"] == "https://example.test/p/" + code and result["depth"] == 1
    card = result["postcard"]
    assert (card["kind"], card["from_name"], card["note"], card["depth"]) == ("friend", "小鱼", "这家的生煎一定要蘸醋", 1)
    assert card["place"] == {"id": "p-one", "name": "测试第一站", "icon": "☕", "location": "121.2,31.2",
                             "photo": "https://example.test/photo.jpg"}
    assert set(card["place"]) <= set(POSTCARD_PLACE_KEYS)
    assert card["chain"] == [{"from_name": "小鱼", "place_name": "测试第一站"}] and card["guide"] is None

    opened = client.get(f"/api/postcards/{code}")
    assert opened.status_code == 200 and opened.json() == card
    client.get(f"/api/postcards/{code}")
    assert storage.get_postcard(code)["opened"] == 2
    # 对外的响应里没有任何能认出寄件人的东西，也没有出发点和路线
    for text in (response.text, opened.text):
        for secret in ("owner_user_id", "claimed_by", "session_id", "test-owner", "test-session", "私人起点", "travel", "along"):
            assert secret not in text


def test_attached_guide_is_link_only_and_hides_the_start(client):
    card = send(client, attach_guide=True).json()["postcard"]
    assert card["guide"]["title"] == "原行程"
    guide = storage.get_guide(card["guide"]["id"])
    assert (guide["visibility"], guide["author_name"], guide["owner_user_id"]) == ("link", "小鱼", "test-owner")
    assert client.get("/api/guides", params={"kinds": "user"}).json()["guides"] == []  # 不进公开列表
    detail = client.get(f"/api/guides/{card['guide']['id']}").json()
    assert detail["itinerary"]["start"]["name"] == "测试第一站附近" and "私人起点" not in str(detail)
    # 寄的人把这份攻略删了：明信片还在，只是不再有"看完整行程"的入口
    assert client.delete(f"/api/guides/{guide['id']}", params={"user_id": "test-owner"}).status_code == 200
    assert client.get(f"/api/postcards/{card['code']}").json()["guide"] is None


def test_guide_title_falls_back_when_the_itinerary_title_is_unusable(client, sample_itinerary):
    sample_itinerary["title"] = "这个标题实在是太长了长到超过了二十四个字还在继续往下写"
    assert send(client, attach_guide=True).json()["postcard"]["guide"]["title"] == sample_itinerary["title"][:24]
    sample_itinerary["title"] = ""
    assert send(client, attach_guide=True).json()["postcard"]["guide"]["title"] == "小鱼的行程"
    sample_itinerary["stops"] = sample_itinerary["stops"][:1]  # 只有 1 站，存不成攻略：照样寄出，只是不附带
    response = send(client, attach_guide=True, stop_index=1)
    assert response.status_code == 200 and response.json()["postcard"]["guide"] is None


def test_card_for_strangers_never_carries_the_full_itinerary(client):
    card = send(client, kind="next", attach_guide=True).json()["postcard"]
    assert card["kind"] == "next" and card["guide"] is None
    assert storage.list_all_guides() == [g for g in storage.list_all_guides() if g["kind"] == "editor"]


@pytest.mark.parametrize("index,detail", [(3, "活动不能当明信片，选一个地点吧"), (0, "没有这一站"), (4, "没有这一站"), (-1, "没有这一站")])
def test_only_a_place_in_the_itinerary_can_be_sent(client, index, detail):
    response = send(client, stop_index=index)
    assert response.status_code == 400 and response.json()["detail"] == detail
    assert storage.list_postcards() == []


@pytest.mark.parametrize("changes,word", [
    ({"note": "详情看 www.example.cn"}, "留言"), ({"note": "加我微信聊"}, "留言"), ({"note": "好"}, "留言"),
    ({"note": "长" * 61}, "留言"), ({"from_name": ""}, "称呼"), ({"from_name": "名" * 13}, "称呼"),
    ({"from_name": "13812345678"}, "称呼"), ({"kind": "seed"}, "朋友"), ({"kind": "public"}, "朋友"),
])
def test_bad_text_or_kind_is_rejected(client, changes, word):
    response = send(client, **changes)
    assert response.status_code == 422 and word in response.json()["detail"]
    assert storage.list_postcards() == []


def test_angle_brackets_are_stripped_from_the_note(client):
    card = send(client, note="<b>好吃</b>到<script>停不下来").json()["postcard"]
    assert card["note"] == "b好吃/b到script停不下来"


@pytest.mark.parametrize("state", [None, {}, {"itinerary": None}])
def test_no_itinerary_no_postcard(client, monkeypatch, state):
    monkeypatch.setattr(main, "get_session_state", AsyncMock(return_value=state))
    response = send(client)
    assert response.status_code == 400 and response.json()["detail"] == "还没有行程，先排一份再寄"


def test_bad_ids_and_agent_down(client, monkeypatch):
    fetch = AsyncMock()
    monkeypatch.setattr(main, "get_session_state", fetch)
    assert send(client, session_id="../bad").status_code == 400
    assert send(client, user_id="x").status_code == 400
    fetch.assert_not_called()
    monkeypatch.setattr(main, "get_session_state", AsyncMock(side_effect=httpx.ConnectError("x")))
    assert send(client).status_code == 502


def test_eleventh_send_in_a_day_is_rejected(client):
    assert [send(client).status_code for _ in range(11)] == [200] * 10 + [429]
    assert len(storage.list_postcards(limit=50)) == 10


# ---------- 接力：第几站、接力链 ----------
def test_depth_grows_along_the_chain(client):
    first = send(client, kind="next", from_name="阿哲", stop_index=1).json()
    second = send(client, from_name="Mia", parent_code=first["code"], user_id="user-two").json()
    third = send(client, from_name="小鱼", parent_code=second["code"], user_id="user-three", stop_index=1).json()
    assert [first["depth"], second["depth"], third["depth"]] == [1, 2, 3]
    assert third["postcard"]["chain"] == [
        {"from_name": "阿哲", "place_name": "测试第一站"}, {"from_name": "Mia", "place_name": "测试第二站"},
        {"from_name": "小鱼", "place_name": "测试第一站"},
    ]
    assert storage.get_postcard(third["code"])["parent_code"] == second["code"]
    assert storage.wall_stats()["longest_chain"] == 3
    # 中间那张被收回以后：后面的还能打开，那个人的名字不再显示
    storage.set_postcard_hidden(second["code"], True)
    names = [c["from_name"] for c in client.get(f"/api/postcards/{third['code']}").json()["chain"]]
    assert names == ["阿哲", "一位旅行者", "小鱼"]


def test_card_after_a_seed_is_the_first_stop(client):
    result = send(client, parent_code="seed-1").json()
    assert result["depth"] == 1  # 管家的开场明信片是第 0 站
    assert [c["from_name"] for c in result["postcard"]["chain"]] == ["下一站", "小鱼"]


def test_missing_or_recalled_parent_starts_a_new_chain(client):
    assert send(client, parent_code="nothere1").json()["depth"] == 1
    assert send(client, parent_code="../../etc").json()["depth"] == 1
    parent = send(client, kind="next").json()
    storage.set_postcard_hidden(parent["code"], True)
    child = send(client, parent_code=parent["code"]).json()
    assert child["depth"] == 1 and storage.get_postcard(child["code"])["parent_code"] is None
    assert len(child["postcard"]["chain"]) == 1


# ---------- 新来的人领一张 ----------
def test_claim_gives_a_seed_when_nobody_left_one(client):
    card = claim(client, "new-visitor").json()["postcard"]
    assert card["code"] in ("seed-1", "seed-2", "seed-3")
    assert (card["kind"], card["from_name"], card["depth"], card["guide"]) == ("seed", "下一站", 0, None)
    # 收到的人马上会让智能体"围绕这一站排一天"，所以那一站必须已经在地点表里
    place = storage.get_place(card["place"]["id"])
    assert place["name"] == card["place"]["name"] and place["city"] == "上海"
    # 种子不会被领走：别人照样能收到
    assert storage.get_postcard(card["code"])["claimed_by"] is None
    assert claim(client, "another-visitor").json()["postcard"]["kind"] == "seed"


def test_seed_rotation_reuses_a_visitors_card_without_skipping_a_turn(client):
    first = claim(client, "rotation-one").json()["postcard"]
    repeated = claim(client, "rotation-one").json()["postcard"]
    second = claim(client, "rotation-two").json()["postcard"]
    third = claim(client, "rotation-three").json()["postcard"]
    fourth = claim(client, "rotation-four").json()["postcard"]
    assert repeated == first
    assert [first["code"], second["code"], third["code"], fourth["code"]] == [
        "seed-1", "seed-2", "seed-3", "seed-1",
    ]
    assert all(storage.get_postcard(code)["claimed_by"] is None for code in ("seed-1", "seed-2", "seed-3"))


def test_seed_rotation_replaces_a_hidden_assignment_and_skips_that_card(client):
    first = claim(client, "hidden-seed-visitor").json()["postcard"]
    assert first["code"] == "seed-1"
    storage.set_postcard_hidden(first["code"], True)
    replacement = claim(client, "hidden-seed-visitor").json()["postcard"]
    assert replacement["code"] == "seed-2"
    assert claim(client, "hidden-seed-visitor").json()["postcard"] == replacement
    assert claim(client, "new-seed-visitor").json()["postcard"]["code"] == "seed-3"
    assert client.get("/api/postcards/" + first["code"]).status_code == 404


@pytest.mark.parametrize("pool", ["all_hidden", "missing_file"])
def test_no_available_seed_returns_null_instead_of_an_error(client, monkeypatch, tmp_path, pool):
    if pool == "all_hidden":
        for seed in storage.list_postcards(kinds=["seed"]):
            storage.set_postcard_hidden(seed["code"], True)
    else:
        monkeypatch.setattr(storage, "SEED_DIR", tmp_path)
        monkeypatch.setattr(storage, "_postcards_synced", False)
    response = claim(client, "empty-seed-visitor")
    assert response.status_code == 200 and response.json() == {"postcard": None}
    # 没有开场卡不影响别人真正留给下一位的卡。
    left = send(client, kind="next").json()
    assert claim(client, "empty-seed-visitor").json()["postcard"]["code"] == left["code"]


def test_existing_seed_assignment_does_not_take_priority_over_a_real_relay(client):
    assert claim(client, "seed-then-relay").json()["postcard"]["code"] == "seed-1"
    left = send(client, kind="next").json()
    assert claim(client, "seed-then-relay").json()["postcard"]["code"] == left["code"]
    assert claim(client, "seed-then-relay").json()["postcard"]["code"] == left["code"]
    # 领到 next 的请求不占用下一张开场卡。
    assert claim(client, "another-seed-visitor").json()["postcard"]["code"] == "seed-2"


def test_seed_assignment_is_private_and_does_not_change_wall_totals(client):
    before = client.get("/api/wall").json()
    response = claim(client, "private-seed-visitor")
    assert response.status_code == 200
    card = response.json()["postcard"]
    assert set(card) == {"code", "kind", "from_name", "note", "place", "depth", "chain", "guide", "created"}
    for private in ("private-seed-visitor", "user_id", "claimed_by", "seed_code", "postcard_seed_assignments"):
        assert private not in response.text
    assert client.get("/api/wall").json() == before


def test_friend_link_keeps_its_contents_while_homepage_cards_rotate(client):
    friend = send(client, attach_guide=True).json()["postcard"]
    path = "/api/postcards/" + friend["code"]
    for visitor in ("friend-viewer-one", "friend-viewer-two", "friend-viewer-three"):
        assert claim(client, visitor).json()["postcard"]["kind"] == "seed"
        opened = client.get(path)
        assert opened.status_code == 200 and opened.json() == friend
    assert storage.get_postcard(friend["code"])["opened"] == 3
    assert storage.get_postcard(friend["code"])["claimed_by"] is None


def test_claim_passes_the_card_to_the_next_person_once(client):
    left = send(client, kind="next", from_name="阿哲").json()
    # 自己留的不会发回给自己
    assert claim(client, "test-owner").json()["postcard"]["kind"] == "seed"
    got = claim(client, "next-visitor")
    card = got.json()["postcard"]
    assert (card["code"], card["kind"], card["from_name"]) == (left["code"], "next", "阿哲")
    assert "claimed_by" not in got.text and "next-visitor" not in got.text and "test-owner" not in got.text
    assert claim(client, "next-visitor").json()["postcard"]["code"] == left["code"]  # 再领还是这一张
    assert claim(client, "third-visitor").json()["postcard"]["kind"] == "seed"  # 队列空了


def test_recalled_card_is_not_handed_out_again(client):
    left = send(client, kind="next").json()
    assert claim(client, "next-visitor").json()["postcard"]["code"] == left["code"]
    storage.set_postcard_hidden(left["code"], True)
    assert claim(client, "next-visitor").json()["postcard"]["kind"] == "seed"


def test_claim_over_the_daily_limit_leaves_the_queue_alone(client, monkeypatch):
    """同一个来源一天领了 5 次以后：不报错，照样给一张管家的；但不再动接力队列，免得被刷空。"""
    first_five = [claim(client, f"visitor-{n}").json()["postcard"]["code"] for n in range(5)]
    assert first_five == ["seed-1", "seed-2", "seed-3", "seed-1", "seed-2"]
    left = send(client, kind="next").json()
    sixth = claim(client, "visitor-six")
    assert sixth.status_code == 200 and sixth.json()["postcard"]["code"] == "seed-3"
    assert claim(client, "visitor-six").json() == sixth.json()
    assert claim(client, "visitor-seven").json()["postcard"]["code"] == "seed-1"
    assert storage.get_postcard(left["code"])["claimed_by"] is None
    reset_quota(monkeypatch)  # 第二天
    assert claim(client, "visitor-six").json()["postcard"]["code"] == left["code"]


def test_claim_does_not_overwrite_a_fuller_place_record(client):
    full = {"id": "B0FULL", "name": "有营业时间的店", "open_week": "周一至周日 10:00-22:00", "city": "上海"}
    storage.save_places([full])
    storage.save_postcard({"code": "seed-9", "kind": "seed", "from_name": "旅行管家", "note": "测试用的留言",
                           "place": {"id": "B0FULL", "name": "有营业时间的店"}, "city": "上海",
                           "depth": 0, "owner_user_id": "", "created": 9})
    assert client.get("/api/postcards/seed-9").status_code == 200
    assert storage.get_place("B0FULL") == full


def test_claim_rejects_a_bad_user_id(client):
    assert client.post("/api/postcards/claim", json={"user_id": "x y"}).status_code == 400


# ---------- 收回、不存在 ----------
def test_recalled_or_unknown_card_is_404(client):
    code = send(client).json()["code"]
    assert admin.main(["postcards", "hide", code]) == 0
    response = client.get(f"/api/postcards/{code}")
    assert response.status_code == 404 and response.json() == GONE
    assert storage.get_postcard(code)["opened"] == 0  # 被收回的不计打开次数
    assert admin.main(["postcards", "show", code]) == 0
    assert client.get(f"/api/postcards/{code}").status_code == 200
    for missing in ("nothere1", "a", "bad code!", "x" * 80):
        response = client.get(f"/api/postcards/{missing}")
        assert response.status_code == 404 and response.json() == GONE


# ---------- 大屏数据 ----------
def test_wall_shows_only_cards_left_for_strangers(client):
    send(client, kind="friend", note="只给朋友看的话")
    left = send(client, kind="next", note="留给下一位的话", from_name="阿哲").json()
    hidden = send(client, kind="next", note="被收回的话").json()
    storage.set_postcard_hidden(hidden["code"], True)
    response = client.get("/api/wall")
    assert response.status_code == 200
    data = response.json()
    assert [(c["from_name"], c["note"], c["depth"]) for c in data["latest"]] == [("阿哲", "留给下一位的话", 1)]
    assert set(data["latest"][0]) == {"from_name", "note", "depth", "created", "place"}
    assert data["latest"][0]["place"] == {"name": "测试第二站", "icon": "🏞"}
    assert data["stats"]["postcards_total"] == 2 and data["stats"]["longest_chain"] == 1
    assert set(data["stats"]) == {"postcards_total", "longest_chain", "guides_total", "itineraries_today"}
    for secret in ("只给朋友看的话", "被收回的话", left["code"], "test-owner", "owner_user_id", "121.3,31.3"):
        assert secret not in response.text
