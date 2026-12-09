"""旅伴寄语：行程排好后，由程序根据天气和行程写一两句暖心的话。

每个字都有数据来源（天气、时间、站名），不经过模型，所以不会多等，也不会编。
"""

import re


def _minutes(hm: str) -> int | None:
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", hm or "")
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def _weather_line(weather: dict | None, *, lang: str = "zh") -> str:
    if not weather or not weather.get("weather"):
        return ""
    temps = [int(x) for x in re.findall(r"-?\d+", str(weather.get("temp") or ""))]
    lo, hi = (min(temps), max(temps)) if temps else (None, None)
    rain = re.search(r"\d+", str(weather.get("rain_chance") or ""))
    if lang == "en":
        if rain and int(rain.group()) >= 60:
            return f"Rain is likely ({weather['rain_chance']} chance) — pack an umbrella. "
        if weather.get("rainy"):
            return f"Rain is in the forecast ({weather['weather']}) — pack an umbrella. "
        if hi is not None and hi >= 30:
            return f"High of {hi}°C — bring water and take breaks indoors. "
        if lo is not None and lo <= 5:
            return f"Low of {lo}°C — don't forget a scarf and gloves. "
        temp = f", {weather['temp']}" if weather.get("temp") else ""
        return f"Forecast: {weather['weather']}{temp} — wear comfortable shoes. "
    if rain and int(rain.group()) >= 60:
        return f"那天多半有雨（降雨 {weather['rain_chance']}），包里放把伞。"
    if weather.get("rainy"):
        # 预报里写着有雨，但降雨概率不高（或者没给）：照预报的原话说，不说"多半"
        return f"那天预报有{weather['weather']}，包里放把伞。"
    if hi is not None and hi >= 30:
        return f"那天最高 {hi}°C，带瓶水，走累了就进店里歇会儿。"
    if lo is not None and lo <= 5:
        return f"那天最低只有 {lo}°C，围巾手套别忘了。"
    temp = f"，{weather['temp']}" if weather.get("temp") else ""
    return f"那天{weather['weather']}{temp}，穿双舒服的鞋就好。"


def _moment_line(itinerary: dict, *, lang: str = "zh") -> str:
    stops = itinerary.get("stops") or []
    end = _minutes(itinerary.get("end_time") or "")
    travel = itinerary.get("total_travel_min") or 0
    if lang == "en":
        if end is not None and end >= 21 * 60:
            return f"Late finish ({itinerary['end_time']}) — stay safe on your way home."
        if travel >= 90:
            return f"About {travel} min of transit total — bring headphones and enjoy the ride."
        if len(stops) >= 5:
            return f"{len(stops)} stops planned — feel free to skip one if you get tired."
        for icon, text in (("🍜", "for a meal — enjoy it while it's hot."), ("☕", "for a break — no need to rush today.")):
            for s in stops:
                if s.get("icon") == icon and s.get("name") and s.get("start"):
                    return f"{s['start']} at {s['name']} {text}"
        return "Take your time and enjoy the day."
    if end is not None and end >= 21 * 60:
        return f"收尾有点晚（{itinerary['end_time']}），回去的路上注意安全，到家说一声。"
    if travel >= 90:
        return f"路上一共要 {travel} 分钟，带上耳机，路上也算旅行的一部分。"
    if len(stops) >= 5:
        return f"这一天排了 {len(stops)} 站，累了就少去一站，不用都打卡。"
    for icon, text in (("🍜", "吃饭，别光顾着拍照，趁热吃。"), ("☕", "坐一会儿，这一天不用赶。")):
        for s in stops:
            if s.get("icon") == icon and s.get("name") and s.get("start"):
                return f"{s['start']} 在{s['name']}{text}"
    return "慢慢走，今天不赶时间。"


def buddy_note(itinerary: dict, *, lang: str = "zh") -> str:
    """返回寄语正文（不带落款；落款由网页按用户选的旅伴加）。"""
    return _weather_line(itinerary.get("weather"), lang=lang) + _moment_line(itinerary, lang=lang)
