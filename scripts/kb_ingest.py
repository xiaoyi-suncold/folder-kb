"""把一段经过整理的知识写进 Folder KB，并在本地提交 git（不推送）。

这是给 Agent 用的写入入口，比 `kb.py note` 多三件事：
  1. 写前先检索，命中同主题就交回调用方判断，避免重复造文档；
  2. 写完立刻在本地 git 提交（只 add 这一个文件），让知识库有可追溯的历史；
  3. 全程输出 JSON，方便 Agent 直接解析结果。

推送留给人工：`git push origin main`。脚本永不联网。

用法：
  python scripts/kb_ingest.py --check "关键词"          # 写前查重
  python scripts/kb_ingest.py --title "标题" --category 技术笔记 \
      --tags "a,b" --content-file draft.md             # 写入并本地提交
  echo "正文" | python scripts/kb_ingest.py --title "标题" --category 记忆
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kbcore import config  # noqa: E402
from kbcore.index import Index  # noqa: E402

# 宿主进程 PATH 里没有 git，这里给出本机唯一可用的 git 可执行文件。
GIT_CANDIDATES = [
    Path(os.environ.get("FOLDER_KB_GIT", "")),
    Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "cmd" / "git.exe",
    Path("/usr/bin/git"),
    Path("/usr/local/bin/git"),
]


def find_git() -> Path | None:
    for cand in GIT_CANDIDATES:
        if cand and cand.is_file():
            return cand
    return None


def git_env() -> dict:
    """git 的 credential helper 是 shell 脚本，需要 sh.exe；把 git 目录前置进 PATH。"""
    env = dict(os.environ)
    git = find_git()
    if git is not None:
        extra = str(git.parent)
        env["PATH"] = extra + os.pathsep + env.get("PATH", "")
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


# 本机没有全局 git 身份，提交时显式带上，避免污染 ~/.gitconfig。
def commit_identity() -> list[str]:
    """提交身份：优先用环境变量，其次让 git 用仓库/全局配置。"""
    name = os.environ.get("FOLDER_KB_GIT_NAME", "")
    mail = os.environ.get("FOLDER_KB_GIT_EMAIL", "")
    args: list[str] = []
    if name:
        args += ["-c", f"user.name={name}"]
    if mail:
        args += ["-c", f"user.email={mail}"]
    return args


def git_run(*args: str) -> subprocess.CompletedProcess:
    git = find_git()
    if git is None:
        raise RuntimeError("git executable not found")
    if args and args[0] == "commit":
        args = (*commit_identity(), *args)
    return subprocess.run(
        [str(git), *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=git_env(),
        timeout=60,
    )


def load_kb_module():
    """复用 kb.py 的 note 实现，保证写入格式与服务端完全一致。"""
    spec = importlib.util.spec_from_file_location(
        "folderkb_cli", str(ROOT / "scripts" / "kb.py")
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load scripts/kb.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def do_check(query: str, limit: int) -> int:
    index = Index(config.DB_PATH)
    result = index.search(query, limit=limit)
    hits = []
    for item in result.get("hits", result.get("documents", []))[:limit]:
        hits.append(
            {
                "id": item.get("id"),
                "path": item.get("path"),
                "title": item.get("title"),
                "score": item.get("score"),
                "snippet": (item.get("snippet") or "")[:200],
            }
        )
    print(
        json.dumps(
            {
                "ok": True,
                "query": query,
                "total": result.get("total"),
                "mode": result.get("mode"),
                "exists": bool(hits),
                "hits": hits,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def do_write(args: argparse.Namespace) -> int:
    body = ""
    if args.content_file:
        body = Path(args.content_file).read_text(encoding="utf-8")
    elif args.content:
        body = args.content
    elif not sys.stdin.isatty():
        body = sys.stdin.read()
    body = (body or "").strip()
    if not body:
        print(json.dumps({"ok": False, "error": "empty content"}, ensure_ascii=False))
        return 2

    title = args.title.strip()
    if not title:
        print(json.dumps({"ok": False, "error": "empty title"}, ensure_ascii=False))
        return 2

    kb = load_kb_module()
    ns = SimpleNamespace(
        title=title,
        content=body,
        category=args.category,
        tags=args.tags or "",
    )

    # 捕获 cmd_note 的 stdout，把它转成结构化结果。
    import contextlib
    import io

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = kb.cmd_note(ns)

    raw = buf.getvalue().strip()
    try:
        written = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        written = {"raw": raw}

    result = {"ok": code == 0, "write": written}

    if code == 0 and written.get("path") and not args.no_commit:
        # kb.py 返回的是相对 KB_DIR 的路径，git 要的是相对仓库根的路径。
        rel = str((config.KB_DIR / written["path"]).relative_to(ROOT)).replace("\\", "/")
        result["write"]["repo_path"] = rel
        add = git_run("add", "--", rel)
        if add.returncode != 0:
            result["commit"] = {"ok": False, "stage": "add", "stderr": add.stderr.strip()}
        else:
            msg = args.message or f"知识入库：{title}"
            commit = git_run("commit", "-m", msg, "--", rel)
            ok = commit.returncode == 0
            result["commit"] = {
                "ok": ok,
                "message": msg,
                "stdout": commit.stdout.strip(),
                "stderr": commit.stderr.strip(),
            }
            if ok:
                pending = git_run("rev-list", "--count", "origin/main..HEAD")
                if pending.returncode == 0:
                    result["pending_push_commits"] = int(pending.stdout.strip() or 0)

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if code == 0 else code


def do_status() -> int:
    branch = git_run("rev-parse", "--abbrev-ref", "HEAD")
    dirty = git_run("status", "--porcelain=v1")
    pending = git_run("rev-list", "--count", "origin/main..HEAD")
    print(
        json.dumps(
            {
                "ok": True,
                "root": str(ROOT),
                "git": str(find_git()) if find_git() else None,
                "branch": branch.stdout.strip(),
                "dirty_files": [l for l in dirty.stdout.splitlines() if l.strip()],
                "pending_push_commits": (
                    int(pending.stdout.strip()) if pending.returncode == 0 else None
                ),
                "categories": sorted(
                    p.name for p in config.KB_DIR.iterdir() if p.is_dir()
                ),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def main() -> int:
    # Windows 下 stdout 默认走 cp936，中文会变乱码；统一强制 UTF-8。
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    parser = argparse.ArgumentParser(description="Folder KB 知识入库")
    parser.add_argument("--title", default="")
    parser.add_argument("--category", default="记忆")
    parser.add_argument("--tags", default="")
    parser.add_argument("--content", default="")
    parser.add_argument("--content-file", default="")
    parser.add_argument("--message", default="", help="git commit 说明")
    parser.add_argument("--no-commit", action="store_true", help="只写文件，不提交")
    parser.add_argument("--check", default="", help="只查重，不写入")
    parser.add_argument("--status", action="store_true", help="打印仓库状态")
    parser.add_argument("--limit", type=int, default=5)
    args = parser.parse_args()

    if args.check:
        return do_check(args.check, args.limit)
    if args.status:
        return do_status()
    return do_write(args)


if __name__ == "__main__":
    raise SystemExit(main())
