"""GameBoost 套餐：把桌面 GameBoost.bat 的偏好收敛为可备份、可回滚的白名单动作。

与 .bat 的差异（有意为之）：
- 不创建系统还原点、不生成 .reg/undo.bat、不执行任何脚本；
- 只修改「已存在且类型匹配」的 DWORD，不创建缺失值或推断默认值；
- 每一项写入前都记录到 backup.db，可逐条回滚；
- HAGS 属机器级显卡调度设置，需要管理员并重启后生效。

本模块只读检测；写操作由 repair.Executor 执行。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from . import core, settings

POWER_SCHEMES = r"HKLM\SYSTEM\CurrentControlSet\Control\Power\User\PowerSchemes"
POWER_VALUE = "ActivePowerScheme"


@dataclass(frozen=True)
class BoostTarget:
    """一个 GameBoost 注册表目标；value 固定为 DWORD。"""

    rule: str
    title: str
    path: str
    name: str
    value: int
    consequence: str
    machine: bool = False
    requires_reboot: bool = False


BOOST_TARGETS = (
    BoostTarget(
        "gamemodeon", "开启 Windows 游戏模式",
        r"HKCU\Software\Microsoft\GameBar", "AutoGameModeEnabled", 1,
        "可能改变后台资源调度；与「关闭游戏模式（兼容性试验）」方向相反，二者只能选一个",
    ),
    BoostTarget(
        "gamedvr", "关闭 Game DVR 后台录制",
        r"HKCU\System\GameConfigStore", "GameDVR_Enabled", 0,
        "只关闭后台录制偏好，不结束已运行的录制组件",
    ),
    BoostTarget(
        "appcapture", "关闭后台应用捕获",
        r"HKCU\Software\Microsoft\Windows\CurrentVersion\GameDVR", "AppCaptureEnabled", 0,
        "手动截图/录制入口可能仍在；不同游戏的覆盖层行为可能不同",
    ),
    BoostTarget(
        "hags", "开启硬件加速 GPU 计划（HAGS）",
        r"HKLM\SYSTEM\CurrentControlSet\Control\GraphicsDrivers", "HwSchMode", 2,
        "机器级显卡调度设置；需要管理员并重启后生效；旧驱动、虚拟机或远程会话可能不支持",
        machine=True, requires_reboot=True,
    ),
)


def _scheme_guid(value) -> str | None:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
        return None


def read_power_scheme() -> str | None:
    """读取当前电源方案 GUID；读不到或格式异常时返回 None（不猜）。"""
    raw = core.reg_read_raw(POWER_SCHEMES, POWER_VALUE)
    if raw is None or raw[1] != core.winreg.REG_SZ:
        return None
    return _scheme_guid(raw[0])


def read_state() -> dict:
    """只读快照：每个目标的当前值/是否受支持/是否待调整，以及电源方案。"""
    targets = []
    for target in BOOST_TARGETS:
        raw = core.reg_read_raw(target.path, target.name)
        supported = raw is not None and raw[1] == core.winreg.REG_DWORD
        current = raw[0] if supported else None
        targets.append({
            "rule": target.rule,
            "title": target.title,
            "path": target.path,
            "name": target.name,
            "current": core._jsonable(current),
            "desired": target.value,
            "supported": supported,
            "pending": supported and current != target.value,
            "machine": target.machine,
            "requires_reboot": target.requires_reboot,
        })
    scheme = read_power_scheme()
    return {
        "targets": targets,
        "power_scheme": scheme,
        "power_pending": bool(scheme and scheme != settings.HIGH_PERFORMANCE_GUID),
    }


def detect_boost():
    """返回一条只读 Finding；有任一待调整项时才提供 game-boost 修复入口。"""
    from .detect import STATUS_INFO, Finding

    state = read_state()
    targets = state["targets"]
    pending = [t for t in targets if t["pending"]]
    unsupported = [t for t in targets if not t["supported"]]
    parts = []
    if pending:
        parts.append("待调整: " + "；".join(f"{t['title']}={t['current']}→{t['desired']}" for t in pending))
    if unsupported:
        parts.append("未读到受支持的 DWORD、不会创建: " + "、".join(t["title"] for t in unsupported))
    if not pending and not unsupported:
        parts.append("四项注册表偏好均已是目标值")
    if state["power_pending"]:
        parts.append("电源方案: 切换到高性能")
    parts.append("这是可选加速偏好组合，不是故障；不保证 FPS 收益；HAGS 需管理员并重启后生效")
    return [Finding(
        "game-boost", "游戏加速", "游戏加速套餐（GameBoost）", STATUS_INFO, "；".join(parts) + "。",
        repair_id="game-boost" if pending or state["power_pending"] else None,
        evidence=state,
    )]
