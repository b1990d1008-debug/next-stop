"""可重复的离线验收入口；只影响本次 Python 进程，不读取项目 .env。

运行全部：uv run --no-sync python scripts/verify_offline.py
入口自检：uv run --no-sync python scripts/verify_offline.py --self-check
运行专项：uv run --no-sync python scripts/verify_offline.py tests/unit/test_memory_guard.py

这个入口防止普通测试误连网络或启动服务，不是运行不可信代码的安全沙箱。
"""

import argparse
import os
import socket
import subprocess
import sys
import tempfile
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
TEST_ROOTS = (ROOT / "tests/unit", ROOT / "tests/integration")
REQUIRED_FILTER = "not test_agent_stream and not e2e"


def _blocked(*args, **kwargs):
    # 不把请求地址、参数或环境变量放进错误里，避免意外输出凭证。
    raise AssertionError("离线验收禁止真实网络连接和启动外部进程")


def _guard_socket(original):
    def guarded(sock, *args, **kwargs):
        if sock.family in (socket.AF_INET, socket.AF_INET6):
            return _blocked()
        # asyncio 的唤醒管道可能使用本进程的 socketpair，不能一并拦掉。
        return original(sock, *args, **kwargs)

    return guarded


@contextmanager
def offline_environment():
    """先隔离配置和网络，再导入项目；退出时恢复绑定并删除临时库。"""
    environment = {
        name: value for name, value in os.environ.items()
        if not name.startswith((
            "CONTEST_", "DEEPSEEK_", "AMAP_", "GEMINI_", "GOOGLE_", "OPENAI_",
            "LIMIT_", "MODEL_", "MODELSCOPE_", "PYTEST_",
        ))
        and name not in ("SPEED_DEFAULT", "AGENT_URL", "AGENT_APP_NAME", "APP_NAME", "APP_TAGLINE",
                         "NEXT_STOP_DATA_DIR", "SESSION_SERVICE_URI")
    }
    environment.update(
        MODEL_PROVIDER="contest",
        CONTEST_MODEL="gemini-4-argon",
        CONTEST_MODEL_FAST="gemini-3.8-flash",
        CONTEST_API_BASE="https://offline.invalid/v1",
        CONTEST_API_KEY="offline-placeholder",
        LITELLM_LOCAL_MODEL_COST_MAP="True",
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
    )
    with tempfile.TemporaryDirectory(prefix="travel-offline-") as directory, ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, environment, clear=True))

        import dotenv
        import dotenv.main

        for module in (dotenv, dotenv.main):
            stack.enter_context(patch.object(module, "load_dotenv", return_value=False))
            stack.enter_context(patch.object(module, "dotenv_values", return_value={}))

        for name in ("connect", "connect_ex", "bind", "sendto"):
            stack.enter_context(patch.object(socket.socket, name, _guard_socket(getattr(socket.socket, name))))
        for name in ("getaddrinfo", "gethostbyname", "gethostbyname_ex", "gethostbyaddr"):
            stack.enter_context(patch.object(socket, name, _blocked))
        # 保留 Popen 类本身，收集测试时的 Popen[str] 类型注解仍须有效。
        stack.enter_context(patch.object(subprocess.Popen, "__init__", _blocked))
        stack.enter_context(patch.object(os, "system", _blocked))

        from app import storage

        stack.enter_context(patch.object(storage, "DB_PATH", Path(directory) / "default-test.db"))
        for name in ("_events_synced", "_guides_synced", "_postcards_synced"):
            stack.enter_context(patch.object(storage, name, False))
        yield Path(directory)


def _test_path(value):
    path, separator, node = value.partition("::")
    resolved = (ROOT / path).resolve()
    if not any(resolved.is_relative_to(root) for root in TEST_ROOTS):
        raise argparse.ArgumentTypeError("只能选择本项目 tests/unit 或 tests/integration 内的测试")
    if not resolved.exists() or (resolved.is_file() and resolved.suffix != ".py"):
        raise argparse.ArgumentTypeError("测试路径不存在，或不是 Python 文件")
    return str(resolved) + (separator + node if separator else "")


def _arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("paths", nargs="*", type=_test_path, help="可选：只跑指定测试文件或目录")
    parser.add_argument("-k", "--keyword", help="进一步筛选测试；始终排除真实模型和 e2e")
    parser.add_argument("-v", "--verbose", action="store_true", help="显示每项测试结果")
    parser.add_argument("--self-check", action="store_true", help="只检查隔离入口，不跑项目测试")
    args = parser.parse_args(argv)
    if args.self_check and (args.paths or args.keyword):
        parser.error("--self-check 不能和测试路径或 -k 同时使用")
    return args


def _pytest_arguments(args):
    keyword = REQUIRED_FILTER
    if args.keyword:
        keyword = f"({keyword}) and ({args.keyword})"
    return [
        *(args.paths or [str(path) for path in TEST_ROOTS]),
        "-v" if args.verbose else "-q", "-k", keyword,
        # 不让用户全局的 pytest 插件/默认参数悄悄开网络或启动另一个服务。
        "-o", "addopts=", "-p", "pytest_asyncio.plugin",
    ]


def _check_active_environment(directory):
    from app import storage
    import dotenv

    assert storage.DB_PATH.parent == directory
    assert not os.getenv("AMAP_WEB_KEY")
    assert os.environ["CONTEST_API_BASE"] == "https://offline.invalid/v1"
    assert dotenv.load_dotenv(directory / "missing.env") is False
    assert dotenv.dotenv_values(directory / "missing.env") == {}

    def must_block(action):
        try:
            action()
        except AssertionError as error:
            assert "离线验收禁止" in str(error)
        else:
            raise AssertionError("隔离入口未拦截外部操作")

    with socket.socket() as tcp, socket.socket(type=socket.SOCK_DGRAM) as udp:
        must_block(lambda: tcp.connect(("127.0.0.1", 9)))
        must_block(lambda: tcp.connect_ex(("127.0.0.1", 9)))
        must_block(lambda: tcp.bind(("127.0.0.1", 0)))
        must_block(lambda: udp.sendto(b"offline-check", ("127.0.0.1", 9)))
    must_block(lambda: socket.getaddrinfo("offline.invalid", 443))
    must_block(lambda: subprocess.Popen(["offline-check-must-not-start"]))
    with closing(storage._connect()) as connection:
        connection.execute("SELECT count(*) FROM profiles").fetchone()
    assert storage.DB_PATH.is_file()


def main(argv=None):
    args = _arguments(argv)
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    with offline_environment() as directory:
        if args.self_check:
            _check_active_environment(directory)
            result = 0
        else:
            import pytest

            result = pytest.main(_pytest_arguments(args))
    if args.self_check:
        assert not directory.exists(), "临时验收目录没有清理"
        print("离线入口自检通过：配置隔离、禁网络/子进程、临时数据库及退出清理正常。")
    return int(result)


if __name__ == "__main__":
    raise SystemExit(main())
