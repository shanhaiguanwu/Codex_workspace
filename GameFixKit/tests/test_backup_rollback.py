"""备份库 / 注册表回滚 / dry-run 零写入 的单元测试。

注意：会临时写 HKCU\\Software\\GameFixKit\\selftest 下的一个探针值，测完恢复。
统一用 GAMEFIX_HOME 指向临时目录，避免污染真实运行时目录。
"""

import os
import shutil
import tempfile
import unittest
from pathlib import Path

from gamefixkit import catalog, core, detect, repair


class BackupAndRollbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="gamefixkit-test-"))
        cls.old_home = os.environ.get("GAMEFIX_HOME")
        os.environ["GAMEFIX_HOME"] = str(cls.tmp)

    @classmethod
    def tearDownClass(cls):
        if cls.old_home is None:
            os.environ.pop("GAMEFIX_HOME", None)
        else:
            os.environ["GAMEFIX_HOME"] = cls.old_home
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_backup_store_roundtrip(self):
        store = core.BackupStore(self.tmp / "explicit-backup.db")
        op = store.add("registry", r"HKCU\Software\X", {"a": 1}, {"a": 2}, note="t")
        got = store.get(op)
        self.assertEqual(got["kind"], "registry")
        self.assertEqual(got["before"], {"a": 1})
        self.assertEqual(store.last_applied_id(), op)
        store.set_status(op, "rolled_back")
        self.assertEqual(store.get(op)["status"], "rolled_back")
        store.close()

    def test_registry_snapshot_restore(self):
        path = r"HKCU\Software\GameFixKit\selftest"
        snap = core.registry_snapshot(path, ["Probe"])
        try:
            core.reg_write(path, "Probe", "hello", core.winreg.REG_SZ)
            self.assertEqual(core.reg_read(path, "Probe"), "hello")
            core.registry_restore(snap)
            self.assertIsNone(core.reg_read(path, "Probe"))
        finally:
            core.registry_restore(snap)

    def test_dry_run_creates_no_store_and_no_write(self):
        before = core.reg_read(catalog.INTERNET_SETTINGS, "ProxyEnable")
        ex = repair.Executor(dry_run=True, assume_yes=True)
        try:
            self.assertIsNone(ex.store, "dry-run 不应创建备份库")
            result = ex.repair("proxy-reset", detect.detect())
        finally:
            if ex.store is not None:
                ex.store.close()
        self.assertTrue(result.ok)
        self.assertFalse(core.backup_db_path().exists(), "dry-run 不应创建备份库")
        self.assertEqual(before, core.reg_read(catalog.INTERNET_SETTINGS, "ProxyEnable"))

    def test_rollback_registry_restores_original(self):
        path = r"HKCU\Software\GameFixKit\selftest"
        snap = core.registry_snapshot(path, ["Probe2"])
        store = core.BackupStore()
        try:
            op = store.add("registry", path, snap, {"Probe2": "new"})
            core.reg_write(path, "Probe2", "new-value", core.winreg.REG_SZ)
            self.assertEqual(core.reg_read(path, "Probe2"), "new-value")
            self.assertEqual(repair.rollback(op_id=op), 0)
            self.assertIsNone(core.reg_read(path, "Probe2"))
            self.assertEqual(store.get(op)["status"], "rolled_back")
        finally:
            core.registry_restore(snap)
            store.close()

    def test_rollback_file_restores_backup(self):
        target = self.tmp / "hosts-like.txt"
        target.write_text("original\n", encoding="utf-8")
        backup = self.tmp / "hosts-like.bak"
        backup.write_text("original\n", encoding="utf-8")
        target.write_text("changed\n", encoding="utf-8")
        store = core.BackupStore()
        try:
            op = store.add("file", str(target), {"backup": str(backup)}, {"x": 1})
            self.assertEqual(repair.rollback(op_id=op), 0)
            self.assertEqual(target.read_text(encoding="utf-8"), "original\n")
        finally:
            store.close()

    def test_rollback_rejects_non_applied(self):
        store = core.BackupStore()
        try:
            op = store.add("registry", r"HKCU\Software\GameFixKit\selftest", {}, {})
            store.set_status(op, "rolled_back")
            self.assertEqual(repair.rollback(op_id=op), 1)
        finally:
            store.close()


if __name__ == "__main__":
    unittest.main()
