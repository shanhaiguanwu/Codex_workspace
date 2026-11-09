"""原生布局回归：日志与检测列表在支持的窗口尺寸下均可阅读。"""

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk
import unittest

from gamefixkit.ui import GameFixApp


class EnvironmentLayoutTests(unittest.TestCase):
    def setUp(self):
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
