"""基础存取和隐私筛选使用临时库，不碰已有行程。"""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from app import storage


@pytest.fixture
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(storage, "SEED_DIR", tmp_path)
    for flag in ("_events_synced", "_guides_synced", "_postcards_synced"):
        monkeypatch.setattr(storage, flag, False)
    return tmp_path


def guide(id="gtest", visibility="public"):
    return dict(id=id, kind="user", visibility=visibility, title="测试攻略", author_name="测试",
                city="上海", tags=["咖啡"], stop_count=2, duration_min=60, start_time="14:00",
                recipe={}, itinerary={}, owner_user_id="owner", created=1, updated=1)


def card(code="test", **changes):
    return dict(dict(code=code, kind="next", from_name="测试", note="测试留言", place={"name":"测试地点"},
                     city="上海", owner_user_id="owner", created=1), **changes)


def test_guides_and_seed(database):
    storage.save_guide(guide())
    storage.save_guide(guide("glink", "link"))
    assert [g["id"] for g in storage.list_guides(tag="咖啡")] == ["gtest"]
    assert len(storage.list_guides(ids=["glink"])) == 1
    assert storage.list_guides(ids=[]) == []
    storage.bump_guide_uses("gtest")
    assert storage.set_guide_flags("gtest", hidden=True)
    (database / "guides_editor.json").write_text(json.dumps([guide()]))
    storage._guides_synced = False
    g = storage.get_guide("gtest")
    assert g["uses"] == 1 and g["hidden"] == 1
    assert storage.list_guides() == []
    assert not storage.delete_guide("gtest", "someone")
    assert storage.delete_guide("gtest", "owner")
    with storage._connect() as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000


def test_claim_chain_stats(database):
    storage.save_postcard(card())
    assert storage.claim_next_postcard("owner") is None
    with ThreadPoolExecutor(2) as pool:
        claimed = list(pool.map(storage.claim_next_postcard, ["a", "b"]))
    assert sum(c is not None for c in claimed) == 1
    winner = next(c for c in claimed if c)
    assert storage.claim_next_postcard(winner["claimed_by"])["code"] == "test"
    storage.save_postcard(card("child", parent_code="test", depth=2, kind="friend"))
    storage.bump_postcard_opened("child")
    assert storage.get_postcard("child")["opened"] == 1
    assert storage.wall_stats()["longest_chain"] == 2
    storage.set_postcard_hidden("test", True)
    chain = storage.postcard_chain("child")
    assert [c["code"] for c in chain] == ["test", "child"]
    assert chain[0]["from_name"] == "一位旅行者"
    assert storage.list_postcards(kinds=["next"]) == []
    assert len(storage.list_postcards(include_hidden=True)) == 2
