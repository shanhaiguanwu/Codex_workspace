"""补充游戏发现：只读取明确平台路径/注册项，不把普通应用当游戏。

Appx 的 windows.gameExplorer 声明已弃用；无显式游戏证据的现代包不猜测分类。
https://learn.microsoft.com/uwp/schemas/appxpackage/appxmanifestschema/element-gameexplorer
"""

from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path, PureWindowsPath

from . import core


def _game(name: str, store: str, location) -> dict | None:
    if not isinstance(location, str) or not location.strip():
        return None
    path = Path(os.path.expandvars(location.strip().strip('"')))
    if str(path).startswith(("\\\\", "//")):
        return None  # 自动发现不访问 UNC；避免隐式 SMB 连接，网络路径由用户显式选择。
    if not path.is_absolute() or len(path.parts) <= 1 or ".." in path.parts:
        return None
    return {"name": name or path.name, "store": store, "path": str(path), "exists": path.is_dir()}


def _platform_path(location: str) -> str | None:
    parts = [part.casefold() for part in PureWindowsPath(location).parts]
    for marker, store in (("rail_apps", "Rail"), ("wegameapps", "WeGame/TGP"),
                          ("origin games", "EA/Origin"), ("ea games", "EA/Origin"),
                          ("epic games", "Epic")):
        if marker in parts:
            index = parts.index(marker)
            if len(parts) > index + 1 and parts[index + 1] not in {"launcher", "epic games launcher", "installer"}:
                return store
    if any(parts[index:index + 2] == ["steamapps", "common"] and len(parts) > index + 2 for index in range(len(parts))):
        return "Steam"
    if any(parts[index:index + 2] == ["ubisoft game launcher", "games"] and len(parts) > index + 2 for index in range(len(parts))):
        return "Ubisoft"
    return None


def scan_registry_games() -> list[dict]:
    """Rail 专用注册项；Tencent 仅接受已知游戏目录或显式 GameName。"""
    games = []
    for hive in ("HKCU", "HKLM"):
        for vendor in ("Rail", "Tencent"):
            root = rf"{hive}\Software\{vendor}"
            for view in (core.VIEW_64, core.VIEW_32):
                for subkey in core.reg_enum_subkeys(root, view)[:4096]:
                    full = root + "\\" + subkey
                    location = core.reg_read(full, "InstallPath", view) or core.reg_read(full, "InstallDir", view)
                    if not isinstance(location, str):
                        continue
                    explicit_name = core.reg_read(full, "GameName", view)
                    if vendor == "Tencent" and not explicit_name and _platform_path(location) not in {"Rail", "WeGame/TGP"}:
                        continue
                    name = explicit_name or core.reg_read(full, "DisplayName", view) or ""
                    game = _game(str(name), "Rail" if vendor == "Rail" else "WeGame/TGP", location)
                    if game:
                        games.append(game)
    return games


def scan_uninstall_games() -> list[dict]:
    """只接受平台游戏专用卸载键或平台明确的游戏子目录，不猜测普通 MSI。"""
    games = []
    for entry in core.enumerate_uninstall_entries():
        location = entry.get("install_location", "")
        if not isinstance(location, str):
            continue
        key = str(entry.get("key", "")).rsplit("\\", 1)[-1]
        store = "Steam" if re.fullmatch(r"Steam App \d+", key, re.I) else _platform_path(location)
        if store:
            game = _game(str(entry.get("display_name", "")), store, location)
            if game:
                games.append(game)
    return games


def parse_game_manifest(data: bytes) -> str | None:
    """仅识别正式旧版 GameExplorer 扩展；无分类证据时返回 None。"""
    if len(data) > 2 * 1024 * 1024:
        return None
    declaration_bytes = data.replace(b"\0", b"").upper()
    if b"<!DOCTYPE" in declaration_bytes or b"<!ENTITY" in declaration_bytes:
        return None
    try:
        package = ET.fromstring(data)
    except ET.ParseError:
        return None
    namespace = "{http://schemas.microsoft.com/appx/2010/manifest}"
    if package.tag != namespace + "Package":
        return None
    extensions = package.find(namespace + "Extensions")
    if extensions is None:
        return None
    declared = any(extension.tag == namespace + "Extension"
                   and extension.get("Category") == "windows.gameExplorer"
                   and extension.find(namespace + "GameExplorer") is not None
                   for extension in extensions)
    if not declared:
        return None
    name = package.findtext(namespace + "Properties/" + namespace + "DisplayName")
    if name and not name.casefold().startswith("ms-resource:"):
        return name
    identity = package.find(namespace + "Identity")
    return identity.get("Name") if identity is not None else None


def scan_uwp_games() -> list[dict]:
    """读取当前用户/本机已登记的包根目录；拒绝提权或改 WindowsApps ACL。"""
    roots = (
        r"HKCU\Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages",
        r"HKLM\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages",
    )
    games = []
    seen = set()
    for root in roots:
        for view in (core.VIEW_64, core.VIEW_32):
            for subkey in core.reg_enum_subkeys(root, view)[:4096]:
                full = root + "\\" + subkey
                location = core.reg_read(full, "PackageRootFolder", view) or core.reg_read(full, "InstallLocation", view)
                candidate = _game(subkey, "UWP/GameExplorer", location)
                if not candidate or candidate["path"].casefold() in seen:
                    continue
                seen.add(candidate["path"].casefold())
                try:
                    with (Path(candidate["path"]) / "AppxManifest.xml").open("rb") as stream:
                        name = parse_game_manifest(stream.read(2 * 1024 * 1024 + 1))
                except OSError:
                    continue
                if name:
                    candidate["name"] = name
                    games.append(candidate)
    return games


def scan_additional_games() -> list[dict]:
    games = {}
    for scan in (scan_registry_games, scan_uninstall_games, scan_uwp_games):
        try:
            for game in scan():
                games.setdefault(game["path"].casefold(), game)
        except OSError:
            continue
    return sorted(games.values(), key=lambda game: (game["store"], game["name"].casefold()))
