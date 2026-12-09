import importlib.util
from pathlib import Path
import zipfile

import pytest

SPEC = importlib.util.spec_from_file_location("modelscope_package", Path(__file__).resolve().parents[2] / "scripts/modelscope/package.py")
package = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(package)


@pytest.fixture
def source(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    for directory in package.TREES:
        (root / directory).mkdir()
        (root / directory / "included.txt").write_text("source")
    for name in package.FILES:
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("config")
    return root


def test_package_excludes_private_files_and_has_only_deployment_readme(source, tmp_path):
    for name in [".env", "data/travel.db", ".git/config", "docs/PROGRESS.md", "frontend/.env", "app/__pycache__/agent.pyc", "frontend/private.sqlite"]:
        p = source / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("private fixture")
    output = tmp_path / "release.zip"
    package.build_package(source, output)
    with zipfile.ZipFile(output) as archive:
        assert "DEPLOY-MANIFEST.json" in archive.namelist()
        assert set(archive.namelist()) == {f"{d}/included.txt" for d in package.TREES} | set(package.FILES.values()) | {"DEPLOY-MANIFEST.json"}
        assert all(b"private fixture" not in archive.read(name) for name in archive.namelist())


def test_symlink_is_rejected_instead_of_followed(source, tmp_path):
    private = tmp_path / "private.txt"
    private.write_text("not for upload")
    (source / "frontend/link.txt").symlink_to(private)
    with pytest.raises(ValueError, match="符号链接"):
        package.collect_files(source)


def test_missing_configuration_and_secret_stop_package(source, tmp_path):
    (source / "app/accidental.py").write_text("key = 'sk-" + "a" * 32 + "'")
    with pytest.raises(ValueError, match="疑似凭据"):
        package.build_package(source, tmp_path / "blocked.zip")
    assert not (tmp_path / "blocked.zip").exists()


def test_existing_output_is_not_overwritten(source, tmp_path):
    target = tmp_path / "existing.zip"
    target.write_bytes(b"preserve")
    with pytest.raises(FileExistsError):
        package.build_package(source, target)
    assert target.read_bytes() == b"preserve"


@pytest.mark.parametrize("name", [
    "session.db-wal", "session.db-shm", "session.db-journal",
    "session.sqlite-wal", "session.sqlite-shm", "session.sqlite3-wal",
    "session.sqlite3-shm", "secrets.env", "service-key.json",
    "credentials.json", "credentials-backup.json", "CREDENTIALS.JSON",
    "SECRETS.ENV", "SESSION.DB-WAL",
])
def test_private_sidecars_and_credentials_never_enter_upload_archive(source, tmp_path, name):
    (source / "app" / name).write_text("private content without recognizable token prefix")
    output = tmp_path / "release.zip"
    package.build_package(source, output)
    with zipfile.ZipFile(output) as archive:
        assert f"app/{name}" not in archive.namelist()
        assert all(b"private content" not in archive.read(n) for n in archive.namelist())


def test_modelscope_dockerfile_stays_slim_multistage():
    root = Path(__file__).resolve().parents[2]
    dockerfile = (root / "scripts/modelscope/Dockerfile").read_text(encoding="utf-8")
    lines = dockerfile.splitlines()
    from_indices = [i for i, line in enumerate(lines) if line.strip().startswith("FROM ")]
    assert len(from_indices) >= 2, "魔搭镜像必须保持多阶段构建，避免把 uv 和缓存带入运行层"
    assert "uv sync" not in dockerfile, "禁止回退到 uv sync，以免打入未使用的 GCP/PyArrow 重型依赖触发 FC 切换失败"
    assert "COPY --from=builder /code/.venv /code/.venv" in dockerfile
    assert "EXPOSE 7860" in dockerfile
    assert "/code/scripts/modelscope/entrypoint.py" in dockerfile

    final_stage = "\n".join(lines[from_indices[-1] + 1:])
    assert "/bin/uv" not in final_stage
    assert "uvx" not in final_stage


def test_modelscope_readme_model_description_is_consistent():
    root = Path(__file__).resolve().parents[2]
    readme = (root / "scripts/modelscope/README.md").read_text(encoding="utf-8")
    assert "MODEL_PROVIDER=deepseek" in readme
    assert "模型仍使用比赛平台的 Gemini 配置" not in readme

