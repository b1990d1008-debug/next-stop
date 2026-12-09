"""魔搭创空间把网页放进 iframe；浏览器拦截第三方存储时，业务脚本不能因此整体中断。离线检查页面接入方式。"""
from pathlib import Path

STATIC = Path(__file__).resolve().parents[2] / "frontend/static"
SAFE = '<script src="/static/safe-storage.js"></script>'


def test_pages_that_read_storage_load_the_guard_before_any_other_script():
    for name in ("index.html", "me.html"):
        page = (STATIC / name).read_text(encoding="utf-8")
        assert page.count(SAFE) == 1, name
        head_end = page.index("</head>")
        assert page.index(SAFE) < head_end, name  # 放在 head 里，早于 body 末尾的所有业务脚本
        first_other_script = page.find("<script", page.index(SAFE) + len(SAFE))
        assert first_other_script == -1 or first_other_script > head_end, name


def test_guard_only_replaces_storage_that_actually_fails():
    script = (STATIC / "safe-storage.js").read_text(encoding="utf-8")
    assert "__tg_probe__" in script and "continue;" in script  # 先探测，能用就不动
    assert "localStorage" in script and "sessionStorage" in script
    assert "fetch(" not in script and "XMLHttpRequest" not in script  # 只管存储，不发请求
