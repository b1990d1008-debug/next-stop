"""比赛前预热：把热门区域常用的搜索先查一遍存进缓存（地点缓存 7 天），现场第一次查就很快。

    uv run python scripts/warmup.py

每个地方查 6 类，一共大约 80 次高德搜索额度（个人开发者每月约 5000 次），不花模型的钱。
"""

import asyncio
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import model_config  # noqa: E402,F401  读取 .env
from app.tools import get_weather, search_places  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
HOT_SPOTS = ["国家会展中心", "虹桥天地", "外滩", "南京东路", "静安寺", "人民广场", "新天地", "武康路"]
KEYWORDS = ["咖啡", "本帮菜", "小吃", "美术馆", "甜品", "酒吧"]


def guide_starts() -> list[str]:
    """编辑精选攻略的出发点：观众点「照着玩」以后最常从这些地方出发、在附近改行程。"""
    recipes = json.loads((ROOT / "seed" / "guide_recipes.json").read_text(encoding="utf-8"))
    return [recipe["start_point"] for recipe in recipes]


# 热门区域 + 攻略的出发点，去掉重复的
SPOTS = list(dict.fromkeys(HOT_SPOTS + guide_starts()))


async def main() -> None:
    t0 = time.time()
    await get_weather("上海")
    jobs = [search_places(kw, city="上海", near=spot, radius_m=1500, limit=8) for spot in SPOTS for kw in KEYWORDS]
    ok = 0
    for i in range(0, len(jobs), 6):  # 一次 6 个，别太猛
        results = await asyncio.gather(*jobs[i : i + 6])
        ok += sum(1 for r in results if not r.get("error"))
    print(f"预热完成：{ok}/{len(jobs)} 组搜索，用时 {time.time() - t0:.0f} 秒")


if __name__ == "__main__":
    asyncio.run(main())
