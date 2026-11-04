"""扫描 PE 里所有与 CPU 特性/开关相关的可打印字符串。

用法: python tools/scan_cpu_strings.py <pe> [<pe> ...]
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

KEY = re.compile(r"(?i)avx|cpu_level|noavx|feature|cpu_feature|xcr0|xsave|xgetbv|cpuid|"
                 r"isa_|-force|-no[a-z]{2,}|disable")


def main(argv: list[str]) -> int:
    for f in argv[1:]:
        path = Path(f)
        data = path.read_bytes()
        seen: set[str] = set()
        out: list[str] = []
        for m in re.finditer(rb"[\x20-\x7e]{4,160}", data):
            t = m.group().decode("latin-1")
            if KEY.search(t) and t not in seen and len(t) <= 80:
                seen.add(t)
                out.append(t)
        print(f"== {path.name}: {len(out)} 条")
        for t in out[:120]:
            print("  ", t)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
