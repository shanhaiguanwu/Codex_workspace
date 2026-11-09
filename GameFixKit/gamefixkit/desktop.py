"""Copy a desktop into a new local directory; preserve the source for rollback."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path
import stat
import uuid

from . import core


REGISTRY_PATHS = [
    r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
    r"HKCU\Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders",
]
MAX_ENTRIES = 4096
MAX_BYTES = 512 * 1024 * 1024
MAX_JOURNAL = 2 * 1024 * 1024


def _default_stream_only(path: Path, *, directory=False) -> None:
    if os.name != "nt":
        return
    import ctypes
    from ctypes import wintypes

    class StreamData(ctypes.Structure):
        _fields_ = [("size", ctypes.c_longlong), ("name", wintypes.WCHAR * 296)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.FindFirstStreamW.argtypes = [wintypes.LPCWSTR, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
    kernel.FindFirstStreamW.restype = wintypes.HANDLE
    kernel.FindNextStreamW.argtypes = [wintypes.HANDLE, wintypes.LPVOID]
    kernel.FindNextStreamW.restype = wintypes.BOOL
    kernel.FindClose.argtypes = [wintypes.HANDLE]
    data = StreamData()
    handle = kernel.FindFirstStreamW(str(path), 0, ctypes.byref(data), 0)
    if handle == ctypes.c_void_p(-1).value:
        if directory and ctypes.get_last_error() == 38:
            return
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        while True:
            if data.name != "::$DATA":
                raise ValueError(f"文件含额外数据流（包括下载区域标记），拒绝复制: {path}")
            if not kernel.FindNextStreamW(handle, ctypes.byref(data)):
                if ctypes.get_last_error() != 38:  # ERROR_HANDLE_EOF
                    raise ctypes.WinError(ctypes.get_last_error())
                break
    finally:
        kernel.FindClose(handle)


def _plain(path: Path):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & (0x400 | 0x4000 | 0x1000 | 0x40000 | 0x400000):
        raise ValueError(f"拒绝链接、重解析点、加密或离线文件: {path}")
    if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
        raise ValueError(f"不支持的文件类型: {path}")
    if stat.S_ISREG(info.st_mode) and info.st_nlink != 1:
        raise ValueError(f"拒绝硬链接文件: {path}")
    _default_stream_only(path, directory=stat.S_ISDIR(info.st_mode))
    return info


def _id(path: Path) -> list[int]:
    info = _plain(path)
    return [info.st_dev, info.st_ino]


def _path(value: str) -> Path:
    if not isinstance(value, str) or not value or "\x00" in value:
        raise ValueError("桌面路径无效")
    path = Path(value)
    if not path.is_absolute() or path.drive.startswith("\\") or value.startswith(("\\\\", "//")):
        raise ValueError("仅支持本地绝对路径")
    path = Path(os.path.abspath(path))
    if path == Path(path.anchor):
        raise ValueError("不支持磁盘根目录")
    for parent in reversed(path.parents):
        _plain(parent)
    if path.exists() or path.is_symlink():
        _plain(path)
    for key in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData", "APPDATA", "LOCALAPPDATA"):
        if os.environ.get(key):
            protected = Path(os.path.abspath(os.environ[key]))
            if path == protected or path.is_relative_to(protected):
                raise ValueError("拒绝系统或程序目录")
    return path


def _hash(path: Path) -> tuple[str, int]:
    identity = _id(path)
    digest, size = hashlib.sha256(), 0
    with path.open("rb") as stream:
        if [os.fstat(stream.fileno()).st_dev, os.fstat(stream.fileno()).st_ino] != identity:
            raise RuntimeError("文件身份在打开时变化")
        for data in iter(lambda: stream.read(1024 * 1024), b""):
            size += len(data)
            if size > MAX_BYTES:
                raise ValueError("单个桌面文件超出复制限额")
            digest.update(data)
    if _id(path) != identity:
        raise RuntimeError("文件身份在读取时变化")
    return digest.hexdigest(), size


def _tree(root: Path, ignored=()) -> dict:
    result, total = {}, 0

    def walk(directory, depth):
        nonlocal total
        if depth > 32:
            raise ValueError("桌面目录层数超限")
        for item in sorted(directory.iterdir()):
            name = item.relative_to(root).as_posix()
            if name in ignored:
                continue
            if len(result) >= MAX_ENTRIES:
                raise ValueError("桌面条目数超限")
            info = _plain(item)
            row = {"id": [info.st_dev, info.st_ino], "directory": stat.S_ISDIR(info.st_mode)}
            result[name] = row
            if row["directory"]:
                walk(item, depth + 1)
            else:
                row["sha256"], row["size"] = _hash(item)
                total += row["size"]
                if total > MAX_BYTES:
                    raise ValueError("桌面总文件量超出512MiB保守限额")
    walk(root, 0)
    return result


def _registry() -> list[dict]:
    rows = []
    for path in REGISTRY_PATHS:
        raw = core.reg_read_raw(path, "Desktop")
        if raw is None or raw[1] not in (core.winreg.REG_SZ, core.winreg.REG_EXPAND_SZ) or not isinstance(raw[0], str):
            raise ValueError("两处Desktop原值必须存在且为受支持字符串类型")
        rows.append({"path": path, "value": raw[0], "type": raw[1]})
    return rows


def snapshot(*, destination: str) -> dict:
    registry = _registry()
    sources = [_path(os.path.expandvars(row["value"])) for row in registry]
    if sources[0] != sources[1] or not sources[0].is_dir() or str(sources[0]) == os.environ.get("USERPROFILE"):
        raise ValueError("两处Desktop路径不一致或源目录不存在")
    source, target = sources[0], _path(destination)
    if target.exists() or not target.parent.is_dir():
        raise ValueError("目标必须不存在，且父目录必须已存在")
    if source == target or source.is_relative_to(target) or target.is_relative_to(source):
        raise ValueError("源与目标不能相同或存在父子关系")
    manifest = _tree(source)
    if len(json.dumps(manifest).encode("utf-8")) > MAX_JOURNAL // 2:
        raise ValueError("桌面清单超出归属日志限额")
    if _registry() != registry or _tree(source) != manifest:
        raise RuntimeError("桌面在生成快照时变化，请关闭相关应用后重试")
    return {"version": 1, "source": str(source), "destination": str(target),
            "source_id": _id(source), "parent_id": _id(target.parent), "registry": registry,
            "manifest": manifest, "token": uuid.uuid4().hex, "ownership_key": uuid.uuid4().hex,
            "summary": f"桌面 {source} → {target}；{len(manifest)}条目，源全部保留；注销后应用路径"}


def _validate(before):
    if before.get("version") != 1 or any(
            not isinstance(before.get(key), str) or uuid.UUID(before[key]).hex != before[key]
            for key in ("token", "ownership_key")):
        raise ValueError("桌面备份格式无效")
    source, target = _path(before["source"]), _path(before["destination"])
    if source == target or target.is_relative_to(source) or source.is_relative_to(target):
        raise ValueError("备份中的源与目标关系无效")
    if _id(source) != before["source_id"] or _id(target.parent) != before["parent_id"]:
        raise RuntimeError("源或目标父目录身份变化")
    if _tree(source) != before["manifest"]:
        raise RuntimeError("原桌面内容已变化；拒绝覆盖或清理，请人工保留两份文件")
    if [row["path"] for row in before["registry"]] != REGISTRY_PATHS:
        raise ValueError("备份的注册表路径不在白名单")
    for row in before["registry"]:
        if row["type"] not in (core.winreg.REG_SZ, core.winreg.REG_EXPAND_SZ) or _path(os.path.expandvars(row["value"])) != source:
            raise ValueError("原Desktop配置与源目录不一致")
    return source, target


def _marker(before, target):
    return target / (".gamefixkit-desktop-" + before["token"] + ".json")


def _signature(before, payload):
    data = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hmac.new(before["ownership_key"].encode("ascii"), data, hashlib.sha256).hexdigest()


def _save(before, target, journal):
    marker = _marker(before, target)
    temp = marker.with_suffix(".pending")
    with temp.open("x", encoding="utf-8") as stream:
        json.dump({"payload": journal, "signature": _signature(before, journal)}, stream, ensure_ascii=False)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, marker)


def _load(before, target):
    marker = _marker(before, target)
    if _plain(marker).st_size > MAX_JOURNAL:
        raise ValueError("归属日志超出读取限额")
    with marker.open(encoding="utf-8") as stream:
        record = json.load(stream)
    journal = record["payload"]
    if not hmac.compare_digest(record["signature"], _signature(before, journal)):
        raise RuntimeError("归属日志被修改，拒绝清理")
    if journal["target_id"] != _id(target) or journal["token"] != before["token"]:
        raise RuntimeError("目标目录归属或身份不匹配")
    if not set(journal["entries"]).issubset(before["manifest"]):
        raise ValueError("归属日志包含不属于原清单的路径")
    return journal


def _write_registry(before, target, *, restoring, logger):
    current = _registry()
    for row, original in zip(current, before["registry"]):
        desired = {"path": row["path"], "value": str(target), "type": original["type"]}
        if row not in (original, desired):
            raise RuntimeError("桌面路径已被外部修改；拒绝覆盖")
    for original in before["registry"]:
        value = original["value"] if restoring else str(target)
        core.reg_write(original["path"], "Desktop", value, original["type"], logger=logger)
        if core.reg_read_raw(original["path"], "Desktop") != (value, original["type"]):
            raise RuntimeError("桌面注册表值读回复核失败；保留备份")


def _remove_file(path: Path, entry: dict) -> None:
    if os.name != "nt":
        if _id(path) != entry["id"] or _hash(path) != (entry["sha256"], entry["size"]):
            raise RuntimeError("删除前文件内容变化")
        path.unlink()
        return
    import ctypes
    from ctypes import wintypes
    import msvcrt

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                  wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.SetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
    kernel.SetFileInformationByHandle.restype = wintypes.BOOL
    # Exclusive read/delete handle keeps verification and deletion on the same file object.
    handle = kernel.CreateFileW(str(path), 0x80010000, 0, None, 3, 0x00200000, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        kernel.CloseHandle(handle)
        raise
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if [info.st_dev, info.st_ino] != entry["id"] or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise RuntimeError("删除句柄身份不一致")
        digest, size = hashlib.sha256(), 0
        for data in iter(lambda: stream.read(1024 * 1024), b""):
            size += len(data)
            if size > entry["size"]:
                raise RuntimeError("删除前文件内容变化")
            digest.update(data)
        if (digest.hexdigest(), size) != (entry["sha256"], entry["size"]):
            raise RuntimeError("删除前文件内容变化")
        disposition = ctypes.c_ubyte(1)
        if not kernel.SetFileInformationByHandle(handle, 4, ctypes.byref(disposition), ctypes.sizeof(disposition)):
            raise ctypes.WinError(ctypes.get_last_error())


def apply(before: dict, *, dry_run=False, logger=None) -> None:
    if dry_run:
        return
    source, target = _validate(before)
    if _registry() != before["registry"]:
        raise RuntimeError("桌面注册表快照已过期")
    target.mkdir()
    journal = {"token": before["token"], "target_id": _id(target), "stage": "copying", "entries": {}}
    _save(before, target, journal)
    for name, row in before["manifest"].items():
        src, dst = source / name, target / name
        if row["directory"]:
            dst.mkdir()
            journal["entries"][name] = {"directory": True, "id": _id(dst)}
            _save(before, target, journal)
        else:
            with dst.open("xb") as output:
                entry = {"directory": False, "id": _id(dst), "sha256": hashlib.sha256(b"").hexdigest(), "size": 0}
                journal["entries"][name] = entry
                _save(before, target, journal)
                digest = hashlib.sha256()
                try:
                    with src.open("rb") as stream:
                        if _id(src) != row["id"]:
                            raise RuntimeError("源文件在复制前被替换")
                        for data in iter(lambda: stream.read(1024 * 1024), b""):
                            if entry["size"] + len(data) > row["size"]:
                                raise RuntimeError("源文件在复制时增长，已停止")
                            written = output.write(data)
                            digest.update(data[:written])
                            entry["size"] += written
                            if written != len(data):
                                raise OSError("复制发生短写入")
                    output.flush()
                    os.fsync(output.fileno())
                finally:
                    entry["sha256"] = digest.hexdigest()
                    _save(before, target, journal)
            if (entry["sha256"], entry["size"]) != (row["sha256"], row["size"]) or _hash(dst) != (row["sha256"], row["size"]):
                raise RuntimeError("复制校验失败，桌面路径未切换")
    _validate(before)
    journal["stage"] = "registry"
    _save(before, target, journal)
    _write_registry(before, target, restoring=False, logger=logger)
    journal["stage"] = "applied"
    _save(before, target, journal)


def restore(before: dict, *, dry_run=False, logger=None) -> None:
    if dry_run:
        return
    _, target = _validate(before)
    if not target.exists():
        if _registry() != before["registry"]:
            raise RuntimeError("目标不存在但桌面路径未恢复")
        return
    journal = _load(before, target)
    marker_name = _marker(before, target).name
    actual = _tree(target, ignored={marker_name})
    if set(actual) - set(journal["entries"]):
        raise RuntimeError("目标包含新增或未知文件；拒绝清理")
    for name, entry in journal["entries"].items():
        if name not in actual:
            if journal["stage"] != "restoring":
                raise RuntimeError("目标条目已丢失，拒绝清理")
        elif actual[name] != entry:
            raise RuntimeError("目标文件/目录身份或内容变化；拒绝清理")
    _write_registry(before, target, restoring=True, logger=logger)
    journal["stage"] = "restoring"
    _save(before, target, journal)
    for name, entry in sorted(journal["entries"].items(), key=lambda pair: pair[0].count("/"), reverse=True):
        item = target / name
        if item.exists():
            if _id(item) != entry["id"]:
                raise RuntimeError("清理期间文件身份变化")
            item.rmdir() if entry["directory"] else _remove_file(item, entry)
    if sorted(item.name for item in target.iterdir()) != [marker_name]:
        raise RuntimeError("目标目录出现新文件；保留归属日志")
    _load(before, target)
    marker = _marker(before, target)
    expected = json.dumps({"payload": journal, "signature": _signature(before, journal)}, ensure_ascii=False).encode("utf-8")
    _remove_file(marker, {"id": _id(marker), "sha256": hashlib.sha256(expected).hexdigest(), "size": len(expected)})
    target.rmdir()
