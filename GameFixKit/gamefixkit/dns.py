"""One explicitly selected DHCP interface: IPv4 DNS configuration and exact rollback."""

from __future__ import annotations

import ipaddress
import json
import os
import re
import uuid
from pathlib import Path

from . import core


_INTERFACES = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces"
_POLICY = r"SOFTWARE\Policies\Microsoft\Windows NT\DNSClient"


def _guid(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("必须指定接口 GUID")
    return str(uuid.UUID(value))


def _run(script: str, logger=None) -> str:
    exe = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = core.run([str(exe), "-NoProfile", "-NonInteractive", "-Command", script], timeout=45, logger=logger)
    if not result.ok:
        raise RuntimeError(f"DNS 系统请求失败 rc={result.returncode}；保留备份供恢复")
    return result.stdout


def _select(guid: str) -> str:
    # Only UUID-generated text enters PowerShell source; aliases are never executable input.
    guid = _guid(guid)
    return ("$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); "
            "$a=@(Get-NetAdapter -IncludeHidden | Where-Object { $_.InterfaceGuid -eq [guid]'" + guid + "' }); "
            "if($a.Count -ne 1){throw 'Interface not unique'}; $a=$a[0]; "
            "$d=@(Get-DnsClientServerAddress -InterfaceIndex $a.ifIndex -AddressFamily IPv4); "
            "if($d.Count -ne 1 -or $d[0].AddressFamily -ne 2){throw 'IPv4 DNS instance not unique'}; ")


def _value(subkey: str, name: str, *, missing_key=False):
    try:
        key = core.winreg.OpenKey(core.winreg.HKEY_LOCAL_MACHINE, subkey, 0,
                                  core.winreg.KEY_QUERY_VALUE | core.VIEW_64)
    except FileNotFoundError:
        if missing_key:
            return None
        raise
    with key:
        try:
            value, typ = core.winreg.QueryValueEx(key, name)
        except FileNotFoundError:
            return None
    return {"value": core._jsonable(value), "type": typ}


def _addresses(values) -> list[str]:
    if not isinstance(values, list) or len(values) > 32:
        raise ValueError("DNS 地址列表无效")
    result = []
    for value in values:
        if not isinstance(value, str):
            raise ValueError("DNS 地址类型无效")
        address = ipaddress.IPv4Address(value)
        if address.is_unspecified or address.is_multicast or str(address) != value:
            raise ValueError("不支持的 IPv4 DNS 地址")
        result.append(value)
    if len(set(result)) != len(result):
        raise ValueError("DNS 地址重复")
    return result


def _static(entry) -> list[str]:
    if entry is None:
        return []
    if entry.get("type") != core.winreg.REG_SZ or not isinstance(entry.get("value"), str):
        raise ValueError("NameServer 不是受支持的 REG_SZ")
    text = entry["value"]
    if len(text) > 2048:
        raise ValueError("NameServer 超出安全长度")
    return _addresses(re.split(r"[,\s]+", text.strip())) if text.strip() else []


def _query(guid: str) -> dict:
    script = _select(guid) + r"""
$ip=@(Get-NetIPInterface -InterfaceIndex $a.ifIndex -AddressFamily IPv4)
$c=@(Get-DnsClient -InterfaceIndex $a.ifIndex)
if($ip.Count -ne 1 -or $c.Count -ne 1){throw 'Interface state not unique'}
if($null -eq $c[0].RegisterThisConnectionsAddress -or $null -eq $c[0].UseSuffixWhenRegistering){throw 'DNS registration state unavailable'}
$v6=@(Get-DnsClientServerAddress -InterfaceIndex $a.ifIndex -AddressFamily IPv6)
if($v6.Count -gt 1){throw 'IPv6 DNS state not unique'}
[ordered]@{
 guid=$a.InterfaceGuid.ToString(); index=[int]$a.ifIndex; mac=[string]$a.MacAddress; alias=[string]$a.Name
 dhcp=($ip[0].Dhcp.ToString() -eq 'Enabled'); ipv4=@($d[0].ServerAddresses)
 ipv6=@($v6 | ForEach-Object {$_.ServerAddresses})
 registration=[ordered]@{register=[bool]$c[0].RegisterThisConnectionsAddress;
  suffixRegister=[bool]$c[0].UseSuffixWhenRegistering; suffix=[string]$c[0].ConnectionSpecificSuffix}
 ip=@(Get-NetIPAddress -InterfaceIndex $a.ifIndex -AddressFamily IPv4 | Sort-Object IPAddress |
  Select-Object IPAddress,PrefixLength,PrefixOrigin,SuffixOrigin)
 nrpt=@(Get-DnsClientNrptPolicy -Effective).Count
} | ConvertTo-Json -Depth 6 -Compress
"""
    state = json.loads(_run(script).lstrip("\ufeff"))
    state["guid"] = _guid(state["guid"])
    if state["guid"] != _guid(guid) or type(state.get("index")) is not int or state["index"] <= 0:
        raise ValueError("接口身份无效")
    if not state.get("mac") or state.get("dhcp") is not True or state.get("nrpt") != 0:
        raise ValueError("仅支持来源明确、无 NRPT 的 DHCP IPv4 接口")
    if not isinstance(state.get("ipv6"), list) or not isinstance(state.get("registration"), dict) or not isinstance(state.get("ip"), list):
        raise ValueError("无法确定接口的其余配置")
    _addresses(state["ipv4"])
    if _value(_POLICY, "NameServer", missing_key=True) is not None:
        raise ValueError("存在 DNS 管理策略，拒绝覆盖")
    state["nameserver"] = _value(_INTERFACES + "\\{" + state["guid"] + "}", "NameServer")
    state["dhcp_dns"] = _value(_INTERFACES + "\\{" + state["guid"] + "}", "DhcpNameServer")
    _static(state["nameserver"])
    _static(state["dhcp_dns"])
    _identity(state)
    return state


def _identity(state: dict):
    if type(state["index"]) is not int or not 1 <= state["index"] <= 0xFFFFFFFF or not isinstance(state["mac"], str) or not re.fullmatch(r"[0-9A-Fa-f]{2}(?:-[0-9A-Fa-f]{2}){5}", state["mac"]):
        raise ValueError("不支持或不可信的接口索引/MAC")
    return {key: state[key] for key in ("guid", "index", "mac", "ipv6", "registration", "ip", "dhcp", "nrpt")}


def snapshot(*, interface: str) -> dict:
    guid = _guid(interface)
    first, second = _query(guid), _query(guid)
    if first != second:
        raise RuntimeError("DNS 配置读取期间发生变化；请重新查看")
    if (_static(second["nameserver"]) or _static(second["dhcp_dns"])) != second["ipv4"]:
        raise ValueError("DNS 来源与系统地址列表不一致")
    return {"version": 1, **second, "summary": (
        f"{second['alias']} ({guid})：IPv4 DNS 来源="
        + ("静态 " + ", ".join(_static(second['nameserver'])) if _static(second['nameserver']) else "DHCP")
        + "；DHCP 当前提供=" + (", ".join(_static(second['dhcp_dns'])) or "无，可能无法解析域名")
        + "；将只恢复该接口的 IPv4 DNS 自动获取，不更改 IP 或 IPv6；DHCP 地址可随租约变化")}


def _validate(before: dict) -> None:
    if before.get("version") != 1 or _guid(before["guid"]) != before["guid"]:
        raise ValueError("DNS 备份身份无效")
    if before.get("dhcp") is not True or before.get("nrpt") != 0:
        raise ValueError("DNS 备份来源不受支持")
    _identity(before)
    static = _static(before["nameserver"])
    if static and static != _addresses(before["ipv4"]):
        raise ValueError("DNS 备份配置冲突")


def _set(before: dict, addresses: list[str], logger=None) -> None:
    _identity(before)
    _addresses(addresses)
    script = _select(before["guid"])
    script += ("if($a.ifIndex -ne " + str(before["index"]) +
               " -or $a.MacAddress -ne '" + before["mac"] + "'){throw 'Interface identity changed'}; ")
    script += "Set-DnsClientServerAddress -InputObject $d[0] "
    script += ("-ServerAddresses @(" + ",".join("'" + a + "'" for a in addresses) + ")") if addresses else "-ResetServerAddresses"
    _run(script + " -ErrorAction Stop", logger)


def apply(before: dict, *, dry_run=False, logger=None) -> None:
    if dry_run:
        return
    _validate(before)
    current = _query(before["guid"])
    if _identity(current) != _identity(before) or current["nameserver"] != before["nameserver"] or current["ipv4"] != before["ipv4"]:
        raise RuntimeError("DNS 快照过期或接口身份变化；未修改")
    if not _static(before["nameserver"]):
        return
    _set(before, [], logger)
    after = _query(before["guid"])
    if _identity(after) != _identity(before) or _static(after["nameserver"]) or after["ipv4"] != _static(after["dhcp_dns"]):
        raise RuntimeError("DNS 自动获取复核失败；保留备份供恢复")


def _restore_value(before: dict) -> None:
    with core.winreg.OpenKey(core.winreg.HKEY_LOCAL_MACHINE, _INTERFACES + "\\{" + before["guid"] + "}", 0,
                             core.winreg.KEY_SET_VALUE | core.VIEW_64) as key:
        entry = before["nameserver"]
        if entry is None:
            try:
                core.winreg.DeleteValue(key, "NameServer")
            except FileNotFoundError:
                pass
        else:
            core.winreg.SetValueEx(key, "NameServer", 0, entry["type"], entry["value"])


def restore(before: dict, *, dry_run=False, logger=None) -> None:
    if dry_run:
        return
    _validate(before)
    current = _query(before["guid"])
    if _identity(current) != _identity(before):
        raise RuntimeError("接口身份、IPv6 或其余配置变化；拒绝覆盖")
    static = _static(before["nameserver"])
    current_static = _static(current["nameserver"])
    if current_static and current_static != static:
        raise RuntimeError("出现新的外部静态 DNS 配置；拒绝覆盖")
    if current["nameserver"] == before["nameserver"] and current["ipv4"] == (static or _static(current["dhcp_dns"])):
        return
    _set(before, static, logger)
    # The supported API has already changed live configuration; this only restores storage representation.
    _restore_value(before)
    after = _query(before["guid"])
    if _identity(after) != _identity(before) or after["nameserver"] != before["nameserver"] or after["ipv4"] != (static or _static(after["dhcp_dns"])):
        raise RuntimeError("DNS 原来源/地址顺序/存储值恢复复核失败；备份仍可重试")
