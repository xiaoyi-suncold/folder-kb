"""Folder KB 的命令行入口：让 Agent 直接读写这个知识库（不依赖 Web 服务）。

用法：
  python scripts/kb.py note "标题" "正文" --category 记忆 --tags 学习,结论
  python scripts/kb.py search "检索 原理" --limit 5
  python scripts/kb.py digest 12            # 文档大纲，快速消化一篇长文
  python scripts/kb.py show 12 --chars 4000 # 看正文
  python scripts/kb.py log "主题" "一句话结论" --source "文件/URL"
  python scripts/kb.py stats

不传正文时会从标准输入读取，例如：
  Get-Content draft.md | python scripts/kb.py note "读书笔记"
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kbcore import config  # noqa: E402
from kbcore.extract import decode_bytes  # noqa: E402
from kbcore.index import Index  # noqa: E402
from kbcore.keywords import extract_terms  # noqa: E402
from kbcore.library import Library, human_size, safe_category, safe_filename  # noqa: E402

CODE_FENCE = re.compile(r"^\s*```([A-Za-z0-9_+#-]*)", re.M)


def open_library() -> Library:
    return Library(Index(config.DB_PATH), config.KB_DIR)


def resolve_doc(index: Index, ref: str) -> dict | None:
    """ref 可以是文档 id，也可以是 kb 内的相对路径。"""
    if ref.isdigit():
        return index.get_document(int(ref))
    key = ref.replace("\\", "/").lstrip("/")
    if (config.KB_DIR / key).exists():
        return index.find_by_path(key)
    matches = [d for d in index.all_documents() if d["path"].endswith(key)]
    return matches[0] if matches else None


def cmd_note(args: argparse.Namespace) -> int:
    body = args.content
    if not body and not sys.stdin.isatty():
        body = sys.stdin.read()
    body = (body or "").strip()
    title = (args.title or "").strip() or (body.splitlines()[0][:40] if body else "")
    if not title:
        print("缺少标题或正文", file=sys.stderr)
        return 2

    category = safe_category(args.category or "记忆")
    lib = open_library()
    folder = lib.root / category
    folder.mkdir(parents=True, exist_ok=True)
    filename = safe_filename(title.replace("/", "-").replace("\\", "-")[:80] + ".md")
    path = folder / filename

    stamp = time.strftime("%Y-%m-%d %H:%M")
    if path.exists():
        # 同一主题追加一个小节，避免重复文件
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"\n\n## 补充 {stamp}\n\n{body}\n")
        action = "append"
    else:
        text = f"# {title}\n\n{body}\n\n---\n\n写入时间：{stamp}\n"
        if args.tags:
            text = f"# {title}\n\n> 标签：{args.tags}\n\n{body}\n\n---\n\n写入时间：{stamp}\n"
        path.write_text(text, encoding="utf-8")
        action = "create"

    result = lib.index_file(path, force=True, tags=args.tags or "") or {}
    doc = lib.index.find_by_path(lib.rel(path)) or {}
    print(
        json.dumps(
            {
                "ok": True,
                "action": action,
                "path": lib.rel(path),
                "id": doc.get("id"),
                "title": doc.get("title"),
                "category": category,
                "chars": doc.get("chars"),
            },
            ensure_ascii=False,
        )
    )
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    index = Index(config.DB_PATH)
    result = index.search(args.query, limit=args.limit)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    print(f"查询：{result['query']}  模式：{result['mode']}  命中 {result['total']} 篇  "
          f"{result['took_ms']} ms")
    for hit in result["hits"]:
        print(f"\n[{hit['id']}] {hit['title']}  ({hit['path']})  分数 {hit['score']}")
        snippet = hit.get("snippet", "")
        print("    " + snippet.replace("<mark>", "**").replace("</mark>", "**")[:300])
    return 0


def cmd_digest(args: argparse.Namespace) -> int:
    index = Index(config.DB_PATH)
    doc = resolve_doc(index, args.ref)
    if not doc:
        print(f"找不到文档：{args.ref}", file=sys.stderr)
        return 2
    chunks = index.get_chunks(doc["id"])
    text = "\n\n".join(c["content"] for c in chunks)
    terms = extract_terms(text, limit=10, exclude={doc["title"] or ""})
    langs: dict[str, int] = {}
    for lang in CODE_FENCE.findall(text):
        key = lang or "text"
        langs[key] = langs.get(key, 0) + 1

    lines = [
        f"# 文档消化：{doc['title']}",
        "",
        f"- 路径：`{doc['path']}`",
        f"- 分类：{doc['category'] or '未分类'}　状态：{doc['status']}　字数：{doc['chars']}　"
        f"切片：{len(chunks)}　占用：{human_size(doc['size'])}",
        f"- 标签：{doc['tags'] or '（无）'}",
    ]
    if terms:
        lines.append("- 关键词：" + "、".join(f"{t}({n})" for t, n in terms))
    if langs:
        lines.append("- 代码块：" + "、".join(f"{k}×{v}" for k, v in sorted(langs.items(), key=lambda kv: -kv[1])))
    lines += ["", "## 结构", ""]
    for i, chunk in enumerate(chunks):
        heading = chunk["heading"] or "（无标题段）"
        body = re.sub(r"\s+", " ", chunk["content"]).strip()
        if body.startswith("#"):
            body = re.sub(r"^#+\s*", "", body)
        lines.append(f"### [{i}] {heading} · {len(chunk['content'])} 字")
        lines.append("")
        lines.append("> " + body[: args.preview].strip() + ("…" if len(body) > args.preview else ""))
        lines.append("")

    lines += [
        "## 建议的阅读顺序",
        "",
        "1. 先看上面每个切片的首段，判断哪几节与当前问题相关；",
        f"2. 用 `python scripts/kb.py show {doc['id']} --chars 4000` 读正文；",
        f"3. 消化后写笔记：`python scripts/kb.py note \"{doc['title']} 要点\" \"…\" --category 笔记 --tags 学习`；",
        "4. 在笔记里回链原文路径，并在学习日志追加一行。",
        "",
    ]
    output = "\n".join(lines)
    if args.out:
        Path(args.out).write_text(output, encoding="utf-8")
        print(f"已写出 {args.out}（{len(output)} 字符）")
    else:
        print(output)
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    index = Index(config.DB_PATH)
    doc = resolve_doc(index, args.ref)
    if not doc:
        print(f"找不到文档：{args.ref}", file=sys.stderr)
        return 2
    chunks = index.get_chunks(doc["id"])
    text = "\n\n".join(c["content"] for c in chunks)
    print(f"# {doc['title']}\n\n{text[: args.chars]}")
    if len(text) > args.chars:
        print(f"\n…（已截断，全文 {len(text)} 字符）")
    return 0


def cmd_log(args: argparse.Namespace) -> int:
    """追加一行学习日志，并保持索引最新。"""
    lib = open_library()
    folder = lib.root / "记忆"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "学习日志.md"
    stamp = time.strftime("%Y-%m-%d %H:%M")
    if not path.exists():
        path.write_text("# 学习日志\n\n按时间倒序不重要，按时间正序追加即可。\n\n", encoding="utf-8")
    source = f"　来源：{args.source}" if args.source else ""
    entry = f"- **{stamp}** · {args.topic}{source}\n  - 结论：{args.summary}\n"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(entry)
    lib.index_file(path, force=True)
    doc = lib.index.find_by_path(lib.rel(path)) or {}
    print(json.dumps({"ok": True, "path": lib.rel(path), "id": doc.get("id")}, ensure_ascii=False))
    return 0


def cmd_stats(_args: argparse.Namespace) -> int:
    stats = Index(config.DB_PATH).stats()
    print(f"文档 {stats['documents']} 篇 · 切片 {stats['chunks']} 个 · 占用 {human_size(stats['bytes'])}")
    for group in stats["categories"]:
        print(f"  {group['category'] or '未分类'}: {group['c']} 篇")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Folder KB 命令行")
    sub = parser.add_subparsers(dest="command", required=True)

    note = sub.add_parser("note", help="写入一条笔记/记忆并建立索引")
    note.add_argument("title", nargs="?", default="")
    note.add_argument("content", nargs="?", default="")
    note.add_argument("--category", default="记忆")
    note.add_argument("--tags", default="")
    note.set_defaults(func=cmd_note)

    search = sub.add_parser("search", help="全文检索")
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=8)
    search.add_argument("--json", action="store_true")
    search.set_defaults(func=cmd_search)

    digest = sub.add_parser("digest", help="输出文档大纲，用于快速消化长文")
    digest.add_argument("ref", help="文档 id 或 kb 内路径")
    digest.add_argument("--preview", type=int, default=180, help="每节预览字符数")
    digest.add_argument("--out", default="", help="写入文件而不是打印")
    digest.set_defaults(func=cmd_digest)

    show = sub.add_parser("show", help="打印文档正文")
    show.add_argument("ref")
    show.add_argument("--chars", type=int, default=6000)
    show.set_defaults(func=cmd_show)

    log = sub.add_parser("log", help="追加一条学习日志")
    log.add_argument("topic")
    log.add_argument("summary")
    log.add_argument("--source", default="")
    log.set_defaults(func=cmd_log)

    stats = sub.add_parser("stats", help="知识库概况")
    stats.set_defaults(func=cmd_stats)

    args = parser.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
