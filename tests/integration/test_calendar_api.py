"""日历接口和配置接口：用模拟的会话，不需要智能体服务器。"""

from unittest.mock import AsyncMock
from copy import deepcopy

import httpx
import pytest
from fastapi.testclient import TestClient

from frontend import main


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(main, "_quotas", {})
    monkeypatch.setattr(main, "_quota_date", "")
    with TestClient(main.app) as client:
        yield client


def test_calendar_file_inline_and_download(client, sample_itinerary, monkeypatch):
    monkeypatch.setattr(main, "get_session_state", AsyncMock(return_value={"itinerary": sample_itinerary}))
    monkeypatch.setenv("APP_NAME", "下一站")

    r = client.get("/api/calendar/test-user/test-session.ics")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/calendar")
    assert r.headers["content-disposition"] == 'inline; filename="itinerary.ics"'
    assert r.headers["cache-control"] == "no-store"
    text = r.content.decode("utf-8")
    assert text.startswith("BEGIN:VCALENDAR\r\n") and text.endswith("END:VCALENDAR\r\n")
    assert text.count("BEGIN:VEVENT") == len(sample_itinerary["stops"])
    assert "来自下一站" in text.replace("\r\n ", "")  # 产品名跟着配置走
    # 出发点（可能是用户的家）不出现在日历文件里
    assert "私人起点" not in text

    r = client.get("/api/calendar/test-user/test-session.ics", params={"dl": "1"})
    assert r.status_code == 200
    assert r.headers["content-disposition"] == 'attachment; filename="itinerary.ics"'


def test_calendar_file_errors(client, monkeypatch):
    monkeypatch.setattr(main, "get_session_state", AsyncMock(return_value={}))
    r = client.get("/api/calendar/test-user/test-session.ics")
    assert r.status_code == 404 and r.json()["detail"] == "还没有行程"

    monkeypatch.setattr(main, "get_session_state", AsyncMock(return_value=None))  # 会话没了
    assert client.get("/api/calendar/test-user/test-session.ics").status_code == 404

    assert client.get("/api/calendar/bad id!/test-session.ics").status_code == 400

    monkeypatch.setattr(main, "get_session_state", AsyncMock(side_effect=httpx.ConnectError("x")))
    assert client.get("/api/calendar/test-user/test-session.ics").status_code == 502


def test_calendar_quota_is_per_day(client, sample_itinerary, monkeypatch):
    monkeypatch.setattr(main, "get_session_state", AsyncMock(return_value={"itinerary": sample_itinerary}))
    codes = [client.get("/api/calendar/test-user/test-session.ics").status_code for _ in range(31)]
    assert codes[:30] == [200] * 30 and codes[30] == 429


def test_config_carries_product_name(client, monkeypatch):
    monkeypatch.delenv("APP_NAME", raising=False)
    monkeypatch.delenv("APP_TAGLINE", raising=False)
    cfg = client.get("/api/config").json()
    assert cfg["app_name"] == "下一站" and cfg["app_tagline"] == "说一句话，几秒看懂行程"
    monkeypatch.setenv("APP_NAME", "下一站")
    monkeypatch.setenv("APP_TAGLINE", "走，去下一站")
    cfg = client.get("/api/config").json()
    assert cfg["app_name"] == "下一站" and cfg["app_tagline"] == "走，去下一站"
    page = client.get("/share").text
    assert "<title>扫码体验 · 下一站</title>" in page


@pytest.mark.parametrize("broken", [
    {"name": ""}, {"name": None}, {"start": ""}, {"end": "99:00"},
    {"start": "16:00", "end": "15:00"}, {"start": "16:00", "end": "16:00"},
])
def test_full_day_rejects_broken_stop_instead_of_silently_omitting_it(client, sample_itinerary, monkeypatch, broken):
    itinerary = deepcopy(sample_itinerary)
    itinerary["stops"][1].update(broken)
    monkeypatch.setattr(main, "get_session_state", AsyncMock(return_value={"itinerary": itinerary}))
    response = client.get("/api/calendar/test-user/test-session.ics")
    assert response.status_code == 422
    assert "第 2 站" in response.json()["detail"]
    assert "BEGIN:VEVENT" not in response.text


@pytest.mark.parametrize("stops", [[], "bad", [None]])
def test_full_day_rejects_empty_or_malformed_stops(client, monkeypatch, stops):
    monkeypatch.setattr(main, "get_session_state", AsyncMock(return_value={"itinerary": {"date": "2026-11-15", "stops": stops}}))
    response = client.get("/api/calendar/test-user/test-session.ics")
    assert response.status_code == 422


def test_full_day_rejects_duplicate_event_identity(client, sample_itinerary, monkeypatch):
    itinerary = deepcopy(sample_itinerary)
    itinerary["stops"][0]["index"] = itinerary["stops"][1]["index"] = 1
    monkeypatch.setattr(main, "get_session_state", AsyncMock(return_value={"itinerary": itinerary}))
    response = client.get("/api/calendar/test-user/test-session.ics")
    assert response.status_code == 422 and "站序有重复" in response.json()["detail"]


def test_full_day_contains_every_stop_and_reminder_including_after_midnight(client, sample_itinerary, monkeypatch):
    itinerary = deepcopy(sample_itinerary)
    itinerary["stops"][1].update(start="23:30", end="次日 00:30")
    before = deepcopy(itinerary)
    monkeypatch.setattr(main, "get_session_state", AsyncMock(return_value={"itinerary": itinerary}))
    response = client.get("/api/calendar/test-user/test-session.ics")
    assert response.status_code == 200
    text = response.text.replace("\r\n ", "")
    assert text.count("BEGIN:VCALENDAR") == 1
    assert text.count("BEGIN:VEVENT") == text.count("BEGIN:VALARM") == len(itinerary["stops"])
    assert all(stop["name"] in text for stop in itinerary["stops"])
    assert "T163000Z" in text
    assert itinerary == before
