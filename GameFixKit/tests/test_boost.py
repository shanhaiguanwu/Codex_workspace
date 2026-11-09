"""GameBoost 套餐：只改已有 DWORD、每项先备份、可逐条回滚，且与 .bat 保持安全差异。"""

import contextlib
import io
import logging
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from gamefixkit import boost, core, repair, settings


BALANCED = "381b4222-f694-41f0-9685-ff5bb260df2e"


class BoostTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="gamefixkit-boost-")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / "home"
        env = mock.patch.dict(os.environ, {"GAMEFIX_HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)
        admin = mock.patch.object(core, "is_admin", return_value=True)
        admin.start()
        self.addCleanup(admin.stop)
        self.log = logging.Logger("boost-test")
        self.log.addHandler(logging.NullHandler())

    def executor(self, *, dry_run=False):
        with mock.patch.object(core, "get_system_proxy", return_value={}):
            executor = repair.Executor(assume_yes=True, dry_run=dry_run, logger=self.log)
        if executor.store is not None:
            self.addCleanup(executor.store.close)
        return executor

    @staticmethod
    def differing_registry():
        return {(t.path, t.name): (1 if t.value == 0 else 0, core.winreg.REG_DWORD)
                for t in boost.BOOST_TARGETS}

    @staticmethod
    def read_from(registry, scheme=BALANCED):
        def read(path, name, *args):
            if (path, name) == (boost.POWER_SCHEMES, boost.POWER_VALUE):
                return (scheme, core.winreg.REG_SZ)
            return registry.get((path, name))
        return read

    @staticmethod
    def snapshot_from(registry):
        def snapshot(path, names=None, view=None):
            return {"path": path, "names": list(names or []), "view": core.VIEW_64,
                    "values": {n: ({"value": core._jsonable(registry[(path, n)][0]), "type": registry[(path, n)][1]}
                                    if (path, n) in registry else None) for n in (names or [])}}
        return snapshot

    @staticmethod
    def power_run(initial=BALANCED):
        state = {"active": initial}

        def run(cmd, **kwargs):
            if cmd[1] == "/getactivescheme":
                return core.CommandResult(cmd, 0, f"电源方案 GUID: {state['active']} (自定义名称)")
            if cmd[1] == "/setactive":
                if kwargs.get("dry_run"):
                    return core.CommandResult(cmd, 0, dry_run=True)
                state["active"] = cmd[2]
                return core.CommandResult(cmd, 0)
            raise AssertionError(f"unexpected command: {cmd}")
        return run, state

    # ------------------------------------------------------------ 静态约定

    def test_plan_and_targets_are_whitelisted_and_never_scripted(self):
        plan = repair.PLANS["game-boost"]
        self.assertTrue(plan.requires_admin)
        self.assertTrue(plan.requires_reboot)
        self.assertEqual(plan.risk.split("：")[0], "中")
        self.assertIn("还原点", plan.risk)
        self.assertEqual([t.rule for t in boost.BOOST_TARGETS],
                         ["gamemodeon", "gamedvr", "appcapture", "hags"])
        for target in boost.BOOST_TARGETS:
            with self.subTest(target=target.rule):
                self.assertIsInstance(target.value, int)
                self.assertNotIsInstance(target.value, bool)
                self.assertEqual(target.path.startswith("HKLM\\"), target.machine)
                self.assertEqual(target.requires_reboot, target.rule == "hags")
        self.assertEqual(repair.normalize_repair_id("boost"), "game-boost")
        self.assertEqual(repair.normalize_repair_id("gameboost"), "game-boost")

    def test_game_mode_direction_is_exclusive_with_the_opposite_preference(self):
        on = next(t for t in boost.BOOST_TARGETS if t.rule == "gamemodeon")
        off = settings.REPAIR_SETTINGS["setting-gamemodoff"]
        self.assertEqual((on.path, on.name, on.value), (off.path, off.name, 1))
        self.assertEqual((off.path, off.name, off.value), (on.path, on.name, 0))
        self.assertIn("相反", on.consequence)
        self.assertIn("相反", off.consequence)

    def test_concrete_steps_list_pending_targets_and_power(self):
        report = {"findings": [{"code": "game-boost", "evidence": {
            "targets": [{"title": "开启 Windows 游戏模式", "pending": True},
                        {"title": "开启硬件加速 GPU 计划（HAGS）", "pending": False}],
            "power_pending": True,
        }}]}
        steps = repair.concrete_steps("game-boost", report)
        pending_line = next(s for s in steps if "待调整" in s)
        self.assertIn("开启 Windows 游戏模式", pending_line)
        self.assertNotIn("HAGS", pending_line)
        self.assertTrue(any("HAGS" in s for s in steps))
        self.assertTrue(any("电源方案" in s for s in steps))
        skipped = repair.concrete_steps("game-boost", {"findings": [{"code": "game-boost", "evidence": {
            "targets": [{"title": "开启 Windows 游戏模式", "supported": False, "pending": False}],
            "power_pending": False,
        }}]})
        self.assertTrue(any("将跳过（不创建）" in s and "开启 Windows 游戏模式" in s for s in skipped))

    # ------------------------------------------------------------ 只读检测

    def test_detection_is_information_and_only_offers_an_entry_when_pending(self):
        for pending, expected in ((True, "game-boost"), (False, None)):
            registry = self.differing_registry()
            if not pending:
                registry = {(t.path, t.name): (t.value, core.winreg.REG_DWORD) for t in boost.BOOST_TARGETS}
            scheme = BALANCED if pending else settings.HIGH_PERFORMANCE_GUID
            with self.subTest(pending=pending), \
                 mock.patch.object(core, "reg_read_raw", side_effect=self.read_from(registry, scheme)):
                findings = boost.detect_boost()
            self.assertEqual(len(findings), 1)
            row = findings[0]
            self.assertEqual((row.code, row.category, row.status), ("game-boost", "游戏加速", "info"))
            self.assertEqual(row.repair_id, expected)
            self.assertIn("不是故障", row.detail)
            self.assertEqual(len(row.evidence["targets"]), len(boost.BOOST_TARGETS))

    def test_missing_or_wrong_type_targets_are_reported_but_never_promised(self):
        registry = {(t.path, t.name): (t.value, core.winreg.REG_DWORD) for t in boost.BOOST_TARGETS}
        registry[(boost.BOOST_TARGETS[0].path, boost.BOOST_TARGETS[0].name)] = None
        registry[(boost.BOOST_TARGETS[1].path, boost.BOOST_TARGETS[1].name)] = ("0", core.winreg.REG_SZ)
        with mock.patch.object(core, "reg_read_raw", side_effect=self.read_from(registry, BALANCED)):
            state = boost.read_state()
            findings = boost.detect_boost()
        unsupported = [t for t in state["targets"] if not t["supported"]]
        self.assertEqual({t["rule"] for t in unsupported}, {"gamemodeon", "gamedvr"})
        self.assertFalse(any(t["pending"] for t in unsupported))
        self.assertTrue(state["power_pending"])
        self.assertIn("未读到受支持的 DWORD", findings[0].detail)
        self.assertNotIn("均已是目标值", findings[0].detail)

    # ------------------------------------------------------------ dry-run

    def test_dry_run_previews_power_and_all_four_targets_without_any_write(self):
        registry = self.differing_registry()
        executor = self.executor(dry_run=True)
        run, state = self.power_run()
        with mock.patch.object(core, "reg_read_raw", side_effect=self.read_from(registry)), \
             mock.patch.object(core, "registry_snapshot", side_effect=self.snapshot_from(registry)), \
             mock.patch.object(core, "run", side_effect=run) as calls, \
             mock.patch.object(core, "BackupStore", side_effect=AssertionError("dry-run opened database")), \
             mock.patch.object(core.winreg, "CreateKeyEx", side_effect=AssertionError("dry-run wrote registry")), \
             mock.patch.object(core, "download", side_effect=AssertionError("dry-run downloaded")):
            result = executor.repair("game-boost", {"findings": []})
        self.assertTrue(result.ok, result.failed)
        self.assertEqual(len(result.executed), 1 + len(boost.BOOST_TARGETS))
        self.assertEqual(result.operation_ids, [])
        self.assertFalse(self.home.exists())
        self.assertEqual(state["active"], BALANCED)
        self.assertTrue(calls.call_args.kwargs["dry_run"])
        self.assertEqual(registry, self.differing_registry())

    # ------------------------------------------------------------ 正常路径 + 回滚

    def test_records_before_each_write_and_rolls_back_value_type_and_power(self):
        registry = self.differing_registry()
        original = dict(registry)
        executor = self.executor()
        run, state = self.power_run()
        writes = []

        def write(path, name, value, typ, *args, **kwargs):
            self.assertFalse(kwargs.get("dry_run", False))
            operation = executor.store.get(executor.result.operation_ids[-1])
            self.assertEqual(operation["before"]["values"][name],
                             {"value": core._jsonable(original[(path, name)][0]), "type": original[(path, name)][1]})
            writes.append((path, name, value, typ))
            registry[(path, name)] = (value, typ)

        def restore(snapshot, *args, **kwargs):
            for name, entry in snapshot["values"].items():
                if entry is None:
                    registry.pop((snapshot["path"], name), None)
                else:
                    registry[(snapshot["path"], name)] = (core._unjsonable(entry["value"]), entry["type"])
            return len(snapshot["values"])

        with mock.patch.object(core, "reg_read_raw", side_effect=self.read_from(registry)), \
             mock.patch.object(core, "registry_snapshot", side_effect=self.snapshot_from(registry)), \
             mock.patch.object(core, "registry_restore", side_effect=restore), \
             mock.patch.object(core, "reg_write", side_effect=write), \
             mock.patch.object(core, "run", side_effect=run), \
             contextlib.redirect_stdout(io.StringIO()):
            result = executor.repair("game-boost", {"findings": []})
            self.assertTrue(result.ok, result.failed)
            self.assertEqual(len(result.operation_ids), 1 + len(boost.BOOST_TARGETS))
            self.assertEqual(state["active"], settings.HIGH_PERFORMANCE_GUID)
            self.assertEqual(len(writes), len(boost.BOOST_TARGETS))
            self.assertEqual(registry, {(t.path, t.name): (t.value, core.winreg.REG_DWORD) for t in boost.BOOST_TARGETS})
            for op_id in reversed(result.operation_ids):
                self.assertEqual(repair.rollback(op_id=op_id, logger=self.log), 0)
        self.assertEqual(registry, original)
        self.assertEqual(state["active"], BALANCED)
        self.assertTrue(all(executor.store.get(op)["status"] == "rolled_back" for op in result.operation_ids))

    # ------------------------------------------------------------ 异常 / 边界

    def test_already_selected_everything_skips_without_backup(self):
        registry = {(t.path, t.name): (t.value, core.winreg.REG_DWORD) for t in boost.BOOST_TARGETS}
        executor = self.executor()
        run, _state = self.power_run(settings.HIGH_PERFORMANCE_GUID)
        with mock.patch.object(core, "reg_read_raw", side_effect=self.read_from(registry)), \
             mock.patch.object(core, "run", side_effect=run), \
             mock.patch.object(executor, "_record", side_effect=AssertionError("already selected recorded")), \
             mock.patch.object(core, "reg_write", side_effect=AssertionError("already selected written")):
            result = executor.repair("game-boost", {"findings": []})
        self.assertTrue(result.ok, result.failed)
        self.assertFalse(result.executed)
        self.assertEqual(len(result.skipped), 1 + len(boost.BOOST_TARGETS))
        self.assertEqual(result.operation_ids, [])

    def test_missing_or_wrong_type_is_skipped_not_created(self):
        registry = {}
        for i, target in enumerate(boost.BOOST_TARGETS):
            registry[(target.path, target.name)] = (
                None if i % 2 == 0 else (str(target.value), core.winreg.REG_SZ))
        expected = dict(registry)
        executor = self.executor()
        run, state = self.power_run()
        with mock.patch.object(core, "reg_read_raw", side_effect=self.read_from(registry)), \
             mock.patch.object(core, "run", side_effect=run), \
             mock.patch.object(core, "reg_write", side_effect=AssertionError("created or overwrote wrong type")), \
             mock.patch.object(core, "registry_snapshot", side_effect=AssertionError("unsupported value snapshotted")):
            result = executor.repair("game-boost", {"findings": []})
        self.assertTrue(result.ok, result.failed)
        self.assertEqual(len(result.skipped), len(boost.BOOST_TARGETS))
        self.assertEqual(len(result.operation_ids), 1)  # 只有电源方案
        self.assertEqual(state["active"], settings.HIGH_PERFORMANCE_GUID)
        self.assertEqual(registry, expected)

    def test_snapshot_mismatch_blocks_write_and_keeps_reason(self):
        registry = self.differing_registry()
        executor = self.executor()
        run, _state = self.power_run()
        empty = lambda path, names=None, view=None: {"path": path, "names": list(names or []),
                                                     "view": core.VIEW_64, "values": {}}
        with mock.patch.object(core, "reg_read_raw", side_effect=self.read_from(registry)), \
             mock.patch.object(core, "registry_snapshot", side_effect=empty), \
             mock.patch.object(core, "run", side_effect=run), \
             mock.patch.object(core, "reg_write", side_effect=AssertionError("unknown before state written")):
            result = executor.repair("game-boost", {"findings": []})
        self.assertFalse(result.ok)
        self.assertEqual(len(result.failed), len(boost.BOOST_TARGETS))
        self.assertTrue(all("请重新体检" in item for item in result.failed))
        self.assertEqual(len(result.operation_ids), 1)  # 仅电源方案被记录

    def test_one_write_failure_does_not_abort_remaining_targets_and_keeps_backup(self):
        registry = self.differing_registry()
        original = dict(registry)
        executor = self.executor()
        run, state = self.power_run()

        def write(path, name, value, typ, *args, **kwargs):
            if name == "HwSchMode":
                raise PermissionError("fixture denied")
            registry[(path, name)] = (value, typ)

        with mock.patch.object(core, "reg_read_raw", side_effect=self.read_from(registry)), \
             mock.patch.object(core, "registry_snapshot", side_effect=self.snapshot_from(registry)), \
             mock.patch.object(core, "reg_write", side_effect=write), \
             mock.patch.object(core, "run", side_effect=run):
            result = executor.repair("game-boost", {"findings": []})
        self.assertFalse(result.ok)
        self.assertEqual(len(result.executed), 1 + len(boost.BOOST_TARGETS) - 1)
        self.assertEqual(len(result.failed), 1)
        self.assertIn((boost.BOOST_TARGETS[3].path, "HwSchMode"), registry)
        self.assertIn("fixture denied", result.failed[0])
        self.assertEqual(len(result.operation_ids), 1 + len(boost.BOOST_TARGETS))
        hags = next(op for op in result.operation_ids
                    if executor.store.get(op)["kind"] == "registry"
                    and executor.store.get(op)["before"]["path"] == boost.BOOST_TARGETS[3].path)
        self.assertEqual(executor.store.get(hags)["before"]["values"]["HwSchMode"],
                         {"value": core._jsonable(original[(boost.BOOST_TARGETS[3].path, "HwSchMode")][0]),
                          "type": core.winreg.REG_DWORD})
        self.assertEqual(state["active"], settings.HIGH_PERFORMANCE_GUID)
        self.assertNotEqual(registry[(boost.BOOST_TARGETS[3].path, "HwSchMode")][0], 2)

    def test_power_failure_is_reported_but_registry_targets_still_run(self):
        registry = self.differing_registry()
        executor = self.executor()

        def run(cmd, **kwargs):
            if cmd[1] == "/getactivescheme":
                return core.CommandResult(cmd, 0, f"电源方案 GUID: {BALANCED}")
            return core.CommandResult(cmd, 1, "", "denied")

        with mock.patch.object(core, "reg_read_raw", side_effect=self.read_from(registry)), \
             mock.patch.object(core, "registry_snapshot", side_effect=self.snapshot_from(registry)), \
             mock.patch.object(core, "reg_write", side_effect=lambda p, n, v, t, *a, **k: registry.__setitem__((p, n), (v, t))), \
             mock.patch.object(core, "run", side_effect=run):
            result = executor.repair("game-boost", {"findings": []})
        self.assertFalse(result.ok)
        self.assertTrue(any("电源方案" in item for item in result.failed))
        self.assertEqual(len(result.executed), len(boost.BOOST_TARGETS))
        self.assertEqual(registry, {(t.path, t.name): (t.value, core.winreg.REG_DWORD) for t in boost.BOOST_TARGETS})
        self.assertIn("#1", result.failed[0])

    def test_unreadable_or_ambiguous_scheme_skips_switch_and_records_nothing(self):
        registry = self.differing_registry()
        for output, rc in (("", 1), ("unknown", 0), (f"{BALANCED} {BALANCED}", 0)):
            executor = self.executor()
            with self.subTest(output=output), \
                 mock.patch.object(core, "reg_read_raw", side_effect=self.read_from(registry)), \
                 mock.patch.object(core, "registry_snapshot", side_effect=self.snapshot_from(registry)), \
                 mock.patch.object(core, "run", return_value=core.CommandResult([], rc, output)), \
                 mock.patch.object(core, "reg_write", side_effect=lambda *a, **k: None):
                result = executor.repair("game-boost", {"findings": []})
            self.assertFalse(result.ok)
            self.assertTrue(any("电源方案" in item for item in result.failed))
            self.assertEqual(len(result.operation_ids), len(boost.BOOST_TARGETS))


if __name__ == "__main__":
    unittest.main()
