#!/usr/bin/env python3
"""
memory_pulse 开窗加「高分日记」：tag='diary' 里 strength 最高的 N 条（默认 10）。

规则
- 排序：is_pinned DESC, strength DESC, created_at DESC
  → 置顶的日记 = 必读，永远排最前；剩下的位置按分数补满
- 已经出现在「最近记忆」里的日记不重复占位，往后顺延补满 N 条
- 只读不写：不 +activation_count。开窗就涨分会让前十名永远是前十名
- lite 模式只给标题/日期/分数；full 模式附带正文

只动 tools.py 里 memory_pulse 这一个函数，改动限定在函数体切片内。
匹配不上就中止，不落盘。可重复运行（打过就跳过）。
"""

import pathlib
import re
import sys

TOOLS = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "/root/tang_yu_niang/tools.py")
MARK = "_top_diaries"

QUERY = '''    # 开窗必看的高分日记。表结构有变也不能让 pulse 挂掉——它是开窗第一个调的。
    _PULSE_DIARY_LIMIT = 10
    try:
        _recent_ids = set()
        for _r in recent:
            try:
                _recent_ids.add(_r["id"])
            except Exception:
                pass
        _rows = c.execute(
            "SELECT id, title, created_at, strength, is_pinned, mood_emoji, content "
            "FROM memories WHERE tag = 'diary' "
            "ORDER BY is_pinned DESC, strength DESC, created_at DESC LIMIT ?",
            (_PULSE_DIARY_LIMIT + len(_recent_ids),),
        ).fetchall()
        _top_diaries = []
        for _r in _rows:
            if _r[0] in _recent_ids:
                continue
            _d = {
                "id": _r[0],
                "title": _r[1],
                "date": (_r[2] or "")[:10],
                "strength": round(_r[3] or 0, 3),
                "must_read": bool(_r[4]),
                "mood_emoji": _r[5],
            }
            if __MODE__ == "full":
                _d["content"] = _r[6]
            _top_diaries.append(_d)
            if len(_top_diaries) >= _PULSE_DIARY_LIMIT:
                break
    except Exception:
        _top_diaries = []

'''

FIELDS = '''        "高分日记": _top_diaries,'''


def main() -> int:
    text = TOOLS.read_text()
    if MARK in text:
        print("  · 已经打过高分日记补丁，跳过")
        return 0

    lines = text.split("\n")

    start = next((i for i, l in enumerate(lines) if l.startswith("def memory_pulse(")), None)
    if start is None:
        print("× 找不到 def memory_pulse(，已中止", file=sys.stderr)
        return 1
    end = next(
        (i for i in range(start + 1, len(lines)) if lines[i].startswith(("def ", "@", "class "))),
        len(lines),
    )
    body = lines[start:end]

    # 模式参数叫什么，从函数签名里读，不写死
    m = re.match(r"def memory_pulse\(\s*([A-Za-z_]\w*)", body[0])
    if m is None:
        print("× memory_pulse 没有模式参数（lite/full），已中止", file=sys.stderr)
        return 1
    mode_var = m.group(1)

    close_at = next((i for i, l in enumerate(body) if l.strip() == "conn.close()"), None)
    if close_at is None:
        print("× memory_pulse 里找不到 conn.close()，已中止", file=sys.stderr)
        return 1

    anchor = "[dict(r) for r in recent],"
    recent_at = next((i for i, l in enumerate(body) if anchor in l), None)
    if recent_at is None:
        print(f"× memory_pulse 里找不到 {anchor}，已中止", file=sys.stderr)
        return 1
    if recent_at < close_at:
        print("× recent 在 conn.close() 之前就组装了返回值，结构和预期不同，已中止", file=sys.stderr)
        return 1

    body.insert(recent_at + 1, FIELDS)
    body.insert(close_at, QUERY.replace("__MODE__", mode_var).rstrip("\n"))

    lines[start:end] = body
    TOOLS.write_text("\n".join(lines))
    print(f"  ✓ 高分日记（前 10）已加进 memory_pulse（模式参数：{mode_var}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
