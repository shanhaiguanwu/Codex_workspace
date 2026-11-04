"""Exercise repair previews without creating runtime files or executing repairs."""

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gamefixkit import cli, core, repair


class DryRunTests(unittest.TestCase):
    def test_every_repair_leaves_home_absent(self):
        report = {"findings": [
            {"repair_id": "vcredist", "title": "VC++ (x64)"},
            {"repair_id": "directx", "evidence": {"missing": ["d3dx9_43.dll"]}},
        ]}
        with tempfile.TemporaryDirectory(prefix="gamefixkit-dry-") as directory:
            root = Path(directory)
            hosts = root / "windows/System32/drivers/etc/hosts"
            hosts.parent.mkdir(parents=True)
            hosts.write_bytes(b"127.0.0.1 example.com\r\n")
            original = hosts.read_bytes()
            for rid in repair.PLANS:
                home = root / rid
                with self.subTest(repair=rid), \
                     mock.patch.dict(os.environ, {"GAMEFIX_HOME": str(home), "SystemRoot": str(root / "windows")}), \
                     mock.patch.object(core, "get_system_proxy", return_value={}), \
                     mock.patch.object(core, "reg_read_raw", return_value=None), \
                     mock.patch.object(core, "registry_snapshot", return_value={}), \
                     mock.patch.object(core, "service_info", return_value={"start": 4, "start_name": "disabled", "state": "STOPPED"}), \
                     mock.patch.object(core, "download", side_effect=AssertionError("dry-run downloaded")), \
                     mock.patch.object(core.winreg, "CreateKeyEx", side_effect=AssertionError("dry-run wrote registry")), \
                     mock.patch.object(core.subprocess, "run", side_effect=AssertionError("dry-run executed a command")):
                    executor = repair.Executor(dry_run=True, assume_yes=True, network_reset_ok=True)
                    result = executor.repair(rid, report)
                    self.assertTrue(result.ok, result.failed)
                    self.assertIsNone(executor.store)
                    self.assertFalse(home.exists(), "dry-run created runtime files")
                    self.assertEqual(hosts.read_bytes(), original)
            self.assertEqual(sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()),
                             ["windows/System32/drivers/etc/hosts"])

    def test_installer_preview_does_not_execute_signature_check(self):
        with tempfile.TemporaryDirectory(prefix="gamefixkit-dry-") as directory:
            root = Path(directory)
            installer = root / "vc_redist.x64.exe"
            installer.write_bytes(b"test-installer")
            with mock.patch.dict(os.environ, {"GAMEFIX_HOME": str(root / "home")}), \
                 mock.patch.object(core, "get_system_proxy", return_value={}), \
                 mock.patch.object(core, "verify_authenticode", side_effect=AssertionError("dry-run executed verification")):
                executor = repair.Executor(dry_run=True, offline_dir=directory)
                self.assertEqual(executor._resolve_installer("https://example.invalid", installer.name), installer)
                self.assertFalse((root / "home").exists())

    def test_rollback_preview_without_database_creates_nothing(self):
        with tempfile.TemporaryDirectory(prefix="gamefixkit-dry-") as directory:
            home = Path(directory) / "home"
            with mock.patch.dict(os.environ, {"GAMEFIX_HOME": str(home)}), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(repair.rollback(last=True, dry_run=True), 1)
                self.assertEqual(cli.main(["rollback", "--list", "--dry-run"]), 0)
            self.assertFalse(home.exists())

    def test_rollback_preview_preserves_database_and_target(self):
        with tempfile.TemporaryDirectory(prefix="gamefixkit-dry-") as directory:
            home = Path(directory)
            with mock.patch.dict(os.environ, {"GAMEFIX_HOME": str(home)}):
                target = home / "target.txt"
                backup = home / "backup.txt"
                target.write_bytes(b"changed")
                backup.write_bytes(b"original")
                store = core.BackupStore()
                try:
                    op_id = store.add("file", str(target), {"backup": str(backup)}, {})
                finally:
                    store.close()
                before = {p.name: p.read_bytes() for p in home.iterdir()}
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(repair.rollback(op_id=op_id, dry_run=True), 0)
                    self.assertEqual(cli.main(["rollback", "--list", "--dry-run"]), 0)
                self.assertEqual({p.name: p.read_bytes() for p in home.iterdir()}, before)


if __name__ == "__main__":
    unittest.main()
