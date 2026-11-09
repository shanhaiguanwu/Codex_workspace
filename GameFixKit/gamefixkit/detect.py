"""只读检测：运行库、DirectX、.NET、核心服务、网络、游戏库、系统。

所有函数都**不写系统**（除 `detect(deep=True)` 里的只读命令）。
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import string
import struct
import winreg
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import catalog, core

STATUS_OK = "ok"
STATUS_WARN = "warn"
STATUS_ERROR = "error"
STATUS_INFO = "info"


@dataclass
class Finding:
    code: str
    category: str
    title: str
    status: str
    detail: str = ""
    repair_id: str | None = None
    evidence: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "code": self.code,
            "category": self.category,
            "title": self.title,
            "status": self.status,
            "detail": self.detail,
            "repair_id": self.repair_id,
            "evidence": self.evidence,
        }


@dataclass
class Game:
    name: str
    store: str
    path: str
    exists: bool

    def to_dict(self) -> dict:
        return {"name": self.name, "store": self.store, "path": self.path, "exists": self.exists}


# ------------------------------------------------------------------ 解析器（纯函数，便于测试）

_VDF_PATH_RE = re.compile(r'"path"\s+"([^"]+)"', re.I)
_ACF_NAME_RE = re.compile(r'"name"\s+"([^"]+)"', re.I)
_ACF_INSTALLDIR_RE = re.compile(r'"installdir"\s+"([^"]+)"', re.I)
_EPIC_NAME_KEYS = ("DisplayName", "AppName", "CatalogItemId")


def parse_steam_library_vdf(text: str) -> list[str]:
    """解析 libraryfolders.vdf 里的库路径（v1 与 v2 结构都兼容）。"""
    paths = [m.group(1).replace("\\\\", "\\") for m in _VDF_PATH_RE.finditer(text)]
    # 老版本 vdf 用数字键直接写路径： "1"  "D:\\SteamLibrary"
    for m in re.finditer(r'"\d+"\s+"([A-Za-z]:\\\\[^"]+)"', text):
        p = m.group(1).replace("\\\\", "\\")
        if p not in paths:
            paths.append(p)
    return paths


def parse_acf(text: str) -> dict:
    out: dict[str, str] = {}
    m = _ACF_NAME_RE.search(text)
    if m:
        out["name"] = m.group(1)
    m = _ACF_INSTALLDIR_RE.search(text)
    if m:
        out["installdir"] = m.group(1)
    return out


def classify_vc_entry(display_name: str) -> tuple[str | None, str | None]:
    """从卸载项名称判断 VC++ 年份与架构；判断不出返回 (None, None)。"""
    year = None
    for label, pat in catalog.VC_YEAR_PATTERNS:
        if pat.search(display_name):
            year = label
            break
    if year is None:
        return None, None
    arch = None
    # 先判 x64：名称里可能同时出现 "x86" 字样（例如 "x64 版" 的说明），x64 优先
    if catalog.VC_ARCH_PATTERNS["x64"].search(display_name):
        arch = "x64"
    elif catalog.VC_ARCH_PATTERNS["x86"].search(display_name):
        arch = "x86"
    return year, arch


def hosts_suspicious_lines(text: str) -> list[str]:
    """返回 hosts 中"非默认"的映射行（用于提示异常，不做自动删除）。

    默认行 = 任意 IP 只映射到 localhost（如 127.0.0.1 localhost / ::1 localhost）。
    其余映射都算"非默认"（可能是广告屏蔽，也可能是游戏域名被劫持）→ 只提示，修复前先备份。
    """
    suspicious: list[str] = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        targets = parts[1:]
        if all(t.lower() == "localhost" for t in targets):
            continue
        suspicious.append(raw.strip())
    return suspicious


# ------------------------------------------------------------------ 游戏库

def _first_existing(*paths: str) -> str | None:
    for p in paths:
        if p and Path(p).exists():
            return p
    return None


def find_steam_root() -> str | None:
    candidates = [
        core.reg_read(r"HKCU\Software\Valve\Steam", "SteamPath"),
        core.reg_read(r"HKLM\SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
        core.reg_read(r"HKLM\SOFTWARE\Valve\Steam", "InstallPath"),
    ]
    return _first_existing(*[str(c) for c in candidates if c])


def scan_steam() -> list[Game]:
    root = find_steam_root()
    if not root:
        return []
    root_path = Path(root)
    libs: list[Path] = [root_path]
    vdf = root_path / "steamapps" / "libraryfolders.vdf"
    if vdf.exists():
        try:
            libs.extend(Path(p) for p in parse_steam_library_vdf(vdf.read_text(encoding="utf-8", errors="replace")))
        except OSError:
            pass
    games: list[Game] = []
    seen: set[str] = set()
    for lib in libs:
        apps = lib / "steamapps"
        if not apps.is_dir():
            continue
        for acf in apps.glob("appmanifest_*.acf"):
            try:
                info = parse_acf(acf.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
            installdir = info.get("installdir")
            name = info.get("name") or (installdir or acf.stem)
            if not installdir:
                continue
            game_path = apps / "common" / installdir
            key = str(game_path).lower()
            if key in seen:
                continue
            seen.add(key)
            games.append(Game(name=name, store="Steam", path=str(game_path), exists=game_path.exists()))
    return games


def scan_epic() -> list[Game]:
    base = Path(catalog.EPIC_MANIFEST_DIR)
    if not base.is_dir():
        return []
    games: list[Game] = []
    for item in base.glob("*.item"):
        try:
            data = json.loads(item.read_text(encoding="utf-8", errors="replace"))
        except (OSError, json.JSONDecodeError):
            continue
        name = next((str(data[k]) for k in _EPIC_NAME_KEYS if data.get(k)), item.stem)
        loc = str(data.get("InstallLocation") or "")
        if loc:
            games.append(Game(name=name, store="Epic", path=loc, exists=Path(loc).exists()))
    return games


def _scan_install_registry(root_path: str, store: str, name_value: str = "DisplayName") -> list[Game]:
    games: list[Game] = []
    for sub in core.reg_enum_subkeys(root_path):
        full = f"{root_path}\\{sub}"
        loc = core.reg_read(full, "InstallDir") or core.reg_read(full, "InstallLocation")
        if not loc:
            continue
        name = core.reg_read(full, name_value) or Path(str(loc)).name
        games.append(Game(name=str(name), store=store, path=str(loc), exists=Path(str(loc)).exists()))
    return games


def scan_wegame() -> list[Game]:
    games: list[Game] = []
    for letter in string.ascii_uppercase:
        for rel in catalog.WEGAME_DIR_NAMES:
            base = Path(f"{letter}:\\") / rel
            if not base.is_dir():
                continue
            for child in base.iterdir():
                if child.is_dir():
                    games.append(Game(name=child.name, store="WeGame(目录启发)", path=str(child), exists=True))
    return games


def scan_games() -> list[Game]:
    from .game_discovery import scan_additional_games

    games: list[Game] = []
    for fn in (scan_steam, scan_epic,
               lambda: _scan_install_registry(catalog.UBISOFT_INSTALLS, "Ubisoft", "Name"),
               lambda: _scan_install_registry(catalog.EA_INSTALLS, "EA/Origin"),
               scan_wegame, lambda: [Game(**row) for row in scan_additional_games()]):
        try:
            games.extend(fn())
        except Exception:  # noqa: BLE001 - 单平台失败不影响其它平台
            continue
    dedup: dict[str, Game] = {}
    for g in games:
        dedup.setdefault(g.path.lower(), g)
    return sorted(dedup.values(), key=lambda g: (g.store, g.name.lower()))


# ------------------------------------------------------------------ 系统 / 各检测项

def system_summary() -> dict:
    free = total = 0
    try:
        usage = shutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
        free, total = usage.free, usage.total
    except OSError:
        pass
    pending = any(
        core.reg_read_raw(path, None) is not None
        for path in (
            r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending",
            r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired",
        )
    )
    return {
        "os": platform.platform(),
        "os_release": platform.release(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "admin": core.is_admin(),
        "system_drive": os.environ.get("SystemDrive", "C:"),
        "disk_free": free,
        "disk_total": total,
        "pending_reboot": pending,
        "app_version": catalog.APP_VERSION,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }


def detect_vcredist() -> list[Finding]:
    findings: list[Finding] = []
    present: dict[tuple[str, str], int] = {}
    for entry in core.enumerate_uninstall_entries():
        year, arch = classify_vc_entry(entry["display_name"])
        if year is None:
            continue
        key = (year, arch or "any")
        present[key] = present.get(key, 0) + 1
    # 2015-2022（v14）是官方还能直接下载的版本；其余历史版本只提示、不自动安装
    for arch in _system_dll_dirs():
        if arch not in ("x64", "x86"):
            continue
        if (("2015-2022", arch)) in present:
            findings.append(Finding("vcredist-2015-2022-" + arch, "运行库", f"VC++ 2015-2022 ({arch})", STATUS_OK,
                                    f"已安装（匹配 {present[('2015-2022', arch)]} 条卸载项）"))
        else:
            findings.append(Finding("vcredist-2015-2022-" + arch, "运行库", f"VC++ 2015-2022 ({arch})", STATUS_WARN,
                                    "未检测到官方 v14 运行库；可从官方安装包补齐（修复项 vcredist）",
                                    repair_id="vcredist", evidence={"arch": arch}))
    legacy = sorted({y for (y, _a) in present if y != "2015-2022"})
    findings.append(Finding(
        "vcredist-legacy", "运行库", "VC++ 2005-2013 历史版本",
        STATUS_INFO,
        ("已安装年份: " + ", ".join(legacy)) if legacy else "未识别历史版本；仅在游戏明确需要时安装游戏或微软官方提供的运行库",
        repair_id=None, evidence={"years": legacy},
    ))
    for year in ("2005", "2008", "2010", "2012", "2013"):
        for arch in _system_dll_dirs():
            if arch not in ("x64", "x86"):
                continue
            installed = (year, arch) in present
            findings.append(Finding(
                f"vcredist-{year}-{arch}", "运行库", f"VC++ {year} ({arch})", STATUS_INFO,
                "卸载项中已识别" if installed else "卸载项中未识别；不等于故障，需以游戏依赖为准（不自动安装）",
                evidence={"year": year, "arch": arch, "installed": installed, "matches": present.get((year, arch), 0)},
            ))
    return findings


def _system_dll_dirs() -> dict[str, Path]:
    """分开查询架构，32 位 Python 用 Sysnative 绕过 WOW64 重定向。"""
    win = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    machine = (os.environ.get("PROCESSOR_ARCHITEW6432") or
               os.environ.get("PROCESSOR_ARCHITECTURE") or platform.machine()).upper()
    if machine in ("AMD64", "X86_64", "ARM64", "AARCH64"):
        native = "arm64" if machine in ("ARM64", "AARCH64") else "x64"
        return {native: win / ("Sysnative" if struct.calcsize("P") == 4 else "System32"),
                "x86": win / "SysWOW64"}
    return {"x86": win / "System32"}


def _dll_present(name: str, arch: str | None = None) -> bool:
    directories = _system_dll_dirs()
    if arch is not None:
        return arch in directories and (directories[arch] / name).is_file()
    return all((directory / name).is_file() for directory in directories.values())


def detect_directx() -> list[Finding]:
    findings: list[Finding] = []
    for arch, directory in _system_dll_dirs().items():
        if arch not in ("x64", "x86"):
            findings.append(Finding("directx-" + arch, "DirectX", f"DirectX ({arch})", STATUS_INFO,
                                    "Jun2010 安装包不提供原生 ARM64 组件；本项不据此判定缺失或建议安装"))
            continue
        missing = [dll for dll in catalog.DIRECTX_ALL_DLLS if not _dll_present(dll, arch)]
        covered = [dll for dll in missing if dll not in catalog.DIRECTX_NOT_COVERED]
        uncovered = [dll for dll in missing if dll in catalog.DIRECTX_NOT_COVERED]
        critical = [dll for dll in catalog.DIRECTX_CRITICAL if dll in covered]
        evidence = {"arch": arch, "directory": str(directory)}
        if critical:
            findings.append(Finding(
                "directx-critical-" + arch, "DirectX", f"DirectX 关键旧组件缺失 ({arch})", STATUS_WARN,
                "缺失: " + ", ".join(critical) + "；仅在游戏依赖这些组件时需要补齐",
                repair_id="directx", evidence={**evidence, "missing": critical},
            ))
        findings.append(Finding(
            "directx-legacy-" + arch, "DirectX", f"DirectX 9/10/11 旧组件 ({arch})",
            STATUS_WARN if covered else STATUS_OK,
            (f"缺少 {len(covered)} 个 Jun2010 包覆盖的可选组件；是否需要取决于游戏" if covered else
             "目录中的旧组件文件齐全（仅存在性检查，不证明版本或可加载性）"),
            repair_id="directx" if covered else None, evidence={**evidence, "missing": covered},
        ))
        if uncovered:
            findings.append(Finding(
                "directx-uncovered-" + arch, "DirectX", f"DirectX 系统/SDK 组件未检出 ({arch})", STATUS_INFO,
                "未检出: " + ", ".join(uncovered) + "；Jun2010 包不覆盖，请按游戏要求核对 Windows/官方游戏运行库",
                evidence={**evidence, "missing": uncovered},
            ))
    return findings


def detect_dotnet() -> list[Finding]:
    runtimes: list[dict] = []
    for entry in core.enumerate_uninstall_entries():
        name = entry["display_name"]
        kind = next((label for label, pattern in zip(("desktop", "runtime", "aspnet"), catalog.DOTNET_PATTERNS)
                     if pattern.search(name)), None)
        if kind:
            match = re.search(r"\b(arm64|x64|x86)\b", name, re.I)
            version = re.search(r"\b\d+\.\d+(?:\.\d+)?", name)
            runtimes.append({"name": name, "kind": kind, "arch": match[1].lower() if match else "unknown",
                             "version": version[0] if version else entry.get("display_version", "")})
    desktop = [item for item in runtimes if item["kind"] == "desktop"]
    findings = [Finding("dotnet", ".NET", ".NET 桌面运行时", STATUS_OK if desktop else STATUS_INFO,
                        (f"已识别 {len(desktop)} 项桌面运行时；仍需匹配游戏要求的版本和架构" if desktop else
                         "未在卸载项中识别 Desktop Runtime；普通 .NET/ASP.NET Runtime 不能替代桌面运行时，按游戏要求安装"),
                        evidence={"items": [item["name"] for item in desktop], "runtimes": runtimes,
                                  "source": catalog.DOTNET_DOWNLOAD_PAGE})]
    for label, key, value_name in (
        ("3.5", r"HKLM\SOFTWARE\Microsoft\NET Framework Setup\NDP\v3.5", "Install"),
        ("4.x", r"HKLM\SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full", "Release"),
    ):
        value = core.reg_read(key, value_name)
        installed = (value == 1) if value_name == "Install" else isinstance(value, int) and value >= 378389
        findings.append(Finding("dotnet-framework-" + label, ".NET", ".NET Framework " + label, STATUS_INFO,
                                "注册表中已识别" if installed else "未识别；仅在游戏需要时启用/安装，不自动更改 Windows 功能",
                                evidence={"path": key, "value_name": value_name, "value": value, "installed": installed}))
    return findings


def detect_optional_runtimes() -> list[Finding]:
    """列出老游戏可选依赖；缺少卸载项不等于游戏无法运行。"""
    entries = core.enumerate_uninstall_entries()
    findings: list[Finding] = []
    for ident, (title, pattern) in catalog.OPTIONAL_RUNTIME_PATTERNS.items():
        matches = [{"name": entry["display_name"], "version": entry.get("display_version", ""),
                    "registry_view": entry.get("view", "unknown")}
                   for entry in entries if pattern.search(entry["display_name"])]
        findings.append(Finding(
            "runtime-" + ident, "可选运行环境", title, STATUS_INFO,
            (f"卸载项中识别 {len(matches)} 项；仍需按游戏版本要求核对" if matches else
             "卸载项中未识别；仅在游戏需要时使用游戏/厂商官方安装程序，不下载第三方 DLL"),
            evidence={"items": matches, "installed": bool(matches), "detection": "uninstall-metadata"},
        ))
    for arch, directory in _system_dll_dirs().items():
        missing = [dll for dll in catalog.OPTIONAL_SYSTEM_DLLS if not _dll_present(dll, arch)]
        findings.append(Finding(
            "runtime-system-dlls-" + arch, "可选运行环境", f"系统/图形/媒体运行库文件 ({arch})", STATUS_INFO,
            "只读文件清单；存在不证明版本正确，未检出不等于游戏依赖缺失（不自动复制系统 DLL）",
            evidence={"arch": arch, "directory": str(directory), "missing": missing,
                      "present": [dll for dll in catalog.OPTIONAL_SYSTEM_DLLS if dll not in missing]},
        ))
    return findings


def detect_services() -> list[Finding]:
    findings: list[Finding] = []
    for svc in catalog.CORE_SERVICES:
        info = core.service_info(svc["name"])
        if info is None:
            findings.append(Finding(f"svc-{svc['name']}", "系统服务", svc["display"], STATUS_WARN,
                                    "服务不存在（可能被第三方优化工具移除）"))
            continue
        if info["start_name"] == "disabled":
            findings.append(Finding(f"svc-{svc['name']}", "系统服务", svc["display"], STATUS_ERROR,
                                    f"启动类型=禁用（{svc['why']}）",
                                    repair_id="services", evidence={"name": svc["name"]}))
        elif info["state"] == "STOPPED" and info["start_name"] == "auto":
            findings.append(Finding(f"svc-{svc['name']}", "系统服务", svc["display"], STATUS_WARN,
                                    f"当前未运行（{svc['why']}；启动类型={info['start_name']}）",
                                    repair_id="services", evidence={"name": svc["name"]}))
        elif info["state"] == "RUNNING":
            findings.append(Finding(f"svc-{svc['name']}", "系统服务", svc["display"], STATUS_OK,
                                    f"运行中（启动类型={info['start_name']}）"))
        else:
            findings.append(Finding(f"svc-{svc['name']}", "系统服务", svc["display"], STATUS_INFO,
                                    f"当前 {info['state']}（启动类型={info['start_name']}）；按需/触发启动服务停止不等于故障"))
    return findings


def _hosts_path() -> Path:
    return Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "drivers" / "etc" / "hosts"


def detect_network(deep: bool = False) -> list[Finding]:
    findings: list[Finding] = []
    proxy = core.get_system_proxy()
    connections = proxy.get("connections", {})
    unknown_connections = [name for name, item in connections.items() if item["status"] == "unknown"]
    connection_proxy = any(item.get("flags", 0) & 0x0E for item in connections.values())
    if unknown_connections:
        findings.append(Finding("net-proxy", "网络", "当前用户连接代理状态未知", STATUS_WARN,
                                "连接设置格式不受支持或损坏: " + ", ".join(unknown_connections)
                                + "；自动代理重置已禁用，避免破坏连接数据",
                                evidence={"connections": connections}))
    elif proxy["enabled"] or proxy["auto_config"] or connection_proxy:
        findings.append(Finding("net-proxy", "网络", "当前用户代理/PAC 已配置", STATUS_WARN,
                                f"手动代理={'启用' if proxy['enabled'] else '停用'}；"
                                f"PAC={'已配置' if proxy['auto_config'] else '未配置'}；配置本身不代表故障，"
                                "默认/旧连接的代理/PAC/自动发现标志见证据；"
                                "确认它导致连接失败时可重置（影响企业网络/VPN，先备份可回滚）",
                                repair_id="proxy-reset", evidence={"connections": connections}))
    else:
        findings.append(Finding("net-proxy", "网络", "当前用户代理/PAC", STATUS_INFO,
                                "未发现已配置的手动代理/PAC 或已支持的连接自动发现标志；"
                                "未检查 WinHTTP、拨号连接和系统策略",
                                evidence={"connections": connections}))

    hosts = _hosts_path()
    try:
        text = hosts.read_text(encoding="utf-8", errors="replace")
        suspicious = hosts_suspicious_lines(text)
    except OSError as exc:
        findings.append(Finding("net-hosts", "网络", "hosts 文件", STATUS_WARN, f"读取失败: {exc}"))
    else:
        if suspicious:
            findings.append(Finding("net-hosts", "网络", "hosts 存在非默认映射", STATUS_WARN,
                                    f"{len(suspicious)} 行非默认映射（示例: {suspicious[0]}）；修复会先备份原文件",
                                    repair_id="hosts-restore", evidence={"lines": suspicious[:10]}))
        else:
            findings.append(Finding("net-hosts", "网络", "hosts 文件", STATUS_OK, "无非默认映射"))

    # 注册表包含历史/未连接接口，不能据此推断当前网络连通性。
    dns_entries: list[str] = []
    interfaces: list[dict] = []
    for iface in core.reg_enum_subkeys(r"HKLM\SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces"):
        full = rf"HKLM\SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces\{iface}"
        ns = core.reg_read(full, "NameServer")
        if ns:
            dns_entries.append(str(ns))
        dhcp = core.reg_read(full, "EnableDHCP")
        interfaces.append({"id": iface, "dhcp_enabled": bool(dhcp) if dhcp in (0, 1) else None,
                           "static_dns": str(ns or ""),
                           "dhcp_dns": str(core.reg_read(full, "DhcpNameServer") or "")})
    static_count = sum(item["dhcp_enabled"] is False for item in interfaces)
    unknown_count = sum(item["dhcp_enabled"] is None for item in interfaces)
    findings.append(Finding("net-dns", "网络", "IPv4 接口 DHCP/DNS 配置", STATUS_INFO,
                            f"读取到 {len(interfaces)} 个注册表接口（含历史/未连接接口）："
                            f"静态 IP 配置 {static_count} 个，DHCP 状态未知 {unknown_count} 个；"
                            + (("静态 DNS: " + "；".join(dns_entries[:4])) if dns_entries else
                               "未发现静态 DNS 值；不能据此断言 DHCP 已启用或 DNS 正常"),
                            evidence={"nameservers": dns_entries[:8], "interfaces": interfaces}))

    findings.append(Finding("net-flush", "网络", "DNS 缓存刷新", STATUS_INFO,
                            "可执行 ipconfig /flushdns（安全、可重复执行）", repair_id="net-flush"))
    findings.append(Finding("net-reset", "网络", "网络栈重置（高危）", STATUS_INFO,
                            "仅当网络异常且常规修复无效时使用：netsh winsock reset + netsh int ip reset（需重启）",
                            repair_id="net-reset"))
    if deep:
        res = core.run(["netsh.exe", "winsock", "show", "catalog"], timeout=30)
        count = res.stdout.count("Winsock Catalog Provider Entry")
        findings.append(Finding("net-winsock", "网络", "Winsock 目录", STATUS_OK if res.ok else STATUS_WARN,
                                f"提供者条目约 {count} 条" if res.ok else "读取失败（可用网络栈重置修复）",
                                evidence={"returncode": res.returncode}))
    return findings


def detect_system(findings_admin: bool = True) -> list[Finding]:
    sysinfo = system_summary()
    findings = [
        Finding("sys-os", "系统", "操作系统", STATUS_INFO,
                f"{sysinfo['os']}（{sysinfo['machine']}）"),
        Finding("sys-admin", "系统", "管理员权限", STATUS_INFO if sysinfo["admin"] else STATUS_WARN,
                "当前以管理员运行" if sysinfo["admin"] else "当前非管理员；修复系统项时会自动请求提权"),
        Finding("sys-disk", "系统", "系统盘空间", STATUS_OK if sysinfo["disk_free"] > 5 * 1024**3 else STATUS_WARN,
                f"剩余 {core.format_bytes(sysinfo['disk_free'])} / {core.format_bytes(sysinfo['disk_total'])}"),
        Finding("sys-reboot", "系统", "待重启标志", STATUS_WARN if sysinfo["pending_reboot"] else STATUS_OK,
                "存在待重启的更新/安装（建议先重启再做修复）" if sysinfo["pending_reboot"] else "无待重启标志"),
    ]
    return findings


# ------------------------------------------------------------------ 汇总

def detect(deep: bool = False) -> dict:
    from .boost import detect_boost
    from .settings import detect_settings

    findings: list[Finding] = []
    for fn in (detect_system, detect_vcredist, detect_directx, detect_dotnet, detect_optional_runtimes, detect_services,
               detect_settings, detect_boost,
               lambda: detect_network(deep=deep)):
        try:
            findings.extend(fn())
        except Exception as exc:  # noqa: BLE001 - 单项失败不应让体检中断
            findings.append(Finding("detect-error", "系统", f"检测项失败: {getattr(fn, '__name__', '?')}",
                                    STATUS_ERROR, str(exc)))
    return {
        "app": {"name": catalog.APP_NAME, "version": catalog.APP_VERSION},
        "system": system_summary(),
        "findings": [f.to_dict() for f in findings],
        "games": [g.to_dict() for g in scan_games()],
    }
