import copy
import io
import json
import os
import time
import tempfile
import threading
import tkinter as tk
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from gamefixkit import core, local_ai, market, preferences, shopping
from test_details import full_record
from test_media import WEBP_RGBA
from test_local_ai import result_fixture


def task_values():
    values = {key: default for key, _label, _kind, default in market.TASK_FIELDS}
    values["keyword_rules"] = ["4070 SUPER"]
    return values


class MarketValidationTests(unittest.TestCase):
    def test_notification_summary_reports_each_channel_without_backend_text(self):
        data = {'message': 'fixture secret', 'results': {
            'wecom': {'success': True, 'label': 'fixture secret', 'message': 'fixture secret'},
            'bark': {'success': False, 'message': 'fixture secret'}}}
        summary = market.notification_test_summary(data)
        self.assertIn('企业微信：成功', summary)
        self.assertIn('Bark：失败', summary)
        self.assertIn('测试未通过', summary)
        self.assertNotIn('secret', summary)
        self.assertIn('测试成功', market.notification_test_summary({'results': {'wecom': {'success': True}}}, 'wecom'))

    def test_notification_summary_rejects_empty_malformed_and_wrong_channel_results(self):
        for result in (None, [], {}, {'results': {}}, {'results': []},
                       {'results': {'bark': {'success': 'true'}}}, {'results': {'bark': None}},
                       {'results': {'fixture secret': {'success': True}}}):
            with self.subTest(result=result):
                summary = market.notification_test_summary(result)
                self.assertIn('测试未通过', summary)
                self.assertNotIn('secret', summary)
        self.assertIn('测试未通过', market.notification_test_summary({'results': {'bark': {'success': True}}}, 'wecom'))

    def test_partial_task_updates_keep_account_fields_required_by_upstream(self):
        for strategy, account in (("auto", None), ("fixed", "state/sample.json"), ("rotate", None)):
            task = {"account_strategy": strategy, "account_state_file": account}
            self.assertEqual(market.task_patch(task, {"enabled": True}), {**task, "enabled": True})
            self.assertEqual(market.task_patch(task, {"account_strategy": "auto", "account_state_file": None}),
                             {"account_strategy": "auto", "account_state_file": None})
        with self.assertRaises(ValueError):
            market.task_patch({"account_strategy": "fixed"}, {"enabled": True})

    def test_schedule_uses_server_time_and_handles_missing_disabled_and_due_tasks(self):
        now = datetime(2026, 11, 9, 12, tzinfo=timezone.utc)
        task = {"enabled": True, "cron": "*/5 * * * *", "next_run_at": (now + timedelta(days=1, seconds=65)).isoformat()}
        self.assertIn("1天 00:01:05", market.task_schedule(task, now))
        self.assertIn("即将执行", market.task_schedule({**task, "next_run_at": now.isoformat()}, now))
        self.assertEqual(market.task_schedule({**task, "enabled": False}, now), "已停用")
        self.assertEqual(market.task_schedule({**task, "cron": None}, now), "手动运行")
        for timestamp in (None, "invalid", [], "999999-01-01"):
            self.assertEqual(market.task_schedule({**task, "next_run_at": timestamp}, now), "等待调度")

    def test_generation_steps_are_validated_without_echoing_backend_errors(self):
        job = {"job_id": "demo", "status": "failed", "error": "fixture secret",
               "steps": [{"key": "llm", "label": "fixture secret", "status": "failed", "message": "fixture secret"}]}
        text = market.generation_summary(job)
        self.assertIn("调用 AI 生成标准：失败", text)
        self.assertNotIn("fixture secret", text)
        for changes in ({"job_id": ""}, {"status": []}, {"steps": {}}, {"steps": [None]},
                        {"steps": [{"key": "llm", "status": []}]}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                market.generation_summary({**job, **changes})

    def test_task_optimisation_matches_upstream_thresholds(self):
        for total, recommended, pages, published in ((0, 0, 4, "最新"), (80, 1, 4, "1天内"), (81, 0, 5, "最新")):
            values = market.task_optimisation({"total_items": total, "recommended_items": recommended})
            self.assertEqual(values, {"max_pages": pages, "new_publish_option": published,
                                      "free_shipping": True, "personal_only": True})
        for data in ({}, {"total_items": True, "recommended_items": 0}, {"total_items": 1, "recommended_items": -1}):
            with self.assertRaises(ValueError):
                market.task_optimisation(data)

    def test_region_resource_schema_is_checked(self):
        valid = {"北京": {"北京市": ["全市", "海淀区"]}}
        with patch("gamefixkit.market.Path.open", return_value=io.StringIO(json.dumps(valid))):
            self.assertEqual(market.load_region_tree(), valid)
        for data in ([], {}, {"北京": []}, {"北京": {"北京市": [1]}}):
            with self.subTest(data=data), patch("gamefixkit.market.Path.open", return_value=io.StringIO(json.dumps(data))):
                with self.assertRaises(ValueError):
                    market.load_region_tree()

    def test_task_validation_and_optional_values(self):
        data = market.task_payload(task_values())
        self.assertIsNone(data["cron"])
        self.assertIsNone(data["account_state_file"])
        for changes in ({"min_price": "NaN"}, {"max_price": "-1"},
                        {"min_price": "4000", "max_price": "3000"},
                        {"account_strategy": "fixed"}, {"max_pages": 0},
                        {"decision_mode": "ai", "description": ""}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                market.task_payload({**task_values(), **changes})

    def test_csv_formula_cells_are_literal(self):
        for text in ("=1+1", "  @SUM(A1)", "\t+cmd", "-1"):
            self.assertTrue(shopping.safe_csv_cell(text).startswith("'"))
        self.assertEqual(shopping.safe_csv_cell("RTX 4070 SUPER"), "RTX 4070 SUPER")


class MarketSetupTests(unittest.TestCase):
    def test_failed_tk_initialization_restores_backend_patches(self):
        original_market_request = market.request
        original_shopping_request = shopping.request
        original_askyesno = market.messagebox.askyesno
        case = MarketWindowTests("test_native_task_create_edit_start_stop_delete")
        result = unittest.TestResult()
        with patch.object(tk, "Tk", side_effect=tk.TclError("fixture init failure")):
            case.run(result)
        self.assertEqual(len(result.errors), 1)
        self.assertIn("fixture init failure", result.errors[0][1])
        self.assertIs(market.request, original_market_request)
        self.assertIs(shopping.request, original_shopping_request)
        self.assertIs(market.messagebox.askyesno, original_askyesno)


class MarketWindowTests(unittest.TestCase):
    def setUp(self):
        self.preference_home = self.enterContext(tempfile.TemporaryDirectory(prefix="gamefixkit-market-test-"))
        self.enterContext(patch.dict(os.environ, {"GAMEFIX_HOME": self.preference_home}))
        self.calls = []
        self.tasks = []
        self.dashboard = {
            "summary": {"running_tasks": 0, "enabled_tasks": 0, "result_files": 1,
                        "scanned_items": 21, "recommended_items": 3, "last_updated_at": "2026-11-09T08:30:00+08:00"},
            "task_summaries": [],
            "recent_activities": [{"task_name": "显卡监控", "status": "关键词推荐",
                                   "title": "RTX 4070 SUPER", "timestamp": None}],
        }
        self.settings = {"OPENAI_MODEL_NAME": "old-model", "OPENAI_BASE_URL": "https://example.invalid/v1"}
        self.account_records = {"sample": '{"cookies": []}'}
        self.backend_patches = [
            patch("gamefixkit.market.request", side_effect=self.api),
            patch("gamefixkit.shopping.request", side_effect=self.api),
            patch("gamefixkit.market.messagebox.askyesno", return_value=True),
        ]
        for backend_patch in self.backend_patches:
            self.enterContext(backend_patch)
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        self.errors = []
        self.root.report_callback_exception = lambda *args: self.errors.append(args)
        self.top = market.MonitorWindow(self.root)
        self.top.withdraw()
        self.window = self.top.panel
        self.wait()

    def wait(self):
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            self.root.update()
            if not self.window.busy and not self.window.results.busy:
                self.root.update()
                self.assertFalse(self.errors, self.errors)
                return
            time.sleep(.01)
        self.fail("UI request did not complete")

    def api(self, path, method="GET", payload=None, **_kwargs):
        self.calls.append((path, method, copy.deepcopy(payload)))
        if path == "/api/tasks" and method == "GET":
            return copy.deepcopy(self.tasks)
        if path == "/api/dashboard/summary" and method == "GET":
            data = copy.deepcopy(self.dashboard)
            data["summary"]["running_tasks"] = sum(bool(task.get("is_running")) for task in self.tasks)
            data["summary"]["enabled_tasks"] = sum(bool(task.get("enabled")) for task in self.tasks)
            data["task_summaries"] = [{"task_id": task["id"], "is_running": task.get("is_running", False)} for task in self.tasks]
            return data
        if path == "/api/tasks/" and method == "POST":
            self.tasks = [{**payload, "id": 0, "is_running": False}]
            return {"task": self.tasks[0]}
        if path == "/api/tasks/0" and method == "PATCH":
            self.tasks[0].update(payload)
            return {"task": self.tasks[0]}
        if path.startswith("/api/tasks/start/") or path.startswith("/api/tasks/stop/"):
            return {"message": "ok"}
        if path == "/api/tasks/0" and method == "DELETE":
            self.tasks = []
            return {"message": "ok"}
        if path == "/api/accounts" and method == "GET":
            return [{"name": name, "path": f"state/{name}.json"} for name in self.account_records]
        if path == "/api/accounts" and method == "POST":
            self.account_records[payload["name"]] = payload["content"]
            return {"message": "ok"}
        if path.startswith("/api/accounts/") and method == "GET":
            name = path.rsplit("/", 1)[1]
            return {"name": name, "content": self.account_records[name]}
        if path.startswith("/api/accounts/") and method == "PUT":
            self.account_records[path.rsplit("/", 1)[1]] = payload["content"]
            return {"message": "ok"}
        if path == "/api/login-state":
            return {"message": "ok"}
        if path == "/api/settings/status":
            return {"ai_configured": True, "login_state_file": {"exists": True}, "running_task_ids": [0]}
        if path == "/api/settings/ai":
            if method == "PUT":
                self.settings.update(payload)
            return dict(self.settings)
        if path.startswith("/api/logs/tail?"):
            return {"content": "fixture log", "next_offset": 1, "has_more": False, "new_pos": 11}
        if path.startswith("/api/logs?"):
            return {"new_content": "\nnew line", "new_pos": 20} if method == "GET" else {"message": "ok"}
        if path == "/api/prompts":
            return ["sample.txt"]
        if path == "/api/prompts/sample.txt":
            return {"content": "sample criteria"}
        if path == "/api/results/files":
            return {"files": [shopping.EXAMPLE]}
        if path.startswith("/api/results/files/") and method == "DELETE":
            return {"message": "ok"}
        if path.endswith("/insights"):
            return {"market_summary": {"sample_count": 21, "min_price": 2500}, "history_summary": {"unique_items": 30},
                    "daily_trend": [{"day": "2026-11-09", "avg_price": 3000}], "latest_snapshot_at": "2026-11-09"}
        if path.startswith("/api/results/") and "page=" in path:
            return {"total_items": 21, "items": [{"商品信息": {"商品ID": "123", "商品标题": "RTX 4070 SUPER",
                    "当前售价": "3000", "商品链接": "https://www.goofish.com/item?id=123"},
                    "ai_analysis": {"reason": "型号符合"}}]}
        if path.startswith("/api/results/") and path.endswith("/status"):
            return {"message": "ok"}
        raise AssertionError((path, method))

    def test_native_task_create_edit_start_stop_delete(self):
        self.assertEqual(len(self.window.tabs.tabs()), 9)
        self.window.save_task()
        self.wait()
        self.assertEqual(self.tasks[0]["keyword"], "RTX 4070 SUPER")
        self.window.task_table.selection_set("0")
        self.root.update()
        self.assertEqual(self.window.task_id, 0)
        self.window.task_form.inputs["max_price"].set("3500")
        self.window.save_task()
        self.wait()
        self.window.task_table.selection_set("0")
        self.root.update()
        self.window.task_action("start")
        self.wait()
        self.window.task_action("stop")
        self.wait()
        self.assertEqual(self.tasks[0]["max_price"], "3500")
        self.assertIn(("/api/tasks/start/0", "POST", None), self.calls)
        self.window.delete_task()
        self.wait()
        self.assertFalse(self.tasks)

    def test_task_finder_searches_all_original_fields_locally_and_limits_results(self):
        self.tasks = [{**task_values(), 'id': i, 'task_name': f'任务 {i}',
                       'description': '特别需求' if i == 6 else '', 'region': '北京' if i == 5 else ''} for i in range(8)]
        self.window.find_tasks()
        self.wait()
        finder = self.window.task_finder
        self.assertEqual(len(finder.table.get_children()), 6)
        self.assertIn('8 个', finder.status.get())
        self.calls.clear()
        for query, expected in [('特别需求', ('6',)), ('北京', ('5',)), ('任务 7', ('7',)), ('rtx', tuple(map(str, range(6)))), ('找不到', ())]:
            finder.query.set(query)
            self.assertEqual(finder.table.get_children(), expected)
        self.assertFalse(self.calls)
        self.window.find_tasks()
        self.assertIs(self.window.task_finder, finder)
        self.assertEqual(finder.query.get(), '找不到')
        self.assertEqual(str(finder.open_button.cget('state')), 'disabled')

    def test_task_finder_opens_selected_task_with_keyboard_without_writes(self):
        self.tasks = [{**task_values(), 'id': i, 'task_name': f'任务 {i}'} for i in range(2)]
        self.window.find_tasks()
        self.wait()
        finder = self.window.task_finder
        finder.entry.focus_force()
        self.root.update()
        finder.entry.event_generate('<Down>')
        self.root.update()
        self.assertEqual(finder.table.selection(), ('1',))
        finder.entry.event_generate('<Return>')
        self.wait()
        self.assertFalse(finder.winfo_exists())
        self.assertEqual(self.window.current_page, 'tasks')
        self.assertEqual(self.window.task_id, 1)
        self.assertEqual(self.window.task_form.inputs['task_name'].get(), '任务 1')
        self.assertTrue(all(method == 'GET' for _path, method, _payload in self.calls))

    def test_task_finder_preserves_draft_until_switch_is_confirmed(self):
        self.tasks = [{**task_values(), 'id': 0}]
        self.window.task_form.inputs['max_price'].set('3500')
        self.window.find_tasks()
        self.wait()
        finder = self.window.task_finder
        self.assertEqual(self.window.task_form.inputs['max_price'].get(), '3500')
        self.calls.clear()
        with patch('gamefixkit.market.messagebox.askyesno', return_value=False):
            finder.open_selected()
        self.assertFalse(self.calls)
        self.assertEqual(self.window.task_form.inputs['max_price'].get(), '3500')
        finder.open_selected()
        self.wait()
        self.assertEqual(self.window.task_id, 0)
        self.assertFalse(self.window.task_form.modified())
        self.window.task_form.inputs['max_price'].set('3600')
        self.window.find_tasks()
        self.wait()
        with patch('gamefixkit.market.messagebox.askyesno') as confirm:
            self.window.task_finder.open_selected()
            self.wait()
        confirm.assert_not_called()
        self.assertEqual(self.window.task_form.inputs['max_price'].get(), '3600')
        self.assertTrue(self.window.task_form.modified())

    def test_task_finder_deleted_target_failure_and_early_close_preserve_edits(self):
        self.tasks = [{**task_values(), 'id': 0}]
        self.window.task_form.inputs['max_price'].set('3500')
        self.window.find_tasks()
        self.wait()
        finder = self.window.task_finder
        self.tasks = []
        finder.open_selected()
        self.wait()
        self.assertIn('已被删除', finder.status.get())
        self.assertEqual(self.window.task_form.inputs['max_price'].get(), '3500')
        finder.destroy()
        with patch('gamefixkit.market.request', side_effect=OSError('fixture secret')):
            self.window.find_tasks()
            self.wait()
        finder = self.window.task_finder
        self.assertIn('读取失败', finder.status.get())
        self.assertNotIn('secret', finder.status.get())
        finder.destroy()
        self.window.find_tasks()
        self.window.task_finder.destroy()
        self.wait()
        self.assertEqual(self.window.task_form.inputs['max_price'].get(), '3500')

    def test_task_finder_rejects_duplicate_tasks_without_changing_existing_list(self):
        self.tasks = [{**task_values(), 'id': 0}]
        self.window.load_tasks()
        self.wait()
        original = copy.deepcopy(self.window.tasks)
        self.tasks *= 2
        self.window.find_tasks()
        self.wait()
        self.assertEqual(self.window.tasks, original)
        self.assertIn('读取失败', self.window.task_finder.status.get())

    def test_dashboard_refresh_preserves_edits_and_updates_running_state(self):
        self.tasks = [{**task_values(), "id": 0, "is_running": False}]
        self.window.load_tasks()
        self.wait()
        self.window.task_table.selection_set("0")
        self.root.update()
        self.window.task_form.inputs["max_price"].set("3500")
        self.tasks[0]["is_running"] = True
        self.calls.clear()
        self.window.load_dashboard()
        self.wait()
        self.assertEqual(self.calls, [("/api/dashboard/summary", "GET", None)])
        self.assertEqual(self.window.task_form.inputs["max_price"].get(), "3500")
        self.assertTrue(self.window.task_form.modified())
        self.assertEqual(self.window.task_table.set("0", "state"), "运行中")
        self.assertIn("运行中 1", self.window.dashboard_metrics.get())
        self.assertIn("累计商品 21", self.window.dashboard_metrics.get())
        self.assertIn("推荐商品 3", self.window.dashboard_metrics.get())
        self.assertEqual(self.window.dashboard_activity.set("0", "task"), "显卡监控")
        self.assertEqual(self.window.dashboard_activity.set("0", "title"), "RTX 4070 SUPER")
        self.assertIn("状态读取于", self.window.dashboard_status.get())

    def test_dashboard_optimisation_prepares_unsaved_task_using_only_reads(self):
        self.tasks = [{**task_values(), "id": 0}]
        data = copy.deepcopy(self.dashboard)
        data["task_summaries"] = [{"task_id": 0, "task_name": "显卡任务", "is_running": False,
                                   "total_items": 81, "recommended_items": 2, "filename": shopping.EXAMPLE}]
        data["focus_file"] = shopping.EXAMPLE
        def api(path, *args, **kwargs):
            return data if path == "/api/dashboard/summary" else self.api(path, *args, **kwargs)
        with patch("gamefixkit.market.request", side_effect=api):
            self.window.select_page("dashboard")
            self.wait()
            self.assertEqual(self.window.dashboard_table.set("0", "name"), "显卡任务")
            self.window.dashboard_table.selection_set("0")
            self.calls.clear()
            self.window.optimise_task()
            self.wait()
        values = self.window.task_form.get()
        self.assertEqual(self.window.current_page, "tasks")
        self.assertEqual(self.window.task_id, 0)
        self.assertEqual(values["max_pages"], 5)
        self.assertEqual(values["new_publish_option"], "1天内")
        self.assertTrue(values["free_shipping"] and values["personal_only"])
        self.assertTrue(self.window.task_form.modified())
        self.assertEqual(self.tasks[0]["max_pages"], 3)
        self.assertTrue(all(method == "GET" for _path, method, _payload in self.calls))
        self.calls.clear()
        with patch("gamefixkit.market.messagebox.askyesno", return_value=False):
            self.window.optimise_task()
        self.assertFalse(self.calls)

    def test_dashboard_keeps_selected_task_after_refresh_and_opens_its_results(self):
        data = copy.deepcopy(self.dashboard)
        first = {"task_id": 0, "task_name": "显卡", "is_running": True, "total_items": 10,
                 "recommended_items": 3, "filename": shopping.EXAMPLE}
        second = {"task_id": None, "task_name": "旧结果", "is_running": False, "total_items": 1,
                  "recommended_items": 0, "filename": "old.jsonl"}
        data["task_summaries"] = [first, second]
        self.window._show_dashboard(data)
        self.window.dashboard_table.selection_set("0")
        data["task_summaries"] = [second, first]
        self.window._show_dashboard(data)
        self.assertEqual(self.window.dashboard_table.selection(), ("1",))
        self.window.open_dashboard_results()
        self.wait()
        self.assertEqual(self.window.results.filename.get(), shopping.EXAMPLE)
        self.window.dashboard_table.selection_set("0")
        with self.assertRaises(ValueError):
            self.window.optimise_task()

    def test_result_file_and_filters_restore_after_recreating_workbench(self):
        results = self.window.results
        results.filter.set("AI 推荐")
        results.include_hidden.set(True)
        results.sort_by.set("价格")
        results.sort_order.set("升序")
        results.filename.set("remembered_full_data.jsonl")
        self.top.destroy()
        self.assertEqual(preferences.load()["filename"], "remembered_full_data.jsonl")
        def api(path, *args, **kwargs):
            return {"files": [shopping.EXAMPLE, "remembered_full_data.jsonl"]} if path == "/api/results/files" else self.api(path, *args, **kwargs)
        with patch("gamefixkit.shopping.request", side_effect=api):
            self.top = market.MonitorWindow(self.root)
            self.top.withdraw()
            self.window = self.top.panel
            self.wait()
        results = self.window.results
        self.assertEqual(results.filename.get(), "remembered_full_data.jsonl")
        self.assertEqual(results.page, 1)
        self.assertEqual(results.filter.get(), "AI 推荐")
        self.assertTrue(results.include_hidden.get())
        self.assertEqual((results.sort_by.get(), results.sort_order.get()), ("价格", "升序"))

    def test_deleted_remembered_file_falls_back_and_storage_failure_is_nonfatal(self):
        results = self.window.results
        results.filename.set("gone.jsonl")
        results.filter.set("关键词推荐")
        results.load_files()
        self.wait()
        self.assertEqual(results.filename.get(), shopping.EXAMPLE)
        self.assertEqual(results.filter.get(), "关键词推荐")
        with patch("gamefixkit.shopping.preferences.save", side_effect=OSError("fixture secret")):
            results._save_memory()
        self.assertIn("未保存", results.memory_status.get())
        self.assertNotIn("secret", results.memory_status.get())
        self.assertFalse(results.busy)
        results._save_memory()
        self.assertEqual(preferences.load()["filter"], "关键词推荐")

    def test_corrupt_memory_uses_defaults_without_modifying_the_bad_record(self):
        self.top.destroy()
        store = core.BackupStore()
        try:
            bad = store.add("market_preferences", "results", after={"filename": "../bad.jsonl"})
        finally:
            store.close()
        self.top = market.MonitorWindow(self.root)
        self.top.withdraw()
        self.window = self.top.panel
        self.wait()
        self.assertEqual(self.window.results.filter.get(), "全部商品")
        self.assertIn("读取失败", self.window.results.memory_status.get())
        self.window.results._save_memory()
        store = core.BackupStore(read_only=True)
        try:
            self.assertEqual(store.latest_applied("market_preferences", "results")["id"], bad)
        finally:
            store.close()

    def test_dashboard_prices_load_expand_and_clear_when_focus_changes(self):
        data = copy.deepcopy(self.dashboard)
        data["focus_file"] = shopping.EXAMPLE
        def api(path, *args, **kwargs):
            return data if path == "/api/dashboard/summary" else self.api(path, *args, **kwargs)
        with patch("gamefixkit.market.request", side_effect=api):
            self.window.select_page("dashboard")
            self.wait()
        self.assertEqual(self.window.dashboard_trend.points, [("2026-11-09", 3000., None)])
        self.assertIn(shopping.EXAMPLE, self.window.dashboard_price_hint.get())
        self.window.expand_dashboard_price()
        self.root.update()
        window = self.window.dashboard_price_window
        self.assertEqual(self.window.dashboard_expanded_trend.points, self.window.dashboard_trend.points)
        self.window.expand_dashboard_price()
        self.assertIs(self.window.dashboard_price_window, window)
        before = list(self.window.dashboard_trend.points)
        self.window._show_dashboard_price(shopping.EXAMPLE, {"daily_trend": "bad"})
        self.assertEqual(self.window.dashboard_trend.points, before)
        self.assertIn("过期", self.window.dashboard_price_hint.get())
        data["focus_file"] = "other.jsonl"
        self.window._show_dashboard(data)
        self.assertFalse(self.window.dashboard_trend.points)
        self.assertFalse(self.window.dashboard_expanded_trend.points)
        self.window._show_dashboard_price(shopping.EXAMPLE, self.api("/api/results/demo/insights"))
        self.assertFalse(self.window.dashboard_trend.points)
        data["focus_file"] = None
        self.window._show_dashboard(data)
        self.window._show_dashboard_price(None, None)
        self.assertIn("暂无重点结果", self.window.dashboard_price_hint.get())

    def test_price_endpoint_failure_does_not_prevent_dashboard_summary_refresh(self):
        data = copy.deepcopy(self.dashboard)
        data["focus_file"] = shopping.EXAMPLE
        def api(path, *args, **kwargs):
            if path.endswith("/insights"):
                raise OSError("fixture secret")
            return data if path == "/api/dashboard/summary" else self.api(path, *args, **kwargs)
        with patch("gamefixkit.market.request", side_effect=api):
            self.window.select_page("dashboard")
            self.wait()
        self.assertIn("累计商品 21", self.window.dashboard_metrics.get())
        self.assertIn("价格读取失败", self.window.dashboard_price_hint.get())
        self.assertNotIn("secret", self.window.dashboard_price_hint.get())

    def test_activities_open_results_tasks_and_reject_deleted_or_invalid_targets(self):
        data = copy.deepcopy(self.dashboard)
        result = {**data["recent_activities"][0], "id": "result", "type": "recommendation", "filename": shopping.EXAMPLE}
        task = {**data["recent_activities"][0], "id": "task", "type": "task", "filename": None}
        data["recent_activities"] = [result, task]
        self.window._show_dashboard(data)
        self.window.dashboard_activity.selection_set("0")
        data["recent_activities"] = [task, result]
        self.window._show_dashboard(data)
        self.assertEqual(self.window.dashboard_activity.selection(), ("1",))
        self.window.open_activity()
        self.wait()
        self.assertEqual(self.window.current_page, "results")
        self.assertEqual(self.window.results.filename.get(), shopping.EXAMPLE)
        self.window.task_form.inputs["max_price"].set("unfinished draft")
        self.window.dashboard_activity.selection_set("0")
        self.window.open_activity()
        self.wait()
        self.assertEqual(self.window.current_page, "tasks")
        self.assertEqual(self.window.task_form.inputs["max_price"].get(), "unfinished draft")
        self.window.dashboard_activities[1]["filename"] = "gone.jsonl"
        self.window.dashboard_activity.selection_set("1")
        self.window.open_activity()
        self.wait()
        self.assertEqual(self.window.current_page, "tasks")
        self.assertIn("已不存在", self.window.status.get())
        data["recent_activities"] = [{**result, "filename": "../bad.jsonl"}]
        with self.assertRaises(ValueError):
            self.window._show_dashboard(data)
        self.calls.clear()
        with self.assertRaises(ValueError):
            self.window._open_result_file("https://evil.test/item")
        self.assertFalse(self.calls)

    def test_bad_task_metadata_cannot_change_the_task_being_edited(self):
        self.tasks = [{**task_values(), "id": 0}, {**task_values(), "id": 1, "task_name": "target"}]
        self.window.load_tasks()
        self.wait()
        self.window.task_table.selection_set("0")
        self.root.update()
        original = self.window.task_form.get()
        data = copy.deepcopy(self.dashboard)
        data["task_summaries"] = [{"task_id": 1, "is_running": False, "total_items": 81, "recommended_items": 1}]
        self.window._show_dashboard(data)
        self.window.dashboard_table.selection_set("0")
        def invalid_accounts(path, *args, **kwargs):
            return {} if path == "/api/accounts" else self.api(path, *args, **kwargs)
        with patch("gamefixkit.market.request", side_effect=invalid_accounts):
            self.window.optimise_task()
            self.wait()
        self.assertEqual(self.window.task_id, 0)
        self.assertEqual(self.window.task_form.get(), original)
        for tasks in ([self.tasks[0], self.tasks[0]], [{"id": True, "task_name": "bad"}], [{"id": 0, "task_name": None}]):
            with self.assertRaises(ValueError):
                self.window._show_tasks((tasks, []))
        self.assertEqual(self.window.task_id, 0)

    def test_region_picker_cancel_apply_and_clear_do_not_write_backend(self):
        regions = {"全国": {"全国": [], "江浙沪": []}, "广东": {"广州市": ["全市", "天河区"]},
                   "北京": {"北京市": ["全市", "海淀区"]}}
        target = self.window.task_form.inputs["region"]
        target.set("广东/广州市/天河区")
        self.calls.clear()
        picker = market.RegionPicker(self.window, target, regions)
        picker.destroy()
        self.assertEqual(target.get(), "广东/广州市/天河区")
        picker = market.RegionPicker(self.window, target, regions)
        picker.values[0].set("北京")
        picker.changed(0)
        self.assertEqual(picker.values[1].get(), "")
        picker.values[1].set("北京市")
        picker.changed(1)
        self.assertEqual(picker.values[2].get(), "全市")
        picker.values[2].set("海淀区")
        picker.apply()
        self.assertEqual(target.get(), "北京/北京市/海淀区")
        picker = market.RegionPicker(self.window, target, regions)
        picker.clear()
        self.assertEqual(target.get(), "")
        self.assertFalse(self.calls)

    def test_cron_presets_only_edit_form_and_field_actions_disable_while_loading(self):
        form = self.window.task_form
        action = next(widget for widget in form.field_actions if isinstance(widget, market.ttk.Menubutton))
        menu = form.nametowidget(str(action.cget("menu")))
        labels = [menu.entrycget(index, "label") for index in range(menu.index("end") + 1)]
        self.assertEqual(len(labels), 14)
        self.calls.clear()
        menu.invoke(labels.index("每天 08/12/18 点"))
        self.assertEqual(form.inputs["cron"].get(), "0 8,12,18 * * *")
        self.assertTrue(form.modified())
        menu.invoke(labels.index("手动运行"))
        self.assertEqual(form.inputs["cron"].get(), "")
        form.set_enabled(False)
        self.assertTrue(all(str(widget.cget("state")) == "disabled" for widget in form.field_actions))
        form.set_enabled(True)
        self.assertFalse(self.calls)

    def test_missing_region_data_preserves_manual_input(self):
        form = self.window.task_form
        form.inputs["region"].set("北京/北京市/海淀区")
        with patch("gamefixkit.market.load_region_tree", side_effect=FileNotFoundError), \
                patch("gamefixkit.market.messagebox.showerror") as error:
            form.choose_region()
        error.assert_called_once()
        self.assertEqual(form.inputs["region"].get(), "北京/北京市/海淀区")

    def test_result_task_names_map_to_real_files_and_metadata_failure_falls_back(self):
        results = self.window.results
        self.tasks = [{**task_values(), "id": 0, "task_name": "显卡候选"}]
        results.load_files()
        self.wait()
        self.assertEqual(results.result_label.get(), "1. 显卡候选")
        self.assertEqual(results.filename.get(), shopping.EXAMPLE)
        self.calls.clear()
        results.select_result()
        self.wait()
        self.assertTrue(any(shopping.EXAMPLE in path and "page=" in path for path, _method, _payload in self.calls))
        def older_metadata(path, *args, **kwargs):
            if path == "/api/tasks":
                raise ValueError("HTTP 404")
            return self.api(path, *args, **kwargs)
        with patch("gamefixkit.shopping.request", side_effect=older_metadata):
            results.load_files()
            self.wait()
        self.assertEqual(results.filename.get(), shopping.EXAMPLE)
        self.assertIn(shopping.EXAMPLE, results.result_label.get())

    def image_record(self):
        results = self.window.results
        results.items[0]["商品信息"]["商品图片列表"] = ["https://img.alicdn.com/fixture.png"]
        results.table.selection_set("0")
        self.root.update()
        return results

    def local_window(self):
        results = self.window.results
        results.table.selection_set('0')
        self.root.update()
        results.open_local_analysis()
        window = results.local_windows[-1]
        window.inputs['model'].set('fixture-model')
        return window

    def test_local_analysis_open_and_cancel_make_no_model_request_or_save(self):
        original = copy.deepcopy(self.window.results.items)
        with patch('gamefixkit.local_ai.AnalysisRequest.run') as run:
            view = self.local_window()
            run.assert_not_called()
            with patch('gamefixkit.local_analysis.messagebox.askyesno', return_value=False):
                view.start()
                view.save()
            run.assert_not_called()
        self.assertEqual(local_ai.load_settings(), local_ai.DEFAULTS)
        self.assertEqual(self.window.results.items, original)
        self.assertIn('原分析', str(view.original.master.master.tab(view.original.master, 'text')))
        self.assertEqual(str(view.stop_button.cget('state')), 'disabled')

    def local_image_window(self):
        self.window.results.items[0]['商品信息']['商品图片列表'] = [
            'https://img.alicdn.com/first.webp', 'https://gw.alicdn.com/second.webp', 'https://evil.test/a.png']
        return self.local_window()

    def test_local_image_open_select_cancel_and_missing_image_make_no_requests(self):
        with patch('gamefixkit.media.fetch_image') as fetch, patch('gamefixkit.local_ai.AnalysisRequest.run') as infer:
            view = self.local_image_window()
            self.assertEqual(len(view.image_urls), 2)
            view.tabs.select(view.image_tab)
            view.image_selector.current(1)
            view.image_selector.event_generate('<<ComboboxSelected>>')
            self.root.update()
            with patch('gamefixkit.local_analysis.messagebox.askyesno', return_value=False):
                view.load_image()
            view.start(with_image=True)
            fetch.assert_not_called()
            infer.assert_not_called()
        self.assertIsNone(view.image_png)
        self.assertEqual(str(view.vision_button.cget('state')), 'disabled')

    def test_local_loaded_webp_preview_and_vision_keep_original_and_text_mode_omits_image(self):
        view = self.local_image_window()
        original = copy.deepcopy(self.window.results.items)
        with patch('gamefixkit.media.fetch_image', return_value=WEBP_RGBA) as fetch, \
                patch('gamefixkit.local_ai.AnalysisRequest.run') as infer:
            view.load_image()
            self.wait()
            fetch.assert_called_once_with('https://img.alicdn.com/first.webp')
            infer.assert_not_called()
        self.assertEqual(view.photo.get(0, 0), (255, 0, 0))
        self.assertTrue(view.image_png.startswith(b'\x89PNG'))
        with patch('gamefixkit.local_analysis.messagebox.askyesno', return_value=False), \
                patch('gamefixkit.local_ai.AnalysisRequest.run') as infer:
            view.start(with_image=True)
            infer.assert_not_called()
        seen = []
        def run(job):
            seen.append(job.image)
            return result_fixture()
        with patch('gamefixkit.local_ai.AnalysisRequest.run', autospec=True, side_effect=run):
            view.start(with_image=True)
            self.wait()
            self.assertIn('图文分析', view.result.get('1.0', 'end'))
            self.assertIn('第 1 张商品图', view.result.get('1.0', 'end'))
            view.start()
            self.wait()
        self.assertEqual(seen, [view.image_png, None])
        self.assertEqual(self.window.results.items, original)
        self.assertEqual(local_ai.load_settings(), local_ai.DEFAULTS)

    def test_local_image_selection_clear_and_failure_never_reuse_previous_pixels(self):
        view = self.local_image_window()
        with patch('gamefixkit.media.fetch_image', return_value=WEBP_RGBA):
            view.load_image()
            self.wait()
        view.image_selector.current(1)
        view.image_selector.event_generate('<<ComboboxSelected>>')
        self.root.update()
        self.assertIsNone(view.image_png)
        with patch('gamefixkit.media.fetch_image', side_effect=OSError('fixture secret')):
            view.load_image()
            self.wait()
        self.assertIsNone(view.image_png)
        self.assertNotIn('secret', view.status.get())
        self.assertEqual(str(view.image_load_button.cget('state')), 'normal')
        self.assertEqual(str(view.vision_button.cget('state')), 'disabled')

    def test_local_image_late_reply_and_close_are_safe(self):
        view = self.local_image_window()
        entered, release = threading.Event(), threading.Event()
        def fetch(_url):
            entered.set()
            self.assertTrue(release.wait(3))
            return WEBP_RGBA
        with patch('gamefixkit.media.fetch_image', side_effect=fetch):
            view.load_image()
            self.assertTrue(entered.wait(2))
            view.image_selector.current(1)
            release.set()
            self.wait()
        self.assertIsNone(view.image_png)
        self.assertIn('已丢弃', view.status.get())
        with patch('gamefixkit.media.fetch_image', return_value=WEBP_RGBA):
            view.load_image()
            view.destroy()
            self.wait()

    def test_local_vision_failure_does_not_report_rejection_or_retry_as_text(self):
        view = self.local_image_window()
        with patch('gamefixkit.media.fetch_image', return_value=WEBP_RGBA):
            view.load_image()
            self.wait()
        with patch('gamefixkit.local_ai.AnalysisRequest.run', side_effect=ValueError('模型不支持图片')) as infer:
            view.start(with_image=True)
            self.wait()
        self.assertEqual(infer.call_count, 1)
        self.assertIn('未完成', view.result.get('1.0', 'end'))
        self.assertNotIn('建议：不推荐', view.result.get('1.0', 'end'))
        self.assertEqual(str(view.vision_button.cget('state')), 'normal')

    def test_local_model_list_and_test_require_confirmation_and_never_auto_run(self):
        view = self.local_window()
        with patch('gamefixkit.local_ai.ModelListRequest.run') as listing, \
                patch('gamefixkit.local_ai.ConnectionTestRequest.run') as testing:
            view.model_selector.event_generate('<<ComboboxSelected>>')
            self.root.update()
            listing.assert_not_called()
            testing.assert_not_called()
            with patch('gamefixkit.local_analysis.messagebox.askyesno', return_value=False):
                view.read_models()
                view.test_connection()
            listing.assert_not_called()
            testing.assert_not_called()
        self.assertEqual(local_ai.load_settings(), local_ai.DEFAULTS)

    def test_local_model_list_populates_choices_without_overwriting_or_saving_draft(self):
        view = self.local_window()
        view.criteria.delete('1.0', 'end')
        view.inputs['model'].set('bad model draft')
        with patch('gamefixkit.local_ai.ModelListRequest.run', return_value=['model-a', 'model-b']):
            view.read_models()
            self.wait()
        self.assertEqual(tuple(view.model_selector.cget('values')), ('model-a', 'model-b'))
        self.assertEqual(view.inputs['model'].get(), 'bad model draft')
        self.assertIn('2 个', view.status.get())
        self.assertEqual(local_ai.load_settings(), local_ai.DEFAULTS)
        view.inputs['model'].set('model-b')
        view.inputs['base_url'].set('http://127.0.0.1:1234/v1')
        self.assertEqual(tuple(view.model_selector.cget('values')), ())
        self.assertEqual(view.inputs['model'].get(), 'model-b')
        self.assertIn('重新', view.status.get())

    def test_local_connection_test_is_separate_from_analysis_and_ignores_blank_requirements(self):
        view = self.local_window()
        before = view.result.get('1.0', 'end-1c'), view.original.get('1.0', 'end-1c'), view.snapshot
        cloud = self.window.ai_form.get()
        view.criteria.delete('1.0', 'end')
        self.calls.clear()
        with patch('gamefixkit.local_ai.ConnectionTestRequest.run', return_value=True), \
                patch('gamefixkit.local_ai.AnalysisRequest.run') as analyze:
            view.test_connection()
            self.wait()
            analyze.assert_not_called()
        self.assertIn('连接测试通过', view.status.get())
        self.assertEqual(before, (view.result.get('1.0', 'end-1c'), view.original.get('1.0', 'end-1c'), view.snapshot))
        self.assertEqual(self.window.ai_form.get(), cloud)
        self.assertFalse(self.calls)
        self.assertEqual(local_ai.load_settings(), local_ai.DEFAULTS)
        view.inputs['model'].set('other-model')
        self.assertNotIn('通过', view.status.get())

    def test_local_empty_list_failure_and_invalid_configuration_recover_without_stale_success(self):
        view = self.local_window()
        with patch('gamefixkit.local_ai.ModelListRequest.run', return_value=[]):
            view.read_models()
            self.wait()
        self.assertIn('没有可选模型', view.status.get())
        with patch('gamefixkit.local_ai.ConnectionTestRequest.run', return_value=True):
            view.test_connection()
            self.wait()
        with patch('gamefixkit.local_ai.ConnectionTestRequest.run', side_effect=ValueError('本地服务拒绝请求')):
            view.test_connection()
            self.wait()
        self.assertIn('未完成', view.status.get())
        self.assertNotIn('测试通过', view.status.get())
        self.assertEqual(str(view.test_button.cget('state')), 'normal')
        view.inputs['base_url'].set('https://example.invalid/v1')
        with patch('gamefixkit.local_ai.ModelListRequest.run') as listing:
            view.read_models()
            listing.assert_not_called()
        self.assertIn('仅支持', view.status.get())

    def test_local_probe_stop_close_and_address_change_discard_stale_result(self):
        view = self.local_window()
        entered, release = threading.Event(), threading.Event()
        def run(job):
            entered.set()
            self.assertTrue(release.wait(3))
            return ['old-model']
        with patch('gamefixkit.local_ai.ModelListRequest.run', autospec=True, side_effect=run) as listing:
            view.read_models()
            self.assertTrue(entered.wait(2))
            self.assertEqual(str(view.test_button.cget('state')), 'disabled')
            view.test_connection()
            view.inputs['base_url'].set('http://127.0.0.1:1234/v1')
            release.set()
            self.wait()
            self.assertEqual(listing.call_count, 1)
        self.assertEqual(tuple(view.model_selector.cget('values')), ())
        self.assertIn('已丢弃', view.status.get())
        def test(job):
            entered.set()
            self.assertTrue(job.cancelled.wait(3))
            raise ValueError('已停止等待')
        with patch('gamefixkit.local_ai.ConnectionTestRequest.run', autospec=True, side_effect=test):
            entered.clear()
            view.test_connection()
            self.assertTrue(entered.wait(2))
            view.stop()
            self.wait()
            self.assertIn('已停止', view.status.get())
            entered.clear()
            view.test_connection()
            self.assertTrue(entered.wait(2))
            view.destroy()
            self.wait()
        self.assertFalse(self.window.results.busy)

    def test_local_analysis_uses_frozen_text_keeps_original_and_does_not_write_backend(self):
        results = self.window.results
        original = copy.deepcopy(results.items[0])
        view = self.local_window()
        sent = view.sent_text.get('1.0', 'end-1c')
        other = full_record()
        other['商品信息']['商品标题'] = '后来选择的商品'
        results._show_page(2, [other], 2)
        self.calls.clear()
        with patch('gamefixkit.local_ai.AnalysisRequest.run', return_value=result_fixture()) as run:
            view.start()
            self.assertEqual(str(view.start_button.cget('state')), 'disabled')
            self.wait()
        run.assert_called_once()
        text = view.result.get('1.0', 'end-1c')
        self.assertIn('待确认', text)
        self.assertIn('fixture-model', text)
        self.assertNotIn('后来选择的商品', text)
        self.assertEqual(view.sent_text.get('1.0', 'end-1c'), sent)
        self.assertIn(original['ai_analysis']['reason'], view.original.get('1.0', 'end-1c'))
        self.assertEqual(results.items, [other])
        self.assertFalse(self.calls)
        self.assertEqual(local_ai.load_settings(), local_ai.DEFAULTS)

    def test_local_settings_save_restore_and_cloud_configuration_stays_independent(self):
        cloud_values = self.window.ai_form.get()
        original_settings = copy.deepcopy(self.settings)
        view = self.local_window()
        view.inputs['base_url'].set('http://localhost:1234/v1')
        view.inputs['timeout'].set('300')
        view.criteria.delete('1.0', 'end')
        view.criteria.insert('1.0', '预算 3000，优先无维修记录')
        self.calls.clear()
        view.save()
        self.assertEqual(self.window.ai_form.get(), cloud_values)
        self.assertEqual(self.settings, original_settings)
        self.assertFalse(self.calls)
        view.destroy()
        self.window.results.open_local_analysis()
        reopened = self.window.results.local_windows[-1]
        self.assertEqual(reopened.inputs['base_url'].get(), 'http://127.0.0.1:1234/v1')
        self.assertEqual(reopened.inputs['model'].get(), 'fixture-model')
        self.assertEqual(reopened.inputs['timeout'].get(), '300')
        self.assertIn('预算 3000', reopened.criteria.get('1.0', 'end'))

    def test_local_model_failure_replaces_old_result_without_rejection_and_recovers_controls(self):
        view = self.local_window()
        with patch('gamefixkit.local_ai.AnalysisRequest.run', return_value=result_fixture()):
            view.start()
            self.wait()
        with patch('gamefixkit.local_ai.AnalysisRequest.run', side_effect=ValueError('模型未返回有效结论')):
            view.start()
            self.wait()
        self.assertIn('未完成', view.result.get('1.0', 'end'))
        self.assertNotIn('建议：不推荐', view.result.get('1.0', 'end'))
        self.assertEqual(str(view.start_button.cget('state')), 'normal')
        self.assertEqual(str(view.stop_button.cget('state')), 'disabled')

    def test_local_stop_and_close_during_request_are_safe_and_single_concurrency_is_preserved(self):
        view = self.local_window()
        entered = threading.Event()
        def run(job):
            entered.set()
            self.assertTrue(job.cancelled.wait(3))
            raise ValueError('已停止等待')
        with patch('gamefixkit.local_ai.AnalysisRequest.run', autospec=True, side_effect=run) as infer:
            view.start()
            self.assertTrue(entered.wait(2))
            view.start()
            self.assertEqual(infer.call_count, 1)
            view.stop()
            self.wait()
            self.assertIn('未完成', view.result.get('1.0', 'end'))
            entered.clear()
            view.start()
            self.assertTrue(entered.wait(2))
            view.destroy()
            self.wait()
        self.assertFalse(self.window.results.busy)

    def test_local_invalid_configuration_and_store_errors_never_start_inference(self):
        view = self.local_window()
        view.inputs['base_url'].set('https://example.invalid/v1')
        with patch('gamefixkit.local_ai.AnalysisRequest.run') as run:
            view.start()
            run.assert_not_called()
        self.assertIn('仅支持', view.status.get())
        view.inputs['base_url'].set(local_ai.DEFAULTS['base_url'])
        with patch('gamefixkit.local_ai.save_settings', side_effect=OSError('fixture secret')):
            view.save()
        self.assertIn('保存失败', view.status.get())
        self.assertNotIn('secret', view.status.get())

    def test_image_preview_requires_confirmation_and_uses_only_selected_url(self):
        results = self.image_record()
        self.calls.clear()
        with patch("gamefixkit.shopping.media.fetch_image") as fetch:
            results.open_images()
            fetch.assert_not_called()
            gallery = results.gallery
            with patch("gamefixkit.shopping.messagebox.askyesno", return_value=False):
                gallery.load_image()
            fetch.assert_not_called()
        self.assertFalse(self.calls)
        ppm = b'P6\n1 1\n255\n\xff\x00\x00'
        with patch("gamefixkit.shopping.media.fetch_image", return_value=b"fixture") as fetch, \
                patch("gamefixkit.shopping.media.thumbnail_ppm", return_value=ppm):
            gallery.load_image()
            self.wait()
        fetch.assert_called_once_with("https://img.alicdn.com/fixture.png")
        self.assertEqual(gallery.photo.get(0, 0), (255, 0, 0))
        self.assertEqual(str(gallery.load_button.cget("state")), "normal")

    def test_image_failure_recovers_without_exposing_error_or_failing_on_closed_view(self):
        results = self.image_record()
        results.open_images()
        gallery = results.gallery
        with patch("gamefixkit.shopping.media.fetch_image", side_effect=OSError("fixture secret")):
            gallery.load_image()
            self.wait()
        self.assertIn("失败", gallery.status.get())
        self.assertNotIn("secret", gallery.status.get() + results.status.get())
        self.assertEqual(str(gallery.load_button.cget("state")), "normal")
        with patch("gamefixkit.shopping.media.fetch_image", return_value=b"fixture"), \
                patch("gamefixkit.shopping.media.thumbnail_ppm", return_value=b'P6\n1 1\n255\n\xff\x00\x00'):
            gallery.load_image()
            gallery.destroy()
            self.wait()
        self.assertFalse(results.busy)
        results.open_images()
        self.assertTrue(results.gallery.winfo_exists())

    def test_preview_image_fits_when_gallery_is_resized(self):
        results = self.image_record()
        results.open_images()
        gallery = results.gallery
        ppm = b'P6\n512 512\n255\n' + b'\xff\x00\x00' * (512 * 512)
        with patch("gamefixkit.shopping.media.fetch_image", return_value=b"fixture"), \
                patch("gamefixkit.shopping.media.thumbnail_ppm", return_value=ppm):
            gallery.load_image()
            self.wait()
        for size in ("640x720", "360x360", "640x720"):
            gallery.geometry(size)
            self.root.update()
            self.assertLessEqual(gallery.display_photo.width(), gallery.image.winfo_width())
            self.assertLessEqual(gallery.display_photo.height(), gallery.image.winfo_height())
            self.assertTrue(gallery.load_button.winfo_ismapped())

    def test_webp_preview_uses_native_decoder_after_confirmation(self):
        results = self.image_record()
        with patch('gamefixkit.shopping.media.fetch_image', return_value=WEBP_RGBA) as fetch:
            results.open_images()
            fetch.assert_not_called()
            results.gallery.load_image()
            self.wait()
        self.assertEqual(results.gallery.photo.get(0, 0), (255, 0, 0))

    def test_list_thumbnails_require_confirmation_and_reuse_memory_on_refresh(self):
        results = self.image_record()
        records = copy.deepcopy(results.items)
        with patch('gamefixkit.shopping.media.fetch_image', return_value=WEBP_RGBA) as fetch:
            results._show_page(1, records + records, 1)
            results.table.selection_set('0')
            results.show_reason()
            fetch.assert_not_called()
            with patch('gamefixkit.shopping.messagebox.askyesno', return_value=False):
                results.load_thumbnails()
            fetch.assert_not_called()
            results.load_thumbnails()
            self.wait()
            fetch.assert_called_once_with('https://img.alicdn.com/fixture.png')
            photo = results.thumbnails['https://img.alicdn.com/fixture.png']
            self.assertEqual(photo.get(0, 0), (255, 0, 0))
            self.assertTrue(results.table.item('0', 'image'))
            self.assertEqual(results.table.item('0', 'image'), results.table.item('1', 'image'))
            results._show_page(1, records, 1)
            results.load_thumbnails()
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(len(results.thumbnails), 1)
            results._show_page(1, [], 1)
            self.assertFalse(results.thumbnails)

    def test_thumbnail_failures_are_isolated_and_retryable(self):
        results = self.image_record()
        other = copy.deepcopy(results.items[0])
        other['商品信息']['商品主图链接'] = 'https://gw.alicdn.com/other.webp'
        results._show_page(1, [results.items[0], other], 1)
        with patch('gamefixkit.shopping.media.fetch_image', side_effect=[OSError('fixture secret'), WEBP_RGBA]) as fetch:
            results.load_thumbnails()
            self.wait()
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(results.table.item('0', 'text'), '加载失败')
        self.assertTrue(results.table.item('1', 'image'))
        self.assertNotIn('secret', results.status.get())
        with patch('gamefixkit.shopping.media.fetch_image', return_value=WEBP_RGBA) as fetch:
            results.load_thumbnails()
            self.wait()
        fetch.assert_called_once_with('https://img.alicdn.com/fixture.png')
        self.assertTrue(results.table.item('0', 'image'))

    def test_thumbnail_cancel_stops_remaining_requests_and_does_not_misattach_old_rows(self):
        results = self.image_record()
        other = copy.deepcopy(results.items[0])
        other['商品信息']['商品主图链接'] = 'https://gw.alicdn.com/other.webp'
        results._show_page(1, [results.items[0], other], 1)
        entered, release = threading.Event(), threading.Event()
        def fetch(_url):
            entered.set()
            self.assertTrue(release.wait(5))
            return WEBP_RGBA
        with patch('gamefixkit.shopping.media.fetch_image', side_effect=fetch) as download:
            results.load_thumbnails()
            self.assertTrue(entered.wait(5))
            results.load_thumbnails()
            results._show_page(1, [other], 1)
            release.set()
            self.wait()
        self.assertEqual(download.call_count, 1)
        self.assertFalse(results.table.item('0', 'image'))
        self.assertFalse(results.thumbnails)
        self.assertIsNone(results.thumbnail_cancel)
        self.assertIn('已取消', results.status.get())

    def test_thumbnail_whitelist_and_page_limit_apply_before_confirmation(self):
        results = self.image_record()
        bad = {'商品信息': {'商品图片列表': ['https://evil.test/a.webp']}}
        results._show_page(1, [bad], 1)
        with patch('gamefixkit.shopping.messagebox.askyesno') as confirm, patch('gamefixkit.shopping.media.fetch_image') as fetch:
            results.load_thumbnails()
            confirm.assert_not_called()
            fetch.assert_not_called()
        records = [{'商品信息': {'商品主图链接': f'https://img.alicdn.com/{i}.webp'}} for i in range(25)]
        results._show_page(1, records, 1)
        with patch('gamefixkit.shopping.media.fetch_image', return_value=WEBP_RGBA) as fetch:
            results.load_thumbnails()
            self.wait()
        self.assertEqual(fetch.call_count, shopping.PAGE_SIZE)
        self.assertEqual(len(results.thumbnails), shopping.PAGE_SIZE)

    def test_thumbnail_url_changes_and_page_changes_never_fetch_implicitly(self):
        results = self.image_record()
        with patch('gamefixkit.shopping.media.fetch_image', return_value=WEBP_RGBA) as fetch:
            results.load_thumbnails()
            self.wait()
            changed = copy.deepcopy(results.items[0])
            changed['商品信息']['商品主图链接'] = 'https://gw.alicdn.com/new.webp'
            results._show_page(1, [changed], 2)
            self.assertFalse(results.table.item('0', 'image'))
            self.assertFalse(results.thumbnails)
            results._show_page(2, [changed], 2)
            self.assertEqual(fetch.call_count, 1)

    def test_destroy_during_thumbnail_loading_stops_remaining_requests(self):
        results = self.image_record()
        records = [copy.deepcopy(results.items[0]) for _ in range(2)]
        records[1]['商品信息']['商品主图链接'] = 'https://gw.alicdn.com/other.webp'
        results._show_page(1, records, 1)
        entered, release, finished = threading.Event(), threading.Event(), threading.Event()
        def fetch(_url):
            entered.set()
            release.wait(5)
            return WEBP_RGBA
        def decode(*_args, **_kwargs):
            finished.set()
            return b'P6\n1 1\n255\n\xff\0\0'
        with patch('gamefixkit.shopping.media.fetch_image', side_effect=fetch) as download, \
                patch('gamefixkit.shopping.media.thumbnail_ppm', side_effect=decode):
            results.load_thumbnails()
            self.assertTrue(entered.wait(5))
            results.destroy()
            release.set()
            self.assertTrue(finished.wait(5))
        self.assertEqual(download.call_count, 1)

    def test_account_json_edit_create_and_cancel_preserve_credentials(self):
        self.window.load_accounts()
        self.wait()
        self.window.account_name.set("sample")
        self.window.open_account()
        self.wait()
        self.assertEqual(self.window.account_text.get("1.0", "end-1c"), '{"cookies": []}')
        self.window.account_text.insert("end", " ")
        with patch("gamefixkit.market.messagebox.askyesno", return_value=False):
            self.window.new_account()
            self.window.save_account()
            self.assertFalse(self.window.confirm_close())
        self.assertEqual(self.account_records["sample"], '{"cookies": []}')
        self.window.save_account()
        self.wait()
        self.assertEqual(self.account_records["sample"], '{"cookies": []} ')
        self.window.new_account()
        self.window.account_name.set("second")
        self.window.account_text.insert("1.0", '{"origins": []}')
        self.window.save_account()
        self.wait()
        self.assertEqual(self.account_records["second"], '{"origins": []}')
        self.assertIn(("/api/accounts", "POST", {"name": "second", "content": '{"origins": []}'}), self.calls)

    def test_account_invalid_name_or_json_never_writes(self):
        self.window.account_text.insert("1.0", "{}")
        for name in ("bad/name", "a" * 51, "中文", ""):
            self.window.account_name.set(name)
            with self.assertRaises(ValueError):
                self.window.save_account()
        self.window.account_name.set("valid")
        for content in ("[]", "invalid"):
            self.window.account_text.delete("1.0", "end")
            self.window.account_text.insert("1.0", content)
            with self.assertRaises(ValueError):
                self.window.save_account()
        self.assertFalse(any(method != "GET" for _path, method, _payload in self.calls))

    def test_default_state_import_delete_and_service_status(self):
        with patch("gamefixkit.market.filedialog.askopenfilename", return_value="fixture.json"), \
                patch("builtins.open", return_value=io.StringIO('{"cookies": []}')):
            self.window.import_default_state()
            self.wait()
        self.assertIn(("/api/login-state", "POST", {"content": '{"cookies": []}'}), self.calls)
        self.assertIn("ai_configured", self.window.service_status.get("1.0", "end"))
        self.calls.clear()
        with patch("gamefixkit.market.messagebox.askyesno", return_value=False):
            self.window.delete_default_state()
        self.assertFalse(self.calls)
        self.window.delete_default_state()
        self.wait()
        self.assertIn(("/api/login-state", "DELETE", None), self.calls)

    def test_account_can_prepare_fixed_account_task_without_starting_it(self):
        self.tasks = [{**task_values(), "id": 0, "description": "previous criteria"}]
        self.window.load_tasks()
        self.wait()
        self.window.task_table.selection_set("0")
        self.root.update()
        self.window.load_accounts()
        self.wait()
        self.window.account_name.set("sample")
        self.calls.clear()
        self.window.task_from_account()
        self.wait()
        self.assertEqual(self.window.current_page, "tasks")
        payload = market.task_payload(self.window.task_form.get())
        self.assertEqual(payload["account_strategy"], "fixed")
        self.assertEqual(payload["account_state_file"], "state/sample.json")
        self.assertEqual(payload["description"], "")
        self.assertTrue(self.window.task_form.modified())
        self.assertTrue(all(method == "GET" for _path, method, _payload in self.calls))

    def test_ai_edit_requires_cost_confirmation_and_uses_longer_timeout(self):
        self.tasks = [{**task_values(), "id": 0, "decision_mode": "ai", "description": "old criteria"}]
        self.window.load_tasks()
        self.wait()
        self.window.task_table.selection_set("0")
        self.root.update()
        self.window.task_form.inputs["description"].delete("1.0", "end")
        self.window.task_form.inputs["description"].insert("1.0", "new criteria")
        self.calls.clear()
        with patch("gamefixkit.market.messagebox.askyesno", return_value=False):
            self.window.save_task()
        self.assertFalse(self.calls)
        with patch("gamefixkit.market.request", side_effect=self.api) as request:
            self.window.save_task()
            self.wait()
        update = next(call for call in request.call_args_list if len(call.args) > 1 and call.args[1] == "PATCH")
        self.assertEqual(update.kwargs["timeout"], 180)
        self.assertEqual(self.tasks[0]["description"], "new criteria")

    def test_notification_channel_is_sent_only_after_confirmation(self):
        self.window.loaded_settings["notifications"] = {}
        self.window.notification_channel.set("wecom")
        with patch("gamefixkit.market.messagebox.askyesno", return_value=False), patch("gamefixkit.market.request") as request:
            self.window.test_settings("notifications", self.window.notifications_form)
            request.assert_not_called()
        with patch("gamefixkit.market.request", return_value={"results": {"wecom": {"success": True}}}) as request:
            self.window.test_settings("notifications", self.window.notifications_form)
            self.wait()
        self.assertEqual(request.call_args.args[2]["channel"], "wecom")
        self.assertIn("测试成功", self.window.status.get())

    def test_notification_details_survive_navigation_and_replace_stale_success_on_failure(self):
        self.window.loaded_settings['notifications'] = {}
        with patch('gamefixkit.market.request', return_value={'results': {'bark': {'success': True}, 'wecom': {'success': False, 'message': 'fixture secret'}}}):
            self.window.test_settings('notifications', self.window.notifications_form)
            self.wait()
        report = self.window.notification_results.get()
        self.assertIn('Bark：成功', report)
        self.assertIn('企业微信：失败', report)
        self.assertNotIn('secret', report)
        self.window.loaded_pages.add('notifications')
        self.window.select_page('notifications')
        self.root.update()
        self.window.select_page('results')
        self.root.update()
        self.window.select_page('notifications')
        self.root.update()
        self.assertEqual(self.window.notification_results.get(), report)
        with patch('gamefixkit.market.messagebox.askyesno', return_value=False), patch('gamefixkit.market.request') as send:
            self.window.test_settings('notifications', self.window.notifications_form)
            send.assert_not_called()
        self.assertEqual(self.window.notification_results.get(), report)
        with patch('gamefixkit.market.request', side_effect=OSError('fixture secret')):
            self.window.test_settings('notifications', self.window.notifications_form)
            self.assertIn('正在发送', self.window.notification_results.get())
            self.wait()
        self.assertIn('未确认送达', self.window.notification_results.get())
        self.assertNotIn('成功', self.window.notification_results.get())
        self.assertNotIn('secret', self.window.notification_results.get())

    def test_notification_single_channel_must_match_response_and_ai_success_is_boolean(self):
        self.window.loaded_settings['notifications'] = {}
        self.window.notification_channel.set('wecom')
        with patch('gamefixkit.market.request', return_value={'results': {'bark': {'success': True}}}):
            self.window.test_settings('notifications', self.window.notifications_form)
            self.wait()
        self.assertIn('测试未通过', self.window.notification_results.get())
        self.window.loaded_settings['ai'] = {}
        with patch('gamefixkit.market.request', return_value={'success': 'false'}):
            self.window.test_settings('ai', self.window.ai_form)
            self.wait()
        self.assertIn('测试未通过', self.window.status.get())

    def test_log_refresh_keeps_selected_task_and_clears_deleted_task_content(self):
        self.tasks = [{**task_values(), 'id': 0}, {**task_values(), 'id': 1, 'task_name': '另一个', 'is_running': True}]
        self.window.load_log_tasks()
        self.wait()
        self.assertEqual(self.window.log_task_id, 1)
        self.window.log_task.current(0)
        self.window.load_logs()
        self.wait()
        self.tasks.reverse()
        self.window.load_log_tasks()
        self.wait()
        self.assertEqual(self.window.log_task_id, 0)
        self.assertEqual(self.window.log_task.current(), 1)
        self.tasks = []
        self.window.load_log_tasks()
        self.wait()
        self.assertEqual(self.window.log_text.get('1.0', 'end-1c'), '')
        self.assertIsNone(self.window.log_task_id)
        self.assertEqual(self.window.log_task.get(), '')
        self.assertEqual(self.window.log_position, 0)

    def test_log_autoscroll_is_independent_and_history_keeps_reading_anchor(self):
        self.tasks = [{**task_values(), 'id': 0}]
        self.top.geometry('900x700')
        self.top.deiconify()
        self.window.select_page('logs')
        self.wait()
        content = '\n'.join(f'line {i:03}' for i in range(200))
        with patch('gamefixkit.market.request', return_value={'content': content, 'next_offset': 200, 'has_more': True, 'new_pos': 2000}):
            self.window.load_logs()
            self.wait()
        text = self.window.log_text
        self.window.log_autoscroll.set(False)
        text.yview('60.0')
        self.root.update()
        anchor = text.get('@0,0 linestart', '@0,0 lineend')
        with patch('gamefixkit.market.request', return_value={'new_content': '\nnew tail', 'new_pos': 2010}):
            self.window.load_logs(live=True)
            self.wait()
        self.assertEqual(text.get('@0,0 linestart', '@0,0 lineend'), anchor)
        self.assertTrue(self.window.auto_logs.get())
        with patch('gamefixkit.market.request', return_value={'content': content, 'next_offset': 200, 'has_more': True, 'new_pos': 2010}):
            self.window.load_logs()
            self.wait()
        self.assertEqual(text.get('@0,0 linestart', '@0,0 lineend'), anchor)
        with patch('gamefixkit.market.request', return_value={'content': 'older\nolder two', 'next_offset': 202, 'has_more': False, 'new_pos': 2010}):
            self.window.load_logs(earlier=True)
            self.wait()
        self.assertEqual(text.get('@0,0 linestart', '@0,0 lineend'), anchor)
        self.calls.clear()
        self.window.log_scroll_toggle.invoke()
        self.root.update()
        self.assertGreater(text.yview()[1], .99)
        self.assertFalse(self.calls)

    def test_log_invalid_metadata_does_not_replace_content_or_commit_new_task(self):
        self.tasks = [{**task_values(), 'id': 0}, {**task_values(), 'id': 1}]
        self.window.load_log_tasks()
        self.wait()
        original = self.window.log_text.get('1.0', 'end-1c')
        self.window.log_task.current(1)
        with patch('gamefixkit.market.request', return_value={'content': 'wrong data', 'next_offset': -1, 'has_more': False}):
            self.window.load_logs()
            self.wait()
        self.assertEqual(self.window.log_task_id, 0)
        self.assertEqual(self.window.log_text.get('1.0', 'end-1c'), original)

    def test_live_logs_append_history_prepend_and_clear_is_confirmed(self):
        self.tasks = [{**task_values(), "id": 0}]
        self.window.load_log_tasks()
        self.wait()
        self.window.load_logs(live=True)
        self.wait()
        self.assertIn(("/api/logs?task_id=0&from_pos=11", "GET", None), self.calls)
        self.assertEqual(self.window.log_position, 20)
        self.assertIn("fixture log\nnew line", self.window.log_text.get("1.0", "end"))
        with patch("gamefixkit.market.request", return_value={"content": "older", "next_offset": 2, "has_more": False}):
            self.window.load_logs(earlier=True)
            self.wait()
        self.assertTrue(self.window.log_text.get("1.0", "end").startswith("older\nfixture log"))
        self.assertEqual(self.window.log_position, 20)
        self.calls.clear()
        with patch("gamefixkit.market.messagebox.askyesno", return_value=False):
            self.window.clear_logs()
        self.assertFalse(self.calls)
        self.window.clear_logs()
        self.wait()
        self.assertIn(("/api/logs?task_id=0", "DELETE", None), self.calls)

    def test_log_truncation_and_polling_do_not_touch_other_pages(self):
        self.tasks = [{**task_values(), "id": 0}]
        self.window.load_log_tasks()
        self.wait()
        with patch("gamefixkit.market.request", return_value={"new_content": "", "new_pos": 0}):
            self.window.load_logs(live=True)
            self.wait()
        self.assertEqual(self.window.log_position, 0)
        self.assertEqual(self.window.log_text.get("1.0", "end-1c"), "")
        self.window.current_page = "accounts"
        self.calls.clear()
        self.window._refresh_logs()
        self.window._refresh_dashboard()
        self.assertFalse(self.calls)
        self.window.auto_logs.set(False)
        self.window._schedule_logs()
        self.assertIsNone(self.window.log_timer)
        self.window.auto_dashboard.set(False)
        self.window.auto_tasks.set(False)
        self.window.results.auto_refresh.set(False)
        self.window._schedule_dashboard()
        self.assertIsNone(self.window.dashboard_timer)

    def test_result_sorting_insights_and_details(self):
        results = self.window.results
        results.sort_by.set("价格")
        results.sort_order.set("升序")
        results.load_page(1)
        self.wait()
        query = next(path for path, _method, _payload in reversed(self.calls) if "page=" in path)
        self.assertIn("sort_by=price", query)
        self.assertIn("sort_order=asc", query)
        results.table.selection_set("0")
        self.root.update()
        self.assertIn("商品ID", results.reason.get("1.0", "end"))
        results.load_insights()
        self.wait()
        self.assertIn("最低价：¥2,500", results.insights.get("1.0", "end"))
        self.assertIn("2026-11-09", results.insights.get("1.0", "end"))

    def test_chinese_details_and_lazy_raw_record_are_read_only_and_complete(self):
        results = self.window.results
        record = full_record()
        record["商品信息"]["商品描述"] = "长描述" * 25_000 + "尾部仍可读取"
        results._show_page(1, [record], 1, selected_id="123")
        self.root.update()
        self.calls.clear()
        self.assertIn("演示卖家", results.seller_details.get("1.0", "end"))
        self.assertIn("原分析是否推荐：不推荐", results.analysis_details.get("1.0", "end"))
        self.assertIn("结论：通过", results.analysis_details.get("1.0", "end"))
        self.assertIn("原始", results.reason.get("1.0", "end"))
        self.assertIn("打开「原始」", results.raw_details.get("1.0", "end"))
        results.record_tabs.select(3)
        self.root.update()
        restored = json.loads(results.raw_details.get("1.0", "end-1c"))
        self.assertEqual(restored, record)
        self.assertTrue(restored["商品信息"]["商品描述"].endswith("尾部仍可读取"))
        self.assertFalse(self.calls)
        for widget in (results.reason, results.seller_details, results.analysis_details, results.raw_details):
            self.assertEqual(str(widget.cget("state")), "disabled")

    def test_expanded_details_reuse_and_update_without_stale_seller_or_analysis(self):
        results = self.window.results
        results._show_page(1, [full_record()], 1, selected_id="123")
        results.record_tabs.select(1)
        results.expand_record_details()
        self.root.update()
        window = results.record_window
        self.assertEqual(results.expanded_record.index(results.expanded_record.select()), 1)
        self.assertIn("演示卖家", results.expanded_record.seller_details.get("1.0", "end"))
        results.expand_record_details()
        self.assertIs(results.record_window, window)
        for size in ("720x600", "480x360"):
            window.geometry(size)
            for index, name in enumerate(("reason", "seller_details", "analysis_details", "raw_details")):
                results.expanded_record.select(index)
                self.root.update()
                widget = getattr(results.expanded_record, name)
                self.assertTrue(widget.winfo_ismapped())
                self.assertGreater(widget.winfo_width(), 300)
                self.assertGreater(widget.winfo_height(), 150)
        results._show_page(1, [{"商品信息": {"商品ID": "new", "商品标题": "另一商品"}}], 1, selected_id="new")
        self.root.update()
        self.assertNotIn("演示卖家", results.seller_details.get("1.0", "end"))
        self.assertNotIn("演示卖家", results.expanded_record.seller_details.get("1.0", "end"))
        self.assertNotIn("维修历史", results.expanded_record.analysis_details.get("1.0", "end"))
        results._show_page(1, [], 1)
        self.assertIn("选择商品", results.reason.get("1.0", "end"))
        window.destroy()
        results.expand_record_details()
        self.assertTrue(results.record_window.winfo_exists())

    def test_live_update_keeps_detail_tab_and_scroll_position_for_same_product(self):
        results = self.window.results
        record = full_record()
        record["卖家信息"]["卖家收到的评价列表"] = [{"评价内容": f"第 {index} 条演示评价"} for index in range(100)]
        results._show_page(1, [record], 1, selected_id="123")
        results.record_tabs.select(1)
        results.expand_record_details()
        self.root.update()
        view = results.expanded_record
        view.seller_details.yview_moveto(.5)
        self.root.update()
        before = view.seller_details.yview()[0]
        self.assertGreater(before, .2)
        newer = copy.deepcopy(record)
        newer["商品信息"]["当前售价"] = 3100
        results._show_page(1, [newer], 1, selected_id="123")
        self.root.update()
        self.assertEqual(results.record_tabs.index(results.record_tabs.select()), 1)
        self.assertAlmostEqual(view.seller_details.yview()[0], before, places=2)
        self.assertIn("当前售价：3100", results.reason.get("1.0", "end"))

    def test_price_curve_expands_and_resets_when_results_change(self):
        results = self.window.results
        results.load_insights()
        self.wait()
        self.assertEqual(results.trend.points, [("2026-11-09", 3000.0, None)])
        self.assertEqual(results.details.index(results.details.select()), 2)
        results.expand_trend()
        self.root.update()
        window = results.chart_window
        self.assertEqual(results.expanded_trend.points, results.trend.points)
        self.assertGreaterEqual(results.expanded_trend.winfo_width(), 480)
        results.expand_trend()
        self.assertIs(results.chart_window, window)
        results.load_page(1)
        self.wait()
        self.assertEqual(results.trend.points, [])
        self.assertEqual(results.expanded_trend.points, [])
        window.destroy()
        results.expand_trend()
        self.assertTrue(results.chart_window.winfo_exists())

    def test_bad_price_response_preserves_chart_and_statistics(self):
        results = self.window.results
        results.load_insights()
        self.wait()
        before_points = list(results.trend.points)
        before_text = results.insights.get("1.0", "end")
        for data in (
            {"daily_trend": [{"day": "2026-11-09", "avg_price": -1}]},
            {"daily_trend": [], "market_summary": {"sample_count": True}},
            {"daily_trend": [], "latest_snapshot_at": []},
        ):
            with self.subTest(data=data), patch("gamefixkit.shopping.request", return_value=data):
                results.load_insights()
                self.wait()
            self.assertEqual(results.trend.points, before_points)
            self.assertEqual(results.insights.get("1.0", "end"), before_text)
            self.assertIn("格式不兼容", results.status.get())
            self.assertFalse(results.busy)

    def test_full_filtered_export_and_raw_download_are_atomic(self):
        results = self.window.results
        with tempfile.TemporaryDirectory(prefix="gamefixkit-export-") as folder:
            target = Path(folder) / "result.csv"
            results.filter.set("AI 推荐")
            results.include_hidden.set(True)
            with patch("gamefixkit.shopping.filedialog.asksaveasfilename", return_value=str(target)), \
                    patch("gamefixkit.shopping.request", return_value='商品标题,原因\n=1+1,@SUM(A1)\n'.encode()) as request:
                results.export_results()
                self.wait()
            self.assertIn("ai_recommended_only=true", request.call_args.args[0])
            self.assertIn("include_hidden=true", request.call_args.args[0])
            self.assertTrue(request.call_args.kwargs["raw"])
            self.assertIn("'=1+1", target.read_text(encoding="utf-8-sig"))
            self.assertIn("'@SUM(A1)", target.read_text(encoding="utf-8-sig"))
            original = target.read_bytes()
            with patch("gamefixkit.shopping.filedialog.asksaveasfilename", return_value=str(target)), \
                    patch("gamefixkit.shopping.request", return_value=b'{"fixture":1}\n') as request:
                results.export_results(raw_jsonl=True)
                self.wait()
            self.assertIn("/api/results/files/", request.call_args.args[0])
            self.assertEqual(target.read_bytes(), b'{"fixture":1}\n')
            target.write_bytes(original)
            with patch("gamefixkit.shopping.filedialog.asksaveasfilename", return_value=str(target)), \
                    patch("gamefixkit.shopping.request", return_value=b'fixture'), \
                    patch("gamefixkit.shopping.os.replace", side_effect=OSError("fixture occupied")):
                results.export_results()
                self.wait()
            self.assertEqual(target.read_bytes(), original)
            self.assertEqual(list(Path(folder).iterdir()), [target])

    def test_result_deletion_and_export_cancellation_do_not_write(self):
        results = self.window.results
        self.calls.clear()
        with patch("gamefixkit.shopping.messagebox.askyesno", return_value=False):
            results.delete_results()
        with patch("gamefixkit.shopping.filedialog.asksaveasfilename", return_value=""):
            results.export_results()
        self.assertFalse(self.calls)
        with patch("gamefixkit.shopping.messagebox.askyesno", return_value=True):
            results.delete_results()
            self.wait()
        self.assertIn(("/api/results/files/" + shopping.EXAMPLE, "DELETE", None), self.calls)

    def test_dashboard_result_link_and_invalid_filename(self):
        self.tasks = [{**task_values(), "id": 0, "is_running": False}]
        self.window.load_tasks()
        self.wait()
        data = copy.deepcopy(self.dashboard)
        data["task_summaries"] = [{"task_id": 0, "is_running": False, "filename": shopping.EXAMPLE, "recommended_items": 3}]
        data["focus_file"] = shopping.EXAMPLE
        self.window._show_dashboard(data)
        self.assertEqual(str(self.window.task_table.set("0", "recommended")), "3")
        self.window.task_table.selection_set("0")
        self.root.update()
        self.window.open_task_results()
        self.wait()
        self.assertEqual(self.window.current_page, "results")
        self.assertEqual(self.window.results.filename.get(), shopping.EXAMPLE)
        data["focus_file"] = "../unsafe.jsonl"
        with self.assertRaises(ValueError):
            self.window._show_dashboard(data)
        self.assertEqual(self.window.focus_file, shopping.EXAMPLE)

    def test_polling_timers_are_cancelled_on_destroy(self):
        self.window._schedule_logs()
        self.window._schedule_dashboard()
        timers = (self.window.log_timer, self.window.dashboard_timer, self.window.schedule_timer)
        self.assertTrue(all(timers))
        self.window.destroy()
        pending = self.root.tk.call("after", "info")
        self.assertTrue(all(timer not in pending for timer in timers))

    def test_task_refresh_keeps_draft_and_patch_only_sends_edited_fields(self):
        self.tasks = [{**task_values(), "id": 0, "cron": "*/5 * * * *", "enabled": True,
                       "account_strategy": "fixed", "account_state_file": "state/sample.json"}]
        self.window.select_page("tasks")
        self.wait()
        self.window.task_table.selection_set("0")
        self.root.update()
        self.window.task_form.inputs["max_price"].set("3500")
        self.tasks[0].update(task_name="服务端新名称", enabled=False, is_running=True,
                             next_run_at="2026-11-10T08:00:00+08:00")
        self.calls.clear()
        with patch("gamefixkit.market.messagebox.askyesno") as confirm:
            self.window._refresh_dashboard()
            self.wait()
            confirm.assert_not_called()
        self.assertEqual(self.window.task_form.inputs["task_name"].get(), "RTX 4070 SUPER")
        self.assertEqual(self.window.task_form.inputs["max_price"].get(), "3500")
        self.assertEqual(self.window.task_table.set("0", "state"), "运行中")
        self.assertEqual(self.window.task_table.set("0", "enabled"), "已停用")
        self.assertTrue(all(method == "GET" for _path, method, _payload in self.calls))
        self.calls.clear()
        self.window.save_task()
        self.wait()
        self.assertIn(("/api/tasks/0", "PATCH", {"max_price": "3500", "account_strategy": "fixed", "account_state_file": "state/sample.json"}), self.calls)
        self.assertEqual(self.tasks[0]["task_name"], "服务端新名称")
        self.assertFalse(self.tasks[0]["enabled"])

    def test_task_refresh_failure_and_deleted_task_preserve_unsaved_edit(self):
        self.tasks = [{**task_values(), "id": 0}]
        self.window.select_page("tasks")
        self.wait()
        self.window.task_table.selection_set("0")
        self.root.update()
        self.window.task_form.inputs["max_pages"].set("unfinished")
        with patch("gamefixkit.market.request", side_effect=OSError("fixture secret")):
            self.window.load_tasks(preserve_edits=True)
            self.wait()
        self.assertIn("过期", self.window.task_refresh_status.get())
        self.assertTrue(self.window.task_table.exists("0"))
        self.tasks = []
        self.window.load_tasks(preserve_edits=True)
        self.wait()
        self.assertEqual(self.window.task_id, 0)
        self.assertEqual(self.window.task_form.inputs["max_pages"].get(), "unfinished")
        self.window.task_form.inputs["max_pages"].set("3")
        self.calls.clear()
        with self.assertRaisesRegex(ValueError, "删除"):
            self.window.save_task()
        self.assertFalse(self.calls)

    def test_task_toggle_is_confirmed_and_does_not_save_other_edits(self):
        self.tasks = [{**task_values(), "id": 0, "enabled": False, "cron": "*/5 * * * *", "account_strategy": "rotate"}]
        self.window.select_page("tasks")
        self.wait()
        self.window.task_table.selection_set("0")
        self.root.update()
        self.window.task_form.inputs["max_price"].set("3500")
        self.calls.clear()
        with patch("gamefixkit.market.messagebox.askyesno", return_value=False):
            self.window.toggle_task_enabled()
        self.assertFalse(self.calls)
        self.window.toggle_task_enabled()
        self.wait()
        writes = [(path, method, payload) for path, method, payload in self.calls if method != "GET"]
        self.assertEqual(writes, [("/api/tasks/0", "PATCH", {"enabled": True, "account_strategy": "rotate", "account_state_file": None})])
        self.assertEqual(self.window.task_form.inputs["max_price"].get(), "3500")
        self.assertEqual(self.tasks[0]["max_price"], "")

    def test_notebook_navigation_loads_page_and_hidden_workspace_does_not_poll(self):
        self.window.tabs.select(self.window.pages["accounts"])
        self.wait()
        self.assertEqual(self.window.current_page, "accounts")
        self.assertEqual(len(self.window.account_table.get_children()), 1)
        self.window.select_page("logs")
        self.wait()
        self.window.active = False
        self.calls.clear()
        self.window._refresh_logs()
        for page in ("tasks", "results", "dashboard"):
            self.window.current_page = page
            self.window._refresh_dashboard()
        self.assertFalse(self.calls)

    def test_live_results_keep_filters_page_selection_and_details_tab(self):
        results = self.window.results
        results.sort_by.set("价格")
        results.sort_order.set("升序")
        results.load_page(2)
        self.wait()
        results.table.selection_set("0")
        self.root.update()
        selected = copy.deepcopy(results.items[0])
        added = {"商品信息": {"商品ID": "new", "商品标题": "新增候选"}}
        self.calls.clear()
        def changed(path, *args, **kwargs):
            data = self.api(path, *args, **kwargs)
            if "page=" in path:
                data["items"] = [added, selected]
            return data
        with patch("gamefixkit.shopping.request", side_effect=changed):
            self.window._refresh_dashboard()
            self.wait()
        self.assertEqual(results.page, 2)
        self.assertEqual(results._selected()["商品信息"]["商品ID"], "123")
        self.assertEqual(results.details.index(results.details.select()), 0)
        self.assertIn("型号符合", results.reason.get("1.0", "end"))
        self.assertIn("sort_by=price&sort_order=asc", next(path for path, _m, _p in self.calls if "page=" in path))
        self.assertTrue(results.trend.points)
        self.assertTrue(all(method == "GET" for _path, method, _payload in self.calls))
        before = copy.deepcopy(results.items)
        with patch("gamefixkit.shopping.request", side_effect=OSError("fixture secret")):
            results.load_files(live=True)
            self.wait()
        self.assertEqual(results.items, before)
        self.assertEqual(results._selected()["商品信息"]["商品ID"], "123")
        self.assertNotIn("secret", results.status.get())

    def test_live_results_clamp_removed_last_page_and_clear_deleted_result(self):
        results = self.window.results
        results.load_page(2)
        self.wait()
        self.calls.clear()
        def fewer(path, *args, **kwargs):
            data = self.api(path, *args, **kwargs)
            if "page=" in path:
                data["total_items"] = 1
            return data
        with patch("gamefixkit.shopping.request", side_effect=fewer):
            results.load_files(live=True)
            self.wait()
        self.assertEqual(results.page, 1)
        self.assertTrue(any("page=2" in path for path, _m, _p in self.calls))
        self.assertTrue(any("page=1" in path for path, _m, _p in self.calls))
        def deleted(path, *args, **kwargs):
            return {"files": []} if path == "/api/results/files" else self.api(path, *args, **kwargs)
        with patch("gamefixkit.shopping.request", side_effect=deleted):
            results.load_files(live=True)
            self.wait()
        self.assertEqual(results.filename.get(), "")
        self.assertFalse(results.items)
        self.assertFalse(results.trend.points)

    def test_settings_tests_honor_clear_fields_without_saving_secrets(self):
        self.window.loaded_settings["ai"] = {}
        form = self.window.ai_form
        form.inputs["OPENAI_API_KEY"].set("unsaved fixture key")
        form.clear_fields["PROXY_URL"].set(True)
        with patch("gamefixkit.market.request", return_value={"success": True}) as request:
            self.window.test_settings("ai", form)
            self.wait()
        self.assertEqual(request.call_count, 1)
        path, method, payload = request.call_args.args
        self.assertEqual((path, method), ("/api/settings/ai/test", "POST"))
        self.assertEqual(payload["OPENAI_API_KEY"], "unsaved fixture key")
        self.assertEqual(payload["PROXY_URL"], "")
        self.assertTrue(form.modified())
        self.assertNotIn("fixture key", self.window.status.get())
        form.clear_fields["OPENAI_API_KEY"].set(True)
        with patch("gamefixkit.market.request") as request, self.assertRaisesRegex(ValueError, "回退"):
            self.window.test_settings("ai", form)
        request.assert_not_called()
        self.window.loaded_settings["notifications"] = {}
        self.window.notifications_form.clear_fields["BARK_URL"].set(True)
        with patch("gamefixkit.market.request", return_value={"results": {"bark": {"success": False}}}) as request:
            self.window.test_settings("notifications", self.window.notifications_form)
            self.wait()
        self.assertEqual(request.call_args.args[2]["settings"]["BARK_URL"], "")
        self.assertNotIn("NTFY_TOPIC_URL", request.call_args.args[2]["settings"])

    def test_blacklist_multiline_confirm_cancel_and_empty_rules(self):
        results = self.window.results
        path = f"/api/results/{shopping.EXAMPLE}/blacklist-rules"
        def api(endpoint, method="GET", payload=None, **kwargs):
            if endpoint == path:
                self.calls.append((endpoint, method, copy.deepcopy(payload)))
                return {"keywords": ["维修", "配件"]}
            return self.api(endpoint, method, payload, **kwargs)
        for value in (None, ["维修", "配件"], []):
            with self.subTest(value=value), patch("gamefixkit.shopping.request", side_effect=api), \
                    patch("gamefixkit.shopping.BlacklistEditor") as editor:
                editor.return_value.result = value
                self.calls.clear()
                results.edit_blacklist()
                self.wait()
            self.assertFalse(results.blacklist_editing)
            writes = [(method, payload) for endpoint, method, payload in self.calls if endpoint == path and method != "GET"]
            self.assertEqual(writes, [] if value is None else [("PUT", {"keywords": value})])

    def test_generation_progress_can_resume_and_does_not_overwrite_a_new_draft(self):
        values = task_values()
        values.update(decision_mode="ai", description="原始需求", enabled=False)
        self.window.generated_form = values.copy()
        self.window.generated_payload = market.task_payload(values)
        self.window.task_form.set(values)
        self.window._show_generation({"job": {"job_id": "demo", "status": "running", "steps": [
            {"key": "llm", "status": "running"}]}})
        self.assertIn("调用 AI 生成标准：进行中", self.window.generation_text.get("1.0", "end"))
        self.window.generation_window.destroy()
        with patch("gamefixkit.market.request", side_effect=OSError("fixture secret")):
            self.window.generation_progress()
            self.wait()
        self.assertEqual(self.window.job_id, "demo")
        self.assertIn("状态读取中断", self.window.generation_details)
        self.assertNotIn("secret", self.window.generation_details)
        self.window.task_form.inputs["task_name"].set("另一份草稿")
        self.window.task_form.inputs["max_pages"].set("unfinished")
        self.tasks = [{**values, "id": 0}]
        def completed(path, *args, **kwargs):
            return {"job": {"job_id": "demo", "status": "completed", "task": {"id": 0}}} if path.endswith("/generate-jobs/demo") else self.api(path, *args, **kwargs)
        with patch("gamefixkit.market.request", side_effect=completed):
            self.window.generation_progress()
            self.wait()
        self.assertIsNone(self.window.job_id)
        self.assertIsNone(self.window.task_id)
        self.assertEqual(self.window.task_form.inputs["task_name"].get(), "另一份草稿")
        self.assertEqual(self.window.task_form.inputs["max_pages"].get(), "unfinished")
        self.assertTrue(self.window.task_table.exists("0"))

    def test_generation_rejects_other_jobs_and_reports_schedule_failure_without_retry(self):
        values = task_values()
        self.window.generated_form = values.copy()
        self.window.generated_payload = market.task_payload(values)
        self.window._show_generation({"job": {"job_id": "demo", "status": "queued"}})
        with self.assertRaises(ValueError):
            self.window._show_generation({"job": {"job_id": "other", "status": "completed", "task": {"id": 0}}})
        self.assertEqual(self.window.job_id, "demo")
        with patch("gamefixkit.market.request", side_effect=OSError("fixture secret")) as request:
            self.window._show_generation({"job": {"job_id": "demo", "status": "completed", "task": {"id": 0}}})
            self.wait()
        self.assertEqual(request.call_count, 1)
        self.assertIn("设置未确认", self.window.generation_details)
        self.assertNotIn("secret", self.window.generation_details)

    def test_invalid_price_insights_recovers_and_rule_hidden_item_cannot_restore(self):
        results = self.window.results
        with patch("gamefixkit.shopping.request", return_value={"daily_trend": "bad"}):
            results.load_insights()
            self.wait()
        self.assertFalse(results.busy)
        self.assertIn("格式不兼容", results.status.get())
        results.table.selection_set("0")
        self.root.update()
        results.items[0]["_hidden_reason"] = "rule"
        results._update_buttons()
        self.assertEqual(str(results.item_actions[1].cget("state")), "disabled")
        self.calls.clear()
        results.change_status("active")
        self.assertFalse(self.calls)

    def test_dashboard_failure_keeps_previous_snapshot_and_restores_controls(self):
        self.window.load_tasks()
        self.wait()
        before = self.window.dashboard_metrics.get()
        activities = [self.window.dashboard_activity.item(key, "values") for key in self.window.dashboard_activity.get_children()]
        for error in (OSError("fixture secret"), ValueError("HTTP 404 fixture secret")):
            with self.subTest(error=type(error).__name__), patch("gamefixkit.market.request", side_effect=error):
                self.window.load_dashboard()
                self.wait()
            self.assertEqual(self.window.dashboard_metrics.get(), before)
            self.assertEqual([self.window.dashboard_activity.item(key, "values") for key in self.window.dashboard_activity.get_children()], activities)
            self.assertIn("可能已过期", self.window.dashboard_status.get())
            self.assertNotIn("secret", self.window.status.get())
            self.assertTrue(all("disabled" not in button.state() for button in self.window.actions))

    def test_dashboard_rejects_invalid_response_without_partial_updates(self):
        self.window.load_tasks()
        self.wait()
        before = self.window.dashboard_metrics.get()
        invalid = []
        for key, value in (("scanned_items", -1), ("enabled_tasks", True), ("last_updated_at", "bad time"), ("ai_recommended_items", True)):
            data = copy.deepcopy(self.dashboard)
            data["summary"][key] = value
            invalid.append(data)
        invalid.extend(({}, {**self.dashboard, "recent_activities": [None]},
                        {**self.dashboard, "task_summaries": [{"task_id": 0, "is_running": "yes"}]}))
        for data in invalid:
            with self.subTest(data=data), patch("gamefixkit.market.request", return_value=data):
                self.window.load_dashboard()
                self.wait()
            self.assertEqual(self.window.dashboard_metrics.get(), before)
            self.assertIn("可能已过期", self.window.dashboard_status.get())
            self.assertIn("格式不兼容", self.window.status.get())

    def test_dashboard_empty_state_and_missing_endpoint_leave_tasks_usable(self):
        self.dashboard["summary"] = dict.fromkeys(self.dashboard["summary"], 0)
        self.dashboard["summary"]["last_updated_at"] = None
        self.dashboard["recent_activities"] = []
        self.window.load_tasks()
        self.wait()
        self.assertIn("累计商品 0", self.window.dashboard_metrics.get())
        self.assertIn("暂无最近活动", self.window.activity_hint.get())
        self.assertIn("暂无时间", self.window.dashboard_status.get())
        self.tasks = [{**task_values(), "id": 0, "is_running": False}]
        def older_service(path, *args, **kwargs):
            if path == "/api/dashboard/summary":
                raise ValueError("HTTP 404")
            return self.api(path, *args, **kwargs)
        with patch("gamefixkit.market.request", side_effect=older_service):
            self.window.load_tasks()
            self.wait()
        self.assertTrue(self.window.task_table.exists("0"))
        self.assertIn("刷新失败", self.window.dashboard_status.get())
        self.window.task_table.selection_set("0")
        self.root.update()
        self.assertEqual(self.window.task_id, 0)

    def test_secret_preservation_and_explicit_clear(self):
        self.window.load_settings("ai", self.window.ai_form)
        self.wait()
        self.window.ai_form.inputs["OPENAI_MODEL_NAME"].set("new-model")
        self.window.save_settings("ai", self.window.ai_form)
        self.wait()
        saved = next(payload for path, method, payload in self.calls if method == "PUT")
        self.assertNotIn("OPENAI_API_KEY", saved)
        self.assertEqual(saved["OPENAI_MODEL_NAME"], "new-model")
        self.window.ai_form.clear_fields["OPENAI_API_KEY"].set(True)
        self.window.save_settings("ai", self.window.ai_form)
        self.wait()
        self.assertEqual(self.settings["OPENAI_API_KEY"], "")

    def test_ai_generation_progress_uses_job_endpoint(self):
        values = task_values()
        values.update(decision_mode="ai", description="型号 RTX 4070 SUPER，外观完整",
                      enabled=False, cron="*/5 * * * *", account_strategy="fixed", account_state_file="state/sample.json")
        self.window.task_form.set(values)
        def generated(path, method="GET", payload=None, **kwargs):
            if path == "/api/tasks/generate":
                self.assertIsNone(payload["cron"])
                return {"job": {"job_id": "demo", "status": "queued"}}
            if path == "/api/tasks/generate-jobs/demo":
                self.tasks = [{**values, "id": 0}]
                return {"job": {"job_id": "demo", "status": "completed", "task": {"id": 0}}}
            return self.api(path, method, payload, **kwargs)
        with patch("gamefixkit.market.request", side_effect=generated):
            self.window.save_task()
            self.wait()
            self.assertEqual(self.window.job_id, "demo")
            self.window.generation_progress()
            self.wait()
            self.assertIsNone(self.window.job_id)
            self.assertFalse(self.tasks[0]["enabled"])
            self.assertEqual(self.tasks[0]["cron"], "*/5 * * * *")
            self.assertEqual(self.tasks[0]["account_strategy"], "fixed")
            self.assertEqual(self.tasks[0]["account_state_file"], "state/sample.json")

    def test_service_start_is_explicit_and_loopback_only(self):
        with patch("gamefixkit.market.Path.is_file", return_value=True), \
                patch("gamefixkit.market.socket.create_connection", side_effect=ConnectionRefusedError), \
                patch("gamefixkit.market.core.app_paths") as paths, \
                patch("gamefixkit.market.subprocess.Popen") as process:
            process.return_value.poll.return_value = None
            connection_before = self.window.connection.get()
            self.window.start_service()
            self.wait()
            self.assertEqual(self.window.connection.get(), connection_before)
            command = process.call_args.args[0]
            self.assertEqual(command[-4:], ["--host", "127.0.0.1", "--port", "8000"])
            self.assertEqual(paths.return_value.logs.__truediv__.call_args.args[0], "goofish-server.log")
            self.window.start_service()
            self.wait()
            self.assertEqual(process.call_count, 1)

    def test_failed_notification_channel_is_not_reported_as_success(self):
        self.window.loaded_settings["notifications"] = {}
        with patch("gamefixkit.market.request", return_value={"results": {"bark": {"success": False}}}):
            self.window.test_settings("notifications", self.window.notifications_form)
            self.wait()
        self.assertIn("测试未通过", self.window.status.get())

    def test_navigation_preserves_unsaved_task_and_close_can_be_cancelled(self):
        self.window.task_form.inputs["max_price"].set("3200")
        self.window.select_page("tasks")
        self.wait()
        self.window.task_form.inputs["max_price"].set("3300")
        self.window.select_page("results")
        self.window.select_page("tasks")
        self.assertEqual(self.window.task_form.inputs["max_price"].get(), "3300")
        with patch("gamefixkit.market.messagebox.askyesno", return_value=False):
            self.assertFalse(self.window.confirm_close())
            self.window.new_task()
        self.assertEqual(self.window.task_form.inputs["max_price"].get(), "3300")

    def test_request_disables_editing_then_restores_it(self):
        self.window.load_accounts()
        self.assertEqual(str(self.window.task_form.controls["task_name"].cget("state")), "disabled")
        self.wait()
        self.assertEqual(str(self.window.task_form.controls["task_name"].cget("state")), "normal")

    def test_main_window_has_two_embedded_workspaces(self):
        from gamefixkit.ui import GameFixApp
        self.top.destroy()
        app = GameFixApp(self.root)
        app.show_market("tasks")
        self.window = app.market_panel
        self.wait()
        self.window.task_form.inputs["max_price"].set("3400")
        original = app.market_panel
        app.show_environment()
        app.show_market("results")
        self.assertIs(app.market_panel, original)
        self.assertEqual(self.window.task_form.inputs["max_price"].get(), "3400")
        self.assertEqual(app.current_workspace, "market")
        self.assertEqual(len(app.navigation), 10)
        self.assertEqual(set(app.navigation) - {"environment"}, set(market.PAGE_TITLES))
        self.assertEqual(len([child for child in self.root.winfo_children()
                              if isinstance(child, tk.Toplevel)]), 0)

    def test_navigation_while_loading_reads_the_new_page_afterward(self):
        self.window.select_page("tasks")
        self.window.select_page("accounts")
        self.wait()
        self.assertEqual(len(self.window.account_table.get_children()), 1)

    def test_account_log_prompt_and_result_actions(self):
        self.window.load_accounts()
        self.wait()
        self.window.account_table.selection_set("0")
        self.root.update()
        with patch("gamefixkit.market.filedialog.askopenfilename", return_value="sample.json"), \
                patch("builtins.open", return_value=io.StringIO('{"cookies": []}')):
            self.window.import_account()
        self.wait()
        self.assertTrue(any(path == "/api/accounts/sample" and method == "PUT" for path, method, _ in self.calls))
        self.window.load_log_tasks()
        self.wait()
        self.tasks = [{**task_values(), "id": 0, "is_running": False}]
        self.window.load_log_tasks()
        self.wait()
        self.window.load_logs()
        self.wait()
        self.assertIn("fixture log", self.window.log_text.get("1.0", "end"))
        self.window.load_prompts()
        self.wait()
        self.window.open_prompt()
        self.wait()
        self.assertIn("sample criteria", self.window.prompt_text.get("1.0", "end"))
        self.window.save_prompt()
        self.wait()
        results = self.window.results
        results.next.invoke()
        self.wait()
        self.assertEqual(results.page, 2)
        results.table.selection_set("0")
        self.root.update()
        self.assertIn("型号符合", results.reason.get("1.0", "end"))
        results.change_status("hidden")
        self.wait()
        self.assertTrue(any(method == "PATCH" and path.endswith("/status") for path, method, _ in self.calls))

    def test_error_recovers_controls_and_pending_close(self):
        with patch("gamefixkit.market.request", side_effect=OSError("secret")):
            self.window.load_accounts()
            self.wait()
        self.assertNotIn("secret", self.window.status.get())
        self.assertTrue(all("disabled" not in button.state() for button in self.window.actions))
        self.window.load_tasks()
        self.window.destroy()
        self.root.update()
        self.assertFalse(self.errors)
