"""Power changes use a durable GUID snapshot and verify the selected scheme."""

import contextlib
import io
import logging
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gamefixkit import core, repair, settings


BALANCED = "381b4222-f694-41f0-9685-ff5bb260df2e"


class PowerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / "home"
        env = mock.patch.dict(os.environ, GAMEFIX_HOME=str(self.home))
        env.start()
        self.addCleanup(env.stop)

    def execute(self, dry_run=False):
        with mock.patch.object(core, "get_system_proxy", return_value={}):
            executor = repair.Executor(dry_run=dry_run, assume_yes=True, logger=logging.Logger("power-test"))
        if executor.store:
            self.addCleanup(executor.store.close)
        return executor

    def test_backup_before_change_and_exact_rollback(self):
        executor = self.execute()
        active = BALANCED

        def run(cmd, **kwargs):
            nonlocal active
            if cmd[1] == "/getactivescheme":
                return core.CommandResult(cmd, 0, f"电源方案 GUID: {active} (自定义名称)")
            self.assertEqual(cmd[:2], ["powercfg", "/setactive"])
            operation = executor.store.get(executor.result.operation_ids[0])
            self.assertEqual(operation["before"], {"guid": BALANCED})
            active = cmd[2]
            return core.CommandResult(cmd, 0)

        with mock.patch.object(core, "run", side_effect=run), contextlib.redirect_stdout(io.StringIO()):
            result = executor.repair("power-high-performance", {"findings": []})
            self.assertTrue(result.ok, result.failed)
            self.assertEqual(active, settings.HIGH_PERFORMANCE_GUID)
            self.assertEqual(repair.rollback(op_id=result.operation_ids[0]), 0)
            self.assertEqual(active, BALANCED)

    def test_dry_run_and_rollback_preview_do_not_execute_writes(self):
        executor = self.execute(dry_run=True)

        def run(cmd, **kwargs):
            if cmd[1] == "/getactivescheme":
                return core.CommandResult(cmd, 0, BALANCED)
            self.assertTrue(kwargs["dry_run"])
            return core.CommandResult(cmd, 0, dry_run=True)

        with mock.patch.object(core, "run", side_effect=run), \
             mock.patch.object(core, "BackupStore", side_effect=AssertionError("dry-run created DB")):
            result = executor.repair("power-high-performance", {"findings": []})
            self.assertTrue(result.ok)
            self.assertFalse(self.home.exists())
            self.assertFalse(result.operation_ids)

    def test_unknown_current_scheme_cannot_write_or_record(self):
        executor = self.execute()
        for rc, output in [(1, BALANCED), (0, "unknown"), (0, BALANCED + " " + BALANCED)]:
            with self.subTest(rc=rc, output=output), \
                 mock.patch.object(core, "run", return_value=core.CommandResult([], rc, output)) as run, \
                 mock.patch.object(executor, "_record", side_effect=AssertionError("unknown snapshot")):
                result = executor.repair("power-high-performance", {"findings": []})
                self.assertFalse(result.ok)
                self.assertEqual(run.call_count, 1)

    def test_failed_backup_prevents_switch(self):
        executor = self.execute()
        with mock.patch.object(core, "run", return_value=core.CommandResult([], 0, BALANCED)) as run, \
             mock.patch.object(executor, "_record", side_effect=OSError("database unavailable")):
            result = executor.repair("power-high-performance", {"findings": []})
        self.assertFalse(result.ok)
        self.assertEqual(run.call_count, 1)

    def test_rollback_preview_preserves_scheme_and_record(self):
        executor = self.execute()
        op = executor.store.add("power_scheme", "active", {"guid": BALANCED}, {})
        with mock.patch.object(core, "run", return_value=core.CommandResult([], 0, dry_run=True)) as run, \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(repair.rollback(op_id=op, dry_run=True), 0)
        self.assertTrue(run.call_args.kwargs["dry_run"])
        self.assertEqual(executor.store.get(op)["status"], "applied")

    def test_scan_offers_power_preference_only_for_valid_known_value(self):
        for value, expected in [(BALANCED, True), (settings.HIGH_PERFORMANCE_GUID, False), ("unknown", False)]:
            def read(path, name):
                return (value, core.winreg.REG_SZ) if name == "ActivePowerScheme" else None
            with self.subTest(value=value), mock.patch.object(core, "reg_read_raw", side_effect=read), \
                 mock.patch.object(Path, "read_text", return_value="{}"):
                row = next(f for f in settings.detect_settings() if f.code == "setting-HighPerformancePowerSolutions")
                self.assertEqual(row.repair_id == "power-high-performance", expected)

    def test_command_failure_and_verification_mismatch_keep_backup(self):
        for rc in (0, 1):
            executor = self.execute()
            with mock.patch.object(core, "run", side_effect=[
                core.CommandResult([], 0, BALANCED), core.CommandResult([], rc),
                core.CommandResult([], 0, BALANCED),
            ]):
                result = executor.repair("power-high-performance", {"findings": []})
            self.assertFalse(result.ok)
            self.assertEqual(executor.store.get(result.operation_ids[0])["before"], {"guid": BALANCED})

    def test_already_selected_scheme_skips_without_backup(self):
        executor = self.execute()
        with mock.patch.object(core, "run", return_value=core.CommandResult([], 0, settings.HIGH_PERFORMANCE_GUID)), \
             mock.patch.object(executor, "_record", side_effect=AssertionError("already selected")):
            result = executor.repair("power-high-performance", {"findings": []})
        self.assertTrue(result.skipped)
        self.assertFalse(result.operation_ids)

    def test_failed_rollback_retains_applied_status_and_rejects_invalid_guid(self):
        executor = self.execute()
        for guid in (BALANCED, "not-a-guid", None):
            op = executor.store.add("power_scheme", "active", {"guid": guid}, {})
            with mock.patch.object(core, "run", return_value=core.CommandResult([], 1)) as run, \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(repair.rollback(op_id=op), 1)
            self.assertEqual(executor.store.get(op)["status"], "applied")
            if guid != BALANCED:
                run.assert_not_called()
