"""用真实种子快照准备隔离网页验收；不运行智能体，不加载正式密钥和数据库。"""

from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import signal
import socket
import sqlite3
import sys
import tempfile
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
BLOCKED = "这是隔离验收环境，未连接模型；这里只检查已有快照和分享操作。"
ROLES = {"a": "验收甲", "b": "验收乙", "c": "验收丙"}
FORBIDDEN_PORTS = {8000, 8080, 8091}


def no_outbound(*args, **kwargs):
    raise RuntimeError("隔离验收禁止向外建立连接")


def outbound_socket(original):
    def guarded(sock, *args, **kwargs):
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            return no_outbound()
        return original(sock, *args, **kwargs)
    return guarded


def temporary_sqlite(root, connect):
    """连库前拒绝 URI、内存库和临时目录以外的路径，防止遗漏的代码读到正式库。"""
    def guarded(database, *args, **kwargs):
        path = Path(database).resolve()
        if str(database) == ":memory:" or str(database).startswith("file:") or kwargs.get("uri") or not path.is_relative_to(root):
            raise RuntimeError("隔离验收只能访问自己的临时数据库")
        return connect(database, *args, **kwargs)
    return guarded


@contextmanager
def sandbox():
    """只在这个独立进程中替换依赖；正常退出后还原补丁并删除临时库。"""
    with tempfile.TemporaryDirectory(prefix="travel-acceptance-") as directory, ExitStack() as stack:
        root = Path(directory).resolve()
        env = {k: v for k, v in os.environ.items() if not (
            any(word in k for word in ("KEY", "SECRET", "TOKEN", "CREDENTIAL"))
            or k.startswith(("AMAP_", "CONTEST_", "DEEPSEEK_", "GOOGLE_", "GEMINI_", "LIMIT_", "AGENT_"))
            or k in ("MODEL_PROVIDER", "APP_NAME", "APP_TAGLINE", "SPEED_DEFAULT")
        )}
        env["PYTHON_DOTENV_DISABLED"] = "1"
        env["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
        stack.enter_context(patch.dict(os.environ, env, clear=True))
        import dotenv
        import dotenv.main
        for module in (dotenv, dotenv.main):
            stack.enter_context(patch.object(module, "load_dotenv", return_value=False))
            stack.enter_context(patch.object(module, "dotenv_values", return_value={}))
        for name in ("connect", "connect_ex", "sendto"):
            stack.enter_context(patch.object(socket.socket, name, outbound_socket(getattr(socket.socket, name))))
        for name in ("getaddrinfo", "gethostbyname", "gethostbyname_ex", "gethostbyaddr"):
            stack.enter_context(patch.object(socket, name, no_outbound))
        stack.enter_context(patch.object(socket, "create_connection", no_outbound))
        stack.enter_context(patch.object(sqlite3, "connect", temporary_sqlite(root, sqlite3.connect)))

        from app import storage
        stack.enter_context(patch.object(storage, "DB_PATH", root / "travel.db"))
        stack.enter_context(patch.object(storage, "SEED_DIR", ROOT / "seed"))
        for flag in ("_events_synced", "_guides_synced", "_postcards_synced"):
            stack.enter_context(patch.object(storage, flag, False))
        from frontend import main, agent_client
        import httpx
        from fastapi import FastAPI, HTTPException, Request
        from fastapi.responses import HTMLResponse, JSONResponse

        for name, value in (("_quotas", {}), ("_quota_date", ""), ("QUOTAS", dict(main.DEFAULT_QUOTAS))):
            stack.enter_context(patch.object(main, name, value))
        stack.enter_context(patch.object(main, "_public_url", lambda request: str(request.base_url).rstrip("/")))

        # 只使用版本里已有的高德地点和行程；保留原日期、天气和线路，不冒充当天重新规划。
        guide = next(g for g in json.loads((ROOT / "seed/guides_editor.json").read_text()) if g["id"] == "ge-bund-night")
        sessions = {}
        roles = {}
        run_id = uuid4().hex
        for role in ROLES:
            user_id, session_id = f"sandbox-{role}", f"sandbox-session-{role}"
            itinerary = deepcopy(guide["itinerary"])
            itinerary["id"] = f"sandbox-{role}-{itinerary['date']}"
            storage.save_itinerary(itinerary, session_id, user_id)
            sessions[(user_id, session_id)] = {"id": session_id, "state": {"ui": "web", "itinerary": itinerary}, "events": []}
            roles[role] = {"user_id": user_id, "session_id": session_id}

        def agent_response(request):
            match = re.fullmatch(r"/apps/[^/]+/users/([A-Za-z0-9_-]{4,64})/sessions(?:/([A-Za-z0-9_-]{4,64}))?", request.url.path)
            if not match:
                return httpx.Response(503, json={"detail": BLOCKED})
            user_id, session_id = match.groups()
            if request.method == "GET" and session_id:
                value = sessions.get((user_id, session_id))
                return httpx.Response(200 if value else 404, json=deepcopy(value) if value else {})
            if request.method == "POST" and not session_id:
                session_id = "sandbox-" + uuid4().hex
                value = {"id": session_id, "state": {"ui": "web"}, "events": []}
                sessions[(user_id, session_id)] = value
                return httpx.Response(200, json=value)
            return httpx.Response(503, json={"detail": BLOCKED})

        transport = httpx.MockTransport(agent_response)
        def local_agent(**kwargs):
            return httpx.AsyncClient(transport=transport, trust_env=False, **kwargs)
        stack.enter_context(patch.object(main, "agent_http_client", local_agent))
        stack.enter_context(patch.object(agent_client, "agent_http_client", local_agent))

        outer = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

        @outer.middleware("http")
        async def protect(request: Request, call_next):
            if request.url.path.rstrip("/") in ("/api/chat", "/api/compare/start"):
                return JSONResponse({"detail": BLOCKED}, status_code=503)
            response = await call_next(request)
            response.headers["X-Travel-Acceptance"] = "isolated-seed-snapshot"
            response.headers["Cache-Control"] = "no-store"
            return response

        @outer.get("/_acceptance", response_class=HTMLResponse)
        def welcome():
            return """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>旅行管家 · 隔离验收入口</title>
<style>body{max-width:760px;margin:40px auto;padding:20px;font:18px/1.8 system-ui}a{display:inline-block;margin:8px}</style>
<h1>隔离验收 · 不调用模型</h1>
<p>这是已有编辑精选的真实地点快照，日期和天气保留原值，没有重新规划。数据只存临时库，退出后删除。</p>
<p>模型排程和比较已禁用；没有加载地图密钥。这里不能验收地图、速度、定位成功、手机扫码和系统分享。</p>
<p>甲、乙、丙各用独立浏览器配置或独立私密环境；普通新标签仍共享身份。
每个窗口只选一个身份，重复进入不会清空已领取记录。不要在正式 8091 页面做本轮接力测试。</p>
<a href="/_acceptance/enter/a">甲：恢复快照并领取</a>
<a href="/_acceptance/enter/b">乙：恢复快照并领取</a>
<a href="/_acceptance/enter/c">丙：恢复快照并领取</a>
<p><a href="/wall">大屏（本临时库）</a><a href="/me">足迹（本临时库）</a>
<a href="/compare">比较静态页面（禁止开始）</a></p>
<p>页面和接口沿用正式源码。验收截图必须标注“隔离环境／种子快照”，不能称为真实模型或真机验收。</p>
</html>"""

        @outer.get("/_acceptance/enter/{role}", response_class=HTMLResponse)
        def enter(role: str):
            if role not in roles:
                raise HTTPException(404, "只有甲、乙、丙三个测试身份")
            # 这个来源绑定随机端口，永远不会是正式服务的 origin。
            values = json.dumps({**roles[role], "run": run_id, "role": role})
            return """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>进入隔离验收</title>
<p id="message">正在恢复种子快照。</p><a href="/_acceptance">回隔离验收说明</a>
<script>
const fixture = """ + values + """;
const sameRun = localStorage.getItem('acceptance_run') === fixture.run;
const oldRole = localStorage.getItem('acceptance_role');
if (sameRun && oldRole && oldRole !== fixture.role) {
  document.querySelector('#message').textContent = '这个浏览器已绑定另一位验收者，请另开独立浏览器环境。普通新标签不会隔离身份。';
} else {
  if (!sameRun) {
    for (const key of Object.keys(localStorage)) if (key.startsWith('tg_')) localStorage.removeItem(key);
    for (const key of Object.keys(sessionStorage)) if (key.startsWith('tg_')) sessionStorage.removeItem(key);
  }
  localStorage.setItem('acceptance_run', fixture.run);
  localStorage.setItem('acceptance_role', fixture.role);
  localStorage.setItem('tg_user', fixture.user_id);
  if (!localStorage.getItem('tg_session')) localStorage.setItem('tg_session', fixture.session_id);
  location.replace('/');
}
</script></html>"""

        outer.mount("/", main.app)
        outer.state.fixture_roles = roles
        outer.state.fixture_itinerary = deepcopy(guide["itinerary"])
        outer.state.database_dir = root
        yield outer


def listener():
    """只让系统分配临时端口，不接受覆盖正式服务端口的选项。"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
        if sock.getsockname()[1] in FORBIDDEN_PORTS:
            raise RuntimeError("系统分配了保留端口，已退出；未启动服务")
        return sock
    except BaseException:
        sock.close()
        raise


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    sys.path.insert(0, str(ROOT))
    import uvicorn
    def terminate(*args):
        # uvicorn 退出后会重新触发原信号；让 SIGTERM 也能正常展开 with 并删除临时库。
        raise SystemExit(0)
    previous = signal.signal(signal.SIGTERM, terminate)
    try:
        with sandbox() as app, listener() as sock:
            port = sock.getsockname()[1]
            print(f"隔离验收入口：http://127.0.0.1:{port}/_acceptance", flush=True)
            print("只用于种子快照与分享操作；没有模型或地图。Ctrl+C 停止并删除临时数据。", flush=True)
            server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", access_log=False, log_level="warning"))
            server.run(sockets=[sock])
    except KeyboardInterrupt:
        # Ctrl+C 是正常收工，with 已完成清理，不把中断堆栈当成网页故障展示。
        print("已停止隔离验收，临时数据已删除。", flush=True)
    finally:
        signal.signal(signal.SIGTERM, previous)


if __name__ == "__main__":
    main()
