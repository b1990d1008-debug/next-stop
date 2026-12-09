"""短文字输入边界，不使用网络或模型。"""

import pytest

from app import textsafe


def test_cleanup():
    assert textsafe.clean_text("  城市  散步 \u200b\ufeff\x00\x7f", max_len=10) == "城市 散步"
    assert textsafe.clean_text("<上海>", max_len=2) == "上海"
    assert textsafe.clean_text("上海", max_len=2) == "上海"
    with pytest.raises(ValueError, match="太短"):
        textsafe.clean_text("\u200b\x00<>", max_len=10, min_len=1)


@pytest.mark.parametrize("value", [None, 123, []])
def test_type(value):
    with pytest.raises(ValueError, match="称呼格式不对"):
        textsafe.clean_text(value, max_len=12, field="称呼")


def test_length():
    assert textsafe.clean_text("好玩", min_len=2, max_len=2) == "好玩"
    assert textsafe.clean_text("", max_len=2) == ""
    with pytest.raises(ValueError, match="太短"):
        textsafe.clean_text("好", min_len=2, max_len=2)
    with pytest.raises(ValueError, match="最多 2 个字"):
        textsafe.clean_text("真好玩", max_len=2)


@pytest.mark.parametrize("value", ["HTTPS://a", "www.a", "a.COM", "a.cn", "a.net", "1234567", "1-2-3-4-5-6-7", "1 2 3 4 5 6 7", "微信", "VX", "v信", "WEIXIN", "WeChat", "QQ", "加我", "私聊", "扫码", "二维码", "电话", "手机号"])
def test_contact(value):
    with pytest.raises(ValueError, match="不能留联系方式或链接"):
        textsafe.clean_text(value, max_len=60)
    assert textsafe.clean_text("第123456站", max_len=60) == "第123456站"


def test_blocklist(tmp_path, monkeypatch):
    path = tmp_path / "blocklist.txt"
    monkeypatch.setattr(textsafe, "BLOCKLIST", path)
    assert textsafe.clean_text("词条", max_len=10) == "词条"
    path.write_text("# 注释\n\n词条\n", encoding="utf-8")
    assert textsafe.clean_text("注释", max_len=10) == "注释"
    with pytest.raises(ValueError, match="有不合适的词"):
        textsafe.clean_text("包含词条", max_len=10)
