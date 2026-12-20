#!/usr/bin/env python3
"""
server.py：memory_grow 加 author_model / tags 参数，并注册 diary_query、diary_set_meta。

不靠猜 memory_grow 的参数表：用 ast 找到 @app.tool 修饰的 memory_grow，
  1. 原函数原样保留，只是去掉修饰器、改名 _memory_grow_impl
  2. 新写一个同名的 @app.tool 壳：原参数 + author_model + tags
     写之前先校验作者和标签（不合格直接拒，不会留半截日记）
     → 记 rowid 水位线 → 调原函数 → 给新插入的行盖章
  3. 再追加两个新工具

匹配不上就中止，不落盘。可重复运行（打过就跳过）。
"""

import ast
import pathlib
import sys

SERVER = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "/root/server.py")

GROW_DOC_EXTRA = (
    " author_model: 必填你自己的模型 ID(全小写,如 claude-opus-5-5、claude-fable-5-2),"
    "服务器分不出是谁在写,只能你自报;不填记为 unknown。"
    " tags: 日记分类标签,可多个,如 [\"吵架\",\"和好\"]。"
)

EXTRA_TOOLS = '''

@app.tool()
def diary_query(author_model: str | None = None, tags: list[str] | None = None, match: str = "all",
                date_from: str | None = None, date_to: str | None = None,
                limit: int = 20, brief: bool = True) -> str:
    """查日记 - 按作者模型、标签、日期筛选,新的在前。tags 多个时 match=all 要全部命中、any 命中一个即可;日期 YYYY-MM-DD,含两端;brief=True 正文只回前 80 字"""
    from tang_yu_niang import diary_meta as _tydm
    return _tydm.diary_query(author_model, tags, match, date_from, date_to, limit, brief)


@app.tool()
def diary_set_meta(memory_id: str, author_model: str | None = None, tags: list[str] | None = None) -> str:
    """改日记的作者模型和标签(只改传入的;tags 整组替换)。用来把 unknown 的旧日记补上作者"""
    from tang_yu_niang import diary_meta as _tydm
    return _tydm.diary_set_meta(memory_id, author_model, tags)
'''


def is_tool(dec) -> bool:
    return "tool" in ast.unparse(dec)


def main() -> int:
    text = SERVER.read_text()
    if "_memory_grow_impl" in text:
        print("  · 已经打过日记作者补丁，跳过")
        return 0

    tree = ast.parse(text)
    fns = [n for n in tree.body
           if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == "memory_grow"]
    if len(fns) != 1:
        print(f"× 顶层 memory_grow 找到 {len(fns)} 个（需要正好 1 个），已中止", file=sys.stderr)
        return 1
    fn = fns[0]
    decs = [d for d in fn.decorator_list if is_tool(d)]
    if not decs:
        print("× memory_grow 没有 @app.tool 修饰，已中止", file=sys.stderr)
        return 1
    a = fn.args
    if a.vararg or a.kwarg:
        print("× memory_grow 用了 *args/**kwargs，没法安全转发，已中止", file=sys.stderr)
        return 1
    names = [x.arg for x in a.posonlyargs + a.args + a.kwonlyargs]
    if "author_model" in names or "tags" in names:
        print("× memory_grow 已经有 author_model 或 tags 参数，已中止", file=sys.stderr)
        return 1

    lines = text.split("\n")
    first = min(d.lineno for d in fn.decorator_list) - 1      # 0-based，含修饰器
    def_line = fn.lineno - 1
    last = fn.end_lineno                                       # 切片右端（不含）

    # 1) 原函数：去修饰器、改名
    impl = lines[def_line:last]
    impl[0] = impl[0].replace("def memory_grow(", "def _memory_grow_impl(", 1)
    if "_memory_grow_impl(" not in impl[0]:
        print("× 没能改名原函数（def 行格式意外），已中止", file=sys.stderr)
        return 1

    # 2) 新壳
    decorators = "\n".join(lines[first:def_line])
    sig = ast.unparse(a)
    sig = (sig + ", " if sig else "") + "author_model: str | None = None, tags: list[str] | None = None"
    ret = f" -> {ast.unparse(fn.returns)}" if fn.returns else ""
    doc = (ast.get_docstring(fn) or "写日记").replace('"""', "'''") + GROW_DOC_EXTRA
    fwd = ", ".join([x.arg for x in a.posonlyargs] + [f"{x.arg}={x.arg}" for x in a.args + a.kwonlyargs])
    is_async = isinstance(fn, ast.AsyncFunctionDef)
    call = f"{'await ' if is_async else ''}_memory_grow_impl({fwd})"

    wrapper = f'''{decorators}
{'async ' if is_async else ''}def memory_grow({sig}){ret}:
    """{doc}"""
    from tang_yu_niang import diary_meta as _tydm
    _am = _tydm.normalize_model(author_model) if author_model else "unknown"
    _tags = _tydm.normalize_tags(tags)
    _mark = _tydm.watermark()
    _res = {call}
    try:
        _tydm.stamp_new(_mark, _am, _tags)
    except Exception:
        pass  # 盖章失败不影响日记本身；这几行会留 NULL，可用 diary_set_meta 补
    return _res'''

    new_block = "\n".join(impl) + "\n\n\n" + wrapper + EXTRA_TOOLS.rstrip("\n")
    lines[first:last] = new_block.split("\n")
    out = "\n".join(lines)
    ast.parse(out)  # 自检：改完还得是合法 Python
    SERVER.write_text(out)
    print(f"  ✓ memory_grow 加上 author_model / tags（原参数：{', '.join(names)}）")
    print("  ✓ 新工具：diary_query、diary_set_meta")
    return 0


if __name__ == "__main__":
    sys.exit(main())
