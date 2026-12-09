"""高德连接只走直连；模拟 macOS 系统代理和 HTTP 传输，全程不联网。"""

import asyncio
import json
from unittest.mock import AsyncMock, Mock

import httpx
from httpx import _utils
import pytest

from app.tools import amap


@pytest.fixture
def fake_http(monkeypatch, guide_database):
    monkeypatch.setenv("AMAP_WEB_KEY", "offline-amap-test-key")
    monkeypatch.setattr(amap, "_wait_turn", AsyncMock())
    # 不依赖 HTTP_PROXY：系统代理在没有代理环境变量时也会被 HTTPX 读取。
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "all_proxy", "no_proxy"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(_utils, "getproxies", lambda: {"https": "http://127.0.0.1:9674"})
    direct_requests, proxy_requests = [], []
    behavior = {"handler": lambda request: httpx.Response(200, json={"status": "1", "pois": []})}

    def direct(request):
        direct_requests.append(request)
        return behavior["handler"](request)

    def proxy(request):
        proxy_requests.append(request)
        raise httpx.ConnectError("测试系统代理不可用", request=request)

    # 保留 HTTPX 自己选择直连/代理的逻辑，仅把最终传输替换成内存响应。
    monkeypatch.setattr(httpx.AsyncClient, "_init_transport", lambda self, *a, **kw: httpx.MockTransport(direct))
    monkeypatch.setattr(httpx.AsyncClient, "_init_proxy_transport", lambda self, *a, **kw: httpx.MockTransport(proxy))
    return behavior, direct_requests, proxy_requests


def test_amap_ignores_unavailable_system_proxy(fake_http):
    _, direct, proxy = fake_http

    async def run():
        # 对照：同一个模拟系统代理确实能让默认 HTTPX 客户端失败。
        async with httpx.AsyncClient() as client:
            with pytest.raises(httpx.ConnectError, match="测试系统代理不可用"):
                await client.get(amap.BASE + "/v5/place/text")
        return await amap._get("/v5/place/text", {"keywords": "测试咖啡", "region": "成都"}, ttl=123)

    assert asyncio.run(run()) == {"status": "1", "pois": []}
    assert len(proxy) == 1 and len(direct) == 1
    assert direct[0].url.host == "restapi.amap.com"
    assert direct[0].url.params["region"] == "成都"
    assert direct[0].url.params["key"] == "offline-amap-test-key"


def test_amap_success_is_cached_without_another_request(fake_http, monkeypatch):
    behavior, direct, proxy = fake_http
    response = {"status": "1", "pois": [{"name": "测试地点"}]}
    behavior["handler"] = lambda request: httpx.Response(200, json=response)
    cache_set = Mock(wraps=amap.storage.cache_set)
    monkeypatch.setattr(amap.storage, "cache_set", cache_set)

    async def run():
        first = await amap._get("/v5/place/text", {"keywords": "测试咖啡"}, ttl=123)
        second = await amap._get("/v5/place/text", {"keywords": "测试咖啡"}, ttl=123)
        return first, second

    assert asyncio.run(run()) == (response, response)
    assert len(direct) == 1 and not proxy
    cache_set.assert_called_once()
    assert "offline-amap-test-key" not in cache_set.call_args.args[0]
    assert cache_set.call_args.args[2] == 123


@pytest.mark.parametrize("problem,error", [
    ("http", httpx.HTTPStatusError),
    ("amap", amap.AmapError),
    ("connection", httpx.ConnectError),
    ("json", json.JSONDecodeError),
])
def test_amap_preserves_errors_without_caching_them(fake_http, monkeypatch, problem, error):
    behavior, direct, proxy = fake_http

    def respond(request):
        if problem == "http":
            return httpx.Response(503)
        if problem == "amap":
            return httpx.Response(200, json={"status": "0", "info": "INVALID_USER_KEY", "infocode": "10001"})
        if problem == "json":
            return httpx.Response(200, text="<html>")
        raise httpx.ConnectError("测试直连异常", request=request)

    behavior["handler"] = respond
    cache_set = Mock()
    monkeypatch.setattr(amap.storage, "cache_set", cache_set)
    with pytest.raises(error):
        asyncio.run(amap._get("/v5/place/text", {"keywords": "测试咖啡"}, ttl=123))
    assert len(direct) == 1 and not proxy
    cache_set.assert_not_called()


@pytest.mark.parametrize("payload", [None, [], 7, "不是对象"])
def test_amap_rejects_non_object_json_without_caching(fake_http, monkeypatch, payload):
    behavior, direct, proxy = fake_http
    behavior["handler"] = lambda request: httpx.Response(200, content=json.dumps(payload))
    cache_set = Mock()
    monkeypatch.setattr(amap.storage, "cache_set", cache_set)
    with pytest.raises(amap.AmapError, match="格式"):
        asyncio.run(amap._get("/v3/geocode/regeo", {"location": "121.302174,31.185598"}, ttl=123))
    assert len(direct) == 1 and not proxy
    cache_set.assert_not_called()


@pytest.mark.parametrize("payload", [None, []])
def test_regeo_non_object_json_uses_coordinate_fallback(fake_http, payload):
    """保留真实 _get 到 resolve_place 的错误链，不能只在测试里替它抛 AmapError。"""
    behavior, direct, proxy = fake_http

    def respond(request):
        if request.url.path == "/v3/geocode/regeo":
            return httpx.Response(200, content=json.dumps(payload))
        assert request.url.path == "/v3/geocode/geo"
        assert request.url.params["address"] == "上海"
        return httpx.Response(200, json={"status": "1", "geocodes": [{
            "location": "121.47,31.23", "citycode": "021",
        }]})

    behavior["handler"] = respond
    coordinate = "121.302174,31.185598"
    assert asyncio.run(amap.resolve_place(coordinate)) == {
        "name": coordinate, "location": coordinate, "citycode": "021",
    }
    assert [request.url.path for request in direct] == ["/v3/geocode/regeo", "/v3/geocode/geo"]
    assert not proxy
