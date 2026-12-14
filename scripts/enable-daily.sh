#!/usr/bin/env bash
# 恢复每天 06:30 自动更新（停止时用 scripts/disable-daily.sh）
set -euo pipefail
UID_N=$(id -u)
for l in com.aidaily.draft com.aidaily.catchup; do
  launchctl enable "gui/$UID_N/$l" 2>/dev/null || true
  launchctl bootstrap "gui/$UID_N" "$HOME/Library/LaunchAgents/$l.plist" 2>/dev/null || true
done
echo "✅ 已恢复每日 06:30 自动更新"
for l in com.aidaily.draft com.aidaily.catchup; do
  printf "  %-22s " "$l"
  launchctl print "gui/$UID_N/$l" >/dev/null 2>&1 && echo "运行中" || echo "未运行 ⚠️"
done
