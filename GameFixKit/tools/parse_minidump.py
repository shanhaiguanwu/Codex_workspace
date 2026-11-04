"""最小 Windows minidump 解析器（纯标准库）。

用途：在没有 WinDbg 的情况下，从 Steam/CS2 崩溃转储里读出：
- 异常码、异常地址、访问类型；
- 故障地址落在哪个模块（按模块基址+大小匹配）；
- 进程 ID / 系统版本 / 模块清单（可选）。

用法:
  python tools/parse_minidump.py <file.dmp> [--modules]
"""

from __future__ import annotations

import struct
import sys
from dataclasses import dataclass
from pathlib import Path

MINIDUMP_SIGNATURE = 0x504D444D  # 'MDMP'

STREAM_THREAD_LIST = 3
STREAM_MODULE_LIST = 4
STREAM_EXCEPTION = 6
STREAM_SYSTEM_INFO = 7
STREAM_MISC_INFO = 24

EXCEPTION_NAMES = {
    0xC0000005: "ACCESS_VIOLATION",
    0xC0000017: "NO_MEMORY",
    0xC000001D: "ILLEGAL_INSTRUCTION",
    0xC0000025: "NONCONTINUABLE_EXCEPTION",
    0xC000008C: "ARRAY_BOUNDS_EXCEEDED",
    0xC0000094: "INTEGER_DIVIDE_BY_ZERO",
    0xC0000096: "PRIVILEGED_INSTRUCTION",
    0xC00000FD: "STACK_OVERFLOW",
    0xC0000135: "DLL_NOT_FOUND",
    0xC0000142: "DLL_INIT_FAILED",
    0x80000003: "BREAKPOINT",
    0xE06D7363: "CPP_EXCEPTION",
    0xC0000409: "STACK_BUFFER_OVERRUN (__fastfail)",
}
ACCESS_NAMES = {0: "READ", 1: "WRITE", 8: "EXEC", 16: "DEP"}


@dataclass
class Module:
    name: str
    base: int
    size: int

    @property
    def end(self) -> int:
        return self.base + self.size


def _read_minidump_string(data: bytes, rva: int) -> str:
    if rva <= 0 or rva + 4 > len(data):
        return ""
    (length,) = struct.unpack_from("<I", data, rva)
    raw = data[rva + 4:rva + 4 + length]
    try:
        return raw.decode("utf-16-le", errors="replace")
    except Exception:  # noqa: BLE001
        return ""


def parse(path: Path, want_modules: bool = False) -> dict:
    data = path.read_bytes()
    if len(data) < 32:
        raise ValueError("文件太小，不是 minidump")
    sig, version, n_streams, dir_rva, checksum, ts, flags = struct.unpack_from("<IIIIIIQ", data, 0)
    if sig != MINIDUMP_SIGNATURE:
        raise ValueError(f"不是 minidump（signature=0x{sig:08X}）")
    streams: dict[int, tuple[int, int]] = {}
    for i in range(n_streams):
        stype, size, rva = struct.unpack_from("<III", data, dir_rva + i * 12)
        streams[stype] = (rva, size)

    out: dict = {"path": str(path), "size": len(data), "streams": sorted(streams)}

    # 系统信息
    if STREAM_SYSTEM_INFO in streams:
        rva, _size = streams[STREAM_SYSTEM_INFO]
        arch, level, rev, nproc, ptype = struct.unpack_from("<HHHBB", data, rva)
        major, minor, build, platform = struct.unpack_from("<IIII", data, rva + 8)
        out["system"] = {"arch": arch, "processors": nproc, "os": f"{major}.{minor}.{build}",
                         "platform": platform}

    # 模块表
    modules: list[Module] = []
    if STREAM_MODULE_LIST in streams:
        rva, _size = streams[STREAM_MODULE_LIST]
        (n_mods,) = struct.unpack_from("<I", data, rva)
        for i in range(n_mods):
            off = rva + 4 + i * 108
            base, size = struct.unpack_from("<QI", data, off)
            # MINIDUMP_MODULE: BaseOfImage 8 / SizeOfImage 4 / CheckSum 4 / TimeDateStamp 4 /
            # ModuleNameRva 4 → 名字 RVA 在 +20 处（此前误写 +24，导致模块名读错）
            name_rva = struct.unpack_from("<I", data, off + 20)[0]
            modules.append(Module(_read_minidump_string(data, name_rva), base, size))
    out["module_count"] = len(modules)

    # 异常
    exc = None
    if STREAM_EXCEPTION in streams:
        rva, _size = streams[STREAM_EXCEPTION]
        thread_id, _align = struct.unpack_from("<II", data, rva)
        code, eflags, n_params = struct.unpack_from("<III", data, rva + 8)
        (exc_address,) = struct.unpack_from("<Q", data, rva + 24)
        info = list(struct.unpack_from("<15Q", data, rva + 40))[:n_params]
        fault_mod = next((m for m in modules if m.base <= exc_address < m.end), None)
        exc = {
            "thread_id": thread_id,
            "code": f"0x{code:08X}",
            "name": EXCEPTION_NAMES.get(code, "UNKNOWN"),
            "address": f"0x{exc_address:016X}",
            "access": ACCESS_NAMES.get(info[0], info[0]) if info else None,
            "access_address": f"0x{info[1]:016X}" if len(info) > 1 else None,
            "module": fault_mod.name if fault_mod else None,
            "module_offset": f"+0x{exc_address - fault_mod.base:X}" if fault_mod else None,
        }
    out["exception"] = exc

    if want_modules:
        out["modules"] = [{"name": m.name, "base": f"0x{m.base:X}", "size": m.size} for m in modules]
    # 粗扫：与常见崩溃相关关键词（帮助判断是注入/驱动/反作弊）
    text = data.decode("latin-1", errors="ignore").lower()
    keywords = ["easyanticheat", "vac", "steamclient", "gameoverlay", "nvwgf2um", "nvoglv",
                "amdvlk", "atio6axx", "vulkan", "rtss", "afterburner", "discord", "nahimic",
                "overlay", "cs2", "tier0", "engine2"]
    out["keyword_hits"] = {k: text.count(k) for k in keywords if k in text}
    return out


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    path = Path(argv[1])
    info = parse(path, want_modules="--modules" in argv)
    print(f"文件: {info['path']}  ({info['size']:,} B, 流: {info['streams']})")
    print(f"模块数: {info['module_count']}  系统: {info.get('system')}")
    exc = info.get("exception")
    if exc:
        print("\n== 异常 ==")
        for k in ("thread_id", "code", "name", "address", "access", "access_address",
                  "module", "module_offset"):
            print(f"  {k:16}: {exc[k]}")
    print("\n== 关键词命中（近似） ==")
    print(" ", info.get("keyword_hits") or "无")
    if "--modules" in argv:
        print("\n== 模块（前 40） ==")
        for m in info["modules"][:40]:
            print(f"  {m['base']}  {m['size']:>10,}  {m['name']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
