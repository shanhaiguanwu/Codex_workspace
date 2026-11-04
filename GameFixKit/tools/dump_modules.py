"""列出 minidump 里的模块，并标出"非系统 / 非 Steam 目录"的可疑模块。

用法: python tools/dump_modules.py <file.dmp>
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tools.parse_minidump import parse  # noqa: E402

TRUSTED_ROOTS = (
    r"c:\windows",
    r"a:\program files\steam",
)


def main(argv: list[str]) -> int:
    path = Path(argv[1])
    info = parse(path, want_modules=True)
    mods = info["modules"]
    print(f"file={path.name} modules={len(mods)}")
    trusted = re.compile("|".join("^" + re.escape(r) for r in TRUSTED_ROOTS), re.I)
    suspicious = [m for m in mods if not trusted.match(m["name"])]
    print(f"\n== 可疑/第三方模块（{len(suspicious)}）==")
    for m in suspicious:
        print(f"  {m['base']}  {m['size']:>10,}  {m['name']}")
    keywords = ("tier0", "cs2", "engine2", "steamclient", "gameoverlay", "vac", "nvwgf", "amd", "vulkan")
    print("\n== 与游戏/驱动相关的模块 ==")
    for m in mods:
        if any(k in m["name"].lower() for k in keywords):
            print(f"  {m['base']}  {m['size']:>10,}  {m['name']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
