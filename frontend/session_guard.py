"""8091 单进程内的会话互斥，聊天流和免模型修改共用，防止互相覆盖。"""

from contextlib import asynccontextmanager

from fastapi import HTTPException
from app import storage

_busy: set[tuple[str, str]] = set()
_blocked: dict[tuple[str, str], str] = {}


def assert_session_available(user_id: str, session_id: str, *, allow_blocked=False):
    key = (user_id, session_id)
    if key in _busy:
        raise HTTPException(409, "这份行程正在处理，请等完成后再操作。")
    if not allow_blocked and (key in _blocked or storage.get_replacement_pending(*key)):
        raise HTTPException(409, "上次替换还没核对完成，请先打开餐厅，点「核对刚才的替换」，再继续排行程。",
                            headers={"X-Trip-Conflict": "replacement_pending"})


@asynccontextmanager
async def guard_session(user_id: str, session_id: str, *, allow_blocked=False):
    # 检查和加入之间没有 await；同一事件循环不会同时拿到两份租约。
    assert_session_available(user_id, session_id, allow_blocked=allow_blocked)
    key = (user_id, session_id)
    _busy.add(key)
    try:
        yield
    finally:
        _busy.discard(key)


def block_session(user_id: str, session_id: str):
    _blocked[(user_id, session_id)] = "上次替换还没核对完成，请先打开餐厅，点「核对刚才的替换」，再继续排行程。"


def unblock_session(user_id: str, session_id: str):
    _blocked.pop((user_id, session_id), None)
