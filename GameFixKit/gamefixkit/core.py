"""底层能力：路径/日志/提权/注册表/服务/备份库/下载/验签。

设计原则：
- 纯标准库（winreg / ctypes / sqlite3 / urllib / subprocess）；
- 所有写操作都必须先记录 before 状态（便于回滚），并支持 dry_run；
- 不删除注册表键、不改 ACL、不碰杀毒软件。
"""

from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import logging
import os
import re
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import winreg
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from . import catalog

# ------------------------------------------------------------------ 路径

@dataclass(frozen=True)
class Paths:
    home: Path
    logs: Path
    cache: Path
    backups: Path


def app_home(*, create: bool = True) -> Path:
    """运行时根目录。测试/便携模式可用 GAMEFIX_HOME 覆盖。"""
    env = os.environ.get("GAMEFIX_HOME")
    if env:
        base = Path(env)
    else:
        local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        base = Path(local) / catalog.APP_NAME
    if create:
        base.mkdir(parents=True, exist_ok=True)
    return base


def app_paths(*, create: bool = True) -> Paths:
    home = app_home(create=create)
    p = Paths(home=home, logs=home / "logs", cache=home / "cache", backups=home / "backups")
    if create:
        for d in (p.logs, p.cache, p.backups):
            d.mkdir(parents=True, exist_ok=True)
    return p


def backup_db_path(*, create: bool = True) -> Path:
    return app_home(create=create) / "backup.db"


# ------------------------------------------------------------------ 日志

def get_logger(name: str = "gamefixkit", *, dry_run: bool = False) -> logging.Logger:
    logger = logging.getLogger(name + ".dry-run" if dry_run else name)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    logger.propagate = not dry_run
    if not dry_run:
        try:
            fh = logging.FileHandler(app_paths().logs / f"gamefixkit-{date.today():%Y%m%d}.log", encoding="utf-8")
            fh.setFormatter(fmt)
            logger.addHandler(fh)
        except OSError:
            pass
    if sys.stderr is not None:
        sh = logging.StreamHandler(sys.stderr)
        sh.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(sh)
    return logger


# ------------------------------------------------------------------ 提权

def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        return False


def relaunch_elevated(extra_args: list[str]) -> bool:
    """以管理员身份重启同一个 CLI/GUI（UAC 由系统弹窗）。成功发起返回 True。"""
    try:
        params = subprocess.list2cmdline(["-m", "gamefixkit", *extra_args])
        rc = ctypes.windll.shell32.ShellExecuteW(  # type: ignore[attr-defined]
            None, "runas", sys.executable, params, str(Path.cwd()), 1
        )
        return int(rc) > 32
    except (AttributeError, OSError):
        return False


# ------------------------------------------------------------------ 命令执行

@dataclass
class CommandResult:
    cmd: list[str]
    returncode: int
    stdout: str = ""
    stderr: str = ""
    dry_run: bool = False

    @property
    def ok(self) -> bool:
        return self.returncode == 0


def run(cmd: list[str], *, timeout: int = 120, dry_run: bool = False,
        logger: logging.Logger | None = None) -> CommandResult:
    line = subprocess.list2cmdline(cmd)
    if dry_run:
        if logger:
            logger.info("[dry-run] %s", line)
        return CommandResult(cmd, 0, f"[dry-run] {line}", "", dry_run=True)
    if logger:
        logger.info("[run] %s", line)
    try:
        p = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout,
            encoding="utf-8", errors="replace", creationflags=0,
        )
        return CommandResult(cmd, p.returncode, p.stdout or "", p.stderr or "")
    except FileNotFoundError as exc:
        return CommandResult(cmd, 127, "", str(exc))
    except subprocess.TimeoutExpired as exc:
        return CommandResult(cmd, 124, str(exc.stdout or ""), "timeout")


# ------------------------------------------------------------------ 注册表

_REG_HIVES = {
    "HKLM": winreg.HKEY_LOCAL_MACHINE,
    "HKCU": winreg.HKEY_CURRENT_USER,
    "HKCR": winreg.HKEY_CLASSES_ROOT,
    "HKU": winreg.HKEY_USERS,
}
VIEW_64 = winreg.KEY_WOW64_64KEY
VIEW_32 = winreg.KEY_WOW64_32KEY


def split_reg_path(path: str) -> tuple[str, str]:
    norm = path.replace("/", "\\").strip("\\")
    parts = norm.split("\\", 1)
    if parts[0].upper() not in _REG_HIVES:
        raise ValueError(f"不支持的注册表根: {path}")
    return parts[0].upper(), (parts[1] if len(parts) > 1 else "")


def _key_name(name: str | None) -> str:
    return "" if name is None else name


def reg_read_raw(path: str, name: str | None = None, view: int = VIEW_64):
    hive_s, sub = split_reg_path(path)
    try:
        key = winreg.OpenKey(_REG_HIVES[hive_s], sub, 0, winreg.KEY_READ | view)
    except OSError:
        return None
    try:
        value, typ = winreg.QueryValueEx(key, _key_name(name))
        return value, typ
    except OSError:
        return None
    finally:
        winreg.CloseKey(key)


def reg_read(path: str, name: str | None = None, view: int = VIEW_64, default=None):
    raw = reg_read_raw(path, name, view)
    return default if raw is None else raw[0]


def reg_enum_values(path: str, view: int = VIEW_64) -> dict[str, tuple[object, int]]:
    hive_s, sub = split_reg_path(path)
    out: dict[str, tuple[object, int]] = {}
    try:
        key = winreg.OpenKey(_REG_HIVES[hive_s], sub, 0, winreg.KEY_READ | view)
    except OSError:
        return out
    try:
        i = 0
        while True:
            try:
                name, value, typ = winreg.EnumValue(key, i)
            except OSError:
                break
            out[name] = (value, typ)
            i += 1
    finally:
        winreg.CloseKey(key)
    return out


def reg_enum_subkeys(path: str, view: int = VIEW_64) -> list[str]:
    hive_s, sub = split_reg_path(path)
    out: list[str] = []
    try:
        key = winreg.OpenKey(_REG_HIVES[hive_s], sub, 0, winreg.KEY_READ | view)
    except OSError:
        return out
    try:
        i = 0
        while True:
            try:
                out.append(winreg.EnumKey(key, i))
            except OSError:
                break
            i += 1
    finally:
        winreg.CloseKey(key)
    return out


def reg_write(path: str, name: str | None, value, typ: int = winreg.REG_SZ, view: int = VIEW_64,
              dry_run: bool = False, logger: logging.Logger | None = None) -> None:
    if dry_run:
        if logger:
            logger.info("[dry-run] reg write %s\\%s = %r (%s)", path, _key_name(name), value, typ)
        return
    hive_s, sub = split_reg_path(path)
    key = winreg.CreateKeyEx(_REG_HIVES[hive_s], sub, 0, winreg.KEY_SET_VALUE | view)
    try:
        winreg.SetValueEx(key, _key_name(name), 0, typ, value)
    finally:
        winreg.CloseKey(key)


def reg_delete_value(path: str, name: str | None, view: int = VIEW_64,
                     dry_run: bool = False, logger: logging.Logger | None = None) -> None:
    if dry_run:
        if logger:
            logger.info("[dry-run] reg delete %s\\%s", path, _key_name(name))
        return
    hive_s, sub = split_reg_path(path)
    try:
        key = winreg.OpenKey(_REG_HIVES[hive_s], sub, 0, winreg.KEY_SET_VALUE | view)
    except OSError:
        return
    try:
        winreg.DeleteValue(key, _key_name(name))
    except OSError:
        pass
    finally:
        winreg.CloseKey(key)


def _jsonable(value):
    if isinstance(value, (bytes, bytearray)):
        return {"__bytes__": base64.b64encode(bytes(value)).decode("ascii")}
    return value


def _unjsonable(value):
    if isinstance(value, dict) and set(value.keys()) == {"__bytes__"}:
        return base64.b64decode(value["__bytes__"])
    return value


def registry_snapshot(path: str, names: list[str] | None = None, view: int = VIEW_64) -> dict:
    """记录指定注册表路径下若干值；names=None 表示全部值。"""
    values: dict[str, dict | None] = {}
    if names is None:
        for name, (value, typ) in reg_enum_values(path, view).items():
            values[name] = {"value": _jsonable(value), "type": typ}
    else:
        for name in names:
            raw = reg_read_raw(path, name, view)
            values[name] = None if raw is None else {"value": _jsonable(raw[0]), "type": raw[1]}
    return {"path": path, "names": names, "view": view, "values": values}


def registry_restore(snapshot: dict, *, dry_run: bool = False,
                     logger: logging.Logger | None = None) -> int:
    path = snapshot["path"]
    view = int(snapshot.get("view", VIEW_64))
    changed = 0
    for name, entry in (snapshot.get("values") or {}).items():
        if entry is None:
            reg_delete_value(path, name, view, dry_run=dry_run, logger=logger)
        else:
            reg_write(path, name, _unjsonable(entry["value"]), int(entry["type"]),
                      view, dry_run=dry_run, logger=logger)
        changed += 1
    return changed


def enumerate_uninstall_entries() -> list[dict]:
    """枚举 4 个视图（HKLM/HKCU × 64/32）里的卸载项，只读。"""
    paths = [
        (r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", VIEW_64),
        (r"HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", VIEW_32),
        (r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", VIEW_64),
        (r"HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", VIEW_32),
    ]
    entries: list[dict] = []
    for path, view in paths:
        for sub in reg_enum_subkeys(path, view):
            full = f"{path}\\{sub}"
            name = reg_read(full, "DisplayName", view)
            if not name:
                continue
            entries.append({
                "key": full,
                "view": "64" if view == VIEW_64 else "32",
                "display_name": str(name),
                "display_version": str(reg_read(full, "DisplayVersion", view) or ""),
                "install_location": str(reg_read(full, "InstallLocation", view) or ""),
            })
    return entries


# ------------------------------------------------------------------ 服务

_START_NAMES = {0: "boot", 1: "system", 2: "auto", 3: "manual", 4: "disabled"}


def service_info(name: str) -> dict | None:
    svc_key = rf"HKLM\SYSTEM\CurrentControlSet\Services\{name}"
    start = reg_read(svc_key, "Start", VIEW_64)
    if start is None:
        return None
    res = run(["sc.exe", "query", name], timeout=20)
    state = "UNKNOWN"
    m = re.search(r"STATE\s*:\s*\d+\s+([A-Z_]+)", res.stdout)
    if m:
        state = m.group(1)
    return {"name": name, "state": state, "start": int(start), "start_name": _START_NAMES.get(int(start), "unknown")}


def set_service_start(name: str, start: int, *, dry_run: bool = False,
                      logger: logging.Logger | None = None) -> CommandResult:
    code = {"auto": "auto", "manual": "demand", "disabled": "disabled"}.get(_START_NAMES.get(start, ""), "demand")
    return run(["sc.exe", "config", name, "start=", code], timeout=30, dry_run=dry_run, logger=logger)


def start_service(name: str, *, dry_run: bool = False,
                  logger: logging.Logger | None = None) -> CommandResult:
    return run(["sc.exe", "start", name], timeout=60, dry_run=dry_run, logger=logger)


# ------------------------------------------------------------------ 备份库

class BackupStore:
    """SQLite 操作日志：每条写操作都记录 before/after，支持回滚。"""

    def __init__(self, db_path: Path | None = None, *, read_only: bool = False, timeout: float = 5):
        self.db_path = Path(db_path) if db_path else backup_db_path(create=not read_only)
        if read_only:
            self._conn = sqlite3.connect(self.db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=timeout)
            self._conn.row_factory = sqlite3.Row
            return
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path, timeout=timeout)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute(
            """CREATE TABLE IF NOT EXISTS operations(
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   ts TEXT NOT NULL,
                   kind TEXT NOT NULL,
                   target TEXT NOT NULL,
                   before TEXT,
                   after TEXT,
                   status TEXT NOT NULL DEFAULT 'applied',
                   note TEXT
               )"""
        )
        self._conn.commit()

    def add(self, kind: str, target: str, before=None, after=None,
            *, status: str = "applied", note: str = "") -> int:
        cur = self._conn.execute(
            "INSERT INTO operations(ts, kind, target, before, after, status, note)"
            " VALUES(?,?,?,?,?,?,?)",
            (datetime.now().isoformat(timespec="seconds"), kind, target,
             json.dumps(before, ensure_ascii=False) if before is not None else None,
             json.dumps(after, ensure_ascii=False) if after is not None else None,
             status, note),
        )
        self._conn.commit()
        return int(cur.lastrowid)

    def list(self, limit: int = 50) -> list[dict]:
        rows = self._conn.execute(
            "SELECT * FROM operations ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        return [self._row(r) for r in rows]

    def get(self, op_id: int) -> dict | None:
        row = self._conn.execute("SELECT * FROM operations WHERE id=?", (op_id,)).fetchone()
        return self._row(row) if row else None

    def latest_applied(self, kind: str, target: str) -> dict | None:
        row = self._conn.execute(
            "SELECT * FROM operations WHERE kind=? AND target=? AND status='applied' ORDER BY id DESC LIMIT 1",
            (kind, target),
        ).fetchone()
        return self._row(row) if row else None

    def last_applied_id(self) -> int | None:
        row = self._conn.execute(
            "SELECT id FROM operations WHERE status='applied' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return int(row["id"]) if row else None

    def set_status(self, op_id: int, status: str, note: str | None = None) -> None:
        if note is None:
            self._conn.execute("UPDATE operations SET status=? WHERE id=?", (status, op_id))
        else:
            self._conn.execute("UPDATE operations SET status=?, note=? WHERE id=?", (status, note, op_id))
        self._conn.commit()

    @staticmethod
    def _row(row: sqlite3.Row) -> dict:
        d = dict(row)
        for k in ("before", "after"):
            if d.get(k):
                try:
                    d[k] = json.loads(d[k])
                except json.JSONDecodeError:
                    pass
        return d

    def close(self) -> None:
        self._conn.close()


# ------------------------------------------------------------------ 下载 / 验签

class DownloadError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_connection_settings(value: bytes) -> dict:
    """Parse supported IE5/WinINET registry prefixes; preserve the opaque trailer.

    Microsoft referencesource _RegBlobWebProxyDataBuilder documents the prefix;
    only the supported 0x3c/0x46 header variants are accepted for safe editing.
    """
    if not isinstance(value, bytes) or len(value) < 24:
        raise ValueError("连接设置不是完整的 REG_BINARY 前缀")
    if int.from_bytes(value[:4], "little") not in (0x3C, 0x46):
        raise ValueError("不支持的连接设置版本（仅支持 0x3c/0x46）")
    result = {"flags": int.from_bytes(value[8:12], "little")}
    offset = 12
    for name in ("proxy_server", "proxy_bypass", "auto_config_url"):
        if offset + 4 > len(value):
            raise ValueError("连接设置缺少字符串长度")
        length = int.from_bytes(value[offset:offset + 4], "little")
        offset += 4
        if length > len(value) - offset:
            raise ValueError("连接设置字符串长度超出数据范围")
        try:
            result[name] = value[offset:offset + length].decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("连接设置字符串不是有效的 UTF-8") from exc
        offset += length
    return result


def get_system_proxy() -> dict:
    enabled = reg_read(r"HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings", "ProxyEnable")
    server = reg_read(r"HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings", "ProxyServer")
    auto = reg_read(r"HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings", "AutoConfigURL")
    connections = {}
    for name in ("DefaultConnectionSettings", "SavedLegacySettings"):
        raw = reg_read_raw(catalog.INTERNET_SETTINGS + r"\Connections", name)
        if raw is None:
            connections[name] = {"status": "absent"}
            continue
        try:
            if raw[1] != winreg.REG_BINARY:
                raise ValueError("连接设置类型不是 REG_BINARY")
            parsed = parse_connection_settings(raw[0])
            connections[name] = {"status": "valid", "flags": parsed["flags"],
                                 "manual_enabled": bool(parsed["flags"] & 2),
                                 "pac_enabled": bool(parsed["flags"] & 4),
                                 "auto_detect": bool(parsed["flags"] & 8),
                                 "pac_url_present": bool(parsed["auto_config_url"])}
        except ValueError as exc:
            connections[name] = {"status": "unknown", "reason": str(exc)}
    return {"enabled": bool(enabled), "server": str(server or ""), "auto_config": str(auto or ""),
            "connections": connections}


def _download_proxies(url: str, proxy: str | None) -> dict[str, str]:
    """Translate explicit/WinINET proxy settings without environment fallback."""
    if proxy is None:
        return {}
    guidance = "代理配置无效或不受支持；请使用 --proxy http://主机:端口（IPv6 用方括号）或 --offline-dir"
    try:
        value = proxy.strip()
        protocol = urllib.parse.urlsplit(url).scheme.lower()
        per_protocol_mode = bool(re.match(r"^[a-zA-Z]+\s*=", value))
        if per_protocol_mode:
            per_protocol = {}
            for part in value.split(";"):
                if not part.strip():
                    continue
                key, address = part.split("=", 1)
                key = key.strip().lower()
                if key not in {"http", "https", "ftp", "socks"} or key in per_protocol or not address.strip():
                    raise ValueError("invalid per-protocol proxy")
                per_protocol[key] = address.strip()
            value = per_protocol.get(protocol)
            if value is None:
                if "socks" in per_protocol:
                    raise ValueError("urllib does not support SOCKS")
                return {}
        if not value or any(character.isspace() for character in value):
            raise ValueError("empty proxy or whitespace")
        address = value if "://" in value else "http://" + value
        parsed = urllib.parse.urlsplit(address)
        if (parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname
                or parsed.path not in {"", "/"} or parsed.query or parsed.fragment
                or "\\" in parsed.netloc or ";" in parsed.netloc or parsed.netloc.endswith(":")):
            raise ValueError("invalid proxy URL")
        if parsed.port is not None and not 1 <= parsed.port <= 65535:
            raise ValueError("invalid proxy port")
        return {protocol: address} if per_protocol_mode else {"http": address, "https": address}
    except (AttributeError, TypeError, ValueError) as exc:
        raise DownloadError(guidance) from exc


def download(url: str, dest: Path, *, proxy: str | None = None, timeout: int = catalog.DOWNLOAD_TIMEOUT,
             expected_sha256: str | None = None, logger: logging.Logger | None = None) -> Path:
    """下载到 dest（先写 .part 再改名），返回本地路径；可校验 SHA-256。"""
    proxies = _download_proxies(url, proxy)
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler(proxies))
    req = urllib.request.Request(url, headers={"User-Agent": f"{catalog.APP_NAME}/{catalog.APP_VERSION}"})
    part = dest.with_suffix(dest.suffix + ".part")
    if logger:
        logger.info("[download] %s -> %s", url, dest)
    try:
        with opener.open(req, timeout=timeout) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            if total and total > catalog.MAX_DOWNLOAD_BYTES:
                raise DownloadError(f"文件过大({total} B)，超过 {catalog.MAX_DOWNLOAD_BYTES} B 上限")
            done = 0
            with open(part, "wb") as out:
                while True:
                    chunk = resp.read(1 << 16)
                    if not chunk:
                        break
                    done += len(chunk)
                    if done > catalog.MAX_DOWNLOAD_BYTES:
                        raise DownloadError(f"下载超过 {catalog.MAX_DOWNLOAD_BYTES} B 上限，已中止")
                    if total and done > total:
                        raise DownloadError("下载超过声明大小，已中止")
                    out.write(chunk)
                    if logger and total and done % (8 << 20) < (1 << 16):
                        logger.info("[download] %.1f / %.1f MB", done / 1048576, total / 1048576)
    except (DownloadError, urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
        part.unlink(missing_ok=True)
        raise DownloadError(f"下载失败: {exc}（可尝试 --proxy 或 --offline-dir）") from exc
    part.replace(dest)
    digest = sha256_file(dest)
    if expected_sha256 and digest.lower() != expected_sha256.lower():
        dest.unlink(missing_ok=True)
        raise DownloadError(f"SHA-256 不匹配: 期望 {expected_sha256}, 实际 {digest}")
    if logger:
        logger.info("[download] 完成 sha256=%s", digest)
    return dest


def verify_authenticode(path: Path) -> str:
    """用 PowerShell 查 Authenticode 状态：Valid / NotSigned / ... / Unknown。"""
    ps = os.environ.get("GAMEFIX_POWERSHELL", "powershell.exe")
    escaped = str(path).replace("'", "''")
    cmd = [ps, "-NoProfile", "-NonInteractive", "-Command",
           f"(Get-AuthenticodeSignature -LiteralPath '{escaped}').Status"]
    res = run(cmd, timeout=60)
    if res.returncode != 0:
        return "Unknown"
    out = res.stdout.strip().splitlines()[-1].strip() if res.stdout.strip() else "Unknown"
    return out or "Unknown"


def format_bytes(n: int | float) -> str:
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def confirm(prompt: str, default: bool = False, assume_yes: bool = False) -> bool:
    if assume_yes:
        return True
    suffix = " [Y/n]" if default else " [y/N]"
    try:
        ans = input(prompt + suffix + " ").strip().lower()
    except EOFError:
        return False
    if not ans:
        return default
    return ans in ("y", "yes", "是")
