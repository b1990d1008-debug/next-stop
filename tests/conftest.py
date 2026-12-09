"""攻略测试使用临时库，并重置各类种子数据的同步标记。"""

from copy import deepcopy

import pytest

from app import storage


@pytest.fixture
def guide_database(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "t.db")
    for flag in ("_events_synced", "_guides_synced", "_postcards_synced"):
        monkeypatch.setattr(storage, flag, False)
    return tmp_path


@pytest.fixture
def sample_itinerary():
    return deepcopy({
        "id": "private-session-date", "title": "原行程", "date": "2026-11-14", "city": "上海",
        "transport": "walking", "start": {"name": "私人起点", "location": "121.1,31.1", "time": "14:00"},
        "end_time": "16:00", "total_travel_min": 30, "spend_per_person": 50,
        "from_guide": {"id": "old-guide"},
        "stops": [
            {"kind": "place", "id": "p-one", "name": "测试第一站", "icon": "☕", "location": "121.2,31.2",
             "start": "14:20", "end": "15:00", "stay_min": 40, "note": "测试亮点",
             "travel": {"duration_min": 20, "path": [{"points": "121.1,31.1;121.2,31.2"}], "origin": "私人起点"},
             "photo": "http://example.test/photo.jpg", "along": {"咖啡": [{"name": "私人起点楼下店", "location": "121.1,31.1"}]}},
            {"kind": "place", "id": "p-two", "name": "测试第二站", "icon": "🏞", "location": "121.3,31.3",
             "start": "15:10", "end": "16:00", "stay_min": 50, "travel": {"duration_min": 10},
             "along": {"咖啡": [{"name": "两站之间的店", "location": "121.25,31.25"}]}},
        ],
    })


@pytest.fixture(autouse=True)
def default_quotas(monkeypatch):
    """每日限额固定成默认值：用户在 .env 里把限额调大以后，这些测试的结果不能跟着变。"""
    from frontend import main

    monkeypatch.setattr(main, "QUOTAS", dict(main.DEFAULT_QUOTAS))
