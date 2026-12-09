"""品牌图标接线检查：顶栏和各对外页面都用 static/brand 里的图标，改名时不再把它改回首字。"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "frontend" / "static"


def test_brand_files_exist_and_are_small():
    for name in ("mark.svg", "favicon-32.png", "apple-touch-icon.png", "mark-512.png"):
        f = STATIC / "brand" / name
        assert f.is_file() and 0 < f.stat().st_size < 60_000, name
    svg = (STATIC / "brand" / "mark.svg").read_text(encoding="utf-8")
    assert "<script" not in svg and "http://" not in svg.replace("http://www.w3.org/2000/svg", "")
    assert "<text" not in svg  # 图形标志，不含文字（不是首字方块）


def test_public_pages_link_brand_icons():
    for page in ("index.html", "me.html", "wall.html", "compare.html"):
        text = (STATIC / page).read_text(encoding="utf-8")
        assert '/static/brand/mark.svg' in text and '/static/brand/apple-touch-icon.png' in text, page
        assert "🧭" not in text.split("</head>")[0], page
    demo = (STATIC / "making-demo.html").read_text(encoding="utf-8")
    assert "/static/brand/mark.svg" in demo
    main = (ROOT / "frontend" / "main.py").read_text(encoding="utf-8")
    assert main.count("/static/brand/mark.svg") >= 1  # /share 扫码页


def test_header_logo_is_image_and_rename_keeps_it():
    index = (STATIC / "index.html").read_text(encoding="utf-8")
    assert '<img class="logo" src="/static/brand/mark.svg" alt=""' in index
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    brand_fn = js[js.index("function applyBrand"):js.index("function renderSpeed")]
    assert ".logo" not in brand_fn  # 改名只换文字，不重写图标
    assert "data-app-name" in brand_fn
