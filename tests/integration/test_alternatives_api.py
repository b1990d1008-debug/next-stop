"""免模型选同类地点完整协议：临时数据库、模拟高德及 ADK PATCH。"""
import json
from contextlib import asynccontextmanager
from copy import deepcopy
import httpx
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from app import storage
from frontend import alternatives as alt, session_guard as guard
from tests.unit.test_alternatives import checked_itinerary, itinerary

OWNER = ("offline-user", "offline-session")


@pytest.fixture
def sandbox(guide_database, monkeypatch):
    alt._queries.clear(); alt._proposals.clear(); alt._pending.clear(); alt._limits.clear()
    guard._busy.clear(); guard._blocked.clear()
    initial = itinerary()
    state = {"itinerary": deepcopy(initial), "itinerary_days": {initial["date"]: initial["id"], "other-day": "other-id"},
             "trip_request": {"budget": "人均100元以内"}, "user:profile": {"food": "不吃辣", "interests": ["咖啡"]}, "untouched": "keep"}
    storage.save_itinerary(initial, OWNER[1], OWNER[0])
    box = {"state": state, "queries": [], "patches": [], "routes": [], "mode": "ok", "fail_read": False}
    async def read(user, session):
        if box["fail_read"]: raise httpx.ReadError("private")
        return deepcopy(box["state"]) if (user, session) == OWNER else None
    async def query(path, params, ttl):
        box["queries"].append((path, params))
        if path == "/v5/place/detail":
            return deepcopy(box.get("detail", {"pois": []}))
        if "pois" in box:
            return {"pois": deepcopy(box["pois"])}
        return {"pois": [
            {"id": "p-old", "name": "原餐厅", "location": "121.472,31.230", "typecode": "050100", "type": "餐饮服务;中餐厅", "business": {}},
            {"id": "p-new", "name": "自选餐厅", "location": "121.474,31.230", "typecode": "050100", "type": "餐饮服务;中餐厅", "business": {"rating": "4.7", "cost": "300", "opentime_week": "每天 10:00-12:00"}},
            {"id": "p-new", "name": "重复", "location": "121.474,31.230"},
            {"id": "p-unknown", "name": "没有评分的店", "location": "121.475,31.230", "typecode": "050500", "type": "餐饮服务;咖啡厅", "business": {}},
            {"id": "p-unresolved", "name": "精简后类别无法核实", "location": "121.475,31.230", "type": "餐饮服务;未列入回退表的子类;其他", "business": {}},
            {"id": "p-far", "name": "过远", "location": "122.4,31.2"},
            {"id": "p-bad", "name": "坏坐标", "location": "nan,31"}]}
    async def route(a, b, mode, city):
        box["routes"].append((a["name"], b["name"]))
        return {"duration_min": 45, "mode": "步行", "distance_m": 500}
    def handler(req):
        assert req.method == "PATCH"
        assert req.url.path.endswith(f"/users/{OWNER[0]}/sessions/{OWNER[1]}")
        payload = json.loads(req.content); box["patches"].append(payload)
        if box["mode"] == "reject": return httpx.Response(422)
        if box["mode"] == "late": raise httpx.ReadTimeout("private")
        box["state"].update(deepcopy(payload["state_delta"]))
        if box["mode"] == "applied_timeout": raise httpx.ReadTimeout("private")
        if box["mode"] == "unknown": box["fail_read"] = True; raise httpx.ReadError("private")
        return httpx.Response(200, json={"state": box["state"]})
    @asynccontextmanager
    async def client(**kwargs):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c: yield c
    monkeypatch.setattr(alt, "get_session_state", read)
    monkeypatch.setattr(alt, "agent_http_client", client)
    monkeypatch.setattr(alt.amap, "_get", query)
    monkeypatch.setattr(alt.amap, "route_between", route)
    monkeypatch.setattr(alt.storage, "get_event", lambda _: {"start": "2026-11-15T12:10:00"})
    app = FastAPI(); app.include_router(alt.router)
    with TestClient(app) as http: yield http, box
    alt._queries.clear(); alt._proposals.clear(); alt._pending.clear(); guard._busy.clear(); guard._blocked.clear()


def post(client, path, **body):
    return client.post("/api/stops/" + path, json={"user_id": OWNER[0], "session_id": OWNER[1], **body})


def query(client, **extra):
    return post(client, "alternatives", **{"itinerary_id": "itinerary-test", "stop_index": 1, **extra})


def proposal(client):
    q = query(client); assert q.status_code == 200, q.text
    p = post(client, "replace-preview", query_token=q.json()["query_token"], place_id="p-new")
    assert p.status_code == 200, p.text
    return p.json()


def test_candidates_center_types_filtering_and_no_model_or_session_write(sandbox):
    c, b = sandbox; r = query(c)
    assert r.status_code == 200
    d = r.json(); assert [p["id"] for p in d["places"]] == ["p-new", "p-unknown"]
    assert d["category_kind"] == d["stop"]["category_kind"] == "dining"
    assert d["places"][1]["rating"] is None and d["places"][1]["cost_per_person"] is None
    assert b["queries"][0][1]["location"] == "121.472000,31.230000"
    assert b["queries"][0][1]["types"] == "050000" and b["queries"][0][1]["page_size"] == 20
    assert not b["patches"] and not b["routes"]
    assert storage.get_itinerary_for_user("itinerary-test", OWNER[0]) == itinerary()
    assert "私人出发点" not in r.text and "user_id" not in r.text


def test_preview_only_two_routes_and_apply_keeps_state_consistent(sandbox):
    c, b = sandbox; p = proposal(c)
    assert len(b["routes"]) == 2 and not b["patches"]
    assert isinstance(p["warnings"], list) and p["warnings"]
    assert b["state"]["itinerary"] == itinerary()
    r = post(c, "replace-apply", proposal_token=p["proposal_token"])
    assert r.status_code == 200, r.text
    saved = r.json()["itinerary"]
    assert b["state"]["itinerary"] == storage.get_itinerary_for_user("itinerary-test", OWNER[0]) == saved
    assert b["state"]["untouched"] == "keep" and b["state"]["itinerary_days"]["other-day"] == "other-id"
    assert b["state"]["user:profile"]["food"] == "不吃辣"
    assert set(b["patches"][0]["state_delta"]) == {"itinerary", "itinerary_days"}
    assert storage.get_replacement_pending(*OWNER) is None
    assert post(c, "replace-apply", proposal_token=p["proposal_token"]).status_code == 200
    assert len(b["patches"]) == 1


def test_checked_plan_report_expires_on_replacement_preview_and_saved_snapshot(sandbox):
    c, b = sandbox
    original = checked_itinerary()
    b["state"]["itinerary"] = deepcopy(original)
    storage.save_itinerary(original, OWNER[1], OWNER[0])
    p = proposal(c)
    updated = p["itinerary"]
    assert "plan_check" not in updated
    assert updated["stops"][0] == original["stops"][0]
    assert all("asked" not in stop for stop in updated["stops"][1:])
    assert b["state"]["itinerary"] == storage.get_itinerary_for_user(original["id"], OWNER[0]) == original
    result = post(c, "replace-apply", proposal_token=p["proposal_token"])
    assert result.status_code == 200 and result.json()["itinerary"] == updated
    assert b["state"]["itinerary"] == storage.get_itinerary_for_user(original["id"], OWNER[0]) == updated
    assert "plan_check" not in b["patches"][0]["state_delta"]["itinerary"]
    assert post(c, "replace-apply", proposal_token=p["proposal_token"]).json()["itinerary"] == updated
    assert len(b["patches"]) == 1


def test_revision_tokens_ownership_and_expiry(sandbox):
    c, b = sandbox; q = query(c).json()
    assert post(c,"replace-preview",query_token=q["query_token"],place_id="not-returned").status_code == 400
    assert post(c,"replace-preview",user_id="another-user",query_token=q["query_token"],place_id="p-new").status_code == 409
    b["state"]["itinerary"]["title"] = "新版"
    storage.save_itinerary(b["state"]["itinerary"],OWNER[1],OWNER[0])
    assert post(c,"replace-preview",query_token=q["query_token"],place_id="p-new").status_code == 409
    alt._queries[q["query_token"]]["created"] -= 601
    assert post(c,"replace-preview",query_token=q["query_token"],place_id="p-new").status_code == 409
    assert not b["patches"]


@pytest.mark.parametrize("mode,code", [("reject",502),("applied_timeout",200)])
def test_patch_response_not_trusted_without_state_read(sandbox, mode, code):
    c,b=sandbox;p=proposal(c);b["mode"]=mode
    r=post(c,"replace-apply",proposal_token=p["proposal_token"])
    assert r.status_code==code
    if mode=="reject": assert b["state"]["itinerary"]==itinerary() and storage.get_replacement_pending(*OWNER) is None
    else: assert storage.get_itinerary_for_user("itinerary-test",OWNER[0])==b["state"]["itinerary"]


def test_uncertain_patch_recovers_after_process_memory_loss(sandbox):
    c,b=sandbox;p=proposal(c);b["mode"]="unknown"
    assert post(c,"replace-apply",proposal_token=p["proposal_token"]).status_code==502
    assert storage.get_replacement_pending(*OWNER)
    alt._queries.clear();alt._proposals.clear();alt._pending.clear();guard._blocked.clear()
    with pytest.raises(HTTPException): guard.assert_session_available(*OWNER)
    b["fail_read"]=False
    result=post(c,"replace-reconcile")
    assert result.status_code==200,result.text
    assert len(b["patches"])==1
    assert storage.get_itinerary_for_user("itinerary-test",OWNER[0])==b["state"]["itinerary"]
    guard.assert_session_available(*OWNER)


def test_local_save_failure_keeps_confirmed_pending_for_retry(sandbox,monkeypatch):
    c,b=sandbox;p=proposal(c);original=storage.save_itinerary
    def failed(*args,**kwargs): raise OSError("private storage path")
    monkeypatch.setattr(storage,"save_itinerary",failed)
    r=post(c,"replace-apply",proposal_token=p["proposal_token"])
    assert r.status_code==502 and "private" not in r.text
    assert storage.get_replacement_pending(*OWNER)
    blocked=query(c)
    assert blocked.status_code==409 and blocked.headers["X-Trip-Conflict"]=="replacement_pending"
    monkeypatch.setattr(storage,"save_itinerary",original)
    assert post(c,"replace-reconcile").status_code==200
    assert len(b["patches"])==1 and storage.get_replacement_pending(*OWNER) is None


def test_timeout_followed_by_old_read_stays_blocked_until_late_write_observed(sandbox):
    c,b=sandbox;p=proposal(c);b["mode"]="late"
    assert post(c,"replace-apply",proposal_token=p["proposal_token"]).status_code==502
    assert storage.get_replacement_pending(*OWNER)
    assert post(c,"replace-reconcile").status_code==502
    assert len(b["patches"])==1, "核对不能盲目再次PATCH"
    b["state"].update(deepcopy(b["patches"][0]["state_delta"]))
    assert post(c,"replace-reconcile").status_code==200
    assert storage.get_replacement_pending(*OWNER) is None
    guard.assert_session_available(*OWNER)


def test_query_is_unlocked_during_search_but_rejects_changed_snapshot(sandbox,monkeypatch):
    c,b=sandbox;old=alt.amap._get
    async def changed(*args,**kwargs):
        guard.assert_session_available(*OWNER)
        value=await old(*args,**kwargs)
        b["state"]["itinerary"]["title"]="另一轮已改"
        storage.save_itinerary(b["state"]["itinerary"],OWNER[1],OWNER[0])
        return value
    monkeypatch.setattr(alt.amap,"_get",changed)
    assert query(c).status_code==409 and not alt._queries and not b["patches"]


def test_busy_and_rate_limit_reject_before_amap(sandbox):
    c,b=sandbox;guard._busy.add(OWNER)
    assert query(c).status_code==409 and not b["queries"]
    guard._busy.clear()
    for _ in range(12): assert query(c).status_code==200
    assert query(c).status_code==429 and len(b["queries"])==12


@pytest.mark.parametrize("extra", [{"radius_m":9999},{"keyword":"字"*31},{"stop_index":True},{"stop_index":99},{"itinerary_id":"other"},{"stop_id":"old-version-poi"}])
def test_invalid_selection_never_queries_or_writes(sandbox,extra):
    c,b=sandbox
    r=post(c,"alternatives",**{"itinerary_id":"itinerary-test","stop_index":1,**extra})
    assert r.status_code in (400,409) and not b["queries"] and not b["patches"]


def _change_stop(box, **fields):
    box["state"]["itinerary"]["stops"][1].update(fields)
    storage.save_itinerary(box["state"]["itinerary"], OWNER[1], OWNER[0])


def _mixed_pois():
    return [
        {"id": "dining-new", "name": "公园主题餐厅", "typecode": "050100", "type": "餐饮服务;中餐厅", "location": "121.474,31.230"},
        {"id": "park-new", "name": "新公园", "typecode": "110101", "type": "风景名胜;公园广场;公园", "location": "121.474,31.230"},
        {"id": "museum-new", "name": "新博物馆", "typecode": "140100", "type": "科教文化服务;博物馆", "location": "121.475,31.230"},
        {"id": "museum-legacy", "name": "旧资料博物馆", "type": "科教文化服务;博物馆", "location": "121.475,31.230"},
        {"id": "shop-new", "name": "公园博物馆广场", "typecode": "060100", "type": "购物服务;商场", "location": "121.474,31.230"},
        {"id": "school-new", "name": "学校", "typecode": "141200", "type": "科教文化服务;学校", "location": "121.474,31.230"},
        {"id": "unknown", "name": "餐厅公园", "location": "121.474,31.230"},
        {"id": "bad-code", "name": "类别冲突", "typecode": "060100", "type": "餐饮服务;中餐厅", "location": "121.474,31.230"},
    ]


@pytest.mark.parametrize("kind,fields,keyword,expected", [
    ("dining", {"name": "公园主题餐厅", "category": "中餐厅", "typecode": "050100", "icon": "🌳"}, "博物馆", ["dining-new"]),
    ("sightseeing", {"name": "咖啡主题公园", "category": "公园广场", "typecode": "110101", "icon": "🍜"}, "火锅", ["park-new"]),
])
def test_mixed_upstream_and_cross_category_keyword_cannot_escape_original_category(sandbox, kind, fields, keyword, expected):
    c, b = sandbox
    _change_stop(b, **fields)
    b["pois"] = _mixed_pois()
    r = query(c, keyword=keyword)
    assert r.status_code == 200, r.text
    result = r.json()
    assert result["category_kind"] == result["stop"]["category_kind"] == kind
    assert [p["id"] for p in result["places"]] == expected
    params = b["queries"][0][1]
    assert params["keywords"] == keyword
    assert params["types"] == ("050000" if kind == "dining" else "110000")
    assert len(b["queries"]) == 1 and not b["patches"]


def test_sightseeing_preview_and_apply_only_replace_this_stop(sandbox):
    c, b = sandbox
    _change_stop(b, name="原公园", category="公园广场", typecode="110101")
    before = deepcopy(b["state"]["itinerary"])
    b["pois"] = _mixed_pois()
    q = query(c).json()
    preview = post(c, "replace-preview", query_token=q["query_token"], place_id="park-new")
    assert preview.status_code == 200, preview.text
    p = preview.json()
    assert p["category_kind"] == "sightseeing"
    assert b["state"]["itinerary"] == before
    assert len(b["routes"]) == 2
    r = post(c, "replace-apply", proposal_token=p["proposal_token"])
    assert r.status_code == 200, r.text
    result = r.json()["itinerary"]
    assert result["stops"][0] == before["stops"][0]
    assert result["stops"][1]["id"] == "park-new" and result["stops"][1]["typecode"] == "110101"
    assert result["stops"][2]["id"] == before["stops"][2]["id"] and result["stops"][2]["name"] == before["stops"][2]["name"]
    assert [s["stay_min"] for s in result["stops"]] == [s["stay_min"] for s in before["stops"]]
    assert all(alt.minute(a["start"]) >= alt.minute(o["start"]) for a, o in zip(result["stops"], before["stops"]))
    assert b["state"]["itinerary"] == storage.get_itinerary_for_user("itinerary-test", OWNER[0]) == result


def test_empty_same_category_has_no_dining_fallback(sandbox):
    c, b = sandbox
    _change_stop(b, category="公园广场", typecode="110101")
    b["pois"] = _mixed_pois()[:1]
    result = query(c)
    assert result.status_code == 200 and result.json()["places"] == []
    assert result.json()["category_kind"] == "sightseeing"
    assert len(b["queries"]) == 1 and not b["routes"] and not b["patches"]


@pytest.mark.parametrize("fields", [
    {"category": "中餐厅", "typecode": "050１00"},
    {"category": "公园餐厅", "typecode": "wrong", "name": "博物馆", "icon": "🍜"},
    {"category": "", "typecode": 50100, "name": "餐厅", "icon": "🍜"},
    {"kind": "event", "category": "博物馆", "typecode": "140100"},
])
def test_unknown_or_event_category_is_rejected_before_amap(sandbox, fields):
    c, b = sandbox
    _change_stop(b, **fields)
    result = query(c)
    assert result.status_code == 400
    assert not b["queries"] and not b["routes"] and not b["patches"]


def test_preview_rechecks_candidate_category_bound_to_query(sandbox):
    c, b = sandbox
    q = query(c).json()
    alt._queries[q["query_token"]]["places"]["p-new"]["typecode"] = "140100"
    r = post(c, "replace-preview", query_token=q["query_token"], place_id="p-new")
    assert r.status_code == 409 and not b["routes"] and not b["patches"]


def _poi(identity, code, name, **extra):
    return {"id": identity, "typecode": code, "name": name, "type": "真实类别", "location": "121.474,31.230", **extra}


def test_bookstore_is_generic_same_leaf_even_with_food_keyword(sandbox):
    c, b = sandbox
    _change_stop(b, name="原书店", typecode="061205", category="专卖店", type_full="购物服务;专卖店;书店")
    b["pois"] = [_poi("book-new", "061205", "新书店"), _poi("paper-new", "061204", "文具店"),
                 _poi("cafe-new", "050500", "书店咖啡"), _poi("unknown", "", "书店")]
    r = query(c, keyword="火锅", category_kind="dining")
    assert r.status_code == 200, r.text
    result = r.json()
    assert result["category_kind"] == "amap_061205"
    assert result["category"]["label"] == "书店" and result["category"]["price_filter"] is False
    assert [p["id"] for p in result["places"]] == ["book-new"]
    assert b["queries"][0][1]["types"] == "061205" and b["queries"][0][1]["keywords"] == "火锅"


def _activity_pois():
    return [
        _poi("board-coffee", "050500", "周末咖啡", type="餐饮服务;咖啡厅", business={"tag": "桌游,聚会"}),
        _poi("board-game", "080305", "桌面游戏馆", type="体育休闲服务;娱乐场所;游戏厅"),
        _poi("mahjong", "080306", "普通麻将", type="体育休闲服务;娱乐场所;棋牌室"),
        _poi("bar", "080304", "普通酒吧"), _poi("cafe", "050500", "咖啡厅"),
        _poi("retail", "061205", "桌游销售书店"), _poi("escape", "080500", "密室逃脱馆"),
    ]


def test_board_games_allow_explicit_cafe_not_plain_mahjong_bar_or_keyword_drift(sandbox):
    c, b = sandbox
    _change_stop(b, name="原桌游馆", typecode="080306", category="娱乐场所")
    b["pois"] = _activity_pois()
    r = query(c, keyword="酒吧")
    assert r.status_code == 200, r.text
    result = r.json()
    assert result["category_kind"] == "activity_board_games" and result["category"]["label"] == "桌游"
    assert result["category"]["price_filter"] is False
    assert [p["id"] for p in result["places"]] == ["board-coffee", "board-game"]
    assert all(p["rating"] is None for p in result["places"])
    assert b["queries"][0][1]["types"] == "050000|080000"
    assert b["queries"][0][1]["keywords"] == "桌游 酒吧"
    assert not b["patches"]


@pytest.mark.parametrize("evidence", ["tags", "type_full"])
def test_activity_apply_preserves_evidence_for_second_replacement(sandbox, evidence):
    c, b = sandbox
    _change_stop(b, name="原桌游馆", typecode="080306", category="娱乐场所")
    b["pois"] = _activity_pois()
    if evidence == "type_full":
        b["pois"][0]["business"] = {}
        b["pois"][0]["type"] = "餐饮服务;咖啡厅;桌游"
    before = deepcopy(b["state"]["itinerary"])
    q = query(c).json()
    p = post(c, "replace-preview", query_token=q["query_token"], place_id="board-coffee")
    assert p.status_code == 200, p.text
    assert p.json()["category"] == q["category"]
    applied = post(c, "replace-apply", proposal_token=p.json()["proposal_token"])
    assert applied.status_code == 200, applied.text
    result = applied.json()["itinerary"]
    assert result["stops"][0] == before["stops"][0]
    assert result["stops"][1]["id"] == "board-coffee" and "桌游" in result["stops"][1][evidence]
    assert result["stops"][2]["id"] == before["stops"][2]["id"]
    assert [s["stay_min"] for s in result["stops"]] == [s["stay_min"] for s in before["stops"]]
    assert all(alt.minute(a["start"]) >= alt.minute(o["start"]) for a, o in zip(result["stops"], before["stops"]))
    assert b["state"]["itinerary"] == storage.get_itinerary_for_user("itinerary-test", OWNER[0]) == result
    assert query(c).json()["category_kind"] == "activity_board_games"
    assert len(b["routes"]) == 2 and len(b["patches"]) == 1


def test_legacy_metadata_uses_same_poi_cache_without_detail(sandbox):
    c, b = sandbox
    _change_stop(b, name="旧名字", typecode=None, category="")
    storage.save_places([{"id": "p-old", "name": "真实桌游咖啡", "typecode": "050500", "location": "121.472,31.230", "type_full": "餐饮服务;咖啡厅"}])
    b["pois"] = _activity_pois()
    result = query(c)
    assert result.status_code == 200, result.text
    assert result.json()["category_kind"] == "activity_board_games"
    assert [path for path, _ in b["queries"]] == ["/v5/place/around"]


def test_legacy_metadata_fetches_one_detail_and_keeps_new_name_evidence_without_itinerary_write(sandbox):
    c, b = sandbox
    _change_stop(b, name="旧名字", typecode=None, category="")
    before = deepcopy(b["state"]["itinerary"])
    b["detail"] = {"pois": [_poi("p-old", "050500", "真实桌游咖啡", location="121.472,31.230", type="餐饮服务;咖啡厅")]}
    b["pois"] = _activity_pois()
    result = query(c)
    assert result.status_code == 200, result.text
    assert result.json()["category_kind"] == "activity_board_games" and result.json()["stop"]["name"] == "旧名字"
    assert [path for path, _ in b["queries"]] == ["/v5/place/detail", "/v5/place/around"]
    assert b["queries"][0][1] == {"id": "p-old", "show_fields": "business,photos"}
    assert b["state"]["itinerary"] == storage.get_itinerary_for_user("itinerary-test", OWNER[0]) == before
    assert not b["patches"]


@pytest.mark.parametrize("detail", [
    {"pois": []},
    {"pois": [_poi("different", "061205", "不属于原站", location="121.472,31.230")]},
    {"pois": [_poi("p-old", "061205", "坐标不一致", location="121.480,31.230")]},
    {"pois": [_poi("p-old", "080000", "泛休闲", location="121.472,31.230")]},
])
def test_unverified_metadata_stops_after_one_detail_without_fallback(sandbox, detail):
    c, b = sandbox
    _change_stop(b, name="未知类别", typecode=None, category="", icon="🍜")
    b["detail"] = detail
    result = query(c)
    assert result.status_code == 422
    assert [path for path, _ in b["queries"]] == ["/v5/place/detail"]
    assert not b["routes"] and not b["patches"]


def test_broad_original_code_can_be_refined_by_one_verified_detail(sandbox):
    c, b = sandbox
    _change_stop(b, name="原电影院", typecode="080000", category="体育休闲服务")
    b["detail"] = {"pois": [_poi("p-old", "080601", "电影院", location="121.472,31.230", type="体育休闲服务;影剧院;电影院")]}
    b["pois"] = [_poi("cinema", "080601", "新电影院"), _poi("game", "080305", "游戏厅")]
    result = query(c)
    assert result.status_code == 200, result.text
    assert result.json()["category"]["label"] == "电影院"
    assert [p["id"] for p in result.json()["places"]] == ["cinema"]
    assert b["queries"][1][1]["types"] == "080601"


def test_future_code_requires_verified_detail_and_uses_its_actual_label(sandbox):
    c, b = sandbox
    _change_stop(b, name="原新体验馆", typecode="089901", category="新体验馆")
    b["detail"] = {"pois": [_poi("p-old", "089901", "原新体验馆", location="121.472,31.230", type="体育休闲服务;新类;新体验馆")]}
    b["pois"] = [_poi("future", "089901", "新体验馆"), _poi("unrelated", "080305", "游戏厅")]
    result = query(c)
    assert result.status_code == 200, result.text
    assert result.json()["category"]["label"] == "新体验馆"
    assert [p["id"] for p in result.json()["places"]] == ["future"]
    assert [path for path, _ in b["queries"]] == ["/v5/place/detail", "/v5/place/around"]


def test_metadata_detail_failure_is_safe_and_does_not_retry(sandbox, monkeypatch):
    c, b = sandbox
    _change_stop(b, typecode=None, category="")
    calls = []
    async def failed(path, params, ttl):
        calls.append(path)
        raise httpx.ReadTimeout("private token and address")
    monkeypatch.setattr(alt.amap, "_get", failed)
    result = query(c)
    assert result.status_code == 502 and "private" not in result.text
    assert calls == ["/v5/place/detail"] and not b["patches"]
