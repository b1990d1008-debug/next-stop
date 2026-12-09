"""第三层兜底：比赛平台两档都失败时改用 DeepSeek 备用模型；没配钥匙时行为与以前完全一致。不联网。"""

import asyncio
from types import SimpleNamespace

import pytest
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.genai import types

from app import finish, model_config


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "contest")
    monkeypatch.setenv("CONTEST_MODEL", "m-fine")
    monkeypatch.setenv("CONTEST_MODEL_FAST", "m-fast")
    monkeypatch.setenv("CONTEST_API_BASE", "http://contest.test/v1")
    monkeypatch.setenv("CONTEST_API_KEY", "ck")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "dk")
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-flash")
    monkeypatch.delenv("DEEPSEEK_BASE_URL", raising=False)
    monkeypatch.delenv("SPEED_DEFAULT", raising=False)


def _request(model="openai/m-fast"):
    return LlmRequest(model=model, contents=[types.Content(role="user", parts=[types.Part(text="hi")])])


def _answer(text, version):
    return LlmResponse(content=types.Content(role="model", parts=[types.Part(text=text)]), model_version=version)


class _Primary:
    """假的比赛平台模型：指定的几个模型一律过载。"""

    def __init__(self, broken):
        self.broken = set(broken)
        self.calls = []

    async def generate_content_async(self, llm_request, stream=False):
        self.calls.append(llm_request.model)
        if llm_request.model in self.broken:
            raise RuntimeError("RateLimitError: The upstream is overloaded")
        yield _answer("平台回答", llm_request.model.removeprefix("openai/"))


class _Backup:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    async def generate_content_async(self, llm_request, stream=False):
        self.calls.append(llm_request.model)
        if self.fail:
            raise RuntimeError("deepseek 也不行")
        yield _answer("备用回答", "deepseek-flash")


def _patch_backup(monkeypatch, backup):
    monkeypatch.setattr(finish, "backup_model", lambda: None if backup is None else (backup, "deepseek-flash"))


def _run(callback, ctx, request, error=None):
    return asyncio.run(callback(ctx, request, error or RuntimeError("第一次失败")))


# ---------- backup_model() 本身 ----------
def test_backup_model_uses_deepseek_with_safe_settings(env):
    model, name = model_config.backup_model()
    assert name == "deepseek-flash" and model.model == "deepseek/deepseek-flash"
    extra = model._additional_args
    assert extra["api_base"] == "https://api.deepseek.com" and extra["max_retries"] == 0
    assert extra["extra_body"] == {"thinking": {"type": "disabled"}}


def test_backup_model_off_without_key_or_when_not_contest(env, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "  ")
    assert model_config.backup_model() is None
    monkeypatch.setenv("DEEPSEEK_API_KEY", "dk")
    monkeypatch.setenv("MODEL_PROVIDER", "deepseek")  # 主模型本来就是 DeepSeek：没有“备用”可言
    assert model_config.backup_model() is None


def test_backup_base_url_can_be_overridden(env, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "http://ds.test")
    model, _ = model_config.backup_model()
    assert model._additional_args["api_base"] == "http://ds.test"


# ---------- 三层兜底 ----------
def test_both_contest_models_fail_then_deepseek_answers(env, monkeypatch):
    primary, backup = _Primary({"openai/m-fast", "openai/m-fine"}), _Backup()
    _patch_backup(monkeypatch, backup)
    ctx = SimpleNamespace(state={})
    response = _run(finish.make_retry_callback(primary), ctx, _request())
    assert response.model_version == "deepseek-flash"  # 页面上显示的“实际模型”就是备用模型
    assert primary.calls == ["openai/m-fast", "openai/m-fine"]  # 先原样再问、再换另一档
    assert backup.calls == ["deepseek/deepseek-flash"]
    assert ctx.state[finish.BACKUP_KEY] == "deepseek-flash"


def test_deepseek_is_not_touched_while_contest_still_works(env, monkeypatch):
    primary, backup = _Primary({"openai/m-fast"}), _Backup()
    _patch_backup(monkeypatch, backup)
    ctx = SimpleNamespace(state={})
    response = _run(finish.make_retry_callback(primary), ctx, _request())
    assert response.model_version == "m-fine" and backup.calls == []
    assert finish.BACKUP_KEY not in ctx.state


def test_later_steps_in_the_same_turn_go_straight_to_deepseek(env, monkeypatch):
    primary, backup = _Primary({"openai/m-fast", "openai/m-fine"}), _Backup()
    _patch_backup(monkeypatch, backup)
    ctx = SimpleNamespace(state={})
    callback = finish.make_retry_callback(primary)
    _run(callback, ctx, _request())
    primary.calls.clear()
    response = _run(callback, ctx, _request())  # 同一轮后面的步骤也出错
    assert response.model_version == "deepseek-flash"
    assert primary.calls == []  # 不再回头撞比赛平台


def test_without_backup_behaviour_is_unchanged(env, monkeypatch):
    primary = _Primary({"openai/m-fast", "openai/m-fine"})
    _patch_backup(monkeypatch, None)
    with pytest.raises(RuntimeError, match="overloaded"):
        _run(finish.make_retry_callback(primary), SimpleNamespace(state={}), _request())
    assert primary.calls == ["openai/m-fast", "openai/m-fine"]


def test_backup_failure_surfaces_the_original_platform_error(env, monkeypatch):
    primary, backup = _Primary({"openai/m-fast", "openai/m-fine"}), _Backup(fail=True)
    _patch_backup(monkeypatch, backup)
    with pytest.raises(RuntimeError) as exc:
        _run(finish.make_retry_callback(primary), SimpleNamespace(state={}), _request())
    assert "overloaded" in str(exc.value) and "deepseek" not in str(exc.value)  # 用户看到的是真正的根因


def test_single_model_setup_can_still_use_the_backup(env, monkeypatch):
    """只配了一档模型（没有“另一档”可换）：原样重试失败后直接上备用。"""
    monkeypatch.setenv("CONTEST_MODEL_FAST", "")
    primary, backup = _Primary({"openai/m-fine"}), _Backup()
    _patch_backup(monkeypatch, backup)
    response = _run(finish.make_retry_callback(primary), SimpleNamespace(state={}), _request("openai/m-fine"))
    assert response.model_version == "deepseek-flash"


def test_retry_budget_still_limits_rescues_per_turn(env, monkeypatch):
    primary, backup = _Primary({"openai/m-fast", "openai/m-fine"}), _Backup()
    _patch_backup(monkeypatch, backup)
    ctx = SimpleNamespace(state={"temp:model_retries": finish.MAX_RETRIES})
    assert _run(finish.make_retry_callback(primary), ctx, _request()) is None  # 额度用完交给错误恢复
    assert backup.calls == []


def test_pick_model_callback_follows_the_backup_for_the_rest_of_the_turn(env):
    ctx = SimpleNamespace(state={"temp:backup_model": "deepseek-flash", "speed": "fine"})
    request = _request("openai/m-fine")
    model_config.pick_model_callback(ctx, request)
    assert request.model == "deepseek/deepseek-flash"
    fresh = SimpleNamespace(state={"speed": "fast"})  # 下一轮：回到用户选的那一档
    request = _request("openai/whatever")
    model_config.pick_model_callback(fresh, request)
    assert request.model == "openai/m-fast"


def test_deepseek_primary_model_uses_configured_client_retries(env, monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-v4-pro")
    monkeypatch.delenv("MODEL_CLIENT_RETRIES", raising=False)
    model = model_config.build_model()
    assert model.model == "deepseek/deepseek-v4-pro"
    assert model._additional_args["max_retries"] == 0
    assert model._additional_args["api_base"] == "https://api.deepseek.com"


def test_watched_contest_model_delegates_deepseek_backup_requests(env, monkeypatch):
    from app.watchdog import watched

    primary = watched(model_config.build_model())
    backup = _Backup()
    monkeypatch.setattr(model_config, "backup_model", lambda: (backup, "deepseek-flash"))

    async def collect():
        out = []
        async for resp in primary.generate_content_async(_request("deepseek/deepseek-flash"), stream=False):
            out.append(resp)
        return out

    responses = asyncio.run(collect())
    assert len(responses) == 1 and responses[0].model_version == "deepseek-flash"
    assert backup.calls == ["deepseek/deepseek-flash"]
