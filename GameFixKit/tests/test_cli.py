"""CLI 集成测试：全部只读或用 --dry-run（不修改系统）。"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from gamefixkit import catalog, core

PROJECT = Path(__file__).resolve().parent.parent


def _run(*args, home: Path, timeout=180):
    env = dict(os.environ, GAMEFIX_HOME=str(home), PYTHONUTF8="1")
    return subprocess.run([sys.executable, "-m", "gamefixkit", *args], cwd=str(PROJECT), env=env,
                          capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=timeout)


class CliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = Path(tempfile.mkdtemp(prefix="gamefixkit-cli-"))

    def test_version(self):
        res = _run("--version", home=self.home)
        self.assertEqual(res.returncode, 0)
        self.assertIn(catalog.APP_VERSION, res.stdout)

    def test_scan_json(self):
        res = _run("scan", "--json", home=self.home)
        self.assertEqual(res.returncode, 0, res.stderr[-800:])
        data = json.loads(res.stdout)
        self.assertEqual(data["app"]["name"], catalog.APP_NAME)
        self.assertIn("system", data)
        self.assertGreaterEqual(len(data["findings"]), 5)
        self.assertIsInstance(data["games"], list)

    def test_plan_json(self):
        res = _run("plan", "--json", home=self.home)
        self.assertEqual(res.returncode, 0, res.stderr[-800:])
        data = json.loads(res.stdout)
        self.assertIn("vcredist", data)
        self.assertIn("net-reset", data)
        self.assertTrue(data["net-reset"]["requires_reboot"])

    def test_games_json(self):
        res = _run("games", "--json", home=self.home)
        self.assertEqual(res.returncode, 0, res.stderr[-800:])
        games = json.loads(res.stdout)
        self.assertIsInstance(games, list)
        for g in games:
            self.assertIn("name", g)
            self.assertIn("store", g)

    def test_repair_dry_run_no_write(self):
        before = core.reg_read(catalog.INTERNET_SETTINGS, "ProxyEnable")
        db = self.home / "backup.db"
        existed = db.exists()
        res = _run("repair", "proxy-reset", "--dry-run", "--yes", home=self.home)
        self.assertEqual(res.returncode, 0, res.stderr[-800:])
        self.assertIn("[dry-run]", res.stdout + res.stderr)
        self.assertEqual(core.reg_read(catalog.INTERNET_SETTINGS, "ProxyEnable"), before)
        self.assertEqual(db.exists(), existed, "dry-run 不应创建备份库")

    def test_repair_unknown_id(self):
        res = _run("repair", "no-such-repair", "--dry-run", "--yes", home=self.home)
        self.assertNotEqual(res.returncode, 0)

    def test_net_reset_dry_run_with_flag(self):
        res = _run("repair", "net-reset", "--dry-run", "--yes",
                   "--i-understand-network-reset", home=self.home)
        self.assertEqual(res.returncode, 0, res.stderr[-800:])
        self.assertIn("[dry-run]", res.stdout + res.stderr)

    def test_rollback_list_empty(self):
        res = _run("rollback", "--list", home=self.home)
        self.assertEqual(res.returncode, 0, res.stderr[-500:])

    def test_selftest_quiet(self):
        res = _run("selftest", "--quiet", home=self.home)
        self.assertEqual(res.returncode, 0, (res.stdout + res.stderr)[-1500:])

    def test_gui_smoke(self):
        res = _run("gui", "--smoke", home=self.home, timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr[-800:])


if __name__ == "__main__":
    unittest.main()
