"""
日记的「作者模型」和「标签」。

MCP server 分不出是哪个模型在调用，所以作者只能由写日记的模型自报。
这里负责三件事：
  - 校验/规范化 author_model 和 tags（写日记之前就校验，不合格直接拒，不留半截日记）
  - memory_grow 写完后，只给这一次新插入的行盖章（rowid 水位线，不靠时间戳）
  - 按作者 / 标签 / 日期查日记，以及事后手动改作者和标签
"""

import json
import re

from .db import get_conn

MODEL_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
MAX_TAGS = 10
MAX_TAG_LEN = 20
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def normalize_model(author_model) -> str:
    m = (author_model or "").strip().lower()
    if not MODEL_RE.match(m):
        raise ValueError(
            f"author_model 不合格：{author_model!r}。请填你自己的模型 ID，"
            "例如 claude-opus-5-5、claude-fable-5-2；全小写，只含字母数字 . _ -"
        )
    return m


def normalize_tags(tags) -> list:
    if tags is None:
        return []
    if isinstance(tags, str):
        tags = re.split(r"[,，、\s]+", tags)
    out = []
    for t in tags:
        t = str(t).strip().lstrip("#")
        if not t or t in out:
            continue
        if len(t) > MAX_TAG_LEN:
            raise ValueError(f"标签太长（>{MAX_TAG_LEN} 字）：{t!r}")
        out.append(t)
    if len(out) > MAX_TAGS:
        raise ValueError(f"标签最多 {MAX_TAGS} 个，收到 {len(out)} 个")
    return out


def watermark() -> dict:
    """memory_grow 调用前记下两张表的最大 rowid，写完后只给比它大的新行盖章。"""
    conn = get_conn()
    try:
        out = {}
        for table in ("memories", "diaries"):
            try:
                out[table] = conn.execute(f"SELECT COALESCE(MAX(rowid), 0) FROM {table}").fetchone()[0]
            except Exception:
                out[table] = None
        return out
    finally:
        conn.close()


def stamp_new(mark: dict, author_model: str, tags: list) -> int:
    """给这一次 memory_grow 新插入、还没盖章的行盖上作者和标签。返回盖了几篇日记。"""
    tags_json = json.dumps(tags, ensure_ascii=False)
    conn = get_conn()
    try:
        n = conn.execute(
            "UPDATE memories SET author_model = ?, tags = ? "
            "WHERE rowid > ? AND tag = 'diary' AND author_model IS NULL",
            (author_model, tags_json, mark.get("memories") or 0),
        ).rowcount
        if mark.get("diaries") is not None:
            conn.execute(
                "UPDATE diaries SET author_model = ?, tags = ? WHERE rowid > ? AND author_model IS NULL",
                (author_model, tags_json, mark["diaries"]),
            )
        conn.commit()
        return n
    finally:
        conn.close()


def diary_query(author_model=None, tags=None, match="all", date_from=None, date_to=None,
                limit=20, brief=True) -> str:
    where, params = ["tag = 'diary'"], []

    if author_model:
        where.append("author_model = ?")
        params.append(author_model.strip().lower())

    tag_list = normalize_tags(tags)
    if tag_list:
        if match not in ("all", "any"):
            raise ValueError("match 只能是 all 或 any")
        q = "(SELECT COUNT(DISTINCT value) FROM json_each(COALESCE(memories.tags, '[]')) WHERE value IN ({}))"
        q = q.format(",".join("?" * len(tag_list)))
        where.append(f"{q} {'=' if match == 'all' else '>='} ?")
        params += tag_list + [len(tag_list) if match == "all" else 1]

    for val, op in ((date_from, ">="), (date_to, "<=")):
        if val:
            if not DATE_RE.match(val):
                raise ValueError(f"日期格式要 YYYY-MM-DD：{val!r}")
            where.append(f"substr(created_at, 1, 10) {op} ?")
            params.append(val)

    limit = max(1, min(int(limit or 20), 100))
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT id, title, content, created_at, author_model, tags, mood_emoji, strength "
            f"FROM memories WHERE {' AND '.join(where)} "
            "ORDER BY created_at DESC LIMIT ?",
            params + [limit],
        ).fetchall()
    finally:
        conn.close()

    out = []
    for r in rows:
        d = {
            "id": r[0],
            "title": r[1],
            "date": (r[3] or "")[:10],
            "author_model": r[4],
            "tags": json.loads(r[5] or "[]"),
            "mood_emoji": r[6],
            "strength": round(r[7] or 0, 3),
        }
        d["content"] = (r[2] or "")[:80] if brief else r[2]
        out.append(d)
    return json.dumps({"count": len(out), "items": out}, ensure_ascii=False)


def diary_set_meta(memory_id: str, author_model=None, tags=None) -> str:
    sets, params = [], []
    if author_model is not None:
        sets.append("author_model = ?")
        params.append(normalize_model(author_model) if author_model != "unknown" else "unknown")
    if tags is not None:
        sets.append("tags = ?")
        params.append(json.dumps(normalize_tags(tags), ensure_ascii=False))
    if not sets:
        raise ValueError("author_model 和 tags 至少给一个")
    conn = get_conn()
    try:
        n = conn.execute(
            f"UPDATE memories SET {', '.join(sets)} WHERE id = ? AND tag = 'diary'",
            params + [memory_id],
        ).rowcount
        conn.commit()
    finally:
        conn.close()
    if n == 0:
        raise ValueError(f"找不到这篇日记：{memory_id}")
    return json.dumps({"ok": True, "id": memory_id}, ensure_ascii=False)
