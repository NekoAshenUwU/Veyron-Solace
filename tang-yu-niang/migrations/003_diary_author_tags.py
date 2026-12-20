#!/usr/bin/env python3
"""
棠予酿 · 日记加「作者模型」和「标签」。

  memories.author_model / memories.tags   （tag='diary' 的那些行是日记正文）
  diaries.author_model  / diaries.tags    （每天一行的日记表）

- tags 存 JSON 数组字符串，例如 '["吵架","和好"]'，查询走 json_each
- 列不设默认值：新写入的行是 NULL，由 memory_grow 写完后按 rowid 水位线盖章
  （不拿时间戳比，避开时区和毫秒的坑）
- 已有日记一次性补成 author_model='unknown'、tags='[]'，之后手动改

可重复执行：列已存在就跳过，补值只补 NULL。
跑法：
    python3 003_diary_author_tags.py                 # 默认 /root/data/tang_yu_niang.db
    python3 003_diary_author_tags.py --db /path/to.db
    python3 003_diary_author_tags.py --dry-run
"""

import argparse
import sqlite3
import sys

DEFAULT_DB = "/root/data/tang_yu_niang.db"

COLUMNS = [("author_model", "TEXT"), ("tags", "TEXT")]

BACKFILL = [
    ("memories", "UPDATE memories SET author_model = 'unknown' WHERE tag = 'diary' AND author_model IS NULL"),
    ("memories", "UPDATE memories SET tags = '[]' WHERE tag = 'diary' AND tags IS NULL"),
    ("diaries", "UPDATE diaries SET author_model = 'unknown' WHERE author_model IS NULL"),
    ("diaries", "UPDATE diaries SET tags = '[]' WHERE tags IS NULL"),
]

INDEXES = [
    ("memories", "CREATE INDEX IF NOT EXISTS idx_memories_author ON memories (author_model)"),
    ("diaries", "CREATE INDEX IF NOT EXISTS idx_diaries_author ON diaries (author_model)"),
]


def tables(conn) -> set:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def columns(conn, table) -> set:
    return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    conn = sqlite3.connect(args.db, timeout=10)
    try:
        conn.execute("PRAGMA busy_timeout=5000")
        have = tables(conn)
        if "memories" not in have:
            print(f"× {args.db} 里没有 memories 表，库路径不对？已中止", file=sys.stderr)
            return 1

        plan = []
        for table in ("memories", "diaries"):
            if table not in have:
                print(f"  · 没有 {table} 表，跳过")
                continue
            cols = columns(conn, table)
            for name, typ in COLUMNS:
                if name not in cols:
                    plan.append(f"ALTER TABLE {table} ADD COLUMN {name} {typ}")
        plan += [sql for t, sql in BACKFILL if t in have]
        plan += [sql for t, sql in INDEXES if t in have]

        if args.dry_run:
            print(";\n".join(plan) + ";")
            return 0

        with conn:
            for sql in plan:
                cur = conn.execute(sql)
                if sql.startswith("UPDATE"):
                    print(f"  ✓ {cur.rowcount:>4} 行  {sql}")
                else:
                    print(f"  ✓ {sql}")

        n = conn.execute(
            "SELECT author_model, COUNT(*) FROM memories WHERE tag='diary' GROUP BY author_model"
        ).fetchall()
        print("\n日记按作者：", ", ".join(f"{a}={c}" for a, c in n) or "（无）")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
