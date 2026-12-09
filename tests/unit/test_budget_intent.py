"""明确全程预算的窄识别；歧义不落库，不借用模型解释。"""

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from google.adk.agents.callback_context import CallbackContext
from google.adk.agents.invocation_context import InvocationContext
from google.adk.sessions import InMemorySessionService, Session
from google.genai import types

from app.agent import handle_scoped_preferences, update_trip_request
from app.budget_intent import explicit_trip_budget
from app.tools import itinerary


REVISION = (
    "把这份行程改成人均150元以内，桌游或密室、KTV和晚饭都保留。"
    "超预算优先换最贵的一站；查不到费用请写清楚，实在压不下来就说明超了多少。"
)
DATED_REQUEST = (
    "2026-11-17 13:00 从上海人民广场出发，同学聚会，一共6个人。"
    "想玩桌游或密室、唱KTV、吃一顿晚饭。21:00前结束，地铁和步行，全程人均200元以内，直接排。"
)
OLD = {
    "destination": "上海", "start_date": "2026-11-18", "end_date": "2026-11-18",
    "budget": "人均200元以内", "interests": ["桌游", "KTV"], "food": "不吃辣",
    "notes": "晚饭保留", "travelers": "两个朋友", "tier": "省钱",
}


def _context(text, card=None, extra=None, role="user", parts=None):
    state = {"trip_request": deepcopy(OLD if card is None else card), "ui": "web", **(extra or {})}
    session = Session(app_name="budget_test", user_id="budget-user", id="budget-session", state=state)
    invocation = InvocationContext(
        invocation_id="budget-invocation", session=session, session_service=InMemorySessionService(),
        user_content=types.Content(role=role, parts=parts or [types.Part(text=text)]),
    )
    return CallbackContext(invocation)


@pytest.mark.parametrize(("text", "expected"), [
    (REVISION, "全程人均150元以内"),
    ("全程人均200元以内", "全程人均200元以内"),
    ("请把这份行程改成人均 150 元以内！", "全程人均150元以内"),
    ("这份行程：人均200元以内。", "全程人均200元以内"),
    ("将这份行程预算调整为人均150元以内", "全程人均150元以内"),
    ("\t全程：人均　200 元以内\n", "全程人均200元以内"),
    ("明天15:00，2个人在上海玩；全程人均200元以内。想去桌游、KTV和晚饭。", "全程人均200元以内"),
    ("2026-11-18，全程人均200元以内", "全程人均200元以内"),
    ("全程人均10元以内", "全程人均10元以内"),
    ("全程人均99999元以内", "全程人均99999元以内"),
])
def test_only_explicit_single_whole_trip_limit_is_recognized(text, expected):
    assert explicit_trip_budget(text) == expected


@pytest.mark.parametrize(("text", "expected"), [
    (DATED_REQUEST, "全程人均200元以内"),
    (DATED_REQUEST.replace("2026-11-17 13:00", "2026-11-17\n13:00"), "全程人均200元以内"),
    (DATED_REQUEST.replace("2026-11-17 13:00", "2026-11-17\t13:00"), "全程人均200元以内"),
    (DATED_REQUEST.replace("人均200元", "人均1 50元"), None),
    (DATED_REQUEST.replace("人均200元", "人均1\n50元"), None),
    ("把这份行程改成人均1\t50元以内", None),
    ("全程 人 均 1　50 元以内", None),
], ids=["exact-live-message", "date-time-newline", "date-time-tab", "split-money-space",
        "split-money-newline", "split-money-tab", "split-money-fullwidth"])
def test_date_time_spacing_is_not_confused_with_split_money(text, expected):
    assert explicit_trip_budget(text) == expected


@pytest.mark.parametrize("text", [
    "人均150元以内", "预算150元以内", "把行程改成人均150元以内",
    "这家餐厅人均150元以内", "把这份行程的晚饭改成人均150元以内",
    "这份行程，晚饭人均150元以内", "全程两人总共150元以内",
    "不要把这份行程改成人均150元以内", "不是全程人均150元以内",
    "全程人均150元以内，不按这个预算排", "全程人均150元以内，取消预算限制",
    "如果天气好，全程人均150元以内", "全程人均150元以内，如果下雨就不去了",
    "天气好的话，全程人均150元以内", "只要有折扣，全程人均150元以内",
    "全程人均150元以内？", "全程人均150元以内，可以吗",
    "他说：全程人均150元以内", "参考这段攻略。全程人均150元以内",
    "正文：\n全程人均150元以内", "“全程人均150元以内”", '"全程人均150元以内"',
    "`全程人均150元以内`", ">全程人均150元以内", "https://example.test\n全程人均150元以内",
    "清单编号 pl-test，全程人均150元以内", "攻略编号 ge-test，全程人均150元以内",
    "全程人均100到150元以内", "全程人均100-150元以内", "全程人均150.5元以内",
    "全程人均150元以内，晚饭80元", "全程人均150元以内，交通费20",
    "全程人均150元以内，晚饭五十元", "全程人均150元以内，晚饭一百",
    "全程人均150元以内，全程人均200元以内", "全程人均150元以内，全程人均150元以内",
    "全程人均150元以内，预算由200改成150", "全程人均150元以内，实际不限预算",
    "全程人均150元以内，后来又改成200", "全程人均150元以内，所有人共用预算",
    "复制的文本：\n全程人均150元以内", "模型回复如下：\n全程人均150元以内",
    "玩两天，全程人均150元以内", "玩10天，全程人均150元以内",
    "第一天全程人均150元以内", "每天，全程人均150元以内",
    "明天和后天，全程人均150元以内", "2026-11-18到2026-11-19，全程人均150元以内",
    "全程人均9元以内", "全程人均100000元以内", "全程人均0150元以内",
    "全程人均一百五十元以内", "全程人均1 50元以内", "全程人均-150元以内", "",
])
def test_ambiguous_or_other_scope_amount_is_left_to_normal_flow(text):
    assert explicit_trip_budget(text) is None


def test_callback_and_tool_keep_explicit_limit_without_changing_other_fields(guide_database):
    ctx = _context(REVISION)
    assert handle_scoped_preferences(ctx) is None
    expected = {**OLD, "budget": "全程人均150元以内"}
    assert ctx.state["trip_request"] == expected
    assert ctx.actions.state_delta["trip_request"] == expected
    result = update_trip_request(ctx, budget="人均200元以内", transport="地铁")
    assert ctx.state["trip_request"] == {**expected, "transport": "地铁"}
    assert result["trip_request"]["预算"] == "全程人均150元以内"
    assert OLD["budget"] == "人均200元以内"


def test_new_turn_does_not_keep_an_implicit_budget_lock(guide_database):
    first = _context(REVISION)
    handle_scoped_preferences(first)
    next_turn = _context("预算不限，想玩得尽兴", card=first.state["trip_request"])
    handle_scoped_preferences(next_turn)
    update_trip_request(next_turn, budget="不限", tier="尽兴")
    assert next_turn.state["trip_request"]["budget"] == "不限"
    assert next_turn.state["trip_request"]["tier"] == "尽兴"


@pytest.mark.parametrize(("text", "card", "extra", "role"), [
    (REVISION, OLD, {"temp:stop_edit": {"base": {"stops": []}, "index": 0}}, "user"),
    ("清单编号 pl-test，全程人均150元以内", OLD, {}, "user"),
    ("攻略编号 ge-test，全程人均150元以内", OLD, {}, "user"),
    (REVISION, {**OLD, "end_date": "2026-11-19"}, {}, "user"),
    (REVISION, OLD, {}, "model"),
    (REVISION, ["无法识别的旧需求卡"], {}, "user"),
])
def test_scoped_structured_or_non_user_content_does_not_auto_update(text, card, extra, role, guide_database):
    ctx = _context(text, card=card, extra=extra, role=role)
    before = deepcopy(ctx.state["trip_request"])
    handle_scoped_preferences(ctx)
    assert ctx.state["trip_request"] == before
    assert "trip_request" not in ctx.actions.state_delta


def test_attachment_content_is_not_treated_as_an_explicit_text_request(guide_database):
    ctx = _context(REVISION, parts=[
        types.Part(text=REVISION),
        types.Part(inline_data=types.Blob(mime_type="image/png", data=b"offline-placeholder")),
    ])
    handle_scoped_preferences(ctx)
    assert ctx.state["trip_request"] == OLD
    assert "trip_request" not in ctx.actions.state_delta


def test_plain_tool_budget_remains_supported_without_explicit_recognition():
    ctx = SimpleNamespace(state={"trip_request": deepcopy(OLD)})
    update_trip_request(ctx, budget="人均300元以内")
    assert ctx.state["trip_request"]["budget"] == "人均300元以内"


def test_subsequent_save_uses_new_limit_and_includes_existing_transport_total(guide_database, monkeypatch):
    ctx = _context(REVISION)
    handle_scoped_preferences(ctx)
    update_trip_request(ctx, budget="人均200元以内")
    save = Mock()
    monkeypatch.setattr(itinerary.storage, "save_itinerary", save)
    planned = {
        "id": "budget-check", "date": "2026-11-18", "title": "预算回归", "start": {"time": "15:00"},
        "stops": [{"name": "原定晚饭", "start": "18:00", "end": "19:00"}],
        "end_time": "19:00", "spend_per_person": 257,
        "costs": {"total": 260, "transport": 3, "taxi": 0, "food": 153, "other": 104},
    }
    result = itinerary.commit_itinerary(ctx, planned)
    assert result["budget_limit"] == 150
    assert result["over_budget"] == {"limit": 150, "spend": 260, "diff": 110}
    assert ctx.state["itinerary"]["over_budget"] == result["over_budget"]
    assert save.call_args.args[0]["over_budget"]["limit"] == 150
