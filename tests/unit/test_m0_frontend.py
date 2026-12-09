"""网页基础接口使用本地测试客户端，不调用模型。"""

import asyncio
from datetime import datetime, timedelta
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from starlette.requests import Request

from frontend import agent_client, main


def test_pages_and_qr(monkeypatch):
    monkeypatch.setattr(main, "_public_url", lambda request: "https://example.test")
    with TestClient(main.app) as client:
        for path in ("/", "/g/test", "/p/test", "/static/app.js", "/static/app.css"):
            r = client.get(path)
            assert r.status_code == 200 and r.headers["cache-control"] == "no-cache"
        for path in ("/", "/g/ge-bund-night", "/p/test"):
            r = client.get("/api/qr", params={"path": path})
            assert r.status_code == 200 and r.headers["content-type"] == "image/svg+xml"
            assert 'xmlns="http://www.w3.org/2000/svg"' in r.text
            svg = ElementTree.fromstring(r.content)
            assert svg.tag == "{http://www.w3.org/2000/svg}svg"
            assert svg.find("{http://www.w3.org/2000/svg}path") is not None
        assert client.get("/api/qr", params={"path": "https://evil.com"}).status_code == 400


def test_quota(monkeypatch):
    monkeypatch.setattr(main, "_quotas", {})
    monkeypatch.setattr(main, "_quota_date", "")
    request = Request({"type": "http", "headers": [], "client": ("test", 123)})
    main._check_quota(request, "guide", 1)
    with pytest.raises(HTTPException) as caught:
        main._check_quota(request, "guide", 1)
    assert caught.value.status_code == 429
    main._check_quota(request, "postcard", 1)
    main._quota_date = (datetime.now(ZoneInfo("Asia/Shanghai")) - timedelta(days=1)).date().isoformat()
    main._check_quota(request, "guide", 1)


@pytest.mark.parametrize("status,payload,expected", [(200,{"state":{"itinerary":{}}},{"itinerary":{}}), (200,{},{}), (404,{},None), (500,{},"error")])
def test_agent_client(monkeypatch, status, payload, expected):
    real_client = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: httpx.Response(status, json=payload))
    monkeypatch.setattr(agent_client.httpx, "AsyncClient", lambda **kwargs: real_client(transport=transport))
    if expected == "error":
        with pytest.raises(httpx.HTTPError):
            asyncio.run(agent_client.get_session_state("tester", "session"))
    else:
        assert asyncio.run(agent_client.get_session_state("tester", "session")) == expected


@pytest.mark.parametrize("url,expected", [
    ("http://127.0.0.1:8080", False),
    ("http://localhost:8080", False),
    ("https://agent.example.test", True),
    ("https://localhost.example.test", True),
])
def test_agent_proxy_only_bypassed_for_localhost(monkeypatch, url, expected):
    monkeypatch.setattr(agent_client, "AGENT_URL", url)
    monkeypatch.setattr(agent_client.httpx, "AsyncClient", lambda **kwargs: kwargs)
    options = agent_client.agent_http_client(timeout=20)
    assert options.get("trust_env", True) is expected
    assert options["timeout"] == 20
