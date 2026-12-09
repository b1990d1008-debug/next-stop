"""旅行管家的网页（谷歌手册第 9 步：FastAPI 代理 + 网页）。

浏览器只和这个代理说话（同一个网址，没有跨域问题）；代理再去调智能体服务器（ADK 的 API）。
- 本机：智能体服务器是 http://127.0.0.1:8080（agents-cli playground 或 uvicorn app.fast_api_app:app）
- 以后部署到谷歌云：把 AGENT_URL 换成线上智能体的地址

启动（在项目根目录）：
    uv run uvicorn frontend.main:app --host 127.0.0.1 --port 8091
"""

import asyncio
import html
import json
import logging
import os
import re
import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator
from datetime import date, datetime
from io import BytesIO
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

import httpx
import segno
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictBool

from app import storage
from app.branding import app_name, app_tagline
from app.calendar_export import build_ics, validate_full_day
from app.footprint import footprint_stats, make_trip, sample_trips, trip_card
from app.guides import (TAGS, guide_card, guide_public, make_guide, postcard_place,
                        postcard_public, postcard_wall)
from app.ids import new_id
from app.speeds import LABELS, default_speed, normalize_speed, speed_models
from app.textsafe import clean_text
from frontend.agent_client import AGENT_URL, APP_NAME, agent_http_client, get_session_state
from frontend.runmeter import RunMeter
from frontend.making import tool_result
from frontend.alternatives import router as alternatives_router
from frontend.alternatives import edit_scope, edit_proposal
from frontend.suggestions import router as suggestions_router
from frontend.session_guard import assert_session_available, guard_session

HERE = Path(__file__).resolve().parent
load_dotenv(HERE.parent / ".env")

SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{4,64}$")

# 工具名 → 网页上显示"正在做什么"
TOOL_STATUS = {
    "use_guide": "照着攻略重新算时间",
    "check_plan": "体检你的清单",
    "get_current_time": "看看今天几号",
    "update_trip_request": "记下你的需求",
    "get_weather": "查天气",
    "search_places": "在高德上找地方",
    "find_events": "翻活动库",
    "save_itinerary": "排时间表、算路线",
    "propose_stop_edit": "准备这一站的修改预览",
    "plan_route": "算路线",
    "find_along_route": "找顺路的店",
    "remember_preferences": "记住你的偏好",
    "forget_preferences": "忘掉你的偏好",
}
TOOL_STATUS_EN = {
    "use_guide": "rebuilding schedule from guide",
    "check_plan": "checking your list",
    "get_current_time": "checking today's date",
    "update_trip_request": "noting your preferences",
    "get_weather": "checking weather",
    "search_places": "searching places on Amap",
    "find_events": "checking events",
    "save_itinerary": "building schedule & routes",
    "propose_stop_edit": "preparing stop edit preview",
    "plan_route": "calculating routes",
    "find_along_route": "finding spots along the route",
    "remember_preferences": "saving your preferences",
    "forget_preferences": "clearing your preferences",
}

app = FastAPI(title=app_name())
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
app.include_router(alternatives_router)
app.include_router(suggestions_router)


@app.middleware("http")
async def no_cache_pages(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path in ("/", "/me", "/wall", "/compare") or path.startswith(("/g/", "/p/", "/static/")):
        response.headers["Cache-Control"] = "no-cache"
    return response

# ---------- 防滥用：分享到公网后，限制每个人、每天的用量（保护 DeepSeek 余额和高德额度） ----------
LIMITS = {
    "per_minute": int(os.getenv("LIMIT_PER_MINUTE", "6")),  # 每个人每分钟最多发几条
    "per_day": int(os.getenv("LIMIT_PER_DAY", "60")),  # 每个人每天最多发几条
    "all_per_day": int(os.getenv("LIMIT_ALL_PER_DAY", "1500")),  # 所有人加起来每天最多几条
}

# 各类操作每个来源每天最多几次。都按来源 IP 算：现场很多手机连同一个 WiFi 时会共用一个来源，
# 很快就用完了——比赛那天在 .env 里把这几个数调大（变量名见 .env.example）。
DEFAULT_QUOTAS = {"guide": 5, "postcard": 10, "claim": 5, "ics": 30}
_QUOTA_ENV = {"guide": "LIMIT_GUIDES_PER_DAY", "postcard": "LIMIT_POSTCARDS_PER_DAY",
              "claim": "LIMIT_CLAIMS_PER_DAY", "ics": "LIMIT_CALENDAR_PER_DAY"}


def _quota_from_env(bucket: str) -> int:
    """读 .env 里的限额；没写、写错了（不是数字、小于 1）就用默认值，不能因为手滑让网页起不来。"""
    try:
        value = int(os.getenv(_QUOTA_ENV[bucket], "").strip() or DEFAULT_QUOTAS[bucket])
    except ValueError:
        return DEFAULT_QUOTAS[bucket]
    return value if value >= 1 else DEFAULT_QUOTAS[bucket]


QUOTAS = {bucket: _quota_from_env(bucket) for bucket in DEFAULT_QUOTAS}
_hits: dict[str, deque] = defaultdict(deque)
_day = {"date": "", "count": 0}
_quota_date = ""
_quotas: dict[tuple[str, str], int] = {}


def _check_quota(request: Request, bucket: str, per_day: int) -> None:
    """各类发布操作分别计数，按上海日期跨天清零。"""
    global _quota_date
    today = datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
    if _quota_date != today:
        _quotas.clear()
        _quota_date = today
    key = (_client_key(request), bucket)
    if _quotas.get(key, 0) >= per_day:
        raise HTTPException(429, "今天这个操作次数用完了，明天再来吧")
    _quotas[key] = _quotas.get(key, 0) + 1


def _client_ip(request: Request) -> str:
    # 经过 Cloudflare 隧道时，真实 IP 在 CF-Connecting-IP 里
    return (
        request.headers.get("cf-connecting-ip")
        or (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
        or (request.client.host if request.client else "unknown")
    )


def _client_key(request: Request) -> str:
    return _client_ip(request)


# 魔搭等平台网关背后，所有访客的来源 IP 都一样（线上日志里 36 次请求全是 21.0.0.1），
# 只按 IP 计数就变成全站共用一个额度，几个人连续问会互相挤占。
# 做法是两层都要过：
#   1. 个人桶：按浏览器编号，每人各自的每分钟/每天额度；
#   2. IP 总桶：按来源 IP，额度 = 个人额度 × 这个 IP 近 10 分钟见过的不同编号数（最多 SHARED_IP_CAP 倍）。
# 单人只有 1 个编号时总桶等于原来的额度，行为不变；一个人伪造很多编号，个人桶不受影响，
# 但总桶会随编号数放宽，上限 SHARED_IP_CAP 倍，所以最多放大到有限倍数，不能无限绕过。
SHARED_IP_WINDOW = 600
SHARED_IP_CAP = 8
_ip_users: dict[str, dict[str, float]] = defaultdict(dict)


def _ip_user_count(ip: str, user_id: str, now: float) -> int:
    seen = _ip_users[ip]
    for key in [k for k, t in seen.items() if now - t > SHARED_IP_WINDOW]:
        del seen[key]
    if user_id:
        seen[user_id] = now
    if len(_ip_users) > 5000:  # 长期运行时清掉已经没有人的来源，防止无限增长
        for key in [k for k, v in _ip_users.items() if not v]:
            del _ip_users[key]
    return max(1, min(len(seen), SHARED_IP_CAP))


def _over_limit(q: deque, now: float, factor: int) -> HTTPException | None:
    if len(q) >= LIMITS["per_day"] * factor:
        return HTTPException(429, "你今天已经问了很多次啦，明天再来吧")
    if sum(1 for t in q if now - t < 60) >= LIMITS["per_minute"] * factor:
        return HTTPException(429, "发得有点快，等一分钟再试")
    return None


def _check_rate(request: Request, user_id: str = "") -> None:
    now = time.time()
    today = time.strftime("%Y-%m-%d")
    if _day["date"] != today:
        _day.update(date=today, count=0)
        _hits.clear()
        _ip_users.clear()
    if _day["count"] >= LIMITS["all_per_day"]:
        raise HTTPException(429, "今天的体验名额用完了，明天再来吧")
    ip = _client_ip(request)
    people = _ip_user_count(ip, user_id, now)
    ip_queue = _hits[ip]
    if error := _over_limit(ip_queue, now, people):
        raise error
    user_queue = None
    if user_id:
        user_queue = _hits[f"user:{user_id}"]
        if error := _over_limit(user_queue, now, 1):
            raise error
    ip_queue.append(now)
    if user_queue is not None:
        user_queue.append(now)
    _day["count"] += 1


def _public_url(request: Request) -> str:
    """分享出去的链接：share.sh 写在 data/share-url.txt；没有就用当前地址。"""
    f = HERE.parent / "data" / "share-url.txt"
    if f.exists() and f.read_text().strip():
        return f.read_text().strip()
    return str(request.base_url).rstrip("/")


@app.get("/share", response_class=HTMLResponse)
def share_page(request: Request) -> str:
    """扫码页：放在电脑屏幕上，观众用手机扫码就能用。"""
    url = _public_url(request)
    qr = segno.make(url, error="m").svg_inline(scale=12, border=2, dark="#1a1a2e")
    local = "127.0.0.1" in url or "localhost" in url
    tip = (
        "<p class='warn'>现在还没有公网链接：先在终端运行 <code>./share.sh</code>，这一页会自动换成公网二维码。</p>"
        if local
        else ""
    )
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>扫码体验 · {html.escape(app_name())}</title>
<link rel="icon" type="image/png" sizes="32x32" href="/static/brand/favicon-32.png">
<link rel="icon" type="image/svg+xml" href="/static/brand/mark.svg">
<link rel="apple-touch-icon" href="/static/brand/apple-touch-icon.png">
<meta http-equiv="refresh" content="30">
<style>
body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#fff6f1;color:#1a1a2e;
font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;text-align:center}}
.card{{background:#fff;border-radius:24px;padding:36px 44px;box-shadow:0 10px 40px rgba(255,107,53,.18);max-width:92vw}}
h1{{margin:0 0 6px;font-size:34px}} h1 b{{color:#ff6b35}} p{{margin:6px 0;color:#5b6070;font-size:18px}}
.qr svg{{width:min(60vh,78vw);height:auto}} .url{{font-family:ui-monospace,monospace;font-size:15px;word-break:break-all}}
.warn{{color:#c2410c}} code{{background:#f6f6f8;padding:2px 6px;border-radius:6px}}
</style></head><body><div class="card">
<h1>扫码说说想去哪，<b>下一站</b>帮你排行程</h1>
<p>说一句话：几点有空、从哪出发、喜欢什么。真实地点 + 地铁路线 + 科技周活动，一屏看懂。</p>
<div class="qr">{qr}</div>
<p class="url">{html.escape(url)}</p>{tip}
</div></body></html>"""


def _check_id(value: str, what: str) -> str:
    if not SAFE_ID.match(value or ""):
        raise HTTPException(400, f"{what} 格式不对")
    return value


@app.get("/")
@app.get("/g/{guide_id}")
@app.get("/p/{code}")
def index() -> FileResponse:
    return FileResponse(HERE / "static" / "index.html")


@app.get("/api/qr")
def qr(request: Request, path: str) -> Response:
    if path != "/" and not path.startswith(("/g/", "/p/")):
        raise HTTPException(400, "二维码路径格式不对")
    # 作为 img 文件加载时必须包含 SVG 命名空间，不能用只供 HTML 内嵌的输出。
    svg = BytesIO()
    segno.make(_public_url(request) + path, error="m").save(svg, kind="svg", scale=8, border=2)
    return Response(svg.getvalue(), media_type="image/svg+xml")


@app.get("/api/config")
def config() -> dict:
    # 高德 JS 的 key 本来就要放在网页里；比赛前在高德后台给它加上域名白名单
    models = speed_models()
    return {
        "amap_js_key": os.getenv("AMAP_JS_KEY", ""),
        "amap_security_code": os.getenv("AMAP_JS_SECURITY_CODE", ""),
        "app_name": app_name(),
        "app_tagline": app_tagline(),
        "speeds": [
            {"key": k, "label": LABELS[k], "model": models[k], "typical_seconds": storage.speed_typical(k)}
            for k in ("fast", "fine")
        ] if models else [],
        "speed_default": default_speed(),
    }


class NewSession(BaseModel):
    user_id: str


class PublishGuide(BaseModel):
    user_id: str
    session_id: str
    title: str
    author_name: str
    tagline: str = ""
    tags: list[str] = Field(default_factory=list)
    visibility: str = "public"
    show_start: bool = False


def _city_name(city: str) -> str:
    """网页上选的城市：去掉首尾空格和末尾的「市」。它会被填进发给智能体的话里，所以不许带链接、符号这些。"""
    try:
        return clean_text(city or "", max_len=10, field="城市").removesuffix("市")
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@app.get("/api/guides")
def guides_list(kinds: str | None = None, tag: str = "", sort: Literal["hot", "new"] = "hot",
                limit: int = Query(default=30, ge=1, le=60), ids: str | None = None, city: str = "") -> dict:
    selected_ids = None if ids is None else [value.strip() for value in ids.split(",") if value.strip()]
    if selected_ids is not None and len(selected_ids) > 30:
        raise HTTPException(422, "一次最多查询 30 份攻略")
    selected_kinds = None if kinds is None else [value.strip() for value in kinds.split(",") if value.strip()]
    guides = storage.list_guides(kinds=selected_kinds, tag=tag, sort=sort, limit=limit, ids=selected_ids,
                                 city=_city_name(city))
    return {"guides": [guide_card(g) for g in guides], "tags": TAGS}


@app.get("/api/inspire/themes")
def inspire_themes(city: str = "") -> dict:
    city = _city_name(city)
    if city and city != "上海":
        # 别的城市没有专门写的主题：用通用的那几个，把城市名填进去
        themes = json.loads((HERE.parent / "seed" / "themes_generic.json").read_text(encoding="utf-8"))
        return {"themes": [{**theme, "prompt": theme["prompt"].replace("{city}", city)} for theme in themes]}
    today = datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
    themes = json.loads((HERE.parent / "seed" / "themes.json").read_text(encoding="utf-8"))
    return {"themes": [theme for theme in themes if not theme.get("fixed_date") or theme["fixed_date"] >= today]}


@app.get("/api/inspire/personas")
def inspire_personas() -> dict:
    personas = json.loads((HERE.parent / "seed" / "personas.json").read_text(encoding="utf-8"))
    return {"personas": personas}


@app.get("/api/guides/{guide_id}")
def guides_detail(guide_id: str) -> dict:
    g = storage.get_guide(guide_id)
    if not g or g["hidden"]:
        raise HTTPException(404, "没有这份攻略")
    return guide_public(g)


@app.post("/api/guides")
async def guides_publish(body: PublishGuide, request: Request) -> dict:
    user_id = _check_id(body.user_id, "user_id")
    session_id = _check_id(body.session_id, "session_id")
    _check_quota(request, "guide", QUOTAS["guide"])
    state = await get_session_state(user_id, session_id)
    if not state or not state.get("itinerary"):
        raise HTTPException(400, "还没有行程，先排一份再存")
    try:
        g = make_guide(state["itinerary"], title=body.title, author_name=body.author_name,
                       tagline=body.tagline, tags=body.tags, visibility=body.visibility,
                       show_start=body.show_start, owner_user_id=user_id)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    storage.save_guide(g)
    return {"id": g["id"], "url": _public_url(request) + "/g/" + g["id"], "card": guide_card(g)}


class PlanDraftIn(BaseModel):
    user_id: str
    session_id: str
    city: str = "上海"
    date: str
    start_time: str
    start_point: str
    lines: list[str]
    allow_reorder: StrictBool = False


@app.post("/api/plans")
async def plans_create(body: PlanDraftIn, request: Request) -> dict:
    user_id = _check_id(body.user_id, "user_id")
    session_id = _check_id(body.session_id, "session_id")
    _check_quota(request, "plan", 20)
    try:
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", body.date):
            raise ValueError
        day = date.fromisoformat(body.date)
    except ValueError:
        raise HTTPException(422, "日期格式不对，请用 YYYY-MM-DD") from None
    if day < datetime.now(ZoneInfo("Asia/Shanghai")).date():
        raise HTTPException(422, "出行日期不能早于今天")
    if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", body.start_time):
        raise HTTPException(422, "出发时间格式不对，请用 HH:MM（00:00 到 23:59）")
    try:
        city = clean_text(body.city, max_len=10, min_len=1, field="城市")
        start = clean_text(body.start_point, max_len=30, min_len=1, field="出发点")
        lines = [line for line in body.lines if line.strip()]
        if not 2 <= len(lines) <= 12:
            raise ValueError("清单要写 2 到 12 个地方")
        lines = [clean_text(line, max_len=40, min_len=1, field=f"清单第 {i} 行")
                 for i, line in enumerate(lines, 1)]
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    # 只有真实会话所属用户可建私有草稿；替换待核对或聊天正在写入时不并行开新清单。
    async with guard_session(user_id, session_id):
        state = await get_session_state(user_id, session_id)
        if state is None:
            raise HTTPException(404, "会话已失效，请点“新行程”后再试")
        from app.stop_edit import scope
        if scope(state):
            raise HTTPException(409, "请先退出单站编辑，再体检整份清单")
        draft_id = new_id("p")
        storage.save_plan_draft(draft_id, user_id, {
            "city": city, "date": body.date, "start_time": body.start_time,
            "start_point": start, "lines": lines, "allow_reorder": body.allow_reorder,
        })
    return {"draft_id": draft_id}


@app.delete("/api/guides/{guide_id}")
def guides_delete(guide_id: str, user_id: str) -> dict:
    _check_id(user_id, "user_id")
    if not storage.delete_guide(guide_id, user_id):
        raise HTTPException(403, "只能删除自己发布的攻略")
    return {"ok": True}


# ---------- 接力明信片（最后一站） ----------
POSTCARD_GONE = "这张明信片不存在或已被收回"


class SendPostcard(BaseModel):
    user_id: str
    session_id: str
    stop_index: int  # 第几站，从 1 开始
    from_name: str
    note: str
    kind: str = "friend"
    parent_code: str = ""
    attach_guide: bool = False


class ClaimPostcard(BaseModel):
    user_id: str


def _postcard_out(card: dict) -> dict:
    """对外的明信片。顺便保证那一站在地点表里：收到的人让智能体"围绕它排一天"时，智能体靠地点编号找它。"""
    place = card.get("place") or {}
    if place.get("id") and not storage.get_place(place["id"]):
        # 表里已经有的不覆盖：那份是高德查来的，信息更全（有营业时间）
        storage.save_places([{**place, "city": card["city"]}])
    guide = storage.get_guide(card["guide_id"]) if card.get("guide_id") else None
    return postcard_public(card, storage.postcard_chain(card["code"]), guide)


@app.post("/api/postcards")
async def postcards_send(body: SendPostcard, request: Request) -> dict:
    """把行程里的一站寄出去：寄给朋友（凭链接看），或者留给下一位来的人。"""
    user_id = _check_id(body.user_id, "user_id")
    session_id = _check_id(body.session_id, "session_id")
    _check_quota(request, "postcard", QUOTAS["postcard"])
    try:
        state = await get_session_state(user_id, session_id)
    except httpx.HTTPError as e:
        raise HTTPException(502, f"连不上智能体服务器：{type(e).__name__}") from e
    itinerary = (state or {}).get("itinerary")
    if not itinerary:
        raise HTTPException(400, "还没有行程，先排一份再寄")
    stops = itinerary.get("stops") or []
    if not 1 <= body.stop_index <= len(stops):
        raise HTTPException(400, "没有这一站")
    stop = stops[body.stop_index - 1]
    if stop.get("kind") != "place" or not stop.get("id"):
        raise HTTPException(400, "活动不能当明信片，选一个地点吧")
    try:
        from_name = clean_text(body.from_name, max_len=12, min_len=1, field="称呼")
        note = clean_text(body.note, max_len=60, min_len=2, field="留言")
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    if body.kind not in ("friend", "next"):
        raise HTTPException(422, "只能寄给朋友，或者留给下一位")

    # 接的是哪一张：找不到或已被收回，就当成一场新的接力（第 1 站），不让寄的人卡住
    parent = storage.get_postcard(body.parent_code) if SAFE_ID.match(body.parent_code or "") else None
    if parent and parent["hidden"]:
        parent = None
    depth = parent["depth"] + 1 if parent else 1

    guide_id = None
    # 完整行程只附给朋友；留给陌生人的那种不带，哪怕请求里要求了
    if body.attach_guide and body.kind == "friend":
        for title in ((itinerary.get("title") or "")[:24], f"{from_name}的行程"):
            try:
                guide = make_guide(itinerary, title=title, author_name=from_name, tagline="", tags=[],
                                   visibility="link", show_start=False, owner_user_id=user_id)
            except ValueError:
                continue  # 标题不合格就换默认标题；不足 2 站这类问题两次都过不了，那就不附带，不报错
            storage.save_guide(guide)
            guide_id = guide["id"]
            break

    code = new_id("", 8)
    storage.save_postcard({
        "code": code, "kind": body.kind, "from_name": from_name, "note": note,
        "place": postcard_place(stop), "city": itinerary.get("city") or "上海",
        "guide_id": guide_id, "parent_code": parent["code"] if parent else None, "depth": depth,
        "owner_user_id": user_id, "created": time.time(),
    })
    return {"code": code, "url": _public_url(request) + "/p/" + code, "depth": depth,
            "postcard": _postcard_out(storage.get_postcard(code))}


@app.post("/api/postcards/claim")
def postcards_claim(body: ClaimPostcard, request: Request) -> dict:
    """先领上一位留下的；没有时按新访客轮换开场卡，同访客重复回退时仍用原卡。"""
    user_id = _check_id(body.user_id, "user_id")
    try:
        _check_quota(request, "claim", QUOTAS["claim"])
    except HTTPException:
        card = None  # 今天领得太多：不再动队列（防止有人把队列刷空），但照样给一张管家的
    else:
        card = storage.claim_next_postcard(user_id)
    if card is None or card["hidden"]:
        card = storage.assign_seed_postcard(user_id)
    return {"postcard": _postcard_out(card) if card else None}


@app.get("/api/postcards/{code}")
def postcards_detail(code: str) -> dict:
    card = storage.get_postcard(code) if SAFE_ID.match(code) else None
    if not card or card["hidden"]:
        raise HTTPException(404, POSTCARD_GONE)
    storage.bump_postcard_opened(code)
    return _postcard_out(card)


@app.get("/wall")
def wall_page() -> FileResponse:
    """现场大屏：放在展位的大屏幕上，左边二维码，右边今天的数字和大家留下的最后一站。"""
    return FileResponse(HERE / "static" / "wall.html")


@app.get("/api/wall")
def wall() -> dict:
    """现场大屏用的数据。明信片只放「留给下一位」的：寄给朋友的是私信，不能上大屏。"""
    latest = storage.list_postcards(kinds=["next"], limit=20)
    return {"stats": storage.wall_stats(), "latest": [postcard_wall(card) for card in latest]}


# ---------- 我的足迹 ----------
TRIP_GONE = "找不到这条足迹"


class RecordTrip(BaseModel):
    user_id: str
    itinerary_id: str


class EditTrip(BaseModel):
    rating: int | None = None  # 0–5 颗心；不传就不改
    note: str | None = None  # 一句感想；空字符串表示清空；不传就不改


def _today() -> date:
    """「今天」一律按上海时间算，和行程里的日期是同一个时区。"""
    return datetime.now(ZoneInfo("Asia/Shanghai")).date()


def _footprint(trips: list[dict], *, sample: bool, pending: list[dict]) -> dict:
    cards = [trip_card(trip) for trip in trips]
    return {"sample": sample, "stats": footprint_stats(cards), "trips": cards, "pending": pending}


@app.get("/me")
def me_page() -> FileResponse:
    return FileResponse(HERE / "static" / "me.html")


@app.post("/api/trips")
def trips_record(body: RecordTrip) -> dict:
    """「去过了」：给这份行程拍一张快照存进足迹。再记一次就是换成最新的快照，心和感想留着。"""
    user_id = _check_id(body.user_id, "user_id")
    itinerary = storage.get_itinerary_for_user(body.itinerary_id, user_id)
    if not itinerary:
        raise HTTPException(404, "找不到这份行程")
    if itinerary["date"] > _today().isoformat():
        raise HTTPException(400, "还没到那天呢，玩过再来记")
    return {"trip": trip_card(storage.save_trip(make_trip(itinerary, user_id=user_id, now=time.time())))}


@app.get("/api/trips-sample")
def trips_sample() -> dict:
    """示例足迹：把编辑精选当成最近几个星期各玩了一次。地点都是真的，页面上会标明"示例"。"""
    guides = storage.list_guides(kinds=["editor"], limit=60)
    return _footprint(sample_trips(guides, _today()), sample=True, pending=[])


@app.get("/api/trips/{user_id}")
def trips_list(user_id: str) -> dict:
    user_id = _check_id(user_id, "user_id")
    trips = storage.list_trips(user_id)
    recorded = {trip["itinerary_id"] for trip in trips}
    # 日子已经过了、还没记进足迹的行程：在足迹页上问一句"去过吗"
    pending = [
        {"itinerary_id": it["id"], "date": it["date"], "weekday": it.get("weekday") or "",
         "city": it.get("city") or "", "title": it.get("title") or f"{it['date']} 的行程",
         "stop_count": len(it.get("stops") or [])}
        for it in storage.list_user_itineraries(user_id, _today().isoformat()) if it["id"] not in recorded
    ][:10]
    return _footprint(trips, sample=False, pending=pending)


@app.get("/api/trips/{user_id}/{trip_id}")
def trips_detail(user_id: str, trip_id: str) -> dict:
    trip = storage.get_trip(trip_id, _check_id(user_id, "user_id"))
    if not trip:
        raise HTTPException(404, TRIP_GONE)
    # 整份快照里有出发点：这是用户自己的数据，只有拿着自己编号的人取得到
    return {"trip": trip_card(trip), "itinerary": trip["data"]}


@app.post("/api/trips/{user_id}/{trip_id}")
def trips_edit(user_id: str, trip_id: str, body: EditTrip) -> dict:
    user_id = _check_id(user_id, "user_id")
    if body.rating is not None and not 0 <= body.rating <= 5:
        raise HTTPException(400, "心只能打 0 到 5 颗")
    note = body.note
    if note is not None:
        try:
            note = clean_text(note, max_len=60, field="感想")
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
    trip = storage.update_trip(trip_id, user_id, rating=body.rating, note=note)
    if not trip:
        raise HTTPException(404, TRIP_GONE)
    return {"trip": trip_card(trip)}


@app.delete("/api/trips/{user_id}/{trip_id}")
def trips_delete(user_id: str, trip_id: str) -> dict:
    if not storage.delete_trip(trip_id, _check_id(user_id, "user_id")):
        raise HTTPException(404, TRIP_GONE)
    return {"ok": True}


@app.get("/api/calendar/{user_id}/{session_id}.ics")
async def calendar_file(user_id: str, session_id: str, request: Request, dl: str = "") -> Response:
    """一次导出当前整天行程；是否打开系统添加界面由手机决定，dl=1 为附件。"""
    user_id = _check_id(user_id, "user_id")
    session_id = _check_id(session_id, "session_id")
    _check_quota(request, "ics", QUOTAS["ics"])
    try:
        state = await get_session_state(user_id, session_id)
    except httpx.HTTPError as e:
        raise HTTPException(502, f"连不上智能体服务器：{type(e).__name__}") from e
    itinerary = (state or {}).get("itinerary")
    if not itinerary:
        raise HTTPException(404, "还没有行程")
    try:
        validate_full_day(itinerary)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    disposition = "attachment" if dl == "1" else "inline"
    return Response(
        build_ics(itinerary, app_name=app_name()),
        media_type="text/calendar; charset=utf-8",
        headers={"Cache-Control": "no-store", "Content-Disposition": f'{disposition}; filename="itinerary.ics"'},
    )


@app.post("/api/session")
async def new_session(body: NewSession, request: Request) -> dict:
    user_id = _check_id(body.user_id, "user_id")
    try:
        async with agent_http_client(timeout=20) as client:
            resp = await client.post(
                f"{AGENT_URL}/apps/{APP_NAME}/users/{user_id}/sessions",
                json={"state": {"ui": "web"}},  # 告诉智能体：时间表由网页来画
            )
        resp.raise_for_status()
    except httpx.HTTPError as e:
        raise HTTPException(502, f"连不上智能体服务器：{type(e).__name__}") from e
    return {"session_id": resp.json()["id"]}


@app.get("/api/session/{user_id}/{session_id}")
async def get_session(user_id: str, session_id: str) -> dict:
    """刷新页面后恢复：对话、需求卡、行程。"""
    _check_id(user_id, "user_id")
    _check_id(session_id, "session_id")
    async with agent_http_client(timeout=20) as client:
        resp = await client.get(f"{AGENT_URL}/apps/{APP_NAME}/users/{user_id}/sessions/{session_id}")
    if resp.status_code == 404:
        raise HTTPException(404, "会话不存在（智能体服务器重启后会清空）")
    resp.raise_for_status()
    s = resp.json()
    messages = []
    for ev in s.get("events") or []:
        texts = [p["text"] for p in ((ev.get("content") or {}).get("parts") or []) if p.get("text") and not p.get("thought")]
        if texts and not ev.get("partial"):
            messages.append({"role": "user" if ev.get("author") == "user" else "agent", "text": "".join(texts)})
        for part in (ev.get("content") or {}).get("parts") or []:
            result = (part.get("functionResponse") or {}).get("response")
            if isinstance(result, dict) and isinstance(result.get("closing"), str):
                messages.append({"role": "agent", "text": result["closing"]})
    state = s.get("state") or {}
    return {
        "messages": messages,
        "trip_request": state.get("trip_request"),
        "itinerary": state.get("itinerary"),
        "profile": state.get("user:profile"),
    }


# ---------- 比一比：两边各用全新的临时用户和会话，不继承浏览器的偏好 ----------
PAIR_ID = re.compile(r"d[0-9A-Za-z_-]{9}")
PROMPT_KEYS = {"p1", "p2", "p3", "custom"}
COMPARE_DATE = re.compile(r"(?<![\d-])[0-9]{4}-[0-9]{2}-[0-9]{2}(?![\d-])")


def _clean_compare_prompt(message: str) -> str:
    """仅比较题目允许完整日期；其它公开文字仍沿用原过滤规则。"""
    # 暂换日期的两个横线，不改变字数；选原文没有的字符，恢复时不会误改用户文字。
    marker = "\ue000"
    while marker in message:
        marker = chr(ord(marker) + 1)

    def protect_date(match: re.Match) -> str:
        value = match.group()
        try:
            date.fromisoformat(value)
        except ValueError:
            return value
        # 空格也能分隔号码；数字串中的日期不豁免，只保留常见的“日期 + 明确时刻”。
        if re.search(r"\d[\s-]*$", match.string[:match.start()]):
            return value
        after = match.string[match.end():]
        if re.match(r"\s+\d", after) and not re.match(
            r"\s+(?:[01]?[0-9]|2[0-3])(?::[0-5][0-9]|[点时](?:[0-5]?[0-9]分?)?)(?!\d)", after,
        ):
            return value
        return value.replace("-", marker)

    protected = COMPARE_DATE.sub(protect_date, message)
    cleaned = clean_text(protected, max_len=200, min_len=1, field="题目").replace(marker, "-")
    if protected != message:
        # 清掉尖括号或零宽字符后，日期可能与旁边数字拼接；再验一次，不能借日期绕过号码限制。
        clean_text(COMPARE_DATE.sub(protect_date, cleaned), max_len=200, min_len=1, field="题目")
    return cleaned


@app.get("/compare")
def compare_page() -> FileResponse:
    return FileResponse(HERE / "static" / "compare.html")


@app.post("/api/compare/start")
async def compare_start(request: Request) -> dict:
    if not speed_models():
        raise HTTPException(404, "没有开启快排 / 精排")
    _check_rate(request)
    pair_id = new_id("d", 9)
    try:
        async with agent_http_client(timeout=20) as client:
            async def side(speed: str) -> tuple[str, dict]:
                user_id = f"duel-{pair_id}-{speed}"
                resp = await client.post(
                    f"{AGENT_URL}/apps/{APP_NAME}/users/{user_id}/sessions",
                    json={"state": {"ui": "web"}},
                )
                resp.raise_for_status()
                return speed, {"user_id": user_id, "session_id": resp.json()["id"]}

            sides = dict(await asyncio.gather(side("fast"), side("fine")))
    except httpx.HTTPError as e:
        raise HTTPException(502, f"连不上智能体服务器：{type(e).__name__}") from e
    return {"pair_id": pair_id, "sides": sides}


@app.get("/api/compare/summary")
def compare_summary() -> dict:
    return storage.duel_summary()


class ChatIn(BaseModel):
    user_id: str
    session_id: str
    message: str
    speed: str = ""
    pair_id: str = ""
    prompt_key: str = ""
    edit_token: str = ""
    lang: str = ""


def _sse(obj: dict) -> str:
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n"


# 平台网关（魔搭线上实测）对 60 秒没有任何字节的连接直接切断，浏览器只看到“网络断了一下”。
# 模型排队、过载重试时一两分钟没有输出很常见，所以等待期间每隔几秒发一行 SSE 注释保活。
# 注释行以冒号开头，浏览器和前端解析都会忽略；不改变任何真实消息的内容和顺序。
def _heartbeat_seconds() -> float:
    """写错了（不是数字、太小、太大）就回到 10 秒：必须远小于网关的 60 秒，也不能让后台启动失败。"""
    try:
        value = float(os.getenv("SSE_HEARTBEAT_SECONDS", "").strip() or 10)
    except ValueError:
        return 10.0
    return value if 0.05 <= value <= 30 else 10.0


HEARTBEAT_SECONDS = _heartbeat_seconds()


async def with_heartbeat(source: AsyncIterator[str], interval: float | None = None) -> AsyncIterator[str]:
    interval = HEARTBEAT_SECONDS if interval is None else interval
    iterator = source.__aiter__()
    pending: asyncio.Task | None = None
    try:
        while True:
            if pending is None:
                pending = asyncio.ensure_future(iterator.__anext__())
            done, _ = await asyncio.wait({pending}, timeout=interval)
            if not done:
                yield ": heartbeat\n\n"
                continue
            task, pending = pending, None
            try:
                chunk = task.result()
            except StopAsyncIteration:
                return
            yield chunk
    finally:
        if pending is not None and not pending.done():
            pending.cancel()
            try:
                await pending
            except (asyncio.CancelledError, StopAsyncIteration, Exception):  # noqa: BLE001 - 收尾，不能再抛
                pass
        aclose = getattr(iterator, "aclose", None)
        if aclose is not None:
            try:
                await aclose()
            except Exception:  # noqa: BLE001
                pass


_PLATFORM_ERRORS = ("MidStream", "APIConnectionError", "Timeout", "RateLimit", "ServiceUnavailable", "InternalServerError", "overloaded")


def _friendly_error(raw: str, *, lang: str = "zh") -> dict:
    """把英文报错换成用户看得懂的话；原文只留在服务器日志里。"""
    if any(key in (raw or "") for key in _PLATFORM_ERRORS):
        text = (
            "The model service briefly disconnected (high traffic, not your network). Click \"Try again\" to continue from the places already found."
            if lang == "en"
            else "平台刚才断了一下（比赛平台这会儿比较忙，不是你的网络问题），这次没排完。点「再试一次」，会接着刚才查到的结果继续。"
        )
        return {"type": "error", "retry": True, "text": text}
    return {
        "type": "error",
        "retry": True,
        "text": "Something went wrong and this plan did not finish. Please try again." if lang == "en" else "出了点问题，这次没排完。请再试一次。",
    }


def _translate(ev: dict, *, lang: str = "zh") -> list[dict[str, Any]]:
    """把 ADK 的事件翻译成网页需要的几种消息。"""
    out: list[dict[str, Any]] = []
    # ADK API 的最终异常用顶层 error；只转换简短错误，不转发 error_details / 堆栈。
    if ev.get("errorMessage") or ev.get("errorCode") or ev.get("error"):
        error = ev.get("errorMessage") or ev.get("errorCode") or ev.get("error")
        logging.warning("智能体事件失败：%s", error)
        out.append(_friendly_error(str(error), lang=lang))
    delta = (ev.get("actions") or {}).get("stateDelta") or {}
    if "trip_request" in delta:
        out.append({"type": "trip_request", "data": delta["trip_request"]})
    if "itinerary" in delta:
        out.append({"type": "itinerary", "data": delta["itinerary"]})
    if "user:profile" in delta:
        out.append({"type": "profile", "data": delta["user:profile"]})
    status_map = TOOL_STATUS_EN if lang == "en" else TOOL_STATUS
    for part in (ev.get("content") or {}).get("parts") or []:
        if part.get("functionCall"):
            name = part["functionCall"].get("name", "")
            out.append({"type": "status", "text": status_map.get(name, name),
                        "tool": name, "call_id": part["functionCall"].get("id", "")})
        elif part.get("functionResponse"):
            response = part["functionResponse"]
            completion = tool_result(response)
            if completion:
                out.append(completion)
            result = response.get("response")
            if response.get("name") == "check_plan" and isinstance(result, dict) and result.get("error"):
                # 缺失地点只显示核对报告，不能把原行程或内部凭据混进一份假时间表。
                out.append({"type": "plan_check", "data": {
                    key: result[key] for key in ("error", "draft_id", "problems", "asked_vs_found") if key in result
                }})
            if isinstance(result, dict) and isinstance(result.get("closing"), str):
                out.append({"type": "text", "text": result["closing"], "partial": False})
        elif part.get("text") and not part.get("thought"):
            out.append({"type": "text", "text": part["text"], "partial": bool(ev.get("partial"))})
    return out


@app.post("/api/chat")
async def chat(body: ChatIn, request: Request) -> StreamingResponse:
    models = speed_models()
    prompt_key = body.prompt_key if body.prompt_key in PROMPT_KEYS else "custom"
    if body.pair_id and (
        not models or not PAIR_ID.fullmatch(body.pair_id)
        or body.speed not in ("fast", "fine")
        or body.user_id != f"duel-{body.pair_id}-{body.speed}"
    ):
        raise HTTPException(400, "比一比的参数不对")
    if body.pair_id and body.edit_token:
        raise HTTPException(400, "比一比不能使用单站编辑。")
    user_id = _check_id(body.user_id, "user_id")
    session_id = _check_id(body.session_id, "session_id")
    message = (body.message or "").strip()[:1000]
    if body.pair_id:
        try:
            message = _clean_compare_prompt(body.message)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
    if not message:
        raise HTTPException(400, "消息是空的")
    assert_session_available(user_id, session_id)
    _check_rate(request, user_id)
    speed = normalize_speed(body.speed)
    payload = {
        "appName": APP_NAME,
        "userId": user_id,
        "sessionId": session_id,
        "newMessage": {"role": "user", "parts": [{"text": message}]},
        "streaming": True,
    }
    # temp 状态只属于这一轮，普通消息也明确清空，不能继承上次编辑目标。
    payload["stateDelta"] = {"temp:stop_edit": None, "temp:stop_edit_proposed": False}
    if models:
        payload["stateDelta"]["speed"] = speed
    lang = (body.lang or "").strip().lower()
    if lang in ("zh", "en"):
        payload["stateDelta"]["lang"] = lang

    async def stream() -> AsyncIterator[str]:
        meter = RunMeter()
        proposed = False
        has_output = False
        try:
            async with agent_http_client(timeout=httpx.Timeout(240, connect=10)) as client:
                async with client.stream("POST", f"{AGENT_URL}/run_sse", json=payload) as resp:
                    if resp.status_code == 404:
                        # 智能体服务器重启后旧会话就没了：让网页开个新会话再发一次
                        yield _sse({"type": "session_lost"})
                        return
                    if resp.status_code != 200:
                        msg = {
                            "type": "error",
                            "retry": True,
                            "text": f"Agent server error ({resp.status_code})" if lang == "en" else f"智能体服务器出错（{resp.status_code}）",
                        }
                        meter.feed(msg)
                        yield _sse(msg)
                    else:
                        async for line in resp.aiter_lines():
                            if not line.startswith("data:"):
                                continue
                            try:
                                ev = json.loads(line[5:])
                            except json.JSONDecodeError:
                                continue
                            meter.feed_raw(ev)
                            if body.edit_token:
                                for part in (ev.get("content") or {}).get("parts") or []:
                                    response = part.get("functionResponse") or {}
                                    result = response.get("response") or {}
                                    if response.get("name") == "propose_stop_edit" and isinstance(result, dict) and result.get("stop_edit_choice") and not proposed:
                                        proposed = True
                                        try:
                                            preview = await edit_proposal((user_id, session_id), body.edit_token, result["stop_edit_choice"], user_text=message)
                                            has_output = True
                                            yield _sse(preview)
                                        except HTTPException as exc:
                                            failed = {"type": "error", "retry": False, "text": str(exc.detail)}
                                            meter.feed(failed)
                                            yield _sse(failed)
                            for msg in _translate(ev, lang="en" if lang == "en" else "zh"):
                                if body.edit_token and msg["type"] in ("itinerary", "trip_request", "profile"):
                                    # 单站流只交付预览，未确认前不能冒充已经保存的行程。
                                    continue
                                meter.feed(msg)
                                if msg["type"] != "text" or msg.get("text", "").strip():
                                    has_output = True
                                yield _sse(msg)
        except httpx.HTTPError as e:
            logging.warning("网页连接智能体失败：%s", e)
            if isinstance(e, httpx.TimeoutException):
                # 智能体服务器在运行，只是模型太久没回应：别让用户以为是服务器没开
                msg = {
                    "type": "error",
                    "retry": True,
                    "text": (
                        "The model took too long to respond. Click \"Try again\" to continue from the places already found."
                        if lang == "en"
                        else "平台太久没有回应，这次没排完。点「再试一次」，会接着刚才查到的结果继续。"
                    ),
                }
            else:
                msg = {
                    "type": "error",
                    "retry": True,
                    "text": (
                        f"Cannot reach agent server ({type(e).__name__}). Please make sure it is running."
                        if lang == "en"
                        else f"连不上智能体服务器（{type(e).__name__}），请确认它在运行"
                    ),
                }
            meter.feed(msg)
            yield _sse(msg)
        if not has_output and not meter.error:
            # HTTP 200 / 元数据不等于交付；保留正常的无行程回复，只拦没有可展示消息的空流。
            msg = {
                "type": "error",
                "retry": True,
                "text": "No valid reply was received. Please try again." if lang == "en" else "没有收到有效回复，这次没完成。请再试一次。",
            }
            meter.feed(msg)
            yield _sse(msg)
        done = {"type": "done", **meter.result()}
        if models:
            done["speed"] = speed
            done["model"] = meter.model or models[speed]
        if body.pair_id:
            # 和浏览器收到的 done 用同一份数字，不能再读一次计时器产生不同的用时。
            storage.add_duel_run({
                **{k: v for k, v in done.items() if k != "type"},
                "ts": time.time(), "pair_id": body.pair_id, "prompt_key": prompt_key,
            })
        yield _sse(done)

    async def guarded_stream() -> AsyncIterator[str]:
        try:
            # 租约必须覆盖整个响应流，防止另一标签选店时把正在排的行程覆盖。
            async with guard_session(user_id, session_id):
                if body.edit_token:
                    payload["stateDelta"]["temp:stop_edit"] = await edit_scope((user_id, session_id), body.edit_token)
                async for chunk in stream():
                    yield chunk
        except HTTPException as exc:
            # 返回响应与开始消费流之间也可能有另一请求取得租约。
            yield _sse({"type": "error", "retry": False, "text": str(exc.detail)})
            yield _sse({"type": "done", "ok": False})

    return StreamingResponse(
        with_heartbeat(guarded_stream()),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("FRONTEND_PORT", "8091")))
