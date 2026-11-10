"""修复计划与执行（全部先备份、可回滚；支持 dry-run / 离线安装包 / 显式确认）。

危险边界：
- 只调用**官方固定 URL** 的安装包（或用户提供的 --offline-dir 文件），执行前显示 SHA-256 + Authenticode；
- 不删除注册表键、不改 ACL、不禁用计划任务、不碰安全软件；
- 网络栈重置（netsh winsock reset / int ip reset）需要额外显式 flag，且提示需重启。
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import tempfile
import re
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from . import boost, catalog, core, detect, settings, pagefile, dns, desktop


class NeedElevation(RuntimeError):
    """当前不是管理员，且该修复需要管理员。"""


class RepairAborted(RuntimeError):
    """用户取消或前置校验失败。"""


@dataclass
class Plan:
    repair_id: str
    title: str
    requires_admin: bool
    requires_reboot: bool
    risk: str
    steps: list[str] = field(default_factory=list)
    offline_ok: bool = False
    extra_flag: str = ""


@dataclass
class RepairResult:
    repair_id: str
    executed: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    operation_ids: list[int] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.failed


PLANS: dict[str, Plan] = {
    "pagefile-auto": Plan("pagefile-auto", "页面文件改为系统自动管理（下次启动配置）", True, True,
        "高：配置可恢复，但不恢复运行态或物理文件；可能需手动重启，不自动重启",
        ["核对并备份管理模式、所有路径/容量及PagingFiles原值", "启用自动管理后回读复核；异常保留备份"],
        extra_flag="--i-understand-pagefile-change"),
    "dns-auto": Plan("dns-auto", "所选接口的IPv4 DNS恢复自动获取", True, False,
        "高：可能暂时无法解析域名；仅明确GUID接口，不改IP或IPv6，保留原来源和有序地址",
        ["用--interface指定GUID并核对接口身份、来源及原值", "备份后恢复自动DNS并复核，失败保留备份"],
        extra_flag="--i-understand-dns-change"),
    "desktop-migrate": Plan("desktop-migrate", "桌面复制到新目录（保留源文件）", False, False,
        "高：仅不存在的新目录，不覆盖；验证复制后改路径，需注销应用；回滚遇用户改动拒绝删除",
        ["用--destination指定新的本地目录，核对源和目标", "备份原路径和文件清单后复制校验，再改路径"],
        extra_flag="--i-understand-desktop-change"),
    "power-high-performance": Plan(
        "power-high-performance", "切换到高性能电源方案（可选偏好）", requires_admin=False,
        requires_reboot=False, risk="中：可能增加耗电、发热和风扇噪声；先备份原方案，可回滚；不保证 FPS 收益",
        steps=["读取并备份当前电源方案 GUID", "powercfg /setactive 8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c",
               "检查退出码并重新读取当前方案；不创建或导入不存在的方案"],
    ),
    "vcredist": Plan(
        "vcredist", "补齐 VC++ 2015-2022 (x64/x86) 官方运行库", requires_admin=True,
        requires_reboot=False, risk="低：官方微软安装包，静默安装；可在控制面板卸载",
        steps=["检测缺失的架构", "下载/使用官方 vc_redist 安装包", "校验 SHA-256 + Authenticode",
               "静默安装 /install /quiet /norestart"],
        offline_ok=True,
    ),
    "directx": Plan(
        "directx", "补齐 DirectX 9/10/11 旧组件（官方 Jun2010 redist）", requires_admin=True,
        requires_reboot=False, risk="低：官方微软安装包；只安装旧版 DirectX 运行库，不替换系统新组件",
        steps=["检测缺失的旧版 DLL", "下载/使用官方 directx_Jun2010_redist.exe", "自解压到临时目录",
               "运行 DXSETUP.exe /silent"],
        offline_ok=True,
    ),
    "services": Plan(
        "services", "启动被禁用/停止的核心系统服务", requires_admin=True,
        requires_reboot=False, risk="中：会修改服务启动类型（先备份原值，可回滚）",
        steps=["读取当前启动类型", "把 disabled 改为 manual", "sc start 启动服务", "记录备份"],
    ),
    "net-flush": Plan(
        "net-flush", "刷新 DNS 缓存", requires_admin=True,
        requires_reboot=False, risk="无：只清空 DNS 缓存",
        steps=["ipconfig /flushdns"],
    ),
    "net-reset": Plan(
        "net-reset", "重置网络栈（winsock + TCP/IP）", requires_admin=True,
        requires_reboot=True, risk="高：会重置 Winsock/TCP-IP 配置（可能影响 VPN/加速器/自定义网络设置），需重启",
        steps=["备份 netsh winsock show catalog 输出", "netsh winsock reset", "netsh int ip reset"],
        extra_flag="--i-understand-network-reset",
    ),
    "proxy-reset": Plan(
        "proxy-reset", "重置系统代理设置", requires_admin=False,
        requires_reboot=False, risk="中：关闭当前用户手动代理、PAC 和连接自动发现，可能影响企业网络/VPN；原值先备份，可回滚",
        steps=["备份 HKCU Internet Settings 代理相关值", "ProxyEnable=0，清空 AutoConfigURL（PAC）",
               "校验并备份 DefaultConnectionSettings/SavedLegacySettings，清除手动代理/PAC/自动发现标志并启用 DIRECT 直连",
               "不支持的连接数据会中止；重启使用代理的应用，不修改 WinHTTP/拨号连接/系统策略"],
    ),
    "hosts-restore": Plan(
        "hosts-restore", "修复 hosts 里的非默认映射", requires_admin=True,
        requires_reboot=False, risk="中：会改写 hosts（先备份原文件，可回滚）",
        steps=["备份 hosts 原文件", "注释掉非默认映射行", "写回 hosts"],
    ),
    "game-boost": Plan(
        "game-boost", "游戏加速套餐（游戏模式 / 关闭后台录制 / HAGS / 高性能电源）",
        requires_admin=True, requires_reboot=True,
        risk="中：修改 4 个用户/机器级注册表偏好并切换高性能电源；HAGS 需重启，旧驱动或虚拟化环境可能不支持；"
             "全部先备份、可逐条回滚；不创建缺失值或还原点，不保证 FPS 收益",
        steps=["读取并备份当前电源方案 GUID，切换到高性能并复核",
               "依次核对并备份 4 个 DWORD：AutoGameModeEnabled=1、GameDVR_Enabled=0、"
               "AppCaptureEnabled=0、HwSchMode=2",
               "写入后逐项复核；缺失或类型不符的目标跳过，不自动创建",
               "HAGS 需重启后生效；完整撤销需按 ID 倒序回滚本次全部记录"],
    ),
}

for _rid, _setting in settings.REPAIR_SETTINGS.items():
    PLANS[_rid] = Plan(
        _rid, _setting.title + "（可选偏好）", requires_admin=_setting.path.startswith("HKLM\\"), requires_reboot=False,
        risk="中：仅修改该项已有的注册表设置；" + _setting.consequence + "；原值备份，可回滚。不保证性能收益。",
        steps=[f"核对现有注册表类型 {_setting.reg_type}：{_setting.path}\\{_setting.name}",
               f"备份原值，然后设置为 {_setting.value!r}", "需要时由用户重新登录；不自动重启进程"],
    )

REPAIR_ALIASES = {
    "vc": "vcredist", "dx": "directx", "svc": "services", "flushdns": "net-flush",
    "network-reset": "net-reset", "proxy": "proxy-reset", "hosts": "hosts-restore",
    "boost": "game-boost", "gameboost": "game-boost",
}


def normalize_repair_id(repair_id: str) -> str:
    key = repair_id.strip().lower()
    key = REPAIR_ALIASES.get(key, key)
    if key not in PLANS:
        raise RepairAborted(f"未知修复项: {repair_id}（可用: {', '.join(sorted(PLANS))}）")
    return key


def _missing_vcredist_arches(report: dict) -> list[str]:
    arches: list[str] = []
    for f in report.get("findings", []):
        if f.get("repair_id") != "vcredist":
            continue
        title = f.get("title", "")
        if "x64" in title:
            arches.append("x64")
        if "x86" in title:
            arches.append("x86")
    return arches


def _directx_repairable_missing(report: dict) -> list[str]:
    """只保留 DirectX Jun2010 修复包真正覆盖、且当前缺失的 DLL。"""
    missing: list[str] = []
    for f in report.get("findings", []):
        if f.get("repair_id") != "directx":
            continue
        for d in f.get("evidence", {}).get("missing", []):
            if d not in missing and d not in catalog.DIRECTX_NOT_COVERED:
                missing.append(d)
    return missing


def concrete_steps(repair_id: str, report: dict | None = None) -> list[str]:
    """按当前体检结果给出这次实际会做什么。"""
    report = report or detect.detect()
    rid = normalize_repair_id(repair_id)
    plan = PLANS[rid]
    if rid == "vcredist":
        arches = _missing_vcredist_arches(report)
        head = [f"缺失架构: {', '.join(arches)}"] if arches else ["VC++ v14 已安装，无需修复"]
        return head + plan.steps
    if rid == "directx":
        missing = _directx_repairable_missing(report)
        head = [f"待补组件: {', '.join(missing[:5])}"] if missing else ["旧组件已齐全，无需修复"]
        return head + plan.steps
    if rid == "services":
        bad = [f["title"] for f in report.get("findings", [])
               if f.get("repair_id") == "services" and f.get("status") in ("warn", "error")]
        return [f"待处理服务: {', '.join(bad) if bad else '无'}"] + plan.steps
    if rid == "game-boost":
        finding = next((f for f in report.get("findings", []) if f.get("code") == "game-boost"), {})
        state = finding.get("evidence") or {}
        targets = state.get("targets", [])
        pending = [t["title"] for t in targets if t.get("pending")]
        unsupported = [t["title"] for t in targets if not t.get("supported")]
        head = []
        if pending:
            head.append(f"待调整: {', '.join(pending)}")
        if unsupported:
            head.append(f"将跳过（不创建）: {', '.join(unsupported)}")
        if not head:
            head.append("四项注册表偏好均已是目标值（不存在的值不会创建）")
        if state.get("power_pending"):
            head.append("电源方案: 切换到高性能")
        return head + plan.steps
    return list(plan.steps)


# ------------------------------------------------------------------ 执行

HIGH_PERFORMANCE_GUID = settings.HIGH_PERFORMANCE_GUID
CONFIGURATION_ACTIONS = {"pagefile-auto": pagefile, "dns-auto": dns, "desktop-migrate": desktop}


def _active_power_scheme() -> str:
    result = core.run(["powercfg", "/getactivescheme"])
    guids = re.findall(r"\b[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\b", result.stdout)
    if not result.ok or len(guids) != 1:
        raise RepairAborted("无法可靠读取当前电源方案；未继续操作")
    return str(uuid.UUID(guids[0]))


def _set_power_scheme(guid: str, *, dry_run: bool, logger=None) -> None:
    if not isinstance(guid, str):
        raise RepairAborted("电源方案备份缺少有效 GUID")
    guid = str(uuid.UUID(guid))
    result = core.run(["powercfg", "/setactive", guid], dry_run=dry_run, logger=logger)
    if not result.ok:
        raise RepairAborted(f"电源方案切换失败 rc={result.returncode}；可使用备份恢复原方案")
    if not dry_run and _active_power_scheme() != guid:
        raise RepairAborted("电源方案复核不一致；可使用备份恢复原方案")

class Executor:
    def __init__(self, *, dry_run: bool = False, assume_yes: bool = False, offline_dir: str | None = None,
                 allow_unpinned: bool = False, proxy: str | None = None,
                 network_reset_ok: bool = False, pagefile_ok: bool = False,
                 dns_ok: bool = False, desktop_ok: bool = False,
                 interface: str | None = None, destination: str | None = None, logger=None, store_timeout: float = 5):
        self.dry_run = dry_run
        self.assume_yes = assume_yes
        self.offline_dir = Path(offline_dir) if offline_dir else None
        self.allow_unpinned = allow_unpinned
        system_proxy = core.get_system_proxy()
        self.proxy = proxy or ((system_proxy.get("server") or None) if system_proxy.get("enabled") else None)
        self.network_reset_ok = network_reset_ok
        self.interface = interface
        self.destination = destination
        self.approved_flags = {"--i-understand-network-reset": network_reset_ok,
                               "--i-understand-pagefile-change": pagefile_ok,
                               "--i-understand-dns-change": dns_ok,
                               "--i-understand-desktop-change": desktop_ok}
        self.log = logger or core.get_logger(dry_run=dry_run)
        # dry-run 下不创建备份库，保证"干跑 = 零写盘"
        self.store = None if dry_run else core.BackupStore(timeout=store_timeout)
        self.result: RepairResult | None = None

    # ---------- 通用校验
    def _need_admin(self, plan: Plan) -> None:
        if plan.requires_admin and not core.is_admin() and not self.dry_run:
            raise NeedElevation(f"修复项「{plan.title}」需要管理员权限")

    def _confirm(self, plan: Plan) -> None:
        if self.dry_run:
            return
        if plan.extra_flag:
            if not self.approved_flags.get(plan.extra_flag, False):
                raise RepairAborted(f"高风险动作需要 {plan.extra_flag}")
            prompt = ("网络栈重置不可完全回滚，可能丢失 VPN/自定义配置且需要重启。再次确认执行？"
                      if plan.repair_id == "net-reset" else f"{plan.title}：{plan.risk}。核对以上快照后再次确认执行？")
            if not core.confirm(prompt):
                raise RepairAborted("未通过高风险动作二次确认")
        if self.assume_yes:
            return
        print(f"\n== {plan.title} ==")
        print(f"风险: {plan.risk}")
        if plan.requires_reboot:
            print("注意: 完成后需要重启")
        for s in plan.steps:
            print(f"  - {s}")
        if not core.confirm("确认执行？"):
            raise RepairAborted("用户取消")

    def _record(self, kind: str, target: str, before=None, after=None, note: str = "") -> int:
        if self.dry_run or self.store is None:
            self.log.info("[dry-run] 将记录备份: kind=%s target=%s", kind, target)
            return 0
        op_id = self.store.add(kind, target, before, after, note=note)
        self.log.info("备份已记录: op#%s kind=%s target=%s", op_id, kind, target)
        return op_id

    def _track(self, op_id: int) -> None:
        if self.result is not None and op_id:
            self.result.operation_ids.append(op_id)

    def _resolve_installer(self, url: str, filename: str) -> Path:
        """指定 offline-dir 时只使用该目录，否则使用缓存或官方下载。"""
        if self.offline_dir:
            local = self.offline_dir / filename
            if local.is_file():
                self.log.info("使用离线安装包: %s", local)
                if not self.dry_run:
                    self._check_installer(local)
                return local
            raise core.DownloadError(f"离线安装包不存在或不是文件: {local}（offline-dir 模式不联网、不使用缓存）")
        dest = core.app_paths(create=not self.dry_run).cache / filename
        if dest.exists():
            self.log.info("使用缓存安装包: %s", dest)
            if not self.dry_run:
                self._check_installer(dest)
            return dest
        if self.dry_run:
            self.log.info("[dry-run] 将下载 %s -> %s", url, dest)
            return dest
        expected = catalog.PINNED_SHA256.get(filename)
        core.download(url, dest, proxy=self.proxy, expected_sha256=expected, logger=self.log)
        self._check_installer(dest)
        return dest

    def _check_installer(self, path: Path) -> None:
        digest = core.sha256_file(path)
        sig = core.verify_authenticode(path)
        self.log.info("安装包: %s sha256=%s authenticity=%s", path.name, digest, sig)
        if self.dry_run:
            return
        if sig != "Valid" and not self.allow_unpinned:
            raise RepairAborted(
                f"{path.name} 的 Authenticode 状态为 {sig}，不是有效签名；如确认无误可加 --allow-unpinned"
            )

    # ---------- 各修复
    def repair(self, repair_id: str, report: dict | None = None) -> RepairResult:
        rid = normalize_repair_id(repair_id)
        plan = PLANS[rid]
        self._need_admin(plan)
        if rid in CONFIGURATION_ACTIONS:
            self.result = RepairResult(repair_id=rid)
            self._do_configuration(plan)
            return self.result
        self._confirm(plan)
        self.result = RepairResult(repair_id=rid)
        if rid in settings.REPAIR_SETTINGS:
            self._do_setting(settings.REPAIR_SETTINGS[rid])
        else:
            getattr(self, f"_do_{rid.replace('-', '_')}")(plan, report or detect.detect())
        return self.result

    def _do_configuration(self, plan: Plan) -> None:
        assert self.result
        if self.dry_run:
            self.result.executed.append("预览：" + "；".join(plan.steps) + "（未读取动态快照或执行命令）")
            return
        if not self.approved_flags.get(plan.extra_flag, False):
            raise RepairAborted(f"高风险动作需要 {plan.extra_flag}")
        module = CONFIGURATION_ACTIONS[plan.repair_id]
        try:
            if plan.repair_id == "dns-auto":
                if not self.interface:
                    raise ValueError("dns-auto必须指定--interface GUID")
                before = module.snapshot(interface=self.interface)
            elif plan.repair_id == "desktop-migrate":
                if not self.destination:
                    raise ValueError("desktop-migrate必须指定--destination新目录")
                before = module.snapshot(destination=self.destination)
            else:
                before = module.snapshot()
            print(before.get("summary", str(before)))
            if plan.repair_id == "pagefile-auto" and before.get("automatic") is True:
                self.result.skipped.append("页面文件已自动管理，未写入或记录变更")
                return
            if plan.repair_id == "dns-auto" and "nameserver" in before and (
                    before["nameserver"] is None or not before["nameserver"]["value"].strip()):
                self.result.skipped.append("该接口IPv4 DNS已自动获取，未写入或记录变更")
                return
            self._confirm(plan)
            op_id = self._record(plan.repair_id.split("-", 1)[0],
                                 self.interface or self.destination or "pagefile configuration",
                                 before=before, note=plan.title)
            self._track(op_id)
            module.apply(before, logger=self.log)
            self.result.executed.append(plan.title + "；配置已复核；备份可用于回滚")
        except RepairAborted:
            raise
        except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
            self.result.failed.append(f"{exc}；已记录操作: {self.result.operation_ids}，失败后请保留备份")

    def _do_setting(self, setting: settings.Setting) -> None:
        assert self.result
        raw = core.reg_read_raw(setting.path, setting.name)
        if raw is None or raw[1] != setting.reg_type or (
                isinstance(setting.value, bytes) and (not isinstance(raw[0], bytes) or len(raw[0]) != len(setting.value))):
            self.result.skipped.append("未读到受支持类型的值；不创建或覆盖未知设置")
            return
        if raw[0] == setting.value:
            self.result.skipped.append("当前已是所选值")
            return
        before = core.registry_snapshot(setting.path, [setting.name])
        if before.get("values", {}).get(setting.name) != {"value": core._jsonable(raw[0]), "type": raw[1]}:
            self.result.failed.append("读取备份时设置已变化或无法读取；未写入，请重新体检")
            return
        op_id = self._record("registry", setting.path, before=before,
                             after={setting.name: core._jsonable(setting.value)}, note=setting.title)
        self._track(op_id)
        try:
            core.reg_write(setting.path, setting.name, setting.value, setting.reg_type,
                           dry_run=self.dry_run, logger=self.log)
            if not self.dry_run and core.reg_read_raw(setting.path, setting.name) != (setting.value, setting.reg_type):
                self.result.failed.append(f"{setting.title}: 写入后复核失败；备份操作 #{op_id} 可用于恢复")
                return
        except OSError as exc:
            self.result.failed.append(f"{setting.title}: {exc}；备份操作 #{op_id} 可用于恢复")
            return
        self.result.executed.append(setting.title + "；" + setting.consequence)

    def _do_power_high_performance(self, plan: Plan, report: dict) -> None:
        assert self.result
        if self.dry_run:
            _set_power_scheme(HIGH_PERFORMANCE_GUID, dry_run=True, logger=self.log)
            self.result.executed.append("预览：实际执行时读取并持久备份原方案，再切换及复核；不创建缺失方案")
            return
        try:
            previous = _active_power_scheme()
            if previous == HIGH_PERFORMANCE_GUID:
                self.result.skipped.append("当前已是高性能电源方案")
                return
            op_id = self._record("power_scheme", "active", before={"guid": previous},
                                 after={"guid": HIGH_PERFORMANCE_GUID}, note=plan.title)
            self._track(op_id)
            _set_power_scheme(HIGH_PERFORMANCE_GUID, dry_run=self.dry_run, logger=self.log)
            self.result.executed.append("已切换高性能电源方案；可能增加耗电和发热，不保证性能收益")
        except (OSError, RepairAborted) as exc:
            self.result.failed.append(str(exc))

    def _apply_boost_target(self, target: boost.BoostTarget) -> None:
        """写入单个 GameBoost 目标：只改已有 DWORD，先备份、写后复核。"""
        assert self.result
        raw = core.reg_read_raw(target.path, target.name)
        if raw is None or raw[1] != core.winreg.REG_DWORD:
            self.result.skipped.append(f"{target.title}: 未读到受支持的 DWORD；不创建或推断默认值")
            return
        if raw[0] == target.value:
            self.result.skipped.append(f"{target.title}: 当前已是目标值")
            return
        before = core.registry_snapshot(target.path, [target.name])
        if before.get("values", {}).get(target.name) != {"value": core._jsonable(raw[0]), "type": raw[1]}:
            self.result.failed.append(f"{target.title}: 读取备份时值已变化或无法读取；未写入，请重新体检")
            return
        op_id = self._record("registry", target.path, before=before,
                             after={target.name: core._jsonable(target.value)}, note=target.title)
        self._track(op_id)
        try:
            core.reg_write(target.path, target.name, target.value, core.winreg.REG_DWORD,
                           dry_run=self.dry_run, logger=self.log)
            if not self.dry_run and core.reg_read_raw(target.path, target.name) != (
                    target.value, core.winreg.REG_DWORD):
                self.result.failed.append(f"{target.title}: 写入后复核失败；备份操作 #{op_id} 可用于恢复")
                return
        except OSError as exc:
            self.result.failed.append(f"{target.title}: {exc}；备份操作 #{op_id} 可用于恢复")
            return
        self.result.executed.append(target.title + "；" + target.consequence)

    def _do_game_boost(self, plan: Plan, report: dict) -> None:
        """GameBoost 组合：电源方案 + 四个注册表偏好；每项独立备份、独立失败。"""
        assert self.result
        if self.dry_run:
            _set_power_scheme(HIGH_PERFORMANCE_GUID, dry_run=True, logger=self.log)
            self.result.executed.append("预览：读取并备份当前电源方案，再切换到高性能并复核")
        else:
            op_id = 0
            try:
                previous = _active_power_scheme()
                if previous == HIGH_PERFORMANCE_GUID:
                    self.result.skipped.append("电源方案: 当前已是高性能")
                else:
                    op_id = self._record("power_scheme", "active", before={"guid": previous},
                                         after={"guid": HIGH_PERFORMANCE_GUID}, note=plan.title)
                    self._track(op_id)
                    _set_power_scheme(HIGH_PERFORMANCE_GUID, dry_run=False, logger=self.log)
                    self.result.executed.append("已切换高性能电源方案；可能增加耗电和发热，不保证性能收益")
            except (OSError, RepairAborted) as exc:
                suffix = f"；备份操作 #{op_id} 可用于恢复" if op_id else ""
                self.result.failed.append(f"电源方案: {exc}{suffix}")
        for target in boost.BOOST_TARGETS:
            try:
                self._apply_boost_target(target)
            except OSError as exc:
                self.result.failed.append(f"{target.title}: {exc}；未写入或已保留备份")

    def _do_vcredist(self, plan: Plan, report: dict) -> None:
        assert self.result
        arches = _missing_vcredist_arches(report)
        if not arches:
            self.result.skipped.append("VC++ 2015-2022 (x64/x86) 均已安装，无需修复")
            return
        for arch in arches:
            url = catalog.VC_REDIST_URLS[arch]
            try:
                path = self._resolve_installer(url, catalog.VC_REDIST_FILENAMES[arch])
            except core.DownloadError as exc:
                self.result.failed.append(f"{arch}: {exc}")
                continue
            op_id = self._record("installer", str(path),
                                 before=None, after={"url": url, "sha256": core.sha256_file(path) if path.exists() else "",
                                                     "arch": arch},
                                 note=f"VC++ 2015-2022 {arch} 安装")
            self._track(op_id)
            args = [str(path), *catalog.VC_REDIST_SILENT_ARGS]
            res = core.run(args, timeout=600, dry_run=self.dry_run, logger=self.log)
            if res.ok:
                self.result.executed.append(f"vc_redist {arch}")
            else:
                self.result.failed.append(f"vc_redist {arch}: rc={res.returncode} {res.stderr[-300:]}")

    def _do_directx(self, plan: Plan, report: dict) -> None:
        assert self.result
        missing = _directx_repairable_missing(report)
        if not missing:
            self.result.skipped.append("DirectX 旧组件（修复包覆盖部分）齐全，无需修复")
            return
        try:
            path = self._resolve_installer(catalog.DIRECTX_REDIST_URL, catalog.DIRECTX_REDIST_FILENAME)
        except core.DownloadError as exc:
            self.result.failed.append(f"directx: {exc}")
            return
        if self.dry_run:
            self.result.executed.append("[dry-run] 下载/解压/安装 DirectX Jun2010")
            return
        extract_dir = Path(tempfile.mkdtemp(prefix="gamefixkit_dx_"))
        op_id = self._record("installer", str(path),
                             before=None,
                             after={"url": catalog.DIRECTX_REDIST_URL, "sha256": core.sha256_file(path),
                                    "extract_dir": str(extract_dir)},
                             note="DirectX Jun2010 安装")
        self._track(op_id)
        try:
            # directx_Jun2010_redist.exe 支持 /c /t:<目录> /q 自解压
            res = core.run([str(path), "/c", f"/t:{extract_dir}", "/q"], timeout=300, logger=self.log)
            setup = extract_dir / "DXSETUP.exe"
            if res.ok and setup.exists():
                res2 = core.run([str(setup), "/silent"], timeout=600, logger=self.log)
                if res2.ok:
                    self.result.executed.append("DirectX Jun2010")
                else:
                    self.result.failed.append(f"DXSETUP rc={res2.returncode} {res2.stderr[-300:]}")
            else:
                self.result.failed.append(f"自解压失败 rc={res.returncode}（DXSETUP.exe 未找到）")
        finally:
            shutil.rmtree(extract_dir, ignore_errors=True)

    def _do_services(self, plan: Plan, report: dict) -> None:
        assert self.result
        changed = 0
        for svc in catalog.CORE_SERVICES:
            info = core.service_info(svc["name"])
            if info is None:
                self.result.skipped.append(f"{svc['name']}: 服务不存在")
                continue
            if info["start_name"] != "disabled" and not (
                    info["start_name"] == "auto" and info["state"] == "STOPPED"):
                continue
            changed += 1
            op_id = self._record("service", svc["name"],
                                 before={"start": info["start"], "state": info["state"]},
                                 after={"start": 3 if info["start_name"] == "disabled" else info["start"]},
                                 note=f"修复服务 {svc['name']}")
            self._track(op_id)
            if info["start_name"] == "disabled":
                res = core.set_service_start(svc["name"], 3, dry_run=self.dry_run, logger=self.log)
                if not res.ok:
                    self.result.failed.append(f"{svc['name']} 改启动类型失败 rc={res.returncode}")
                    continue
            res = core.start_service(svc["name"], dry_run=self.dry_run, logger=self.log)
            if res.ok:
                self.result.executed.append(f"service {svc['name']}")
            else:
                self.result.failed.append(f"{svc['name']} 启动失败 rc={res.returncode} {res.stderr[-200:]}")
        if changed == 0:
            self.result.skipped.append("所有核心服务均正常，无需修复")

    def _do_net_flush(self, plan: Plan, report: dict) -> None:
        assert self.result
        op_id = self._record("network", "ipconfig /flushdns", before=None, after={"cmd": "ipconfig /flushdns"})
        self._track(op_id)
        res = core.run(["ipconfig.exe", "/flushdns"], timeout=60, dry_run=self.dry_run, logger=self.log)
        (self.result.executed if res.ok else self.result.failed).append(
            "ipconfig /flushdns" if res.ok else f"flushdns rc={res.returncode}")

    def _do_net_reset(self, plan: Plan, report: dict) -> None:
        assert self.result
        if not self.dry_run and not self.network_reset_ok:
            self.result.skipped.append("net-reset: 需要 --i-understand-network-reset")
            self.result.failed.append("net-reset: 缺少 --i-understand-network-reset（高风险动作需显式确认）")
            return
        log_dir = core.app_paths(create=not self.dry_run).logs
        op_id = self._record("network", "netsh winsock reset + netsh int ip reset",
                             before={"catalog_snapshot": str(log_dir / "winsock-catalog-before.txt")},
                             after={"requires_reboot": True}, note="网络栈重置")
        self._track(op_id)
        if self.dry_run:
            self.result.executed.append("[dry-run] netsh winsock reset / int ip reset")
            return
        snapshot = core.run(["netsh.exe", "winsock", "show", "catalog"], timeout=60)
        if not snapshot.ok:
            self.result.failed.append("无法读取 Winsock 目录，未执行网络栈重置")
            return
        try:
            (log_dir / "winsock-catalog-before.txt").write_text(snapshot.stdout, encoding="utf-8", errors="replace")
        except OSError as exc:
            self.result.failed.append(f"无法保存 Winsock 目录，未执行网络栈重置: {exc}")
            return
        for cmd in (["netsh.exe", "winsock", "reset"], ["netsh.exe", "int", "ip", "reset"]):
            res = core.run(cmd, timeout=120, logger=self.log)
            (self.result.executed if res.ok else self.result.failed).append(
                " ".join(cmd) + ("" if res.ok else f" rc={res.returncode}"))
        self.log.info("网络栈已重置：需要重启后生效")

    def _do_proxy_reset(self, plan: Plan, report: dict) -> None:
        assert self.result
        snapshot = core.registry_snapshot(catalog.INTERNET_SETTINGS, catalog.PROXY_VALUE_NAMES)
        connections_path = catalog.INTERNET_SETTINGS + r"\Connections"
        connections = core.registry_snapshot(connections_path, ["DefaultConnectionSettings", "SavedLegacySettings"])
        updates = {}
        for name, entry in connections.get("values", {}).items():
            if entry is None:
                continue
            try:
                if entry["type"] != core.winreg.REG_BINARY:
                    raise ValueError("连接设置类型不是 REG_BINARY")
                value = core._unjsonable(entry["value"])
                flags = core.parse_connection_settings(value)["flags"]
            except (ValueError, TypeError) as exc:
                raise RepairAborted(f"{name}: {exc}；代理设置未修改") from exc
            new_value = value[:8] + ((flags & ~0x0E) | 1).to_bytes(4, "little") + value[12:]
            if new_value != value:
                updates[name] = new_value
        op_id = self._record("registry", catalog.INTERNET_SETTINGS, before=snapshot,
                             after={"ProxyEnable": 0, "AutoConfigURL": ""}, note="关闭当前用户手动代理并清空显式 PAC URL")
        self._track(op_id)
        if updates:
            op_id = self._record("registry", connections_path, before=connections,
                                 after={name: core._jsonable(value) for name, value in updates.items()},
                                 note="清除代理/PAC/自动发现并启用 DIRECT，保留其他标志和连接数据字节")
            self._track(op_id)
        core.reg_write(catalog.INTERNET_SETTINGS, "ProxyEnable", 0, core.winreg.REG_DWORD,
                       dry_run=self.dry_run, logger=self.log)
        core.reg_write(catalog.INTERNET_SETTINGS, "AutoConfigURL", "", core.winreg.REG_SZ,
                       dry_run=self.dry_run, logger=self.log)
        for name, value in updates.items():
            core.reg_write(connections_path, name, value, core.winreg.REG_BINARY,
                           dry_run=self.dry_run)
            self.log.info("%s%s: 连接代理标志 -> 0x%x", "[dry-run] " if self.dry_run else "",
                          name, int.from_bytes(value[8:12], "little"))
        self.result.executed.append("ProxyEnable=0；AutoConfigURL 已清空；已支持的默认/旧连接代理标志已清除（请重启使用代理的应用）")

    def _do_hosts_restore(self, plan: Plan, report: dict) -> None:
        assert self.result
        hosts = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "drivers" / "etc" / "hosts"
        if not hosts.exists():
            self.result.failed.append(f"hosts 不存在: {hosts}")
            return
        original_bytes = hosts.read_bytes()
        if original_bytes.startswith((b"\xff\xfe", b"\xfe\xff", b"\x00\x00\xfe\xff")):
            raise RepairAborted("hosts 为 UTF-16/UTF-32 编码，无法安全逐行注释；未修改，请先人工核对编码")
        original = original_bytes.decode("utf-8", errors="replace")
        suspicious = detect.hosts_suspicious_lines(original)
        if not suspicious:
            self.result.skipped.append("hosts 无需修复")
            return
        stamp = core.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        backup = core.app_paths(create=not self.dry_run).backups / f"hosts-{stamp}.bak"
        if not self.dry_run:
            with backup.open("xb") as stream:
                stream.write(original_bytes)
        suspicious_set = {s.strip() for s in suspicious}
        new_bytes = b"".join(
            (b"# [GameFixKit disabled] " if line.decode("utf-8", errors="replace").strip() in suspicious_set else b"") + line
            for line in original_bytes.splitlines(keepends=True)
        )
        op_id = self._record("file", str(hosts),
                             before={"backup": str(backup)}, after={"commented_lines": len(suspicious)},
                             note="hosts 修复")
        self._track(op_id)
        if not self.dry_run:
            hosts.write_bytes(new_bytes)
        self.result.executed.append(f"hosts: 注释 {len(suspicious)} 行")


# ------------------------------------------------------------------ 回滚

def rollback(*, op_id: int | None = None, last: bool = False, dry_run: bool = False,
             configuration_ok: bool = False, logger=None) -> int:
    """回滚一条操作；返回 0 成功。"""
    log = logger or core.get_logger(dry_run=dry_run)
    if dry_run and not core.backup_db_path(create=False).exists():
        print("没有可回滚的操作")
        return 1
    store = core.BackupStore(read_only=dry_run)
    try:
        if op_id is None:
            if not last:
                ops = store.list(limit=1)
                if not ops:
                    print("没有可回滚的操作")
                    return 1
                op_id = ops[0]["id"]
            else:
                op_id = store.last_applied_id()
                if op_id is None:
                    print("没有状态为 applied 的操作")
                    return 1
        op = store.get(int(op_id))
    finally:
        store.close()
    if not op:
        print(f"操作不存在: {op_id}")
        return 1
    if op["status"] != "applied":
        print(f"操作 #{op_id} 状态为 {op['status']}，无需回滚")
        return 1
    kind = op["kind"]
    before = op.get("before") or {}
    try:
        if kind in ("pagefile", "dns", "desktop"):
            if not dry_run:
                if not configuration_ok:
                    print("此配置回滚需CLI --i-understand-configuration-rollback 与二次确认")
                    return 1
                if not core.confirm(f"回滚操作 #{op_id} {kind}，可能中断解析、改变桌面或待启动配置；冲突会拒绝覆盖。再次确认？"):
                    return 1
            module = {"pagefile": pagefile, "dns": dns, "desktop": desktop}[kind]
            module.restore(before, dry_run=dry_run, logger=log)
            print(f"{'预览' if dry_run else '已复核'}配置回滚: {kind} #{op_id}")
        elif kind in ("market_preferences", "local_ai_settings"):
            target, label = {"market_preferences": ("results", "浏览记忆"),
                             "local_ai_settings": ("text_analysis", "本地模型配置")}[kind]
            if op["target"] != target:
                raise ValueError("未知的配置记忆目标")
            store = core.BackupStore(read_only=dry_run)
            try:
                if not dry_run:
                    store._conn.execute("BEGIN IMMEDIATE")
                latest = store.latest_applied(kind, op["target"])
                if latest is None or latest["id"] != int(op_id):
                    print(f"请按倒序回滚{label}；当前记录不是最新的有效记忆")
                    return 1
                if not dry_run:
                    store.set_status(int(op_id), "rolled_back")
            finally:
                store.close()
            print(f"{'[dry-run] 将回滚' if dry_run else '已回滚'}{label} #{op_id}；重开界面后生效")
            return 0
        elif kind == "power_scheme":
            _set_power_scheme(before["guid"], dry_run=dry_run, logger=log)
            print(f"回滚电源方案: {before['guid']}")
        elif kind == "registry":
            changed = core.registry_restore(before, dry_run=dry_run, logger=log)
            if not dry_run:
                for name, entry in (before.get("values") or {}).items():
                    if entry is not None and core.reg_read_raw(before["path"], name, int(before.get("view", core.VIEW_64))) != (
                            core._unjsonable(entry["value"]), int(entry["type"])):
                        print(f"回滚复核失败: {before['path']}\\{name}；保留备份状态，可重试")
                        return 1
            print(f"回滚注册表: 恢复 {changed} 个值 -> {before.get('path')}")
        elif kind == "service":
            name = op["target"]
            start = before.get("start")
            if start is None:
                print("缺少服务原启动类型，跳过")
                return 1
            res = core.set_service_start(name, int(start), dry_run=dry_run, logger=log)
            if not res.ok:
                print(f"恢复服务启动类型失败: {name} rc={res.returncode}")
                return 1
            print(f"回滚服务: {name} start={start}")
        elif kind == "file":
            src = Path(str(before.get("backup", "")))
            dst = Path(op["target"])
            if not src.exists():
                print(f"备份文件不存在: {src}")
                return 1
            if not dry_run:
                shutil.copy2(src, dst)
            print(f"回滚文件: {dst} <- {src}")
        else:
            print(f"操作类型 {kind} 不支持自动回滚（{op['target']}），请人工确认")
            return 1
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, RuntimeError) as exc:
        print(f"回滚失败: {exc}")
        return 1
    if not dry_run:
        store = core.BackupStore()
        try:
            store.set_status(int(op_id), "rolled_back")
        finally:
            store.close()
    print(f"已回滚操作 #{op_id}（{op['kind']}: {op['target']}）")
    return 0
