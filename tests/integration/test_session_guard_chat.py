"""聊天与选店共用会话锁：只用临时库、ASGI 和模拟上游流。"""

import asyncio
from contextlib import asynccontextmanager
import json

import httpx
import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app import storage
from frontend import main, session_guard


USER = "guard-chat-user"
SESSION = "guard-chat-session"


def payload(session_id=SESSION, user_id=USER):
    return {"user_id": user_id, "session_id": session_id, "message": "请继续", "speed": "fine"}


def messages(response):
    return [json.loads(line[5:]) for line in response.text.splitlines() if line.startswith("data:")]


@pytest.fixture
def guarded_agent(monkeypatch, guide_database):
    # 每个用例只清理自己替换的内存容器，不影响其它测试的状态。
    monkeypatch.setattr(session_guard, "_busy", set())
    monkeypatch.setattr(session_guard, "_blocked", {})
    monkeypatch.setattr(main, "_check_rate", lambda request, user_id="": None)
    state = {"requests": [], "held_at_open": [], "hold": set(), "mode": "normal",
             "entered": asyncio.Event(), "release": asyncio.Event(), "closed": asyncio.Event()}

    class ControlledEvents(httpx.AsyncByteStream):
        def __init__(self, owner):
            self.owner = owner

        async def __aiter__(self):
            yield b'data: {"content":{"parts":[{"text":"ready"}]}}\n\n'
            state["entered"].set()
            if self.owner in state["hold"]:
                await state["release"].wait()
            if state["mode"] == "read":
                raise httpx.ReadError("模拟读流失败")
            yield b'data: {"content":{"parts":[{"text":"finished"}]}}\n\n'

        async def aclose(self):
            state["closed"].set()

    def upstream(request):
        data = json.loads(request.content)
        owner = (data["userId"], data["sessionId"])
        state["requests"].append(owner)
        state["held_at_open"].append(owner in session_guard._busy)
        if state["mode"] == "connect":
            raise httpx.ConnectError("模拟连接失败", request=request)
        if state["mode"] == "http":
            return httpx.Response(503, json={})
        if state["mode"] == "lost":
            return httpx.Response(404, json={})
        return httpx.Response(200, stream=ControlledEvents(owner))

    @asynccontextmanager
    async def fake_agent_client(**kwargs):
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream), trust_env=False) as client:
            yield client

    monkeypatch.setattr(main, "agent_http_client", fake_agent_client)
    return state


def client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://offline.test", trust_env=False)


@pytest.mark.asyncio
async def test_chat_rejects_existing_replacement_lock_before_upstream(guarded_agent):
    async with session_guard.guard_session(USER, SESSION):
        async with client() as web:
            response = await web.post("/api/chat", json=payload())
        assert response.status_code == 409
        assert "正在处理" in response.json()["detail"]
        assert guarded_agent["requests"] == []
    session_guard.assert_session_available(USER, SESSION)


@pytest.mark.asyncio
async def test_persisted_pending_journal_blocks_chat_without_memory_flags(guarded_agent):
    storage.save_replacement_pending(USER, SESSION, {"token": "pending-test", "proposal": {"pending": True}})
    assert not session_guard._blocked and not session_guard._busy
    async with client() as web:
        response = await web.post("/api/chat", json=payload())
    assert response.status_code == 409
    assert "核对刚才的替换" in response.json()["detail"]
    assert guarded_agent["requests"] == []
    assert storage.get_replacement_pending(USER, SESSION)["token"] == "pending-test"


@pytest.mark.asyncio
async def test_chat_keeps_lock_for_entire_paused_sse_and_releases_normally(guarded_agent):
    guarded_agent["hold"].add((USER, SESSION))
    async with client() as web:
        task = asyncio.create_task(web.post("/api/chat", json=payload()))
        try:
            await asyncio.wait_for(guarded_agent["entered"].wait(), 2)
            assert not task.done()
            assert guarded_agent["held_at_open"] == [True]
            with pytest.raises(HTTPException) as error:
                async with session_guard.guard_session(USER, SESSION):
                    pytest.fail("流还没完，替换不应该拿到锁")
            assert error.value.status_code == 409
            second = await web.post("/api/chat", json=payload())
            assert second.status_code == 409
            assert guarded_agent["requests"] == [(USER, SESSION)]
            guarded_agent["release"].set()
            response = await asyncio.wait_for(task, 2)
            assert response.status_code == 200
            assert messages(response)[-1]["type"] == "done"
        finally:
            if not task.done():
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
    assert guarded_agent["closed"].is_set()
    assert not session_guard._busy
    async with session_guard.guard_session(USER, SESSION):
        pass


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["http", "connect", "read", "lost"])
async def test_chat_releases_lease_after_upstream_failure(guarded_agent, mode):
    guarded_agent["mode"] = mode
    async with client() as web:
        response = await web.post("/api/chat", json=payload())
    assert response.status_code == 200
    assert guarded_agent["held_at_open"] == [True]
    result = messages(response)
    if mode == "lost":
        assert result == [{"type": "session_lost"}]
    else:
        assert any(event["type"] == "error" for event in result)
        assert result[-1]["type"] == "done" and result[-1]["ok"] is False
    assert not session_guard._busy
    async with session_guard.guard_session(USER, SESSION):
        pass


@pytest.mark.asyncio
async def test_cancelling_inflight_response_closes_upstream_and_releases_lock(guarded_agent):
    guarded_agent["hold"].add((USER, SESSION))
    async with client() as web:
        task = asyncio.create_task(web.post("/api/chat", json=payload()))
        await asyncio.wait_for(guarded_agent["entered"].wait(), 2)
        assert (USER, SESSION) in session_guard._busy
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert guarded_agent["closed"].is_set()
    assert not session_guard._busy
    async with session_guard.guard_session(USER, SESSION):
        pass


@pytest.mark.asyncio
@pytest.mark.parametrize("other", [(USER, "another-session"), ("another-user", SESSION)])
async def test_busy_session_does_not_block_distinct_session_owner(guarded_agent, other):
    guarded_agent["hold"].add((USER, SESSION))
    async with client() as web:
        task = asyncio.create_task(web.post("/api/chat", json=payload()))
        try:
            await asyncio.wait_for(guarded_agent["entered"].wait(), 2)
            response = await web.post("/api/chat", json=payload(session_id=other[1], user_id=other[0]))
            assert response.status_code == 200 and messages(response)[-1]["type"] == "done"
            assert (USER, SESSION) in session_guard._busy and other not in session_guard._busy
            assert guarded_agent["requests"] == [(USER, SESSION), other]
        finally:
            guarded_agent["release"].set()
            await asyncio.wait_for(task, 2)
    assert not session_guard._busy


@pytest.mark.asyncio
async def test_pending_journal_only_blocks_its_own_session(guarded_agent):
    storage.save_replacement_pending(USER, SESSION, {"token": "pending-test", "proposal": {}})
    async with client() as web:
        response = await web.post("/api/chat", json=payload(session_id="another-session"))
    assert response.status_code == 200 and messages(response)[-1]["type"] == "done"
    assert guarded_agent["requests"] == [(USER, "another-session")]
    assert storage.get_replacement_pending(USER, SESSION)


@pytest.mark.asyncio
async def test_race_between_response_creation_and_stream_consumption_does_not_call_agent(guarded_agent):
    request = Request({"type": "http", "method": "POST", "path": "/api/chat", "headers": []})
    response = await main.chat(main.ChatIn(**payload()), request)
    async with session_guard.guard_session(USER, SESSION):
        chunks = [chunk async for chunk in response.body_iterator]
        assert (USER, SESSION) in session_guard._busy
        result = [json.loads(line[5:]) for line in "".join(chunks).splitlines() if line.startswith("data:")]
        assert result[0]["type"] == "error" and result[0]["retry"] is False
        assert result[-1] == {"type": "done", "ok": False}
        assert guarded_agent["requests"] == []
    assert not session_guard._busy
