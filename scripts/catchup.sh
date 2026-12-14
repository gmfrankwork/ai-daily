#!/usr/bin/env bash
# 兜底任务：每天 06:30 之后，只要今天还没有草稿就补跑一次。
# 由 launchd 在登录时（RunAtLoad）和每 30 分钟（StartInterval）触发，
# 解决"06:30 时电脑关机，开机后不会补跑"的问题。
set -euo pipefail

cd "$(dirname "$0")/.."

DATE=$(TZ=Asia/Shanghai date +%F)
HOUR=$(TZ=Asia/Shanghai date +%H)
MIN=$(TZ=Asia/Shanghai date +%M)
TARGET="data/daily/$DATE.json"

mkdir -p data/logs

# 还没到 06:30 就什么都不做
if [ "$HOUR" -lt 6 ] || { [ "$HOUR" -eq 6 ] && [ "$MIN" -lt 30 ]; }; then
  exit 0
fi

# 今天的草稿已经生成过（不管是 draft 还是 published），不重复跑
if [ -f "$TARGET" ]; then
  exit 0
fi

echo "=== catchup $DATE $(date '+%H:%M:%S') 今日草稿缺失，补跑 ===" >> "data/logs/$DATE.log"
exec ./scripts/daily.sh
