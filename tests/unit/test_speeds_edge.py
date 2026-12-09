"""验证会话状态中未知的 speed 字符串会兜底选择精排模型。"""

from types import SimpleNamespace

from app.model_config import pick_model_callback


def test_unknown_speed_falls_back_to_fine(monkeypatch):
    # 设默认档位为 fast，以确认命中 models.get 的 fine 兜底而非 default_speed()
    monkeypatch.setenv("MODEL_PROVIDER", "contest")
    monkeypatch.setenv("CONTEST_MODEL", "gemini-4-argon")
    monkeypatch.setenv("CONTEST_MODEL_FAST", "gemini-3.8-flash")
    monkeypatch.setenv("SPEED_DEFAULT", "fast")

    ctx = SimpleNamespace(state={"speed": "unknown"})
    req = SimpleNamespace(model="原值")

    assert pick_model_callback(ctx, req) is None
    assert req.model == "openai/gemini-4-argon"
