import contextlib
import io
import json
import logging
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from gamefixkit import core, preferences, repair


class ResultPreferencesTests(unittest.TestCase):
    def setUp(self):
        self.directory = self.enterContext(tempfile.TemporaryDirectory(prefix="gamefixkit-preferences-test-"))
        self.home = Path(self.directory) / "home"
        self.enterContext(patch.dict(os.environ, {"GAMEFIX_HOME": str(self.home), "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"}))
        self.enterContext(patch.object(core, "get_logger", return_value=logging.getLogger("tests.preferences")))

    def values(self, **changes):
        return {**preferences.DEFAULTS, "filename": "显卡_full_data.jsonl", "filter": "AI 推荐",
                "include_hidden": True, "sort_by": "价格", "sort_order": "升序", **changes}

    def test_missing_and_dry_run_preferences_do_not_create_home(self):
        self.assertEqual(preferences.load(), preferences.DEFAULTS)
        self.assertEqual(preferences.save(self.values(), dry_run=True), 0)
        self.assertFalse(self.home.exists())

    def test_state_survives_new_python_process_and_unchanged_values_do_not_add_records(self):
        values = self.values()
        op_id = preferences.save(values)
        self.assertGreater(op_id, 0)
        self.assertEqual(preferences.save(values), 0)
        result = subprocess.run([sys.executable, "-c", "import json; from gamefixkit import preferences; print(json.dumps(preferences.load()))"],
                                capture_output=True, text=True, encoding="utf-8", timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), values)
        store = core.BackupStore(read_only=True)
        try:
            self.assertEqual(len(store.list()), 1)
            row = store.get(op_id)
            self.assertEqual(row["before"], preferences.DEFAULTS)
            self.assertEqual(row["after"], values)
        finally:
            store.close()

    def test_preferences_are_recorded_before_becoming_visible_and_failure_keeps_old_state(self):
        preferences.save(self.values())
        with patch.object(repair.Executor, "_record", side_effect=sqlite3.OperationalError("fixture failure")):
            with self.assertRaises(sqlite3.OperationalError):
                preferences.save(self.values(sort_order="降序"))
        self.assertEqual(preferences.load(), self.values())

    def test_rollback_is_dry_run_safe_and_restores_each_previous_state_in_order(self):
        first = preferences.save(self.values())
        second = preferences.save(self.values(sort_order="降序"))
        snapshot = core.backup_db_path(create=False).read_bytes()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(repair.rollback(op_id=second, dry_run=True), 0)
            self.assertEqual(core.backup_db_path(create=False).read_bytes(), snapshot)
            self.assertEqual(preferences.load(), self.values(sort_order="降序"))
            self.assertEqual(repair.rollback(op_id=first), 1)
            self.assertEqual(repair.rollback(op_id=second), 0)
            self.assertEqual(preferences.load(), self.values())
            self.assertEqual(repair.rollback(op_id=first), 0)
        self.assertEqual(preferences.load(), preferences.DEFAULTS)

    def test_invalid_fields_and_corrupt_stored_values_are_rejected(self):
        for changes in ({"filename": "../bad.jsonl"}, {"filename": "x" * 256 + ".jsonl"},
                        {"include_hidden": 1}, {"filter": "unknown"}, {"sort_by": None}, {"api_key": "secret"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                preferences.save(self.values(**changes))
        self.assertFalse(self.home.exists())
        store = core.BackupStore()
        try:
            store.add("market_preferences", "results", after={"filename": "../bad.jsonl"})
        finally:
            store.close()
        with self.assertRaises(ValueError):
            preferences.load()

    def test_locked_store_fails_without_losing_the_previous_preferences(self):
        preferences.save(self.values())
        store = core.BackupStore()
        try:
            store._conn.execute("BEGIN EXCLUSIVE")
            with self.assertRaises(sqlite3.OperationalError):
                preferences.save(self.values(sort_order="降序"))
        finally:
            store.close()
        self.assertEqual(preferences.load(), self.values())
