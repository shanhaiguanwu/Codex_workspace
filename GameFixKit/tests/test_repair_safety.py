"""High-risk gating and hosts byte fidelity; every system action is a fixture/mock."""

import contextlib
import io
import logging
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gamefixkit import core, detect, repair


class RepairSafetyTests(unittest.TestCase):
    def test_network_reset_requires_readable_and_saved_catalog_snapshot(self):
        for save_error in (False, True):
            with self.subTest(save_error=save_error), tempfile.TemporaryDirectory(prefix="gamefixkit-safety-") as directory, \
                 mock.patch.dict(os.environ, {"GAMEFIX_HOME": directory}), \
                 mock.patch.object(core, "is_admin", return_value=True), \
                 mock.patch.object(core, "get_system_proxy", return_value={}), \
                 mock.patch.object(core, "confirm", return_value=True), \
                 mock.patch.object(core, "run", return_value=core.CommandResult(
                     ["netsh.exe", "winsock", "show", "catalog"], 0 if save_error else 1, "mock catalog", "")) as run, \
                 mock.patch.object(Path, "write_text", side_effect=OSError("snapshot save denied")) as save:
                executor = repair.Executor(assume_yes=True, network_reset_ok=True, logger=logging.getLogger("repair-safety"))
                try:
                    result = executor.repair("net-reset", {"findings": []})
                    self.assertFalse(result.ok)
                    self.assertEqual(result.executed, [])
                    self.assertIn("无法保存" if save_error else "无法读取", result.failed[0])
                    run.assert_called_once_with(["netsh.exe", "winsock", "show", "catalog"], timeout=60)
                    if save_error:
                        save.assert_called_once()
                    else:
                        save.assert_not_called()
                finally:
                    executor.store.close()

    def test_unknown_auto_service_state_does_not_offer_repair(self):
        with mock.patch.object(core, "service_info", return_value={"start_name": "auto", "state": "UNKNOWN"}):
            findings = detect.detect_services()
        self.assertTrue(findings)
        self.assertTrue(all(f.status == "info" and f.repair_id is None for f in findings))

    def test_network_reset_missing_flag_rejects_before_confirmation_or_commands(self):
        with tempfile.TemporaryDirectory(prefix="gamefixkit-safety-") as directory, \
             mock.patch.dict(os.environ, {"GAMEFIX_HOME": directory}), \
             mock.patch.object(core, "is_admin", return_value=True), \
             mock.patch.object(core, "get_system_proxy", return_value={}), \
             mock.patch.object(core, "confirm") as confirm, \
             mock.patch.object(core, "run", side_effect=AssertionError("unconfirmed network reset")):
            executor = repair.Executor(assume_yes=True, logger=logging.getLogger("repair-safety"))
            try:
                with self.assertRaisesRegex(repair.RepairAborted, "--i-understand-network-reset"):
                    executor.repair("net-reset", {"findings": []})
                confirm.assert_not_called()
                self.assertEqual(executor.store.list(), [])
            finally:
                executor.store.close()

    def test_yes_cannot_skip_network_reset_second_confirmation(self):
        for approved in (False, True):
            with self.subTest(approved=approved), tempfile.TemporaryDirectory(prefix="gamefixkit-safety-") as directory, \
                 mock.patch.dict(os.environ, {"GAMEFIX_HOME": directory}), \
                 mock.patch.object(core, "is_admin", return_value=True), \
                 mock.patch.object(core, "get_system_proxy", return_value={}):
                executor = repair.Executor(assume_yes=True, network_reset_ok=True,
                                           logger=logging.getLogger("repair-safety"))
                events = []

                def confirm(prompt, **kwargs):
                    self.assertIn("不可完全回滚", prompt)
                    self.assertFalse(kwargs.get("assume_yes", False))
                    events.append("confirm")
                    return approved

                def run(cmd, **kwargs):
                    self.assertEqual(events[0], "confirm")
                    self.assertTrue(executor.store.list(), "network command preceded backup")
                    events.append(list(cmd))
                    return core.CommandResult(list(cmd), 0, "mock catalog", "")

                try:
                    with mock.patch.object(core, "confirm", side_effect=confirm) as ask, \
                         mock.patch.object(core, "run", side_effect=run):
                        if approved:
                            result = executor.repair("net-reset", {"findings": []})
                            self.assertTrue(result.ok)
                            self.assertEqual(events[1:], [
                                ["netsh.exe", "winsock", "show", "catalog"],
                                ["netsh.exe", "winsock", "reset"],
                                ["netsh.exe", "int", "ip", "reset"],
                            ])
                        else:
                            with self.assertRaisesRegex(repair.RepairAborted, "二次确认"):
                                executor.repair("net-reset", {"findings": []})
                            self.assertEqual(events, ["confirm"])
                            self.assertEqual(executor.store.list(), [])
                        ask.assert_called_once()
                finally:
                    executor.store.close()

    def test_network_reset_dry_run_neither_prompts_nor_executes(self):
        with tempfile.TemporaryDirectory(prefix="gamefixkit-safety-") as directory:
            home = Path(directory) / "absent"
            with mock.patch.dict(os.environ, {"GAMEFIX_HOME": str(home)}), \
                 mock.patch.object(core, "is_admin", return_value=False), \
                 mock.patch.object(core, "get_system_proxy", return_value={}), \
                 mock.patch.object(core, "confirm", side_effect=AssertionError("dry-run prompted")), \
                 mock.patch.object(core, "run", side_effect=AssertionError("dry-run executed")):
                result = repair.Executor(dry_run=True).repair("net-reset", {"findings": []})
                self.assertTrue(result.ok)
                self.assertFalse(home.exists())

    def test_network_reset_interactive_path_requires_both_confirmations(self):
        with tempfile.TemporaryDirectory(prefix="gamefixkit-safety-") as directory, \
             mock.patch.dict(os.environ, {"GAMEFIX_HOME": directory}), \
             mock.patch.object(core, "is_admin", return_value=True), \
             mock.patch.object(core, "get_system_proxy", return_value={}), \
             mock.patch.object(core, "confirm", side_effect=[True, False]) as confirm, \
             mock.patch.object(core, "run", side_effect=AssertionError("partly confirmed reset executed")):
            executor = repair.Executor(network_reset_ok=True, logger=logging.getLogger("repair-safety"))
            try:
                with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(repair.RepairAborted):
                    executor.repair("net-reset", {"findings": []})
                self.assertEqual(confirm.call_count, 2)
                self.assertEqual(executor.store.list(), [])
            finally:
                executor.store.close()

    def test_network_reset_still_requires_elevation(self):
        with tempfile.TemporaryDirectory(prefix="gamefixkit-safety-") as directory, \
             mock.patch.dict(os.environ, {"GAMEFIX_HOME": directory}), \
             mock.patch.object(core, "is_admin", return_value=False), \
             mock.patch.object(core, "get_system_proxy", return_value={}), \
             mock.patch.object(core, "confirm", side_effect=AssertionError("unelevated reset prompted")), \
             mock.patch.object(core, "run", side_effect=AssertionError("unelevated reset executed")):
            executor = repair.Executor(assume_yes=True, network_reset_ok=True, logger=logging.getLogger("repair-safety"))
            try:
                with self.assertRaises(repair.NeedElevation):
                    executor.repair("net-reset", {"findings": []})
                self.assertEqual(executor.store.list(), [])
            finally:
                executor.store.close()

    def test_hosts_bytes_backup_and_rollback_are_exact(self):
        originals = [
            b"# comment \xd6\xd0\xce\xc4\r\n127.0.0.1 localhost\r\n203.0.113.1 game.example # \xff\r\n10.0.0.2 blocked.example",
            "# 中文注释\n::1 localhost\n203.0.113.1 game.example\n".encode("utf-8"),
        ]
        for original in originals:
            with self.subTest(original=original), tempfile.TemporaryDirectory(prefix="gamefixkit-hosts-") as directory:
                home = Path(directory)
                windows = home / "fakeWindows"
                hosts = windows / "System32/drivers/etc/hosts"
                hosts.parent.mkdir(parents=True)
                hosts.write_bytes(original)
                with mock.patch.dict(os.environ, {"GAMEFIX_HOME": directory, "SystemRoot": str(windows)}), \
                     mock.patch.object(core, "is_admin", return_value=True), \
                     mock.patch.object(core, "get_system_proxy", return_value={}), \
                     mock.patch.object(core, "run", side_effect=AssertionError("hosts repair executed a command")):
                    executor = repair.Executor(assume_yes=True, logger=logging.getLogger("repair-safety"))
                    write_bytes = Path.write_bytes

                    def recorded_write(path, value):
                        if path == hosts:
                            records = executor.store.list()
                            self.assertTrue(records, "target hosts write preceded backup record")
                            self.assertEqual(Path(records[0]["before"]["backup"]).read_bytes(), original)
                        return write_bytes(path, value)

                    try:
                        with mock.patch.object(Path, "write_bytes", recorded_write):
                            result = executor.repair("hosts-restore", {"findings": []})
                        self.assertTrue(result.ok)
                        expected = b"".join((b"# [GameFixKit disabled] " if b"game.example" in line or b"blocked.example" in line else b"") + line
                                            for line in original.splitlines(keepends=True))
                        self.assertEqual(hosts.read_bytes(), expected)
                        record = executor.store.get(result.operation_ids[0])
                        self.assertEqual(Path(record["before"]["backup"]).read_bytes(), original)
                        with contextlib.redirect_stdout(io.StringIO()):
                            self.assertEqual(repair.rollback(op_id=record["id"], logger=logging.getLogger("repair-safety")), 0)
                        self.assertEqual(hosts.read_bytes(), original)
                    finally:
                        executor.store.close()

    def test_hosts_utf16_utf32_bom_aborts_without_backup_or_modification(self):
        for encoding in ("utf-16", "utf-16-be", "utf-32", "utf-32-be"):
            original = "203.0.113.1 game.example\r\n".encode(encoding)
            if encoding.endswith("-be"):
                original = (b"\xfe\xff" if encoding == "utf-16-be" else b"\0\0\xfe\xff") + original
            with self.subTest(encoding=encoding), tempfile.TemporaryDirectory(prefix="gamefixkit-hosts-") as directory:
                home = Path(directory)
                windows = home / "fakeWindows"
                hosts = windows / "System32/drivers/etc/hosts"
                hosts.parent.mkdir(parents=True)
                hosts.write_bytes(original)
                with mock.patch.dict(os.environ, {"GAMEFIX_HOME": directory, "SystemRoot": str(windows)}), \
                     mock.patch.object(core, "is_admin", return_value=True), \
                     mock.patch.object(core, "get_system_proxy", return_value={}), \
                     mock.patch.object(core, "run", side_effect=AssertionError("unsupported hosts executed a command")):
                    executor = repair.Executor(assume_yes=True, logger=logging.getLogger("repair-safety"))
                    try:
                        with self.assertRaises(repair.RepairAborted):
                            executor.repair("hosts-restore", {"findings": []})
                        self.assertEqual(hosts.read_bytes(), original)
                        self.assertEqual(executor.store.list(), [])
                        self.assertFalse((home / "backups").exists())
                    finally:
                        executor.store.close()


if __name__ == "__main__":
    unittest.main()
