"""从项目 .env 给编程工具传入平台密钥，避免在第二个文件保存密钥。"""

import os
from pathlib import Path
import sys

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent
binary = Path.home() / ".local" / "bin" / "opencode"
values = dotenv_values(ROOT / ".env")
key = values.get("CONTEST_API_KEY")
if not key:
    raise SystemExit("请先在项目 .env 填写 CONTEST_API_KEY")
if not binary.exists():
    raise SystemExit("尚未安装 OpenCode")
env = os.environ.copy()
env["CONTEST_API_KEY"] = key
env["PATH"] = f"{Path.home() / '.local/bin'}:{Path.home() / 'Library/Python/3.13/bin'}:" + env.get("PATH", "")
# 本地工具服务不应经过代理；不影响外部模型的网络设置。
for name in ("NO_PROXY", "no_proxy"):
    env[name] = ",".join(filter(None, [env.get(name), "127.0.0.1", "localhost"]))
os.chdir(ROOT)
os.execve(str(binary), [str(binary), "--standalone", *sys.argv[1:]], env)
