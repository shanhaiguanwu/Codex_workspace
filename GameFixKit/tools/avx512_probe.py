"""直接执行 CPUID / XGETBV，检查 AVX-512 的"CPU 报告 vs OS 状态"真实情况。

用途：区分
  A) CPUID 报 AVX512F=0 且 XCR0 无 ZMM 位  → 本机根本没有可用 AVX-512（游戏检测错了/代码路径错）
  B) CPUID 报 AVX512F=1 但 XCR0 无 ZMM 位  → CPU 支持、OS/虚拟化未启用 ZMM 状态（经典 #UD 陷阱）
  C) 两者都为 1                              → 运行时应该可用（问题在别处）

纯 ctypes + VirtualAlloc 执行十几字节机器码，不需要编译器。
"""

from __future__ import annotations

import ctypes
import struct
import sys

PAGE_EXECUTE_READWRITE = 0x40
MEM_COMMIT_RESERVE = 0x3000


def _exec_stub(code: bytes):
    k32 = ctypes.windll.kernel32
    k32.VirtualAlloc.restype = ctypes.c_void_p
    addr = k32.VirtualAlloc(None, 4096, MEM_COMMIT_RESERVE, PAGE_EXECUTE_READWRITE)
    if not addr:
        raise OSError("VirtualAlloc 失败")
    ctypes.memmove(addr, code, len(code))
    return addr


def cpuid(leaf: int, subleaf: int = 0) -> tuple[int, int, int, int]:
    # void f(uint32 leaf, uint32 subleaf, uint32* out)
    # push rbx; mov eax,ecx; mov ecx,edx; cpuid; mov [r8],eax; mov [r8+4],ebx;
    # mov [r8+8],ecx; mov [r8+12],edx; pop rbx; ret
    code = bytes.fromhex("53 89 C8 89 D1 0F A2 41 89 00 41 89 58 04 41 89 48 08 41 89 50 0C 5B C3")
    addr = _exec_stub(code)
    fn = ctypes.CFUNCTYPE(None, ctypes.c_uint32, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32))(addr)
    out = (ctypes.c_uint32 * 4)()
    fn(leaf, subleaf, out)
    return out[0], out[1], out[2], out[3]


def xgetbv() -> int:
    # xor ecx,ecx; xgetbv; shl rdx,32; or rax,rdx; ret
    code = bytes.fromhex("31 C9 0F 01 D0 48 C1 E2 20 48 09 D0 C3")
    addr = _exec_stub(code)
    fn = ctypes.CFUNCTYPE(ctypes.c_uint64)(addr)
    return int(fn())


def main() -> int:
    max_leaf, vendor_b, vendor_c, vendor_d = cpuid(0)
    vendor = struct.pack("<III", vendor_b, vendor_c, vendor_d).decode("latin-1", "replace").strip("\x00")
    print(f"CPUID 最大叶: 0x{max_leaf:X}  vendor: {vendor!r}")
    _, ebx, _, _ = cpuid(1)
    print(f"leaf1 ECX=0x{cpuid(1)[2]:08X} EDX=0x{cpuid(1)[3]:08X}")
    # leaf 7 subleaf 0
    _, ebx7, ecx7, edx7 = cpuid(7, 0)
    has_avx512f = bool(ebx7 & (1 << 16))
    has_avx512dq = bool(ebx7 & (1 << 17))
    has_avx512bw = bool(ebx7 & (1 << 30))
    has_avx512vl = bool(ebx7 & (1 << 31))
    has_avx2 = bool(ebx7 & (1 << 5))
    print(f"leaf7 EBX=0x{ebx7:08X}: AVX2={has_avx2} AVX512F={has_avx512f} "
          f"AVX512DQ={has_avx512dq} AVX512BW={has_avx512bw} AVX512VL={has_avx512vl}")
    xcr0 = xgetbv()
    print(f"XCR0 = 0x{xcr0:X}  (SSE={bool(xcr0 & 2)} AVX={bool(xcr0 & 4)} "
          f"AVX512-opmask={bool(xcr0 & 0x20)} ZMM_Hi256={bool(xcr0 & 0x40)} Hi16_ZMM={bool(xcr0 & 0x80)})")
    k32 = ctypes.windll.kernel32
    pf = {39: "AVX", 40: "AVX2", 41: "AVX512F", 52: "AVX512DQ", 53: "AVX512BW", 54: "AVX512VL"}
    for const, name in pf.items():
        print(f"IsProcessorFeaturePresent({name}) = {bool(k32.IsProcessorFeaturePresent(const))}")
    # 结论
    if has_avx512f and not (xcr0 & 0xE0):
        print("\n结论: B) CPUID 报告 AVX-512，但 OS XCR0 未启用 ZMM 状态 → 执行任何 EVEX 指令都会 #UD")
    elif not has_avx512f:
        print("\n结论: A) CPUID 不报告 AVX-512（可能被虚拟化屏蔽）；若游戏仍执行 EVEX 代码则属游戏检测/派发缺陷")
    else:
        print("\n结论: C) AVX-512 运行时可用")
    return 0


if __name__ == "__main__":
    sys.exit(main())
