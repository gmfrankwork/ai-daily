#!/usr/bin/env bash
# 停止每天自动更新（不影响已有内容；随时可用 enable-daily.sh 恢复）
set -euo pipefail
UID_N=$(id -u)
for l in com.aidaily.draft com.aidaily.catchup; do
  launchctl bootout "gui/$UID_N/$l" 2>/dev/null || true
  launchctl disable "gui/$UID_N/$l" 2>/dev/null || true
done
echo "✅ 已停止每日自动更新（重启后也不会自动恢复）"
