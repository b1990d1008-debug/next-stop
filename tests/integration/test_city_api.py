"""全国可用的接口：攻略按城市筛、非上海城市用通用主题。用临时库，不联网、不调用大模型。"""

import json
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import storage
from app.guides import make_guide
from frontend import main

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def client(guide_database, sample_itinerary):
    chengdu = deepcopy(sample_itinerary)
    chengdu.update(city="成都", title="春熙路喝茶吃火锅")
    for gid, source in (("gshanghai", sample_itinerary), ("gchengdu", chengdu)):
        storage.save_guide(make_guide(source, title=source["title"], author_name="小旅", tagline="", tags=["美食"],
                                      visibility="public", show_start=False, owner_user_id="owner", guide_id=gid))
    with TestClient(main.app) as client:
        yield client


def ids(client, **params):
    response = client.get("/api/guides", params=params)
    assert response.status_code == 200
    return [g["id"] for g in response.json()["guides"]]


def test_guides_are_filtered_by_city(client):
    assert ids(client, kinds="user", city="成都") == ["gchengdu"]
    assert ids(client, kinds="user", city="上海") == ["gshanghai"]
    assert ids(client, kinds="user", city="成都市") == ["gchengdu"]  # 带不带「市」都行
    assert sorted(ids(client, kinds="user")) == ["gchengdu", "gshanghai"]  # 不说城市就不筛
    assert ids(client, kinds="user", city="拉萨") == []
    # 别的城市没有编辑精选：网页会把那一节整个藏起来
    assert ids(client, kinds="editor", city="成都") == [] and len(ids(client, kinds="editor", city="上海")) == 8
    # 自己收藏和发布的按编号取，不受城市影响
    assert sorted(ids(client, ids="gchengdu,gshanghai")) == ["gchengdu", "gshanghai"]


def test_other_cities_get_generic_themes_with_the_city_filled_in(client):
    themes = client.get("/api/inspire/themes", params={"city": "成都"}).json()["themes"]
    generic = json.loads((ROOT / "seed/themes_generic.json").read_text(encoding="utf-8"))
    assert [t["id"] for t in themes] == [t["id"] for t in generic] and len(themes) == 6
    assert all("成都" in t["prompt"] and "{city}" not in t["prompt"] and "上海" not in t["prompt"] for t in themes)
    assert themes[0]["prompt"] == generic[0]["prompt"].replace("{city}", "成都")
    assert all({"id", "emoji", "title", "prompt"} <= t.keys() for t in themes)
    normalized = client.get("/api/inspire/themes", params={"city": " 成都市 "}).json()["themes"]
    assert normalized == themes


def test_shanghai_keeps_its_own_themes(client):
    default = client.get("/api/inspire/themes").json()["themes"]
    assert client.get("/api/inspire/themes", params={"city": "上海"}).json()["themes"] == default
    assert client.get("/api/inspire/themes", params={"city": "上海市"}).json()["themes"] == default
    assert not any(t["id"].startswith("g-") for t in default) and len(default) >= 15


@pytest.mark.parametrize("city", ["www.example.cn", "加我微信", "名" * 11])
def test_city_is_user_text_and_gets_checked(client, city):
    """城市会被填进发给智能体的话里：不许带链接、联系方式，也不能太长。"""
    for path in ("/api/inspire/themes", "/api/guides"):
        response = client.get(path, params={"city": city})
        assert response.status_code == 422 and "城市" in response.json()["detail"]


def test_angle_brackets_in_city_never_reach_the_prompt(client):
    themes = client.get("/api/inspire/themes", params={"city": "<b>成都</b>"}).json()["themes"]
    assert all("<" not in t["prompt"] and ">" not in t["prompt"] for t in themes)
