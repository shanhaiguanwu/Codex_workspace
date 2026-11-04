"""受控验证：在**子进程**里执行一条 AVX-512(EVEX) 指令，观察进程退出码。

预期（本机当前 Hyper-V 开启、XCR0 无 ZMM 位）: 退出码 = 0xC000001D (3221225501)
如果 XCR0 正常启用 ZMM（关闭 Hyper-V 后）: 执行成功、正常退出 0。

主进程不会崩溃：指令只在子进程的 RWX 内存里执行。
"""

from __future__ import annotations

import ctypes
import subprocess
import sys

PAGE_EXECUTE_READWRITE = 0x40
MEM_COMMIT_RESERVE = 0x3000


def run_in_child() -> int:
    k32 = ctypes.windll.kernel32
    k32.VirtualAlloc.restype = ctypes.c_void_p
    addr = k32.VirtualAlloc(None, 4096, MEM_COMMIT_RESERVE, PAGE_EXECUTE_READWRITE)
    if not addr:
        print("VirtualAlloc 失败")
        return 1
    # 准备一个合法可读缓冲区（16 字节对齐无所谓，vmovdqu 支持非对齐）
    buf = ctypes.create_string_buffer(b"\x11" * 256)
    # vmovdqu32 zmm0, [rcx]  (EVEX.512.F3.0F.W0 6F /r) = 62 F1 7E 48 6F 01
    # 然后 ret
    code = bytes.fromhex("62 F1 7E 48 6F 01 C3")
    ctypes.memmove(addr, code, len(code))
    fn = ctypes.CFUNCTYPE(None, ctypes.c_void_p)(addr)
    fn(ctypes.cast(buf, ctypes.c_void_p))
    return 0


def main(argv: list[str]) -> int:
    if "--child" in argv:
        try:
            return run_in_child()
        except OSError as exc:
            print(f"child error: {exc}")
            return 2
    res = subprocess.run([sys.executable, __file__, "--child"], capture_output=True, text=True,
                         encoding="utf-8", errors="replace", timeout=60)
    code = res.returncode & 0xFFFFFFFF
    print(f"子进程退出码: {res.returncode} (0x{code:08X})")
    if code == 0xC000001D:
        print("结论: AVX-512 指令在本进程环境触发 ILLEGAL_INSTRUCTION —— 与 CS2 崩溃码完全一致")
    elif res.returncode == 0:
        print("结论: AVX-512 指令可正常执行（XCR0 已启用 ZMM 状态）")
    else:
        print(f"其它结果: stdout={res.stdout!r} stderr={res.stderr!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
