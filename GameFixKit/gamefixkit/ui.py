"""tkinter 图形界面（个人版，保持简单）。

线程模型：所有耗时操作放后台线程；UI 只通过 queue + root.after 更新。
"""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import catalog, core, detect, repair
from .market import MonitorPanel, PAGE_TITLES
from .theme import COLORS, apply_theme

STATUS_TEXT = {"ok": "正常", "warn": "注意", "error": "异常", "info": "信息"}
STATUS_TAG = {"ok": "ok", "warn": "warn", "error": "error", "info": "info"}
CATEGORY_ORDER = ["运行库", "DirectX", ".NET", "系统服务", "网络", "系统"]


class GameFixApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.q: queue.Queue = queue.Queue()
        self.findings: dict[str, dict] = {}
        self.busy = False
        self.market_panel = None
        self.current_workspace = "environment"
        apply_theme(root)
        root.title(f"{catalog.APP_NAME} · 个人工作台")
        window_width = max(1000, min(1280, root.winfo_screenwidth() - 80))
        window_height = max(680, min(820, root.winfo_screenheight() - 100))
        root.geometry(f"{window_width}x{window_height}")
        root.minsize(1000, 680)
        self._build()
        self.poll_id = self.root.after(100, self._poll)
        self.root.bind("<Destroy>", self._on_destroy, add="+")
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.log("提示：体检只读；修复前会先备份并可回滚。未点「修复」不会改动系统。")
        if core.is_admin():
            self.log("已以管理员身份运行。")
        else:
            self.log("当前非管理员：修复系统项时会请求提权。")

    # ---------------------------------------------------------------- UI
    def _build(self) -> None:
        shell = ttk.Frame(self.root)
        shell.pack(fill="both", expand=True)
        rail = ttk.Frame(shell, style="Rail.TFrame", width=192, padding=(14, 20))
        rail.pack(side="left", fill="y")
        rail.pack_propagate(False)
        ttk.Label(rail, text=catalog.APP_NAME, style="Brand.TLabel").pack(anchor="w")
        ttk.Label(rail, text="个人工作台", style="Rail.TLabel", padding=(0, 4, 0, 22)).pack(anchor="w")
        self.navigation = {}
        ttk.Label(rail, text="环境工具", style="Rail.TLabel", padding=(8, 12, 0, 6)).pack(anchor="w")
        button = ttk.Button(rail, text="环境体检与修复", style="Selected.Nav.TButton", command=self.show_environment)
        button.pack(fill="x")
        self.navigation["environment"] = button
        ttk.Label(rail, text="闲鱼选品", style="Rail.TLabel", padding=(8, 22, 0, 6)).pack(anchor="w")
        for key in ("dashboard", "results", "tasks", "accounts"):
            self._navigation_button(rail, key)
        ttk.Label(rail, text="监控管理", style="Rail.TLabel", padding=(8, 22, 0, 6)).pack(anchor="w")
        for key in ("ai", "notifications", "rotation", "logs", "prompts"):
            self._navigation_button(rail, key)
        ttk.Label(rail, text="设置与数据保存在本机", style="Rail.TLabel", wraplength=160).pack(side="bottom", anchor="w", pady=10)
        self.main = ttk.Frame(shell, padding=(24, 20, 24, 12))
        self.main.pack(side="left", fill="both", expand=True)
        self.page_title = tk.StringVar(value="环境体检")
        self.page_hint = tk.StringVar(value="先了解运行环境，再选择需要处理的项目。")
        ttk.Label(self.main, textvariable=self.page_title, style="Title.TLabel").pack(anchor="w")
        ttk.Label(self.main, textvariable=self.page_hint, style="Muted.TLabel", padding=(0, 6, 0, 18)).pack(anchor="w")
        self.content = ttk.Frame(self.main)
        self.content.pack(fill="both", expand=True)
        self.environment_page = ttk.Frame(self.content)
        self.environment_page.pack(fill="both", expand=True)
        self._build_environment()

    def _navigation_button(self, parent, key):
        button = ttk.Button(parent, text=PAGE_TITLES[key], style="Nav.TButton", command=lambda: self.show_market(key))
        button.pack(fill="x")
        self.navigation[key] = button

    def _select_navigation(self, key):
        for name, button in self.navigation.items():
            button.configure(style="Selected.Nav.TButton" if name == key else "Nav.TButton")

    def show_environment(self):
        if self.market_panel is not None:
            self.market_panel.active = False
            self.market_panel.pack_forget()
        self.environment_page.pack(fill="both", expand=True)
        self.current_workspace = "environment"
        self.page_title.set("环境体检")
        self.page_hint.set("先了解运行环境，再选择需要处理的项目。")
        self._select_navigation("environment")

    def show_market(self, key="results"):
        if self.market_panel is None:
            self.market_panel = MonitorPanel(self.content, embedded=True)
            self.market_panel.bind("<<MarketTasksRequested>>", lambda _e: self.show_market("tasks"))
            self.market_panel.bind("<<MarketResultsRequested>>", lambda _e: self.show_market("results"))
        self.environment_page.pack_forget()
        self.market_panel.pack(fill="both", expand=True)
        self.market_panel.active = True
        self.market_panel.select_page(key)
        self.current_workspace = "market"
        self.page_title.set(PAGE_TITLES[key])
        self.page_hint.set(self.market_panel.page_description(key))
        self._select_navigation(key)

    def close(self):
        if self.busy:
            messagebox.showinfo("操作进行中", "请等待当前操作结束后再退出。", parent=self.root)
            return
        if self.market_panel is not None and not self.market_panel.confirm_close():
            return
        self.root.destroy()

    def _build_environment(self):
        page = self.environment_page
        self.admin_var = tk.StringVar(value="管理员：是" if core.is_admin() else "管理员：否（修复时会提权）")
        ttk.Label(page, textvariable=self.admin_var, style="Muted.TLabel").pack(anchor="w", pady=(0, 12))

        bar = ttk.Frame(page)
        bar.pack(fill="x")
        self.btn_scan = ttk.Button(bar, text="开始只读体检", style="Primary.TButton", command=self.on_scan)
        self.btn_scan.pack(side="left")
        ttk.Button(bar, text="查看游戏库", command=self.on_games).pack(side="left", padx=6)
        ttk.Button(bar, text="游戏专项", command=self.on_game_check).pack(side="left")
        ttk.Button(bar, text="游戏加速", command=self.on_game_boost).pack(side="left", padx=6)
        self.btn_fix = ttk.Button(bar, text="修复选中项", command=self.on_repair_selected)
        self.btn_fix.pack(side="left", padx=6)
        ttk.Button(bar, text="备份与回滚", command=self.on_rollback).pack(side="left")
        help_bar = ttk.Frame(page)
        help_bar.pack(fill="x", pady=(10, 8))
        ttk.Label(help_bar, text="首次使用？点击「开始只读体检」。", style="Muted.TLabel").pack(side="left")
        ttk.Button(help_bar, text="安全说明", command=self.on_about).pack(side="right")
        ttk.Button(help_bar, text="打开日志", command=self.on_open_logs).pack(side="right", padx=6)

        body = tk.PanedWindow(page, orient="vertical", sashwidth=8, showhandle=True,
                              background=COLORS["border"], borderwidth=0, opaqueresize=True)
        body.pack(fill="both", expand=True, pady=8)

        table_frame = ttk.Frame(body)
        cols = ("status", "category", "title", "detail")
        self.tree = ttk.Treeview(table_frame, columns=cols, show="headings", height=8)
        for col, text, width in (("status", "状态", 65), ("category", "分类", 85),
                                 ("title", "检测项", 200), ("detail", "详情", 390)):
            self.tree.heading(col, text=text)
            self.tree.column(col, width=width, anchor="w", stretch=(col == "detail"))
        for status, color in (("ok", "success"), ("warn", "warning"), ("error", "danger"), ("info", "muted")):
            self.tree.tag_configure(status, foreground=COLORS[color])
        scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda _e: self.on_repair_selected())
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._update_repair_button())
        body.add(table_frame, minsize=120, stretch="always")

        log_frame = ttk.LabelFrame(body, text="日志")
        self.log_text = tk.Text(log_frame, height=8, wrap="word", state="disabled",
                                font=("Consolas", 10), padx=8, pady=6)
        log_scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        log_scroll.pack(side="right", fill="y")
        body.add(log_frame, minsize=160, stretch="always")

        self.status_var = tk.StringVar(value="就绪")
        ttk.Label(page, textvariable=self.status_var, style="Muted.TLabel", padding=(0, 8)).pack(fill="x")
        self._update_repair_button()

    def _update_repair_button(self):
        selected = self.tree.selection()
        repair_id = self.findings.get(selected[0], {}).get("repair_id") if selected else None
        self.btn_fix.configure(state="normal" if repair_id and not self.busy else "disabled")

    def log(self, msg: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", msg + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _on_destroy(self, event):
        if event.widget == self.root and self.poll_id is not None:
            self.root.after_cancel(self.poll_id)
            self.poll_id = None

    def _poll(self) -> None:
        self.poll_id = None
        try:
            while True:
                kind, payload = self.q.get_nowait()
                if kind == "log":
                    self.log(str(payload))
                elif kind == "report":
                    self._render_report(payload)
                elif kind == "games":
                    self._render_games(payload)
                elif kind == "game_check":
                    self._render_game_check(payload)
                elif kind == "repair_done":
                    self._repair_done(payload)
                elif kind == "error":
                    self.log("错误: " + str(payload))
                    self.status_var.set("出错")
                elif kind == "status":
                    self.status_var.set(str(payload))
                elif kind == "enable":
                    self._set_busy(bool(payload))
        except queue.Empty:
            pass
        self.poll_id = self.root.after(100, self._poll)

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        state = "disabled" if busy else "normal"
        for b in (self.btn_scan, self.btn_fix):
            b.configure(state=state)
        self._update_repair_button()
        self.status_var.set("执行中…" if busy else "就绪")

    # ---------------------------------------------------------------- 动作
    def _run_async(self, fn) -> None:
        if self.busy:
            return
        self._set_busy(True)
        threading.Thread(target=fn, daemon=True).start()

    def on_market(self) -> None:
        self.show_market("results")

    def on_scan(self) -> None:
        def work():
            try:
                self.q.put(("log", "开始体检（只读）…"))
                report = detect.detect()
                self.q.put(("report", report))
            except Exception as exc:  # noqa: BLE001
                self.q.put(("error", f"体检失败: {exc}"))
            finally:
                self.q.put(("enable", False))
        self._run_async(work)

    def _render_report(self, report: dict) -> None:
        self.tree.delete(*self.tree.get_children())
        self.findings.clear()
        ordered = sorted(report["findings"], key=lambda f: (
            CATEGORY_ORDER.index(f["category"]) if f["category"] in CATEGORY_ORDER else 99,
            f["status"] != "error", f["title"]))
        for f in ordered:
            iid = self.tree.insert("", "end", values=(
                STATUS_TEXT.get(f["status"], f["status"]), f["category"], f["title"],
                f["detail"] + (f"（可修复: {f['repair_id']}）" if f.get("repair_id") else "")),
                tags=(STATUS_TAG.get(f["status"], "info"),))
            self.findings[iid] = f
        warn = sum(1 for f in report["findings"] if f["status"] in ("warn", "error"))
        self.status_var.set(f"体检完成：{len(report['findings'])} 项，{warn} 项需关注；游戏 {len(report.get('games', []))} 个")
        self.log(f"体检完成：{len(report['findings'])} 项，{warn} 项需关注。")

    def on_games(self) -> None:
        def work():
            try:
                self.q.put(("log", "扫描游戏库…"))
                games = detect.scan_games()
                self.q.put(("games", games))
            except Exception as exc:  # noqa: BLE001
                self.q.put(("error", f"游戏库扫描失败: {exc}"))
            finally:
                self.q.put(("enable", False))
        self._run_async(work)

    def _render_games(self, games: list[detect.Game]) -> None:
        self.tree.delete(*self.tree.get_children())
        self.findings.clear()
        for g in sorted(games, key=lambda x: (x.store, x.name)):
            iid = self.tree.insert("", "end", values=(
                "正常" if g.exists else "缺失", g.store, g.name, g.path),
                tags=("ok" if g.exists else "warn",))
            self.findings[iid] = {"title": g.name, "detail": g.path, "repair_id": None, "category": g.store,
                                  "game": g.to_dict()}
        self.status_var.set(f"游戏库：{len(games)} 个")
        self.log(f"游戏库扫描完成：{len(games)} 个。")

    def on_game_check(self) -> None:
        if self.busy:
            return
        selected = self.tree.selection()
        game = self.findings.get(selected[0], {}).get("game") if selected else None
        path = game["path"] if game else filedialog.askdirectory(title="选择游戏安装目录（只读检查）", parent=self.root)
        if not path:
            return
        def work():
            from .game_checks import inspect_game
            try:
                self.q.put(("game_check", inspect_game(path, store=game["store"] if game else "")))
            except Exception as exc:  # noqa: BLE001
                self.q.put(("error", str(exc)))
            finally:
                self.q.put(("enable", False))
        self._run_async(work)

    def _render_game_check(self, report: dict) -> None:
        self.log(report["detail"] + "；" + report["guidance"])
        self.tree.delete(*self.tree.get_children())
        self.findings.clear()
        for item in report["executables"]:
            detail = item.get("error") or "; ".join(item.get("runtime_hints", [])) or "已读取普通导入；不代表依赖齐全"
            iid = self.tree.insert("", "end", values=("信息", "游戏专项", item["path"],
                                                       item.get("architecture", "未知") + "；" + detail), tags=("info",))
            self.findings[iid] = {"title": item["path"], "detail": detail, "repair_id": None}
        for limit in report["limitations"]:
            self.log(limit)
        self.status_var.set(report["detail"] + ("（范围不完整）" if not report["coverage"]["complete"] else ""))

    def _selected_repair(self) -> str | None:
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("提示", "请先在列表里选中一个带「可修复」标记的项")
            return None
        f = self.findings.get(sel[0], {})
        rid = f.get("repair_id")
        if not rid:
            messagebox.showinfo("提示", "该项不需要修复（或没有自动修复方案）")
            return None
        return rid

    def on_repair_selected(self) -> None:
        rid = self._selected_repair()
        if rid:
            self._start_repair(rid)

    def on_game_boost(self) -> None:
        """一键入口：复用「修复选中项」的确认、提权与备份流程。"""
        self._start_repair("game-boost")

    def _start_repair(self, rid: str) -> None:
        try:
            plan = repair.PLANS[repair.normalize_repair_id(rid)]
            if plan.extra_flag:
                messagebox.showinfo("需要 CLI 确认", f"此高风险项仅支持 CLI 的 {plan.extra_flag} 与二次确认")
                return
            steps = repair.concrete_steps(rid)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("错误", str(exc))
            return
        text = f"{plan.title}\n\n风险: {plan.risk}\n"
        if plan.requires_reboot:
            text += "\n⚠ 该操作需要重启后生效。\n"
        text += "\n本次将执行:\n" + "\n".join(f"· {s}" for s in steps)
        text += "\n\n修复前会自动备份；一项修复可能产生多条记录，完整撤销需回滚相关全部记录。是否继续？"
        if not messagebox.askyesno("确认修复", text):
            return
        if plan.requires_admin and not core.is_admin():
            if messagebox.askyesno("需要管理员", "该修复需要管理员权限。是否以管理员身份重启本工具？"):
                if core.relaunch_elevated(["gui"]):
                    self.root.destroy()
                else:
                    messagebox.showerror("提权失败", "UAC 被取消或提权失败，请在管理员终端运行。")
            return
        self._exec_repair(rid)

    def _exec_repair(self, rid: str) -> None:
        def work():
            ex = None
            try:
                self.q.put(("log", f"执行修复: {rid} …"))
                ex = repair.Executor(assume_yes=True)
                result = ex.repair(rid, detect.detect())
                self.q.put(("repair_done", result))
            except repair.NeedElevation as exc:
                self.q.put(("error", f"需要管理员: {exc}"))
            except Exception as exc:  # noqa: BLE001
                self.q.put(("error", f"修复失败: {exc}"))
            finally:
                if ex is not None and ex.store is not None:
                    try:
                        ex.store.close()
                    except Exception:  # noqa: BLE001
                        pass
                self.q.put(("enable", False))
        self._run_async(work)

    def _repair_done(self, result: repair.RepairResult) -> None:
        for item in result.executed:
            self.log(f"  OK  {item}")
        for item in result.skipped:
            self.log(f"  --  {item}")
        for item in result.failed:
            self.log(f"  XX  {item}")
        if result.operation_ids:
            self.log("已记录操作: " + ", ".join(f"#{i}" for i in result.operation_ids) + "（可回滚）")
            if len(result.operation_ids) > 1:
                self.log("完整撤销本次修改需按 ID 倒序逐条回滚以上全部记录。")
        self.status_var.set("修复完成" if result.ok else "修复存在失败项（见日志）")
        messagebox.showinfo("修复完成" if result.ok else "修复结果",
                            ("全部成功。\n" if result.ok else "有失败项，详见日志。\n") +
                            f"记录操作: {len(result.operation_ids)} 条")

    def on_rollback(self) -> None:
        win = tk.Toplevel(self.root)
        win.title("备份与回滚")
        win.geometry("820x420")
        cols = ("id", "ts", "kind", "status", "target")
        tree = ttk.Treeview(win, columns=cols, show="headings")
        for col, text, width in (("id", "ID", 50), ("ts", "时间", 150), ("kind", "类型", 90),
                                 ("status", "状态", 100), ("target", "目标", 380)):
            tree.heading(col, text=text)
            tree.column(col, width=width, anchor="w")
        tree.pack(fill="both", expand=True, padx=8, pady=8)
        store = core.BackupStore()
        for op in store.list(limit=200):
            tree.insert("", "end", values=(op["id"], op["ts"], op["kind"], op["status"], op["target"]))
        store.close()
        btns = ttk.Frame(win)
        btns.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Button(btns, text="关闭", command=win.destroy).pack(side="right")

        def do_rollback():
            sel = tree.selection()
            if not sel:
                messagebox.showinfo("提示", "请选择一条记录", parent=win)
                return
            op_id = int(tree.item(sel[0], "values")[0])
            if tree.item(sel[0], "values")[2] in ("pagefile", "dns", "desktop"):
                messagebox.showinfo("需要CLI确认", "此配置回滚请使用CLI rollback --op ID --i-understand-configuration-rollback并二次确认。", parent=win)
                return
            if not messagebox.askyesno("确认回滚", f"回滚操作 #{op_id}？", parent=win):
                return
            rc = repair.rollback(op_id=op_id)
            messagebox.showinfo("回滚", "成功" if rc == 0 else "失败（见控制台日志）", parent=win)
            win.destroy()
        ttk.Button(btns, text="回滚选中", command=do_rollback).pack(side="right", padx=6)

    def on_open_logs(self) -> None:
        import os
        import subprocess
        path = core.app_paths().logs
        subprocess.Popen(["explorer.exe", str(path)])
        self.log(f"日志目录: {path}")

    def on_about(self) -> None:
        messagebox.showinfo("关于 / 安全边界", (
            f"{catalog.APP_NAME} {catalog.APP_VERSION}\n\n"
            "· 只调用微软官方安装包（显示 SHA-256 与签名）\n"
            "· 不删注册表键、不改 ACL、不禁用计划任务、不碰安全软件\n"
            "· 所有写操作先备份，可在「备份与回滚」撤销\n"
            "· 网络栈重置属高风险动作，需要 CLI 显式 flag，GUI 不提供\n\n"
            f"运行时目录: {core.app_home()}"
        ))


def run_gui(smoke: bool = False) -> int:
    root = tk.Tk()
    app = GameFixApp(root)  # noqa: F841
    if smoke:
        root.after(800, root.destroy)
    root.mainloop()
    return 0
