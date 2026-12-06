#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""folder-kb 夜间判定与入库。

读取 dsh-kb-queue 插件写入的轮次队列，用规则预筛 + DSH headless 判定，
把有复用价值的对话整理成七段式笔记写进 kb/，并本地 git 提交。

用法：
    python scripts/kb_judge.py                  # 正常跑：判定 + 写入 + 提交
    python scripts/kb_judge.py --dry-run        # 只扫描和预筛，打印会送判定的条目，不调模型不写盘
    python scripts/kb_judge.py --status         # 只报告队列和已处理状态
    python scripts/kb_judge.py --limit 20       # 本次最多判定 20 条
    python scripts/kb_judge.py --since 2026-12-01
    python scripts/kb_judge.py --no-commit      # 写入但不提交

退出码：
    0  成功（包括"没有需要判定的内容"）
    2  找不到队列目录
    3  写入 KB 失败
    4  git 提交失败
    5  headless 判定整体失败
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KB_DIR = ROOT / "kb"
STATE_PATH = ROOT / "data" / "kb-judge-state.json"
LOG_PATH = ROOT / "logs" / "judge.log"

DSH_HOME = Path(os.environ.get("DSH_HOME", Path.home() / ".dsh"))
QUEUE_ROOT = DSH_HOME / "kb-queue"
# headless 判定需要写 profile 根配置（cordis.yml），真 DSH_HOME 常常是只读的。
# 优先用环境变量指定的可写副本，其次退回真 DSH_HOME。
# headless 判定启动时会把 profile 根配置（cordis.yml）重写一遍，真 DSH_HOME
# 位于用户目录、常常没有写权限，于是报 EPERM。判定改用一个可写副本当 DSH_HOME。
# 候选按顺序探测，第一个真能写文件的胜出。
JUDGE_HOME_CANDIDATES = [
    Path(os.environ["DSH_JUDGE_HOME"]) if os.environ.get("DSH_JUDGE_HOME") else None,
    ROOT / "data" / "judge-home",
    Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "FolderKB" / "dsh-judge-home",
    Path(tempfile.gettempdir()) / "folder-kb-judge-home",
]
# headless 判定的启动器。不在源码里写死本机安装路径：
# 用环境变量给出 Electron 主程序与 dsh 的 bin.js，没给就走 PATH 里的 dsh/dsh.cmd/dsh.exe。
DSH_EXE = Path(os.environ["DSH_EXE"]) if os.environ.get("DSH_EXE") else None
DSH_BIN = Path(os.environ["DSH_BIN"]) if os.environ.get("DSH_BIN") else None

# 规则预筛阈值
MIN_USER_CHARS = 12          # 用户话太短的多半是"好的""继续"
MIN_TOTAL_CHARS = 120        # 整轮信息量下限
MAX_ITEMS_PER_BATCH = 12     # 一次 headless 判定最多塞几条
MAX_CHARS_PER_BATCH = 24000  # 一次 headless 判定的字符预算
DEDUPE_TITLE_RATIO = 0.88    # 写前查重：标题相似度到这个比例才算同一主题
LOCK_PATH = ROOT / "data" / "kb-judge.lock"
LOCK_STALE_SECONDS = 3600    # 锁超过这个时长视为上次跑崩了留下的，允许抢占

# 明显不值得入库的用户话术
CHITCHAT = re.compile(
    r"^(好的|行|可以|嗯|哦|继续|谢谢|收到|明白|ok|okay|yes|no|对|不对|是的|不是|"
    r"再试|重试|再来|等下|稍等|嗯嗯|好|中|行吧|随便|你觉得呢)[。！？!?.~]*$",
    re.IGNORECASE,
)

CATEGORIES = [
    "技术笔记", "无人机", "无人机_方法", "无人机_事故复盘",
    "研究", "工作记录", "记忆", "协议", "使用指南",
]

PROMPT = """你是知识库整理助手。下面是若干条已完成的技术对话轮次，每条带序号。

任务：判断哪些轮次包含**可复用的知识**，并把它们整理成笔记。

判定标准（宁缺毋滥）：
- 收：可复用的命令/配置/参数、踩坑与根因、选型取舍的理由、安全边界数值、调试结论、环境事实（版本、路径、API 行为）。
- 不收：寒暄与进度汇报、一次性小改、未验证的猜测、纯问答式的概念解释（没有落到本机具体做法）。

输出：只输出一个 JSON 数组，不要任何解释文字、不要 markdown 代码块围栏。
数组每一项：
{
  "id": <该轮次的序号数字>,
  "title": "<笔记标题，具体到能被搜索到，20-40 字>",
  "category": "<分类，必须从这些里选：技术笔记 / 无人机 / 无人机_方法 / 无人机_事故复盘 / 研究 / 工作记录 / 记忆 / 协议 / 使用指南>",
  "tags": "<3-5 个空格分隔的标签>",
  "content": "<七段式正文，见下>"
}

没有值得入库的轮次时输出空数组 []。

正文用七个二级标题，没有内容的段落写"（本次未涉及）"：
## 结论
## 机制
## 实现
## 边界与失败模式
## 在本项目里的落点
## 验证记录
## 来源

硬规则：
- 实测和推断必须分开写，推断要标"（推断，未验证）"。
- 没跑过的东西只写设计，不写实现。
- 出现 token、密码、私钥、API key 时用 <已省略> 占位，不要原样抄。

对话轮次：
"""


def setup_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def log(message: str) -> None:
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"{stamp}  {message}"
    print(line)
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except Exception:
        pass


# ---------------------------------------------------------------------------
# 队列读取
# ---------------------------------------------------------------------------

def load_state() -> dict:
    if not STATE_PATH.exists():
        return {"handled": {}}
    try:
        raw = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return {"handled": {}}
        raw.setdefault("handled", {})
        return raw
    except Exception:
        return {"handled": {}}


def save_state(state: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STATE_PATH)


class JudgeLock:
    """单实例锁。判定会跑几分钟并直接改 kb/ 和 git 历史，两个进程同时跑会
    各判一遍同一批轮次、写出重复笔记（实测：并发两次各写 7 篇，标题不同但内容重叠）。
    这里用 O_EXCL 建锁文件，进程退出时删掉；崩溃留下的锁按时间判为过期。
    """

    def __init__(self, path: Path = LOCK_PATH, stale: int = LOCK_STALE_SECONDS):
        self.path = path
        self.stale = stale
        self.fd: int | None = None

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            try:
                age = time.time() - self.path.stat().st_mtime
            except OSError:
                age = 0
            if age > self.stale:
                try:
                    self.path.unlink()
                except OSError:
                    pass
            else:
                owner = ""
                try:
                    owner = self.path.read_text(encoding="utf-8").strip()
                except OSError:
                    pass
                raise RuntimeError(
                    f"另一个判定进程正在运行（锁 {self.path}，已 {int(age)} 秒，{owner}）。"
                    "确认没有在跑就删掉这个锁文件。"
                )
        try:
            self.fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(self.fd, f"pid={os.getpid()} since={datetime.now().isoformat(timespec='seconds')}".encode())
        except FileExistsError:
            raise RuntimeError(f"抢锁失败：{self.path} 已被占用")
        except OSError as exc:
            raise RuntimeError(f"无法创建锁文件 {self.path}：{exc}")

    def release(self) -> None:
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
            self.fd = None
        try:
            self.path.unlink()
        except OSError:
            pass


def queue_days(since: str | None) -> list[Path]:
    if not QUEUE_ROOT.exists():
        return []
    days = []
    for entry in sorted(QUEUE_ROOT.iterdir()):
        if not entry.is_dir():
            continue
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", entry.name):
            continue
        if since and entry.name < since:
            continue
        days.append(entry)
    return days


def iter_records(since: str | None):
    """按时间顺序产出 (date_str, record)。"""
    for day in queue_days(since):
        for file in sorted(day.glob("*.jsonl")):
            try:
                text = file.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            for line in text.splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                if not isinstance(rec, dict):
                    continue
                yield day.name, rec


def record_key(rec: dict) -> str:
    sid = rec.get("sessionId") or "unknown"
    turn = rec.get("turn")
    return f"{sid}:{turn}"


# ---------------------------------------------------------------------------
# 规则预筛
# ---------------------------------------------------------------------------

def prefilter(rec: dict) -> tuple[bool, str]:
    """返回 (是否保留, 原因)。"""
    user = (rec.get("user") or "").strip()
    assistant = (rec.get("assistant") or "").strip()

    if not user and not assistant:
        return False, "空轮次"
    if CHITCHAT.match(user):
        return False, "寒暄"
    if len(user) < MIN_USER_CHARS and len(assistant) < 400:
        return False, "信息量过低"
    if len(user) + len(assistant) < MIN_TOTAL_CHARS:
        return False, "信息量过低"

    # 只调了工具、没有任何解释的轮次多半是机械操作
    if not assistant and len(user) < 200:
        return False, "只有动作没有结论"

    return True, "ok"


# ---------------------------------------------------------------------------
# headless 判定
# ---------------------------------------------------------------------------

def dsh_command() -> list[str] | None:
    """构造 headless 调用命令。Windows 上用 Electron 跑 node。"""
    if DSH_EXE and DSH_BIN and DSH_EXE.exists() and DSH_BIN.exists():
        return [str(DSH_EXE), str(DSH_BIN)]
    found = None
    for name in ("dsh", "dsh.cmd", "dsh.exe"):
        from shutil import which
        found = which(name)
        if found:
            break
    return [found] if found else None


def _writable(path: Path) -> bool:
    """真写一个探针文件来确认可写，不要只信 os.access（Windows 上不可靠）。"""
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".write-probe"
        probe.write_text("x", encoding="utf-8")
        probe.unlink()
        return True
    except Exception:
        return False


def pick_judge_home() -> Path:
    """挑一个可写的目录当 DSH_HOME 副本。全都不行时抛错并说清原因。"""
    tried = []
    for cand in JUDGE_HOME_CANDIDATES:
        if cand is None:
            continue
        if _writable(cand):
            return cand
        tried.append(str(cand))
    raise RuntimeError(
        "找不到可写的判定用 DSH_HOME，已试过：" + "、".join(tried)
        + "。用环境变量 DSH_JUDGE_HOME 指定一个可写目录。"
    )


def prepare_judge_home(force: bool = False) -> Path:
    """准备一个可写的 DSH_HOME，供 headless 判定使用。

    复制三样东西过去：headless profile 目录、账号凭据、home 级 patch。
    缺凭据 headless 会报 ACCOUNT_SIGN_IN_REQUIRED；缺 profile 直接起不来。
    已准备好（有 .prepared 标记且 profile 在）就复用，force=True 时重建。
    """
    target = pick_judge_home()
    marker = target / ".prepared"
    dst_profile = target / "profiles" / "headless"

    if marker.exists() and dst_profile.is_dir() and not force:
        return target

    src_profile = DSH_HOME / "profiles" / "headless"
    if not src_profile.is_dir():
        raise RuntimeError(f"找不到 headless profile：{src_profile}")

    if dst_profile.exists():
        shutil.rmtree(dst_profile, ignore_errors=True)
    dst_profile.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src_profile, dst_profile)

    copied = []
    for name in (".credentials.yaml", "cordis.patch.yml"):
        src = DSH_HOME / name
        if src.is_file():
            shutil.copy2(src, target / name)
            copied.append(name)

    marker.write_text(
        json.dumps(
            {
                "prepared": datetime.now().isoformat(timespec="seconds"),
                "source_home": str(DSH_HOME),
                "copied": copied,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return target


def call_headless(prompt: str, timeout_s: int = 420) -> str:
    """跑一次 DSH headless，返回 stdout 文本。Windows 下走 stdin 避开命令行长度限制。"""
    cmd = dsh_command()
    if not cmd:
        raise RuntimeError("找不到 dsh 可执行文件，无法调用 headless 判定")

    home = prepare_judge_home()

    env = dict(os.environ)
    env["DSH_HOME"] = str(home)           # 可写副本，避免 EPERM
    env["DSH_KB_QUEUE_DISABLE"] = "1"      # 不让判定自身再进队列
    # 用 Electron 跑 bin.js 时必须置 1；走 PATH 里的 dsh 时不要覆盖用户环境。
    if DSH_BIN and DSH_BIN.exists():
        env["ELECTRON_RUN_AS_NODE"] = "1"


    args = cmd + ["--profile", "headless"]
    use_stdin = os.name == "nt"

    proc = subprocess.run(
        args,
        input=prompt if use_stdin else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_s,
        env=env,
        cwd=str(ROOT),
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"headless 退出码 {proc.returncode}：{(proc.stderr or '').strip()[:500]}"
        )
    return proc.stdout or ""


def parse_judgement(text: str) -> list[dict]:
    """从模型输出里抠出 JSON 数组，容忍代码围栏和前后闲聊。"""
    if not text:
        return []
    cleaned = text.strip()
    # 去掉 ```json 围栏
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("[")
    end = cleaned.rfind("]")
    if start < 0 or end < start:
        return []
    payload = cleaned[start:end + 1]
    try:
        data = json.loads(payload)
    except Exception:
        # 常见：尾逗号
        try:
            data = json.loads(re.sub(r",\s*([\]}])", r"\1", payload))
        except Exception:
            return []
    if not isinstance(data, list):
        return []
    out = []
    for item in data:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        content = str(item.get("content") or "").strip()
        if not title or not content:
            continue
        category = str(item.get("category") or "").strip()
        if category not in CATEGORIES:
            category = "技术笔记"
        out.append({
            "id": item.get("id"),
            "title": title,
            "category": category,
            "tags": str(item.get("tags") or "").strip(),
            "content": content,
        })
    return out


# ---------------------------------------------------------------------------
# 写入 KB
# ---------------------------------------------------------------------------

def load_ingest():
    path = ROOT / "scripts" / "kb_ingest.py"
    if not path.exists():
        raise RuntimeError(f"找不到 {path}")
    spec = importlib.util.spec_from_file_location("kb_ingest", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def normalize_title(text: str) -> str:
    """去掉标点、空格、大小写差异，只留中英文数字，用于标题比对。"""
    return re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", (text or "").lower())


def title_similarity(a: str, b: str) -> float:
    from difflib import SequenceMatcher

    na, nb = normalize_title(a), normalize_title(b)
    if not na or not nb:
        return 0.0
    return SequenceMatcher(None, na, nb).ratio()


def check_duplicate(ingest, title: str, limit: int = 5) -> dict | None:
    """写前查重：只有标题几乎一致才算重复，返回那条文档。

    不用 BM25 分数当门槛——同主题但结论不同的笔记分数一样很高，
    按分数判会把新知识误判成重复直接丢掉。宁可多写一篇，也不丢内容。
    """
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            ingest.do_check(title[:40], limit)
        payload = json.loads(buf.getvalue().strip() or "{}")
    except Exception:
        return None

    best, best_score = None, 0.0
    for hit in payload.get("hits") or []:
        score = title_similarity(title, str(hit.get("title") or ""))
        if score > best_score:
            best, best_score = hit, score
    if best is None or best_score < DEDUPE_TITLE_RATIO:
        return None
    return {**best, "title_ratio": round(best_score, 3)}


def write_note(ingest, item: dict, commit: bool, dedupe: bool = True) -> dict:
    """调用 kb_ingest 写入一条笔记，按它的真实返回码判定成败。

    kb_ingest.main() 成功时返回 0、失败时返回非 0 或抛 SystemExit，
    并把结果 JSON 打到 stdout。这里把 stdout 接住，只有 code==0 且
    JSON 里 ok 为真才算写入成功——否则上层会把没落盘的内容当成已入库。
    """
    title = item["title"]

    if dedupe:
        hit = check_duplicate(ingest, title)
        if hit is not None:
            return {
                "ok": True,
                "skipped": True,
                "reason": "duplicate",
                "title": title,
                "existing": hit.get("path"),
                "title_ratio": hit.get("title_ratio"),
            }

    body = f"# {title}\n\n{item['content'].rstrip()}\n"

    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as fh:
        fh.write(body)
        tmp_path = fh.name

    argv = [
        "--title", title,
        "--category", item["category"],
        "--content-file", tmp_path,
        "--message", f"知识入库：{title}",
    ]
    if item.get("tags"):
        argv += ["--tags", item["tags"]]
    if not commit:
        argv.append("--no-commit")

    old_argv = sys.argv
    buf = io.StringIO()
    code = 1
    try:
        sys.argv = ["kb_ingest.py"] + argv
        with contextlib.redirect_stdout(buf):
            try:
                code = ingest.main()
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 1
    except Exception as exc:
        return {"ok": False, "title": title, "error": str(exc)}
    finally:
        sys.argv = old_argv
        try:
            os.unlink(tmp_path)
        except Exception:
            pass

    raw = buf.getvalue().strip()
    try:
        result = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        result = {"raw": raw[:400]}

    ok = code == 0 and result.get("ok") is True
    if not ok:
        return {
            "ok": False,
            "title": title,
            "category": item["category"],
            "error": result.get("error") or result.get("raw") or f"kb_ingest 退出码 {code}",
        }
    return {
        "ok": True,
        "title": title,
        "category": item["category"],
        "path": (result.get("write") or {}).get("path"),
        "action": (result.get("write") or {}).get("action"),
        "commit": result.get("commit"),
    }


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def main() -> int:
    setup_stdout()
    parser = argparse.ArgumentParser(description="folder-kb 夜间判定与入库")
    parser.add_argument("--dry-run", action="store_true", help="只扫描和预筛，不调模型不写盘")
    parser.add_argument("--status", action="store_true", help="只报告队列与状态")
    parser.add_argument("--limit", type=int, default=40, help="本次最多判定多少条（默认 40）")
    parser.add_argument("--since", default=None, help="只看该日期之后的队列，格式 YYYY-MM-DD")
    parser.add_argument("--no-commit", action="store_true", help="写入但不 git 提交")
    parser.add_argument("--keep-days", type=int, default=7, help="队列保留天数（默认 7，0 表示不清理）")
    args = parser.parse_args()

    if not QUEUE_ROOT.exists():
        log(f"队列目录不存在：{QUEUE_ROOT}（插件 dsh-kb-queue 尚未写入任何轮次）")
        return 2 if not args.status else 0

    state = load_state()
    handled = state.get("handled", {})

    days = queue_days(args.since)
    all_records = list(iter_records(args.since))
    new_records = [(d, r) for d, r in all_records if record_key(r) not in handled]

    log(f"队列：{len(days)} 天 / {len(all_records)} 条记录，其中 {len(new_records)} 条未处理")

    if args.status:
        for day in days:
            files = list(day.glob("*.jsonl"))
            count = sum(1 for _ in iter_records_for_day(day))
            print(f"  {day.name}  {count} 条 / {len(files)} 个会话文件")
        print(f"  已处理累计：{len(handled)} 条")
        return 0

    keep, drop = [], {}
    for day, rec in new_records:
        ok, reason = prefilter(rec)
        if ok:
            keep.append((day, rec))
        else:
            drop[reason] = drop.get(reason, 0) + 1

    log(f"预筛：保留 {len(keep)} 条，丢弃 {sum(drop.values())} 条（{', '.join(f'{k} {v}' for k, v in drop.items()) or '无'}）")

    if args.dry_run:
        for day, rec in keep[:args.limit]:
            user = (rec.get("user") or "").replace("\n", " ")[:70]
            print(f"  [{day}] turn={rec.get('turn')}  {len(rec.get('user') or '')}+{len(rec.get('assistant') or '')} 字  {user}…")
        if len(keep) > args.limit:
            print(f"  …还有 {len(keep) - args.limit} 条未显示")
        return 0

    if not keep:
        log("没有需要判定的轮次")
        mark_handled(state, new_records, handled)
        save_state(state)
        cleanup(args.keep_days)
        return 0

    lock = JudgeLock()
    try:
        lock.acquire()
    except RuntimeError as exc:
        log(f"跳过本次判定：{exc}")
        return 6

    try:
        return run_judgement(args, keep, handled, state)
    finally:
        lock.release()


def run_judgement(args, keep, handled, state) -> int:
    """真正跑判定与写入。锁由调用方持有。"""
    ingest = load_ingest()
    written = 0
    skipped = 0
    failed = 0
    batch: list[tuple[str, dict]] = []
    batch_chars = 0
    batches = 0

    def flush() -> None:
        nonlocal written, skipped, failed, batch, batch_chars, batches
        if not batch:
            return
        failed_indexes: set[int] = set()
        batches += 1
        prompt = build_batch_prompt(batch)
        log(f"第 {batches} 批判定：{len(batch)} 条，{batch_chars} 字符")
        try:
            raw = call_headless(prompt)
            items = parse_judgement(raw)
        except Exception as exc:
            log(f"  判定失败：{exc}")
            failed += len(batch)
            batch, batch_chars = [], 0
            return

        log(f"  模型判定 {len(items)} 条值得入库")

        # 模型返回的 id 是本批里的 1-based 序号，用它反查原始轮次。
        # 写失败的那一轮不标 handled，留给下次重试；其余都算已判定。
        for item in items:
            idx = int(item.get("id") or 0)
            if not 1 <= idx <= len(batch):
                # 序号越界说明模型多编了一条，内容可能是真的但不属于本批任何轮次。
                log(f"  ? 序号 {idx} 不在本批 1..{len(batch)} 范围内：{item['title']}")
            result = write_note(ingest, item, commit=not args.no_commit)
            if result.get("skipped"):
                skipped += 1
                log(f"  = 已存在同主题，跳过：{item['title']} → {result.get('existing')}")
            elif result.get("ok"):
                written += 1
                log(f"  + {item['category']}/{item['title']}")
            else:
                failed += 1
                if 1 <= idx <= len(batch):
                    failed_indexes.add(idx)
                log(f"  ! 写入失败 {item['title']}：{result.get('error')}")

        # 判定成功 = 这批轮次已经被看过。被模型判为"不值得入库"的轮次也该标
        # handled，否则每晚都会重新送判，永远清不掉队列。
        # 唯一要留下重试的是"判为值得入库但写盘失败"的轮次，以及序号越界的条目。
        stamp = datetime.now().isoformat(timespec="seconds")
        for index, (day, rec) in enumerate(batch, start=1):
            if index in failed_indexes:
                continue
            handled[record_key(rec)] = stamp
        batch, batch_chars = [], 0
        save_state({"handled": handled})

    sent = 0
    for day, rec in keep:
        if sent >= args.limit:
            break
        size = len(rec.get("user") or "") + len(rec.get("assistant") or "")
        if batch and (len(batch) >= MAX_ITEMS_PER_BATCH or batch_chars + size > MAX_CHARS_PER_BATCH):
            flush()
        batch.append((day, rec))
        batch_chars += size
        sent += 1
    flush()

    save_state({"handled": handled})
    cleanup(args.keep_days)

    log(f"本次完成：写入 {written} 条，跳过 {skipped} 条，失败 {failed} 条，判定批次 {batches}")
    if failed and not (written or skipped):
        return 5
    return 4 if failed else 0


def iter_records_for_day(day: Path):
    for file in sorted(day.glob("*.jsonl")):
        try:
            text = file.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        for line in text.splitlines():
            if line.strip():
                yield line


def build_batch_prompt(batch: list[tuple[str, dict]]) -> str:
    parts = [PROMPT]
    for index, (day, rec) in enumerate(batch, start=1):
        parts.append(f"\n--- 轮次 {index}（日期 {day}，会话 {rec.get('sessionId') or '?'}，第 {rec.get('turn')} 轮）---")
        parts.append(f"[用户]\n{(rec.get('user') or '').strip()}")
        if rec.get("assistant"):
            parts.append(f"\n[助手]\n{(rec.get('assistant') or '').strip()}")
        if rec.get("tools"):
            parts.append(f"\n[本轮调用工具] {', '.join(rec['tools'][:20])}")
    return "\n".join(parts)


def mark_handled(state: dict, records, handled: dict) -> None:
    stamp = datetime.now().isoformat(timespec="seconds")
    for _day, rec in records:
        handled[record_key(rec)] = stamp


def cleanup(keep_days: int) -> None:
    if keep_days <= 0:
        return
    cutoff = (date.today() - timedelta(days=keep_days)).isoformat()
    removed = 0
    for entry in list(QUEUE_ROOT.iterdir()):
        if not entry.is_dir() or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", entry.name):
            continue
        if entry.name >= cutoff:
            continue
        try:
            for child in entry.iterdir():
                child.unlink()
            entry.rmdir()
            removed += 1
        except Exception:
            pass
    if removed:
        log(f"清理过期队列目录 {removed} 个（早于 {cutoff}）")


if __name__ == "__main__":
    sys.exit(main())
