"""Page-file configuration only: all system requests and registry writes are fake."""

import copy
import json
import unittest
from unittest import mock

from gamefixkit import core, pagefile


class PagefileTests(unittest.TestCase):
    def setUp(self):
        self.real_paging_value = pagefile._paging_value
        self.real_query = pagefile._query
        self.state = {
            "computer": "test-pc",
            "automatic": False,
            "settings": [{"Name": r"c:\pagefile.sys", "InitialSize": 1024, "MaximumSize": 2048},
                         {"Name": r"d:\custom.sys", "InitialSize": 512, "MaximumSize": 4096}],
            "usage": [{"Name": r"c:\pagefile.sys", "CurrentUsage": 123}],
            "paging": {"type": core.winreg.REG_MULTI_SZ,
                       "value": [r"C:\pagefile.sys 1024 2048", r"D:\custom.sys 512 4096"]},
        }
        self.original = copy.deepcopy(self.state)
        self.events = []
        for name, replacement in [
            ("_query", lambda: copy.deepcopy({k: v for k, v in self.state.items() if k != "paging"})),
            ("_paging_value", lambda: copy.deepcopy(self.state["paging"])),
            ("_management", self.manage),
        ]:
            patch = mock.patch.object(pagefile, name, side_effect=replacement)
            patch.start()
            self.addCleanup(patch.stop)
        for name, replacement in [("SetValueEx", self.write), ("DeleteValue", self.delete)]:
            patch = mock.patch.object(core.winreg, name, side_effect=replacement)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(core.winreg, "OpenKey")
        patch.start()
        self.addCleanup(patch.stop)
        patch = mock.patch.object(core, "run", side_effect=AssertionError("unexpected real command"))
        patch.start()
        self.addCleanup(patch.stop)

    def manage(self, automatic, logger=None):
        self.events.append(("management", automatic))
        self.state["automatic"] = automatic
        if automatic:
            self.state["settings"] = []
            self.state["paging"] = {"type": core.winreg.REG_MULTI_SZ, "value": [r"?:\pagefile.sys"]}

    def write(self, key, name, reserved, typ, value):
        self.assertEqual(name, "PagingFiles")
        self.events.append(("registry", copy.deepcopy(value)))
        self.state["paging"] = {"type": typ, "value": copy.deepcopy(value)}
        self.state["settings"] = copy.deepcopy(self.original["settings"])

    def delete(self, key, name):
        self.assertEqual(name, "PagingFiles")
        self.events.append(("delete-value", name))
        self.state["paging"] = None
        self.state["settings"] = []

    def test_multi_disk_configuration_round_trip_keeps_running_usage_informational(self):
        before = pagefile.snapshot()
        self.assertEqual(json.loads(json.dumps(before)), before)
        self.assertIn("重启", before["summary"])
        pagefile.apply(before)
        self.assertTrue(self.state["automatic"])
        self.state["usage"] = [{"Name": r"c:\pagefile.sys", "CurrentUsage": 999}]
        pagefile.restore(before)
        self.assertEqual(pagefile._configuration(self.state), pagefile._configuration(self.original))
        self.assertEqual(self.state["usage"][0]["CurrentUsage"], 999)

    def test_missing_original_value_restores_absence_not_empty_list(self):
        self.state["paging"] = None
        self.state["settings"] = []
        before = pagefile.snapshot()
        pagefile.apply(before)
        pagefile.restore(before)
        self.assertIsNone(self.state["paging"])
        self.assertIn(("delete-value", "PagingFiles"), self.events)

    def test_dry_run_does_not_validate_query_or_write(self):
        with mock.patch.object(pagefile, "snapshot", side_effect=AssertionError("dry query")):
            pagefile.apply({}, dry_run=True)
            pagefile.restore({}, dry_run=True)
        self.assertEqual(self.events, [])

    def test_changed_configuration_is_rejected_before_apply(self):
        before = pagefile.snapshot()
        self.state["settings"][0]["MaximumSize"] = 8192
        with self.assertRaisesRegex(RuntimeError, "过期"):
            pagefile.apply(before)
        self.assertFalse(self.events)

    def test_inconsistent_or_unknown_backups_do_not_write(self):
        before = pagefile.snapshot()
        variants = [None, {}, {**before, "automatic": 0}, {**before, "settings": [{}]},
                    {**before, "paging": {"type": core.winreg.REG_SZ, "value": "bad"}},
                    {**before, "paging": {"type": core.winreg.REG_MULTI_SZ, "value": [r"C:\pagefile.sys"]}},
                    {**before, "settings": []}]
        for variant in variants:
            with self.subTest(before=variant), self.assertRaises(ValueError):
                pagefile.apply(variant)
        self.assertFalse(self.events)

    def test_failed_mode_change_or_readback_cannot_succeed(self):
        before = pagefile.snapshot()
        with mock.patch.object(pagefile, "_management", side_effect=RuntimeError("denied")):
            with self.assertRaisesRegex(RuntimeError, "denied"):
                pagefile.apply(before)
        with mock.patch.object(pagefile, "_management"):
            with self.assertRaisesRegex(RuntimeError, "复核失败"):
                pagefile.apply(before)

    def test_partial_restore_can_retry_without_overwriting_other_manual_configuration(self):
        before = pagefile.snapshot()
        pagefile.apply(before)
        with mock.patch.object(core.winreg, "SetValueEx", side_effect=PermissionError("restore denied")):
            with self.assertRaises(PermissionError):
                pagefile.restore(before)
        self.assertFalse(self.state["automatic"])
        pagefile.restore(before)
        self.assertEqual(pagefile._configuration(self.state), pagefile._configuration(before))
        self.assertEqual(self.events.count(("management", False)), 1)

        pagefile.apply(before)
        self.state["automatic"] = False
        self.state["settings"] = [{"Name": r"e:\new.sys", "InitialSize": 1, "MaximumSize": 2}]
        self.state["paging"] = {"type": core.winreg.REG_MULTI_SZ, "value": [r"E:\new.sys 1 2"]}
        count = len(self.events)
        with self.assertRaisesRegex(RuntimeError, "外部修改"):
            pagefile.restore(before)
        self.assertEqual(len(self.events), count)

    def test_restore_readback_failure_is_retryable_and_never_claims_completion(self):
        before = pagefile.snapshot()
        pagefile.apply(before)
        with mock.patch.object(core.winreg, "SetValueEx"):
            with self.assertRaisesRegex(RuntimeError, "恢复复核失败"):
                pagefile.restore(before)
        pagefile.restore(before)
        count = len(self.events)
        pagefile.restore(before)
        self.assertEqual(len(self.events), count)

    def test_snapshot_rejects_changes_even_when_usage_changes_are_permitted(self):
        query = {k: copy.deepcopy(v) for k, v in self.original.items() if k != "paging"}
        changed = copy.deepcopy(query)
        changed["automatic"] = True
        with mock.patch.object(pagefile, "_query", side_effect=[query, changed]):
            with self.assertRaisesRegex(RuntimeError, "读取时变化"):
                pagefile.snapshot()

    def test_path_and_capacity_validation(self):
        for path in (r"\\server\pagefile.sys", "pagefile.sys", r"C:\..\pagefile.sys", r"C:\pagefile.sys:stream", "Å:\\pagefile.sys"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                pagefile._name(path)
        for size in (-1, True, 1.2, 0x100000000):
            with self.subTest(size=size), self.assertRaises(ValueError):
                pagefile._size(size)

    def test_query_script_and_command_status_are_checked(self):
        self.assertTrue(pagefile._QUERY.startswith("$ErrorActionPreference"))
        with mock.patch.object(core, "run", return_value=core.CommandResult([], 1)):
            with self.assertRaisesRegex(RuntimeError, "CIM 请求失败"):
                pagefile._run("unused")

    def test_missing_registry_value_is_distinct_from_permission_failure(self):
        with mock.patch.object(core.winreg, "QueryValueEx", side_effect=FileNotFoundError):
            self.assertIsNone(self.real_paging_value())
        with mock.patch.object(core.winreg, "QueryValueEx", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                self.real_paging_value()

    def test_query_rejects_unknown_management_and_incomplete_instances(self):
        for data in ({"automatic": "False", "settings": [], "usage": []},
                     {"automatic": False, "settings": [{}], "usage": []},
                     {"automatic": False, "settings": [], "usage": None}):
            with mock.patch.object(pagefile, "_run", return_value=json.dumps(data)), self.assertRaises(ValueError):
                self.real_query()

    def test_backup_cannot_restore_another_computer(self):
        before = pagefile.snapshot()
        pagefile.apply(before)
        self.state["computer"] = "different-pc"
        count = len(self.events)
        with self.assertRaisesRegex(RuntimeError, "外部修改"):
            pagefile.restore(before)
        self.assertEqual(len(self.events), count)


if __name__ == "__main__":
    unittest.main()
