"""从 ArduPilot 官方参数文档抓取参数锚点，生成 data/official_sections.txt。

build_paramdict.py 用它判断某个参数是否仍是当前固件版本的标准参数
（在文档里存在 = 标准；不存在 = 旧版/厂商自定义/已废弃）。

用法：
  python scripts/fetch_official_sections.py                     # Copter（默认）
  python scripts/fetch_official_sections.py --vehicle plane
  python scripts/fetch_official_sections.py --file local.html   # 离线：从本地 html 抽
"""

from __future__ import annotations

import argparse
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kbcore import config  # noqa: E402

URL = "https://ardupilot.org/{vehicle}/docs/parameters.html"
# 目录树里的条目形如 href="#mot-thst-hover-thrust-hover-value">MOT_THST_HOVER: ...
ANCHOR_RE = re.compile(r'href="#(param-)?([a-z0-9][a-z0-9-]*)"[^>]*>\s*([A-Z][A-Z0-9_]{2,}):')


def extract(text: str) -> list[str]:
    """返回参数锚点 slug 列表（小写、下划线换连字符），去重保序。"""
    seen: dict[str, None] = {}
    for _param_prefix, slug, name in ANCHOR_RE.findall(text):
        key = name.lower().replace("_", "-")
        seen.setdefault(key, None)
        # 文档里的 slug 有时会带后缀（如 mot-thst-hover-thrust-hover-value），
        # 两种都收，is_standard 的前缀匹配都能命中。
        seen.setdefault(slug, None)
    return list(seen)


def main() -> int:
    ap = argparse.ArgumentParser(description="抓 ArduPilot 官方参数锚点")
    ap.add_argument("--vehicle", default="copter", help="copter / plane / rover / sub / copter-heli")
    ap.add_argument("--file", default="", help="从本地 html 文件抽取，不联网")
    ap.add_argument("--out", default="", help="输出路径，默认 data/official_sections.txt")
    ap.add_argument("--timeout", type=float, default=60.0)
    args = ap.parse_args()

    if args.file:
        html = Path(args.file).read_text(encoding="utf-8", errors="ignore")
        source = args.file
    else:
        url = URL.format(vehicle=args.vehicle)
        req = urllib.request.Request(url, headers={"User-Agent": "folder-kb/1.0"})
        with urllib.request.urlopen(req, timeout=args.timeout) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
        source = url

    slugs = extract(html)
    if not slugs:
        print("没抽到锚点：文档结构可能变了，检查 ANCHOR_RE", file=sys.stderr)
        return 2

    out = Path(args.out) if args.out else config.DATA_DIR / "official_sections.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(slugs) + "\n", encoding="utf-8")
    print(f"来源：{source}")
    print(f"锚点 {len(slugs)} 条 → {out}")
    print(f"样例：{', '.join(slugs[:6])}")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    raise SystemExit(main())
