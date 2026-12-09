#!/bin/bash
# 一键分享旅行管家：生成一个手机扫码就能打开的 https 链接（Cloudflare 免费内网穿透）。
# 用法：./share.sh        停止分享：按 Ctrl + C
# 只把网页（8091）分享出去；智能体服务器（8080）只在本机，别人连不到。
# 注意：每次重新运行链接都会变；运行期间电脑不能关机、合盖或休眠。
cd "$(dirname "$0")" || exit 1
export PATH="$HOME/.local/bin:$HOME/Library/Python/3.13/bin:$PATH"
WEB_PORT=8091
AGENT_PORT=8080
CHECK_EVERY="${CHECK_EVERY:-20}"
# 复用求职小助手已经下载好、验证过签名的 cloudflared
CF="${CF_BIN:-../tools/cloudflared}"
mkdir -p data

if [ ! -x "$CF" ]; then
  echo "找不到内网穿透工具 $CF。先在上一级文件夹运行一次求职小助手的 ./share.sh（它会下载），或者用 CF_BIN=路径 指定。"
  exit 1
fi
if ! codesign --verify --strict "$CF" 2>/dev/null || ! codesign -dv "$CF" 2>&1 | grep -q "TeamIdentifier=68WVV388M8"; then
  echo "cloudflared 不是 Cloudflare 官方签名的程序，为了安全不运行。"
  exit 1
fi

listening() { lsof -nP -iTCP:"$1" -sTCP:LISTEN >/dev/null 2>&1; }

# 1. 智能体服务器和网页：已经开着就直接用，没开就启动
STARTED_PIDS=""
if ! listening $AGENT_PORT; then
  echo "启动智能体服务器（$AGENT_PORT）……"
  agents-cli playground > data/agent.log 2>&1 &
  STARTED_PIDS="$STARTED_PIDS $!"
fi
if ! listening $WEB_PORT; then
  echo "启动网页（$WEB_PORT）……"
  uv run uvicorn frontend.main:app --host 127.0.0.1 --port $WEB_PORT > data/web.log 2>&1 &
  STARTED_PIDS="$STARTED_PIDS $!"
fi
for _ in $(seq 1 90); do
  listening $AGENT_PORT && listening $WEB_PORT && break
  sleep 1
done
if ! listening $AGENT_PORT || ! listening $WEB_PORT; then
  echo "服务没能启动，错误信息在 data/agent.log 和 data/web.log"
  exit 1
fi

# 运行期间防止电脑自动休眠（合上盖子仍然会休眠）
caffeinate -i -w $$ &
CAFF_PID=$!
TUNNEL_PID=""
cleanup() {
  kill $TUNNEL_PID $CAFF_PID 2>/dev/null
  for p in $STARTED_PIDS; do pkill -P "$p" 2>/dev/null; kill "$p" 2>/dev/null; done
  rm -f data/share-url.txt
  echo; echo "已停止分享。"
}
trap cleanup EXIT

# 2. 内网穿透：失效了就自动换一个新链接，当前链接写在 data/share-url.txt
: > data/tunnel.log
start_tunnel() {
  START_LINE=$(wc -l < data/tunnel.log | tr -d ' ')
  "$CF" tunnel --no-autoupdate --url "http://127.0.0.1:$WEB_PORT" >> data/tunnel.log 2>&1 &
  TUNNEL_PID=$!
  URL=""
  for _ in $(seq 1 60); do
    URL=$(tail -n +"$((START_LINE + 1))" data/tunnel.log | grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' | head -1)
    [ -n "$URL" ] && return 0
    kill -0 "$TUNNEL_PID" 2>/dev/null || return 1
    sleep 1
  done
  return 1
}
tunnel_broken() {
  ! kill -0 "$TUNNEL_PID" 2>/dev/null || tail -n +"$((START_LINE + 1))" data/tunnel.log | grep -q "Tunnel not found"
}

echo "正在生成公网链接（大约 10 秒）……"
while true; do
  if ! start_tunnel; then
    echo "没能生成公网链接（可能网络不稳定），10 秒后自动重试……"
    kill "$TUNNEL_PID" 2>/dev/null
    sleep 10
    continue
  fi
  echo "$URL" > data/share-url.txt
  echo ""
  echo "=================================================="
  echo "  旅行管家公网链接：$URL"
  echo "  扫码页（放在电脑屏幕上给观众扫）：http://127.0.0.1:$WEB_PORT/share"
  echo "=================================================="
  echo "  保持这个窗口打开，按 Ctrl + C 停止分享。"
  echo "  链接失效时会自动换一个新的，新链接会显示在这里，扫码页也会跟着变。"
  echo ""
  while sleep "$CHECK_EVERY"; do
    if tunnel_broken; then
      echo "$(date '+%m-%d %H:%M') 链接失效了（电脑休眠太久或网络断过），正在换新链接……"
      kill "$TUNNEL_PID" 2>/dev/null
      wait "$TUNNEL_PID" 2>/dev/null
      break
    fi
  done
done
