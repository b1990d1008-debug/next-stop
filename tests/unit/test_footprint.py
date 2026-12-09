"""我的足迹的纯函数：快照、卡片、统计、示例；以及网页上照抄的代码和固定文字。不联网、不碰数据库。"""

import datetime
import json
from copy import deepcopy
from pathlib import Path

from app.footprint import footprint_stats, make_trip, sample_trips, trip_card

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "frontend/static"


def itinerary(**changes):
    base = {
        "id": "abcdef123456-2026-11-08", "date": "2026-11-08", "weekday": "周日", "city": "上海",
        "title": "梧桐区 citywalk", "total_travel_min": 58, "spend_per_person": 454.0,
        "start": {"name": "我家楼下", "location": "121.400000,31.200000", "time": "13:50"},
        "stops": [
            {"name": "武康大楼", "icon": "🏞", "start": "14:00", "end": "14:40", "location": "121.43,31.20",
             "note": "先拍一张", "travel": {"distance_m": 1200, "duration_min": 15}},
            {"name": "没有坐标的店", "icon": "☕", "start": "14:50", "end": "15:30", "travel": {"distance_m": None}},
            {"name": "安福路", "icon": "🛍", "start": "15:40", "end": "16:30", "location": "121.44,31.21",
             "travel": {"distance_m": 2060}},
        ],
    }
    return {**base, **changes}


def card(**changes):
    return trip_card(make_trip(itinerary(**changes), user_id="tester", now=100.0))


# ---------- 快照 ----------
def test_make_trip_copies_the_itinerary_as_it_is_now():
    source = itinerary()
    trip = make_trip(source, user_id="tester", now=100.0)
    assert trip["id"].startswith("t") and len(trip["id"]) == 10
    assert (trip["user_id"], trip["itinerary_id"], trip["date"], trip["city"], trip["title"]) == (
        "tester", "abcdef123456-2026-11-08", "2026-11-08", "上海", "梧桐区 citywalk")
    assert (trip["rating"], trip["note"], trip["created"], trip["updated"]) == (0, "", 100.0, 100.0)
    # 行程后来改了，足迹里记的还是当时的样子
    source["stops"][0]["name"] = "后来换成了别的地方"
    assert trip["data"]["stops"][0]["name"] == "武康大楼"
    assert make_trip(itinerary(title="", city=None), user_id="tester", now=1.0)["title"] == "2026-11-08 的行程"
    assert make_trip(itinerary(title="", city=None), user_id="tester", now=1.0)["city"] == ""


# ---------- 卡片 ----------
def test_card_leaves_out_stops_without_location_but_counts_their_distance():
    source = itinerary()
    source["stops"][1]["travel"]["distance_m"] = 500
    result = trip_card(make_trip(source, user_id="tester", now=1.0))
    assert [s["name"] for s in result["stops"]] == ["武康大楼", "安福路"]
    assert result["stop_count"] == 2
    assert result["km"] == 3.8  # 1200 + 500 + 2060 米：没坐标的那一站，路也是走了的
    assert result["stops"][0] == {"name": "武康大楼", "icon": "🏞", "start": "14:00", "end": "14:40", "location": "121.43,31.20"}


def test_card_distance_ignores_missing_numbers():
    assert card()["km"] == 3.3  # 1200、None、2060
    no_routes = itinerary()
    for stop in no_routes["stops"]:
        stop.pop("travel")
    assert trip_card(make_trip(no_routes, user_id="tester", now=1.0))["km"] == 0


def test_card_spend_prefers_the_cost_breakdown():
    assert card(costs={"total": 388.6})["spend"] == 389
    assert card()["spend"] == 454  # 没有明细，用各站人均之和
    assert card(spend_per_person=454.5)["spend"] == 455  # 四舍五入，不是"四舍六入五成双"
    assert card(costs={"total": 0}, spend_per_person=300)["spend"] == 0  # 明细说没花钱，就是没花钱
    without = itinerary()
    without.pop("spend_per_person")
    assert trip_card(make_trip(without, user_id="tester", now=1.0))["spend"] == 0


def test_card_never_carries_the_start_point_or_the_owner():
    result = card()
    assert not {"start", "user_id", "data", "itinerary_id"} & result.keys()
    text = json.dumps(result, ensure_ascii=False)
    assert "我家楼下" not in text and "121.400000" not in text and "tester" not in text
    assert set(result) == {"id", "date", "weekday", "city", "title", "rating", "note", "stops",
                           "stop_count", "km", "travel_min", "spend"}
    assert (result["weekday"], result["travel_min"], result["rating"], result["note"]) == ("周日", 58, 0, "")


# ---------- 统计 ----------
def simple(date, city, stops, **extra):
    return {"date": date, "city": city, "km": 1.0, "travel_min": 30, "spend": 100,
            "stops": [{"name": name, "icon": icon} for name, icon in stops], **extra}


def test_stats_count_a_place_once_however_often_it_was_visited():
    stats = footprint_stats([
        simple("2026-11-01", "上海", [("武康大楼", "🏞"), ("某咖啡", "☕")], km=4.26, travel_min=58, spend=454),
        simple("2026-10-07", "上海", [("武康大楼", "🏞"), ("外滩", "🏞")], km=1.26, travel_min=45, spend=0),
    ])
    assert (stats["trips"], stats["places"]) == (2, 3)
    assert (stats["km"], stats["travel_hours"], stats["spend"]) == (5.5, 1.7, 454)
    assert (stats["first_date"], stats["last_date"]) == ("2026-10-07", "2026-11-01")


def test_stats_order_cities_and_icons_by_count_then_name():
    stats = footprint_stats([
        simple("2026-11-01", "杭州", [("a", "🍜"), ("b", "☕")]),
        simple("2026-11-02", "上海", [("c", "🏞"), ("d", "☕")]),
        simple("2026-11-03", "杭州", [("e", "🍜"), ("f", "")]),
        simple("2026-11-04", "北京", [("g", "🖼"), ("h", "🛍"), ("i", "🎤"), ("j", "🍸"), ("k", "📍")]),
        simple("2026-11-05", "", [("l", "🍜")]),
    ])
    # 杭州去了 2 次排最前；上海和北京都是 1 次，按名字排；没有城市名的不算
    assert stats["cities"] == [{"name": "杭州", "count": 2}, {"name": "上海", "count": 1}, {"name": "北京", "count": 1}]
    icons = [(x["icon"], x["count"]) for x in stats["icons"]]
    assert icons[:2] == [("🍜", 3), ("☕", 2)]
    assert len(icons) == 6 and [i for i, _ in icons[2:]] == sorted(i for i, _ in icons[2:])
    assert all(icon for icon, _ in icons)  # 空图标不算


def test_stats_of_nothing_are_all_zero():
    assert footprint_stats([]) == {
        "trips": 0, "places": 0, "km": 0, "travel_hours": 0.0, "spend": 0,
        "cities": [], "icons": [], "first_date": "", "last_date": "",
    }


# ---------- 示例足迹 ----------
def test_sample_uses_the_first_five_editor_guides_one_week_apart():
    def guide(gid, kind="editor"):
        return {"id": gid, "kind": kind, "title": f"攻略 {gid}",
                "itinerary": itinerary(id=gid, title="行程里的旧标题", date="2026-11-14", weekday="周六")}

    guides = [guide("ge-f"), guide("ge-b"), guide("g-user", "user"), guide("ge-a"), guide("ge-e"), guide("ge-c"), guide("ge-d")]
    untouched = deepcopy(guides)
    trips = sample_trips(guides, datetime.date(2026, 11, 11))
    assert [t["id"] for t in trips] == ["sample-ge-a", "sample-ge-b", "sample-ge-c", "sample-ge-d", "sample-ge-e"]
    assert [t["date"] for t in trips] == ["2026-11-04", "2026-10-28", "2026-10-21", "2026-10-14", "2026-10-07"]
    assert all(t["data"]["weekday"] == "周三" and t["data"]["date"] == t["date"] for t in trips)
    assert [t["title"] for t in trips] == ["攻略 ge-a", "攻略 ge-b", "攻略 ge-c", "攻略 ge-d", "攻略 ge-e"]
    assert all(t["user_id"] == "sample" and t["created"] == 0 for t in trips)
    assert trip_card(trips[0])["weekday"] == "周三"
    assert guides == untouched  # 不能把攻略本身的日期改掉
    assert sample_trips([guide("g-user", "user")], datetime.date(2026, 11, 11)) == []


# ---------- 网页：照抄的代码和固定文字 ----------
def test_map_and_poster_scripts_are_copied_from_the_spec():
    section = (ROOT / "docs/SPEC-v2.md").read_text(encoding="utf-8").split("#### 14.2.6 ", 1)[1].split("#### 14.2.7 ", 1)[0]
    for name in ("flymap.js", "poster.js"):
        code = section.split(f"`{name}`：\n\n```js\n", 1)[1].split("\n```", 1)[0]
        assert (STATIC / name).read_text(encoding="utf-8") == code + "\n", name


def test_footprint_page_keeps_the_fixed_wording():
    page = (STATIC / "me.html").read_text(encoding="utf-8")
    script = (STATIC / "me.js").read_text(encoding="utf-8")
    for text in ("<h1>我的足迹</h1>", "← 回去规划", "地图没加载出来，不影响下面的记录", "还没有足迹",
                 "走完一次行程，回到行程页点「✅ 去过了，记进足迹」，这里就会长出你的足迹地图。", "看看示例足迹",
                 "这是示例，不是你的记录", "🖼️ 导出足迹海报", "🖨️ 打印 / 存成 PDF", "手机上长按图片保存",
                 "下载图片", 'download="我的足迹.png"', "关闭"):
        assert text in page, text
    assert page.index("/static/flymap.js") < page.index("/static/poster.js") < page.index("/static/me.js")
    for text in ('"次出行"', '"个地方"', '"公里"', '"座城市"', "`路上一共 ${s.travel_hours} 小时`",
                 "` · 人均大约花了 ¥${s.spend}`", "这些行程的日子已经过了，去过吗？", '"去过了"', '"没去"',
                 "`${p.date} ${p.weekday} · ${p.title} · ${p.stop_count} 站`", "一句话记一下…", '"看时间表"', '"删除"',
                 'confirm("把这次出行从足迹里删掉？")', "`${trip.stop_count} 站 · ${trip.km} 公里 · 路上 ${trip.travel_min} 分钟`",
                 "正在生成海报…", "tg_pending_hidden", "window.print()"):
        assert text in script, text
    # 标题和感想是用户写的：只能当文字放进页面。弧线不能改用高德的 BezierCurve（放大后会变直）
    assert "innerHTML" not in script and "BezierCurve" not in script
    assert 'localStorage.getItem("tg_user")' in script and "randomUUID" not in script  # 这一页不新建用户
    styles = (STATIC / "me.css").read_text(encoding="utf-8")
    for text in ("#0b1026", "#9fb3e8", "rgba(255, 255, 255, 0.06)", "rgba(255, 255, 255, 0.10)", "56vh", "@media print", "break-inside: avoid"):
        assert text in styles, text


def test_main_page_has_the_entry_and_the_been_there_button():
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    assert page.index('id="to-me" href="/me"') < page.index('id="new-trip"')
    script = (STATIC / "app.js").read_text(encoding="utf-8")
    for text in ("✅ 去过了，记进足迹", "已记进足迹 👣", '<a href="/me">去看看 ›</a>', "it.date <= todayLocal()", "!opts.readonly &&"):
        assert text in script, text
