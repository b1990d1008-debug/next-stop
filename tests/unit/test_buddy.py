"""旅伴寄语：程序按天气和行程写的一两句话。期望值照抄说明 §15.2.3，不调用大模型、不联网。"""

from pathlib import Path

import pytest

from app.buddy import buddy_note

ROOT = Path(__file__).resolve().parents[2]
PARK = {"icon": "🏞", "name": "某公园", "start": "14:00"}
NOODLES = {"icon": "🍜", "name": "某本帮菜", "start": "17:55"}
COFFEE = {"icon": "☕", "name": "某咖啡", "start": "14:05"}


def plan(weather=None, stops=(PARK,), end_time="18:00", travel=30):
    return {"weather": weather, "stops": list(stops), "end_time": end_time, "total_travel_min": travel}


def sky(weather, temp, rain_chance=None, rainy=False):
    result = {"weather": weather, "temp": temp, "rainy": rainy}
    if rain_chance is not None:
        result["rain_chance"] = rain_chance
    return result


def test_rain_then_dinner_is_the_whole_note():
    itinerary = plan(sky("毛毛雨", "15~21°C", "90%", rainy=True), [PARK, PARK, NOODLES, PARK], "20:40", 58)
    assert buddy_note(itinerary) == "那天多半有雨（降雨 90%），包里放把伞。17:55 在某本帮菜吃饭，别光顾着拍照，趁热吃。"


@pytest.mark.parametrize("weather,opening", [
    (sky("阴", "12~20°C", "60%"), "那天多半有雨（降雨 60%），包里放把伞。"),
    # 预报写着有雨但概率很低：照预报的原话说，不说"多半有雨（降雨 4%）"这种自相矛盾的话
    (sky("小毛毛雨", "10~18°C", "4%", rainy=True), "那天预报有小毛毛雨，包里放把伞。"),
    (sky("小雨", "10~15°C", rainy=True), "那天预报有小雨，包里放把伞。"),
    (sky("晴", "28~34°C", "0%"), "那天最高 34°C，带瓶水，走累了就进店里歇会儿。"),
    (sky("多云", "-2~5°C"), "那天最低只有 -2°C，围巾手套别忘了。"),
    (sky("晴", "12~20°C", "5%"), "那天晴，12~20°C，穿双舒服的鞋就好。"),
])
def test_weather_decides_the_first_sentence(weather, opening):
    note = buddy_note(plan(weather))
    assert note.startswith(opening) and note == opening + "慢慢走，今天不赶时间。"


@pytest.mark.parametrize("itinerary,expected", [
    (plan(end_time="21:10"), "收尾有点晚（21:10），回去的路上注意安全，到家说一声。"),
    (plan(travel=95), "路上一共要 95 分钟，带上耳机，路上也算旅行的一部分。"),
    (plan(stops=[PARK] * 5), "这一天排了 5 站，累了就少去一站，不用都打卡。"),
    (plan(stops=[COFFEE, PARK]), "14:05 在某咖啡坐一会儿，这一天不用赶。"),
    (plan(), "慢慢走，今天不赶时间。"),
    ({}, "慢慢走，今天不赶时间。"),
])
def test_without_weather_the_note_comes_from_the_day_itself(itinerary, expected):
    assert buddy_note(itinerary) == expected


def test_every_word_comes_from_the_data():
    """不编：没有的数据不出现；时间、站名、数字都是行程里原样的。"""
    # 下雨但没有降雨概率：不编数字，照预报的原话说
    assert buddy_note(plan(sky("小雨", "10~15°C", rainy=True))).startswith("那天预报有小雨，包里放把伞。")
    # 没有气温：不写气温
    assert buddy_note(plan({"weather": "晴"})).startswith("那天晴，穿双舒服的鞋就好。")
    # 天气里没有天气现象：整句都不写
    assert buddy_note(plan({"temp": "12~20°C"})) == "慢慢走，今天不赶时间。"
    # 晚归比别的都要紧：有饭点也先提醒回家
    late = plan(stops=[NOODLES] * 6, end_time="22:30", travel=120)
    assert buddy_note(late) == "收尾有点晚（22:30），回去的路上注意安全，到家说一声。"
    # 吃饭排在咖啡前面；没有名字或时间的站不拿来说
    assert buddy_note(plan(stops=[COFFEE, NOODLES])) == "17:55 在某本帮菜吃饭，别光顾着拍照，趁热吃。"
    assert buddy_note(plan(stops=[{"icon": "🍜", "name": "", "start": "12:00"}, {"icon": "☕", "name": "某咖啡"}])) == "慢慢走，今天不赶时间。"


def test_module_is_copied_from_the_spec():
    spec = (ROOT / "docs/SPEC-v2.md").read_text(encoding="utf-8")
    code = spec.split("#### 15.2.1 ", 1)[1].split("```python\n", 1)[1].split("\n```", 1)[0]
    assert (ROOT / "app/buddy.py").read_text(encoding="utf-8") == code + "\n"


def test_page_script_keeps_the_fixed_wording():
    script = (ROOT / "frontend/static/buddy.js").read_text(encoding="utf-8")
    for text in ('["🐱", "团子"], ["🐶", "阿旺"], ["🦊", "小狐"], ["🐼", "滚滚"], ["🐰", "糯米"], ["🤖", "小机"]',
                 "选一个旅伴，它会在每份行程上给你留句话", '"就它了"', '"以后再说"', "name.maxLength = 8",
                 "tg_buddy_asked", '"tg_buddy"', "`—— ${now.name}`", '"buddy-note"', '"buddy-face"'):
        assert text in script, text
    assert "innerHTML" not in script  # 名字是用户写的，只能当文字放进页面
    page = (ROOT / "frontend/static/index.html").read_text(encoding="utf-8")
    assert page.index('id="buddy"') < page.index('id="show-inspire"')
    assert page.index("/static/app.js") < page.index("/static/buddy.js") < page.index("/static/guides.js")
    assert "window.TGBuddy?.renderNote(it);" in (ROOT / "frontend/static/app.js").read_text(encoding="utf-8")
