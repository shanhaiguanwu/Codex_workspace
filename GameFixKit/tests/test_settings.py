"""Preferences only change existing values, with durable before-state and exact rollback."""

import contextlib
import io
import json
import logging
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gamefixkit import core, repair, settings


def differing_value(setting):
    if isinstance(setting.value, str):
        return "1"
    return b"\x1a\x00\x00\x00" if isinstance(setting.value, bytes) else (1 if setting.value == 0 else 0)


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="gamefixkit-settings-")
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name) / "home"
        env = mock.patch.dict(os.environ, {"GAMEFIX_HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)
        admin = mock.patch.object(core, "is_admin", return_value=True)
        admin.start()
        self.addCleanup(admin.stop)
        self.log = logging.Logger("settings-test")
        self.log.addHandler(logging.NullHandler())

    def executor(self, *, dry_run=False):
        with mock.patch.object(core, "get_system_proxy", return_value={}):
            executor = repair.Executor(assume_yes=True, dry_run=dry_run, logger=self.log)
        if executor.store is not None:
            self.addCleanup(executor.store.close)
        return executor

    def test_every_preference_dry_run_exercises_a_difference_without_writes(self):
        raw = {(s.path, s.name): (differing_value(s), s.reg_type)
               for s in settings.SETTINGS}
        with mock.patch.object(core, "reg_read_raw", side_effect=lambda path, name, *args: raw.get((path, name))), \
             mock.patch.object(core, "reg_write", wraps=core.reg_write) as write, \
             mock.patch.object(core.winreg, "CreateKeyEx", side_effect=AssertionError("preview wrote registry")), \
             mock.patch.object(core, "BackupStore", side_effect=AssertionError("preview opened database")), \
             mock.patch.object(core, "run", side_effect=AssertionError("preview executed command")), \
             mock.patch.object(core, "download", side_effect=AssertionError("preview downloaded")):
            for rid, setting in settings.REPAIR_SETTINGS.items():
                with self.subTest(setting=rid):
                    executor = self.executor(dry_run=True)
                    result = executor.repair(rid)
                    self.assertTrue(result.ok, result.failed)
                    self.assertTrue(result.executed)
                    self.assertEqual(result.operation_ids, [])
                    self.assertFalse(self.home.exists())
                    self.assertEqual(write.call_args.args[:4], (setting.path, setting.name, setting.value, setting.reg_type))
                    self.assertTrue(write.call_args.kwargs["dry_run"])
            self.assertEqual(write.call_count, len(settings.REPAIR_SETTINGS))

    def test_every_preference_records_before_write_and_rolls_back_exact_value_and_type(self):
        registry = {(s.path, s.name): (differing_value(s), s.reg_type)
                    for s in settings.SETTINGS}
        original = dict(registry)
        executor = self.executor()
        writes = []

        def write(path, name, value, typ, *args, **kwargs):
            self.assertFalse(kwargs.get("dry_run", False))
            operation = executor.store.get(executor.result.operation_ids[-1])
            self.assertEqual(operation["before"]["values"][name],
                             {"value": core._jsonable(original[(path, name)][0]), "type": original[(path, name)][1]})
            writes.append((path, name, value, typ))
            registry[(path, name)] = (value, typ)

        with mock.patch.object(core, "reg_read_raw", side_effect=lambda path, name, *args: registry.get((path, name))), \
             mock.patch.object(core, "reg_write", side_effect=write), \
             contextlib.redirect_stdout(io.StringIO()):
            for rid, setting in settings.REPAIR_SETTINGS.items():
                with self.subTest(setting=rid):
                    result = executor.repair(rid)
                    self.assertTrue(result.ok, result.failed)
                    self.assertEqual(len(result.operation_ids), 1)
                    self.assertEqual(registry[(setting.path, setting.name)], (setting.value, setting.reg_type))
                    self.assertEqual(repair.rollback(op_id=result.operation_ids[0], logger=self.log), 0)
                    self.assertEqual(registry[(setting.path, setting.name)], original[(setting.path, setting.name)])
                    self.assertEqual(executor.store.get(result.operation_ids[0])["status"], "rolled_back")
        self.assertEqual(registry, original)
        self.assertEqual(len(writes), len(settings.SETTINGS) * 2)

    def test_missing_unsupported_and_already_selected_values_do_not_record(self):
        setting = settings.SETTINGS[0]
        executor = self.executor()
        for raw in (None, ("0", core.winreg.REG_SZ), (b"\x00", core.winreg.REG_BINARY),
                    (setting.value, core.winreg.REG_DWORD)):
            with self.subTest(raw=raw), mock.patch.object(core, "reg_read_raw", return_value=raw), \
                 mock.patch.object(executor, "_record", side_effect=AssertionError("unsupported value recorded")), \
                 mock.patch.object(core, "reg_write", side_effect=AssertionError("unsupported value overwritten")):
                result = executor.repair("setting-" + setting.rule.lower())
                self.assertTrue(result.ok)
                self.assertTrue(result.skipped)
                self.assertEqual(result.operation_ids, [])

    def test_snapshot_read_failure_or_change_cannot_be_used_as_a_before_state(self):
        setting = settings.SETTINGS[0]
        executor = self.executor()
        for entry in (None, {"value": "1", "type": core.winreg.REG_SZ},
                      {"value": 2, "type": core.winreg.REG_DWORD}):
            snapshot = {"path": setting.path, "names": [setting.name], "view": core.VIEW_64,
                        "values": {setting.name: entry}}
            with self.subTest(snapshot=entry), \
                 mock.patch.object(core, "reg_read_raw", return_value=(1, core.winreg.REG_DWORD)), \
                 mock.patch.object(core, "registry_snapshot", return_value=snapshot), \
                 mock.patch.object(executor, "_record", side_effect=AssertionError("unknown before state recorded")), \
                 mock.patch.object(core, "reg_write", side_effect=AssertionError("unknown before state overwritten")):
                result = executor.repair("setting-" + setting.rule.lower())
                self.assertTrue(result.skipped or result.failed)
                self.assertFalse(result.operation_ids)

    def test_write_failure_keeps_before_state_for_recovery(self):
        setting = settings.SETTINGS[0]
        executor = self.executor()
        with mock.patch.object(core, "reg_read_raw", return_value=(1, core.winreg.REG_DWORD)), \
             mock.patch.object(core, "reg_write", side_effect=PermissionError("fixture denied")):
            result = executor.repair("setting-" + setting.rule.lower())
        self.assertFalse(result.ok)
        self.assertEqual(len(result.operation_ids), 1)
        operation = executor.store.get(result.operation_ids[0])
        self.assertEqual(operation["before"]["values"][setting.name], {"value": 1, "type": core.winreg.REG_DWORD})
        self.assertIn("fixture denied", result.failed[0])

    def test_silent_write_failure_or_wrong_type_cannot_report_success(self):
        setting = settings.REPAIR_SETTINGS["setting-consentstore"]
        for after in (None, ("Allow", core.winreg.REG_SZ), ("Deny", core.winreg.REG_EXPAND_SZ)):
            with self.subTest(after=after):
                executor = self.executor()
                before = {"path": setting.path, "values": {"Value": {"value": "Allow", "type": core.winreg.REG_SZ}}}
                with mock.patch.object(core, "reg_read_raw", side_effect=[("Allow", core.winreg.REG_SZ), after]), \
                     mock.patch.object(core, "registry_snapshot", return_value=before), \
                     mock.patch.object(core, "reg_write"):
                    result = executor.repair("setting-consentstore")
                self.assertFalse(result.ok)
                self.assertFalse(result.executed)
                self.assertEqual(executor.store.get(result.operation_ids[0])["before"], before)

    def test_rollback_readback_failure_keeps_record_retryable(self):
        executor = self.executor()
        setting = settings.REPAIR_SETTINGS["setting-consentstore"]
        before = {"path": setting.path, "values": {"Value": {"value": "Allow", "type": core.winreg.REG_SZ}}}
        op = executor.store.add("registry", setting.path, before, {})
        with mock.patch.object(core, "registry_restore", return_value=1), \
             mock.patch.object(core, "reg_read_raw", return_value=("Deny", core.winreg.REG_SZ)), \
             contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(repair.rollback(op_id=op), 1)
        self.assertEqual(executor.store.get(op)["status"], "applied")

    def test_privacy_actions_have_distinct_scope_and_reject_wrong_types(self):
        cortana = settings.REPAIR_SETTINGS["setting-cortana"]
        location = settings.REPAIR_SETTINGS["setting-consentstore"]
        self.assertEqual((cortana.name, cortana.value, cortana.reg_type), ("ShowCortanaButton", 0, core.winreg.REG_DWORD))
        self.assertTrue(cortana.path.startswith("HKCU\\"))
        self.assertEqual((location.name, location.value, location.reg_type), ("Value", "Deny", core.winreg.REG_SZ))
        self.assertTrue(repair.PLANS["setting-consentstore"].requires_admin)
        executor = self.executor()
        for raw in (None, (1, core.winreg.REG_DWORD), ("Allow", core.winreg.REG_EXPAND_SZ)):
            with mock.patch.object(core, "reg_read_raw", return_value=raw), \
                 mock.patch.object(executor, "_record", side_effect=AssertionError("invalid type recorded")):
                self.assertTrue(executor.repair("setting-consentstore").skipped)

    def test_preference_difference_is_information_not_a_fault(self):
        raw = {(s.path, s.name): (differing_value(s), s.reg_type)
               for s in settings.SETTINGS}
        with mock.patch.object(core, "reg_read_raw", side_effect=lambda path, name, *args: raw.get((path, name))), \
             mock.patch.object(Path, "read_text", return_value="{}"):
            findings = settings.detect_settings()
        self.assertTrue(all(f.status == "info" for f in findings))
        self.assertEqual({f.repair_id for f in findings if f.repair_id}, set(settings.REPAIR_SETTINGS))
        self.assertTrue(all("不是故障" in f.detail for f in findings if f.repair_id))

    def test_binary_preference_rejects_other_registry_types_and_serializes_evidence(self):
        setting = settings.REPAIR_SETTINGS["setting-fixicontxt"]
        executor = self.executor()
        for raw in (None, (0, core.winreg.REG_DWORD), ("00,00,00,00", core.winreg.REG_SZ),
                    (b"\x00", core.winreg.REG_BINARY), (b"\x00" * 8, core.winreg.REG_BINARY)):
            with self.subTest(raw=raw), mock.patch.object(core, "reg_read_raw", return_value=raw), \
                 mock.patch.object(executor, "_record", side_effect=AssertionError("binary type mismatch recorded")), \
                 mock.patch.object(core, "reg_write", side_effect=AssertionError("binary type mismatch written")):
                result = executor.repair("setting-fixicontxt")
                self.assertTrue(result.skipped)
                self.assertFalse(result.operation_ids)
        with mock.patch.object(core, "reg_read_raw", return_value=(b"\x1a\x00\x00\x00", core.winreg.REG_BINARY)), \
             mock.patch.object(Path, "read_text", return_value="{}"):
            findings = settings.detect_settings()
        report = json.loads(json.dumps([f.to_dict() for f in findings]))
        binary = next(f for f in report if f["repair_id"] == "setting-fixicontxt")
        self.assertEqual(core._unjsonable(binary["evidence"]["current"]), b"\x1a\x00\x00\x00")
        self.assertEqual(core._unjsonable(binary["evidence"]["desired"]), setting.value)
        self.assertEqual(binary["evidence"]["type"], core.winreg.REG_BINARY)

    def test_service_executor_leaves_stopped_manual_services_alone(self):
        executor = self.executor()
        with mock.patch.object(core, "is_admin", return_value=True), \
             mock.patch.object(core, "service_info", return_value={"start": 3, "start_name": "manual", "state": "STOPPED"}), \
             mock.patch.object(core, "start_service", side_effect=AssertionError("started demand service")), \
             mock.patch.object(core, "set_service_start", side_effect=AssertionError("changed demand service")), \
             mock.patch.object(executor, "_record", side_effect=AssertionError("recorded demand service")):
            result = executor.repair("services", {"findings": []})
        self.assertTrue(result.ok, result.failed)
        self.assertEqual(result.operation_ids, [])

    def test_machine_preferences_require_elevation_before_recording_or_writing(self):
        executor = self.executor()
        machine = {rid for rid, setting in settings.REPAIR_SETTINGS.items() if setting.path.startswith("HKLM\\")}
        self.assertTrue(machine)
        with mock.patch.object(core, "is_admin", return_value=False), \
             mock.patch.object(executor, "_record", side_effect=AssertionError("unprivileged record")), \
             mock.patch.object(core, "reg_write", side_effect=AssertionError("unprivileged write")):
            for rid in machine:
                with self.subTest(plan=rid), self.assertRaises(repair.NeedElevation):
                    executor.repair(rid)
        self.assertTrue(all(repair.PLANS[rid].requires_admin for rid in machine))


if __name__ == "__main__":
    unittest.main()
