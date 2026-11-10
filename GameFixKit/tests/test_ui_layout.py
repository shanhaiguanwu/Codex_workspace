"""原生布局回归：日志与检测列表在支持的窗口尺寸下均可阅读。"""

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk
import unittest
import os
import tempfile
from unittest.mock import patch

from gamefixkit.ui import GameFixApp
from gamefixkit.local_analysis import LocalAnalysis


class EnvironmentLayoutTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory(prefix="gamefixkit-layout-test-"))
        self.enterContext(patch.dict(os.environ, {"GAMEFIX_HOME": directory}))
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        self.app = GameFixApp(self.root)

    def assert_readable_log(self):
        log = self.app.log_text
        line_height = tkfont.Font(root=self.root, font=log.cget("font")).metrics("linespace")
        padding = 2 * sum(int(log.cget(option)) for option in ("pady", "borderwidth", "highlightthickness"))
        self.assertGreaterEqual(log.winfo_height() - padding, 6 * line_height,
                                "日志区应能同时显示至少六行文字")

    def test_log_and_findings_remain_readable_after_window_resize(self):
        for size in ("1280x820", "1000x680", "1280x820"):
            with self.subTest(size=size):
                self.root.geometry(size)
                self.root.deiconify()
                self.root.update()
                self.assert_readable_log()
                row_height = int(ttk.Style(self.root).lookup("Treeview", "rowheight"))
                self.assertGreaterEqual(self.app.tree.winfo_height(), 3 * row_height,
                                        "检测列表仍应保留多行阅读空间")

    def test_splitter_cannot_collapse_the_log(self):
        self.root.geometry("1000x680")
        self.root.deiconify()
        self.root.update()
        splitter = self.app.log_text.master.master
        splitter.sash_place(0, 0, splitter.winfo_height() - 1)
        self.root.update()
        self.assert_readable_log()

    def test_market_result_actions_are_visible_without_resizing_panes(self):
        with patch("gamefixkit.market.request", return_value=[]), \
                patch("gamefixkit.shopping.request", return_value={"files": []}):
            self.app.show_market("results")
            for size in ("1280x820", "1000x680", "1280x820"):
                with self.subTest(size=size):
                    self.root.geometry(size)
                    self.root.deiconify()
                    self.root.update()
                    panel = self.app.market_panel
                    results = panel.results
                    controls = [results.previous, results.next, results.open, results.export, results.image_preview, results.thumbnail_load, results.expand_record, results.local_analyze,
                                results.blacklist, panel.status_label, *results.item_actions, *results.file_actions]
                    for control in controls:
                        self.assertTrue(control.winfo_ismapped(), control.cget("text"))
                        self.assertGreater(control.winfo_height(), 20, control.cget("text"))
                        self.assertLessEqual(control.winfo_rooty() + control.winfo_height(),
                                             self.root.winfo_rooty() + self.root.winfo_height(), control.cget("text"))
                        self.assertLessEqual(control.winfo_rootx() + control.winfo_width(),
                                             self.root.winfo_rootx() + self.root.winfo_width(), control.cget("text"))
                        self.assertGreaterEqual(control.winfo_width(), control.winfo_reqwidth(), control.cget("text"))

    def test_market_navigation_and_task_toolbar_fit_minimum_window(self):
        with patch("gamefixkit.market.request", return_value=[]), \
                patch("gamefixkit.shopping.request", return_value={"files": []}):
            self.root.geometry("1000x680")
            self.root.deiconify()
            for page in ("dashboard", "tasks", "accounts", "logs", "prompts", "ai", "notifications", "rotation"):
                self.app.show_market(page)
                self.root.update()
                panel = self.app.market_panel
                controls = list(self.app.navigation.values()) + [panel.status_label, panel.find_task_button]
                if page == "dashboard":
                    controls.append(panel.dashboard_expand)
                if page == "logs":
                    controls.append(panel.log_scroll_toggle)
                if page == "notifications":
                    panel.notification_results.set('最近一次通知测试：' + '；'.join(
                        f'{channel}：失败，请检查配置或服务日志' for channel in ('ntfy', 'Bark', '企业微信', 'PushPlus', 'Gotify', 'Telegram', 'Webhook')))
                    self.root.update()
                    controls.append(panel.notification_report)
                controls += [button for button in panel.actions if button.master.master == panel.pages[page]]
                for control in controls:
                    with self.subTest(page=page, text=control.cget("text")):
                        self.assertTrue(control.winfo_ismapped())
                        self.assertGreater(control.winfo_height(), 20)
                        self.assertLessEqual(control.winfo_rootx() + control.winfo_width(),
                                             self.root.winfo_rootx() + self.root.winfo_width())
                        self.assertLessEqual(control.winfo_rooty() + control.winfo_height(),
                                             self.root.winfo_rooty() + self.root.winfo_height())

    def test_task_finder_controls_fit_supported_window_sizes(self):
        with patch('gamefixkit.market.request', return_value=[]), \
                patch('gamefixkit.shopping.request', return_value={'files': []}):
            self.app.show_market('results')
            panel = self.app.market_panel
            panel.find_tasks()
            finder = panel.task_finder
            finder.tasks = []
            finder.render()
            for size in ('640x440', '480x360'):
                finder.geometry(size)
                self.root.update()
                for control in (finder.entry, finder.table, finder.open_button):
                    self.assertTrue(control.winfo_ismapped())
                    self.assertGreater(control.winfo_height(), 20)
                    self.assertLessEqual(control.winfo_rootx() + control.winfo_width(), finder.winfo_rootx() + finder.winfo_width())
                    self.assertLessEqual(control.winfo_rooty() + control.winfo_height(), finder.winfo_rooty() + finder.winfo_height())

    def test_local_analysis_controls_fit_supported_window_sizes(self):
        with patch('gamefixkit.market.request', return_value=[]), \
                patch('gamefixkit.shopping.request', return_value={'files': []}):
            self.app.show_market('results')
            view = LocalAnalysis(self.app.market_panel.results, {'商品信息': {'商品标题': '长标题' * 40, '商品ID': 'x' * 80}})
            for size in ('760x680', '560x640', '760x680'):
                view.geometry(size)
                self.root.update()
                for control in (*view.controls, view.criteria, view.result, view.save_button, view.start_button, view.stop_button,
                                view.models_button, view.test_button, view.vision_button):
                    self.assertTrue(control.winfo_ismapped())
                    self.assertGreater(control.winfo_height(), 20)
                    self.assertLessEqual(control.winfo_rootx() + control.winfo_width(), view.winfo_rootx() + view.winfo_width())
                    self.assertLessEqual(control.winfo_rooty() + control.winfo_height(), view.winfo_rooty() + view.winfo_height())
                    if isinstance(control, ttk.Button):
                        self.assertGreaterEqual(control.winfo_width(), control.winfo_reqwidth())

    def test_local_product_image_tab_preview_fits_small_window(self):
        with patch('gamefixkit.market.request', return_value=[]), \
                patch('gamefixkit.shopping.request', return_value={'files': []}):
            self.app.show_market('results')
            view = LocalAnalysis(self.app.market_panel.results, {'商品信息': {'商品标题': '演示商品',
                '商品图片列表': ['https://img.alicdn.com/a.webp']}})
            view.tabs.select(view.image_tab)
            view.photo = tk.PhotoImage(master=view, data=b'P6\n512 512\n255\n' + b'\xff\0\0' * 512 * 512, format='PPM')
            for size in ('760x680', '560x640'):
                view.geometry(size)
                self.root.update()
                view.resize_image()
                self.assertLessEqual(view.display_photo.width(), view.image_preview.winfo_width())
                self.assertLessEqual(view.display_photo.height(), view.image_preview.winfo_height())
                for control in (view.image_selector, view.image_load_button, view.image_clear_button, view.image_preview):
                    self.assertGreater(control.winfo_height(), 20)
                    self.assertLessEqual(control.winfo_rootx() + control.winfo_width(), view.winfo_rootx() + view.winfo_width())
                    self.assertLessEqual(control.winfo_rooty() + control.winfo_height(), view.winfo_rooty() + view.winfo_height())
