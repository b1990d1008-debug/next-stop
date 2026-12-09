"""M7 就在附近、全国可用：坐标变成"某某附近"、按城市找地方和查天气、指令和网页上的固定文字。
全部离线：高德接口换成假的，不调用大模型。"""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from urllib.parse import quote

import pytest

from app.tools import along, amap, itinerary, weather

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "frontend/static"
SPEC = (ROOT / "docs/SPEC-v2.md").read_text(encoding="utf-8")
HONGQIAO = "121.302174,31.185598"
CHUNXI = "104.081233,30.654597"


def regeo(*, city="成都市", province="四川省", aois=(), pois=(), township="春熙路街道",
          address="四川省成都市锦江区春熙路街道春熙路", citycode="028", adcode="510104"):
    return {"regeocode": {
        "formatted_address": address,
        "addressComponent": {"city": city, "province": province, "township": township, "citycode": citycode, "adcode": adcode},
        "aois": [{"name": n} for n in aois], "pois": [{"name": n} for n in pois],
    }}


def fake_get(monkeypatch, data):
    get = AsyncMock(return_value=data)
    monkeypatch.setattr(amap, "_get", get)
    return get


# ---------- 坐标 → "某某附近" + 城市 ----------
def test_coordinates_become_a_named_place_with_its_city(monkeypatch):
    get = fake_get(monkeypatch, regeo(city=[], province="上海市", aois=["国家会展中心(上海)"], citycode="021",
                                      address="上海市青浦区徐泾镇国家会展中心(上海)", adcode="310118"))
    place = asyncio.run(amap.resolve_place(HONGQIAO))
    assert place == {"name": "国家会展中心(上海)附近", "location": HONGQIAO, "citycode": "021", "city": "上海",
                     "address": "上海市青浦区徐泾镇国家会展中心(上海)", "adcode": "310118"}
    assert place["name"].endswith("附近")
    get.assert_awaited_once_with("/v3/geocode/regeo", {"location": HONGQIAO, "extensions": "all", "radius": 300}, ttl=7 * amap.DAY)


def test_city_comes_from_city_or_province_without_the_suffix(monkeypatch):
    fake_get(monkeypatch, regeo(aois=["春熙路"]))
    assert asyncio.run(amap.resolve_place(f" {CHUNXI} "))["city"] == "成都"
    fake_get(monkeypatch, regeo(city=[], province="北京市"))
    assert asyncio.run(amap.resolve_place("116.403963,39.915119"))["city"] == "北京"


@pytest.mark.parametrize("data,name", [
    (regeo(aois=["太古里"], pois=["某咖啡店"]), "太古里附近"),
    (regeo(pois=["某咖啡店", "另一家"]), "某咖啡店附近"),
    (regeo(), "春熙路街道附近"),
    (regeo(township=[]), "四川省成都市锦江区春熙路街道春熙路附近"),
])
def test_name_falls_back_from_compound_to_shop_to_street_to_address(monkeypatch, data, name):
    fake_get(monkeypatch, data)
    assert asyncio.run(amap.resolve_place(CHUNXI))["name"] == name


@pytest.mark.parametrize("problem", [amap.AmapError("高德接口出错"), None])
def test_unreadable_coordinates_fall_back_to_the_old_behaviour(monkeypatch, problem):
    """逆地理编码出错、或者什么名字都没给：名字就用坐标串，整个工具不能因此失败。"""
    async def get(path, params, ttl):
        if path == "/v3/geocode/regeo":
            if problem:
                raise problem
            return {"regeocode": {"formatted_address": [], "addressComponent": {"city": [], "province": []}}}
        return {"geocodes": [{"location": "121.47,31.23", "citycode": "021"}]}

    monkeypatch.setattr(amap, "_get", get)
    assert asyncio.run(amap.resolve_place(HONGQIAO)) == {"name": HONGQIAO, "location": HONGQIAO, "citycode": "021"}


def test_invalid_regeo_json_falls_back_to_coordinates(monkeypatch):
    async def get(path, params, ttl):
        if path == "/v3/geocode/regeo":
            raise json.JSONDecodeError("响应不是 JSON", "<html>", 0)
        assert path == "/v3/geocode/geo" and params == {"address": "上海"}
        return {"geocodes": [{"location": "121.47,31.23", "citycode": "021"}]}

    get_mock = AsyncMock(side_effect=get)
    monkeypatch.setattr(amap, "_get", get_mock)
    assert asyncio.run(amap.resolve_place(HONGQIAO)) == {
        "name": HONGQIAO, "location": HONGQIAO, "citycode": "021",
    }
    assert get_mock.await_count == 2


# ---------- 找地方：结果说明在哪个城市，链接带城市 ----------
def poi(name, cityname="成都市", **extra):
    return {"id": "B0" + name, "name": name, "type": "餐饮服务;中餐厅;火锅店", "location": "104.08,30.65",
            "cityname": cityname, "citycode": "028", "business": {"rating": "4.6", "cost": "98"}, **extra}


def test_search_near_coordinates_reports_the_real_city(monkeypatch):
    monkeypatch.setattr(amap, "resolve_place", AsyncMock(return_value={"name": "春熙路附近", "location": CHUNXI, "city": "成都"}))
    fake_get(monkeypatch, {"pois": [poi("钟水饺", cityname=[])]})
    saved = Mock()
    monkeypatch.setattr(amap.storage, "save_places", saved)
    result = asyncio.run(amap.search_places("小吃", near=CHUNXI, radius_m=1000))  # city 没传，默认是上海
    assert result["city"] == "成都" and result["near"] == "春熙路附近"
    place = result["places"][0]
    assert place["links"]["小红书"].endswith("keyword=" + quote("成都 钟水饺"))
    assert "大众点评" not in place["links"]  # 只有确定编号的城市才给点评链接
    assert place["citycode"] == "028"
    assert saved.call_args.args[0][0]["city"] == "成都"


def test_search_by_name_takes_the_city_from_the_first_result(monkeypatch):
    monkeypatch.setattr(amap.storage, "save_places", Mock())
    fake_get(monkeypatch, {"pois": [poi("全聚德", cityname="北京市")]})
    result = asyncio.run(amap.search_places("烤鸭", city="北京市"))
    assert result["city"] == "北京"
    assert result["places"][0]["links"]["大众点评"] == "https://www.dianping.com/search/keyword/2/0_" + quote("全聚德")
    # 高德没说城市：用传进来的
    fake_get(monkeypatch, {"pois": [poi("某店", cityname=[])]})
    assert asyncio.run(amap.search_places("咖啡", city="杭州"))["city"] == "杭州"
    fake_get(monkeypatch, {"pois": []})
    assert asyncio.run(amap.search_places("咖啡", city="杭州"))["city"] == "杭州"


@pytest.mark.parametrize("poi_city,expected_city", [("乙城市", "乙城"), ([], "甲城"), ("", "甲城")])
def test_saved_border_place_keeps_its_city_when_used_as_a_start(guide_database, monkeypatch, poi_city, expected_city):
    """模拟城市交界处：搜索中心不变，选邻市的店作起点时应跟随店本身的城市。"""
    center = {"name": "测试边界附近", "location": "120.000000,30.000000", "city": "甲城"}
    monkeypatch.setattr(amap, "resolve_place", AsyncMock(return_value=center))
    fake_get(monkeypatch, {"pois": [
        poi("测试边界店", cityname=poi_city, id="B0BOUNDARY", location="120.001000,30.000000"),
        poi("测试终点", cityname=poi_city, id="B0END", location="120.002000,30.000000"),
    ]})
    found = asyncio.run(amap.search_places("咖啡", near=center["location"], radius_m=1000))
    assert found["city"] == "甲城"
    start = amap.storage.get_place("B0BOUNDARY")
    assert start["city"] == expected_city
    assert start["links"]["小红书"].endswith("keyword=" + quote(f"{expected_city} 测试边界店"))

    route = AsyncMock(return_value={"duration_min": 6, "mode": "步行"})
    monkeypatch.setattr(itinerary, "route_between", route)
    forecast = AsyncMock(return_value={"days": [{"date": "2026-11-14", "weather": "多云", "temp": "12~18°C"}]})
    monkeypatch.setattr(itinerary, "get_weather", forecast)
    result = asyncio.run(itinerary.compute_itinerary(
        date="2026-11-14", start_time="14:00", start_point="B0BOUNDARY", stops=[{"ref": "B0END", "stay_min": 60}],
        city="甲城", transport="walking", itinerary_id="test-border-city",
    ))
    assert result["city"] == expected_city and result["start"]["name"] == "测试边界店"
    forecast.assert_awaited_once_with(expected_city, "2026-11-14")
    assert route.await_args.args[3] == expected_city


@pytest.mark.parametrize("poi_city,expected_city", [("乙城市", "乙城"), (None, "甲城")])
def test_along_route_keeps_the_poi_city_in_storage(guide_database, monkeypatch, poi_city, expected_city):
    shop = poi("测试顺路店", cityname=poi_city, id="B0ALONGBORDER", location="120.001000,30.000000")
    if poi_city is None:
        shop.pop("cityname")
    get = AsyncMock(return_value={"pois": [shop]})
    monkeypatch.setattr(along, "_get", get)
    save_itinerary = Mock()
    monkeypatch.setattr(along.storage, "save_itinerary", save_itinerary)
    context = SimpleNamespace(state={"itinerary": {
        "city": "甲城", "stops": [{"name": "测试终点", "travel": {"path": [
            {"mode": "walk", "points": "120.000000,30.000000;120.002000,30.000000"},
        ]}}],
    }})
    result = asyncio.run(along.find_along_route(context, to_stop=1))
    assert result["count"] == 1 and result["places"][0]["id"] == shop["id"]
    saved = along.storage.get_place(shop["id"])
    assert saved["city"] == expected_city
    assert saved["links"]["小红书"].endswith("keyword=" + quote(f"{expected_city} 测试顺路店"))
    assert context.state["itinerary"]["city"] == "甲城"
    assert context.state["itinerary"]["stops"][0]["along"]["咖啡"][0]["id"] == shop["id"]
    get.assert_awaited_once()
    save_itinerary.assert_called_once()


def test_xiaohongshu_link_searches_city_and_name():
    links = amap._links("钟水饺", "104.08,30.65", "成都")
    assert links["小红书"] == "https://www.xiaohongshu.com/search_result/?keyword=" + quote("成都 钟水饺")
    assert "%20" in links["小红书"] and "+" not in links["小红书"]
    assert amap._links("某店", "121.4,31.2", "上海")["大众点评"].startswith("https://www.dianping.com/search/keyword/1/")


# ---------- 天气：可以直接给坐标 ----------
def test_weather_can_be_asked_by_coordinates(monkeypatch):
    monkeypatch.setattr(weather, "resolve_place", AsyncMock(return_value={"name": "春熙路附近", "location": CHUNXI, "city": "成都"}))
    monkeypatch.setattr(weather, "_geocode", AsyncMock(side_effect=AssertionError("给了坐标就不该再按地名查")))
    meteo = AsyncMock(return_value=[{"date": "2026-11-14", "weather": "多云", "temp": "12~18°C", "rainy": False}])
    monkeypatch.setattr(weather, "_open_meteo", meteo)
    result = asyncio.run(weather.get_weather(CHUNXI, "2026-11-14"))
    meteo.assert_awaited_once_with(CHUNXI)
    assert result["place"] == "春熙路附近" and result["days"][0]["weather"] == "多云"


def test_weather_by_city_name_is_unchanged(monkeypatch):
    monkeypatch.setattr(weather, "resolve_place", AsyncMock(side_effect=AssertionError("地名不走坐标那条路")))
    monkeypatch.setattr(weather, "_geocode", AsyncMock(return_value={"location": "104.06,30.57", "address": "四川省成都市", "adcode": "510100"}))
    monkeypatch.setattr(weather, "_open_meteo", AsyncMock(return_value=[{"date": "2026-11-14", "weather": "晴"}]))
    assert asyncio.run(weather.get_weather("成都", "2026-11-14"))["place"] == "四川省成都市"


# ---------- 行程：出发点在哪个城市，就按哪个城市算 ----------
def test_itinerary_follows_the_city_of_a_coordinate_start(monkeypatch):
    monkeypatch.setattr(itinerary.storage, "get_place", Mock(return_value=None))
    monkeypatch.setattr(itinerary, "resolve_place", AsyncMock(return_value={"name": "春熙路附近", "location": CHUNXI, "city": "成都", "citycode": "028"}))
    monkeypatch.setattr(itinerary, "_resolve_stop", AsyncMock(return_value={"kind": "place", "id": "B0X", "name": "某茶馆", "icon": "☕", "location": "104.082,30.655"}))
    route = AsyncMock(return_value={"duration_min": 6, "mode": "步行"})
    monkeypatch.setattr(itinerary, "route_between", route)
    forecast = AsyncMock(return_value={"days": [{"date": "2026-11-14", "weather": "多云", "temp": "12~18°C"}]})
    monkeypatch.setattr(itinerary, "get_weather", forecast)
    result = asyncio.run(itinerary.compute_itinerary(
        date="2026-11-14", start_time="14:00", start_point=CHUNXI, stops=[{"ref": "B0X", "stay_min": 60}],
        transport="walking", itinerary_id="test-id",  # 注意：没有传 city，默认是上海
    ))
    assert result["city"] == "成都" and result["start"]["name"] == "春熙路附近"
    forecast.assert_awaited_once_with("成都", "2026-11-14")
    assert route.await_args.args[3] == "成都"


# ---------- 智能体指令 ----------
def test_instruction_rules_18_and_19_are_copied_from_the_spec(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "offline-dummy")
    from app import agent

    rule18 = SPEC.split("**(4) 指令加第 18 条（原文照抄）**", 1)[1].split("```\n", 1)[1].split("\n```", 1)[0]
    rule19 = SPEC.split("**(2) 指令加第 19 条（原文照抄）**", 1)[1].split("```\n", 1)[1].split("\n```", 1)[0]
    text = agent.INSTRUCTION
    assert rule18.startswith("18. 位置：") and rule19.startswith("19. 城市：")
    assert text.index("17. 档位") < text.index(rule18) < text.index(rule19) < text.index("21. 人群和预算")


# ---------- 网页：照抄的代码和固定文字 ----------
def test_coordinate_script_and_generic_themes_are_copied_from_the_spec():
    code = SPEC.split("新文件 `frontend/static/coord.js`", 1)[1].split("```js\n", 1)[1].split("\n```", 1)[0]
    assert (STATIC / "coord.js").read_text(encoding="utf-8") == code + "\n"
    raw = SPEC.split("## 附录 D：`seed/themes_generic.json`", 1)[1].split("```json\n", 1)[1].split("\n```", 1)[0]
    assert (ROOT / "seed/themes_generic.json").read_text(encoding="utf-8") == raw + "\n"
    themes = json.loads(raw)
    assert len(themes) == 6 and all("{city}" in t["prompt"] and t["prompt"].endswith("直接排") for t in themes)


def test_nearby_script_keeps_the_fixed_wording():
    script = (STATIC / "nearby.js").read_text(encoding="utf-8")
    assert ("`今天我在这里（坐标 ${lng.toFixed(6)},${lat.toFixed(6)}），"
            "想就在附近 1 公里内、走路能到的地方玩${period}，直接排`") in script
    for text in ("📍 就在附近玩", "用你现在的位置，找走路能到的地方", "只在你点了以后获取一次位置，用来找附近的地方。",
                 "轻松逛 2 小时", '"2 小时，轻松一点、少走路"', 'hour < 11 ? "一上午" : hour < 17 ? "一下午" : "一晚上"',
                 "没拿到你的位置。直接告诉我你在哪也行，比如「我在国家会展中心」。", "目前只支持中国大陆的城市（地图数据来自高德）。",
                 "{enableHighAccuracy: true, timeout: 8000, maximumAge: 60000}", "TGCoord.outOfChina(longitude, latitude)",
                 "TGCoord.wgsToGcj(longitude, latitude)"):
        assert text in script, text
    assert "innerHTML" not in script
    # 不会一打开页面就去要位置：只有点了按钮才调用
    assert script.count("getCurrentPosition") == 1 and "watchPosition" not in script


def test_page_has_city_picker_nearby_slots_and_selftest():
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    cities = ["上海", "北京", "杭州", "成都", "广州", "深圳", "南京", "苏州", "西安", "重庆", "武汉", "长沙", "厦门", "青岛"]
    assert "".join(f'<option value="{c}"></option>' for c in cities) in page
    assert 'id="city" list="city-options" maxlength="10"' in page and page.count("data-nearby") == 2
    assert page.index("/static/coord.js") < page.index("/static/nearby.js")
    guides = (STATIC / "guides.js").read_text(encoding="utf-8")
    for text in ('localStorage.getItem("tg_city")', '|| "上海"', "`/api/guides?kinds=editor&city=${where}`",
                 '$("#editor-section").hidden = !editor.guides.length'):
        assert text in guides, text
    assert "`在${city}，${message}`" in (STATIC / "personas.js").read_text(encoding="utf-8")
    selftest = (STATIC / "selftest.html").read_text(encoding="utf-8")
    for text in ("[121.2977, 31.1876], [121.302174, 31.185598]", "[104.0787, 30.6570], [104.081233, 30.654597]",
                 "[139.7967, 35.7148], [139.7967, 35.7148]", '/static/coord.js', "off < 1"):
        assert text in selftest, text


def test_formula_stays_within_a_metre_of_the_official_conversion():
    """coord.js 里的公式照着移到这里算一遍：和高德官方换算接口的结果（2026-11-13 实测）相差不到 1 米。"""
    import math

    a, ee = 6378245.0, 0.00669342162296594323

    def t_lat(x, y):
        r = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * math.sqrt(abs(x))
        r += (20.0 * math.sin(6.0 * x * math.pi) + 20.0 * math.sin(2.0 * x * math.pi)) * 2.0 / 3.0
        r += (20.0 * math.sin(y * math.pi) + 40.0 * math.sin(y / 3.0 * math.pi)) * 2.0 / 3.0
        return r + (160.0 * math.sin(y / 12.0 * math.pi) + 320 * math.sin(y * math.pi / 30.0)) * 2.0 / 3.0

    def t_lng(x, y):
        r = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * math.sqrt(abs(x))
        r += (20.0 * math.sin(6.0 * x * math.pi) + 20.0 * math.sin(2.0 * x * math.pi)) * 2.0 / 3.0
        r += (20.0 * math.sin(x * math.pi) + 40.0 * math.sin(x / 3.0 * math.pi)) * 2.0 / 3.0
        return r + (150.0 * math.sin(x / 12.0 * math.pi) + 300.0 * math.sin(x / 30.0 * math.pi)) * 2.0 / 3.0

    def wgs_to_gcj(lng, lat):
        d_lat, d_lng = t_lat(lng - 105.0, lat - 35.0), t_lng(lng - 105.0, lat - 35.0)
        rad = lat / 180.0 * math.pi
        magic = 1 - ee * math.sin(rad) ** 2
        d_lat = (d_lat * 180.0) / ((a * (1 - ee)) / (magic * math.sqrt(magic)) * math.pi)
        d_lng = (d_lng * 180.0) / (a / math.sqrt(magic) * math.cos(rad) * math.pi)
        return lng + d_lng, lat + d_lat

    official = {(121.2977, 31.1876): "121.302173936632,31.185597601997", (104.0787, 30.6570): "104.081232638889,30.654597439237",
                (116.3974, 39.9087): "116.403642578125,39.910102539063", (113.2644, 23.1291): "113.269731987848,23.126425509983"}
    for (lng, lat), expected in official.items():
        got = wgs_to_gcj(lng, lat)
        assert amap._distance_m(f"{got[0]},{got[1]}", expected) < 1.0, (lng, lat)
    assert "%.6f,%.6f" % wgs_to_gcj(104.0787, 30.6570) == "104.081227,30.654593"  # 网页发出去的就是这个数
