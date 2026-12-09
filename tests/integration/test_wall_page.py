"""现场大屏的页面和收尾脚本。用临时库，不联网、不调用大模型。"""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from frontend import main

ROOT = Path(__file__).resolve().parents[2]


def test_wall_page_is_served_fresh_with_the_fixed_wording(guide_database):
    with TestClient(main.app) as client:
        response = client.get("/wall")
        assert response.status_code == 200 and response.headers["cache-control"] == "no-cache"
        assert response.headers["content-type"].startswith("text/html")
        page = response.text
        assert client.get("/api/wall").status_code == 200
    for text in ("扫码说说想去哪，下一站帮你排行程", "玩完把「最后一站」留给下一位",
                 "<span>今天排了</span>", "<span>份行程</span>", "<span>接力传了</span>", "<span>最长一条接力</span>",
                 '<img id="qr" src="/api/qr?path=/"', 'fetch("/api/wall")', "setInterval(refresh, 8000)",
                 "`🍫 ${card.from_name} 留下了 ${place.icon || \"📍\"} ${place.name || \"\"}`", "`第 ${card.depth} 站`",
                 "stats.itineraries_today", "stats.postcards_total", "stats.longest_chain"):
        assert text in page, text
    # 称呼和留言是观众写的：只能当文字放进页面；产品名从配置里拿，不写死
    assert "innerHTML" not in page and "旅行管家" not in page
    assert "overflow: hidden" in page  # 一屏显示完，不出滚动条


def test_wall_page_reads_only_what_the_wall_api_gives(guide_database):
    """页面用到的字段，接口里都有（接口那边的隐私检查在 test_postcards_api.py）。"""
    with TestClient(main.app) as client:
        data = client.get("/api/wall").json()
    assert set(data) == {"stats", "latest"}
    assert {"itineraries_today", "postcards_total", "longest_chain"} <= set(data["stats"])


def test_warmup_covers_every_editor_guide_start(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "offline-dummy")
    from scripts import warmup

    recipes = json.loads((ROOT / "seed/guide_recipes.json").read_text(encoding="utf-8"))
    starts = [recipe["start_point"] for recipe in recipes]
    assert len(starts) == 8 and set(starts) <= set(warmup.SPOTS)
    assert set(warmup.HOT_SPOTS) <= set(warmup.SPOTS)
    assert len(warmup.SPOTS) == len(set(warmup.SPOTS)) == 14  # 没有重复的：重复就白花搜索额度
