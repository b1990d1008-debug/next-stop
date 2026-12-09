"""我的足迹的接口：记一条、列表、打心、写感想、删除、示例。用临时库，不需要智能体服务器，不联网。"""

import datetime
import re

import pytest
from fastapi.testclient import TestClient

from app import storage
from frontend import main

TODAY = datetime.date(2026, 11, 13)
ME, OTHER = "test-user-me", "test-user-other"


def itinerary(date, session="sessionaaaaaa", **changes):
    base = {
        "id": f"{session}-{date}", "date": date, "weekday": "周五", "city": "上海", "title": "梧桐区 citywalk",
        "total_travel_min": 58, "costs": {"total": 388.6},
        "start": {"name": "我家楼下", "location": "121.400000,31.200000", "time": "13:50"},
        "stops": [
            {"name": "武康大楼", "icon": "🏞", "start": "14:00", "end": "14:40", "location": "121.43,31.20",
             "note": "先拍一张", "travel": {"distance_m": 1200}},
            {"name": "安福路", "icon": "🛍", "start": "15:00", "end": "16:00", "location": "121.44,31.21",
             "travel": {"distance_m": 2060}},
        ],
    }
    return {**base, **changes}


@pytest.fixture
def client(guide_database, monkeypatch):
    monkeypatch.setattr(main, "_today", lambda: TODAY)
    storage.save_itinerary(itinerary("2026-11-13"), "session-a", ME)
    storage.save_itinerary(itinerary("2026-11-14", title="明天的行程"), "session-a", ME)
    storage.save_itinerary(itinerary("2026-11-08", title="上周的行程"), "session-a", ME)
    storage.save_itinerary(itinerary("2026-11-10", session="sessionbbbbbb", title="别人的行程"), "session-b", OTHER)
    with TestClient(main.app) as client:
        yield client


def record(client, itinerary_id="sessionaaaaaa-2026-11-13", user_id=ME):
    return client.post("/api/trips", json={"user_id": user_id, "itinerary_id": itinerary_id})


def starts(value):
    """把返回里所有叫 start 的值找出来（不管藏在第几层）。"""
    if isinstance(value, dict):
        return [v for k, v in value.items() if k == "start"] + [x for v in value.values() for x in starts(v)]
    if isinstance(value, list):
        return [x for v in value for x in starts(v)]
    return []


# ---------- 记一条 ----------
def test_cannot_record_someone_elses_or_a_future_itinerary(client):
    theirs = record(client, "sessionbbbbbb-2026-11-10")
    assert theirs.status_code == 404 and theirs.json()["detail"] == "找不到这份行程"
    assert record(client, "nothere").status_code == 404
    tomorrow = record(client, "sessionaaaaaa-2026-11-14")
    assert tomorrow.status_code == 400 and tomorrow.json()["detail"] == "还没到那天呢，玩过再来记"
    assert record(client, user_id="bad id!").status_code == 400
    assert client.get(f"/api/trips/{ME}").json()["trips"] == []


def test_record_today_then_it_shows_up_and_leaves_the_pending_list(client):
    before = client.get(f"/api/trips/{ME}").json()
    assert before["sample"] is False and before["trips"] == [] and before["stats"]["trips"] == 0
    # 日子到了、还没记的两份都在待记录里；明天的和别人的不在
    assert [p["itinerary_id"] for p in before["pending"]] == ["sessionaaaaaa-2026-11-13", "sessionaaaaaa-2026-11-08"]
    assert before["pending"][1] == {"itinerary_id": "sessionaaaaaa-2026-11-08", "date": "2026-11-08", "weekday": "周五",
                                    "city": "上海", "title": "上周的行程", "stop_count": 2}

    response = record(client)
    assert response.status_code == 200
    card = response.json()["trip"]
    assert (card["date"], card["title"], card["stop_count"], card["km"], card["spend"]) == ("2026-11-13", "梧桐区 citywalk", 2, 3.3, 389)

    after = client.get(f"/api/trips/{ME}").json()
    assert after["trips"] == [card]
    assert (after["stats"]["trips"], after["stats"]["places"], after["stats"]["km"]) == (1, 2, 3.3)
    assert after["stats"]["cities"] == [{"name": "上海", "count": 1}]
    assert [p["itinerary_id"] for p in after["pending"]] == ["sessionaaaaaa-2026-11-08"]
    # 列表里没有出发点，也没有用户编号
    text = client.get(f"/api/trips/{ME}").text
    assert "我家楼下" not in text and "121.400000" not in text and ME not in text and "user_id" not in text
    assert client.get(f"/api/trips/{OTHER}").json()["trips"] == []


def test_pending_lists_at_most_ten(client):
    for day in range(1, 13):
        storage.save_itinerary(itinerary(f"2026-10-{day:02d}", session=f"session{day:06d}"), "session-x", ME)
    pending = client.get(f"/api/trips/{ME}").json()["pending"]
    assert len(pending) == 10 and pending[0]["date"] == "2026-11-13"  # 最近的在前


def test_recording_again_after_a_change_updates_the_same_trip(client):
    trip = record(client).json()["trip"]
    client.post(f"/api/trips/{ME}/{trip['id']}", json={"rating": 4, "note": "人太多，下次早点去"})
    changed = itinerary("2026-11-13", title="换了一站", stops=[
        {"name": "上海图书馆", "icon": "🖼", "start": "14:00", "end": "15:00", "location": "121.445,31.209"}])
    storage.save_itinerary(changed, "session-a", ME)
    again = record(client).json()["trip"]
    assert (again["id"], again["rating"], again["note"]) == (trip["id"], 4, "人太多，下次早点去")
    assert (again["title"], [s["name"] for s in again["stops"]]) == ("换了一站", ["上海图书馆"])
    assert len(client.get(f"/api/trips/{ME}").json()["trips"]) == 1


# ---------- 打心、写感想 ----------
def test_rating_and_note_rules(client):
    trip = record(client).json()["trip"]
    url = f"/api/trips/{ME}/{trip['id']}"
    assert client.post(url, json={"rating": 6}).status_code == 400
    assert client.post(url, json={"rating": -1}).status_code == 400
    too_long = client.post(url, json={"note": "字" * 61})
    assert too_long.status_code == 400 and "感想" in too_long.json()["detail"]
    assert client.post(url, json={"note": "加我微信聊"}).status_code == 400
    assert client.get(f"/api/trips/{ME}").json()["trips"][0]["rating"] == 0  # 上面几次都没改成

    assert client.post(url, json={"rating": 4}).json()["trip"]["rating"] == 4
    noted = client.post(url, json={"note": "  武康路人太多，\n下次早点去  "}).json()["trip"]
    assert (noted["rating"], noted["note"]) == (4, "武康路人太多，下次早点去")  # 换行和首尾空格被清掉
    assert client.post(url, json={"note": "字" * 60}).status_code == 200
    cleared = client.post(url, json={"note": "", "rating": 0}).json()["trip"]
    assert (cleared["rating"], cleared["note"]) == (0, "")
    assert client.post(url, json={}).json()["trip"] == cleared


def test_detail_has_the_whole_snapshot_only_for_its_owner(client):
    trip = record(client).json()["trip"]
    detail = client.get(f"/api/trips/{ME}/{trip['id']}").json()
    assert detail["trip"] == trip
    assert detail["itinerary"]["start"]["name"] == "我家楼下"  # 自己的数据，本人看得到
    assert detail["itinerary"]["stops"][0]["note"] == "先拍一张"
    for url in (f"/api/trips/{OTHER}/{trip['id']}", f"/api/trips/{ME}/nothere"):
        response = client.get(url)
        assert response.status_code == 404 and response.json()["detail"] == "找不到这条足迹"
    assert client.post(f"/api/trips/{OTHER}/{trip['id']}", json={"rating": 1}).status_code == 404
    assert client.delete(f"/api/trips/{OTHER}/{trip['id']}").status_code == 404
    assert client.get(f"/api/trips/{ME}/{trip['id']}").json()["trip"]["rating"] == 0


def test_delete_brings_back_the_empty_state(client):
    trip = record(client).json()["trip"]
    assert client.delete(f"/api/trips/{ME}/{trip['id']}").json() == {"ok": True}
    assert client.delete(f"/api/trips/{ME}/{trip['id']}").status_code == 404
    after = client.get(f"/api/trips/{ME}").json()
    assert after["trips"] == [] and after["stats"]["trips"] == 0
    assert "sessionaaaaaa-2026-11-13" in [p["itinerary_id"] for p in after["pending"]]  # 又回到待记录里


# ---------- 示例 ----------
def test_sample_footprint_is_built_from_editor_guides(client):
    response = client.get("/api/trips-sample")
    assert response.status_code == 200
    data = response.json()
    assert data["sample"] is True and data["pending"] == [] and len(data["trips"]) == 5
    assert all(t["id"].startswith("sample-ge-") for t in data["trips"])
    assert [t["date"] for t in data["trips"]] == ["2026-11-06", "2026-10-30", "2026-10-23", "2026-10-16", "2026-10-09"]
    assert all(t["weekday"] == "周五" and t["stop_count"] >= 2 and t["rating"] == 0 for t in data["trips"])
    assert data["stats"]["trips"] == 5 and data["stats"]["cities"] == [{"name": "上海", "count": 5}]
    assert (data["stats"]["first_date"], data["stats"]["last_date"]) == ("2026-10-09", "2026-11-06")
    # 说明原话是"搜不到 start 这个键"：卡片里每一站有个 start 是"几点到"，要防的是行程的出发点（一个带坐标的对象）
    found = starts(data)
    assert found and all(isinstance(value, str) and re.fullmatch(r"(次日 )?\d{2}:\d{2}", value) for value in found)
    assert "user_id" not in response.text and '"data"' not in response.text


# ---------- 页面 ----------
def test_footprint_page_is_served_fresh(client):
    response = client.get("/me")
    assert response.status_code == 200 and response.headers["cache-control"] == "no-cache"
    assert "<h1>我的足迹</h1>" in response.text
    for path in ("/static/me.js", "/static/me.css", "/static/flymap.js", "/static/poster.js"):
        assert client.get(path).status_code == 200
    assert client.get("/api/trips/bad id!").status_code == 400
