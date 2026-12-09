"""管理操作只作用于临时库，全量查询不改变网页的可见性限制。"""

from app import storage
from app.guides import make_guide
from scripts import admin


def test_list_all_includes_link_and_hidden(guide_database, sample_itinerary, capsys):
    for created, (gid, visibility, hidden) in enumerate([
        ("gpublic", "public", False), ("glink", "link", False),
        ("ghidden", "public", True), ("glinkhidden", "link", True),
    ], start=1):
        guide = make_guide(sample_itinerary, title="测试攻略", author_name="小旅", tagline="",
            tags=["咖啡"], visibility=visibility, show_start=False, owner_user_id="private-owner", guide_id=gid)
        guide.update(created=created, hidden=int(hidden))
        storage.save_guide(guide)
    records = storage.list_all_guides()
    assert [g["created"] for g in records] == sorted((g["created"] for g in records), reverse=True)
    users = [g for g in records if g["kind"] == "user"]
    assert [g["id"] for g in users] == ["glinkhidden", "ghidden", "glink", "gpublic"]
    assert users[0]["tags"] == ["咖啡"]
    assert isinstance(users[0]["recipe"], dict) and isinstance(users[0]["itinerary"], dict)
    assert len([g for g in records if g["kind"] == "editor"]) == 8
    assert [g["id"] for g in storage.list_guides(kinds=["user"])] == ["gpublic"]
    assert [g["id"] for g in storage.list_guides(ids=["glink", "ghidden", "glinkhidden"])] == ["glink"]
    assert admin.main(["guides", "list"]) == 0
    output = capsys.readouterr().out.splitlines()
    assert output[0].split("\t") == ["id", "kind", "visibility", "hidden", "uses", "title", "author_name"]
    assert "glinkhidden\tuser\tlink\t1\t0\t测试攻略\t小旅" in output
    assert "private-owner" not in "\n".join(output)
    assert len(output) == len(records) + 1


def test_hide_show_creator(guide_database, sample_itinerary):
    storage.save_guide(make_guide(sample_itinerary, title="测试攻略", author_name="小旅", tagline="",
        tags=[], visibility="link", show_start=False, owner_user_id="owner", guide_id="gtest"))
    assert admin.main(["guides", "hide", "gtest"]) == 0
    assert storage.get_guide("gtest")["hidden"] == 1
    assert admin.main(["guides", "show", "gtest"]) == 0
    assert storage.get_guide("gtest")["hidden"] == 0
    for enabled, kind in [("on", "creator"), ("off", "user")]:
        assert admin.main(["guides", "creator", "gtest", enabled]) == 0
        assert storage.get_guide("gtest")["kind"] == kind
    assert admin.main(["guides", "hide", "not-found"]) == 1
