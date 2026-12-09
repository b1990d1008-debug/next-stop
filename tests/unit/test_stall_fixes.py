"""2026-11-18 线上“连续问就卡住”的修复：模型客户端不再静默重试、魔搭网关后限流不再全站共用一个桶。不联网。"""

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app import model_config
from frontend import main


def _request(headers=None, host="21.0.0.1"):
    scope = {"type": "http", "method": "POST", "path": "/api/chat", "query_string": b"",
             "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()],
             "client": (host, 1234)}
    return Request(scope)


# ---------- 模型客户端重试 ----------
@pytest.mark.parametrize("raw,expected", [
    (None, 0), ("", 0), ("0", 0), ("1", 1), ("5", 5),
    ("6", 0), ("-1", 0), ("abc", 0), ("2.5", 0), ("inf", 0),
])
def test_client_retries_default_to_zero_and_reject_bad_values(monkeypatch, raw, expected):
    if raw is None:
        monkeypatch.delenv("MODEL_CLIENT_RETRIES", raising=False)
    else:
        monkeypatch.setenv("MODEL_CLIENT_RETRIES", raw)
    assert model_config._client_retries() == expected


def test_contest_model_is_built_without_silent_retries(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "contest")
    monkeypatch.setenv("CONTEST_MODEL", "m-fine")
    monkeypatch.setenv("CONTEST_API_BASE", "http://example.test/v1")
    monkeypatch.setenv("CONTEST_API_KEY", "k")
    monkeypatch.delenv("MODEL_CLIENT_RETRIES", raising=False)
    model = model_config.build_model()
    assert model.model == "openai/m-fine"
    assert model._additional_args["max_retries"] == 0
    assert model._additional_args["api_base"] == "http://example.test/v1"  # 连接设置没被动


# ---------- 限流按谁算 ----------
@pytest.fixture(autouse=True)
def fresh_limits(monkeypatch):
    main._hits.clear()
    main._ip_users.clear()
    main._day.update(date="", count=0)
    monkeypatch.setitem(main.LIMITS, "per_minute", 3)
    monkeypatch.setitem(main.LIMITS, "per_day", 100)
    monkeypatch.setitem(main.LIMITS, "all_per_day", 1000)
    yield
    main._hits.clear()
    main._ip_users.clear()


def _spend(request, user_id, n):
    for _ in range(n):
        main._check_rate(request, user_id)


def _blocked(request, user_id):
    with pytest.raises(HTTPException) as exc:
        main._check_rate(request, user_id)
    return exc.value


def test_one_person_is_limited_exactly_like_before():
    """只有一个浏览器编号：每分钟额度不变。"""
    request = _request(host="21.0.0.1")
    _spend(request, "alice", 3)
    assert _blocked(request, "alice").status_code == 429


def test_visitors_behind_one_gateway_no_longer_share_one_bucket():
    """魔搭网关后来源相同：旧做法下 alice 用完 3 条后 bob 也会被拦；现在各算各的。"""
    gateway = _request(host="21.0.0.1")
    _spend(gateway, "alice", 3)
    assert _blocked(gateway, "alice").status_code == 429
    _spend(gateway, "bob", 3)  # bob 照常有自己的 3 条
    assert _blocked(gateway, "bob").status_code == 429
    _spend(gateway, "carol", 3)


def test_one_heavy_user_does_not_lock_out_late_comers():
    gateway = _request(host="21.0.0.1")
    _spend(gateway, "heavy", 3)
    assert _blocked(gateway, "heavy").status_code == 429
    _spend(gateway, "late-comer", 3)


def test_inventing_ids_cannot_bypass_the_per_ip_cap_beyond_a_fixed_multiple():
    """一个人每次换新编号：每个新编号各有自己的额度，但整个来源最多放大 SHARED_IP_CAP 倍。"""
    visitor = _request(headers={"cf-connecting-ip": "8.8.8.8"}, host="10.0.0.9")
    allowed = 0
    for i in range(200):
        try:
            main._check_rate(visitor, f"fake-{i}")
            allowed += 1
        except HTTPException:
            break
    assert allowed <= 3 * main.SHARED_IP_CAP  # per_minute(3) × 8 = 24 条封顶，不是无限


def test_same_id_on_two_ips_is_still_one_person_bucket():
    """个人桶按编号：同一个编号换了来源，额度仍是同一份。"""
    a = _request(headers={"cf-connecting-ip": "8.8.8.8"})
    b = _request(headers={"cf-connecting-ip": "9.9.9.9"})
    _spend(a, "dora", 2)
    main._check_rate(b, "dora")
    assert _blocked(b, "dora").status_code == 429


def test_requests_without_user_id_use_only_the_ip_bucket():
    """比一比等没有浏览器编号的调用，行为不变。"""
    request = _request(host="21.0.0.1")
    _spend(request, "", 3)
    assert _blocked(request, "").status_code == 429


def test_total_daily_cap_still_applies_across_all_users(monkeypatch):
    monkeypatch.setitem(main.LIMITS, "all_per_day", 2)
    gateway = _request(host="21.0.0.1")
    main._check_rate(gateway, "a")
    main._check_rate(gateway, "b")
    assert "体验名额" in _blocked(gateway, "c").detail


def test_daily_cap_is_per_person_on_a_shared_gateway(monkeypatch):
    monkeypatch.setitem(main.LIMITS, "per_minute", 1000)
    monkeypatch.setitem(main.LIMITS, "per_day", 5)
    gateway = _request(host="21.0.0.1")
    _spend(gateway, "erin", 5)
    assert "很多次" in _blocked(gateway, "erin").detail
    main._check_rate(gateway, "frank")


def test_known_users_expire_after_the_window_and_table_stays_bounded():
    now = 1000.0
    for i in range(6000):
        main._ip_user_count(f"1.2.{i // 250}.{i % 250}", f"u{i}", now)
    main._ip_user_count("9.9.9.9", "x", now + main.SHARED_IP_WINDOW + 1)
    assert main._ip_user_count("1.2.0.0", "", now + main.SHARED_IP_WINDOW + 1) == 1
    assert len([k for k, v in main._ip_users.items() if v]) <= 6001
