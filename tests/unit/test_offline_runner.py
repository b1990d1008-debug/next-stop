"""验收入口不能因筛选参数或一次失败而失去隔离。"""

import argparse
import os
import socket

import pytest

from app import storage
from scripts import verify_offline as runner


def test_self_check_and_exception_cleanup(monkeypatch):
    monkeypatch.setenv("AMAP_WEB_KEY", "runner-test-sentinel")
    monkeypatch.setenv("CONTEST_API_BASE", "https://runner-test.invalid")
    monkeypatch.setenv("PYTEST_ADDOPTS", "--runner-test-must-be-cleared")
    original_path = storage.DB_PATH
    original_connect = socket.socket.connect
    with pytest.raises(RuntimeError, match="模拟一次验收失败"):
        with runner.offline_environment() as directory:
            runner._check_active_environment(directory)
            assert "PYTEST_ADDOPTS" not in os.environ
            raise RuntimeError("模拟一次验收失败")
    assert not directory.exists()
    assert storage.DB_PATH == original_path
    assert socket.socket.connect is original_connect
    assert os.environ["AMAP_WEB_KEY"] == "runner-test-sentinel"
    assert os.environ["CONTEST_API_BASE"] == "https://runner-test.invalid"
    assert os.environ["PYTEST_ADDOPTS"] == "--runner-test-must-be-cleared"


@pytest.mark.parametrize("path", ["../", "tests", "tests/eval", "app/agent.py"])
def test_reject_outside_test_scope(path):
    with pytest.raises(argparse.ArgumentTypeError, match="只能选择"):
        runner._test_path(path)


def test_allow_one_test_but_keep_model_filter():
    args = runner._arguments(["tests/integration/test_agent.py::test_agent_stream", "-k", "test_agent_stream or e2e"])
    options = runner._pytest_arguments(args)
    assert options[0].endswith("tests/integration/test_agent.py::test_agent_stream")
    assert options[options.index("-k") + 1] == "(not test_agent_stream and not e2e) and (test_agent_stream or e2e)"


def test_reject_arbitrary_pytest_options():
    with pytest.raises(SystemExit) as exit_info:
        runner._arguments(["--override-ini", "addopts=-k e2e"])
    assert exit_info.value.code == 2


def test_symlink_cannot_escape_allowed_roots(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    allowed = tmp_path / "tests" / "unit"
    allowed.mkdir(parents=True)
    monkeypatch.setattr(runner, "TEST_ROOTS", (allowed,))
    target = tmp_path / "outside.py"
    target.write_text("", encoding="utf-8")
    (allowed / "test_escape.py").symlink_to(target)
    with pytest.raises(argparse.ArgumentTypeError, match="只能选择"):
        runner._test_path("tests/unit/test_escape.py")
