"""真实高德验收单独执行；不调用大模型，数据库使用临时目录。"""

import asyncio
import datetime
import json
import os
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from dotenv import load_dotenv

from app import storage
from app.tools.guides import use_guide

ROOT = Path(__file__).resolve().parents[2]


def test_use_guide_e2e(guide_database):
    load_dotenv(ROOT / ".env")
    if not os.getenv("AMAP_WEB_KEY", "").strip():
        pytest.skip("未配置高德 key，跳过真实接口验收")
    source = ROOT / "seed/guides_editor.json"
    if not source.exists():
        pytest.skip("精选攻略尚未生成，真实 use_guide 验收待补")
    seed = next(g for g in json.loads(source.read_text()) if g["id"] == "ge-bund-night")
    today = datetime.datetime.now(ZoneInfo("Asia/Shanghai")).date()
    date = (today + datetime.timedelta(days=(5 - today.weekday()) % 7)).isoformat()
    ctx = SimpleNamespace(state={"ui": "web"}, session=SimpleNamespace(id="m1-live-test-session", user_id="m1-live-test-user"))
    before = storage.get_guide("ge-bund-night")["uses"]

    async def run():
        for _ in range(2):
            result = await use_guide(ctx, "ge-bund-night", date=date)
            assert "error" not in result, result
            assert ctx.state["itinerary"]["from_guide"]["id"] == "ge-bund-night"
            assert len(ctx.state["itinerary"]["stops"]) == len(seed["recipe"]["stops"])
            assert storage.get_guide("ge-bund-night")["uses"] == before + 1

    asyncio.run(run())
