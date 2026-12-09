"""魔搭单实例启动器：仅网页对外，两个服务共用挂载的持久目录。"""

import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener


PROJECT_ROOT = Path(__file__).resolve().parents[2]
WORKSPACE = Path("/mnt/workspace")
AGENT_URL = "http://127.0.0.1:18080"
WEB_URL = "http://127.0.0.1:7860"


def prepare_environment(workspace: Path = WORKSPACE) -> dict[str, str]:
    # 不自行补建挂载点，避免挂载失败时悄悄把用户资料存进容器临时层。
    if not workspace.is_dir():
        raise RuntimeError("运行时持久目录尚未挂载")
    data_dir = workspace / "next-stop"
    data_dir.mkdir(mode=0o700, exist_ok=True)
    with tempfile.TemporaryFile(dir=data_dir):
        pass
    environment = os.environ.copy()
    environment.update(
        TZ="Asia/Shanghai",
        NEXT_STOP_DATA_DIR=str(data_dir),
        # ADK的sqlite注册器去掉一根路径斜杠；四斜杠才能保留绝对路径。
        SESSION_SERVICE_URI="sqlite:///" + str(data_dir / "sessions.db"),
        AGENT_URL=AGENT_URL,
        AGENT_APP_NAME="app",
    )
    return environment


def service_commands(root: Path, environment: dict[str, str]) -> list[tuple[str, list[str]]]:
    # 明确关闭重载/多worker，保证进程内的限额与会话互斥仍按现有规则工作。
    return [
        ("智能体", [sys.executable, "-m", "google.adk.cli", "api_server", str(root),
                   "--host", "127.0.0.1", "--port", "18080", "--no-reload",
                   "--session_service_uri", environment["SESSION_SERVICE_URI"],
                   "--artifact_service_uri", "memory://"]),
        ("网页", [sys.executable, "-m", "uvicorn", "frontend.main:app",
                 "--host", "0.0.0.0", "--port", "7860", "--workers", "1"]),
    ]


def healthy() -> bool:
    """只读检查就绪，不建会话、不查询地图、不调用模型，也不读取配置接口。"""
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(Request(AGENT_URL + "/list-apps"), timeout=1.5) as response:
            apps = json.loads(response.read(65536))
            if response.status != 200 or not isinstance(apps, list) or "app" not in apps:
                return False
        with opener.open(Request(WEB_URL + "/"), timeout=1.5) as response:
            return response.status == 200 and bool(response.read(1))
    except (OSError, URLError, ValueError):
        return False


def _signal_children(children: list[subprocess.Popen], signum: int) -> None:
    # 每个子进程都创建独立组，只清理由本启动器记录的进程组，不扫描或停止其它服务。
    for child in children:
        if child.poll() is None:
            try:
                os.killpg(child.pid, signum)
            except ProcessLookupError:
                pass


def stop_children(children: list[subprocess.Popen], timeout: float = 10) -> None:
    _signal_children(children, signal.SIGTERM)
    deadline = time.monotonic() + timeout
    for child in children:
        try:
            child.wait(timeout=max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            # 超时后只结束仍存活的自家进程组，随后回收退出状态。
            _signal_children([child], signal.SIGKILL)
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                print("服务结束超时，请查看平台运行日志。", file=sys.stderr, flush=True)


def run_services(root: Path = PROJECT_ROOT, workspace: Path = WORKSPACE,
                 startup_timeout: float = 90, shutdown_timeout: float = 10) -> int:
    children = []
    stop = threading.Event()
    handlers = {}
    try:
        environment = prepare_environment(workspace)
        for signum in (signal.SIGTERM, signal.SIGINT):
            handlers[signum] = signal.getsignal(signum)
            signal.signal(signum, lambda *_: stop.set())
        for _, command in service_commands(root, environment):
            if stop.is_set():
                return 0
            children.append(subprocess.Popen(command, cwd=root, env=environment,
                                             stdin=subprocess.DEVNULL, start_new_session=True))
        deadline = time.monotonic() + startup_timeout
        ready = False
        while not stop.is_set():
            if any(child.poll() is not None for child in children):
                print("一个服务已退出，正在停止本容器的另一服务。", file=sys.stderr, flush=True)
                return 1
            if not ready:
                if time.monotonic() >= deadline:
                    print("服务启动检查超时，未进入就绪状态。", file=sys.stderr, flush=True)
                    return 1
                ready = healthy()
                if ready:
                    print("下一站已就绪，网页端口7860。", flush=True)
            stop.wait(0.25)
        return 0
    except (OSError, RuntimeError, ValueError):
        # 异常文本可能包含平台变量或凭据，启动器不把它们原样写进日志。
        print("启动失败，请核对持久目录权限和平台配置。", file=sys.stderr, flush=True)
        return 1
    finally:
        stop_children(children, timeout=shutdown_timeout)
        for signum, handler in handlers.items():
            signal.signal(signum, handler)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="只检查两个服务是否就绪")
    args = parser.parse_args(argv)
    return (0 if healthy() else 1) if args.check else run_services()


if __name__ == "__main__":
    raise SystemExit(main())
