"""中英文切换前后端联动离线单测：语言状态透传、英文指令注入、英文程序收尾与前端资源检查。"""

from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app import finish
from frontend import main

ROOT = Path(__file__).resolve().parents[2]


def test_agent_instruction_adds_english_mode_only_when_lang_is_en(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "offline-dummy")
    from app import agent

    zh_text = agent.build_instruction(SimpleNamespace(state={"ui": "web", "lang": "zh"}))
    assert "Language (English Mode)" not in zh_text

    en_text = agent.build_instruction(SimpleNamespace(state={"ui": "web", "lang": "en"}))
    assert "Language (English Mode)" in en_text
    assert "save_itinerary's title argument" in en_text
    assert "Keep real Chinese place names" in en_text

    app_js = (ROOT / "frontend/static/app.js").read_text(encoding="utf-8")
    assert "booking ahead or online queue recommended" in app_js


def test_finish_closing_and_reservation_in_english():
    it = {
        "title": "Shanghai Bund Walk",
        "start": {"time": "11:30"},
        "end_time": "19:30",
        "stops": [
            {"id": "B01", "name": "人和馆(静安寺店)", "tel": "021-62481234",
             "reservation_tip": "热门餐厅（高德评分 4.8），建议提前预约或线上取号；高德登记电话：021-62481234（以店内为准）。"},
            {"id": "B02", "name": "外滩"},
        ],
    }
    en_closing = finish.closing_line(it, lang="en")
    assert "Your itinerary is ready: Shanghai Bund Walk (2 stops, 11:30–19:30)." in en_closing
    assert "人和馆(静安寺店)" in en_closing
    assert "021-62481234" in en_closing
    assert "reservation script" in en_closing

    zh_closing = finish.closing_line(it, lang="zh")
    assert zh_closing.startswith("行程排好了：")
    assert "预约话术" in zh_closing

    pc = finish.postcard_line("小王 给我留了一站「外滩」（地点编号 B02）", it, lang="en")
    assert 'Included "外滩"' in pc


def test_chat_api_passes_lang_in_state_delta_when_specified(monkeypatch):
    captured = []

    class FakeResp:
        status_code = 200
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def aiter_lines(self):
            yield 'data: {"content": {"parts": [{"text": "Hello!"}]}}'

    class FakeClient:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        def stream(self, method, url, json=None):
            captured.append(json)
            return FakeResp()

    monkeypatch.setattr(main, "agent_http_client", lambda **kw: FakeClient())
    monkeypatch.setattr(main, "speed_models", lambda: {})
    monkeypatch.setattr(main, "_check_rate", lambda req, uid="": None)

    client = TestClient(main.app)
    r_en = client.post("/api/chat", json={"user_id": "user-i18n-1", "session_id": "sess-i18n-1", "message": "Hi", "lang": "en"})
    assert r_en.status_code == 200
    assert captured[-1]["stateDelta"]["lang"] == "en"

    r_default = client.post("/api/chat", json={"user_id": "user-i18n-1", "session_id": "sess-i18n-1", "message": "你好"})
    assert r_default.status_code == 200
    assert "lang" not in captured[-1]["stateDelta"]


def test_html_pages_include_safe_storage_and_i18n():
    for name in ("index.html", "me.html", "compare.html"):
        html = (ROOT / "frontend/static" / name).read_text(encoding="utf-8")
        assert "/static/safe-storage.js" in html
        assert "/static/i18n.js" in html
        assert 'id="lang-toggle"' in html
    assert (ROOT / "frontend/static/i18n.js").exists()
