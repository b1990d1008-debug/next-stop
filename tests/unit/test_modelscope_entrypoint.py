"""部署启动器使用假子进程与假HTTP，默认离线入口不会启动任何服务。"""

import json
from pathlib import Path
import signal
import subprocess
from urllib.error import URLError

import pytest

from scripts.modelscope import entrypoint as entry


class FakeResponse:
    def __init__(self, body=b"ok", status=200):
        self.body, self.status = body, status

    def read(self, count):
        return self.body[:count]

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass


class FakeProcess:
    def __init__(self, pid, code=None, timeout_once=False):
        self.pid, self.code = pid, code
        self.waits = []
        self.timeout_once = timeout_once

    def poll(self):
        return self.code

    def wait(self, timeout):
        self.waits.append(timeout)
        if self.timeout_once:
            self.timeout_once = False
            raise subprocess.TimeoutExpired("fake-child", timeout)
        self.code = 0 if self.code is None else self.code
        return self.code


def fake_http(monkeypatch, responses):
    calls = []
    items = iter(responses)

    class Opener:
        def open(self, request, *, timeout):
            calls.append((request.full_url, timeout))
            item = next(items)
            if isinstance(item, BaseException):
                raise item
            return item

    monkeypatch.setattr(entry, "build_opener", lambda *_: Opener())
    return calls


@pytest.fixture
def supervisor(monkeypatch, tmp_path):
    children = [FakeProcess(90001), FakeProcess(90002)]
    launches, signals, handlers = [], [], {}
    sentinel = object()

    def launch(command, **kwargs):
        launches.append((command, kwargs))
        return children[len(launches) - 1]

    monkeypatch.setattr(entry.subprocess, "Popen", launch)
    monkeypatch.setattr(entry.os, "killpg", lambda pid, sig: signals.append((pid, sig)))
    monkeypatch.setattr(entry.signal, "getsignal", lambda _: sentinel)
    monkeypatch.setattr(entry.signal, "signal", lambda sig, handler: handlers.update({sig: handler}))
    monkeypatch.setattr(entry, "healthy", lambda: True)
    return children, launches, signals, handlers, sentinel, tmp_path


def test_persistent_layout_preserves_data_and_model_settings(tmp_path, monkeypatch):
    data = tmp_path / "next-stop"
    data.mkdir()
    business, sessions = data / "travel.db", data / "sessions.db"
    business.write_bytes(b"existing-business")
    sessions.write_bytes(b"existing-sessions")
    monkeypatch.setenv("CONTEST_MODEL", "existing-fine")
    monkeypatch.setenv("CONTEST_API_KEY", "test-placeholder")
    monkeypatch.setenv("AGENT_URL", "http://old.invalid")
    monkeypatch.setenv("TZ", "UTC")
    environment = entry.prepare_environment(tmp_path)
    assert Path(environment["NEXT_STOP_DATA_DIR"]) == data
    assert environment["SESSION_SERVICE_URI"] == "sqlite:///" + str(sessions)
    assert environment["AGENT_URL"] == "http://127.0.0.1:18080"
    assert environment["AGENT_APP_NAME"] == "app"
    assert environment["CONTEST_MODEL"] == "existing-fine"
    assert environment["CONTEST_API_KEY"] == "test-placeholder"
    assert environment["TZ"] == "Asia/Shanghai"
    assert business.read_bytes() == b"existing-business"
    assert sessions.read_bytes() == b"existing-sessions"
    assert sorted(p.name for p in data.iterdir()) == ["sessions.db", "travel.db"]
    # 仅给子进程设置配置，不修改调用者的环境。
    assert entry.os.environ["AGENT_URL"] == "http://old.invalid"


def test_absent_mount_does_not_create_fake_persistence(tmp_path):
    mount = tmp_path / "missing"
    with pytest.raises(RuntimeError):
        entry.prepare_environment(mount)
    assert not mount.exists()


def test_unwritable_mount_fails_before_launch(monkeypatch, tmp_path, capsys):
    def blocked(**kwargs):
        raise PermissionError("PRIVATE-VALUE")

    monkeypatch.setattr(entry.tempfile, "TemporaryFile", blocked)
    assert entry.run_services(workspace=tmp_path) == 1
    assert "PRIVATE-VALUE" not in capsys.readouterr().err


def test_commands_are_supported_by_installed_adk_and_use_absolute_sqlite(tmp_path):
    from google.adk.cli.cli_tools_click import main
    from google.adk.cli.service_registry import get_service_registry

    environment = entry.prepare_environment(tmp_path)
    agent, web = entry.service_commands(entry.PROJECT_ROOT, environment)
    args = agent[1][4:]
    with main.commands["api_server"].make_context("api_server", args) as context:
        assert context.params["host"] == "127.0.0.1"
        assert context.params["port"] == 18080
        assert context.params["reload"] is False
        assert context.params["with_ui"] is False
        assert context.params["a2a"] is False
        assert context.params["artifact_service_uri"] == "memory://"
        service = get_service_registry().create_session_service(context.params["session_service_uri"])
        # 检查ADK实际解析的路径；只构造服务，不创建会话或调用模型。
        assert Path(service._db_path) == tmp_path / "next-stop" / "sessions.db"
    assert web[1][web[1].index("--host") + 1] == "0.0.0.0"
    assert web[1][web[1].index("--port") + 1] == "7860"
    assert web[1][web[1].index("--workers") + 1] == "1"
    assert all("8080" not in command and "8000" not in command for _, command in (agent, web))


def test_health_only_reads_two_non_model_routes(monkeypatch):
    calls = fake_http(monkeypatch, [FakeResponse(json.dumps(["app"]).encode()), FakeResponse()])
    assert entry.main(["--check"]) == 0
    assert [url for url, _ in calls] == ["http://127.0.0.1:18080/list-apps", "http://127.0.0.1:7860/"]
    assert all(timeout == 1.5 for _, timeout in calls)


@pytest.mark.parametrize("first", [FakeResponse(b"[]"), FakeResponse(b'{"app":true}'),
                                        FakeResponse(b"invalid"), FakeResponse(b'["app"]', 503),
                                        URLError("fake offline"), TimeoutError()])
def test_agent_health_failure_stops_without_reading_config(monkeypatch, first):
    calls = fake_http(monkeypatch, [first])
    assert entry.main(["--check"]) == 1
    assert len(calls) == 1


@pytest.mark.parametrize("second", [FakeResponse(b"", 200), FakeResponse(b"error", 500), URLError("offline")])
def test_frontend_must_be_ready_too(monkeypatch, second):
    fake_http(monkeypatch, [FakeResponse(b'["app"]'), second])
    assert not entry.healthy()


@pytest.mark.parametrize("failed_index,code", [(0, 1), (1, 2), (0, 0)])
def test_child_exit_stops_other_child_and_fails(supervisor, failed_index, code):
    children, launches, signals, handlers, sentinel, tmp_path = supervisor
    children[failed_index].code = code
    assert entry.run_services(workspace=tmp_path) == 1
    assert len(launches) == 2
    survivor = children[1 - failed_index]
    assert (survivor.pid, signal.SIGTERM) in signals
    assert all(pid in {c.pid for c in children} for pid, _ in signals)
    assert all(kwargs["start_new_session"] and kwargs["stdin"] == subprocess.DEVNULL for _, kwargs in launches)
    assert all(handler is sentinel for handler in handlers.values())


def test_startup_timeout_cleans_both_children(supervisor, monkeypatch):
    children, _, signals, _, _, tmp_path = supervisor
    monkeypatch.setattr(entry, "healthy", lambda: False)
    assert entry.run_services(workspace=tmp_path, startup_timeout=0) == 1
    assert signals == [(children[0].pid, signal.SIGTERM), (children[1].pid, signal.SIGTERM)]


def test_termination_signal_cleans_services_and_restores_handlers(supervisor, monkeypatch):
    children, _, signals, handlers, sentinel, tmp_path = supervisor

    def ready_then_stop():
        handlers[signal.SIGTERM](signal.SIGTERM, None)
        return True

    monkeypatch.setattr(entry, "healthy", ready_then_stop)
    assert entry.run_services(workspace=tmp_path) == 0
    assert signals == [(children[0].pid, signal.SIGTERM), (children[1].pid, signal.SIGTERM)]
    assert handlers == {signal.SIGTERM: sentinel, signal.SIGINT: sentinel}


def test_child_crash_after_readiness_is_detected(supervisor, monkeypatch):
    children, _, signals, _, _, tmp_path = supervisor

    def ready_then_crash():
        children[1].code = 7
        return True

    monkeypatch.setattr(entry, "healthy", ready_then_crash)
    assert entry.run_services(workspace=tmp_path) == 1
    assert (children[0].pid, signal.SIGTERM) in signals


def test_second_launch_failure_cleans_first_without_leaking_exception(supervisor, monkeypatch, capsys):
    children, launches, signals, _, _, tmp_path = supervisor

    def launch(command, **kwargs):
        if launches:
            raise OSError("PRIVATE-VALUE")
        launches.append((command, kwargs))
        return children[0]

    monkeypatch.setattr(entry.subprocess, "Popen", launch)
    assert entry.run_services(workspace=tmp_path) == 1
    assert signals == [(children[0].pid, signal.SIGTERM)]
    assert "PRIVATE-VALUE" not in capsys.readouterr().err


def test_graceful_shutdown_escalates_only_unresponsive_owned_process(monkeypatch):
    children = [FakeProcess(90001, timeout_once=True), FakeProcess(90002, code=3)]
    signals = []
    monkeypatch.setattr(entry.os, "killpg", lambda pid, sig: signals.append((pid, sig)))
    entry.stop_children(children, timeout=0)
    assert signals == [(90001, signal.SIGTERM), (90001, signal.SIGKILL)]
    assert len(children[0].waits) == 2
    assert len(children[1].waits) == 1


def test_exit_between_poll_and_signal_does_not_break_cleanup(monkeypatch):
    child = FakeProcess(90001)

    def gone(*_):
        raise ProcessLookupError

    monkeypatch.setattr(entry.os, "killpg", gone)
    entry.stop_children([child])
    assert len(child.waits) == 1
