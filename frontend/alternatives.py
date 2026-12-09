"""在当前站点附近选同类地点，预览后才修改；不调用模型，不接受客户端整份行程。"""

import asyncio
import hashlib
import json
import math
import re
import secrets
import time
from collections import defaultdict, deque
from copy import deepcopy
from datetime import date, timedelta
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Request

from app import storage
from app.textsafe import clean_text
from app.tools import amap
from frontend.agent_client import AGENT_URL, APP_NAME, agent_http_client, get_session_state
from frontend import place_categories
from frontend.session_guard import block_session, guard_session, unblock_session

router = APIRouter(prefix="/api/stops")
TTL = 600
_queries: dict[str, dict] = {}
_proposals: dict[str, dict] = {}
_edits: dict[str, dict] = {}
_pending: dict[tuple[str, str], str] = {}
_limits: dict[str, deque] = defaultdict(deque)
_ID = re.compile(r"[A-Za-z0-9_-]{4,64}")


def _same_place(place, stop):
    return (isinstance(place, dict) and place.get("id") == stop.get("id")
            and coordinates(place.get("location")) is not None
            and coordinates(stop.get("location")) is not None
            and amap._distance_m(place["location"], stop["location"]) <= 2)


async def _category_metadata(stop, city):
    """旧行程先用已有 POI 资料；确有缺失才按原 ID 查一次详情，不改变原行程。"""
    if stop.get("kind") != "place" or coordinates(stop.get("location")) is None:
        _fail(400, "这一步只支持有明确位置的地点；活动站点暂不支持。")
    metadata = deepcopy(stop)
    cached = storage.get_place(stop.get("id", ""))
    if _same_place(cached, stop):
        for key in ("typecode", "type_full", "category", "tags"):
            if not metadata.get(key) and cached.get(key):
                metadata[key] = deepcopy(cached[key])
        metadata["tags"] = [metadata.get("tags"), cached.get("tags"), cached.get("name")]
    category = place_categories.describe(metadata)
    if category:
        return metadata, category
    if metadata.get("typecode") and place_categories.typecode(metadata) is None:
        _fail(400, "原地点的类别代码格式不正确，暂时不能确认同类地点。")
    if not isinstance(stop.get("id"), str) or not stop["id"]:
        _fail(400, "原地点缺少高德编号，暂时不能确认同类地点。")
    try:
        data = await amap._get("/v5/place/detail", {"id": stop["id"], "show_fields": "business,photos"}, ttl=7 * amap.DAY)
        matches = [p for p in data.get("pois", []) if _same_place(p, stop)]
        if len(matches) != 1:
            _fail(422, "原地点的高德详情没有核对一致，暂时不能确认同类地点。")
        place = amap._place(matches[0], city)
    except HTTPException:
        raise
    except Exception:
        _fail(502, "原地点的类别资料暂时没查到，请稍后重试。")
    verified = {**place, "name": stop.get("name") or place.get("name"),
                "tags": [metadata.get("type_full"), metadata.get("category"), metadata.get("tags"), place.get("tags"), place.get("name")]}
    category = place_categories.describe(verified, detail_verified=True)
    if not category:
        _fail(422, "原地点只有大类或缺少明确分类，暂时不能保证同类替换；请保留原站或重新选择地点。")
    storage.save_places([place])
    return verified, category


def _fail(code, message):
    raise HTTPException(code, message)


def _ids(body):
    ids = tuple(body.get(k) for k in ("user_id", "session_id"))
    if not all(isinstance(v, str) and _ID.fullmatch(v) for v in ids):
        _fail(400, "会话信息不正确，请刷新页面后重试。")
    return ids


def revision(itinerary):
    return hashlib.sha256(json.dumps(itinerary, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _budget_revision(state):
    # 只比较当前需求卡预算；不解析金额，也不把其它需求更新误判成预算变化。
    card = state.get("trip_request")
    budget = card.get("budget") if isinstance(card, dict) else None
    return revision(budget)


def _check_budget(state, expected):
    if expected != _budget_revision(state):
        _fail(409, "预算已变化或这份预览已过期，请重新打开这一站并重新预览。")


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def coordinates(value):
    if not isinstance(value, str):
        return None
    try:
        pair = [float(n) for n in value.split(",")]
    except ValueError:
        return None
    return pair if len(pair) == 2 and all(math.isfinite(n) for n in pair) and -180 <= pair[0] <= 180 and -90 <= pair[1] <= 90 else None


def minute(value):
    match = re.fullmatch(r"(?:(次日)\s+)?([01]\d|2[0-3]):([0-5]\d)", str(value))
    if not match:
        _fail(422, "原行程的时间格式无法安全顺延，请先重新排好行程。")
    return (1440 if match[1] else 0) + int(match[2]) * 60 + int(match[3])


def clock(value):
    if not _number(value) or value < 0 or value >= 2880:
        _fail(422, "替换后超过了可处理的一天加次日范围，请缩短行程后再试。")
    value = int(value)
    return ("次日 " if value >= 1440 else "") + f"{value % 1440 // 60:02d}:{value % 60:02d}"


def _gc():
    now = time.monotonic()
    for bucket in (_queries, _proposals, _edits):
        for key, item in list(bucket.items()):
            if now - item["created"] > TTL and not item.get("pending"):
                del bucket[key]


def _token(bucket, value):
    _gc()
    if len(bucket) >= 1000:
        _fail(429, "挑选地点的人有点多，请稍后再试。")
    token = secrets.token_urlsafe(24)
    bucket[token] = {**value, "created": time.monotonic()}
    return token


def _lookup(bucket, token, owner):
    _gc()
    item = bucket.get(token) if isinstance(token, str) else None
    if not item or item["owner"] != owner:
        _fail(409, "这次选择已失效，请重新打开附近地点。")
    return item


def _limit(request):
    now = time.monotonic()
    ip = hashlib.sha256((request.client.host if request.client else "local").encode()).hexdigest()
    if len(_limits) > 4096:
        for key in list(_limits):
            if not _limits[key] or now - _limits[key][-1] >= 86400:
                del _limits[key]
    q = _limits[ip]
    while q and now - q[0] >= 86400:
        q.popleft()
    if len(q) >= 120 or sum(now - t < 60 for t in q) >= 12:
        _fail(429, "挑选地点的请求有点多，请稍后再试。")
    q.append(now)


async def _state(owner):
    try:
        state = await get_session_state(*owner)
    except (httpx.HTTPError, ValueError, TypeError):
        _fail(502, "暂时读不到当前行程，请稍后重试。")
    if not state:
        _fail(404, "会话已失效，请重新打开行程。")
    return state


async def _current(owner):
    state = await _state(owner)
    it = state.get("itinerary")
    if not isinstance(it, dict) or not it.get("id"):
        _fail(409, "还没有可替换的行程，请先排好一份。")
    local = storage.get_itinerary_for_user(it["id"], owner[0])
    if local is None:
        _fail(404, "找不到你的这份行程。")
    if revision(local) != revision(it):
        _fail(409, "行程还没有同步完成，请刷新后重试；若刚确认了替换，请先重试核对。")
    return state, it


async def _unchanged(owner, expected, expected_budget):
    async with guard_session(*owner):
        state, current = await _current(owner)
        if revision(current) != expected:
            _fail(409, "行程已更新，请重新打开这一站。")
        _check_budget(state, expected_budget)


def _public_place(place):
    fields = ("id", "name", "icon", "category", "typecode", "type_full", "location", "address", "tags", "open_today", "open_week", "photo", "links")
    out = {k: place[k] for k in fields if k in place}
    out["rating"] = place.get("rating") if _number(place.get("rating")) and 0 < place["rating"] <= 5 else None
    out["cost_per_person"] = place.get("cost_per_person") if _number(place.get("cost_per_person")) and place["cost_per_person"] >= 0 else None
    out["distance_m"] = place.get("distance_m")
    return out


@router.post("/alternatives")
async def alternatives(body: dict, request: Request):
    owner = _ids(body)
    async with guard_session(*owner):
        _limit(request)
        state, it = await _current(owner)
        budget_revision = _budget_revision(state)
    idx = body.get("stop_index")
    if isinstance(idx, bool) or not isinstance(idx, int) or not 0 <= idx < len(it.get("stops") or []):
        _fail(400, "要替换的站点不正确。")
    if body.get("itinerary_id") != it["id"]:
        _fail(409, "行程已更新，请重新打开这一站。")
    stop = it["stops"][idx]
    if "stop_id" in body and body["stop_id"] != stop.get("id"):
        _fail(409, "这一站已经更新，请刷新行程后重新选择。")
    center = coordinates(stop.get("location"))
    radius = body.get("radius_m", 1500)
    if isinstance(radius, bool) or radius not in (1500, 3000):
        _fail(400, "附近范围请选择 1.5 公里或 3 公里。")
    try:
        keyword = clean_text(body.get("keyword", ""), max_len=30, field="想找什么")
    except (ValueError, TypeError):
        _fail(400, "想找什么请填写 30 字以内的普通文字。")
    metadata, category = await _category_metadata(stop, it.get("city") or "上海")
    selected_kind = category["id"]
    params = {"location": ",".join(f"{n:.6f}" for n in center), "radius": radius,
              "types": category["_types"],
              "show_fields": "business,photos", "page_size": 20, "sortrule": "distance"}
    search_keywords = " ".join(part for part in (category["keyword"], keyword) if part)
    if search_keywords:
        params["keywords"] = search_keywords
    try:
        data = await amap._get("/v5/place/around", params, ttl=7 * amap.DAY)
    except Exception:
        _fail(502, "附近地点暂时没查到，请稍后重试。")
    places, seen = [], {stop.get("id")}
    for poi in (data.get("pois") or [])[:20]:
        try:
            if not isinstance(poi, dict) or not place_categories.matches(poi, category):
                continue
            p = amap._place(poi, it.get("city") or "上海")
            # 精简后仍须能证明同类，避免列出一个随后预览必定失效的候选。
            if not place_categories.matches(p, category):
                continue
            pos = coordinates(p.get("location"))
            if not isinstance(p.get("id"), str) or not p["id"] or p["id"] in seen or not isinstance(p.get("name"), str) or not p["name"] or pos is None:
                continue
            distance = amap._distance_m(params["location"], p["location"])
            if distance > radius:
                continue
            p["distance_m"] = round(distance)
            seen.add(p["id"])
            places.append(p)
        except (TypeError, ValueError, KeyError):
            continue
    for p in places:
        public = _public_place(p)
        for field in ("rating", "cost_per_person"):
            if public[field] is None:
                p.pop(field, None)
    await _unchanged(owner, revision(it), budget_revision)
    storage.save_places(places)
    rev = revision(it)
    token = _token(_queries, {"owner": owner, "revision": rev, "itinerary_id": it["id"], "index": idx, "category_kind": selected_kind,
                              "category": deepcopy(category), "metadata": metadata, "budget_revision": budget_revision,
                              "places": {p["id"]: deepcopy(p) for p in places}})
    profile = state.get("user:profile") or storage.get_profile(owner[0]) or {}
    pref = {k: profile.get(k) for k in ("food", "interests", "budget") if profile.get(k)}
    return {"query_token": token, "revision": rev, "category_kind": selected_kind, "category": place_categories.public(category),
            "stop": {"id": stop.get("id"), "name": stop["name"], "category_kind": selected_kind},
            "radius_m": radius, "places": [_public_place(p) for p in places], "preferences": pref, "source": "高德地图"}


def _duration(travel):
    value = travel.get("duration_min") if isinstance(travel, dict) else None
    if not isinstance(travel, dict) or travel.get("error") or not _number(value) or value <= 0:
        _fail(422, "有一段路线还没有可靠的用时，不能把它当作零分钟替换。请稍后再试。")
    return math.ceil(value)


async def replacement(it, index, place, request_state=None, *, stop_patch=None):
    """固定已有清单，仅查改变的两段路；其余站点保留且时间不提前。"""
    from app.tools.itinerary import _hours_for_day, _check_hours, cost_breakdown, _budget_limit
    from app.tools.events import event_window
    from app.buddy import buddy_note
    from app.stop_notes import automatic_note, saved_note

    updated = deepcopy(it)
    stops, old = updated["stops"], it["stops"]
    try:
        day = date.fromisoformat(it["date"])
        departure = minute(it["start"]["time"])
        cursor = departure
        for stop in old:
            begin, end = minute(stop["start"]), minute(stop["end"])
            stay = stop.get("stay_min")
            if not _number(stay) or int(stay) != stay or stay <= 0 or end - begin != stay or begin < cursor:
                _fail(422, "原行程的时间或停留时长不完整，暂时不能安全替换。")
            cursor = end
        incoming = old[index - 1] if index else it["start"]
        same = bool(stop_patch is not None and place.get("id") == old[index].get("id") and place.get("location") == old[index].get("location"))
        targets = [(incoming, place)]
        if index + 1 < len(old):
            targets.append((place, old[index + 1]))
        if any(coordinates(p.get("location")) is None for pair in targets for p in pair):
            _fail(422, "相邻站点缺少位置，暂时不能计算替换后的路线。")
        routes = ([deepcopy(old[index]["travel"])] + ([deepcopy(old[index + 1]["travel"])] if index + 1 < len(old) else [])) if same else await asyncio.gather(*(amap.route_between(a, b, it.get("transport") or "auto", it.get("city") or "上海") for a, b in targets))
        for route in routes:
            _duration(route)
    except HTTPException:
        raise
    except Exception:
        _fail(502, "替换后的路线暂时没算出来，原行程没有改变。")
    new = deepcopy(old[index]) if same else {k: deepcopy(place[k]) for k in ("id", "name", "icon", "category", "typecode", "type_full", "tags", "address", "location", "rating", "cost_per_person", "photo", "links", "access", "fixed_start", "fixed_end", "fixed_start_at", "fixed_end_at") if k in place}
    patch = stop_patch or {}
    note_fields = saved_note(patch)
    if not note_fields:
        if same:
            # 只调时间时不认证或迁移旧备注；这一站及其来源原样保留。
            note_fields = {key: deepcopy(old[index][key]) for key in ("note", "note_source") if key in old[index]}
        elif old[index].get("note_source") == "user":
            note_fields = saved_note(old[index])
        else:
            note_fields = automatic_note(place)
    new.pop("note_source", None)
    new.pop("note", None)
    new.update(kind=place.get("kind", "place"), index=index + 1, stay_min=patch.get("stay_min") or old[index]["stay_min"],
               **note_fields, travel=routes[0])
    stops[index] = new
    if index + 1 < len(stops):
        stops[index + 1]["travel"] = routes[1]
        if not same:
            stops[index + 1].pop("along", None)  # 原顺路店依赖旧路线，不能继续冒充顺路。
    warnings = []
    if not _number(place.get("cost_per_person")):
        warnings.append("这个地点没有人均花费资料，预计花费还不完整，请确认预算。")
    previous_end = minute(old[index - 1]["end"]) if index else departure
    for i in range(index, len(stops)):
        stop, was = stops[i], old[i]
        arrival = previous_end + _duration(stop.get("travel"))
        begin = max(minute(was["start"]), math.ceil(arrival / 5) * 5)
        window = None
        if stop.get("kind") == "event":
            event = storage.get_event(stop.get("id", ""))
            if isinstance(event, dict) and stop.get("id") and event.get("id") == stop["id"]:
                window = event_window(event)
            if window:
                fixed, fixed_end = window
                fixed_min = (fixed.date()-day).days*1440 + fixed.hour*60+fixed.minute
                fixed_end_min = (fixed_end.date()-day).days*1440 + fixed_end.hour*60+fixed_end.minute
                # 前夜跨日活动不能把原来23点的钟点再次当成今天23点。
                if i == index:
                    begin = max(begin, fixed_min)
        end = begin + stop["stay_min"]
        stop.update(start=clock(begin), end=clock(end), wait_min=max(0, begin-arrival))
        local_warnings = [] if i == index else list(stop.get("warnings") or [])
        info = place if i == index else storage.get_place(stop.get("id", ""))
        if i == index and same:
            cached = storage.get_place(stop.get("id", ""))
            # 只借同一编号、同一位置的原始营业资料；不覆盖原站身份或备注。
            if _same_place(cached, stop):
                info = cached
        if stop.get("kind") == "place":
            spans, hours = _hours_for_day(info or {}, day + timedelta(days=begin // 1440))
            stop["hours"] = hours
            issue = _check_hours(spans, begin % 1440, begin % 1440 + (end-begin))
            if issue:
                local_warnings.append(issue)
            if spans is None:
                local_warnings.append("开放时间尚未确认，请向地点运营方核实")
        if stop.get("kind") == "event":
            if begin > minute(was["start"]):
                local_warnings.append("到达时间比原活动安排更晚，活动场次不会随行程顺延，请确认能否参加")
            if window:
                if begin > fixed_min:
                    local_warnings.append("可能赶不上活动固定开始时间，请确认")
                if begin >= fixed_end_min:
                    local_warnings.append("预计到达时活动已经结束，请改选场次或继续调整这一站")
                elif end > fixed_end_min:
                    local_warnings.append("本站停留安排超过活动固定结束时间，请确认是否缩短停留")
            else:
                local_warnings.append("活动固定起止时间尚未核实，请确认")
        if end >= 1440:
            local_warnings.append("这段安排已跨到次日，请确认")
        stop["warnings"] = list(dict.fromkeys(local_warnings))
        warnings.extend(f"{stop['name']}：{w}" for w in stop["warnings"])
        previous_end = end
    updated["end_time"] = clock(previous_end)
    updated["total_travel_min"] = sum(_duration(s.get("travel")) for s in stops)
    updated["spend_per_person"] = sum(s.get("cost_per_person") for s in stops if _number(s.get("cost_per_person")))
    updated["costs"] = cost_breakdown(stops)
    limit = _budget_limit((request_state or {}).get("trip_request"))
    spend = updated["costs"]["total"]
    if limit and spend > limit:
        updated["over_budget"] = {"limit": limit, "spend": round(spend), "diff": round(spend-limit)}
        warnings.append(f"全程人均约 {round(spend)} 元，比预算高 {round(spend-limit)} 元，请确认")
    else:
        updated.pop("over_budget", None)
    updated["buddy_note"] = buddy_note(updated)
    # 清单体检只证明原地点、时间和路线；修改后不能继续采用旧清单的省时建议。
    # 仅撤销实际变化站的原文对应关系，未变化站及用户备注仍然保留。
    checked_fields = ("id", "name", "kind", "location", "start", "end", "stay_min", "travel")
    for stop, was in zip(stops, old):
        if any(stop.get(key) != was.get(key) for key in checked_fields):
            updated.pop("plan_check", None)
            stop.pop("asked", None)
    return updated, list(dict.fromkeys(warnings))


@router.post("/edit-context")
async def edit_context(body: dict, request: Request):
    """锁定服务器当前快照；客户端数据只用于发现旧页面，不能成为保存基线。"""
    owner = _ids(body)
    async with guard_session(*owner):
        _limit(request)
        state, it = await _current(owner)
        index = body.get("stop_index")
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(it.get("stops") or []):
            _fail(400, "请选择要编辑的那一站。")
        stop = it["stops"][index]
        if body.get("itinerary_id") != it["id"] or body.get("stop_id") != stop.get("id") or body.get("stop_name") != stop.get("name"):
            _fail(409, "行程已更新，请刷新后重新打开这一站。")
        token = _token(_edits, {"owner": owner, "revision": revision(it), "base": deepcopy(it), "index": index,
                               "days": deepcopy(state.get("itinerary_days") or {}), "request_state": deepcopy(state),
                               "budget_revision": _budget_revision(state)})
        return {"edit_token": token, "itinerary": it, "stop_index": index,
                "stop": {"id": stop.get("id"), "name": stop["name"]}}


async def edit_scope(owner, token):
    """调用方已持有聊天租约；每一轮消息重新核对，不自动套到新版行程。"""
    item = _lookup(_edits, token, owner)
    state, current = await _current(owner)
    if revision(current) != item["revision"]:
        _fail(409, "行程已变化，请重新点“编辑这一站”。")
    _check_budget(state, item.get("budget_revision"))
    return {"base": deepcopy(item["base"]), "index": item["index"], "token": token}


async def edit_proposal(owner, token, choice, *, user_text=""):
    """模型只能给本站选择；按服务器快照生成待确认方案，不能直接落库。"""
    from app.tools.events import event_as_stop, event_window
    from app.stop_notes import explicit_user_note
    item = _lookup(_edits, token, owner)
    await edit_scope(owner, token)
    if not isinstance(choice, dict) or set(choice) - {"ref", "stay_min", "note"}:
        _fail(422, "本站修改格式不正确，原行程未改变。")
    ref, stay, note = choice.get("ref", ""), choice.get("stay_min", 0), choice.get("note")
    if not isinstance(ref, str) or isinstance(stay, bool) or not isinstance(stay, int) or (stay != 0 and not 10 <= stay <= 1440):
        _fail(422, "本站地点或停留时间格式不正确，原行程未改变。")
    try:
        note = clean_text(note, max_len=300, field="本站备注") if note is not None else None
    except ValueError as error:
        _fail(422, str(error))
    # 独立核对网页收到的真实消息；工具返回“用户备注”不是手写凭证。
    if note is not None and not explicit_user_note(note, user_text, index=item["index"]):
        note = None
    old = item["base"]["stops"][item["index"]]
    if not ref.strip() or ref.strip() == old.get("id"):
        place = deepcopy(old)
    else:
        ref = ref.strip()
        event = storage.get_event(ref)
        if event:
            window = event_window(event)
            if not window or event.get("id") != ref:
                _fail(422, "这个活动的固定起止时间尚未核实，请选择资料完整的场次。")
            try:
                day = date.fromisoformat(item["base"]["date"])
            except (TypeError, ValueError):
                _fail(422, "原行程日期不完整，请先核对行程。")
            start, end = window
            end_min = (end.date()-day).days*1440 + end.hour*60+end.minute
            # 按北京时间和日期交集判断；不能用UTC日期前缀误拒或选错一天。
            if start.date() > day or end_min <= 0:
                _fail(422, "这个活动不是行程当天的场次，请选择当天活动。")
            place = event_as_stop(event)
        else:
            place = storage.get_place(ref)
            if not place:
                _fail(422, "找不到这个地点的真实资料，请先查询后再选择。")
            place = {**place, "kind": "place"}
    same_place = place.get("id") == old.get("id") and place.get("location") == old.get("location")
    same_stay = not stay or stay == old.get("stay_min")
    if same_place and same_stay:
        if note is None or (note == old.get("note", "") and old.get("note_source") == "user"):
            _fail(422, "这份方案没有改变本站的位置、停留或备注，请再说一下想改什么。")
        # 仅改备注不用重新算交通或营业资料，其它字段逐字保留。
        updated = deepcopy(item["base"])
        updated["stops"][item["index"]]["note"] = note
        updated["stops"][item["index"]]["note_source"] = "user"
        warnings = [f"{s['name']}：{w}" for s in updated["stops"] for w in s.get("warnings") or []]
    else:
        updated, warnings = await replacement(item["base"], item["index"], place, item["request_state"],
                                              stop_patch={"stay_min": stay, **({"note": note, "note_source": "user"} if note is not None else {})})
    await edit_scope(owner, token)
    proposal = _token(_proposals, {"owner": owner, "revision": item["revision"], "old": deepcopy(item["base"]),
                                  "itinerary": updated, "days": deepcopy(item["days"]), "applied": False,
                                  "budget_revision": item["budget_revision"]})
    return {"type": "stop_edit_preview", "edit_token": token, "proposal_token": proposal,
            "itinerary": updated, "warnings": warnings, "stop_index": item["index"],
            "change": {"old_name": old["name"], "new_name": place["name"]}}


@router.post("/replace-preview")
async def replace_preview(body: dict, request: Request):
    owner = _ids(body)
    async with guard_session(*owner):
        _limit(request)
        query = _lookup(_queries, body.get("query_token"), owner)
        state, it = await _current(owner)
        if revision(it) != query["revision"]:
            _fail(409, "行程已更新，请重新选择地点。")
        _check_budget(state, query.get("budget_revision"))
    place_id = body.get("place_id")
    place = query["places"].get(place_id) if isinstance(place_id, str) else None
    if not place:
        _fail(400, "请选择这次查询返回的地点。")
    if not place_categories.matches(place, query["category"]) or not place_categories.matches(query["metadata"], query["category"]):
        _fail(409, "地点类别已变化，请重新打开这一站。")
    updated, warnings = await replacement(it, query["index"], place, state)
    await _unchanged(owner, query["revision"], query["budget_revision"])
    change = {"old_name": it["stops"][query["index"]]["name"], "new_name": place["name"]}
    token = _token(_proposals, {"owner": owner, "revision": query["revision"], "old": deepcopy(it),
                                "itinerary": updated, "days": deepcopy(state.get("itinerary_days") or {}), "applied": False,
                                "budget_revision": query["budget_revision"]})
    return {"proposal_token": token, "category_kind": query["category_kind"], "category": place_categories.public(query["category"]),
            "itinerary": updated, "warnings": warnings, "change": change}


async def _patch(owner, proposal):
    days = {**proposal["days"], proposal["itinerary"]["date"]: proposal["itinerary"]["id"]}
    try:
        async with agent_http_client(timeout=20) as client:
            response = await client.patch(f"{AGENT_URL}/apps/{APP_NAME}/users/{owner[0]}/sessions/{owner[1]}",
                                          json={"state_delta": {"itinerary": proposal["itinerary"], "itinerary_days": days}})
            response.raise_for_status()
        return "acknowledged"
    except httpx.HTTPStatusError as error:
        return "rejected" if error.response.status_code in (400, 401, 403, 404, 405, 422) else "uncertain"
    except httpx.ConnectError:
        return "rejected"
    except (httpx.HTTPError, ValueError):
        return "uncertain"


def _journal(owner, token, proposal):
    try:
        storage.save_replacement_pending(*owner, {"token": token, "proposal": proposal})
    except Exception:
        _fail(502, "替换的核对记录暂时没同步完成，请重试核对。")


def _restore_pending(owner):
    saved = storage.get_replacement_pending(*owner)
    if saved:
        token, proposal = saved["token"], saved["proposal"]
        proposal["owner"] = owner
        proposal["pending"] = True
        _proposals[token] = proposal
        _pending[owner] = token
        block_session(*owner)
    return _pending.get(owner)


def _clear_pending(owner, proposal):
    try:
        storage.delete_replacement_pending(*owner)
    except Exception:
        _fail(502, "行程已核对，但操作记录还没同步完成，请再点一次重试核对。")
    proposal["pending"] = False
    _pending.pop(owner, None)
    unblock_session(*owner)


async def _apply(owner, token, proposal):
    state = await _state(owner)
    # 新确认及尚未发送的恢复任务都必须使用预览时的预算。
    # 已发送的请求可能已生效，仍按原协议核对，不因预算变化丢弃恢复记录或重复发送。
    if not proposal.get("pending") or proposal.get("patch_status", "not_sent") == "not_sent":
        if proposal.get("pending") and proposal.get("budget_revision") != _budget_revision(state):
            _clear_pending(owner, proposal)
        _check_budget(state, proposal.get("budget_revision"))
    current = state.get("itinerary")
    new = proposal["itinerary"]
    old_rev, new_rev = proposal["revision"], revision(new)
    actual = revision(current)
    local = storage.get_itinerary_for_user(new["id"], owner[0])
    if actual not in (old_rev, new_rev) or local is None or revision(local) not in (old_rev, new_rev):
        if _pending.get(owner) == token:
            if local is not None and revision(local) == actual:
                _clear_pending(owner, proposal)
        _fail(409, "行程已被其它操作修改，不能覆盖；请刷新后重新选择地点。")
    if proposal.get("applied") and actual == new_rev and revision(local) == new_rev:
        return {"itinerary": deepcopy(new)}
    if not proposal.get("pending"):
        # 预览之后其它日期索引可能更新；只在首次确认时取最新索引，不覆盖别的日期。
        proposal["days"] = deepcopy(state.get("itinerary_days") or {})
    proposal["pending"] = True
    try:
        storage.save_replacement_pending(*owner, {"token": token, "proposal": proposal})
    except Exception:
        proposal["pending"] = False
        _fail(502, "确认记录暂时没保存成功，请重试确认；本次没有继续写入行程。")
    _pending[owner] = token; block_session(*owner)
    if actual == old_rev:
        phase = proposal.get("patch_status", "not_sent")
        if phase == "not_sent":
            # 先记为可能已发送。进程在请求中退出时，也不能盲目重发或解除互斥。
            proposal["patch_status"] = "inflight"
            _journal(owner, token, proposal)
            proposal["patch_status"] = await _patch(owner, proposal)
            _journal(owner, token, proposal)
        state = await _state(owner)
        actual = revision(state.get("itinerary"))
        if actual == old_rev:
            if proposal.get("patch_status") == "rejected":
                _clear_pending(owner, proposal)
                proposal["patch_status"] = "not_sent"
                _fail(502, "替换请求被拒绝，原行程保留。可以重试确认。")
            raise HTTPException(502, "替换结果尚未确认，请稍后点「核对刚才的替换」。核对前不能继续修改这份行程，也可以新开行程。",
                                headers={"X-Trip-Conflict": "replacement_pending"})
        if actual != new_rev:
            _fail(409, "替换结果还没核对一致，请先重试核对。")
    if not isinstance(state.get("itinerary_days"), dict) or state["itinerary_days"].get(new["date"]) != new["id"]:
        _fail(502, "行程日期索引还没同步完成，请重试核对。")
    if revision(local) != new_rev:
        try:
            storage.save_itinerary(new, owner[1], owner[0])
        except Exception:
            _fail(502, "新行程已写入会话，本地足迹来源尚未同步。请重试核对后再继续。")
    checked = storage.get_itinerary_for_user(new["id"], owner[0])
    if checked is None or revision(checked) != new_rev:
        _fail(502, "行程记录还没核对一致，请重试核对。")
    _clear_pending(owner, proposal)
    proposal["applied"] = True
    return {"itinerary": deepcopy(new)}


@router.post("/replace-apply")
async def replace_apply(body: dict):
    owner = _ids(body)
    async with guard_session(*owner, allow_blocked=True):
        _restore_pending(owner)
        token = body.get("proposal_token")
        proposal = _lookup(_proposals, token, owner)
        if owner in _pending and _pending[owner] != token:
            raise HTTPException(409, "请先重试核对上一次替换。", headers={"X-Trip-Conflict": "replacement_pending"})
        return await _apply(owner, token, proposal)


@router.post("/replace-reconcile")
async def replace_reconcile(body: dict):
    owner = _ids(body)
    async with guard_session(*owner, allow_blocked=True):
        token = _restore_pending(owner)
        if token:
            return await _apply(owner, token, _lookup(_proposals, token, owner))
        _, it = await _current(owner)
        unblock_session(*owner)
        return {"itinerary": it}
