"""快排 / 精排配置及每条消息的模型选择，不调用大模型。"""

from types import SimpleNamespace

import pytest

from app.model_config import pick_model_callback
from app.speeds import default_speed, normalize_speed, speed_models


@pytest.fixture(autouse=True)
def dual_models(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "contest")
    monkeypatch.setenv("CONTEST_MODEL", "gemini-4-argon")
    monkeypatch.setenv("CONTEST_MODEL_FAST", "gemini-3.8-flash")
    monkeypatch.delenv("SPEED_DEFAULT", raising=False)


def test_dual_models_enabled():
    assert speed_models() == {"fast": "gemini-3.8-flash", "fine": "gemini-4-argon"}


@pytest.mark.parametrize("case", ["deepseek", "missing_fast"])
def test_dual_models_disabled(monkeypatch, case):
    if case == "deepseek":
        monkeypatch.setenv("MODEL_PROVIDER", "deepseek")
    elif case == "missing_fast":
        monkeypatch.delenv("CONTEST_MODEL_FAST")
    assert speed_models() == {}


def test_same_model_keeps_both_modes(monkeypatch):
    monkeypatch.setenv("CONTEST_MODEL_FAST", "gemini-4-argon")
    assert speed_models() == {"fast": "gemini-4-argon", "fine": "gemini-4-argon"}


@pytest.mark.parametrize("value,expected", [(None, "fine"), ("fast", "fast"), ("abc", "fine")])
def test_default_speed(monkeypatch, value, expected):
    if value is not None:
        monkeypatch.setenv("SPEED_DEFAULT", value)
    assert default_speed() == expected


@pytest.mark.parametrize("configured", ["fine", "fast"])
def test_normalize_speed_uses_configured_default(monkeypatch, configured):
    monkeypatch.setenv("SPEED_DEFAULT", configured)
    assert normalize_speed("fast") == "fast"
    assert normalize_speed("fine") == "fine"
    assert normalize_speed("x") == configured


@pytest.mark.parametrize("state,expected", [
    ({"speed": "fast"}, "openai/gemini-3.8-flash"),
    ({}, "openai/gemini-4-argon"),
])
def test_pick_model_per_message(state, expected):
    context = SimpleNamespace(state=state)
    request = SimpleNamespace(model="原值")
    assert pick_model_callback(context, request) is None
    assert request.model == expected


def test_callback_keeps_model_without_dual_mode(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "deepseek")
    monkeypatch.delenv("DEEPSEEK_MODEL_FAST", raising=False)
    request = SimpleNamespace(model="原值")
    assert pick_model_callback(SimpleNamespace(state={"speed": "fast"}), request) is None
    assert request.model == "原值"


def test_deepseek_dual_models_enabled_and_picked(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-v4-pro")
    monkeypatch.setenv("DEEPSEEK_MODEL_FAST", "deepseek-flash")
    assert speed_models() == {"fast": "deepseek-flash", "fine": "deepseek-v4-pro"}

    req_fast = SimpleNamespace(model="原值")
    assert pick_model_callback(SimpleNamespace(state={"speed": "fast"}), req_fast) is None
    assert req_fast.model == "deepseek/deepseek-flash"

    req_fine = SimpleNamespace(model="原值")
    assert pick_model_callback(SimpleNamespace(state={}), req_fine) is None
    assert req_fine.model == "deepseek/deepseek-v4-pro"

    req_override = SimpleNamespace(model="原值")
    assert pick_model_callback(
        SimpleNamespace(state={"speed": "fast", "temp:model_override": "deepseek-v4-pro"}), req_override,
    ) is None
    assert req_override.model == "deepseek/deepseek-v4-pro"
