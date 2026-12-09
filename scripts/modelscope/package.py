"""生成魔搭专用源码包；不携带 Git 历史、本机配置、数据库或参赛私有材料。"""
from __future__ import annotations

import argparse
from fnmatch import fnmatchcase
import hashlib
import json
from pathlib import Path
import re
import zipfile

ROOT = Path(__file__).resolve().parents[2]
TREES = ("app", "frontend", "seed")
FILES = {
    "pyproject.toml": "pyproject.toml",
    "uv.lock": "uv.lock",
    "scripts/modelscope/Dockerfile": "Dockerfile",
    "scripts/modelscope/dockerignore": ".dockerignore",
    "scripts/modelscope/README.md": "README.md",
    "scripts/modelscope/entrypoint.py": "scripts/modelscope/entrypoint.py",
}
EXCLUDED = {"__pycache__", "data", "logs", "node_modules", "tests"}
PRIVATE_FILES = (
    "*.pyc", "*.pyo", "*.db", "*.db-*", "*.sqlite", "*.sqlite-*",
    "*.sqlite3", "*.sqlite3-*", "*.log", "*.pem", "*.key", "*.env",
    "*-key.json", "credentials*.json",
)
SECRET = re.compile(rb"github_pat_[A-Za-z0-9_]{25,}|sk-[A-Za-z0-9]{24,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")


def collect_files(root: Path) -> dict[str, bytes]:
    """只读取发布白名单；遇到链接或疑似密钥停止，不输出敏感值。"""
    sources: dict[str, Path] = {}
    for tree in TREES:
        directory = root / tree
        if directory.is_symlink() or not directory.is_dir():
            raise ValueError(f"发布目录无效：{tree}")
        for source in sorted(directory.rglob("*")):
            relative = source.relative_to(root)
            if source.is_symlink():
                raise ValueError(f"发布包不能包含符号链接：{relative}")
            if not source.is_file():
                continue
            if any(p.startswith(".") or p in EXCLUDED for p in relative.parts):
                continue
            if any(fnmatchcase(source.name.lower(), pattern) for pattern in PRIVATE_FILES):
                continue
            sources[relative.as_posix()] = source
    for source, target in FILES.items():
        path = root / source
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"缺少正常部署文件：{source}")
        sources[target] = path
    result = {}
    for name, source in sources.items():
        content = source.read_bytes()
        if len(content) > 100 * 1024 * 1024:
            raise ValueError(f"文件过大，需另行核对LFS：{name}")
        if SECRET.search(content):
            raise ValueError(f"发现疑似凭据，停止打包：{name}")
        result[name] = content
    return result


def build_package(root: Path, output: Path) -> dict:
    files = collect_files(root)
    if output.exists():
        raise FileExistsError("发布包已存在，请指定新的输出文件，避免覆盖")
    output.parent.mkdir(parents=True, exist_ok=True)
    manifest = {name: hashlib.sha256(content).hexdigest() for name, content in sorted(files.items())}
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in sorted(files.items()):
            archive.writestr(name, content)
        archive.writestr("DEPLOY-MANIFEST.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    return {"files": len(files), "bytes": output.stat().st_size, "sha256": hashlib.sha256(output.read_bytes()).hexdigest()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build_package(ROOT, args.output), ensure_ascii=False))
