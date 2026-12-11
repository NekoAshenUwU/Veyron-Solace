#!/usr/bin/env bash
# memory_pulse 开窗加「高分日记」前 10 条（置顶的日记=必读，排最前）
set -euo pipefail

TOOLS="${TOOLS:-/root/tang_yu_niang/tools.py}"
SRC="$(cd "$(dirname "$0")" && pwd)"
STAMP=$(date +%Y%m%d-%H%M%S)

[[ -f "$TOOLS" ]] || { echo "找不到 $TOOLS"; exit 1; }

echo "== 备份"
cp "$TOOLS" "$TOOLS.bak-$STAMP"

echo "== 打补丁"
python3 "$SRC/patch-pulse-diary.py" "$TOOLS"

echo "== 语法检查"
python3 -m py_compile "$TOOLS"
echo "  ✓ 能编译"

echo "== 直接调一次看看（重启前）"
cd /root && PYTHONPATH="/root${PYTHONPATH:+:$PYTHONPATH}" /root/mcp-env/bin/python -c '
import json
from tang_yu_niang.tools import memory_pulse
p = json.loads(memory_pulse("lite"))
for d in p.get("高分日记", []):
    print(("  📌 " if d["must_read"] else "     ") + f"{d[\"strength\"]:.3f}  {d[\"date\"]}  {d[\"title\"]}")
'

echo
echo "备份：$TOOLS.bak-$STAMP"
echo "确认没问题后：systemctl restart mcp —— 然后 chat 端要重连一次（见排障手册 §4）"
