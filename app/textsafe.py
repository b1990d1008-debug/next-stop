"""用户文字统一清洗；公开短文字额外限制联系方式和链接。"""

import re
from pathlib import Path

BLOCKLIST = Path(__file__).resolve().parent.parent / "seed" / "blocklist.txt"


def clean_text(text: str, *, max_len: int, min_len: int = 0, field: str = "内容", private: bool = False) -> str:
    """清洗并检查用户输入的短文字，不合格时给出中文原因。"""
    if not isinstance(text, str):
        raise ValueError(f"{field}格式不对")
    text = re.sub(r"[\x00-\x1f\x7f\u200b-\u200f\ufeff]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = text.replace("<", "").replace(">", "")
    if len(text) < min_len:
        raise ValueError(f"{field}太短了")
    if len(text) > max_len:
        raise ValueError(f"{field}最多 {max_len} 个字")
    # 私密建议需要描述“微信/二维码没反应”等问题；公开内容仍沿用联系方式保护。
    if not private and re.search(
        r"https?://|www\.|\.com|\.cn|\.net|(\d[\s-]?){7,}|"
        r"微信|vx|v信|weixin|wechat|qq|加我|私聊|扫码|二维码|电话|手机号",
        text, re.IGNORECASE,
    ):
        raise ValueError(f"{field}里不能留联系方式或链接")
    if BLOCKLIST.exists():
        words = [line.strip() for line in BLOCKLIST.read_text(encoding="utf-8").splitlines()]
        if any(word in text for word in words if word and not word.startswith("#")):
            raise ValueError(f"{field}里有不合适的词")
    return text
