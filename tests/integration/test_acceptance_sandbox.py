"""验收工具不能读取正式数据、调用模型或把测试卡混进正式接力。"""

from copy import deepcopy
from datetime import date
import socket
import sqlite3
import sys

from fastapi.testclient import TestClient
import pytest

from app import storage
from frontend import main
from scripts.acceptance_sandbox import BLOCKED, ROOT, sandbox


@pytest.fixture
def preview():
    with sandbox() as app, TestClient(app) as client:
        yield app, client


def claim(client, user):
    response = client.post("/api/postcards/claim", json={"user_id": user})
    assert response.status_code == 200
    return response.json()["postcard"]


def send(client, actor, kind="next", parent=""):
    response = client.post("/api/postcards", json={
        **actor, "stop_index": 1, "kind": kind, "from_name": "隔离验收甲",
        "note": "这份种子快照仅用于验收", "parent_code": parent, "attach_guide": kind == "friend",
    })
    assert response.status_code == 200, response.text
    return response.json()


def test_sandbox_real_routes_relay_wall_and_private_friend(preview):
    app, client = preview
    a, b, c = (app.state.fixture_roles[r] for r in "abc")
    seed = claim(client, a["user_id"])
    assert seed["kind"] == "seed"
    first = send(client, a, parent=seed["code"])
    assert first["depth"] == 1
    assert first["postcard"]["place"]["id"] == app.state.fixture_itinerary["stops"][0]["id"]
    assert claim(client, a["user_id"])["kind"] == "seed"
    assert claim(client, b["user_id"])["code"] == first["code"]
    second = send(client, a, parent=seed["code"])
    assert claim(client, b["user_id"])["code"] == first["code"]
    assert storage.get_postcard(second["code"])["claimed_by"] is None
    assert claim(client, c["user_id"])["code"] == second["code"]
    before = client.get("/api/wall").json()
    assert len(before["latest"]) == 2
    assert all(card["place"]["name"] == first["postcard"]["place"]["name"] for card in before["latest"])
    friend = send(client, a, kind="friend")
    after = client.get("/api/wall").json()
    assert after["latest"] == before["latest"]
    assert after["stats"]["postcards_total"] == before["stats"]["postcards_total"] + 1
    assert friend["url"].startswith("http://testserver/p/")
    public = client.get("/api/postcards/" + friend["code"])
    for private in ("owner_user_id", "claimed_by", a["user_id"], a["session_id"]):
        assert private not in public.text
    guide = client.get("/api/guides/" + public.json()["guide"]["id"]).json()
    snapshot = guide["itinerary"]
    assert snapshot["start"]["name"] == snapshot["stops"][0]["name"] + "附近"
    assert "travel" not in snapshot["stops"][0]
    assert "along" not in snapshot["stops"][0]


def test_sandbox_seed_snapshot_and_footprints_survive_reenter(preview, monkeypatch):
    app, client = preview
    actor = app.state.fixture_roles["a"]
    path = f"/api/session/{actor['user_id']}/{actor['session_id']}"
    state = client.get(path).json()
    expected = deepcopy(app.state.fixture_itinerary)
    expected["id"] = state["itinerary"]["id"]
    assert state["itinerary"] == expected
    monkeypatch.setattr(main, "_today", lambda: date.fromisoformat(expected["date"]))
    response = client.post("/api/trips", json={"user_id": actor["user_id"], "itinerary_id": expected["id"]})
    assert response.status_code == 200
    trip_id = response.json()["trip"]["id"]
    edit_path = f"/api/trips/{actor['user_id']}/{trip_id}"
    assert client.post(edit_path, json={"rating": 4, "note": "只保存到隔离库"}).status_code == 200
    assert client.get("/_acceptance/enter/a").status_code == 200
    saved = client.get(edit_path).json()["trip"]
    assert saved["rating"] == 4 and saved["note"] == "只保存到隔离库"
    assert client.get(path).json() == state
    assert client.get("/api/trips/" + app.state.fixture_roles["b"]["user_id"]).json()["trips"] == []


@pytest.mark.parametrize("path,filename", [("/", "index.html"), ("/wall", "wall.html"), ("/me", "me.html"),
    ("/compare", "compare.html"), ("/static/app.js", "app.js")])
def test_sandbox_serves_unchanged_pages(preview, path, filename):
    _, client = preview
    response = client.get(path)
    assert response.content == (ROOT / "frontend/static" / filename).read_bytes()
    assert response.headers["X-Travel-Acceptance"] == "isolated-seed-snapshot"


@pytest.mark.parametrize("path", ["/api/chat", "/api/chat/", "/api/compare/start", "/api/compare/start/"])
def test_sandbox_refuses_model_requests_before_validation(preview, path):
    _, client = preview
    response = client.post(path, json={})
    assert response.status_code == 503 and response.json() == {"detail": BLOCKED}


def test_sandbox_environment_and_agents_restore(monkeypatch):
    monkeypatch.setenv("AMAP_JS_KEY", "test-not-a-real-key")
    monkeypatch.setenv("CONTEST_API_KEY", "test-not-a-real-key")
    db = storage.DB_PATH
    agent_client = main.agent_http_client
    loaded_agent = "app.agent" in sys.modules
    with sandbox() as app, TestClient(app) as client:
        folder = app.state.database_dir
        assert storage.DB_PATH.is_relative_to(folder)
        assert client.get("/api/config").json()["amap_js_key"] == ""
        assert client.get("/api/config").json()["speeds"] == []
        assert ("app.agent" in sys.modules) == loaded_agent
        response = client.post("/api/session", json={"user_id": "sandbox-new"})
        assert response.status_code == 200
        session = response.json()["session_id"]
        assert client.get("/api/session/sandbox-new/" + session).json()["itinerary"] is None
        assert client.get("/api/session/sandbox-other/" + session).status_code == 404
        with pytest.raises(RuntimeError, match="只能访问自己的临时数据库"):
            sqlite3.connect(ROOT / "data/travel.db")
        with pytest.raises(RuntimeError, match="禁止向外建立连接"):
            socket.create_connection(("127.0.0.1", 8080))
        with socket.socket(type=socket.SOCK_DGRAM) as udp:
            with pytest.raises(RuntimeError, match="禁止向外建立连接"):
                udp.sendto(b"must-not-send", ("127.0.0.1", 9))
        with pytest.raises(RuntimeError, match="禁止向外建立连接"):
            socket.getaddrinfo("offline.invalid", 443)
    assert not folder.exists()
    assert storage.DB_PATH == db
    assert main.agent_http_client is agent_client


def test_sandbox_failure_still_deletes_temporary_database():
    with pytest.raises(ValueError, match="故意中止"):
        with sandbox() as app:
            folder = app.state.database_dir
            assert (folder / "travel.db").exists()
            raise ValueError("故意中止")
    assert not folder.exists()


@pytest.mark.parametrize("database", [":memory:", "file:somewhere?mode=memory&cache=shared"])
def test_sandbox_refuses_nonfile_database(preview, database):
    with pytest.raises(RuntimeError, match="只能访问自己的临时数据库"):
        sqlite3.connect(database)
