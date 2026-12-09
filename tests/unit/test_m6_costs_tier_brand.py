"""M6：花费明细、档位、产品名。全部离线，不调用大模型、不联网。"""

from types import SimpleNamespace
from unittest.mock import Mock

from app import branding
from app import guides
from app.tools import itinerary as module


def test_cost_breakdown_splits_by_kind_and_mode():
    stops = [
        {"kind": "place", "icon": "☕", "cost_per_person": 30.0, "travel": {"mode": "步行", "duration_min": 5}},
        {"kind": "place", "icon": "🏞", "cost_per_person": 20, "travel": {"mode": "公共交通", "fee_yuan": 5.0}},
        {"kind": "place", "icon": "🍜", "cost_per_person": 128.4, "travel": {"mode": "打车", "fee_yuan": 36.26}},
        {"kind": "place", "icon": "🍸", "cost_per_person": 80, "travel": {"mode": "公共交通", "fee_yuan": 3}},
        # 活动没有人均；路线算失败、没有路线的站都按 0
        {"kind": "event", "icon": "🎤", "travel": {"error": "算不出来"}},
        {"kind": "place", "icon": "🖼"},
    ]
    assert module.cost_breakdown(stops) == {
        "transport": 8.0, "taxi": 36.3, "food": 238.4, "other": 20.0, "total": 302.7,
    }
    assert module.cost_breakdown([]) == {"transport": 0.0, "taxi": 0.0, "food": 0.0, "other": 0.0, "total": 0.0}


def test_budget_guard_uses_the_number_shown_on_the_page(monkeypatch):
    monkeypatch.setattr(module.storage, "save_itinerary", Mock())
    itinerary = {
        "id": "test-id", "date": "2026-11-14", "title": "测试行程", "start": {"name": "起点", "time": "14:00"},
        "stops": [{"name": "测试站", "start": "14:10", "end": "15:10", "kind": "place", "icon": "☕"}],
        "end_time": "15:10", "spend_per_person": 195,
        # 地点加起来没超，但加上地铁票就超了：页面上显示的是 205，提醒也要按 205 来
        "costs": {"transport": 10.0, "taxi": 0.0, "food": 195.0, "other": 0.0, "total": 205.0},
    }
    ctx = SimpleNamespace(state={"ui": "web", "trip_request": {"budget": "人均 200 元以内"}},
                          session=SimpleNamespace(id="s", user_id="u"))
    warnings = module.commit_itinerary(ctx, itinerary)["warnings"]
    assert len(warnings) == 1 and warnings[0].startswith("全程人均约 205 元，比预算 200 元高了 5 元")


def test_tier_only_accepts_the_three_words(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "offline-dummy")
    from app import agent

    def card_after(**kwargs):
        ctx = SimpleNamespace(state={})
        agent.update_trip_request(ctx, destination="上海", **kwargs)
        return ctx.state["trip_request"]

    assert card_after(tier="省钱")["tier"] == "省钱"
    assert card_after(tier=" 尽兴 ")["tier"] == "尽兴"
    assert "tier" not in card_after(tier="豪华")  # 不认识的档位不写进需求卡
    assert "tier" not in card_after()
    # 已有档位时，传不认识的值不会把它冲掉
    ctx = SimpleNamespace(state={"trip_request": {"destination": "上海", "tier": "省钱"}})
    agent.update_trip_request(ctx, tier="随便")
    assert ctx.state["trip_request"]["tier"] == "省钱"
    assert agent.TRIP_FIELDS["tier"] == "档位"
    assert list(agent.TRIP_FIELDS).index("tier") == list(agent.TRIP_FIELDS).index("budget") + 1


def test_product_name_comes_from_env_with_defaults(monkeypatch):
    monkeypatch.delenv("APP_NAME", raising=False)
    monkeypatch.delenv("APP_TAGLINE", raising=False)
    assert branding.app_name() == "下一站"
    assert branding.app_tagline() == "说一句话，几秒看懂行程"
    monkeypatch.setenv("APP_NAME", "  漫游 ")
    monkeypatch.setenv("APP_TAGLINE", "")
    assert branding.app_name() == "漫游"
    assert branding.app_tagline() == "说一句话，几秒看懂行程"  # 留空就用默认的


def test_instruction_and_editor_author_follow_the_product_name(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "offline-dummy")
    from app import agent

    monkeypatch.setenv("APP_NAME", "下一站")
    text = agent.build_instruction(SimpleNamespace(state={}))
    assert text.startswith("你是「下一站」")
    assert "{app_name}" not in text and "旅行管家" not in text
    assert "17. 档位" in text and "21. 人群和预算" in text

    guide = {
        "id": "ge-x", "kind": "editor", "title": "t", "author_name": "旅行管家编辑部", "tagline": "", "tags": [],
        "cover": "", "stop_count": 1, "duration_min": 60, "spend_per_person": 0, "uses": 0, "created": 0,
        "itinerary": {"stops": [{"name": "某站", "icon": "☕"}]}, "start_time": "14:00",
    }
    assert guides.guide_card(guide)["author_name"] == "下一站编辑部"
    assert guides.guide_public(guide)["author_name"] == "下一站编辑部"
    # 用户自己发布的攻略，称呼不动
    assert guides.guide_card({**guide, "kind": "user", "author_name": "小旅"})["author_name"] == "小旅"
