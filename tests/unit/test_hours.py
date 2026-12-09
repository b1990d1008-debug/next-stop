"""营业时间解析和冲突检查（不联网）。"""

from app.tools.itinerary import _check_hours, _to_min, parse_week_hours


def test_split_weekdays_and_weekend():
    w = parse_week_hours("周一至周五 11:00-14:00,17:00-21:30；周六至周日 11:00-21:30")
    assert w[0] == [(660, 840), (1020, 1290)]
    assert w[5] == [(660, 1290)]


def test_closed_on_monday():
    w = parse_week_hours("周二至周日 10:00-18:00")
    assert 0 not in w and w[1] == [(600, 1080)]


def test_overnight_and_24h():
    assert parse_week_hours("19:00-次日02:00")[3] == [(1140, 1560)]
    assert parse_week_hours("24小时营业")[6] == [(0, 1440)]


def test_unreadable_returns_none():
    assert parse_week_hours("") is None
    assert parse_week_hours("以门店公告为准") is None


def test_conflicts():
    weekday = parse_week_hours("周一至周五 11:00-14:00,17:00-21:30")[0]
    assert _check_hours(weekday, _to_min("15:00"), _to_min("16:00")) == "17:00 才开门"
    assert _check_hours(weekday, _to_min("13:30"), _to_min("15:00")) == "14:00 关门，待不到 15:00"
    assert _check_hours(weekday, _to_min("18:00"), _to_min("19:30")) == ""
    assert _check_hours([], 600, 700) == "那天不营业"
    assert _check_hours(None, 600, 700) == ""


def test_en_dash_hours():
    w = parse_week_hours("全年 周一, 周三–周日 10:00–18:00开放 最晚进入17:00；全年 周二 全天不开放")
    assert 1 not in w
    assert w[2] == [(600, 1080)]
