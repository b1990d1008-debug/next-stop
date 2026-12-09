"""攻略接口仅接收服务端行程，测试全部使用临时库和模拟会话。"""

from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app import storage
from frontend import main


@pytest.fixture
def client(guide_database, sample_itinerary, monkeypatch):
    def forbid_admin_query():
        raise AssertionError("网页接口不能调用管理员全量查询")

    monkeypatch.setattr(storage, "list_all_guides", forbid_admin_query)
    monkeypatch.setattr(main, "get_session_state", AsyncMock(return_value={"itinerary": sample_itinerary}))
    monkeypatch.setattr(main, "_quotas", {})
    monkeypatch.setattr(main, "_quota_date", "")
    with TestClient(main.app) as client:
        yield client


def publish(client, **changes):
    return client.post("/api/guides", json={
        "user_id": "test-owner", "session_id": "test-session", "title": "测试攻略",
        "author_name": "小旅", "tagline": "慢慢走", "tags": ["咖啡"], **changes,
    })


def test_publish_list_detail_delete(client):
    response = publish(client, itinerary={"title": "浏览器伪造行程"})
    assert response.status_code == 200
    result = response.json()
    gid = result["id"]
    assert result["url"].endswith("/g/" + gid)
    assert result["card"]["title"] == "测试攻略"
    assert "owner_user_id" not in result["card"]
    cards = client.get("/api/guides", params={"kinds": "user", "tag": "咖啡"}).json()
    assert [g["id"] for g in cards["guides"]] == [gid]
    detail = client.get(f"/api/guides/{gid}").json()
    assert not {"owner_user_id", "recipe", "visibility"} & detail.keys()
    assert detail["itinerary"]["start"]["name"] == "测试第一站附近"
    assert "along" not in detail["itinerary"]["stops"][0]
    assert detail["itinerary"]["stops"][1]["along"]["咖啡"][0]["name"] == "两站之间的店"
    assert detail["itinerary"]["title"] != "浏览器伪造行程"
    assert client.delete(f"/api/guides/{gid}", params={"user_id": "someone-else"}).status_code == 403
    assert client.delete(f"/api/guides/{gid}", params={"user_id": "test-owner"}).json() == {"ok": True}
    assert client.get(f"/api/guides/{gid}").json() == {"detail": "没有这份攻略"}


def test_link_and_hidden_guides(client):
    gid = publish(client, visibility="link").json()["id"]
    assert client.get("/api/guides", params={"kinds": "user"}).json()["guides"] == []
    assert client.get(f"/api/guides/{gid}").status_code == 200
    assert client.get("/api/guides", params={"ids": gid}).json()["guides"][0]["id"] == gid
    storage.set_guide_flags(gid, hidden=True)
    assert client.get(f"/api/guides/{gid}").status_code == 404
    assert client.get("/api/guides", params={"ids": gid}).json()["guides"] == []


@pytest.mark.parametrize("state", [None, {}, {"itinerary": None}])
def test_missing_itinerary(client, monkeypatch, state):
    monkeypatch.setattr(main, "get_session_state", AsyncMock(return_value=state))
    response = publish(client)
    assert response.status_code == 400
    assert response.json()["detail"] == "还没有行程，先排一份再存"


@pytest.mark.parametrize("changes", [{"author_name": "www.x.cn"}, {"visibility": "other"}, {"title": "长" * 25}])
def test_invalid_public_text(client, changes):
    assert publish(client, **changes).status_code == 422
    assert client.get("/api/guides", params={"kinds": "user"}).json()["guides"] == []


def test_sixth_publish_rejected(client):
    for _ in range(5):
        assert publish(client).status_code == 200
    assert publish(client).status_code == 429
    assert len(client.get("/api/guides", params={"kinds": "user"}).json()["guides"]) == 5


@pytest.mark.parametrize("params", [{"ids": ",".join(f"g{i}" for i in range(31))}, {"limit": 61}, {"limit": 0}, {"sort": "bad"}])
def test_query_limits(client, params):
    assert client.get("/api/guides", params=params).status_code == 422


def test_invalid_session_id_does_not_query_agent(client, monkeypatch):
    fetch = AsyncMock()
    monkeypatch.setattr(main, "get_session_state", fetch)
    assert publish(client, session_id="../bad").status_code == 400
    fetch.assert_not_called()
