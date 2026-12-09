"""网页后台读取智能体会话的公共入口。"""

import os
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
AGENT_URL = os.getenv("AGENT_URL", "http://127.0.0.1:8080").rstrip("/")
APP_NAME = os.getenv("AGENT_APP_NAME", "app")


def agent_http_client(**kwargs) -> httpx.AsyncClient:
    """本机智能体直连，避免系统代理拦截；远程地址保留原代理设置。"""
    if urlsplit(AGENT_URL).hostname in ("127.0.0.1", "localhost"):
        kwargs["trust_env"] = False
    return httpx.AsyncClient(**kwargs)


async def get_session_state(user_id: str, session_id: str) -> dict | None:
    """会话不存在返回 None；连接或响应异常交给调用方处理。"""
    async with agent_http_client(timeout=20) as client:
        resp = await client.get(f"{AGENT_URL}/apps/{APP_NAME}/users/{user_id}/sessions/{session_id}")
    if resp.status_code == 404:
        return None
    resp.raise_for_status()
    return resp.json().get("state") or {}
