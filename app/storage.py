"""本机数据，存在 data/travel.db（SQLite，不进 git）。谷歌手册第 3 步的「数据库」。

表（按 Firestore 集合的思路设计，以后可以一张表换成一个集合）：
- api_cache：高德 / 天气接口的结果缓存，省调用额度（高德搜索每月只有约 5000 次）
- places：查到过的地点（高德 POI），行程里用 id 引用，数字不用让模型重抄
- events：活动库。启动时从 seed/*.json 导入（科技周议程、黑客松等）
- itineraries：保存的行程（一天一份）
- postcard_seed_assignments：首页开场卡的私有分配记录，让新访客轮换、重复请求保留原卡
- trips：我的足迹。用户点「去过了」时给行程拍的快照（行程以后再改，足迹不跟着变）
- duel_runs：比一比的计数和用时，不保存用户信息或题目原文
"""

import json
import os
import sqlite3
import statistics
import threading
import time
from pathlib import Path
from typing import Any

from .speeds import speed_models

ROOT = Path(__file__).resolve().parent.parent


def database_path() -> Path:
    """云端可指定持久目录；未配置时仍使用原本机数据库，不迁移旧资料。"""
    configured = os.environ.get("NEXT_STOP_DATA_DIR", "").strip()
    directory = Path(configured).expanduser() if configured else ROOT / "data"
    return directory / "travel.db"


DB_PATH = database_path()
SEED_DIR = ROOT / "seed"
_lock = threading.Lock()
_events_synced = False

SCHEMA = """
CREATE TABLE IF NOT EXISTS api_cache (k TEXT PRIMARY KEY, v TEXT NOT NULL, expires REAL NOT NULL);
CREATE TABLE IF NOT EXISTS places (id TEXT PRIMARY KEY, data TEXT NOT NULL, updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY, city TEXT, date TEXT, data TEXT NOT NULL, source_file TEXT);
CREATE INDEX IF NOT EXISTS events_city_date ON events (city, date);
CREATE TABLE IF NOT EXISTS itineraries (
    id TEXT PRIMARY KEY, session_id TEXT, user_id TEXT, date TEXT, data TEXT NOT NULL, updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS profiles (user_id TEXT PRIMARY KEY, data TEXT NOT NULL, updated REAL NOT NULL);
CREATE TABLE IF NOT EXISTS replacement_pending (
    user_id TEXT NOT NULL, session_id TEXT NOT NULL, data TEXT NOT NULL, updated REAL NOT NULL,
    PRIMARY KEY (user_id, session_id)
);
CREATE TABLE IF NOT EXISTS suggestions (
    id TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    body TEXT NOT NULL,
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS plan_drafts (
    id TEXT PRIMARY KEY,
    owner_user_id TEXT NOT NULL,
    payload TEXT NOT NULL,
    created REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS guides (
    id TEXT PRIMARY KEY,                 -- 用户发布的：'g' + new_id 7 位；编辑精选：'ge-' + 英文短名
    kind TEXT NOT NULL,                  -- editor（编辑精选）| creator（达人）| user（大家的）
    visibility TEXT NOT NULL,            -- public（进列表）| link（只有拿到链接的人能看）
    title TEXT NOT NULL,
    author_name TEXT NOT NULL,
    tagline TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL,
    tags TEXT NOT NULL DEFAULT '[]',     -- JSON 数组
    cover TEXT,                          -- 封面图地址（取第一张有照片的站）
    stop_count INTEGER NOT NULL,
    duration_min INTEGER NOT NULL,       -- 从出发到结束一共多少分钟
    spend_per_person REAL NOT NULL DEFAULT 0,
    start_time TEXT NOT NULL,            -- HH:MM
    recipe TEXT NOT NULL,                -- JSON，见 5.3，"照着玩"时用它重新算
    itinerary TEXT NOT NULL,             -- JSON，发布时的行程快照，用来直接展示
    owner_user_id TEXT,                  -- 只用于"本人可删除"，永远不对外返回
    uses INTEGER NOT NULL DEFAULT 0,     -- 多少人照着玩过
    hidden INTEGER NOT NULL DEFAULT 0,
    created REAL NOT NULL,
    updated REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS guides_list ON guides (visibility, hidden, kind);
CREATE TABLE IF NOT EXISTS postcards (
    code TEXT PRIMARY KEY,               -- new_id("", 8)；种子明信片是 'seed-' + 序号
    kind TEXT NOT NULL,                  -- friend（寄给朋友，凭链接打开）| next（留给下一位，排队发）| seed（管家的开场明信片）
    from_name TEXT NOT NULL,
    note TEXT NOT NULL,
    place TEXT NOT NULL,                 -- JSON：那一站的快照，见 7.3
    city TEXT NOT NULL,
    guide_id TEXT,                       -- 附带的完整行程（仅链接可见的攻略），可为空
    parent_code TEXT,                    -- 寄出的人自己收到的那张明信片，可为空
    depth INTEGER NOT NULL DEFAULT 1,    -- 这是接力的第几站
    owner_user_id TEXT NOT NULL,         -- 永不对外返回
    claimed_by TEXT,                     -- next 类型：被谁领走了
    claimed_at REAL,
    opened INTEGER NOT NULL DEFAULT 0,
    hidden INTEGER NOT NULL DEFAULT 0,
    created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS postcards_queue ON postcards (kind, claimed_by, hidden, created);
CREATE TABLE IF NOT EXISTS postcard_seed_assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL UNIQUE,
    seed_code TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS trips (
    id TEXT PRIMARY KEY,                 -- 't' + new_id 9 位
    user_id TEXT NOT NULL,
    itinerary_id TEXT NOT NULL,          -- 来自哪份行程；同一个人同一份行程只留一条
    date TEXT NOT NULL,                  -- 行程那天，YYYY-MM-DD
    city TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    data TEXT NOT NULL,                  -- 记下那一刻的整份行程（JSON，结构同 §2.3）
    rating INTEGER NOT NULL DEFAULT 0,   -- 0 = 没打分；1–5 颗心
    note TEXT NOT NULL DEFAULT '',       -- 一句感想，最多 60 字
    created REAL NOT NULL,
    updated REAL NOT NULL,
    UNIQUE (user_id, itinerary_id)
);
CREATE INDEX IF NOT EXISTS trips_user_date ON trips (user_id, date);
CREATE TABLE IF NOT EXISTS duel_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    pair_id TEXT NOT NULL,              -- 一场比赛的编号，两条记录共用
    speed TEXT NOT NULL,                -- fast | fine
    model TEXT NOT NULL,                -- 平台回报的真实模型名
    prompt_key TEXT NOT NULL,           -- p1 | p2 | p3 | custom（自己出的题只记 custom，不存题目原文）
    ok INTEGER NOT NULL,                -- 1 = 出了行程而且没报错
    itinerary_seconds REAL,             -- 从发出到出行程；没出就是 NULL
    seconds REAL NOT NULL,
    tool_calls INTEGER NOT NULL, searches INTEGER NOT NULL,
    stops INTEGER NOT NULL, warnings INTEGER NOT NULL, along INTEGER NOT NULL,
    UNIQUE (pair_id, speed)
);
"""


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.executescript(SCHEMA)
    return conn


# ---------- 私密建议：只从本机读取，没有网页查询接口 ----------
def get_suggestion(suggestion_id: str) -> dict | None:
    with _lock, _connect() as conn:
        row = conn.execute("SELECT id, category, body, created FROM suggestions WHERE id = ?", (suggestion_id,)).fetchone()
    return dict(zip(("id", "category", "body", "created"), row)) if row else None


def save_suggestion(suggestion_id: str, category: str, body: str) -> None:
    with _lock, _connect() as conn:
        row = conn.execute("SELECT category, body FROM suggestions WHERE id = ?", (suggestion_id,)).fetchone()
        if row:
            if row != (category, body):
                raise ValueError("这份建议已提交过，请重新打开建议箱再写一份")
            return
        conn.execute("INSERT INTO suggestions (id, category, body, created) VALUES (?, ?, ?, ?)",
                     (suggestion_id, category, body, time.time()))


def list_suggestions(limit: int = 20) -> list[dict]:
    with _lock, _connect() as conn:
        rows = conn.execute("SELECT id, category, body, created FROM suggestions ORDER BY created DESC, id LIMIT ?",
                            (max(1, min(int(limit), 200)),)).fetchall()
    return [dict(zip(("id", "category", "body", "created"), row)) for row in rows]


# ---------- 本人的规划清单：不进入公开攻略或模型消息 ----------
def save_plan_draft(draft_id: str, owner_user_id: str, payload: dict) -> None:
    if not isinstance(owner_user_id, str) or not owner_user_id:
        raise ValueError("清单缺少所属用户")
    with _lock, _connect() as conn:
        changed = conn.execute(
            "INSERT INTO plan_drafts (id, owner_user_id, payload, created) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET payload = excluded.payload "
            "WHERE plan_drafts.owner_user_id = excluded.owner_user_id",
            (draft_id, owner_user_id, json.dumps(payload, ensure_ascii=False), time.time()),
        )
        if not changed.rowcount:
            raise ValueError("不能覆盖其他人的清单")


def get_plan_draft(draft_id: str) -> dict | None:
    """只供本机内部存取；工具和网页必须使用带所属用户限定的读取。"""
    with _lock, _connect() as conn:
        row = conn.execute("SELECT payload FROM plan_drafts WHERE id = ?", (draft_id,)).fetchone()
    return json.loads(row[0]) if row else None


def get_plan_draft_for_owner(draft_id: str, owner_user_id: str) -> dict | None:
    if not isinstance(owner_user_id, str) or not owner_user_id:
        return None
    with _lock, _connect() as conn:
        row = conn.execute("SELECT payload FROM plan_drafts WHERE id = ? AND owner_user_id = ?",
                           (draft_id, owner_user_id)).fetchone()
    return json.loads(row[0]) if row else None


# ---------- 接口缓存 ----------
def cache_get(key: str) -> Any | None:
    with _lock, _connect() as conn:
        row = conn.execute("SELECT v, expires FROM api_cache WHERE k = ?", (key,)).fetchone()
    if not row or row[1] < time.time():
        return None
    return json.loads(row[0])


def cache_set(key: str, value: Any, ttl_seconds: float) -> None:
    with _lock, _connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO api_cache (k, v, expires) VALUES (?, ?, ?)",
            (key, json.dumps(value, ensure_ascii=False), time.time() + ttl_seconds),
        )


# ---------- 地点 ----------
def save_places(places: list[dict]) -> None:
    now = time.time()
    with _lock, _connect() as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO places (id, data, updated) VALUES (?, ?, ?)",
            [(p["id"], json.dumps(p, ensure_ascii=False), now) for p in places if p.get("id")],
        )


def get_place(place_id: str) -> dict | None:
    with _lock, _connect() as conn:
        row = conn.execute("SELECT data FROM places WHERE id = ?", (place_id,)).fetchone()
    return json.loads(row[0]) if row else None


# ---------- 活动库 ----------
def _sync_events() -> None:
    """把 seed/*.json 里的活动导入 events 表（每个进程第一次查询时做一次）。"""
    global _events_synced
    if _events_synced:
        return
    rows = []
    for f in sorted(SEED_DIR.glob("events_*.json")):
        for e in json.loads(f.read_text(encoding="utf-8")):
            rows.append((e["id"], e.get("city", ""), e["start"][:10], json.dumps(e, ensure_ascii=False), f.name))
    with _lock, _connect() as conn:
        files = sorted({r[4] for r in rows})
        if files:
            conn.execute(
                f"DELETE FROM events WHERE source_file IN ({','.join('?' * len(files))})", files
            )
        conn.executemany(
            "INSERT OR REPLACE INTO events (id, city, date, data, source_file) VALUES (?, ?, ?, ?, ?)", rows
        )
    _events_synced = True


def query_events(city: str, date: str, *, include_other_dates: bool = False) -> list[dict]:
    _sync_events()
    with _lock, _connect() as conn:
        rows = conn.execute(
            "SELECT data FROM events WHERE city = ?" if include_other_dates else
            "SELECT data FROM events WHERE city = ? AND date = ?",
            (city,) if include_other_dates else (city, date),
        ).fetchall()
    return [json.loads(r[0]) for r in rows]


def get_event(event_id: str) -> dict | None:
    _sync_events()
    with _lock, _connect() as conn:
        row = conn.execute("SELECT data FROM events WHERE id = ?", (event_id,)).fetchone()
    return json.loads(row[0]) if row else None


def save_events(events: list[dict], *, source_file: str) -> None:
    """保存一次真实来源快照，只替换同来源活动，不影响种子活动。"""
    rows = [(event["id"], event.get("city", ""), event["start"][:10],
             json.dumps(event, ensure_ascii=False), source_file) for event in events]
    with _lock, _connect() as conn:
        conn.execute("DELETE FROM events WHERE source_file = ?", (source_file,))
        conn.executemany(
            "INSERT OR REPLACE INTO events (id, city, date, data, source_file) VALUES (?, ?, ?, ?, ?)", rows
        )


# ---------- 行程 ----------
def save_itinerary(itinerary: dict, session_id: str, user_id: str) -> None:
    with _lock, _connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO itineraries (id, session_id, user_id, date, data, updated)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                itinerary["id"],
                session_id,
                user_id,
                itinerary["date"],
                json.dumps(itinerary, ensure_ascii=False),
                time.time(),
            ),
        )


def get_itinerary(itinerary_id: str) -> dict | None:
    with _lock, _connect() as conn:
        row = conn.execute("SELECT data FROM itineraries WHERE id = ?", (itinerary_id,)).fetchone()
    return json.loads(row[0]) if row else None


# ---------- 长期偏好 ----------
def save_profile(user_id: str, profile: dict) -> None:
    with _lock, _connect() as conn:
        if profile:
            conn.execute(
                "INSERT OR REPLACE INTO profiles (user_id, data, updated) VALUES (?, ?, ?)",
                (user_id, json.dumps(profile, ensure_ascii=False), time.time()),
            )
        else:
            conn.execute("DELETE FROM profiles WHERE user_id = ?", (user_id,))


def get_profile(user_id: str) -> dict:
    with _lock, _connect() as conn:
        row = conn.execute("SELECT data FROM profiles WHERE user_id = ?", (user_id,)).fetchone()
    return json.loads(row[0]) if row else {}


def save_replacement_pending(user_id: str, session_id: str, data: dict) -> None:
    """先持久记录用户已确认的替换，再向另一服务写入，重启后仍可对账。"""
    with _lock, _connect() as conn:
        conn.execute("INSERT OR REPLACE INTO replacement_pending VALUES (?, ?, ?, ?)",
                     (user_id, session_id, json.dumps(data, ensure_ascii=False), time.time()))


def get_replacement_pending(user_id: str, session_id: str) -> dict | None:
    with _lock, _connect() as conn:
        row = conn.execute("SELECT data FROM replacement_pending WHERE user_id=? AND session_id=?",
                           (user_id, session_id)).fetchone()
    return json.loads(row[0]) if row else None


def delete_replacement_pending(user_id: str, session_id: str) -> None:
    with _lock, _connect() as conn:
        conn.execute("DELETE FROM replacement_pending WHERE user_id=? AND session_id=?", (user_id, session_id))


# ---------- 攻略和接力明信片 ----------
_guides_synced = False
_postcards_synced = False
_GUIDE_JSON = ("tags", "recipe", "itinerary")


def _record(row, json_fields: tuple[str, ...]) -> dict | None:
    if row is None:
        return None
    result = dict(row)
    for key in json_fields:
        result[key] = json.loads(result[key])
    return result


def _save_record(conn, table: str, record: dict, json_fields: tuple[str, ...]) -> None:
    # 列名只取建表定义，值全部绑定参数，避免将外部文字拼成 SQL。
    allowed = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
    values = {k: v for k, v in record.items() if k in allowed}
    for key in json_fields:
        if key in values:
            values[key] = json.dumps(values[key], ensure_ascii=False)
    conn.execute(
        f"INSERT OR REPLACE INTO {table} ({','.join(values)}) VALUES ({','.join('?' for _ in values)})",
        list(values.values()),
    )


def save_guide(guide: dict) -> None:
    with _lock, _connect() as conn:
        _save_record(conn, "guides", guide, _GUIDE_JSON)


def sync_seed_guides() -> None:
    global _guides_synced
    with _lock, _connect() as conn:
        if _guides_synced:
            return
        source = SEED_DIR / "guides_editor.json"
        if source.exists():
            for guide in json.loads(source.read_text(encoding="utf-8")):
                old = conn.execute("SELECT uses, hidden FROM guides WHERE id = ?", (guide["id"],)).fetchone()
                if old:
                    guide.update(uses=old[0], hidden=old[1])
                _save_record(conn, "guides", guide, _GUIDE_JSON)
        _guides_synced = True


def get_guide(guide_id: str) -> dict | None:
    sync_seed_guides()
    with _lock, _connect() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM guides WHERE id = ?", (guide_id,)).fetchone()
    return _record(row, _GUIDE_JSON)


def list_guides(*, kinds: list[str] | None = None, tag: str = "", sort: str = "hot",
                limit: int = 30, ids: list[str] | None = None, city: str = "") -> list[dict]:
    sync_seed_guides()
    clauses, args = ["hidden = 0"], []
    if city:
        clauses.append("city = ?")
        args.append(city)
    if ids is None:
        clauses.append("visibility = 'public'")
    else:
        clauses.append(f"id IN ({','.join('?' for _ in ids)})")
        args.extend(ids)
    if kinds is not None:
        clauses.append(f"kind IN ({','.join('?' for _ in kinds)})")
        args.extend(kinds)
    if tag:
        clauses.append("EXISTS (SELECT 1 FROM json_each(guides.tags) WHERE value = ?)")
        args.append(tag)
    order = "created DESC" if sort == "new" else "uses DESC, created DESC"
    with _lock, _connect() as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            f"SELECT * FROM guides WHERE {' AND '.join(clauses)} ORDER BY {order} LIMIT ?",
            [*args, limit],
        ).fetchall()
    return [_record(row, _GUIDE_JSON) for row in rows]


def list_all_guides() -> list[dict]:
    """仅供本地管理脚本使用；网页必须使用有可见性筛选的 list_guides。"""
    sync_seed_guides()
    with _lock, _connect() as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM guides ORDER BY created DESC").fetchall()
    return [_record(row, _GUIDE_JSON) for row in rows]


def bump_guide_uses(guide_id: str) -> None:
    with _lock, _connect() as conn:
        conn.execute("UPDATE guides SET uses = uses + 1 WHERE id = ?", (guide_id,))


def set_guide_flags(guide_id: str, *, hidden: bool | None = None, kind: str | None = None) -> bool:
    values = {}
    if hidden is not None:
        values["hidden"] = int(hidden)
    if kind is not None:
        values["kind"] = kind
    if not values:
        return get_guide(guide_id) is not None
    with _lock, _connect() as conn:
        return conn.execute(
            f"UPDATE guides SET {','.join(k + ' = ?' for k in values)} WHERE id = ?",
            [*values.values(), guide_id],
        ).rowcount > 0


def delete_guide(guide_id: str, owner_user_id: str) -> bool:
    with _lock, _connect() as conn:
        return conn.execute("DELETE FROM guides WHERE id = ? AND owner_user_id = ?",
                            (guide_id, owner_user_id)).rowcount > 0


def save_postcard(card: dict) -> None:
    with _lock, _connect() as conn:
        _save_record(conn, "postcards", card, ("place",))


def sync_seed_postcards() -> None:
    global _postcards_synced
    with _lock, _connect() as conn:
        if _postcards_synced:
            return
        source = SEED_DIR / "postcards_seed.json"
        if source.exists():
            for card in json.loads(source.read_text(encoding="utf-8")):
                # 重新导入时留住"打开过几次、有没有被收回"：不然每次重启，收回的种子明信片又会被发出去
                old = conn.execute("SELECT opened, hidden FROM postcards WHERE code = ?", (card["code"],)).fetchone()
                kept = {"opened": old[0], "hidden": old[1]} if old else {}
                _save_record(conn, "postcards", {**card, "kind": "seed", **kept}, ("place",))
        _postcards_synced = True


def get_postcard(code: str) -> dict | None:
    sync_seed_postcards()
    with _lock, _connect() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM postcards WHERE code = ?", (code,)).fetchone()
    return _record(row, ("place",))


def bump_postcard_opened(code: str) -> None:
    with _lock, _connect() as conn:
        conn.execute("UPDATE postcards SET opened = opened + 1 WHERE code = ?", (code,))


def claim_next_postcard(user_id: str) -> dict | None:
    with _lock, _connect() as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM postcards WHERE claimed_by = ? ORDER BY claimed_at LIMIT 1",
                           (user_id,)).fetchone()
        if row is None:
            row = conn.execute(
                "SELECT * FROM postcards WHERE kind = 'next' AND claimed_by IS NULL "
                "AND hidden = 0 AND owner_user_id != ? ORDER BY created LIMIT 1", (user_id,),
            ).fetchone()
            if row:
                conn.execute("UPDATE postcards SET claimed_by = ?, claimed_at = ? WHERE code = ?",
                             (user_id, time.time(), row["code"]))
                row = conn.execute("SELECT * FROM postcards WHERE code = ?", (row["code"],)).fetchone()
    return _record(row, ("place",))


def assign_seed_postcard(user_id: str) -> dict | None:
    """没有可领接力卡时，按访客轮换开场卡；分配记录不放进公开明信片。"""
    sync_seed_postcards()
    with _lock, _connect() as conn:
        conn.row_factory = sqlite3.Row
        # 多个服务实例也必须排队完成查旧卡和分配，不能只靠进程内的锁。
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT p.* FROM postcard_seed_assignments AS a "
            "JOIN postcards AS p ON p.code = a.seed_code "
            "WHERE a.user_id = ? AND p.kind = 'seed' AND p.hidden = 0", (user_id,),
        ).fetchone()
        if row is not None:
            return _record(row, ("place",))

        seeds = conn.execute(
            "SELECT * FROM postcards WHERE kind = 'seed' AND hidden = 0 ORDER BY code",
        ).fetchall()
        if not seeds:
            return None
        last = conn.execute(
            "SELECT seed_code FROM postcard_seed_assignments ORDER BY id DESC LIMIT 1",
        ).fetchone()
        # 按编号往后走，跳过收回的卡；发到末尾再从第一张开始。
        last_code = last["seed_code"] if last else ""
        row = next((seed for seed in seeds if seed["code"] > last_code), seeds[0])
        # 旧卡被收回才重分配；自增序号同时保存进度，重启后不从头发。
        conn.execute("DELETE FROM postcard_seed_assignments WHERE user_id = ?", (user_id,))
        conn.execute(
            "INSERT INTO postcard_seed_assignments (user_id, seed_code) VALUES (?, ?)",
            (user_id, row["code"]),
        )
    return _record(row, ("place",))


def postcard_chain(code: str, limit: int = 8) -> list[dict]:
    chain, seen = [], set()
    while code and code not in seen and len(chain) < limit:
        seen.add(code)
        card = get_postcard(code)
        if card is None:
            break
        if card["hidden"]:
            card["from_name"] = "一位旅行者"
        chain.append(card)
        code = card["parent_code"]
    return list(reversed(chain))


def list_postcards(*, kinds: list[str] | None = None, limit: int = 20,
                   include_hidden: bool = False) -> list[dict]:
    sync_seed_postcards()
    kinds = ["friend", "next"] if kinds is None else kinds
    hidden = "" if include_hidden else " AND hidden = 0"
    with _lock, _connect() as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            f"SELECT * FROM postcards WHERE kind IN ({','.join('?' for _ in kinds)})"
            f"{hidden} ORDER BY created DESC LIMIT ?", [*kinds, limit],
        ).fetchall()
    return [_record(row, ("place",)) for row in rows]


def set_postcard_hidden(code: str, hidden: bool) -> bool:
    with _lock, _connect() as conn:
        return conn.execute("UPDATE postcards SET hidden = ? WHERE code = ?",
                            (int(hidden), code)).rowcount > 0


def wall_stats() -> dict:
    from datetime import datetime, time as day_time, timedelta
    from zoneinfo import ZoneInfo

    today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
    start = datetime.combine(today, day_time(), ZoneInfo("Asia/Shanghai"))
    with _lock, _connect() as conn:
        total, longest = conn.execute(
            "SELECT count(*), coalesce(max(depth), 0) FROM postcards WHERE kind != 'seed' AND hidden = 0"
        ).fetchone()
        guides = conn.execute(
            "SELECT count(*) FROM guides WHERE kind IN ('user', 'creator') AND hidden = 0"
        ).fetchone()[0]
        itineraries = conn.execute(
            "SELECT count(*) FROM itineraries WHERE updated >= ? AND updated < ?",
            (start.timestamp(), (start + timedelta(days=1)).timestamp()),
        ).fetchone()[0]
    return {"postcards_total": total, "longest_chain": longest,
            "guides_total": guides, "itineraries_today": itineraries}


# ---------- 我的足迹 ----------
_TRIP_JSON = ("data",)


def get_itinerary_for_user(itinerary_id: str, user_id: str) -> dict | None:
    """只有这份行程是这个人的才返回，别人的行程编号拿不到东西。"""
    with _lock, _connect() as conn:
        row = conn.execute(
            "SELECT data FROM itineraries WHERE id = ? AND user_id = ?", (itinerary_id, user_id)
        ).fetchone()
    return json.loads(row[0]) if row else None


def list_user_itineraries(user_id: str, until_date: str) -> list[dict]:
    """这个人 until_date（含）之前的全部行程，从新到旧。"""
    with _lock, _connect() as conn:
        rows = conn.execute(
            "SELECT data FROM itineraries WHERE user_id = ? AND date <= ? ORDER BY date DESC, updated DESC",
            (user_id, until_date),
        ).fetchall()
    return [json.loads(r[0]) for r in rows]


def save_trip(trip: dict) -> dict:
    """按（谁、哪份行程）存一条足迹。已经记过：只换快照，编号、打的心、写的感想都留着。"""
    with _lock, _connect() as conn:
        conn.row_factory = sqlite3.Row
        old = conn.execute(
            "SELECT id, created, rating, note FROM trips WHERE user_id = ? AND itinerary_id = ?",
            (trip["user_id"], trip["itinerary_id"]),
        ).fetchone()
        record = {**trip, **(dict(old) if old else {})}
        _save_record(conn, "trips", record, _TRIP_JSON)
        row = conn.execute("SELECT * FROM trips WHERE id = ?", (record["id"],)).fetchone()
    return _record(row, _TRIP_JSON)


def list_trips(user_id: str) -> list[dict]:
    with _lock, _connect() as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT * FROM trips WHERE user_id = ? ORDER BY date DESC, created DESC", (user_id,)
        ).fetchall()
    return [_record(row, _TRIP_JSON) for row in rows]


def get_trip(trip_id: str, user_id: str) -> dict | None:
    with _lock, _connect() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM trips WHERE id = ? AND user_id = ?", (trip_id, user_id)).fetchone()
    return _record(row, _TRIP_JSON)


def update_trip(trip_id: str, user_id: str, *, rating: int | None = None, note: str | None = None) -> dict | None:
    """只改传进来的那几项；不是这个人的足迹返回 None。"""
    values = {key: value for key, value in (("rating", rating), ("note", note)) if value is not None}
    if values:
        with _lock, _connect() as conn:
            conn.execute(
                f"UPDATE trips SET {','.join(k + ' = ?' for k in values)} WHERE id = ? AND user_id = ?",
                [*values.values(), trip_id, user_id],
            )
    return get_trip(trip_id, user_id)


def delete_trip(trip_id: str, user_id: str) -> bool:
    with _lock, _connect() as conn:
        return conn.execute("DELETE FROM trips WHERE id = ? AND user_id = ?", (trip_id, user_id)).rowcount > 0


# ---------- 比一比 ----------
_DUEL_FIELDS = (
    "ts", "pair_id", "speed", "model", "prompt_key", "ok", "itinerary_seconds", "seconds",
    "tool_calls", "searches", "stops", "warnings", "along",
)


def add_duel_run(row: dict) -> None:
    """只保存程序计数；即使传入题目、用户编号或 IP，也不会存进成绩表。"""
    with _lock, _connect() as conn:
        conn.execute(
            f"INSERT OR REPLACE INTO duel_runs ({','.join(_DUEL_FIELDS)})"
            f" VALUES ({','.join('?' for _ in _DUEL_FIELDS)})",
            [row[field] for field in _DUEL_FIELDS],
        )


def speed_typical(speed: str, limit: int = 20) -> float | None:
    """主页面的通常用时：仅看最近成功出行程的记录，不足三次先不下结论。"""
    with _lock, _connect() as conn:
        rows = conn.execute(
            "SELECT itinerary_seconds FROM duel_runs WHERE speed = ? AND ok = 1"
            " AND itinerary_seconds IS NOT NULL ORDER BY ts DESC, id DESC LIMIT ?", (speed, limit),
        ).fetchall()
    return round(statistics.median(row[0] for row in rows), 1) if len(rows) >= 3 else None


def duel_summary() -> dict:
    """成功率按全部记录算；速度和工具次数只比较同场且双方都成功的样本。"""
    with _lock, _connect() as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM duel_runs ORDER BY ts DESC, id DESC").fetchall()
    sides = {speed: [row for row in rows if row["speed"] == speed] for speed in ("fast", "fine")}
    paired = ({row["pair_id"] for row in sides["fast"] if row["ok"] == 1}
              & {row["pair_id"] for row in sides["fine"] if row["ok"] == 1})
    summary = {"pairs": len(paired)}
    models = speed_models()
    for speed, runs in sides.items():
        matched = [row for row in runs if row["pair_id"] in paired]
        summary[speed] = {
            "model": runs[0]["model"] if runs else models.get(speed, ""),
            "runs": len(runs), "ok": sum(row["ok"] == 1 for row in runs),
            "median_seconds": round(statistics.median(row["itinerary_seconds"] for row in matched), 1)
            if matched else None,
            **{f"avg_{field}": round(statistics.mean(row[field] for row in matched), 1)
               if matched else None for field in ("searches", "stops", "along", "warnings")},
        }
    return summary
