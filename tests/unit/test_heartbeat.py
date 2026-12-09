"""SSE 保活：模型长时间不出声时持续发注释行，避免网关 60 秒切断；真实消息的内容与顺序不变。"""

import asyncio

import pytest

from frontend import main


async def _collect(source, interval=0.02):
    return [chunk async for chunk in main.with_heartbeat(source, interval)]


def test_quiet_source_gets_regular_heartbeats_then_the_real_message():
    async def quiet():
        await asyncio.sleep(0.2)
        yield 'data: {"type":"text"}\n\n'
        yield 'data: {"type":"done"}\n\n'

    chunks = asyncio.run(_collect(quiet()))
    beats = [c for c in chunks if c.startswith(":")]
    real = [c for c in chunks if c.startswith("data:")]
    assert len(beats) >= 5  # 0.2 秒 / 0.02 秒，宽松取 5
    assert real == ['data: {"type":"text"}\n\n', 'data: {"type":"done"}\n\n']  # 内容和顺序原样
    assert chunks.index(real[0]) > 0 and chunks[-1] == real[-1]


def test_fast_source_gets_no_heartbeat_noise():
    async def fast():
        for i in range(3):
            yield f"data: {i}\n\n"

    assert asyncio.run(_collect(fast(), interval=1.0)) == ["data: 0\n\n", "data: 1\n\n", "data: 2\n\n"]


def test_heartbeat_line_is_an_sse_comment_the_frontend_ignores():
    """前端按 data: 行解析；以冒号开头的注释行不含 data:，不会被当成消息。"""
    beat = ": heartbeat\n\n"
    assert beat.startswith(":") and not any(line.startswith("data:") for line in beat.split("\n"))


def test_errors_from_the_source_still_propagate():
    async def broken():
        yield "data: 1\n\n"
        raise RuntimeError("boom")

    async def run():
        out = []
        with pytest.raises(RuntimeError, match="boom"):
            async for chunk in main.with_heartbeat(broken(), 0.5):
                out.append(chunk)
        return out

    assert asyncio.run(run()) == ["data: 1\n\n"]


def test_closing_early_closes_the_source_and_leaves_no_task_behind():
    state = {"closed": False}

    async def forever():
        try:
            while True:
                await asyncio.sleep(0.01)
                yield "data: tick\n\n"
        finally:
            state["closed"] = True

    async def run():
        gen = main.with_heartbeat(forever(), 0.5)
        assert (await gen.__anext__()).startswith("data:")
        await gen.aclose()
        await asyncio.sleep(0.05)
        leftover = [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]
        return leftover

    assert asyncio.run(run()) == []
    assert state["closed"] is True


def test_client_disconnect_mid_wait_cancels_the_pending_read():
    state = {"cancelled": False}

    async def slow():
        try:
            await asyncio.sleep(10)
            yield "data: late\n\n"
        except asyncio.CancelledError:
            state["cancelled"] = True
            raise

    async def run():
        gen = main.with_heartbeat(slow(), 0.02)
        assert (await gen.__anext__()) == ": heartbeat\n\n"
        await gen.aclose()
        await asyncio.sleep(0.05)

    asyncio.run(run())
    assert state["cancelled"] is True


def test_heartbeat_interval_is_safely_below_the_gateway_timeout():
    assert 0.05 <= main.HEARTBEAT_SECONDS <= 30  # 网关 60 秒切断，间隔必须远小于它


@pytest.mark.parametrize("raw,expected", [
    ("0", 10.0), ("-5", 10.0), ("999", 10.0), ("abc", 10.0), ("nan", 10.0), ("", 10.0),
    ("5", 5.0), ("0.5", 0.5), ("30", 30.0),
])
def test_bad_interval_setting_falls_back_to_default_without_crashing(monkeypatch, raw, expected):
    monkeypatch.setenv("SSE_HEARTBEAT_SECONDS", raw)
    assert main._heartbeat_seconds() == expected
