"""私密建议只写入临时库，不需要会话、模型或任何外部接口。"""

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app import storage
from app.textsafe import clean_text
from frontend import main


@pytest.fixture
def client(guide_database, monkeypatch):
    monkeypatch.setattr(main, "_quotas", {})
    monkeypatch.setattr(main, "_quota_date", "")
    with TestClient(main.app) as client:
        yield client


def payload(**overrides):
    return {"submission_id": "s-test-1234567890", "category": "遇到问题", "body": "微信里的二维码打不开，请检查一下。", **overrides}


def test_private_suggestion_is_saved_without_identity_and_not_public(client):
    response = client.post("/api/suggestions", json=payload())
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"ok": True, "message": "建议已收到，仅项目维护者可查看。"}
    row = storage.list_suggestions()[0]
    assert set(row) == {"id", "category", "body", "created"}
    assert row["body"] == payload()["body"]
    assert client.get("/api/suggestions").status_code == 405
    assert client.get("/api/suggestions/s-test-1234567890").status_code == 404


def test_uncertain_result_can_retry_same_submission_without_duplicate(client):
    first = client.post("/api/suggestions", json=payload())
    before = storage.list_suggestions()[0]
    second = client.post("/api/suggestions", json=payload())
    assert first.status_code == second.status_code == 200
    assert storage.list_suggestions() == [before]
    assert sum(main._quotas.values()) == 1
    response = client.post("/api/suggestions", json=payload(body="这次希望增加新的功能"))
    assert response.status_code == 409
    assert storage.list_suggestions() == [before]
    assert before["body"] not in response.text


def test_submission_idempotency_is_atomic(guide_database):
    with ThreadPoolExecutor(max_workers=5) as executor:
        list(executor.map(lambda _: storage.save_suggestion("atomic-1234567890", "功能建议", "请增加交通步骤"), range(10)))
    assert len(storage.list_suggestions()) == 1
    with pytest.raises(ValueError):
        storage.save_suggestion("atomic-1234567890", "其它", "改变原内容")


@pytest.mark.parametrize("change", [
    {"body": ""}, {"body": "字"}, {"body": "字" * 2001}, {"body": None},
    {"submission_id": "short"}, {"submission_id": "../not-safe-12345"},
    {"category": "公开"}, {"user_id": "should-not-store"}, {"session_id": "should-not-store"},
])
def test_bad_submission_rejected_without_storage(client, change):
    assert client.post("/api/suggestions", json=payload(**change)).status_code == 422
    assert not storage.list_suggestions()


def test_text_cleaning_and_private_contact_exception_does_not_relax_public_text(client):
    response = client.post("/api/suggestions", json=payload(body="  <交通>\x00提示\n请完善  "))
    assert response.status_code == 200
    assert storage.list_suggestions()[0]["body"] == "交通提示请完善"
    assert client.post("/api/suggestions", json=payload(submission_id="blank-test-12345678", body=" \n\x00  ")).status_code == 400
    with pytest.raises(ValueError, match="联系方式或链接"):
        clean_text("微信里的二维码打不开", min_len=2, max_len=200)
    assert clean_text("微信里的二维码打不开", min_len=2, max_len=200, private=True) == "微信里的二维码打不开"


def test_daily_limit_does_not_block_rechecking_saved_submission(client):
    for i in range(50):
        assert client.post("/api/suggestions", json=payload(submission_id=f"quota-test-{i:08d}")).status_code == 200
    response = client.post("/api/suggestions", json=payload(submission_id="quota-test-overlimit"))
    assert response.status_code == 429
    assert client.post("/api/suggestions", json=payload(submission_id="quota-test-00000000")).status_code == 200
    assert len(storage.list_suggestions(200)) == 50


def test_database_error_is_not_reported_as_received(client, monkeypatch):
    def fail(*_):
        raise RuntimeError("simulated-storage-failure")
    monkeypatch.setattr(storage, "save_suggestion", fail)
    with TestClient(main.app, raise_server_exceptions=False) as error_client:
        response = error_client.post("/api/suggestions", json=payload())
    assert response.status_code == 500
    assert "建议已收到" not in response.text
    assert not storage.list_suggestions()
