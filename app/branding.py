"""产品名集中在这里。改名只要在 .env 里写一行 APP_NAME=新名字，再重启两个服务。

注意：这里的 APP_NAME 是给人看的产品名；frontend/agent_client.py 里那个同名常量是
ADK 的应用代号（环境变量 AGENT_APP_NAME，默认 "app"），两者不是一回事。
"""

import os

DEFAULT_NAME = "下一站"
DEFAULT_TAGLINE = "说一句话，几秒看懂行程"


def app_name() -> str:
    return os.getenv("APP_NAME", "").strip() or DEFAULT_NAME


def app_tagline() -> str:
    return os.getenv("APP_TAGLINE", "").strip() or DEFAULT_TAGLINE
