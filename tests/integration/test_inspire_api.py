"""随机主题按上海日期筛选，不调用模型或地图服务。"""

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from frontend import main


@pytest.mark.parametrize("today,include_techweek", [("2026-11-20", True), ("2026-11-21", True), ("2026-11-22", False)])
def test_themes_fixed_date_boundary(monkeypatch, today, include_techweek):
    class Clock:
        @classmethod
        def now(cls, tz):
            assert tz == ZoneInfo("Asia/Shanghai")
            return datetime.fromisoformat(today + "T00:00:00").replace(tzinfo=tz)

    monkeypatch.setattr(main, "datetime", Clock)
    with TestClient(main.app) as client:
        response = client.get("/api/inspire/themes")
    assert response.status_code == 200
    themes = response.json()["themes"]
    assert ("techweek" in [t["id"] for t in themes]) is include_techweek
    assert len(themes) == (16 if include_techweek else 15)
    assert all(t["prompt"] for t in themes)


def test_themes_match_spec_appendix():
    root = Path(__file__).resolve().parents[2]
    spec = (root / "docs/SPEC-v2.md").read_text()
    section = spec.split("## 附录 B：`seed/themes.json`", 1)[1]
    raw = section.split("```json\n", 1)[1].split("\n```", 1)[0]
    assert (root / "seed/themes.json").read_text() == raw + "\n"
    assert len({t["id"] for t in json.loads(raw)}) == 16


def test_personas_returns_seed_unchanged():
    root = Path(__file__).resolve().parents[2]
    with TestClient(main.app) as client:
        response = client.get("/api/inspire/personas")
    assert response.status_code == 200
    personas = response.json()["personas"]
    assert len(personas) == 8 and personas[0]["id"] == "students"
    assert personas == json.loads((root / "seed/personas.json").read_text())


def test_guide_entry_and_script_served():
    with TestClient(main.app) as client:
        response = client.get("/g/ge-bund-night")
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-cache"
        assert '/static/guides.js' in response.text
        response = client.get("/static/guides.js")
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-cache"


def test_persona_entry_and_script_served():
    with TestClient(main.app) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert response.text.count('<div class="personas" data-personas></div>') == 2
        assert response.text.index('/static/personas.js') > response.text.index('/static/guides.js')
        response = client.get("/static/personas.js")
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-cache"
