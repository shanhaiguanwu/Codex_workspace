"""Page-file configuration snapshots; never manipulate physical page files or reboot."""

from __future__ import annotations

import json
import ntpath
import os
from pathlib import Path

from . import core


PATH = r"HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management"
_SUBKEY = PATH.split("\\", 1)[1]
_QUERY = r"""$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
$systems=@(Get-CimInstance -ClassName Win32_ComputerSystem)
if ($systems.Count -ne 1) { throw 'Expected one computer system' }
[ordered]@{
 computer=$systems[0].Name
 automatic=$systems[0].AutomaticManagedPagefile
 settings=@(Get-CimInstance -ClassName Win32_PageFileSetting | Select-Object Name,InitialSize,MaximumSize)
 usage=@(Get-CimInstance -ClassName Win32_PageFileUsage | Select-Object Name,AllocatedBaseSize,CurrentUsage,PeakUsage,TempPageFile)
} | ConvertTo-Json -Depth 5 -Compress
"""


def _run(script: str, logger=None) -> str:
    powershell = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = core.run([str(powershell), "-NoProfile", "-NonInteractive", "-Command", script], timeout=30, logger=logger)
    if not result.ok:
        raise RuntimeError(f"页面文件 CIM 请求失败 rc={result.returncode}；未证明配置成功")
    return result.stdout


def _name(value) -> str:
    if not isinstance(value, str) or len(value) > 260 or any(ord(ch) < 32 for ch in value):
        raise ValueError("未知页面文件路径")
    drive, tail = ntpath.splitdrive(value)
    if len(drive) != 2 or drive[1] != ":" or not drive[0].isascii() or not drive[0].isalpha() or not tail.startswith("\\"):
        raise ValueError("仅支持本地绝对页面文件路径")
    if any(ch in tail for ch in ':*?"<>|'):
        raise ValueError("页面文件路径含不支持的字符")
    if any(part in (".", "..") for part in tail.split("\\")):
        raise ValueError("页面文件路径包含相对段")
    return ntpath.normcase(ntpath.normpath(value))


def _size(value) -> int:
    if type(value) is not int or not 0 <= value <= 0xFFFFFFFF:
        raise ValueError("未知页面文件容量")
    return value


def _settings(rows) -> list[dict]:
    if not isinstance(rows, list) or len(rows) > 32:
        raise ValueError("页面文件配置集合无效")
    result = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or not {"Name", "InitialSize", "MaximumSize"} <= row.keys():
            raise ValueError("页面文件实例缺少配置字段")
        name = _name(row["Name"])
        initial, maximum = _size(row["InitialSize"]), _size(row["MaximumSize"])
        if name in seen or initial > maximum:
            raise ValueError("页面文件配置重复或容量冲突")
        seen.add(name)
        result.append({"Name": name, "InitialSize": initial, "MaximumSize": maximum})
    return sorted(result, key=lambda row: row["Name"])


def _query() -> dict:
    result = json.loads(_run(_QUERY).lstrip("\ufeff"))
    if not isinstance(result, dict) or type(result.get("automatic")) is not bool:
        raise ValueError("无法确定自动页面文件管理状态")
    if not isinstance(result.get("computer"), str) or not 1 <= len(result["computer"]) <= 255:
        raise ValueError("无法确定页面文件配置所属计算机")
    result["computer"] = result["computer"].casefold()
    result["settings"] = _settings(result.get("settings"))
    if not isinstance(result.get("usage"), list):
        raise ValueError("无法确定页面文件运行态")
    return result


def _paging_value():
    # Missing values are distinct from permission/read failures.
    with core.winreg.OpenKey(core.winreg.HKEY_LOCAL_MACHINE, _SUBKEY, 0,
                             core.winreg.KEY_QUERY_VALUE | core.VIEW_64) as key:
        try:
            value, typ = core.winreg.QueryValueEx(key, "PagingFiles")
        except FileNotFoundError:
            return None
    return {"value": core._jsonable(value), "type": typ}


def _configuration(state: dict) -> dict:
    return {"computer": state["computer"], "automatic": state["automatic"], "settings": state["settings"], "paging": state["paging"]}


def snapshot() -> dict:
    """Read configuration twice; usage is informational, never a restore target."""
    first = _query()
    first["paging"] = _paging_value()
    second = _query()
    second["paging"] = _paging_value()
    if _configuration(first) != _configuration(second):
        raise RuntimeError("页面文件配置在读取时变化；未创建可用快照")
    mode = "自动" if second["automatic"] else "手动"
    return {"version": 1, **second,
            "summary": f"页面文件当前{mode}管理，{len(second['settings'])}个配置；将启用系统自动管理。"
                       "完整保留原路径/容量/注册表原值供恢复，不改物理文件；配置可能需重启生效。"}


def _validate(before: dict) -> None:
    if not isinstance(before, dict) or before.get("version") != 1 or type(before.get("automatic")) is not bool:
        raise ValueError("页面文件备份版本或管理状态无效")
    if not isinstance(before.get("computer"), str) or not 1 <= len(before["computer"]) <= 255:
        raise ValueError("页面文件备份缺少计算机身份")
    if before.get("settings") != _settings(before.get("settings")):
        raise ValueError("页面文件备份实例集合不是规范形式")
    if "paging" not in before:
        raise ValueError("页面文件备份缺少原始注册表状态")
    entry = before["paging"]
    if entry is None:
        parsed = []
    else:
        if not isinstance(entry, dict) or entry.get("type") != core.winreg.REG_MULTI_SZ or not isinstance(entry.get("value"), list):
            raise ValueError("仅支持明确的 PagingFiles REG_MULTI_SZ 配置")
        parsed = []
        for item in entry["value"]:
            if not isinstance(item, str):
                raise ValueError("页面文件注册表条目无效")
            parts = item.rsplit(" ", 2)
            if len(parts) != 3 or not all(s.isascii() and s.isdecimal() for s in parts[1:]):
                raise ValueError("页面文件条目容量不明确")
            parsed.append({"Name": parts[0], "InitialSize": int(parts[1]), "MaximumSize": int(parts[2])})
        parsed = _settings(parsed)
    if not before["automatic"] and parsed != before["settings"]:
        raise ValueError("CIM 与 PagingFiles 配置不一致，拒绝修改")


def _managed_state(state: dict, before: dict) -> bool:
    if state["computer"] != before["computer"] or state["automatic"] is not True:
        return False
    if state["paging"] == before["paging"] and state["settings"] in ([], before["settings"]):
        return True
    entry = state["paging"]
    return state["settings"] == [] and (entry is None or (
        entry.get("type") == core.winreg.REG_MULTI_SZ and entry.get("value") in ([], [r"?:\pagefile.sys"])))


def _management(value: bool, logger=None) -> None:
    _run("$ErrorActionPreference='Stop'; Get-CimInstance -ClassName Win32_ComputerSystem | "
         "Set-CimInstance -Property @{AutomaticManagedPagefile=$" + ("true" if value else "false") + "}", logger)


def apply(before: dict, *, dry_run=False, logger=None) -> None:
    if dry_run:
        return
    _validate(before)
    if before["automatic"]:
        raise ValueError("当前已自动管理，无需修改")
    if _configuration(snapshot()) != _configuration(before):
        raise RuntimeError("页面文件快照已过期；未修改")
    _management(True, logger)
    if not _managed_state(snapshot(), before):
        raise RuntimeError("自动页面文件配置复核失败；保留备份，需恢复或人工核对")


def restore(before: dict, *, dry_run=False, logger=None) -> None:
    if dry_run:
        return
    _validate(before)
    current = snapshot()
    if _configuration(current) == _configuration(before):
        return
    # A retry can start after the mode was restored but before PagingFiles was restored.
    retry_state = {**current, "automatic": True}
    if before["automatic"] or not _managed_state(retry_state, before):
        raise RuntimeError("当前页面文件配置不属于本次允许的自动状态；拒绝覆盖外部修改")
    if current["automatic"]:
        _management(False, logger)
    with core.winreg.OpenKey(core.winreg.HKEY_LOCAL_MACHINE, _SUBKEY, 0,
                             core.winreg.KEY_SET_VALUE | core.VIEW_64) as key:
        if before["paging"] is None:
            try:
                core.winreg.DeleteValue(key, "PagingFiles")
            except FileNotFoundError:
                pass
        else:
            entry = before["paging"]
            core.winreg.SetValueEx(key, "PagingFiles", 0, entry["type"], entry["value"])
    if _configuration(snapshot()) != _configuration(before):
        raise RuntimeError("页面文件配置恢复复核失败；不应标记已回滚，可能需人工核对或重启")
