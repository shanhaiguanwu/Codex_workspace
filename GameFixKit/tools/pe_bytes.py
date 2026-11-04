"""读取 PE 指定 RVA 的字节（用于查看崩溃指令），纯标准库。

用法: python tools/pe_bytes.py <pe-file> <rva-hex> [count]
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path


def rva_to_offset(data: bytes, rva: int) -> tuple[int, str]:
    e_lfanew = struct.unpack_from("<I", data, 0x3C)[0]
    n_sections = struct.unpack_from("<H", data, e_lfanew + 6)[0]
    opt_size = struct.unpack_from("<H", data, e_lfanew + 20)[0]
    sec_table = e_lfanew + 24 + opt_size
    for i in range(n_sections):
        off = sec_table + i * 40
        name = data[off:off + 8].rstrip(b"\0").decode("latin-1")
        vsize, vaddr, raw_size, raw_ptr = struct.unpack_from("<IIII", data, off + 8)
        if vaddr <= rva < vaddr + max(vsize, raw_size):
            return raw_ptr + (rva - vaddr), name
    raise ValueError(f"RVA 0x{rva:X} 不在任何节内")


def main(argv: list[str]) -> int:
    path = Path(argv[1])
    rva = int(argv[2], 16)
    count = int(argv[3]) if len(argv) > 3 else 32
    data = path.read_bytes()
    off, sec = rva_to_offset(data, rva)
    chunk = data[off:off + count]
    print(f"{path.name}: RVA 0x{rva:X} -> file offset 0x{off:X} (节 {sec})")
    print("hex:", " ".join(f"{b:02X}" for b in chunk))
    print("txt:", "".join(chr(b) if 32 <= b < 127 else "." for b in chunk))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
