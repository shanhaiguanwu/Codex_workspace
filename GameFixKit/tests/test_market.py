import copy
import io
import time
import tkinter as tk
import unittest
from unittest.mock import patch

from gamefixkit import market, shopping


def task_values():
    values = {key: default for key, _label, _kind, default in market.TASK_FIELDS}
    values["keyword_rules"] = ["4070 SUPER"]
    return values


class MarketValidationTests(unittest.TestCase):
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
        self.calls = []
        self.tasks = []
        self.settings = {"OPENAI_MODEL_NAME": "old-model", "OPENAI_BASE_URL": "https://example.invalid/v1"}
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
            return [{"name": "sample", "path": "state/sample.json"}]
        if path.startswith("/api/accounts/") and method == "PUT":
            return {"message": "ok"}
        if path == "/api/settings/ai":
            if method == "PUT":
                self.settings.update(payload)
            return dict(self.settings)
        if path.startswith("/api/logs/tail?"):
            return {"content": "fixture log", "next_offset": 1, "has_more": False}
        if path == "/api/prompts":
            return ["sample.txt"]
        if path == "/api/prompts/sample.txt":
            return {"content": "sample criteria"}
        if path == "/api/results/files":
            return {"files": [shopping.EXAMPLE]}
        if path.startswith("/api/results/") and "page=" in path:
            return {"total_items": 21, "items": [{"商品信息": {"商品ID": "123", "商品标题": "RTX 4070 SUPER",
                    "当前售价": "3000", "商品链接": "https://www.goofish.com/item?id=123"},
                    "ai_analysis": {"reason": "型号符合"}}]}
        if path.startswith("/api/results/") and path.endswith("/status"):
            return {"message": "ok"}
        raise AssertionError((path, method))

    def test_native_task_create_edit_start_stop_delete(self):
        self.assertEqual(len(self.window.tabs.tabs()), 8)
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
                      enabled=False, cron="*/5 * * * *")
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
        self.assertEqual(len(app.navigation), 9)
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
