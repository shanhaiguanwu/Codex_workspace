"""游戏专项入口的只读契约。"""

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gamefixkit import cli


class GameCliTests(unittest.TestCase):
    def test_directory_json_and_no_runtime_home(self):
        with tempfile.TemporaryDirectory(prefix="gamefixkit-game-cli-") as directory:
            root = Path(directory)
            home = root / "home"
            output = io.StringIO()
            with mock.patch.dict(os.environ, {"GAMEFIX_HOME": str(home)}), contextlib.redirect_stdout(output):
                rc = cli.main(["game-check", str(root), "--store", "Steam", "--json"])
            self.assertEqual(rc, 0)
            report = json.loads(output.getvalue())
            self.assertTrue(report["exists"])
            self.assertIn("Steam", report["guidance"])
            self.assertEqual(report["executables"], [])
            self.assertFalse(home.exists())

    def test_missing_game_directory_is_not_success(self):
        with tempfile.TemporaryDirectory(prefix="gamefixkit-game-cli-") as directory:
            with contextlib.redirect_stdout(io.StringIO()) as output:
                rc = cli.main(["game-check", str(Path(directory) / "missing"), "--json"])
            self.assertEqual(rc, 1)
            self.assertEqual(json.loads(output.getvalue())["status"], "warn")
