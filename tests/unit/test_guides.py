"""分享攻略的隐私边界和存取规则，不使用外部服务。"""

from copy import deepcopy
import json

import pytest

from app import storage
from app.guides import guide_card, guide_public, make_guide


def make(itinerary, **kwargs):
    return make_guide(itinerary, **{**dict(title="测试攻略", author_name="小旅", tagline="", tags=["咖啡"],
        visibility="public", show_start=False, owner_user_id="owner"), **kwargs})


def test_hidden_start_and_immutable_input(sample_itinerary):
    original = deepcopy(sample_itinerary)
    g = make(sample_itinerary)
    snapshot = g["itinerary"]
    assert snapshot["start"]["name"] == "测试第一站附近"
    assert snapshot["start"]["time"] == "14:20"
    assert "travel" not in snapshot["stops"][0]
    assert snapshot["total_travel_min"] == 10
    assert "私人起点" not in json.dumps(guide_public(g), ensure_ascii=False)
    assert "121.1,31.1" not in json.dumps(guide_public(g))
    assert "private-session-date" not in json.dumps(guide_public(g))
    assert "from_guide" not in snapshot
    assert "along" not in snapshot["stops"][0]
    assert snapshot["stops"][1]["along"] == original["stops"][1]["along"]
    assert g["duration_min"] == 100
    assert g["cover"] == "https://example.test/photo.jpg"
    assert g["recipe"]["start_point"] == {"name": "测试第一站附近", "location": "121.2,31.2"}
    assert sample_itinerary == original


def test_visible_start_and_next_day(sample_itinerary):
    sample_itinerary["end_time"] = "次日 01:00"
    g = make(sample_itinerary, show_start=True)
    assert g["itinerary"]["start"] == sample_itinerary["start"]
    assert g["itinerary"]["stops"][0]["travel"] == sample_itinerary["stops"][0]["travel"]
    assert [s["along"] for s in g["itinerary"]["stops"]] == [s["along"] for s in sample_itinerary["stops"]]
    assert g["itinerary"]["total_travel_min"] == 30
    assert g["duration_min"] == 660


@pytest.mark.parametrize("source", ["user", "editor_guide", "map", "event"])
def test_guide_recipe_keeps_existing_note_source_without_claiming_unknown_notes(sample_itinerary, source):
    sample_itinerary["stops"][0]["note_source"] = source
    original = deepcopy(sample_itinerary)
    g = make(sample_itinerary)
    assert g["recipe"]["stops"][0]["note"] == original["stops"][0]["note"]
    assert g["recipe"]["stops"][0]["note_source"] == source
    assert "note_source" not in g["recipe"]["stops"][1]
    assert sample_itinerary == original


@pytest.mark.parametrize("show_start", [False, True])
def test_plan_notes_are_private_even_when_start_is_visible(sample_itinerary, show_start):
    sample_itinerary["plan_check"] = {"draft_id": "private-draft", "problems": ["私人清单内容"]}
    for stop in sample_itinerary["stops"]:
        stop["asked"] = "私人清单原文"
    original = deepcopy(sample_itinerary)
    public = guide_public(make(sample_itinerary, show_start=show_start))
    assert "plan_check" not in public["itinerary"]
    assert all("asked" not in stop for stop in public["itinerary"]["stops"])
    assert "私人清单" not in json.dumps(public, ensure_ascii=False)
    assert sample_itinerary == original


@pytest.mark.parametrize("show_start", [False, True])
@pytest.mark.parametrize("mode, fee, remaining", [
    ("公共交通", 4.2, {"transport": 5.8, "taxi": 20.0, "food": 30.0, "other": 40.0, "total": 95.8}),
    ("打车", 12.3, {"transport": 10.0, "taxi": 7.7, "food": 30.0, "other": 40.0, "total": 87.7}),
    ("步行", None, {"transport": 10.0, "taxi": 20.0, "food": 30.0, "other": 40.0, "total": 100.0}),
])
def test_hidden_start_removes_only_first_leg_fare(sample_itinerary, show_start, mode, fee, remaining):
    sample_itinerary["stops"][0]["travel"].update(mode=mode, fee_yuan=fee)
    sample_itinerary["costs"] = {"transport": 10.0, "taxi": 20.0, "food": 30.0, "other": 40.0, "total": 100.0}
    original = deepcopy(sample_itinerary)
    snapshot = make(sample_itinerary, show_start=show_start)["itinerary"]
    assert snapshot["costs"] == (original["costs"] if show_start else remaining)
    assert sample_itinerary == original


@pytest.mark.parametrize("kwargs", [{"title": "太" * 25}, {"author_name": "13800138000"}, {"visibility": "private"}])
def test_invalid_fields(sample_itinerary, kwargs):
    with pytest.raises(ValueError):
        make(sample_itinerary, **kwargs)


def test_only_real_stops_and_tags(sample_itinerary):
    sample_itinerary["stops"].append({"kind": "other", "id": "invalid"})
    g = make(sample_itinerary, tags=["咖啡", "乱写", "咖啡", "看展", "美食", "夜景"])
    assert g["tags"] == ["咖啡", "看展", "美食"] and g["stop_count"] == 2
    sample_itinerary["stops"][1].pop("id")
    with pytest.raises(ValueError, match="至少要有 2 站"):
        make(sample_itinerary)


def test_public_fields_are_allowlisted(sample_itinerary):
    g = make(sample_itinerary)
    keys = {"id", "kind", "title", "author_name", "tagline", "tags", "cover", "stop_count", "duration_min",
            "spend_per_person", "uses", "created", "stops_preview"}
    assert set(guide_card(g)) == keys
    assert set(guide_public(g)) == keys | {"itinerary", "start_time"}
    assert not {"owner_user_id", "recipe", "visibility"} & guide_public(g).keys()


def test_guide_storage_visibility_and_ownership(guide_database, sample_itinerary):
    for gid, visibility in [("gpublic", "public"), ("glink", "link"), ("ghidden", "public")]:
        storage.save_guide(make(sample_itinerary, guide_id=gid, visibility=visibility))
    storage.set_guide_flags("ghidden", hidden=True)
    assert [g["id"] for g in storage.list_guides(kinds=["user"])] == ["gpublic"]
    assert [g["id"] for g in storage.list_guides(ids=["glink", "ghidden"])] == ["glink"]
    storage.bump_guide_uses("gpublic")
    assert storage.get_guide("gpublic")["uses"] == 1
    assert not storage.delete_guide("gpublic", "other")
    assert storage.delete_guide("gpublic", "owner")
    assert storage.get_guide("gpublic") is None


def _budgeted(sample_itinerary, limit, fee):
    """一份带花费明细和超预算提醒的行程：第一段公共交通收 fee 元。"""
    it = deepcopy(sample_itinerary)
    it["stops"][0]["travel"] = {**(it["stops"][0].get("travel") or {}), "mode": "公共交通", "fee_yuan": fee}
    it["costs"] = {"transport": fee, "taxi": 0, "food": 150, "other": 45, "total": 195 + fee}
    it["over_budget"] = {"limit": limit, "spend": round(195 + fee), "diff": round(195 + fee - limit)}
    return it


def test_hidden_start_updates_over_budget_after_first_leg_fee_is_removed(sample_itinerary):
    # 205 元超预算 5 元；隐藏出发点扣掉第一段 10 元车费后是 195 元，不能还留着“超预算 5 元”。
    it = _budgeted(sample_itinerary, limit=200, fee=10)
    original = deepcopy(it)
    snapshot = make(it)["itinerary"]
    assert snapshot["costs"]["total"] == 195 and "over_budget" not in snapshot
    assert it == original
    # 出发点公开时什么都不扣，提醒原样保留
    assert make(it, show_start=True)["itinerary"]["over_budget"] == original["over_budget"]


def test_hidden_start_keeps_over_budget_consistent_when_still_over(sample_itinerary):
    it = _budgeted(sample_itinerary, limit=180, fee=10)
    snapshot = make(it)["itinerary"]
    assert snapshot["costs"]["total"] == 195
    assert snapshot["over_budget"] == {"limit": 180, "spend": 195, "diff": 15}


def test_hidden_start_does_not_invent_over_budget(sample_itinerary):
    it = _budgeted(sample_itinerary, limit=200, fee=10)
    del it["over_budget"]
    assert "over_budget" not in make(it)["itinerary"]
    it["over_budget"] = {"limit": "很多", "spend": 205, "diff": 5}  # 上限看不懂：不猜，也不留对不上的旧提醒
    assert "over_budget" not in make(it)["itinerary"]
