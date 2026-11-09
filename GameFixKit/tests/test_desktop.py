"""Desktop copies use temporary fixture paths and a fake registry only."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from gamefixkit import core, desktop


class DesktopTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="gamefixkit-desktop-")
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        env = mock.patch.dict(os.environ, {"GAMEFIX_HOME": str(self.home),
                                          "APPDATA": str(self.home / "protected-roaming"),
                                          "LOCALAPPDATA": str(self.home / "protected-local")})
        env.start()
        self.addCleanup(env.stop)
        self.source = self.home / "original"
        self.source.mkdir()
        (self.source / "folder").mkdir()
        (self.source / "folder/a.txt").write_bytes(b"original payload")
        (self.source / "empty.txt").write_bytes(b"")
        self.target = self.home / "new-desktop"
        self.registry = {path: (str(self.source), typ) for path, typ in zip(
            desktop.REGISTRY_PATHS, (core.winreg.REG_EXPAND_SZ, core.winreg.REG_SZ))}
        read = mock.patch.object(core, "reg_read_raw", side_effect=lambda path, name: self.registry.get(path))
        write = mock.patch.object(core, "reg_write", side_effect=self.write)
        read.start()
        write.start()
        self.addCleanup(read.stop)
        self.addCleanup(write.stop)

    def write(self, path, name, value, typ, **kwargs):
        self.assertEqual(name, "Desktop")
        self.registry[path] = (value, typ)

    def snap(self):
        return desktop.snapshot(destination=str(self.target))

    def test_copy_verify_and_exact_configuration_rollback_preserves_source(self):
        original = dict(self.registry)
        before = self.snap()
        json.dumps(before)
        self.assertFalse(self.target.exists())
        desktop.apply(before)
        self.assertEqual((self.target / "folder/a.txt").read_bytes(), b"original payload")
        self.assertEqual((self.source / "folder/a.txt").read_bytes(), b"original payload")
        for path, (_, typ) in original.items():
            self.assertEqual(self.registry[path], (str(self.target), typ))
        desktop.restore(before)
        self.assertEqual(self.registry, original)
        self.assertFalse(self.target.exists())
        desktop.restore(before)

    def test_dry_run_does_not_query_registry_or_create_target(self):
        with mock.patch.object(core, "reg_read_raw", side_effect=AssertionError("dry run read registry")), \
             mock.patch.object(Path, "mkdir", side_effect=AssertionError("dry run created directory")):
            desktop.apply({}, dry_run=True)
            desktop.restore({}, dry_run=True)

    def test_reject_existing_target_related_paths_and_inconsistent_registry(self):
        self.target.mkdir()
        with self.assertRaises(ValueError):
            self.snap()
        self.target.rmdir()
        for target in (self.source, self.source / "nested", self.source.parent, Path(r"\\server\share\desktop")):
            with self.subTest(target=str(target)), self.assertRaises(ValueError):
                desktop.snapshot(destination=str(target))
        self.registry[desktop.REGISTRY_PATHS[1]] = (str(self.home), core.winreg.REG_SZ)
        with self.assertRaises(ValueError):
            self.snap()

    def test_reject_source_change_before_apply_without_creating_destination(self):
        before = self.snap()
        (self.source / "empty.txt").write_text("changed", encoding="utf-8")
        with self.assertRaises(RuntimeError):
            desktop.apply(before)
        self.assertFalse(self.target.exists())

    def test_target_changes_or_new_files_prevent_cleanup(self):
        for change in ("edit", "new"):
            with self.subTest(change=change):
                before = self.snap()
                desktop.apply(before)
                if change == "edit":
                    (self.target / "empty.txt").write_bytes(b"user edit")
                else:
                    (self.target / "user.txt").write_bytes(b"user data")
                with self.assertRaises(RuntimeError):
                    desktop.restore(before)
                self.assertTrue(self.target.exists())
                if change == "edit":
                    (self.target / "empty.txt").write_bytes(b"")
                else:
                    (self.target / "user.txt").unlink()
                desktop.restore(before)

    def test_altered_marker_is_not_accepted_as_ownership(self):
        before = self.snap()
        desktop.apply(before)
        marker = desktop._marker(before, self.target)
        original = marker.read_bytes()
        record = json.loads(original)
        record["payload"]["stage"] = "restoring"
        marker.write_text(json.dumps(record), encoding="utf-8")
        with self.assertRaises(RuntimeError):
            desktop.restore(before)
        self.assertTrue((self.target / "empty.txt").exists())
        marker.write_bytes(original)
        desktop.restore(before)

    def test_partial_registry_failure_can_be_rolled_back(self):
        before = self.snap()
        count = 0

        def fail_second(path, name, value, typ, **kwargs):
            nonlocal count
            count += 1
            if count == 2:
                raise PermissionError("fixture denied")
            self.write(path, name, value, typ)

        with mock.patch.object(core, "reg_write", side_effect=fail_second), self.assertRaises(PermissionError):
            desktop.apply(before)
        desktop.restore(before)
        self.assertFalse(self.target.exists())
        self.assertTrue(all(value[0] == str(self.source) for value in self.registry.values()))

    def test_partial_copy_failure_preserves_source_and_allows_owned_cleanup(self):
        before = self.snap()
        original_open = Path.open

        def fail_source(path, *args, **kwargs):
            if path == self.source / "folder/a.txt" and args and args[0] == "rb":
                raise OSError("fixture source read failure")
            return original_open(path, *args, **kwargs)

        # Validation hashes the source first, so fail only after the ownership marker exists.
        def conditional(path, *args, **kwargs):
            if self.target.exists():
                return fail_source(path, *args, **kwargs)
            return original_open(path, *args, **kwargs)

        with mock.patch.object(Path, "open", conditional), self.assertRaises(OSError):
            desktop.apply(before)
        desktop.restore(before)
        self.assertFalse(self.target.exists())
        self.assertEqual((self.source / "folder/a.txt").read_bytes(), b"original payload")

    def test_reparse_points_and_entry_limits_are_rejected(self):
        info = mock.Mock(st_mode=0o100644, st_file_attributes=0x400)
        with mock.patch.object(Path, "lstat", return_value=info), self.assertRaises(ValueError):
            desktop._plain(self.source)
        with mock.patch.object(desktop, "MAX_ENTRIES", 1), self.assertRaises(ValueError):
            self.snap()

    def test_external_registry_change_preserves_target_files(self):
        before = self.snap()
        desktop.apply(before)
        self.registry[desktop.REGISTRY_PATHS[0]] = (str(self.home / "external"), core.winreg.REG_SZ)
        with self.assertRaises(RuntimeError):
            desktop.restore(before)
        self.assertTrue((self.target / "folder/a.txt").exists())

    def test_changed_file_after_preflight_is_not_deleted(self):
        before = self.snap()
        desktop.apply(before)
        original = desktop._write_registry

        def change_after_registry(*args, **kwargs):
            original(*args, **kwargs)
            (self.target / "empty.txt").write_bytes(b"late user edit")

        with mock.patch.object(desktop, "_write_registry", side_effect=change_after_registry), self.assertRaises(RuntimeError):
            desktop.restore(before)
        self.assertEqual((self.target / "empty.txt").read_bytes(), b"late user edit")

    def test_interrupted_cleanup_can_retry_with_missing_owned_files(self):
        before = self.snap()
        desktop.apply(before)
        original = desktop._remove_file
        count = 0

        def fail_second(path, entry):
            nonlocal count
            count += 1
            if count == 2:
                raise PermissionError("fixture file in use")
            original(path, entry)

        with mock.patch.object(desktop, "_remove_file", side_effect=fail_second), self.assertRaises(PermissionError):
            desktop.restore(before)
        desktop.restore(before)
        self.assertFalse(self.target.exists())

    def test_orphan_pending_journal_stops_cleanup(self):
        before = self.snap()
        desktop.apply(before)
        desktop._marker(before, self.target).with_suffix(".pending").write_bytes(b"unknown interrupted record")
        with self.assertRaises(RuntimeError):
            desktop.restore(before)
        self.assertTrue((self.target / "folder/a.txt").exists())

    def test_oversized_marker_is_rejected_before_parsing(self):
        before = self.snap()
        desktop.apply(before)
        with mock.patch.object(desktop, "MAX_JOURNAL", 1), self.assertRaises(ValueError):
            desktop.restore(before)
        self.assertTrue(self.target.exists())

    @unittest.skipUnless(os.name == "nt", "NTFS stream enumeration is Windows-specific")
    def test_alternate_data_stream_is_rejected_without_losing_zone_marker(self):
        for path in (self.source / "empty.txt", self.source / "folder"):
            with self.subTest(path=path):
                stream = Path(str(path) + ":Zone.Identifier")
                stream.write_text("[ZoneTransfer]\nZoneId=3\n", encoding="utf-8")
                with self.assertRaises(ValueError):
                    self.snap()
                self.assertIn("ZoneId=3", stream.read_text(encoding="utf-8"))
                self.assertFalse(self.target.exists())
                stream.unlink()

    def test_encrypted_and_offline_shapes_are_rejected(self):
        for attribute in (0x4000, 0x1000, 0x40000, 0x400000):
            info = mock.Mock(st_mode=0o100644, st_file_attributes=attribute)
            with mock.patch.object(Path, "lstat", return_value=info), self.assertRaises(ValueError):
                desktop._plain(self.source)
