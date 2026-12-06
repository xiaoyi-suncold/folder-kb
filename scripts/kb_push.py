"""每天定时把 Folder KB 同步到 GitHub。

做四件事：
  1. 把工作区里未提交的改动（网页端上传的文件、手动改的笔记）全部提交；
  2. 推送到 origin/main；
  3. 把结果写进 logs/push.log，失败也留痕；
  4. 拉取远端变化时只用 fast-forward，冲突就报错退出，绝不强推。

单独运行：
  python scripts/kb_push.py            # 正常同步
  python scripts/kb_push.py --dry-run  # 只报告将要做什么，不提交不推送
  python scripts/kb_push.py --status   # 只看状态
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = ROOT / "logs"
LOG_FILE = LOG_DIR / "push.log"

# 宿主进程 PATH 里没有 git，这里给出本机唯一可用的 git 可执行文件。
GIT_CANDIDATES = [
    Path(os.environ.get("FOLDER_KB_GIT", "")),
    Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Git" / "cmd" / "git.exe",
    Path("/usr/bin/git"),
    Path("/usr/local/bin/git"),
]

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

# 推送时显式指定 helper：默认的 credential.helper 可能指向不存在的 manager。
CREDENTIAL_ARGS = ["-c", "credential.helper=", "-c", "credential.helper=wincred"]  # Windows 用 wincred；macOS 改 osxkeychain，Linux 改 libsecret

BRANCH = "main"
REMOTE = "origin"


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
    env["GCM_INTERACTIVE"] = "never"
    return env


def git_run(*args: str, timeout: int = 120) -> subprocess.CompletedProcess:
    git = find_git()
    if git is None:
        raise RuntimeError("git executable not found")
    return subprocess.run(
        [str(git), *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=git_env(),
        timeout=timeout,
    )


def log(level: str, message: str, record: dict | None = None) -> None:
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{stamp}] [{level}] {message}"
    if record is not None:
        line += " | " + json.dumps(record, ensure_ascii=False)
    print(line)
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        with LOG_FILE.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except OSError:
        pass  # 日志写不进去不能影响同步本身


def collect_status() -> dict:
    branch = git_run("rev-parse", "--abbrev-ref", "HEAD")
    dirty = git_run("status", "--porcelain=v1")
    ahead = git_run("rev-list", "--count", f"{REMOTE}/{BRANCH}..HEAD")
    behind = git_run("rev-list", "--count", f"HEAD..{REMOTE}/{BRANCH}")
    return {
        "branch": branch.stdout.strip(),
        "dirty": [l for l in dirty.stdout.splitlines() if l.strip()],
        "ahead": int(ahead.stdout.strip() or 0) if ahead.returncode == 0 else None,
        "behind": int(behind.stdout.strip() or 0) if behind.returncode == 0 else None,
    }


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    parser = argparse.ArgumentParser(description="Folder KB 定时同步到 GitHub")
    parser.add_argument("--dry-run", action="store_true", help="只报告，不提交不推送")
    parser.add_argument("--status", action="store_true", help="只看状态")
    args = parser.parse_args()

    if find_git() is None:
        log("ERROR", "找不到 git 可执行文件，同步中止")
        return 2

    status = collect_status()

    if args.status:
        print(json.dumps(status, ensure_ascii=False, indent=2))
        return 0

    if args.dry_run:
        print(json.dumps({"dryRun": True, **status}, ensure_ascii=False, indent=2))
        return 0

    # 1. 提交工作区改动（网页端上传、手动编辑都会落在这里）
    if status["dirty"]:
        add = git_run("add", "-A")
        if add.returncode != 0:
            log("ERROR", "git add 失败", {"stderr": add.stderr.strip()})
            return 3
        stamp = time.strftime("%Y-%m-%d %H:%M")
        message = f"自动同步：{stamp}（{len(status['dirty'])} 个文件）"
        commit = git_run(*commit_identity(), "commit", "-m", message)
        if commit.returncode != 0:
            log("ERROR", "git commit 失败", {"stderr": commit.stderr.strip()})
            return 4
        log("INFO", f"已提交 {len(status['dirty'])} 个文件", {"message": message})

    # 2. 远端若有新提交，只做 fast-forward，冲突就停手
    #    fetch 同样要认证（私有仓库），helper 参数不能省。
    fetch = git_run(*CREDENTIAL_ARGS, "fetch", REMOTE, BRANCH)
    if fetch.returncode != 0:
        log("ERROR", "git fetch 失败", {"stderr": fetch.stderr.strip()})
        return 5

    status = collect_status()
    if status["behind"]:
        merge = git_run("merge", "--ff-only", f"{REMOTE}/{BRANCH}")
        if merge.returncode != 0:
            log(
                "ERROR",
                "本地与远端分叉，无法 fast-forward，需要人工处理",
                {"stderr": merge.stderr.strip()},
            )
            return 6
        log("INFO", f"已快进合并远端 {status['behind']} 个提交")

    status = collect_status()
    if not status["ahead"]:
        log("INFO", "没有需要推送的提交")
        return 0

    # 3. 推送
    push = git_run(*CREDENTIAL_ARGS, "push", REMOTE, BRANCH)
    if push.returncode != 0:
        log("ERROR", "git push 失败", {"stderr": push.stderr.strip()})
        return 7

    log(
        "INFO",
        f"推送成功：{status['ahead']} 个提交 → {REMOTE}/{BRANCH}",
        {"stdout": push.stderr.strip() or push.stdout.strip()},
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
