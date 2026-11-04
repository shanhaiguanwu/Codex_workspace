"""自检：纯本地、不联网（下载测试用本机回环 HTTP 服务）。

覆盖：catalog 不变量、解析器、备份库、注册表写/回滚、下载与 SHA256、detect 结构、tkinter、CLI JSON。
注册表只写 HKCU\\Software\\GameFixKit\\selftest 下的一个探针值，测完恢复原状。
"""

from __future__ import annotations

import hashlib
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from . import catalog, core, detect, repair

_RESULTS: list[tuple[str, bool, str]] = []


def _check(name: str, fn) -> None:
    try:
        detail = fn() or ""
        _RESULTS.append((name, True, str(detail)))
    except Exception as exc:  # noqa: BLE001
        _RESULTS.append((name, False, f"{type(exc).__name__}: {exc}"))


def _catalog_invariants() -> str:
    assert len(catalog.DIRECTX_ALL_DLLS) > 80, "DirectX DLL 清单过少"
    assert all(d in catalog.DIRECTX_ALL_DLLS for d in catalog.DIRECTX_CRITICAL)
    assert catalog.VC_REDIST_URLS["x64"].startswith("https://")
    assert catalog.DIRECTX_REDIST_URL.startswith("https://")
    assert len(catalog.CORE_SERVICES) >= 6
    assert "\\" or True
    return f"DirectX DLL {len(catalog.DIRECTX_ALL_DLLS)} 个；服务 {len(catalog.CORE_SERVICES)} 项"


def _parsers() -> str:
    vdf = '''"libraryfolders"
{
    "contentstatsid" "123"
    "0" { "path" "D:\\\\SteamLibrary" "label" "" }
    "1" { "path" "E:\\\\Games\\\\Steam" }
}'''
    paths = detect.parse_steam_library_vdf(vdf)
    assert "D:\\SteamLibrary" in paths, paths
    assert any(p.endswith("Steam") for p in paths)
    acf = '''"AppState" { "appid" "123" "name" "Test Game" "installdir" "TestGame" }'''
    info = detect.parse_acf(acf)
    assert info["name"] == "Test Game" and info["installdir"] == "TestGame"
    assert detect.classify_vc_entry("Microsoft Visual C++ 2015-2022 Redistributable (x64)") == ("2015-2022", "x64")
    assert detect.classify_vc_entry("Microsoft Visual C++ 2010 Redistributable - x86 10.0.40219")[0] == "2010"
    assert detect.classify_vc_entry("Microsoft Visual C++ 2015-2019 Redistributable (x86)")[1] == "x86"
    susp = detect.hosts_suspicious_lines("127.0.0.1 localhost\n127.0.0.1 example.com\n# c\n10.0.0.1 foo.bar\n")
    assert len(susp) == 2, susp
    return "steam vdf / acf / vc 分类 / hosts 解析 OK"


def _backup_store(home: Path) -> str:
    db = home / "selftest-backup.db"
    store = core.BackupStore(db)
    op = store.add("registry", r"HKCU\Software\X", {"v": 1}, {"v": 2}, note="selftest")
    assert store.get(op)["kind"] == "registry"
    assert store.list(1)[0]["id"] == op
    store.set_status(op, "rolled_back")
    assert store.get(op)["status"] == "rolled_back"
    store.close()
    db.unlink(missing_ok=True)
    return f"op #{op} 增/查/改 OK"


def _registry_roundtrip() -> str:
    path = r"HKCU\Software\GameFixKit\selftest"
    snap = core.registry_snapshot(path, ["Probe"])
    core.reg_write(path, "Probe", "gamefixkit-selftest", core.winreg.REG_SZ)
    saved = core.reg_read(path, "Probe")
    core.registry_restore(snap)
    restored = core.reg_read(path, "Probe")
    assert saved == "gamefixkit-selftest", saved
    assert restored is None, restored
    return "写/读/恢复 OK（测试键已恢复原状）"


class _Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_args, **_kwargs):
        pass


def _download_roundtrip(home: Path) -> str:
    serve_dir = home / "serve"
    serve_dir.mkdir(parents=True, exist_ok=True)
    payload = b"gamefixkit-selftest-payload" * 1024
    (serve_dir / "sample.bin").write_bytes(payload)
    digest = hashlib.sha256(payload).hexdigest()

    handler = lambda *a, **kw: _Handler(*a, directory=str(serve_dir), **kw)  # noqa: E731
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        dest = home / "downloaded.bin"
        got = core.download(f"http://127.0.0.1:{port}/sample.bin", dest, expected_sha256=digest)
        assert core.sha256_file(got) == digest
        try:
            core.download(f"http://127.0.0.1:{port}/sample.bin", home / "bad.bin",
                          expected_sha256="0" * 64)
            raise AssertionError("SHA 不匹配时应当抛错")
        except core.DownloadError:
            pass
        ex = repair.Executor(dry_run=True, offline_dir=str(serve_dir))
        local = ex._resolve_installer("http://127.0.0.1:1/nope", "sample.bin")
        assert local == serve_dir / "sample.bin", local
        assert ex.store is None, "dry-run 不应创建备份库"
    finally:
        server.shutdown()
        server.server_close()
    return "下载 + SHA256 + 不匹配拒绝 + offline-dir 优先 OK"


def _detect_schema() -> str:
    report = detect.detect()
    for key in ("app", "system", "findings", "games"):
        assert key in report, key
    assert len(report["findings"]) >= 5
    assert isinstance(report["games"], list)
    return f"findings={len(report['findings'])} games={len(report['games'])} OK"


def _tkinter_available() -> str:
    import tkinter  # noqa: F401
    return "tkinter 可导入"


def _cli_json(home: Path) -> str:
    env = dict(os.environ, GAMEFIX_HOME=str(home))
    project = Path(__file__).resolve().parent.parent
    res = subprocess.run([sys.executable, "-m", "gamefixkit", "scan", "--json"],
                         cwd=str(project), env=env, capture_output=True, text=True, timeout=180,
                         encoding="utf-8", errors="replace")
    assert res.returncode == 0, res.stderr[-500:]
    data = json.loads(res.stdout)
    assert data["app"]["name"] == catalog.APP_NAME
    return f"scan --json rc=0 findings={len(data['findings'])}"


def _cli_dry_run(home: Path) -> str:
    env = dict(os.environ, GAMEFIX_HOME=str(home))
    project = Path(__file__).resolve().parent.parent
    before = core.reg_read(catalog.INTERNET_SETTINGS, "ProxyEnable")
    res = subprocess.run([sys.executable, "-m", "gamefixkit", "repair", "proxy-reset",
                          "--dry-run", "--yes"],
                         cwd=str(project), env=env, capture_output=True, text=True, timeout=120,
                         encoding="utf-8", errors="replace")
    assert res.returncode == 0, (res.returncode, res.stderr[-400:])
    assert "[dry-run]" in (res.stdout + res.stderr)
    after = core.reg_read(catalog.INTERNET_SETTINGS, "ProxyEnable")
    assert before == after, f"dry-run 不应修改注册表: {before} -> {after}"
    return "proxy-reset --dry-run 未改系统代理 OK"


def run_selftest(verbose: bool = True) -> int:
    tmp = Path(tempfile.mkdtemp(prefix="gamefixkit-selftest-"))
    old_home = os.environ.get("GAMEFIX_HOME")
    os.environ["GAMEFIX_HOME"] = str(tmp)
    try:
        _check("catalog 不变量", _catalog_invariants)
        _check("解析器", _parsers)
        _check("备份库", lambda: _backup_store(tmp))
        _check("注册表写/回滚", _registry_roundtrip)
        _check("下载器 + SHA256", lambda: _download_roundtrip(tmp))
        _check("detect 结构", _detect_schema)
        _check("tkinter", _tkinter_available)
        _check("CLI scan --json", lambda: _cli_json(tmp))
        _check("CLI repair --dry-run 无写入", lambda: _cli_dry_run(tmp))
    finally:
        if old_home is None:
            os.environ.pop("GAMEFIX_HOME", None)
        else:
            os.environ["GAMEFIX_HOME"] = old_home
    passed = sum(1 for _n, ok, _d in _RESULTS if ok)
    failed = len(_RESULTS) - passed
    if verbose:
        print(f"\n== {catalog.APP_NAME} 自检 ==")
        for name, ok, detail in _RESULTS:
            print(f" {'[PASS]' if ok else '[FAIL]'} {name}: {detail}")
        print(f"\n结果: {passed}/{len(_RESULTS)} 通过" + (f"，{failed} 失败" if failed else ""))
    return 0 if failed == 0 else 1
