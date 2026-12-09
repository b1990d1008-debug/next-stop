"""顺路窄带的几何计算（不联网）。"""

from app.tools.along import _corridor, _dist_to_route, _simplify


def test_corridor_is_closed_and_wraps_route():
    route = [(0.0, 0.0), (100.0, 0.0), (200.0, 0.0)]
    ring = _corridor(route, 50)
    assert ring[0] == ring[-1]
    ys = [y for _, y in ring]
    assert max(ys) == 50 and min(ys) == -50


def test_distance_to_route():
    route = [(0.0, 0.0), (100.0, 0.0)]
    assert _dist_to_route((50.0, 30.0), route) == 30
    assert round(_dist_to_route((130.0, 40.0), route)) == 50


def test_simplify_keeps_ends_and_limits_points():
    pts = [(float(i * 30), 0.0) for i in range(100)]
    s = _simplify(pts, max_points=10)
    assert len(s) == 10 and s[0] == pts[0] and s[-1] == pts[-1]
