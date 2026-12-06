"""解析 .apj 固件：板型、镜像大小、版本字符串。

用法：
  python scripts/apj_info.py FIRMWARE.apj [MORE.apj ...]
"""

from __future__ import annotations

import base64
import gzip
import json
import re
import sys
from pathlib import Path


def describe(p: Path) -> None:
    raw = p.read_bytes()
    meta = json.loads(raw)
    img = base64.b64decode(meta["image"])
    try:
        bin_data = gzip.decompress(img)
    except Exception:
        bin_data = img
    text = bin_data.decode("latin-1", errors="ignore")
    found = sorted(set(re.findall(r"(ArduCopter[ -~]{0,40}|ChibiOS[ -~]{0,30}|[A-Z][A-Za-z_]+_FC[ -~]{0,20})", text)))
    print(f"\n=== {p.name} ===")
    print(f"  board_id: {meta.get('board_id')}  magic: {meta.get('magic')}  镜像 {len(bin_data)/1024:.0f} KB")
    for s in found[:10]:
        print(f"  {s.strip()}")


def main(argv: list[str]) -> int:
    paths = [Path(a) for a in argv[1:]]
    if not paths:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    for p in paths:
        if not p.is_file():
            print(f"跳过（不存在）：{p}", file=sys.stderr)
            continue
        describe(p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
