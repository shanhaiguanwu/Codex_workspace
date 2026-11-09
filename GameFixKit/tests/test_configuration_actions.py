"""Explicit authorization and durable snapshots gate every configuration write."""
import contextlib
import io
import logging
import os
import tempfile
import unittest
from unittest import mock

from gamefixkit import cli, core, repair


class ConfigurationActionsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for patch in (mock.patch.dict(os.environ, GAMEFIX_HOME=temp.name),
                      mock.patch.object(core, "is_admin", return_value=True),
                      mock.patch.object(core, "get_system_proxy", return_value={})):
            patch.start()
            self.addCleanup(patch.stop)

    def executor(self, **kwargs):
        ex = repair.Executor(assume_yes=True, interface="mock-guid", destination="mock-destination",
                             logger=logging.Logger("configuration-test"), **kwargs)
        if ex.store:
            self.addCleanup(ex.store.close)
        return ex

    def test_missing_flag_rejects_before_snapshot_or_confirmation(self):
        for rid, module in repair.CONFIGURATION_ACTIONS.items():
            ex = self.executor()
            with self.subTest(rid=rid), mock.patch.object(module, "snapshot") as snapshot, \
                 mock.patch.object(module, "apply") as apply, mock.patch.object(core, "confirm") as confirm:
                with self.assertRaises(repair.RepairAborted):
                    ex.repair(rid)
                snapshot.assert_not_called()
                apply.assert_not_called()
                confirm.assert_not_called()

    def test_yes_cannot_skip_confirmation_and_snapshot_is_durable_before_apply(self):
        for rid, module in repair.CONFIGURATION_ACTIONS.items():
            for approved in (False, True):
                with self.subTest(rid=rid, approved=approved):
                    ex = self.executor(pagefile_ok=True, dns_ok=True, desktop_ok=True)
                    before = {"summary": "selected fixture and original configuration"}

                    def apply(state, **kwargs):
                        self.assertEqual(ex.store.get(ex.result.operation_ids[0])["before"], before)

                    with mock.patch.object(module, "snapshot", return_value=before), \
                         mock.patch.object(module, "apply", side_effect=apply) as write, \
                         mock.patch.object(core, "confirm", return_value=approved) as confirm, \
                         contextlib.redirect_stdout(io.StringIO()):
                        if approved:
                            result = ex.repair(rid)
                            self.assertTrue(result.ok, result.failed)
                            write.assert_called_once()
                        else:
                            with self.assertRaises(repair.RepairAborted):
                                ex.repair(rid)
                            write.assert_not_called()
                        confirm.assert_called_once()

    def test_backup_failure_blocks_apply_and_apply_failure_keeps_record(self):
        for rid, module in repair.CONFIGURATION_ACTIONS.items():
            for backup_fails in (False, True):
                ex = self.executor(pagefile_ok=True, dns_ok=True, desktop_ok=True)
                with self.subTest(rid=rid, backup_fails=backup_fails), \
                     mock.patch.object(module, "snapshot", return_value={"summary": "fixture"}), \
                     mock.patch.object(module, "apply", side_effect=RuntimeError("partial fixture failure")) as apply, \
                     mock.patch.object(core, "confirm", return_value=True), \
                     contextlib.redirect_stdout(io.StringIO()):
                    if backup_fails:
                        with mock.patch.object(ex, "_record", side_effect=OSError("DB unavailable")):
                            result = ex.repair(rid)
                        apply.assert_not_called()
                    else:
                        result = ex.repair(rid)
                        self.assertEqual(ex.store.get(result.operation_ids[0])["status"], "applied")
                    self.assertFalse(result.ok)

    def test_rollback_requires_separate_flag_and_confirmation(self):
        ex = self.executor()
        for kind, module in ((rid.split("-")[0], m) for rid, m in repair.CONFIGURATION_ACTIONS.items()):
            for flag, approved in ((False, True), (True, False), (True, True)):
                op = ex.store.add(kind, "fixture", {"summary": "original"}, {})
                with self.subTest(kind=kind, flag=flag, approved=approved), \
                     mock.patch.object(module, "restore") as restore, \
                     mock.patch.object(core, "confirm", return_value=approved), \
                     contextlib.redirect_stdout(io.StringIO()):
                    rc = repair.rollback(op_id=op, configuration_ok=flag)
                self.assertEqual(rc == 0, flag and approved)
                self.assertEqual(restore.call_count, int(flag and approved))
                self.assertEqual(ex.store.get(op)["status"], "rolled_back" if rc == 0 else "applied")

    def test_failed_restore_does_not_mark_rolled_back(self):
        ex = self.executor()
        op = ex.store.add("desktop", "fixture", {}, {})
        with mock.patch.object(repair.desktop, "restore", side_effect=RuntimeError("user changed destination")), \
             mock.patch.object(core, "confirm", return_value=True), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(repair.rollback(op_id=op, configuration_ok=True), 1)
        self.assertEqual(ex.store.get(op)["status"], "applied")

    def test_cli_snapshot_is_read_only_and_passes_explicit_target(self):
        with mock.patch.object(repair.dns, "snapshot", return_value={"summary": "fixture"}) as snapshot, \
             mock.patch.object(core, "BackupStore", side_effect=AssertionError("snapshot opened DB")), \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["config-snapshot", "dns-auto", "--interface", "selected-guid"]), 0)
        snapshot.assert_called_once_with(interface="selected-guid")

    def test_already_selected_configuration_skips_without_backup(self):
        for rid, before in (("pagefile-auto", {"automatic": True}), ("dns-auto", {"nameserver": None})):
            ex = self.executor(pagefile_ok=True, dns_ok=True)
            module = repair.CONFIGURATION_ACTIONS[rid]
            with self.subTest(rid=rid), mock.patch.object(module, "snapshot", return_value=before), \
                 mock.patch.object(module, "apply") as apply, \
                 mock.patch.object(ex, "_record", side_effect=AssertionError("already selected")), \
                 mock.patch.object(core, "confirm") as confirm, contextlib.redirect_stdout(io.StringIO()):
                result = ex.repair(rid)
            self.assertTrue(result.skipped)
            apply.assert_not_called()
            confirm.assert_not_called()

    def test_rollback_preview_does_not_confirm_or_change_record(self):
        ex = self.executor()
        for kind, module in ((rid.split("-")[0], m) for rid, m in repair.CONFIGURATION_ACTIONS.items()):
            op = ex.store.add(kind, "fixture", {}, {})
            with mock.patch.object(module, "restore") as restore, \
                 mock.patch.object(core, "confirm", side_effect=AssertionError("preview asked confirmation")), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(repair.rollback(op_id=op, dry_run=True), 0)
            self.assertTrue(restore.call_args.kwargs["dry_run"])
            self.assertEqual(ex.store.get(op)["status"], "applied")
