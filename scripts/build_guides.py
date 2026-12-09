"""按固定配方生成精选攻略和三张开场明信片；任何一份失败都不写入不完整的种子文件。

    uv run python scripts/build_guides.py             # 攻略和明信片都重新生成
    uv run python scripts/build_guides.py postcards   # 只生成明信片（3 次高德搜索）
"""

import asyncio
import datetime
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

from app.branding import DEFAULT_NAME
from app.guides import make_guide, postcard_place
from app.tools.amap import search_places
from app.tools.itinerary import compute_itinerary


class BuildError(ValueError):
    """保留配方和站点信息，方便人工核对失败原因。"""


def reference_date() -> str:
    today = datetime.datetime.now(ZoneInfo("Asia/Shanghai")).date()
    return (today + datetime.timedelta(days=(5 - today.weekday()) % 7)).isoformat()


async def build_one(recipe: dict, date: str) -> tuple[dict, list[str]]:
    city = recipe.get("city", "上海")
    candidates = []
    for n, want in enumerate(recipe["stops"], 1):
        label = want.get("name") or f"{want['near']}附近的{want['search']}"
        if "name" in want:
            found = await search_places(want["name"], city=city, limit=1)
            options = found.get("places") or []
            if not options or want["expect"] not in options[0]["name"]:
                actual = options[0]["name"] if options else found.get("error", "没有结果")
                raise BuildError(f"{recipe['id']} 第 {n} 站：{label}，要求包含 {want['expect']}，实际：{actual}")
            options = options[:1]
        else:
            found = await search_places(want["search"], city=city, near=want["near"],
                                        radius_m=want.get("radius_m", 1000), limit=8)
            options = [p for p in found.get("places", []) if (p.get("rating") or 0) >= 4.3 and p.get("open_week")]
            options.sort(key=lambda p: (-(p.get("rating") or 0), p.get("distance_m") if p.get("distance_m") is not None else float("inf")))
            options = options[:5]
            if not options:
                raise BuildError(f"{recipe['id']} 第 {n} 站：{label}，没有评分 ≥ 4.3 且有营业时间的候选；{found.get('error', '搜索完成')}")
        candidates.append(options)

    selected = [0] * len(candidates)
    # 每次只推进有营业警告的搜索位，最多试五个候选，不替换固定地点。
    while True:
        stops = [{"ref": candidates[i][selected[i]]["id"], "stay_min": s["stay_min"], "note": s["note"]}
                 for i, s in enumerate(recipe["stops"])]
        it = await compute_itinerary(
            date=date, start_time=recipe["start_time"], start_point=recipe["start_point"],
            stops=stops, city=city, transport=recipe["transport"], title=recipe["title"],
            itinerary_id=recipe["id"],
        )
        if it.get("error"):
            raise BuildError(f"{recipe['id']} 出发点或行程：{it['error']}")
        for i, stop in enumerate(it["stops"]):
            route_error = (stop.get("travel") or {}).get("error")
            if route_error:
                raise BuildError(f"{recipe['id']} 第 {i + 1} 站 {stop['name']} 路线失败：{route_error}")
        warnings = [(i, s) for i, s in enumerate(it["stops"]) if s.get("warnings")]
        if not warnings:
            break
        for i, stop in warnings:
            if "name" in recipe["stops"][i]:
                raise BuildError(f"{recipe['id']} 第 {i + 1} 站固定地点 {stop['name']}：{'；'.join(stop['warnings'])}")
        i, stop = warnings[0]
        selected[i] += 1
        if selected[i] >= len(candidates[i]):
            raise BuildError(f"{recipe['id']} 第 {i + 1} 站候选均失败，最后为 {stop['name']}：{'；'.join(stop['warnings'])}")
    try:
        guide = make_guide(it, title=recipe["title"], author_name="旅行管家编辑部", tagline=recipe["tagline"],
                           tags=recipe["tags"], kind="editor", visibility="public", show_start=True,
                           owner_user_id="", guide_id=recipe["id"])
    except ValueError as e:
        raise BuildError(f"{recipe['id']} 攻略内容不合格：{e}") from e
    rows = []
    for i, want in enumerate(recipe["stops"]):
        label = want.get("name") or f"{want['near']}附近的{want['search']}"
        place = candidates[i][selected[i]]
        rows.append(f"{recipe['id']} | 第 {i + 1} 站 {label} → {place['name']}（评分 {place.get('rating', '暂无')}）")
    return guide, rows


async def build_all(source: Path, target: Path) -> None:
    recipes = json.loads(source.read_text(encoding="utf-8"))
    date = reference_date()
    guides, rows = [], []
    print(f"参考日期：{date}；共 {len(recipes)} 份，全部成功后才写文件", flush=True)
    for recipe in recipes:
        print(f"正在计算：{recipe['id']} · {recipe['title']}", flush=True)
        guide, resolved = await build_one(recipe, date)
        guides.append(guide)
        rows.extend(resolved)
    content = json.dumps(guides, ensure_ascii=False, indent=2) + "\n"
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(target)
    print("配方 → 高德解析结果")
    print("\n".join(rows))
    print(f"完成：写入 {len(guides)} 份攻略到 {target}")


# 管家的三张开场明信片（docs/SPEC-v2.md §7.5）。留言是编辑写的；地点信息必须来自高德。
POSTCARD_SEEDS = [
    {"code": "seed-1", "expect": "外白渡桥", "note": "傍晚站在桥上往东看，陆家嘴正好亮灯。这一站送给你。"},
    {"code": "seed-2", "expect": "武康大楼", "note": "街对面的转角是最好的机位，下午四点光线最柔。这一站送给你。"},
    {"code": "seed-3", "expect": "蟠龙新天地", "note": "离会展中心不远，逛完展来这儿吃晚饭、看古镇亮灯。这一站送给你。"},
]


async def build_postcards(target: Path, city: str = "上海") -> None:
    cards = []
    for n, seed in enumerate(POSTCARD_SEEDS, 1):
        found = await search_places(seed["expect"], city=city, limit=1)
        options = found.get("places") or []
        if not options or seed["expect"] not in options[0]["name"]:
            actual = options[0]["name"] if options else found.get("error", "没有结果")
            raise BuildError(f"明信片 {seed['code']}：要求包含 {seed['expect']}，实际：{actual}")
        cards.append({
            "code": seed["code"], "kind": "seed", "from_name": DEFAULT_NAME, "note": seed["note"],  # 显示时会换成当前的产品名
            "place": postcard_place(options[0]), "city": city, "depth": 0,
            # created 用固定的小数字：种子不参与"最新"排序，重新生成时文件也不会无故变化
            "owner_user_id": "", "created": n,
        })
        print(f"明信片 {seed['code']} → {options[0]['name']}（评分 {options[0].get('rating', '暂无')}）", flush=True)
    temporary = target.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(cards, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(target)
    print(f"完成：写入 {len(cards)} 张明信片到 {target}")


def main(argv: list[str] | None = None) -> int:
    only_postcards = (sys.argv[1:] if argv is None else argv) == ["postcards"]
    load_dotenv(ROOT / ".env")
    try:
        if not only_postcards:
            asyncio.run(build_all(ROOT / "seed/guide_recipes.json", ROOT / "seed/guides_editor.json"))
        asyncio.run(build_postcards(ROOT / "seed/postcards_seed.json"))
    except BuildError as e:
        print(f"生成失败：{e}；未写入对应的种子文件", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
