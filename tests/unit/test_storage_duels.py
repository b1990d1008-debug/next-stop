"""比一比：去重、最近成功用时和公平配对统计。只用临时数据库，不联网。"""

import sqlite3

import pytest

from app import storage


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "duels.db")
    monkeypatch.setenv("MODEL_PROVIDER", "contest")
    monkeypatch.setenv("CONTEST_MODEL_FAST", "configured-fast")
    monkeypatch.setenv("CONTEST_MODEL", "configured-fine")


def run(pair_id, speed="fast", **changes):
    return {"ts": 1.0, "pair_id": pair_id, "speed": speed, "model": "actual-" + speed,
            "prompt_key": "p1", "ok": 1, "itinerary_seconds": 20.0, "seconds": 25.0,
            "tool_calls": 8, "searches": 4, "stops": 3, "warnings": 0, "along": 0, **changes}


def test_typical_requires_three_successes_and_ignores_failures():
    assert storage.speed_typical("fast") is None
    for pair, seconds in (("one", 18.0), ("two", 20.0)):
        storage.add_duel_run(run(pair, itinerary_seconds=seconds))
    storage.add_duel_run(run("failed", ok=0, itinerary_seconds=None))
    storage.add_duel_run(run("fine-only", "fine", itinerary_seconds=500.0))
    assert storage.speed_typical("fast") is None
    storage.add_duel_run(run("three", itinerary_seconds=25.0))
    assert storage.speed_typical("fast") == 20.0


def test_typical_uses_latest_twenty_successes_by_time_not_insertion_order():
    # 故意逆序写入；较晚插入的旧记录不能把中位数拖偏。
    for number in range(20, 0, -1):
        storage.add_duel_run(run(str(number), ts=float(number), itinerary_seconds=float(number)))
    storage.add_duel_run(run("old", ts=0.0, itinerary_seconds=10000.0))
    storage.add_duel_run(run("new-failed", ts=100.0, ok=0, itinerary_seconds=9000.0))
    assert storage.speed_typical("fast") == 10.5
    assert storage.speed_typical("fast", limit=3) == 19.0
    assert storage.speed_typical("fast", limit=2) is None


def test_summary_uses_only_pairs_where_both_sides_succeeded():
    storage.add_duel_run(run("a", itinerary_seconds=18.0, searches=2, stops=3, along=0, warnings=0))
    storage.add_duel_run(run("a", "fine", itinerary_seconds=40.0, searches=5, stops=5, along=1, warnings=1))
    storage.add_duel_run(run("b", itinerary_seconds=25.0, searches=5, stops=4, along=1, warnings=1))
    storage.add_duel_run(run("b", "fine", itinerary_seconds=51.0, searches=8, stops=6, along=2, warnings=0))
    # 失败那一场，精排的数据也不能混进公平比较里；最新模型仍需如实显示。
    storage.add_duel_run(run("c", ts=10.0, ok=0, itinerary_seconds=None, searches=90,
                             stops=90, along=90, warnings=90, model="fallback-fast"))
    storage.add_duel_run(run("c", "fine", ts=10.0, itinerary_seconds=999.0, searches=90,
                             stops=90, along=90, warnings=90, model="latest-fine"))
    result = storage.duel_summary()
    assert result == {
        "pairs": 2,
        "fast": {"model": "fallback-fast", "runs": 3, "ok": 2, "median_seconds": 21.5,
                 "avg_searches": 3.5, "avg_stops": 3.5, "avg_along": 0.5, "avg_warnings": 0.5},
        "fine": {"model": "latest-fine", "runs": 3, "ok": 3, "median_seconds": 45.5,
                 "avg_searches": 6.5, "avg_stops": 5.5, "avg_along": 1.5, "avg_warnings": 0.5},
    }


def test_unmatched_successes_count_towards_success_rate_but_not_comparison():
    storage.add_duel_run(run("only-fast", itinerary_seconds=18.0))
    storage.add_duel_run(run("only-fine", "fine", itinerary_seconds=40.0))
    summary = storage.duel_summary()
    assert summary["pairs"] == 0
    for speed in ("fast", "fine"):
        assert summary[speed]["runs"] == summary[speed]["ok"] == 1
        for key in ("median_seconds", "avg_searches", "avg_stops", "avg_along", "avg_warnings"):
            assert summary[speed][key] is None


def test_empty_summary_uses_configured_models_and_null_averages():
    summary = storage.duel_summary()
    assert summary["pairs"] == 0
    for speed in ("fast", "fine"):
        assert summary[speed]["model"] == "configured-" + speed
        assert summary[speed]["runs"] == summary[speed]["ok"] == 0
        for key in ("median_seconds", "avg_searches", "avg_stops", "avg_along", "avg_warnings"):
            assert summary[speed][key] is None


def test_repeated_pair_and_speed_replace_the_old_record():
    storage.add_duel_run(run("same", ok=0, itinerary_seconds=None))
    storage.add_duel_run(run("same", ts=2.0, itinerary_seconds=12.3, prompt_key="custom"))
    storage.add_duel_run(run("same", "fine", itinerary_seconds=50.0))
    result = storage.duel_summary()
    assert result["pairs"] == 1 and result["fast"]["runs"] == result["fast"]["ok"] == 1
    assert result["fast"]["median_seconds"] == 12.3
    with sqlite3.connect(storage.DB_PATH) as conn:
        assert conn.execute("SELECT count(*) FROM duel_runs").fetchone()[0] == 2
        assert conn.execute("SELECT prompt_key FROM duel_runs WHERE speed = 'fast'").fetchone()[0] == "custom"


def test_latest_model_comes_from_latest_timestamp_even_if_inserted_earlier():
    storage.add_duel_run(run("new", ts=10.0, model="latest-actual"))
    storage.add_duel_run(run("old", ts=1.0, model="old-actual"))
    assert storage.duel_summary()["fast"]["model"] == "latest-actual"


def test_no_private_fields_are_written_to_duel_runs():
    storage.add_duel_run(run("private", prompt_key="custom", user_id="secret-user",
                             session_id="secret-session", ip="private-ip", message="private-question"))
    with sqlite3.connect(storage.DB_PATH) as conn:
        names = {row[1] for row in conn.execute("PRAGMA table_info(duel_runs)")}
        assert not names.intersection({"user_id", "session_id", "ip", "message"})
        result = str(conn.execute("SELECT * FROM duel_runs").fetchone())
        assert all(value not in result for value in ("secret-user", "secret-session", "private-ip", "private-question"))
