"""静态目录：官方下载源、DLL 清单、服务白名单、游戏平台。

所有 URL 都来自厂商官方固定入口；执行前仍会显示 SHA-256 与 Authenticode 状态。
本文件不含任何逆向分析所得到的目标软件脚本/密钥/私有接口。
"""

from __future__ import annotations

import re

APP_NAME = "GameFixKit"
APP_VERSION = "0.1.0"

# 商品图片仅在用户确认后从这些阿里 CDN 入口读取，内存预览，不用于执行。
GOOFISH_IMAGE_BASE_URLS = ("https://img.alicdn.com/", "https://gw.alicdn.com/")

# ---------------------------------------------------------------- VC++ 运行库
# 官方固定入口（微软 aka.ms 跳转到当前最新 v14 安装包）
VC_REDIST_URLS: dict[str, str] = {
    "x64": "https://aka.ms/vs/17/release/vc_redist.x64.exe",
    "x86": "https://aka.ms/vs/17/release/vc_redist.x86.exe",
}
VC_REDIST_FILENAMES = {"x64": "vc_redist.x64.exe", "x86": "vc_redist.x86.exe"}
VC_REDIST_SILENT_ARGS = ["/install", "/quiet", "/norestart"]

# VC++ 历史版本靠卸载项名称识别（原分析工具也是这么做的，但这里只做"列出缺啥"，不做隐藏安装）
VC_YEAR_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("2005", re.compile(r"Visual C\+\+ 2005", re.I)),
    ("2008", re.compile(r"Visual C\+\+ 2008", re.I)),
    ("2010", re.compile(r"Visual C\+\+ 2010", re.I)),
    ("2012", re.compile(r"Visual C\+\+ 2012", re.I)),
    ("2013", re.compile(r"Visual C\+\+ 2013", re.I)),
    ("2015-2022", re.compile(r"Visual C\+\+ (?:201[579](?:-20(?:19|22))?|2022|v14)\b", re.I)),
]
VC_ARCH_PATTERNS = {
    "x64": re.compile(r"\(x64\)|\bx64\b|64-bit", re.I),
    "x86": re.compile(r"\(x86\)|\bx86\b|32-bit", re.I),
}

# ---------------------------------------------------------------- DirectX 旧组件
DIRECTX_REDIST_URL = (
    "https://download.microsoft.com/download/8/4/A/"
    "84A35BF1-DAFE-4AE8-82AF-AD2AE20B6B14/directx_Jun2010_redist.exe"
)
DIRECTX_REDIST_FILENAME = "directx_Jun2010_redist.exe"
DIRECTX_EXTRACT_ARGS = ["/c", "/t:{tmp}", "/q"]          # 官方文档化的自解压参数
DIRECTX_SETUP_ARGS = ["/silent"]                          # DXSETUP.exe /silent


def _dll_range(prefix: str, start: int, end: int) -> list[str]:
    return [f"{prefix}{i}.dll" for i in range(start, end + 1)]


# 旧版 DirectX 运行库（Jun2010 redist 覆盖）+ 游戏常依赖的 XInput/XAudio2
DIRECTX_DLL_SETS: dict[str, list[str]] = {
    "d3dx9": _dll_range("d3dx9_", 24, 43),
    "d3dx10": _dll_range("d3dx10_", 33, 43),
    "d3dx11": _dll_range("d3dx11_", 42, 43),
    "d3dcsx": _dll_range("d3dcsx_", 42, 43),
    "d3dcompiler": _dll_range("d3dcompiler_", 33, 47),
    "xinput": _dll_range("xinput1_", 1, 4),
    "xaudio2": _dll_range("xaudio2_", 0, 9),
    "xapofx": _dll_range("xapofx1_", 0, 5),
    "x3daudio": _dll_range("x3daudio1_", 0, 7),
    "xact": _dll_range("xactengine3_", 0, 7),
}
DIRECTX_EXTRA_DLLS = ["d3d9.dll", "d3d10.dll", "d3d10_1.dll", "d3d10core.dll", "d3d11.dll", "d3d12.dll", "dxgi.dll", "xinput9_1_0.dll"]
# Microsoft Learn: xinput-versions / xaudio2-versions；系统组件不能由 Jun2010 补齐。
DIRECTX_NOT_COVERED = {
    *(f"d3dcompiler_{i}.dll" for i in (44, 45, 46, 47)),
    "xinput1_4.dll", "xaudio2_8.dll", "xaudio2_9.dll", *DIRECTX_EXTRA_DLLS,
}
DIRECTX_ALL_DLLS: list[str] = [d for v in DIRECTX_DLL_SETS.values() for d in v] + DIRECTX_EXTRA_DLLS
# 核心缺失判定：这几个最常导致 0xc000007b / 启动失败
DIRECTX_CRITICAL = ["d3dx9_43.dll", "d3dcompiler_43.dll", "xinput1_3.dll", "xaudio2_7.dll"]

# ---------------------------------------------------------------- .NET 运行时
DOTNET_PATTERNS = [
    re.compile(r"Microsoft Windows Desktop Runtime", re.I),
    re.compile(r"Microsoft \.NET Runtime", re.I),
    re.compile(r"Microsoft ASP\.NET Core Shared Framework", re.I),
]
DOTNET_DOWNLOAD_PAGE = "https://dotnet.microsoft.com/download/dotnet"
# 只读识别；旧组件是否需要由游戏决定，不自动安装过时/已停用产品。
OPTIONAL_RUNTIME_PATTERNS = {
    "msxml": ("MSXML", re.compile(r"\bMSXML\b|Microsoft XML (?:Core Services|Parser)", re.I)),
    "xna31": ("XNA Framework 3.1", re.compile(r"XNA Framework.*\b3\.1\b", re.I)),
    "xna40": ("XNA Framework 4.0", re.compile(r"XNA Framework.*\b4\.0\b", re.I)),
    "openal": ("OpenAL", re.compile(r"\bOpenAL\b", re.I)),
    "physx": ("NVIDIA PhysX", re.compile(r"\bPhysX\b", re.I)),
    "java": ("Java Runtime", re.compile(r"\bJava(?:\(TM\))?\s+\d|\b(?:OpenJDK|JRE|JDK)\b", re.I)),
    "gfwl": ("Games for Windows LIVE", re.compile(r"Games for Windows.*(?:LIVE|Redistributable)", re.I)),
    "applocale": ("Microsoft AppLocale", re.compile(r"\bAppLocale\b", re.I)),
    "silverlight": ("Microsoft Silverlight", re.compile(r"\bSilverlight\b", re.I)),
}
OPTIONAL_SYSTEM_DLLS = ["ucrtbase.dll", "msxml3.dll", "msxml6.dll", "vulkan-1.dll", "wmvcore.dll", "OpenAL32.dll"]

# ---------------------------------------------------------------- 核心服务
# 只允许"启动/设为手动"，不新增/删除服务；修复前记录原 Start 值
CORE_SERVICES: list[dict[str, str]] = [
    {"name": "Audiosrv", "display": "Windows Audio", "why": "游戏音频"},
    {"name": "AudioEndpointBuilder", "display": "Windows 音频终结点构建器", "why": "音频设备枚举"},
    {"name": "DcomLaunch", "display": "DCOM Server Process Launcher", "why": "系统基础（停用会连锁异常）"},
    {"name": "RpcSs", "display": "Remote Procedure Call (RPC)", "why": "系统基础"},
    {"name": "PlugPlay", "display": "Plug and Play", "why": "手柄/外设识别"},
    {"name": "Schedule", "display": "Task Scheduler", "why": "部分游戏/反作弊依赖计划任务"},
    {"name": "EventSystem", "display": "COM+ Event System", "why": "部分安装器/启动器依赖"},
    {"name": "Netman", "display": "Network Connections", "why": "网络连接管理"},
    {"name": "iphlpsvc", "display": "IP Helper", "why": "IP 网络功能"},
    {"name": "RasMan", "display": "Remote Access Connection Manager", "why": "VPN/拨号连接"},
    {"name": "netprofm", "display": "Network List Service", "why": "网络配置文件识别"},
]
REPAIRABLE_SERVICE_START = {"auto": 2, "manual": 3, "disabled": 4}

# ---------------------------------------------------------------- 网络
HOSTS_DEFAULT = (
    "# GameFixKit: 空白/默认 hosts 模板\n"
    "127.0.0.1 localhost\n"
    "::1 localhost\n"
)
PROXY_VALUE_NAMES = ["ProxyEnable", "ProxyServer", "AutoConfigURL", "ProxyOverride"]
INTERNET_SETTINGS = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings"

# ---------------------------------------------------------------- 游戏平台
STEAM_LIBRARY_VDF = "steamapps\\libraryfolders.vdf"
EPIC_MANIFEST_DIR = r"C:\ProgramData\Epic\EpicGamesLauncher\Data\Manifests"
UBISOFT_INSTALLS = r"HKLM\SOFTWARE\WOW6432Node\Ubisoft\Launcher\Installs"
EA_INSTALLS = r"HKLM\SOFTWARE\WOW6432Node\Origin Games"
WEGAME_DIR_NAMES = ["WeGameApps", "WeGame\\apps"]

# ---------------------------------------------------------------- 其它
DOWNLOAD_TIMEOUT = 120
MAX_DOWNLOAD_BYTES = 500 * 1024 * 1024
LOG_KEEP_DAYS = 30
BACKUP_KEEP_DAYS = 180

# 已知官方安装包的 SHA-256（可选：首次下载后人工核对再填；为空时不阻断，只提示）
PINNED_SHA256: dict[str, str] = {}
