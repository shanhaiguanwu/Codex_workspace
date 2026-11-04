"""修复执行路径的单元测试：用 mock 验证「命令怎么拼」，不真正安装任何东西。"""

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gamefixkit import catalog, core, repair


class InstallerCommandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="gamefixkit-exec-"))
        cls.old_home = os.environ.get("GAMEFIX_HOME")
        os.environ["GAMEFIX_HOME"] = str(cls.tmp / "home")
        (cls.tmp / "home").mkdir()
        cls.offline = cls.tmp / "offline"
        cls.offline.mkdir()
        for name in (catalog.VC_REDIST_FILENAMES["x64"], catalog.VC_REDIST_FILENAMES["x86"],
                     catalog.DIRECTX_REDIST_FILENAME):
            (cls.offline / name).write_bytes(b"dummy-installer-for-test")

    @classmethod
    def tearDownClass(cls):
        if cls.old_home is None:
            os.environ.pop("GAMEFIX_HOME", None)
        else:
            os.environ["GAMEFIX_HOME"] = cls.old_home
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _report(self, findings):
        return {"findings": findings}

    def test_vcredist_command_construction(self):
        report = self._report([
            {"repair_id": "vcredist", "title": "VC++ 2015-2022 (x64)"},
            {"repair_id": "vcredist", "title": "VC++ 2015-2022 (x86)"},
        ])
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(list(cmd))
            return core.CommandResult(list(cmd), 0, "ok", "")

        with mock.patch.object(core, "is_admin", lambda: True), \
             mock.patch.object(core, "verify_authenticode", lambda _p: "Valid"), \
             mock.patch.object(repair.core, "run", side_effect=fake_run):
            ex = repair.Executor(offline_dir=str(self.offline), assume_yes=True)
            try:
                result = ex.repair("vcredist", report)
                self.assertTrue(result.ok, result.failed)
            finally:
                if ex.store is not None:
                    ex.store.close()
        self.assertEqual(len(calls), 2, calls)
        for cmd in calls:
            self.assertTrue(cmd[0].endswith("vc_redist.x64.exe") or cmd[0].endswith("vc_redist.x86.exe"), cmd)
            self.assertEqual(cmd[1:], catalog.VC_REDIST_SILENT_ARGS)
        self.assertEqual(len(result.operation_ids), 2)

    def test_directx_extract_and_silent_setup(self):
        report = self._report([
            {"repair_id": "directx", "title": "DirectX 9/10/11 旧组件",
             "evidence": {"missing": ["d3dx9_43.dll"]}},
        ])
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(list(cmd))
            if "/c" in cmd:
                tdir = next(a[3:] for a in cmd if a.startswith("/t:"))
                Path(tdir, "DXSETUP.exe").write_bytes(b"fake")
            return core.CommandResult(list(cmd), 0, "ok", "")

        with mock.patch.object(core, "is_admin", lambda: True), \
             mock.patch.object(core, "verify_authenticode", lambda _p: "Valid"), \
             mock.patch.object(repair.core, "run", side_effect=fake_run):
            ex = repair.Executor(offline_dir=str(self.offline), assume_yes=True)
            try:
                result = ex.repair("directx", report)
                self.assertTrue(result.ok, result.failed)
            finally:
                if ex.store is not None:
                    ex.store.close()
        self.assertTrue(any("/c" in c for c in calls), calls)
        self.assertTrue(any(c[0].endswith("DXSETUP.exe") and c[1] == "/silent" for c in calls), calls)

    def test_vcredist_skips_when_installed(self):
        ex = repair.Executor(dry_run=True, assume_yes=True)
        try:
            result = ex.repair("vcredist", self._report([]))
        finally:
            if ex.store is not None:
                ex.store.close()
        self.assertTrue(result.ok)
        self.assertTrue(any("均" in s or "无需" in s for s in result.skipped), result.skipped)

    def test_services_skip_when_all_running(self):
        fake_info = {"name": "X", "state": "RUNNING", "start": 2, "start_name": "auto"}
        with mock.patch.object(repair.core, "service_info", lambda _n: dict(fake_info)):
            ex = repair.Executor(dry_run=True, assume_yes=True)
            try:
                result = ex.repair("services", self._report([]))
            finally:
                if ex.store is not None:
                    ex.store.close()
        self.assertTrue(result.ok)
        self.assertTrue(any("均正常" in s for s in result.skipped), result.skipped)


if __name__ == "__main__":
    unittest.main()
