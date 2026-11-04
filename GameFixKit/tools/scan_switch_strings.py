"""扫描 PE 里与 CPU 特性开关/命令行开关相关的字符串。

用法: python tools/scan_switch_strings.py <pe-file>
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

PATTERNS = [
    re.compile(rb"(?i)avx512|avx-512|noavx|disableavx|avx_?off"),
    re.compile(rb"(?i)cpuid|xgetbv|xcr0"),
    re.compile(rb"(?i)^-[a-z][a-z0-9_]{2,30}$"),
    re.compile(rb"(?i)command.?line|argv|launch.?option"),
    re.compile(rb"(?i)steam_appid|SteamAppId|steamgameid"),
    re.compile(rb"(?i)hyper-?v|virtual machine|vmware|virtualbox"),
]


def main(argv: list[str]) -> int:
    path = Path(argv[1])
    data = path.read_bytes()
    seen: set[str] = set()
    hits: list[tuple[str, str]] = []
    for pat in PATTERNS:
        for m in pat.finditer(data):
            start = m.start()
            # 扩到可打印字符串边界
            a = start
            while a > 0 and 0x20 <= data[a - 1] < 0x7F:
                a -= 1
            b = start
            while b < len(data) and 0x20 <= data[b] < 0x7F:
                b += 1
            s = data[a:b].decode("latin-1")
            if len(s) < 4 or len(s) > 120 or s in seen:
                continue
            seen.add(s)
            hits.append((pat.pattern.decode("latin-1"), s))
    print(f"命中 {len(hits)} 条")
    for pat, s in hits[:250]:
        print(f"  [{pat}] {s}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
