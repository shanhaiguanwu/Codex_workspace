"""只读游戏专项检查；不加载、执行或改写游戏文件。

PE 字段依据 https://learn.microsoft.com/windows/win32/debug/pe-format 。
静态导入只能说明声明的依赖，不能模拟 Windows DLL 搜索或验证游戏完整性。
"""

from __future__ import annotations

import mmap
import os
import re
import struct
from pathlib import Path


def parse_pe(data) -> dict:
    """解析磁盘 PE 的机器类型和普通导入 DLL；畸形/越界输入抛 ValueError。"""
    def unpack(fmt: str, offset: int):
        size = struct.calcsize(fmt)
        if offset < 0 or offset + size > len(data):
            raise ValueError("PE 字段超出文件范围")
        return struct.unpack_from(fmt, data, offset)

    if len(data) < 64 or data[:2] != b"MZ":
        raise ValueError("不是有效的 DOS/PE 文件")
    pe, = unpack("<I", 0x3C)
    if pe < 64 or data[pe:pe + 4] != b"PE\0\0":
        raise ValueError("PE 签名无效")
    machine, sections = unpack("<HH", pe + 4)
    opt_size, = unpack("<H", pe + 20)
    opt = pe + 24
    magic, = unpack("<H", opt)
    if magic not in (0x10B, 0x20B):
        raise ValueError("不支持的 PE 可选头")
    directory_offset = 96 if magic == 0x10B else 112
    if opt_size < directory_offset or opt + opt_size > len(data):
        raise ValueError("PE 可选头被截断")
    if not 1 <= sections <= 96:
        raise ValueError("PE 节数量无效或超出 Windows 限制")
    arch = {0x14C: "x86", 0x8664: "x64", 0x1C4: "arm", 0xAA64: "arm64",
            0xA641: "arm64ec", 0xA64E: "arm64x"}.get(machine, "unknown")
    if (arch == "x86" and magic != 0x10B) or (arch in {"x64", "arm64", "arm64ec", "arm64x"} and magic != 0x20B):
        raise ValueError("PE 机器类型与可选头不一致")
    headers, = unpack("<I", opt + 60)
    section_table = opt + opt_size
    if headers < section_table + sections * 40 or headers > len(data):
        raise ValueError("PE 头范围无效")
    ranges = []
    for index in range(sections):
        virtual_size, rva, raw_size, raw = unpack("<IIII", section_table + index * 40 + 8)
        if raw_size and (raw < headers or raw + raw_size > len(data)):
            raise ValueError("PE 节的文件范围无效")
        ranges.append((rva, virtual_size, raw_size, raw))

    def locate(rva: int, size: int = 1) -> int:
        candidates = [rva] if rva < headers and rva + size <= headers else []
        for start, virtual_size, raw_size, raw in ranges:
            delta = rva - start
            if 0 <= delta and delta + size <= raw_size:
                candidates.append(raw + delta)
        if len(candidates) != 1:
            raise ValueError("PE RVA 不在唯一的文件支持范围内")
        return candidates[0]

    count, = unpack("<I", opt + directory_offset - 4)
    if count > (opt_size - directory_offset) // 8:
        raise ValueError("PE 数据目录被截断")
    imports = []
    seen_imports = set()
    delay_imports = False
    managed = False
    if count > 14:
        clr_rva, clr_size = unpack("<II", opt + directory_offset + 14 * 8)
        managed = bool(clr_rva or clr_size)
    if count > 13:
        delay_rva, delay_size = unpack("<II", opt + directory_offset + 13 * 8)
        delay_imports = bool(delay_rva or delay_size)
    if count > 1:
        import_rva, import_size = unpack("<II", opt + directory_offset + 8)
        if bool(import_rva) != bool(import_size):
            raise ValueError("PE 导入目录地址/大小不一致")
        if import_rva:
            if import_size < 20 or import_size > 4096 * 20:
                raise ValueError("PE 导入目录大小无效或超出检查限额")
            terminated = False
            for index in range(import_size // 20):
                descriptor = unpack("<IIIII", locate(import_rva + index * 20, 20))
                if not any(descriptor):
                    terminated = True
                    break
                name_rva = descriptor[3]
                if not name_rva:
                    raise ValueError("PE 导入 DLL 名称地址为空")
                # 名称逐字节映射，避免跨节或读到无文件内容的虚拟区域。
                name = bytearray()
                for offset in range(260):
                    value = data[locate(name_rva + offset)]
                    if value == 0:
                        break
                    name.append(value)
                else:
                    raise ValueError("PE 导入 DLL 名称未终止或过长")
                try:
                    decoded = name.decode("ascii")
                except UnicodeDecodeError as exc:
                    raise ValueError("PE 导入 DLL 名称不是 ASCII") from exc
                if not decoded or any(ord(c) < 32 for c in decoded) or any(c in decoded for c in "\\/:"):
                    raise ValueError("PE 导入 DLL 名称无效")
                if decoded.casefold() not in seen_imports:
                    imports.append(decoded)
                    seen_imports.add(decoded.casefold())
            if not terminated:
                raise ValueError("PE 导入描述符缺少终止项")
    return {"machine": f"0x{machine:04x}", "architecture": arch,
            "format": "PE32" if magic == 0x10B else "PE32+", "imports": imports,
            "delay_imports_present": delay_imports,
            "managed_header_present": managed,
            "coverage": "普通静态导入；未解析延迟导入、动态加载、转发或 CLR/AnyCPU 实际运行架构"}


def inspect_pe_file(path: str | Path) -> dict:
    """只读映射，避免把大型游戏 EXE 整个复制到内存。"""
    with Path(path).open("rb") as stream:
        if os.fstat(stream.fileno()).st_size == 0:
            raise ValueError("文件为空")
        with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
            return parse_pe(data)


def runtime_hints(imports: list[str]) -> list[str]:
    """从声明导入给需求线索，不能据此推断运行库已安装或缺失。"""
    names = [name.casefold() for name in imports]
    hints = []
    if any(re.fullmatch(r"(?:vcruntime140\w*|msvcp140\w*|concrt140)\.dll", name) for name in names):
        hints.append("VC++ v14：使用游戏自带安装器或官方 vcredist，并核对 EXE 架构")
    if any(re.fullmatch(r"(?:msvc[pr]|mfc)(?:80|90|100|110|120)\w*\.dll", name) for name in names):
        hints.append("历史 VC++：按 DLL 版本和 EXE 架构核对，v14 不能替代全部旧版本")
    if any(re.fullmatch(r"(?:d3dx9_\d+|d3dx10_\d+|d3dx11_\d+|d3dcompiler_43|xinput1_3|xaudio2_7)\.dll", name) for name in names):
        hints.append("旧版 DirectX：按游戏要求核对 Jun2010 可覆盖组件")
    if "mscoree.dll" in names:
        hints.append(".NET Framework 激活入口：需进一步检查 CLR 元数据，不能据此判断 Desktop Runtime 版本")
    if "openal32.dll" in names:
        hints.append("OpenAL：优先核对游戏自带的官方运行环境安装器")
    return hints


def inspect_game(path: str | Path, *, store: str = "", name: str = "") -> dict:
    """检查显式目录内的 EXE（最多 3 层/4096 条目/64 EXE），不跨符号链接。"""
    root = Path(path)
    guidance = {
        "steam": "Steam 库中右键游戏 → 属性 → 已安装文件 → 验证游戏文件的完整性",
        "epic": "Epic 游戏库中游戏菜单 → 管理 → 验证",
    }.get(store.casefold(), "在所属游戏平台使用验证/修复游戏文件功能；优先查看游戏自带运行环境安装器")
    result = {"name": name or root.name, "store": store, "path": str(root),
              "exists": root.is_dir(), "status": "info", "executables": [],
              "guidance": guidance, "coverage": {"complete": True, "entries_examined": 0,
                                                   "local_dlls_examined": 0, "local_dll_limit_reached": False},
              "limitations": ["只读静态检查，不验证平台文件清单/哈希，不执行游戏、下载或替换 DLL",
                              "DLL 不在 EXE 同目录不代表缺失；Windows 搜索路径和动态加载结果未观察"]}
    if not result["exists"]:
        result.update(status="warn", detail="游戏目录不存在或不是目录；请在平台核对安装路径")
        return result
    errors = []
    local_dll_cache = {}
    pending = [(root, 0)]
    while pending:
        current, depth = pending.pop()
        batch = []
        try:
            with os.scandir(current) as entries:
                while result["coverage"]["entries_examined"] < 4096:
                    try:
                        entry = next(entries)
                    except StopIteration:
                        break
                    batch.append(entry)
                    result["coverage"]["entries_examined"] += 1
        except OSError as exc:
            errors.append(str(exc))
        children = []
        for entry in sorted(batch, key=lambda item: item.name.casefold()):
            candidate = Path(entry.path)
            try:
                if entry.is_symlink() or candidate.is_junction():
                    result["coverage"]["complete"] = False
                    continue
                if entry.is_dir(follow_symlinks=False):
                    if depth < 3:
                        children.append((candidate, depth + 1))
                    else:
                        result["coverage"]["complete"] = False
                    continue
                if candidate.suffix.casefold() != ".exe" or not entry.is_file(follow_symlinks=False):
                    continue
            except OSError as exc:
                errors.append(str(exc))
                continue
            item = {"path": str(candidate.relative_to(root))}
            try:
                item.update(inspect_pe_file(candidate))
                item["runtime_hints"] = runtime_hints(item["imports"])
                item["imports_in_exe_directory"] = []
                item["local_dll_checks"] = []
                for dll in item["imports"]:
                    local = candidate.parent / dll
                    check = {"name": dll}
                    if local.is_symlink() or local.is_junction():
                        check.update(status="skipped-link", detail="未跟随本地依赖的符号链接/目录联接")
                        result["coverage"]["complete"] = False
                    elif not local.is_file():
                        continue
                    else:
                        item["imports_in_exe_directory"].append(dll)
                        key = str(local.absolute()).casefold()
                        if key not in local_dll_cache:
                            if len(local_dll_cache) >= 64:
                                check.update(status="skipped-budget", detail="达到全游戏 64 个本地依赖 PE 检查限额")
                                result["coverage"].update(complete=False, local_dll_limit_reached=True)
                                item["local_dll_checks"].append(check)
                                continue
                            try:
                                metadata = inspect_pe_file(local)
                                local_dll_cache[key] = {field: metadata[field] for field in
                                                        ("architecture", "machine", "managed_header_present")}
                            except (OSError, ValueError) as exc:
                                local_dll_cache[key] = {"error": str(exc)}
                            result["coverage"]["local_dlls_examined"] = len(local_dll_cache)
                        check.update(local_dll_cache[key])
                        if "error" in check:
                            check["status"] = "unreadable-pe"
                        elif item["managed_header_present"] or check["managed_header_present"]:
                            check.update(status="uncertain", detail="存在 CLR 头，未解析 AnyCPU/混合模式的实际运行架构")
                        elif item["architecture"] not in {"x86", "x64"} or check["architecture"] not in {"x86", "x64"}:
                            check.update(status="uncertain", detail="未判断此机器类型的加载兼容性")
                        elif item["architecture"] != check["architecture"]:
                            check.update(status="potential-mismatch", detail="本地依赖与 EXE 机器类型不同：0xc000007b 排查线索；未观察实际加载")
                            item["status"] = result["status"] = "warn"
                        else:
                            check.update(status="same-machine", detail="机器类型相同，不代表完整性或加载验证通过")
                    item["local_dll_checks"].append(check)
            except (OSError, ValueError) as exc:
                item["error"] = str(exc)
            result["executables"].append(item)
            if len(result["executables"]) == 64:
                break
        pending.extend(reversed(children))
        if result["coverage"]["entries_examined"] >= 4096 or len(result["executables"]) >= 64:
            result["coverage"]["complete"] = False
            break
    if errors:
        result["coverage"]["complete"] = False
        result["coverage"]["errors"] = errors
    result["detail"] = f"检查 {len(result['executables'])} 个 EXE；静态依赖线索不代表完整性验证结果"
    if not result["executables"]:
        result["detail"] = "检查范围内未发现 EXE；可能通过子目录、UWP 或平台启动器启动，不能据此断言损坏"
    return result
