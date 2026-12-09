"""类别识别已移到 app/place_categories.py（清单体检也要用同一套规则）；这里保留网页后台原来的导入路径。"""

from app.place_categories import describe, matches, public, typecode  # noqa: F401
