"""足迹在数据库里的存取：只留一条、别人拿不到、过了日子的行程。用临时库，不联网。"""

import pytest

from app import storage
from app.footprint import make_trip


@pytest.fixture
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(storage, "SEED_DIR", tmp_path)
    for flag in ("_events_synced", "_guides_synced", "_postcards_synced"):
        monkeypatch.setattr(storage, flag, False)
    return tmp_path


def itinerary(date="2026-11-08", session="sessionaaaaaa", **changes):
    base = {"id": f"{session}-{date}", "date": date, "weekday": "周日", "city": "上海", "title": "梧桐区 citywalk",
            "start": {"name": "我家楼下", "location": "121.4,31.2", "time": "14:00"},
            "stops": [{"name": "武康大楼", "icon": "🏞", "start": "14:00", "end": "14:40", "location": "121.43,31.20"}]}
    return {**base, **changes}


def test_recording_the_same_itinerary_twice_keeps_one_trip(database):
    first = storage.save_trip(make_trip(itinerary(), user_id="me", now=100.0))
    assert storage.update_trip(first["id"], "me", rating=4, note="人太多，下次早点去")["rating"] == 4
    changed = itinerary(title="换了一站以后的标题", stops=[{"name": "安福路", "icon": "🛍", "location": "121.44,31.21"}])
    second = storage.save_trip(make_trip(changed, user_id="me", now=200.0))
    trips = storage.list_trips("me")
    assert len(trips) == 1 and trips[0] == second
    # 编号、第一次记的时间、心、感想都留着；标题和快照换成新的
    assert (second["id"], second["created"], second["rating"], second["note"]) == (first["id"], 100.0, 4, "人太多，下次早点去")
    assert (second["title"], second["updated"]) == ("换了一站以后的标题", 200.0)
    assert [s["name"] for s in second["data"]["stops"]] == ["安福路"]


def test_same_itinerary_id_for_two_people_is_two_trips(database):
    mine = storage.save_trip(make_trip(itinerary(), user_id="me", now=1.0))
    theirs = storage.save_trip(make_trip(itinerary(), user_id="someone-else", now=2.0))
    assert mine["id"] != theirs["id"]
    assert [t["id"] for t in storage.list_trips("me")] == [mine["id"]]


def test_other_people_cannot_read_change_or_delete_my_trip(database):
    trip = storage.save_trip(make_trip(itinerary(), user_id="me", now=1.0))
    assert storage.get_trip(trip["id"], "someone-else") is None
    assert storage.update_trip(trip["id"], "someone-else", rating=1, note="乱写") is None
    assert storage.delete_trip(trip["id"], "someone-else") is False
    assert storage.get_trip(trip["id"], "me") == trip  # 一点没变
    assert storage.list_trips("someone-else") == []
    assert storage.delete_trip(trip["id"], "me") is True
    assert storage.get_trip(trip["id"], "me") is None and storage.delete_trip(trip["id"], "me") is False


def test_update_changes_only_what_was_passed(database):
    trip = storage.save_trip(make_trip(itinerary(), user_id="me", now=1.0))
    assert storage.update_trip(trip["id"], "me", note="好玩")["rating"] == 0
    after = storage.update_trip(trip["id"], "me", rating=5)
    assert (after["rating"], after["note"]) == (5, "好玩")
    cleared = storage.update_trip(trip["id"], "me", note="", rating=0)  # 空字符串和 0 是"清空"，不是"不改"
    assert (cleared["rating"], cleared["note"]) == (0, "")
    assert storage.update_trip(trip["id"], "me") == cleared
    assert storage.update_trip("nothere", "me", rating=3) is None


def test_trips_are_listed_newest_first(database):
    for date, now in (("2026-10-07", 3.0), ("2026-11-08", 1.0), ("2026-11-08", 2.0)):
        storage.save_trip(make_trip(itinerary(date, session=f"session{int(now)}aaaaa"), user_id="me", now=now))
    assert [(t["date"], t["created"]) for t in storage.list_trips("me")] == [
        ("2026-11-08", 2.0), ("2026-11-08", 1.0), ("2026-10-07", 3.0)]


def test_itinerary_lookups_are_per_person_and_stop_at_the_given_day(database):
    storage.save_itinerary(itinerary("2026-11-08"), "session-a", "me")
    storage.save_itinerary(itinerary("2026-11-13", title="今天的"), "session-a", "me")
    storage.save_itinerary(itinerary("2026-11-14", title="明天的"), "session-a", "me")
    storage.save_itinerary(itinerary("2026-11-01", session="sessionbbbbbb", title="别人的"), "session-b", "someone-else")
    assert [it["date"] for it in storage.list_user_itineraries("me", "2026-11-13")] == ["2026-11-13", "2026-11-08"]
    assert storage.list_user_itineraries("me", "2026-11-07") == []
    assert [it["title"] for it in storage.list_user_itineraries("someone-else", "2026-11-13")] == ["别人的"]
    assert storage.get_itinerary_for_user("sessionaaaaaa-2026-11-08", "me")["title"] == "梧桐区 citywalk"
    assert storage.get_itinerary_for_user("sessionaaaaaa-2026-11-08", "someone-else") is None
    assert storage.get_itinerary_for_user("nothere", "me") is None
