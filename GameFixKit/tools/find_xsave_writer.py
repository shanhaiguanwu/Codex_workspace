"""在指定目录里找写入 xsaveremovefeature / bcdedit 的二进制或脚本。

用法: python tools/find_xsave_writer.py <dir> [<dir> ...]
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

PATTERNS = {
    "xsaveremovefeature": [b"xsaveremovefeature", b"XSAVEREMOVEFEATURE", b"xsaveaddfeature"],
    "bcdedit": [b"bcdedit", b"BCDEdit"],
    "hypervisorlaunchtype": [b"hypervisorlaunchtype", b"vsmlaunchtype"],
}
SKIP_EXT = {".pak", ".dat", ".bin", ".png", ".jpg", ".webp", ".woff2", ".zip", ".7z", ".mp4", ".log"}


def scan_dir(root: Path) -> list[tuple[str, str, str]]:
    hits: list[tuple[str, str, str]] = []
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            p = Path(dirpath) / name
            if p.suffix.lower() in SKIP_EXT:
                continue
            try:
                if p.stat().st_size > 80 * 1024 * 1024:
                    continue
                data = p.read_bytes()
            except OSError:
                continue
            for label, pats in PATTERNS.items():
                for pat in pats:
                    if pat in data:
                        hits.append((label, str(p), pat.decode("latin-1")))
                        break
    return hits


def main(argv: list[str]) -> int:
    total = 0
    for root in argv[1:]:
        r = Path(root)
        if not r.exists():
            print(f"[skip] 不存在: {root}")
            continue
        hits = scan_dir(r)
        print(f"== {root}: {len(hits)} 命中")
        for label, path, pat in hits[:40]:
            print(f"  [{label}] {path}  ({pat})")
        total += len(hits)
    print(f"\n合计命中: {total}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
