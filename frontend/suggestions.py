"""游客可投递私密建议，读取仅供项目主人在本机完成。"""

from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app import storage
from app.textsafe import clean_text

router = APIRouter()


class SuggestionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    submission_id: str = Field(pattern=r"^[A-Za-z0-9_-]{16,80}$")
    category: Literal["功能建议", "遇到问题", "其它"] = "功能建议"
    body: str = Field(min_length=2, max_length=2000)


@router.post("/api/suggestions")
async def submit_suggestion(payload: SuggestionIn, request: Request):
    # 延迟引用避免主路由加载时形成循环；限额只记内存，不保存 IP/会话到建议表。
    from frontend.main import _check_quota

    try:
        body = clean_text(payload.body, min_len=2, max_len=2000, field="建议", private=True)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    existing = storage.get_suggestion(payload.submission_id)
    if existing:
        if (existing["category"], existing["body"]) != (payload.category, body):
            raise HTTPException(409, "这份建议已提交过，请重新打开建议箱再写一份")
    else:
        _check_quota(request, "suggestion", 50)
        try:
            storage.save_suggestion(payload.submission_id, payload.category, body)
        except ValueError as error:
            raise HTTPException(409, str(error)) from error
    return JSONResponse({"ok": True, "message": "建议已收到，仅项目维护者可查看。"}, headers={"Cache-Control": "no-store"})
