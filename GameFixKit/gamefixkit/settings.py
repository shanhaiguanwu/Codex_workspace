"""固定白名单的设置检查；偏好不是故障，不承诺提升 FPS。"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass
from pathlib import Path

from . import core


@dataclass(frozen=True)
class Setting:
    rule: str
    title: str
    path: str
    name: str
    value: int | bytes | str
    consequence: str = "可能需重新登录或手动重启资源管理器后生效"

    @property
    def reg_type(self) -> int:
        if isinstance(self.value, bytes):
            return core.winreg.REG_BINARY
        return core.winreg.REG_SZ if isinstance(self.value, str) else core.winreg.REG_DWORD


EXPLORER = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer"
CONTENT = r"HKCU\Software\Microsoft\Windows\CurrentVersion\ContentDeliveryManager"
HIGH_PERFORMANCE_GUID = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"
SETTINGS = [
    Setting("HideFileExt", "显示文件扩展名", EXPLORER + r"\Advanced", "HideFileExt", 0),
    Setting("showhidefolder", "显示隐藏文件", EXPLORER + r"\Advanced", "Hidden", 1, "显示隐藏文件；保持受保护系统文件隐藏"),
    Setting("explorerview", "启用文件预览处理程序", EXPLORER + r"\Advanced", "ShowPreviewHandlers", 1),
    Setting("wintrackapp", "关闭应用启动跟踪", EXPLORER + r"\Advanced", "Start_TrackProgs", 0, "可能影响开始菜单的常用应用推荐"),
    Setting("appadidperm", "关闭广告标识", r"HKCU\Software\Microsoft\Windows\CurrentVersion\AdvertisingInfo", "Enabled", 0),
    Setting("lsadpromo", "关闭锁屏推荐", CONTENT, "RotatingLockScreenOverlayEnabled", 0),
    Setting("smstartrec", "关闭开始菜单内容推荐", CONTENT, "SubscribedContent-338388Enabled", 0),
    Setting("upwelwinexp", "关闭 Windows 欢迎内容", CONTENT, "SubscribedContent-310093Enabled", 0),
    Setting("winrecon", "关闭 Windows 使用建议", CONTENT, "SubscribedContent-338389Enabled", 0),
    Setting("expadon", "关闭资源管理器提供商通知", EXPLORER + r"\Advanced", "ShowSyncProviderNotifications", 0, "不再显示同步提供商通知；不会禁用同步服务"),
    Setting("notifromapps", "关闭应用通知", r"HKCU\Software\Microsoft\Windows\CurrentVersion\PushNotifications", "ToastEnabled", 0, "会停止当前用户的应用通知，可能错过提醒"),
    Setting("odbkpalert", "关闭 OneDrive 桌面通知", r"HKCU\Software\Microsoft\Windows\CurrentVersion\Notifications\Settings\Microsoft.SkyDrive.Desktop", "Enabled", 0, "可能错过同步通知；不删除文件或停止同步"),
    Setting("gamemodoff", "关闭游戏模式（兼容性试验）", r"HKCU\Software\Microsoft\GameBar", "AutoGameModeEnabled", 0, "可能降低部分游戏性能；仅用于定位兼容性问题；与「游戏加速套餐（GameBoost）」的开启方向相反，二者只能选一个"),
    Setting("taskviewicon", "隐藏任务视图入口", EXPLORER + r"\Advanced", "ShowTaskViewButton", 0),
    Setting("startmenul", "任务栏左对齐", EXPLORER + r"\Advanced", "TaskbarAl", 0),
    Setting("notifareaicon", "显示通知区域图标", EXPLORER, "EnableAutoTray", 0),
    Setting("fixdskicnhide", "显示桌面图标", EXPLORER + r"\Advanced", "HideIcons", 0),
    Setting("mycomputer", "显示此电脑图标", EXPLORER + r"\HideDesktopIcons\NewStartPanel", "{20D04FE0-3AEA-1069-A2D8-08002B30309D}", 0),
    Setting("connectnet", "显示网络图标", EXPLORER + r"\HideDesktopIcons\NewStartPanel", "{F02C1A0D-BE21-4350-88B0-7367FC96EF3C}", 0),
    Setting("trashcanicon", "显示回收站图标", EXPLORER + r"\HideDesktopIcons\NewStartPanel", "{645FF040-5081-101B-9F08-00AA002F954E}", 0),
    Setting("TurnoffAllowbackgroundapps", "限制后台应用", r"HKCU\Software\Microsoft\Windows\CurrentVersion\BackgroundAccessApplications", "GlobalUserDisabled", 1, "可能影响后台消息；不同 Windows 版本支持不同"),
    Setting("Tunedoptimalperformance", "视觉效果选择性能优先", EXPLORER + r"\VisualEffects", "VisualFXSetting", 2, "仅改变效果方案偏好，部分效果可能需在系统性能选项中应用"),
    Setting("desktoplivepreview", "关闭桌面透视预览", EXPLORER + r"\Advanced", "DisablePreviewDesktop", 1),
    Setting("websitlrec", "禁止网站读取 Windows 语言列表", r"HKCU\Control Panel\International\User Profile", "HttpAcceptLanguageOptOut", 1, "网站将按浏览器语言选择内容；不修改系统区域或代码页"),
    Setting("taskbarweather", "隐藏 Windows 10 任务栏资讯", r"HKCU\Software\Microsoft\Windows\CurrentVersion\Feeds", "ShellFeedsTaskbarViewMode", 2, "仅修改已有资讯偏好；不停止服务或禁用计划任务，Windows 11 Widgets 不在此项范围"),
    Setting("edgebrowserresidentclose", "禁止 Edge 关闭后继续后台运行", r"HKLM\Software\Policies\Microsoft\Edge", "BackgroundModeEnabled", 0, "修改已有的本机 Edge 策略，影响所有用户；不终止浏览器，重新启动 Edge 后生效"),
    Setting("edge-startup", "关闭 Edge 启动增强", r"HKLM\Software\Policies\Microsoft\Edge", "StartupBoostEnabled", 0, "修改已有的本机 Edge 策略，可能减慢冷启动；不终止浏览器，重新启动 Edge 后生效"),
    Setting("taskbarweather-policy", "关闭 Windows 10 任务栏资讯策略", r"HKLM\Software\Policies\Microsoft\Windows\Windows Feeds", "EnableFeeds", 0, "仅修改已有的本机资讯策略，影响所有用户；不重启资源管理器，Windows 11 Widgets 不在此项范围"),
    Setting("fixicontxt", "不为新建快捷方式添加名称前缀", EXPLORER, "link", b"\x00\x00\x00\x00", "只修改已有的快捷方式命名偏好，不改现有文件名，不自动重启资源管理器；系统版本可能影响实际效果"),
    Setting("closenonedrivesync", "禁止 OneDrive 文件同步", r"HKLM\Software\Policies\Microsoft\Windows\OneDrive", "DisableFileSyncNGSC", 1, "影响所有用户，可能停止文件上传和同步；不删除文件，使用前确认文件已同步"),
    Setting("aedebugauto", "关闭自动启动事后调试器", r"HKLM\Software\Microsoft\Windows NT\CurrentVersion\AeDebug", "Auto", "0", "影响应用崩溃后的调试器启动；可能影响开发诊断，不修复崩溃原因"),
    Setting("doreport", "关闭旧版错误报告发送", r"HKLM\Software\Microsoft\PCHealth\ErrorReporting", "DoReport", 0, "旧版系统偏好，可能减少故障诊断数据；不承诺当前系统支持或性能收益"),
    Setting("doreport-ui", "隐藏旧版错误报告界面", r"HKLM\Software\Microsoft\PCHealth\ErrorReporting", "ShowUI", 0, "旧版系统偏好，可能隐藏故障提示；不关闭应用或服务"),
    Setting("disreport-legacy-policy", "关闭旧版错误报告策略", r"HKLM\Software\Policies\Microsoft\PCHealth\ErrorReporting", "DoReport", 0, "影响所有用户，可能减少故障诊断数据；旧版策略不保证在当前系统生效"),
    Setting("disreport", "关闭 Windows 错误报告策略", r"HKLM\Software\Policies\Microsoft\Windows\Windows Error Reporting", "Disabled", 1, "影响所有用户的 Windows 错误报告，可能减少故障诊断数据；不禁用服务或计划任务"),
    Setting("Cortana", "隐藏 Windows 10 Cortana 任务栏按钮", EXPLORER + r"\Advanced", "ShowCortanaButton", 0, "仅隐藏已有的任务栏按钮，不禁用助手或搜索；不自动重启资源管理器，当前系统可能不支持该旧偏好"),
    Setting("ConsentStore", "拒绝应用定位权限", r"HKLM\Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\location", "Value", "Deny", "影响所有用户，可能影响地图、定位和自动时区等功能；管理策略可能覆盖，不停止服务，不保证性能收益"),
]
REPAIR_SETTINGS = {"setting-" + s.rule.lower(): s for s in SETTINGS}

# 仅观察，不把旧系统参数或个人偏好当作性能故障。
OBSERVATIONS = [
    ("autorestartshell", "资源管理器自动恢复策略", r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon", "AutoRestartShell"),
    ("languagefix", "区域设置", r"HKCU\Control Panel\International", "LocaleName"),
    ("系统路径设置", "桌面目录", EXPLORER + r"\User Shell Folders", "Desktop"),
    ("Cortana-policy", "Cortana 策略（仅观察）", r"HKLM\Software\Policies\Microsoft\Windows\Windows Search", "AllowCortana"),
    ("startmenutype", "开始菜单布局", EXPLORER + r"\Advanced", "Start_Layout"),
    ("rkeymenu", "经典右键菜单设置", r"HKCU\Software\Classes\CLSID\{86ca1aa0-34aa-4e8b-a509-50c905bae2a2}\InprocServer32", ""),
    ("fixicon", "快捷方式箭头覆盖", r"HKLM\Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Icons", "29"),
    ("nolowdiskspacechecks", "低磁盘空间提醒策略", r"HKCU\Software\Microsoft\Windows\CurrentVersion\Policies\Explorer", "NoLowDiskSpaceChecks"),
    ("openBootOptimizeFunction", "旧版启动优化参数", r"HKLM\Software\Microsoft\Dfrg\BootOptimizeFunction", "Enable"),
    ("optimizationFileSystem", "文件系统旧参数", r"HKLM\SYSTEM\CurrentControlSet\Control\FileSystem", "ConfigFileAllocSize"),
    ("cpufenpeiziyuan", "处理器调度参数", r"HKLM\SYSTEM\CurrentControlSet\Control\PriorityControl", "Win32PrioritySeparation"),
    ("shutdownautoclose", "关机自动结束应用", r"HKCU\Control Panel\Desktop", "AutoEndTasks"),
    ("hungapptimeoutfun", "应用等待时间", r"HKCU\Control Panel\Desktop", "HungAppTimeout"),
    ("iopagelocklimit", "旧版内存参数", r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management", "IoPageLockLimit"),
    ("virtual-memory", "分页文件配置", r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management", "PagingFiles"),
    ("HighPerformancePowerSolutions", "当前电源方案", r"HKLM\SYSTEM\CurrentControlSet\Control\Power\User\PowerSchemes", "ActivePowerScheme"),
    ("disprocomass", "程序兼容性助手启动类型", r"HKLM\SYSTEM\CurrentControlSet\Services\PcaSvc", "Start"),
    ("dooptoff", "传递优化下载模式策略", r"HKLM\Software\Policies\Microsoft\Windows\DeliveryOptimization", "DODownloadMode"),
    ("iesafecheck", "旧版浏览器签名检查偏好", r"HKCU\Software\Microsoft\Internet Explorer\Download", "CheckExeSignatures"),
    ("remoteregaccess", "远程注册表服务启动类型", r"HKLM\SYSTEM\CurrentControlSet\Services\RemoteRegistry", "Start"),
    ("netfind", "网络发现发布服务启动类型", r"HKLM\SYSTEM\CurrentControlSet\Services\FDResPub", "Start"),
    ("gamebar-capture", "游戏录制偏好", r"HKCU\Software\Microsoft\Windows\CurrentVersion\GameDVR", "AppCaptureEnabled"),
    ("browser-gpu", "Edge 硬件加速策略", r"HKLM\Software\Policies\Microsoft\Edge", "HardwareAccelerationModeEnabled"),
]


def detect_settings():
    from .detect import Finding, STATUS_INFO

    findings = []
    for rid, setting in REPAIR_SETTINGS.items():
        raw = core.reg_read_raw(setting.path, setting.name)
        supported = raw is not None and raw[1] == setting.reg_type and (
            not isinstance(setting.value, bytes) or isinstance(raw[0], bytes) and len(raw[0]) == len(setting.value))
        current = raw[0] if raw else None
        change = supported and current != setting.value
        detail = (f"当前值={current!r}，可选值={setting.value!r}。" if supported else "未读到受支持类型的值；不自动创建或推断默认值。")
        findings.append(Finding("setting-" + setting.rule, "设置偏好", setting.title, STATUS_INFO,
                                detail + "这是偏好/兼容性选项，不是故障。" + setting.consequence,
                                repair_id=rid if change else None,
                                evidence={"rule": setting.rule, "path": setting.path, "name": setting.name,
                                          "current": core._jsonable(current), "desired": core._jsonable(setting.value),
                                          "type": setting.reg_type, "supported": supported}))
    for rule, title, path, name in OBSERVATIONS:
        raw = core.reg_read_raw(path, name)
        value = core._jsonable(raw[0]) if raw else None
        repair_id = None
        if rule == "HighPerformancePowerSolutions" and raw and raw[1] == core.winreg.REG_SZ:
            try:
                if str(uuid.UUID(raw[0])) != HIGH_PERFORMANCE_GUID:
                    repair_id = "power-high-performance"
            except (ValueError, AttributeError, TypeError):
                pass
        findings.append(Finding("setting-" + rule, "设置状态", title, STATUS_INFO,
                                "只读状态=" + json.dumps(value, ensure_ascii=False) + "；未配置/读取失败不表示故障，不自动调整。"
                                + ("可选切换高性能方案，可能增加耗电和发热，不保证性能收益。" if repair_id else ""),
                                repair_id=repair_id,
                                evidence={"rule": rule, "path": path, "name": name, "current": value}))
    # 浏览器 Local State 只是用户偏好，策略可能覆盖它。
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/Edge/User Data/Local State"
    try:
        state = json.loads(local.read_text(encoding="utf-8"))
        browser = state.get("browser", {})
        value = {k: browser[k] for k in ("background_mode_enabled", "enabled_labs_experiments") if k in browser}
        startup = state.get("startup_boost", {})
        findings.append(Finding("edge-local-state", "设置状态", "Edge 本地偏好", STATUS_INFO,
                                "仅观察，不承诺后台进程已停止", evidence={"browser": value, "startup_boost": startup}))
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return findings
