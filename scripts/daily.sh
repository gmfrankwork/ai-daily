#!/usr/bin/env bash
# 每天定时跑这个脚本：生成草稿 → 打开预览 → 发通知（不自动发布）
# 半自动设计：机器负责收集，人负责拍板。
set -euo pipefail

cd "$(dirname "$0")/.."

# launchd 不会继承登录 shell 的环境变量，密钥与通知地址统一从 .env 读
if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

DATE=$(TZ=Asia/Shanghai date +%F)
LOG_DIR="data/logs"
mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/$DATE.log"

notify() {  # $1=标题 $2=正文；macOS 弹窗 + Bark + Telegram
  local title="$1" body="${2:-}"
  osascript -e "display notification \"$body\" with title \"$title\"" >/dev/null 2>&1 || true
  if [[ -n "${BARK_URL:-}" ]]; then
    local t b
    t=$(python3 -c "import urllib.parse,sys;print(urllib.parse.quote(sys.argv[1], safe=''))" "$title")
    b=$(python3 -c "import urllib.parse,sys;print(urllib.parse.quote(sys.argv[1], safe=''))" "$body")
    curl -s -m 12 -G "$BARK_URL/$t/$b" -d "group=aidaily" -d "level=active" >/dev/null || true
  fi
  if [[ -n "${TG_TOKEN:-}" && -n "${TG_CHAT:-}" ]]; then
    curl -s -m 10 -X POST "https://api.telegram.org/bot$TG_TOKEN/sendMessage" \
      -d "chat_id=$TG_CHAT" --data-urlencode "text=$title
$body" >/dev/null || true
  fi
}

echo "=== $DATE $(date '+%H:%M:%S') ===" >>"$LOG"
if uv run python -m pipeline build --publish >>"$LOG" 2>&1; then
  ZH=$(python3 -c "import json;d=json.load(open('data/daily/$DATE.json'));print(len(d['zh']))" 2>/dev/null || echo 0)
  EN=$(python3 -c "import json;d=json.load(open('data/daily/$DATE.json'));print(len(d['en']))" 2>/dev/null || echo 0)
  XN=$(python3 -c "import json,pathlib;p=pathlib.Path('data/xhot/$DATE.json');
print(len(json.load(open(p)).get('stories') or []) if p.exists() else 0)" 2>/dev/null || echo 0)
  SITE=$(grep -m1 base_url config/settings.yaml | tr -d ' "' | cut -d: -f2-)
  notify "✅ AI 日报已发布 · $DATE" "中文 $ZH / 英文 $EN / X热点 $XN
$SITE"
  open "$SITE" 2>/dev/null || true
else
  reason=$(grep -E "内容不足|拒绝发布|上传失败|Traceback" "$LOG" | tail -1)
  notify "⚠️ AI 日报未发布 · $DATE" "${reason:-生成失败}
详见 data/logs/$DATE.log"
  tail -20 "$LOG"
  exit 1
fi
