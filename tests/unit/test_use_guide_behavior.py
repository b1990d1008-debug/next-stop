"""攻略工具的计数、回查和失败边界均离线验证。"""

import asyncio
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from app import storage
from app.guides import make_guide
from app.tools import guides


@pytest.fixture
def prepared(guide_database, sample_itinerary, monkeypatch):
    g = make_guide(sample_itinerary, title="测试攻略", author_name="小旅", tagline="", tags=[],
                   visibility="link", show_start=False, owner_user_id="owner", guide_id="gtest")
    storage.save_guide(g)
    for stop in g["recipe"]["stops"]:
        storage.save_places([{"id": stop["ref"], "name": stop["name"]}])
    def computed(**kw):
        result = {**deepcopy(sample_itinerary), "id": kw["itinerary_id"], "date": kw["date"]}
        for actual, wanted in zip(result["stops"], kw["stops"]):
            actual["id"] = wanted["ref"]
        return result
    compute = AsyncMock(side_effect=computed)
    monkeypatch.setattr(guides, "compute_itinerary", compute)
    search = AsyncMock(side_effect=AssertionError("已有地点不得重搜"))
    monkeypatch.setattr(guides, "search_places", search)
    ctx = SimpleNamespace(state={"ui": "web"}, session=SimpleNamespace(id="test-session-1234", user_id="owner"))
    return g, ctx, compute, search


def test_use_guide_recalculates_and_counts_once(prepared):
    g, ctx, compute, search = prepared
    for _ in range(2):
        result = asyncio.run(guides.use_guide(ctx, " gtest ", "2026-11-21"))
        assert "error" not in result and result["stops"] == g["recipe"]["stops"]
        assert ctx.state["itinerary"]["from_guide"]["id"] == "gtest"
    assert storage.get_guide("gtest")["uses"] == 1
    assert ctx.state["used_guides"] == ["gtest"]
    assert compute.call_args.kwargs["start_point"] == g["recipe"]["start_point"]
    assert compute.call_args.kwargs["start_time"] == g["recipe"]["start_time"]
    assert compute.call_args.kwargs["date"] == "2026-11-21"
    search.assert_not_called()


def test_user_overrides(prepared):
    _, ctx, compute, _ = prepared
    asyncio.run(guides.use_guide(ctx, "gtest", "2026-11-21", start_time=" 15:00 ", start_point=" 人民广场 "))
    assert compute.call_args.kwargs["start_time"] == "15:00"
    assert compute.call_args.kwargs["start_point"] == "人民广场"


def test_missing_places_fallback_without_mutating_recipe(prepared, monkeypatch):
    g, ctx, compute, _ = prepared
    monkeypatch.setattr(storage, "get_place", Mock(return_value=None))
    monkeypatch.setattr(storage, "get_event", Mock(return_value=None))
    search = AsyncMock(side_effect=[{"places": [{"id": "new-id"}]}, {"places": []}])
    monkeypatch.setattr(guides, "search_places", search)
    result = asyncio.run(guides.use_guide(ctx, "gtest", "2026-11-21"))
    assert result["stops"][0]["ref"] == "new-id"
    assert result["stops"][1]["ref"] == g["recipe"]["stops"][1]["name"]
    assert storage.get_guide("gtest")["recipe"] == g["recipe"]
    assert search.call_count == 2


def test_compute_error_does_not_commit_or_count(prepared, monkeypatch):
    _, ctx, _, _ = prepared
    monkeypatch.setattr(guides, "compute_itinerary", AsyncMock(return_value={"error": "日期错误"}))
    commit = Mock(side_effect=AssertionError("错误行程不能保存"))
    monkeypatch.setattr(guides, "commit_itinerary", commit)
    assert asyncio.run(guides.use_guide(ctx, "gtest", "bad")) == {"error": "日期错误"}
    assert storage.get_guide("gtest")["uses"] == 0 and "used_guides" not in ctx.state
    commit.assert_not_called()


def test_hidden_and_missing_guides(prepared):
    _, ctx, compute, _ = prepared
    storage.set_guide_flags("gtest", hidden=True)
    for gid in ["gtest", "not-found"]:
        assert asyncio.run(guides.use_guide(ctx, gid, "2026-11-21")) == {"error": "没有这份攻略"}
    compute.assert_not_called()


def test_unexpected_error_returns_error(prepared, monkeypatch, caplog):
    _, ctx, _, _ = prepared
    monkeypatch.setattr(guides, "compute_itinerary", AsyncMock(side_effect=RuntimeError("离线失败")))
    assert "error" in asyncio.run(guides.use_guide(ctx, "gtest", "2026-11-21"))
    assert "use_guide" in caplog.text
    assert storage.get_guide("gtest")["uses"] == 0


@pytest.mark.parametrize("source", [None, "map", "event", "model_claimed"])
def test_guide_replanning_does_not_trust_legacy_or_automatic_notes(prepared, source):
    g, ctx, compute, _ = prepared
    g["recipe"]["stops"][0]["note"] = "旧稿未经核实的免费包房"
    if source:
        g["recipe"]["stops"][0]["note_source"] = source
        g["itinerary"]["stops"][0]["note_source"] = source
    storage.save_guide(g)
    asyncio.run(guides.use_guide(ctx, "gtest", "2026-11-21"))
    assert compute.call_args.kwargs["trusted_notes"] == {}
    assert all(not stop.get("note") and "note_source" not in stop for stop in compute.call_args.kwargs["stops"])
    assert storage.get_guide("gtest")["recipe"] == g["recipe"]


@pytest.mark.parametrize("source", ["user", "editor_guide"])
@pytest.mark.parametrize("location", ["recipe", "snapshot"])
def test_guide_replanning_keeps_explicit_saved_note_with_its_own_source(prepared, source, location):
    g, ctx, compute, _ = prepared
    recipe_stop = g["recipe"]["stops"][0]
    saved = recipe_stop if location == "recipe" else g["itinerary"]["stops"][0]
    saved.update(note="原文：带水，慢慢走。", note_source=source)
    storage.save_guide(g)
    asyncio.run(guides.use_guide(ctx, "gtest", "2026-11-21"))
    assert compute.call_args.kwargs["trusted_notes"] == {
        0: {"note": "原文：带水，慢慢走。", "note_source": source},
    }
    assert storage.get_guide("gtest")["recipe"] == g["recipe"]


@pytest.mark.parametrize("location", ["recipe", "snapshot"])
def test_guide_replanning_preserves_user_cleared_note(prepared, location):
    g, ctx, compute, _ = prepared
    saved = g["recipe"]["stops"][0] if location == "recipe" else g["itinerary"]["stops"][0]
    saved.update(note="", note_source="user")
    storage.save_guide(g)
    asyncio.run(guides.use_guide(ctx, "gtest", "2026-11-21"))
    assert compute.call_args.kwargs["trusted_notes"] == {0: {"note": "", "note_source": "user"}}


def test_editor_guide_notes_keep_editor_origin_when_missing_place_is_resolved(prepared, monkeypatch):
    g, ctx, compute, _ = prepared
    g["kind"] = "editor"
    g["recipe"]["stops"][0]["note"] = "编辑原稿：逛累了歇脚"
    storage.save_guide(g)
    monkeypatch.setattr(storage, "get_place", Mock(return_value=None))
    monkeypatch.setattr(storage, "get_event", Mock(return_value=None))
    monkeypatch.setattr(guides, "search_places", AsyncMock(side_effect=[{"places": [{"id": "found-id"}]}, {"places": []}]))
    asyncio.run(guides.use_guide(ctx, "gtest", "2026-11-21"))
    assert compute.call_args.kwargs["trusted_notes"] == {
        0: {"note": "编辑原稿：逛累了歇脚", "note_source": "editor_guide"},
    }
    assert storage.get_guide("gtest")["recipe"] == g["recipe"]


@pytest.mark.parametrize("location", ["recipe", "snapshot", "editor_recipe"])
def test_duplicate_guide_visits_keep_each_visits_own_note(prepared, location):
    g, ctx, compute, _ = prepared
    g["recipe"]["stops"][1]["ref"] = g["recipe"]["stops"][0]["ref"]
    g["itinerary"]["stops"][1]["id"] = g["itinerary"]["stops"][0]["id"]
    sources = ["user", "editor_guide"]
    if location == "editor_recipe":
        g["kind"] = "editor"
        sources = ["editor_guide", "editor_guide"]
    records = g["itinerary"]["stops"] if location == "snapshot" else g["recipe"]["stops"]
    for index, record in enumerate(records):
        record["note"] = ["第一次到访：寄存行李", "第二次到访：取回行李"][index]
        if location != "editor_recipe":
            record["note_source"] = sources[index]
    storage.save_guide(g)
    asyncio.run(guides.use_guide(ctx, "gtest", "2026-11-21"))
    assert compute.call_args.kwargs["trusted_notes"] == {
        index: {"note": record["note"], "note_source": sources[index]}
        for index, record in enumerate(records)
    }
    assert storage.get_guide("gtest")["recipe"] == g["recipe"]


def test_guide_does_not_borrow_note_source_from_another_snapshot_position(prepared):
    g, ctx, compute, _ = prepared
    g["itinerary"]["stops"][0].update(note="只属于原第一站", note_source="user")
    g["recipe"]["stops"].reverse()
    storage.save_guide(g)
    asyncio.run(guides.use_guide(ctx, "gtest", "2026-11-21"))
    assert compute.call_args.kwargs["trusted_notes"] == {}


@pytest.mark.parametrize("actual_note,actual_source", [("", None), ("高德资料：营业至18:00", "map")])
def test_guide_tool_returns_computed_notes_not_the_old_recipe(prepared, sample_itinerary, actual_note, actual_source):
    g, ctx, compute, _ = prepared
    actual = deepcopy(sample_itinerary)
    actual["stops"][0].update(id="canonical-id", note=actual_note)
    if actual_source:
        actual["stops"][0]["note_source"] = actual_source
    compute.side_effect = None
    compute.return_value = actual
    result = asyncio.run(guides.use_guide(ctx, "gtest", "2026-11-21"))
    expected = {"ref": "canonical-id", "name": actual["stops"][0]["name"],
                "stay_min": actual["stops"][0]["stay_min"], "note": actual_note}
    if actual_source:
        expected["note_source"] = actual_source
    assert result["stops"][0] == expected
    assert g["recipe"]["stops"][0]["note"] not in str(result["stops"])
