#!/bin/bash
# 一键启动旅行管家：智能体服务器（8080，含谷歌 ADK 调试台）+ 网页（8091）
# 用法：在终端里运行  ./start.sh    停止：按 Ctrl+C
cd "$(dirname "$0")" || exit 1
export PATH="$HOME/.local/bin:$HOME/Library/Python/3.13/bin:$PATH"

for port in 8080 8091; do
  if lsof -nP -iTCP:$port -sTCP:LISTEN >/dev/null 2>&1; then
    echo "端口 $port 已经有程序在用（可能已经启动过了）。先关掉它再运行。"
    exit 1
  fi
done

echo "启动智能体服务器（http://127.0.0.1:8080 ，调试台）…"
agents-cli playground >/tmp/travel-agent-8080.log 2>&1 &
AGENT_PID=$!
echo "启动网页（http://127.0.0.1:8091 ）…"
uv run uvicorn frontend.main:app --host 127.0.0.1 --port 8091 >/tmp/travel-web-8091.log 2>&1 &
WEB_PID=$!
trap 'echo; echo "正在停止…"; kill $AGENT_PID $WEB_PID 2>/dev/null; pkill -P $AGENT_PID 2>/dev/null; exit 0' INT TERM

for i in $(seq 1 60); do
  if lsof -nP -iTCP:8080 -sTCP:LISTEN >/dev/null 2>&1 && lsof -nP -iTCP:8091 -sTCP:LISTEN >/dev/null 2>&1; then
    echo "好了：打开 http://127.0.0.1:8091 （按 Ctrl+C 停止）"
    break
  fi
  sleep 1
done
wait
