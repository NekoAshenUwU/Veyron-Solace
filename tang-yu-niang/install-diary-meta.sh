#!/usr/bin/env bash
# 日记加作者模型 + 标签：建列补旧值 → 放 diary_meta.py → 改 server.py
set -euo pipefail

DB="${DB:-/root/data/tang_yu_niang.db}"
SERVER="${SERVER:-/root/server.py}"
PKG="${PKG:-/root/tang_yu_niang}"
SRC="$(cd "$(dirname "$0")" && pwd)"
STAMP=$(date +%Y%m%d-%H%M%S)

for f in "$DB" "$SERVER" "$PKG/db.py"; do [[ -e "$f" ]] || { echo "找不到 $f"; exit 1; }; done

echo "== 备份"
cp "$DB" "$DB.bak-$STAMP"
cp "$SERVER" "$SERVER.bak-$STAMP"

echo "== 1/3 建列、旧日记补 unknown"
python3 "$SRC/migrations/003_diary_author_tags.py" --db "$DB"

echo "== 2/3 放 diary_meta.py"
cp "$SRC/package/diary_meta.py" "$PKG/diary_meta.py"

echo "== 3/3 改 server.py"
python3 "$SRC/patch-server-diary.py" "$SERVER"

echo "== 语法检查"
python3 -m py_compile "$PKG/diary_meta.py" "$SERVER"
echo "  ✓ 能编译"

echo
echo "备份：$DB.bak-$STAMP、$SERVER.bak-$STAMP"
echo "确认没问题后：systemctl restart mcp —— 然后 chat 端要重连一次（见排障手册 §4）"
