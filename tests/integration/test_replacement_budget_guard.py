"""预算改变后旧候选/编辑/确认令牌失效；模拟会话与路线，不访问真实服务。"""

from copy import deepcopy

import pytest
from fastapi import HTTPException

from app import storage
from frontend import alternatives as alt, session_guard as guard
from tests.integration.test_alternatives_api import sandbox, OWNER, post, proposal, query
from tests.integration.test_stop_edit_api import editing, begin
from tests.unit.test_alternatives import itinerary


def _budget_error(response):
    assert response.status_code == 409, response.text
    assert "预算" in response.json()["detail"] and "重新" in response.json()["detail"]


def _unchanged(box):
    assert not box["patches"]
    assert box["state"]["itinerary"] == itinerary()
    assert storage.get_itinerary_for_user("itinerary-test", OWNER[0]) == itinerary()
    assert storage.get_replacement_pending(*OWNER) is None
    guard.assert_session_available(*OWNER)


def test_budget_change_during_candidate_query_does_not_issue_old_token(sandbox, monkeypatch):
    client, box = sandbox
    original = alt.amap._get

    async def change_after_query(*args, **kwargs):
        result = await original(*args, **kwargs)
        box["state"]["trip_request"]["budget"] = "全程人均150元以内"
        return result

    monkeypatch.setattr(alt.amap, "_get", change_after_query)
    _budget_error(query(client))
    assert not alt._queries and not alt._proposals
    _unchanged(box)


@pytest.mark.parametrize("new_budget", ["全程人均150元以内", "人均 100 元以内", "不限", None])
def test_candidates_cannot_preview_after_budget_field_changes(sandbox, new_budget):
    client, box = sandbox
    token = query(client).json()["query_token"]
    box["state"]["trip_request"]["budget"] = new_budget
    _budget_error(post(client, "replace-preview", query_token=token, place_id="p-new"))
    assert not box["routes"] and not alt._proposals
    _unchanged(box)


def test_budget_change_during_route_preview_is_detected_before_proposal(sandbox, monkeypatch):
    client, box = sandbox
    token = query(client).json()["query_token"]
    original = alt.amap.route_between

    async def change_during_route(*args, **kwargs):
        result = await original(*args, **kwargs)
        box["state"]["trip_request"]["budget"] = "全程人均150元以内"
        return result

    monkeypatch.setattr(alt.amap, "route_between", change_during_route)
    _budget_error(post(client, "replace-preview", query_token=token, place_id="p-new"))
    assert box["routes"] and not alt._proposals
    _unchanged(box)


def test_candidate_proposal_requires_reopening_when_budget_changes_before_confirmation(sandbox):
    client, box = sandbox
    old_proposal = proposal(client)
    box["state"]["trip_request"]["budget"] = "全程人均150元以内"
    _budget_error(post(client, "replace-apply", proposal_token=old_proposal["proposal_token"]))
    _unchanged(box)
    # 重开后重新用当前预算预览，用户明确确认才会保存。
    refreshed = proposal(client)
    assert refreshed["itinerary"]["over_budget"]["limit"] == 150
    result = post(client, "replace-apply", proposal_token=refreshed["proposal_token"])
    assert result.status_code == 200
    assert result.json()["itinerary"]["over_budget"]["limit"] == 150
    assert len(box["patches"]) == 1
    assert box["state"]["trip_request"]["budget"] == "全程人均150元以内"


@pytest.mark.asyncio
async def test_old_edit_context_rejects_budget_change_before_model_proposal(editing):
    client, box = editing
    token = begin(client).json()["edit_token"]
    box["state"]["trip_request"]["budget"] = "全程人均150元以内"
    with pytest.raises(HTTPException, match="预算") as error:
        await alt.edit_scope(OWNER, token)
    assert error.value.status_code == 409
    with pytest.raises(HTTPException, match="预算"):
        await alt.edit_proposal(OWNER, token, {"stay_min": 90})
    assert not box["routes"] and not alt._proposals
    _unchanged(box)


@pytest.mark.asyncio
async def test_edit_rechecks_budget_after_calculation_before_returning_preview(editing, monkeypatch):
    client, box = editing
    token = begin(client).json()["edit_token"]
    original = alt.replacement

    async def change_after_replacement(*args, **kwargs):
        result = await original(*args, **kwargs)
        box["state"]["trip_request"]["budget"] = "全程人均150元以内"
        return result

    monkeypatch.setattr(alt, "replacement", change_after_replacement)
    with pytest.raises(HTTPException, match="预算"):
        await alt.edit_proposal(OWNER, token, {"stay_min": 90})
    assert not alt._proposals
    _unchanged(box)


@pytest.mark.asyncio
@pytest.mark.parametrize("choice,text", [
    ({"note": "到门口先确认开放情况"}, "本站备注改为：到门口先确认开放情况"),
    ({"stay_min": 90}, "这一站多留半小时"),
    ({"ref": "p-new"}, "换这家店"),
])
async def test_every_edit_proposal_rechecks_budget_before_confirmation(editing, choice, text):
    client, box = editing
    token = begin(client).json()["edit_token"]
    preview = await alt.edit_proposal(OWNER, token, choice, user_text=text)
    box["state"]["trip_request"]["budget"] = "全程人均150元以内"
    _budget_error(post(client, "replace-apply", proposal_token=preview["proposal_token"]))
    _unchanged(box)


def test_other_requirement_updates_do_not_expire_the_budget_preview(sandbox):
    client, box = sandbox
    preview = proposal(client)
    box["state"]["trip_request"]["food"] = "不吃辣"
    box["state"]["trip_request"]["notes"] = "当天不要走太累"
    result = post(client, "replace-apply", proposal_token=preview["proposal_token"])
    assert result.status_code == 200
    assert box["state"]["trip_request"] == {
        "budget": "人均100元以内", "food": "不吃辣", "notes": "当天不要走太累",
    }
    assert len(box["patches"]) == 1


def test_adding_budget_to_a_previously_unlimited_card_expires_preview(sandbox):
    client, box = sandbox
    box["state"]["trip_request"].pop("budget")
    preview = proposal(client)
    box["state"]["trip_request"]["budget"] = "全程人均150元以内"
    _budget_error(post(client, "replace-apply", proposal_token=preview["proposal_token"]))
    _unchanged(box)


def test_unissued_pending_confirmation_is_cancelled_safely_if_budget_changed(sandbox):
    client, box = sandbox
    preview = proposal(client)
    token = preview["proposal_token"]
    item = alt._proposals[token]
    item["pending"] = True  # 模拟写入确认记录后、发送 PATCH 前进程退出。
    storage.save_replacement_pending(*OWNER, {"token": token, "proposal": deepcopy(item)})
    box["state"]["trip_request"]["budget"] = "全程人均150元以内"
    _budget_error(post(client, "replace-reconcile"))
    _unchanged(box)


def test_already_sent_legacy_pending_record_can_still_be_reconciled(sandbox):
    client, box = sandbox
    preview = proposal(client)
    box["mode"] = "unknown"
    assert post(client, "replace-apply", proposal_token=preview["proposal_token"]).status_code == 502
    pending = storage.get_replacement_pending(*OWNER)
    pending["proposal"].pop("budget_revision")
    storage.save_replacement_pending(*OWNER, pending)
    alt._proposals.clear()
    alt._pending.clear()
    guard._blocked.clear()
    box["fail_read"] = False
    result = post(client, "replace-reconcile")
    assert result.status_code == 200, result.text
    assert len(box["patches"]) == 1
    assert storage.get_replacement_pending(*OWNER) is None
    assert box["state"]["itinerary"] == storage.get_itinerary_for_user("itinerary-test", OWNER[0])
