"""完全相同的在途高德请求共用成功缓存；取消和失败不留下锁。"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from app.tools import amap


@pytest.fixture
def transport(monkeypatch, guide_database):
    monkeypatch.setenv("AMAP_WEB_KEY", "offline-amap-test-key")
    monkeypatch.setattr(amap, "_wait_turn", AsyncMock())
    state = SimpleNamespace(calls=[], handler=None)
    cache_set = Mock(wraps=amap.storage.cache_set)
    monkeypatch.setattr(amap.storage, "cache_set", cache_set)
    state.cache_set = cache_set

    async def respond(request):
        state.calls.append(request)
        if state.handler:
            return await state.handler(request)
        await asyncio.sleep(0)
        return httpx.Response(200, json={"status": "1", "pois": []})

    monkeypatch.setattr(httpx.AsyncClient, "_init_transport", lambda self, *a, **kw: httpx.MockTransport(respond))
    yield state
    # 未加锁的旧版本也能先跑行为对照；新实现必须在结束后清干净。
    assert not getattr(amap, "_request_locks", {})


async def get(keywords="测试地点", **params):
    return await amap._get("/v5/place/text", {"keywords": keywords, **params}, ttl=123)


def test_concurrent_same_request_only_sends_once_and_keeps_ttl(transport):
    async def run():
        tasks = [asyncio.create_task(get()) for _ in range(3)]
        return await asyncio.gather(*tasks)

    results = asyncio.run(run())
    assert results == [{"status": "1", "pois": []}] * 3
    assert len(transport.calls) == 1
    transport.cache_set.assert_called_once()
    assert transport.cache_set.call_args.args[2] == 123
    assert "offline-amap-test-key" not in transport.cache_set.call_args.args[0]


@pytest.mark.parametrize("difference", [
    {"keywords": "另一类地点"}, {"region": "上海"}, {"radius": 1000},
    {"page_size": 10}, {"location": "121.47,31.23"},
])
def test_different_parameters_do_not_share_a_request(transport, difference):
    async def run():
        both_entered = asyncio.Event()

        async def handler(request):
            if len(transport.calls) == 2:
                both_entered.set()
            # 不同参数都应直接发出，不能被一个全局锁串起来。
            await asyncio.wait_for(both_entered.wait(), timeout=1)
            return httpx.Response(200, json={"status": "1", "pois": []})

        transport.handler = handler
        return await asyncio.gather(get(), get(**difference))

    assert len(asyncio.run(run())) == 2
    assert len(transport.calls) == 2


def test_parameter_order_does_not_make_a_second_request(transport):
    async def run():
        return await asyncio.gather(
            amap._get("/v5/place/text", {"keywords": "测试", "region": "上海"}, 123),
            amap._get("/v5/place/text", {"region": "上海", "keywords": "测试"}, 123),
        )

    assert len(asyncio.run(run())) == 2
    assert len(transport.calls) == 1


def test_failed_owner_is_not_cached_and_waiter_can_retry(transport):
    async def handler(request):
        first = len(transport.calls) == 1
        await asyncio.sleep(0)
        if first:
            raise httpx.ConnectError("离线模拟失败", request=request)
        return httpx.Response(200, json={"status": "1", "pois": []})

    transport.handler = handler

    async def run():
        results = await asyncio.gather(get(), get(), return_exceptions=True)
        await get()  # 等待者拿到的成功结果才会留下缓存。
        return results

    results = asyncio.run(run())
    assert isinstance(results[0], httpx.ConnectError)
    assert results[1] == {"status": "1", "pois": []}
    assert len(transport.calls) == 2
    transport.cache_set.assert_called_once()


def test_cancel_waiter_leaves_owner_and_other_waiter_running(transport):
    async def run():
        entered, release = asyncio.Event(), asyncio.Event()

        async def handler(request):
            entered.set()
            await release.wait()
            return httpx.Response(200, json={"status": "1", "pois": []})

        transport.handler = handler
        owner = asyncio.create_task(get())
        await entered.wait()
        cancelled = asyncio.create_task(get())
        survivor = asyncio.create_task(get())
        await asyncio.sleep(0)
        cancelled.cancel()
        with pytest.raises(asyncio.CancelledError):
            await cancelled
        assert not owner.done() and not survivor.done()
        release.set()
        await asyncio.gather(owner, survivor)

    asyncio.run(run())
    assert len(transport.calls) == 1


def test_cancel_owner_allows_waiter_to_send_and_fill_cache(transport):
    async def run():
        entered = asyncio.Event()

        async def handler(request):
            if len(transport.calls) == 1:
                entered.set()
                await asyncio.Event().wait()
            return httpx.Response(200, json={"status": "1", "pois": []})

        transport.handler = handler
        owner = asyncio.create_task(get())
        await entered.wait()
        waiter = asyncio.create_task(get())
        await asyncio.sleep(0)
        owner.cancel()
        with pytest.raises(asyncio.CancelledError):
            await owner
        assert await waiter == {"status": "1", "pois": []}
        await get()

    asyncio.run(run())
    assert len(transport.calls) == 2
    transport.cache_set.assert_called_once()


def test_cancelling_every_caller_leaves_no_record_or_background_request(transport):
    async def run():
        entered = asyncio.Event()
        cancelled_requests = []

        async def handler(request):
            entered.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled_requests.append(request)

        transport.handler = handler
        tasks = [asyncio.create_task(get()) for _ in range(3)]
        await entered.wait()
        await asyncio.sleep(0)
        for task in tasks:
            task.cancel()
        results = await asyncio.gather(*tasks, return_exceptions=True)
        assert all(isinstance(result, asyncio.CancelledError) for result in results)
        assert len(cancelled_requests) == 1
        assert not getattr(amap, "_request_locks", {})
        transport.handler = None
        assert await get() == {"status": "1", "pois": []}

    asyncio.run(run())
    assert len(transport.calls) == 2
    transport.cache_set.assert_called_once()


def test_new_event_loop_after_failure_does_not_reuse_a_bound_lock(transport):
    async def fail(request):
        await asyncio.sleep(0)
        raise httpx.ConnectError("离线模拟失败", request=request)

    transport.handler = fail

    async def run_pair():
        return await asyncio.gather(get(), get(), return_exceptions=True)

    assert all(isinstance(value, httpx.ConnectError) for value in asyncio.run(run_pair()))
    assert not getattr(amap, "_request_locks", {})
    transport.handler = None
    assert asyncio.run(run_pair()) == [{"status": "1", "pois": []}] * 2
    assert len(transport.calls) == 3


def test_qps_retry_limit_is_unchanged(transport, monkeypatch):
    async def handler(request):
        return httpx.Response(200, json={"status": "0", "info": "QPS", "infocode": "10019"})

    transport.handler = handler
    sleeps = AsyncMock()
    monkeypatch.setattr(amap.asyncio, "sleep", sleeps)
    with pytest.raises(amap.AmapError):
        asyncio.run(get())
    assert len(transport.calls) == 4
    assert [call.args[0] for call in sleeps.await_args_list] == pytest.approx([0.4, 0.8, 1.2])
    transport.cache_set.assert_not_called()
