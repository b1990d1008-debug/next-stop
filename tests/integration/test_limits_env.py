"""每日限额可以在 .env 里调：默认值不变，调大调小都生效，写错了不会让网页起不来。用临时库，不联网。"""

from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app import storage
from frontend import main

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def client(guide_database, sample_itinerary, monkeypatch):
    monkeypatch.setattr(main, "get_session_state", AsyncMock(return_value={"itinerary": sample_itinerary}))
    monkeypatch.setattr(main, "_public_url", lambda request: "https://example.test")
    monkeypatch.setattr(main, "_quotas", {})
    monkeypatch.setattr(main, "_quota_date", "")
    with TestClient(main.app) as client:
        yield client


def send(client, **changes):
    return client.post("/api/postcards", json={
        "user_id": "test-owner", "session_id": "test-session", "stop_index": 1, "from_name": "小鱼",
        "note": "这家的生煎一定要蘸醋", "kind": "next", **changes})


def test_defaults_are_the_numbers_in_the_spec():
    assert main.DEFAULT_QUOTAS == {"guide": 5, "postcard": 10, "claim": 5, "ics": 30}
    assert main.QUOTAS == main.DEFAULT_QUOTAS  # 测试里固定成默认值（conftest）


@pytest.mark.parametrize("value,expected", [(None, 10), ("500", 500), (" 40 ", 40), ("", 10), ("很多", 10), ("0", 10), ("-3", 10), ("2.5", 10)])
def test_limit_is_read_from_env_with_a_safe_fallback(monkeypatch, value, expected):
    if value is None:
        monkeypatch.delenv("LIMIT_POSTCARDS_PER_DAY", raising=False)
    else:
        monkeypatch.setenv("LIMIT_POSTCARDS_PER_DAY", value)
    assert main._quota_from_env("postcard") == expected


def test_every_limit_has_its_own_variable(monkeypatch):
    for bucket, name in {"guide": "LIMIT_GUIDES_PER_DAY", "postcard": "LIMIT_POSTCARDS_PER_DAY",
                         "claim": "LIMIT_CLAIMS_PER_DAY", "ics": "LIMIT_CALENDAR_PER_DAY"}.items():
        monkeypatch.setenv(name, "123")
        assert main._quota_from_env(bucket) == 123
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    for name in ("LIMIT_PER_MINUTE", "LIMIT_PER_DAY", "LIMIT_ALL_PER_DAY", "LIMIT_GUIDES_PER_DAY",
                 "LIMIT_POSTCARDS_PER_DAY", "LIMIT_CLAIMS_PER_DAY", "LIMIT_CALENDAR_PER_DAY"):
        assert f"# {name}=" in example, name  # 写在模板里，默认是注释掉的
    assert "\\n" not in example


def test_raised_limits_take_effect(client, monkeypatch):
    """现场把限额调大：同一个 WiFi 出来的第 6 个人也能领到上一位留下的，第 11 张也寄得出去。"""
    monkeypatch.setattr(main, "QUOTAS", {**main.DEFAULT_QUOTAS, "postcard": 12, "claim": 7})
    codes = [send(client, user_id=f"sender-{n:02d}").json()["code"] for n in range(12)]
    assert len(set(codes)) == 12 and send(client).status_code == 429
    got = [client.post("/api/postcards/claim", json={"user_id": f"visitor-{n}"}).json()["postcard"] for n in range(8)]
    assert [card["kind"] for card in got] == ["next"] * 7 + ["seed"]
    assert sum(1 for card in storage.list_postcards(kinds=["next"], limit=50) if card["claimed_by"]) == 7


def test_lowered_limits_take_effect_too(client, monkeypatch):
    monkeypatch.setattr(main, "QUOTAS", {"guide": 1, "postcard": 1, "claim": 1, "ics": 1})
    assert [send(client).status_code for _ in range(2)] == [200, 429]
    publish = {"user_id": "test-owner", "session_id": "test-session", "title": "测试攻略", "author_name": "小旅"}
    assert [client.post("/api/guides", json=publish).status_code for _ in range(2)] == [200, 429]
    assert [client.get("/api/calendar/test-owner/test-session.ics").status_code for _ in range(2)] == [200, 429]
