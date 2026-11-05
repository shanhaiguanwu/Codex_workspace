"""闲鱼监控管理界面。所有持久化操作由本机监控服务处理。"""

import http.client
import json
import os
import queue
import socket
import threading
import subprocess
import tkinter as tk
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from urllib.parse import quote

from .shopping import ShoppingPanel, request
from . import core
from .theme import COLORS, apply_theme


PAGE_TITLES = {
    "results": "选品结果", "tasks": "监控任务", "accounts": "闲鱼账号",
    "ai": "模型设置", "notifications": "通知设置", "rotation": "账号与代理",
    "logs": "运行日志", "prompts": "提示词",
}
PAGE_HINTS = {
    "results": "浏览候选商品，查看筛选依据，保留值得继续了解的结果。",
    "tasks": "设置想找的商品和筛选条件，再选择手动运行或定时监控。",
    "accounts": "导入闲鱼登录态，维护监控任务使用的账号。",
    "ai": "连接用于理解商品描述和图片的模型。",
    "notifications": "设置匹配商品的提醒渠道，发送测试前会再次确认。",
    "rotation": "调整账号与代理的轮换策略，保留已有设置。",
    "logs": "按任务查看运行过程，定位登录态、筛选与连接问题。",
    "prompts": "编辑选品分析标准，保存后用于后续分析。",
}


TASK_FIELDS = (
    ("task_name", "任务名称", "text", "RTX 4070 SUPER"),
    ("keyword", "搜索关键词", "text", "RTX 4070 SUPER"),
    ("min_price", "最低价格（元）", "text", ""),
    ("max_price", "最高价格（元）", "text", ""),
    ("decision_mode", "筛选方式", (("关键词", "keyword"), ("AI 分析", "ai")), "keyword"),
    ("keyword_rules", "匹配词（每行一个）", "lines", "4070 SUPER"),
    ("description", "详细选品需求", "multiline", ""),
    ("max_pages", "每次采集页数", "int", 3),
    ("region", "地区（如 北京/北京市/海淀区）", "text", ""),
    ("new_publish_option", "发布时间", tuple((v or "不限", v) for v in ("", "最新", "1天内", "3天内", "7天内", "14天内")), ""),
    ("free_shipping", "仅看包邮", "bool", False),
    ("personal_only", "仅看个人卖家", "bool", False),
    ("analyze_images", "分析商品图片", "bool", True),
    ("enabled", "启用任务", "bool", True),
    ("cron", "定时规则（Cron，留空手动）", "text", ""),
    ("account_strategy", "账号策略", (("自动", "auto"), ("固定账号", "fixed"), ("轮换", "rotate")), "auto"),
    ("account_state_file", "闲鱼账号", (("自动选择", ""),), ""),
    ("ai_prompt_base_file", "基础提示词文件", "text", "prompts/base_prompt.txt"),
    ("ai_prompt_criteria_file", "选品标准文件（可选）", "text", ""),
)

AI_FIELDS = (
    ("OPENAI_BASE_URL", "模型接口地址", "text", ""),
    ("OPENAI_MODEL_NAME", "模型名称", "text", ""),
    ("OPENAI_API_KEY", "API Key（留空保留）", "secret", ""),
    ("SKIP_AI_ANALYSIS", "跳过 AI 分析", "bool", False),
    ("PROXY_URL", "模型请求代理", "secret", ""),
)
NOTIFICATION_FIELDS = (
    ("NTFY_TOPIC_URL", "ntfy 主题地址", "secret", ""),
    ("BARK_URL", "Bark 推送地址", "secret", ""),
    ("WX_BOT_URL", "企业微信机器人", "secret", ""),
    ("PUSHPLUS_TOKEN", "PushPlus Token", "secret", ""),
    ("PUSHPLUS_TOPIC", "PushPlus 主题", "text", ""),
    ("GOTIFY_URL", "Gotify 地址", "text", ""),
    ("GOTIFY_TOKEN", "Gotify Token", "secret", ""),
    ("TELEGRAM_BOT_TOKEN", "Telegram Token", "secret", ""),
    ("TELEGRAM_CHAT_ID", "Telegram Chat ID", "text", ""),
    ("TELEGRAM_API_BASE_URL", "Telegram API 地址", "text", ""),
    ("WEBHOOK_URL", "Webhook 地址", "secret", ""),
    ("WEBHOOK_METHOD", "Webhook 请求方式", (("POST", "POST"), ("GET", "GET")), "POST"),
    ("WEBHOOK_HEADERS", "Webhook 请求头（JSON）", "secret", ""),
    ("WEBHOOK_CONTENT_TYPE", "Webhook 内容类型", (("JSON", "JSON"), ("表单", "FORM")), "JSON"),
    ("WEBHOOK_QUERY_PARAMETERS", "Webhook 查询参数", "text", ""),
    ("WEBHOOK_BODY", "Webhook 请求正文", "multiline", ""),
    ("PCURL_TO_MOBILE", "使用移动端商品链接", "bool", False),
)
ROTATION_FIELDS = (
    ("ACCOUNT_ROTATION_ENABLED", "启用账号轮换", "bool", False),
    ("ACCOUNT_ROTATION_MODE", "账号轮换模式", (("按任务", "per_task"), ("失败时", "on_failure")), "per_task"),
    ("ACCOUNT_ROTATION_RETRY_LIMIT", "账号重试次数", "int", 2),
    ("ACCOUNT_BLACKLIST_TTL", "账号冷却秒数", "int", 300),
    ("ACCOUNT_STATE_DIR", "账号目录", "text", "state"),
    ("PROXY_ROTATION_ENABLED", "启用代理轮换", "bool", False),
    ("PROXY_ROTATION_MODE", "代理轮换模式", (("按任务", "per_task"), ("失败时", "on_failure")), "per_task"),
    ("PROXY_POOL", "代理池（每行一个）", "multiline", ""),
    ("PROXY_ROTATION_RETRY_LIMIT", "代理重试次数", "int", 2),
    ("PROXY_BLACKLIST_TTL", "代理冷却秒数", "int", 300),
)


def task_payload(values):
    values = dict(values)
    for key in ("task_name", "keyword"):
        if not values[key].strip():
            raise ValueError("请填写任务名称和搜索关键词")
    if values["decision_mode"] == "keyword" and not values["keyword_rules"]:
        raise ValueError("请填写至少一个匹配词")
    if values["decision_mode"] == "ai" and not values["description"].strip():
        raise ValueError("AI 分析需要填写详细选品需求")
    prices = {}
    for key in ("min_price", "max_price"):
        value = values[key]
        if value:
            try:
                prices[key] = Decimal(value)
            except InvalidOperation:
                raise ValueError("价格必须是有效数字") from None
            if not prices[key].is_finite() or prices[key] < 0:
                raise ValueError("价格必须是非负数字")
        values[key] = value or None
    if len(prices) == 2 and prices["min_price"] > prices["max_price"]:
        raise ValueError("最低价格不能高于最高价格")
    if not 1 <= values["max_pages"] <= 30:
        raise ValueError("每次采集页数应在 1 到 30 之间")
    for key in ("cron", "region", "new_publish_option", "account_state_file"):
        values[key] = values[key] or None
    if values["account_strategy"] == "fixed" and not values["account_state_file"]:
        raise ValueError("固定账号策略需要选择闲鱼账号")
    return values


class Form(ttk.Frame):
    def __init__(self, parent, fields, sections=None):
        super().__init__(parent)
        self.fields = fields
        self.inputs = {}
        self.choices = {}
        self.controls = {}
        self.clear_fields = {}
        self.row_widgets = {}
        self.section_labels = {}
        canvas = tk.Canvas(self, highlightthickness=0, takefocus=False, background=COLORS["surface"])
        self.canvas = canvas
        scrollbar = ttk.Scrollbar(self, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        body = ttk.Frame(canvas, padding=8)
        body.columnconfigure(1, weight=1)
        item = canvas.create_window(0, 0, window=body, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(item, width=e.width))
        body.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        row = 0
        for key, label, kind, default in fields:
            if sections and key in sections:
                section_label = ttk.Label(body, text=sections[key], style="Section.TLabel")
                section_label.grid(row=row, column=0, columnspan=2, sticky="w", pady=(18, 8))
                self.section_labels[key] = section_label
                row += 1
            field_label = ttk.Label(body, text=label, wraplength=170)
            field_label.grid(row=row, column=0, sticky="nw", padx=(0, 12), pady=7)
            if kind == "bool":
                variable = tk.BooleanVar(value=default)
                control = ttk.Checkbutton(body, variable=variable)
                self.inputs[key] = variable
            elif kind in ("multiline", "lines"):
                control = tk.Text(body, height=4, wrap="word", undo=True)
                self.inputs[key] = control
            else:
                variable = tk.StringVar()
                self.inputs[key] = variable
                if isinstance(kind, tuple):
                    self.choices[key] = dict(kind)
                    control = ttk.Combobox(body, textvariable=variable, values=tuple(self.choices[key]), state="readonly")
                elif kind == "secret":
                    holder = ttk.Frame(body)
                    control = ttk.Entry(holder, textvariable=variable, show="•")
                    control.pack(side="left", fill="x", expand=True)
                    clear = tk.BooleanVar(value=False)
                    ttk.Checkbutton(holder, text="清除", variable=clear).pack(side="right")
                    self.clear_fields[key] = clear
                else:
                    control = ttk.Entry(body, textvariable=variable, show="•" if kind == "secret" else "")
            (holder if kind == "secret" else control).grid(row=row, column=1, sticky="ew", pady=7)
            self.row_widgets[key] = (field_label, holder if kind == "secret" else control)
            self.controls[key] = control
            control.bind("<MouseWheel>", lambda e: canvas.yview_scroll(-int(e.delta / 120), "units"))
            control.bind("<FocusIn>", lambda _e, c=holder if kind == "secret" else control: self._show_control(c))
            row += 1
        self.set({})

    def _show_control(self, control):
        top = self.canvas.canvasy(0)
        bottom = top + self.canvas.winfo_height()
        position = control.winfo_y()
        if position < top or position + control.winfo_height() > bottom:
            height = max(1, control.master.winfo_height())
            self.canvas.yview_moveto(max(0, position - 30) / height)

    def set(self, values):
        for key, _label, kind, default in self.fields:
            value = values.get(key, default)
            if value is None:
                value = ""
            control = self.inputs[key]
            if key in self.clear_fields:
                self.clear_fields[key].set(False)
            if kind in ("multiline", "lines"):
                control.delete("1.0", "end")
                control.insert("1.0", "\n".join(value) if isinstance(value, list) else str(value))
            elif key in self.choices:
                if value not in self.choices[key].values():
                    self.set_choices(key, {**self.choices[key], str(value): value})
                control.set(next((label for label, item in self.choices[key].items() if item == value), ""))
            else:
                control.set(value)
        self.mark_clean()

    def mark_clean(self):
        for key, clear in self.clear_fields.items():
            if clear.get():
                self.inputs[key].set("")
                clear.set(False)
        self.clean_values = self.get()

    def modified(self):
        try:
            return self.get() != self.clean_values or any(value.get() for value in self.clear_fields.values())
        except ValueError:
            return True

    def set_enabled(self, enabled):
        for key, _label, kind, _default in self.fields:
            control = self.controls[key]
            state = "normal" if enabled else "disabled"
            if key in self.choices and enabled:
                state = "readonly"
            control.configure(state=state)
            if kind == "secret":
                for child in control.master.winfo_children():
                    child.configure(state="normal" if enabled else "disabled")

    def set_choices(self, key, choices):
        self.choices[key] = choices
        self.controls[key].configure(values=tuple(choices))

    def show_field(self, key, visible):
        widgets = self.row_widgets[key] + ((self.section_labels[key],) if key in self.section_labels else ())
        for widget in widgets:
            if visible:
                widget.grid()
            else:
                widget.grid_remove()

    def get(self):
        values = {}
        for key, label, kind, _default in self.fields:
            control = self.inputs[key]
            value = control.get("1.0", "end-1c").strip() if kind in ("multiline", "lines") else control.get()
            if key in self.choices:
                value = self.choices[key].get(value, "")
            if kind == "int":
                try:
                    value = int(value)
                except ValueError:
                    raise ValueError(f"{label}必须是整数") from None
                if value < 0:
                    raise ValueError(f"{label}不能为负数")
            if kind == "lines":
                value = [line.strip() for line in value.splitlines() if line.strip()]
            if key in self.clear_fields and self.clear_fields[key].get():
                value = ""
            values[key] = value
        return values


class MonitorPanel(ttk.Frame):
    def __init__(self, parent, embedded=False):
        super().__init__(parent)
        self.embedded = embedded
        self.pending = queue.Queue()
        self.busy = False
        self.poll_id = None
        self.actions = []
        self.status = tk.StringVar(value="连接本机监控服务 127.0.0.1:8000")
        self.tasks = []
        self.task_id = None
        self.loaded_settings = {}
        self.forms = []
        self.pages = {}
        self.loaded_pages = {"results"}
        self.current_page = "results"
        self.opened_prompt_content = ""
        self.job_timer = None
        self.job_id = None
        self.generated_payload = None
        self.service_process = None
        header = ttk.Frame(self, padding=(12, 10))
        header.pack(fill="x")
        self.connection = tk.StringVar(value="本机监控 · 状态未检查")
        ttk.Label(header, textvariable=self.connection, style="Muted.TLabel").pack(side="left", padx=(0, 18))
        self._button(header, "检查连接", self.check_service)
        self._button(header, "启动服务", self.start_service)
        self.tabs = ttk.Notebook(self, style="Workspace.TNotebook" if embedded else "TNotebook")
        self.tabs.pack(fill="both", expand=True, padx=12)
        self.results = ShoppingPanel(self.tabs)
        self.tabs.add(self.results, text="选品结果")
        self.pages["results"] = self.results
        self._build_tasks()
        self._build_accounts()
        self._build_settings("ai", AI_FIELDS)
        self._build_settings("notifications", NOTIFICATION_FIELDS)
        self._build_settings("rotation", ROTATION_FIELDS)
        self._build_logs()
        self._build_prompts()
        self.progress = ttk.Progressbar(self, mode="indeterminate")
        self.status_label = ttk.Label(self, textvariable=self.status, padding=12,
                                      style="Muted.TLabel", wraplength=760)
        self.status_label.pack(fill="x")
        self.bind("<Configure>", lambda e: self.status_label.configure(wraplength=max(360, e.width - 24)))

    @staticmethod
    def page_description(key):
        return PAGE_HINTS[key]

    def select_page(self, key):
        self.current_page = key
        self.tabs.select(self.pages[key])
        if key not in self.loaded_pages and not self.busy:
            loaders = {
                "tasks": self.load_tasks, "accounts": self.load_accounts,
                "ai": lambda: self.load_settings("ai", self.ai_form),
                "notifications": lambda: self.load_settings("notifications", self.notifications_form),
                "rotation": lambda: self.load_settings("rotation", self.rotation_form),
                "logs": self.load_log_tasks, "prompts": self.load_prompts,
            }
            self.loaded_pages.add(key)
            self._action(loaders[key])

    def confirm_close(self):
        dirty = any(form.modified() for form in self.forms)
        dirty = dirty or self.prompt_text.get("1.0", "end-1c") != self.opened_prompt_content
        if dirty:
            return messagebox.askyesno("尚有未保存修改", "退出会丢弃未保存的编辑。确认退出？", parent=self)
        if self.busy:
            return messagebox.askyesno("请求进行中", "本机监控服务可能仍会完成当前请求。确认关闭界面？", parent=self)
        if self.job_id:
            return messagebox.askyesno("AI 任务生成中", "关闭界面后，本机监控服务仍会继续生成任务。确认关闭？", parent=self)
        return True

    def check_service(self):
        self._run(lambda: request("/api/settings/status"),
                  lambda _r: self.status.set("监控服务已连接，可以创建任务或浏览结果。"))

    def start_service(self):
        backend = Path(__file__).resolve().parent.parent / "ai-goofish-monitor"
        runtime = backend / ".venv" / "Scripts" / "python.exe"
        if not runtime.is_file() or not (backend / "dist" / "index.html").is_file():
            raise ValueError("未找到本机监控运行环境。请在软件目录下部署 ai-goofish-monitor。")
        if self.service_process is not None and self.service_process.poll() is None:
            self.status.set("已启动本机服务，请检查连接或查看服务日志。")
            return
        if not messagebox.askyesno("启动本机服务", "将启动本机闲鱼监控服务并恢复已有定时任务。继续？", parent=self):
            return
        env = {**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", "RUNNING_IN_DOCKER": "false"}
        def start():
            try:
                with socket.create_connection(("127.0.0.1", 8000), timeout=1):
                    return None, "本机 8000 端口已有服务，请点击「检查连接」。"
            except ConnectionRefusedError:
                pass
            logfile = core.app_paths().logs / "goofish-server.log"
            with logfile.open("a", encoding="utf-8") as stream:
                process = subprocess.Popen([str(runtime), "-m", "uvicorn", "src.app:app", "--host", "127.0.0.1",
                                            "--port", "8000"], cwd=backend, env=env, stdout=stream, stderr=stream)
            return process, f"已请求启动服务，稍后检查连接。日志保存在 {logfile}"
        def started(result):
            self.service_process, status = result
            self.status.set(status)
        self._run(start, started, confirms_connection=False)

    def destroy(self):
        if self.poll_id is not None:
            self.after_cancel(self.poll_id)
        if self.job_timer is not None:
            self.after_cancel(self.job_timer)
        super().destroy()

    def _tab(self, key):
        pane = ttk.Frame(self.tabs, padding=10)
        self.tabs.add(pane, text=PAGE_TITLES[key])
        self.pages[key] = pane
        return pane

    def _button(self, parent, title, action):
        style = "Primary.TButton" if title in {"保存任务", "保存设置", "从登录态文件导入", "保存提示词"} else "TButton"
        if title.startswith("删除"):
            style = "Danger.TButton"
        button = ttk.Button(parent, text=title, style=style, command=lambda: self._action(action))
        button.pack(side="left", padx=(0, 6), pady=5)
        self.actions.append(button)
        return button

    def _action(self, action):
        if self.busy:
            return
        try:
            action()
        except (ValueError, OSError) as exc:
            self.status.set(str(exc))

    def _run(self, fetch, display, *, confirms_connection=True):
        if self.busy:
            return
        self.busy = True
        self.progress.pack(fill="x", before=self.status_label, padx=12)
        self.progress.start(15)
        for button in self.actions:
            button.state(["disabled"])
        for form in self.forms:
            form.set_enabled(False)
        self.prompt_text.configure(state="disabled")
        self.account_entry.configure(state="disabled")
        for selector in (self.log_task, self.prompt_name):
            selector.configure(state="disabled")
        self.status.set("正在连接本机监控服务…")

        def worker():
            try:
                self.pending.put((display, fetch(), None, confirms_connection))
            except OSError:
                self.pending.put((display, None, "连接失败。点击「启动服务」或「检查连接」，然后刷新当前页面。", confirms_connection))
            except (ValueError, http.client.HTTPException):
                self.pending.put((display, None, "请求未完成。请检查输入或刷新当前页面后重试。", confirms_connection))

        threading.Thread(target=worker, daemon=True).start()
        self.poll_id = self.after(50, self._poll)

    def _poll(self):
        self.poll_id = None
        try:
            display, value, error, confirms_connection = self.pending.get_nowait()
        except queue.Empty:
            self.poll_id = self.after(50, self._poll)
            return
        self.busy = False
        self.progress.stop()
        self.progress.pack_forget()
        for button in self.actions:
            button.state(["!disabled"])
        for form in self.forms:
            form.set_enabled(True)
        self.prompt_text.configure(state="normal")
        self.account_entry.configure(state="normal")
        for selector in (self.log_task, self.prompt_name):
            selector.configure(state="readonly")
        if error:
            self.status.set(error)
            if error.startswith("连接失败"):
                self.connection.set("本机监控 · 尚未连接")
            self.select_page(self.current_page)
            return
        if confirms_connection:
            self.connection.set("本机监控 · 已连接")
        self.status.set("操作完成")
        try:
            display(value)
        except (ValueError, KeyError, TypeError):
            self.status.set("监控服务返回的数据格式不兼容，请确认服务版本后重试。")
        if not self.busy:
            self.select_page(self.current_page)

    def _build_tasks(self):
        pane = self._tab("tasks")
        bar = ttk.Frame(pane)
        bar.pack(fill="x")
        for label, action in (("刷新任务", self.load_tasks), ("新建任务", self.new_task),
                              ("保存任务", self.save_task), ("启动一次", lambda: self.task_action("start")),
                              ("停止任务", lambda: self.task_action("stop")), ("删除任务", self.delete_task),
                              ("生成进度", self.generation_progress)):
            self._button(bar, label, action)
        split = ttk.PanedWindow(pane, orient="horizontal")
        split.pack(fill="both", expand=True)
        left = ttk.Frame(split)
        self.task_table = ttk.Treeview(left, columns=("name", "state"), show="headings", selectmode="browse")
        self.task_table.heading("name", text="任务")
        self.task_table.heading("state", text="运行状态")
        self.task_table.column("name", width=210)
        self.task_table.column("state", width=85)
        self.task_table.pack(fill="both", expand=True)
        self.task_table.bind("<<TreeviewSelect>>", self.select_task)
        self.task_form = Form(split, TASK_FIELDS, {
            "task_name": "搜索目标", "decision_mode": "筛选标准",
            "min_price": "价格与范围", "cron": "时间与账号", "ai_prompt_base_file": "分析提示词",
        })
        self.task_form.inputs["decision_mode"].trace_add("write", lambda *_args: self._task_mode_changed())
        self._task_mode_changed()
        self.forms.append(self.task_form)
        split.add(left, weight=2)
        split.add(self.task_form, weight=3)
        ttk.Label(pane, text="保存带有 Cron 的启用任务会安排定时采集；「启动一次」会访问闲鱼。", padding=(0, 8)).pack(anchor="w")

    def _task_mode_changed(self):
        mode = self.task_form.choices["decision_mode"].get(self.task_form.inputs["decision_mode"].get())
        self.task_form.show_field("keyword_rules", mode == "keyword")
        for key in ("description", "analyze_images", "ai_prompt_base_file", "ai_prompt_criteria_file"):
            self.task_form.show_field(key, mode == "ai")

    def load_tasks(self):
        if self.task_form.modified() and not messagebox.askyesno(
                "刷新会丢弃编辑", "任务有未保存修改，确认重新读取？", parent=self):
            return
        self._run(lambda: (request("/api/tasks"), request("/api/accounts")), self._show_tasks)

    def _show_tasks(self, data):
        tasks, accounts = data
        if not isinstance(tasks, list) or not isinstance(accounts, list):
            raise ValueError("无效列表")
        self.tasks = tasks
        self.task_table.delete(*self.task_table.get_children())
        for task in tasks:
            self.task_table.insert("", "end", iid=str(task["id"]), values=(task["task_name"], "运行中" if task.get("is_running") else "已停止"))
        choices = {"自动选择": ""}
        choices.update({account["name"]: account["path"] for account in accounts})
        self.task_form.set_choices("account_state_file", choices)
        if self.task_id is not None and self.task_table.exists(str(self.task_id)):
            self.task_table.selection_set(str(self.task_id))
            self.task_form.set(next(task for task in tasks if task["id"] == self.task_id))
            self.select_task()
        else:
            self.new_task(force=True)
        self.status.set(f"已读取 {len(tasks)} 个任务。选择任务编辑，或创建新的选品任务。")

    def new_task(self, force=False):
        if not force and self.task_form.modified() and not messagebox.askyesno(
                "新建任务", "当前任务有未保存修改，确认开始新建？", parent=self):
            return
        self.task_id = None
        self.task_table.selection_remove(*self.task_table.selection())
        self.task_form.set({})

    def select_task(self, _event=None):
        if self.busy:
            return
        selected = self.task_table.selection()
        if selected:
            task_id = int(selected[0])
            if task_id == self.task_id:
                return
            if self.task_form.modified() and not messagebox.askyesno(
                    "切换任务", "当前任务有未保存修改，确认切换？", parent=self):
                self.task_table.selection_remove(*selected)
                if self.task_id is not None:
                    self.task_table.selection_set(str(self.task_id))
                return
            self.task_id = task_id
            task = next(t for t in self.tasks if t["id"] == self.task_id)
            self.task_form.set(task)
            self.status.set(f"正在编辑「{task['task_name']}」")

    def save_task(self):
        payload = task_payload(self.task_form.get())
        if payload["enabled"] and payload["cron"] and not messagebox.askyesno(
                "启用定时采集", "保存后会按定时规则访问闲鱼。继续保存？", parent=self):
            return
        task_id = self.task_id
        if task_id is None and payload["decision_mode"] == "ai":
            if self.job_id:
                raise ValueError("已有 AI 任务正在生成，请等待完成")
            if messagebox.askyesno("生成 AI 任务", "将调用已配置的模型生成选品标准，可能产生 API 费用。继续？", parent=self):
                self.generated_payload = payload
                # The generation endpoint enables tasks; apply scheduling only after the job completes.
                generated = {**payload, "cron": None}
                self._run(lambda: request("/api/tasks/generate", "POST", generated), self._show_generation)
            return
        endpoint = "/api/tasks/" if task_id is None else f"/api/tasks/{task_id}"
        def saved(result):
            self.task_id = result["task"]["id"]
            self.task_form.mark_clean()
            self.load_tasks()
        self._run(lambda: request(endpoint, "POST" if task_id is None else "PATCH", payload), saved)

    def _show_generation(self, data):
        job = data["job"]
        self.job_id = job["job_id"]
        if job["status"] == "completed":
            self.job_id = None
            self.task_id = job["task"]["id"]
            payload = self.generated_payload
            self.task_form.mark_clean()
            self._run(lambda: request(f"/api/tasks/{self.task_id}", "PATCH",
                                      {"enabled": payload["enabled"], "cron": payload["cron"]}),
                      lambda _r: self.load_tasks())
        elif job["status"] == "failed":
            self.job_id = None
            self.status.set("AI 任务生成失败，请检查模型设置和监控日志。")
        else:
            self.status.set("AI 选品标准生成中，请稍候…")
            self.job_timer = self.after(1500, self._generation_status)

    def _generation_status(self):
        self.job_timer = None
        if self.busy:
            self.job_timer = self.after(1500, self._generation_status)
        else:
            job_id = self.job_id
            self._run(lambda: request("/api/tasks/generate-jobs/" + quote(job_id, safe="")), self._show_generation)

    def generation_progress(self):
        if not self.job_id:
            raise ValueError("当前没有正在生成的 AI 任务")
        if self.job_timer is not None:
            self.after_cancel(self.job_timer)
            self.job_timer = None
        self._generation_status()

    def task_action(self, action):
        if self.task_id is None:
            raise ValueError("请先选择任务")
        task_id = self.task_id
        if action == "start" and self.task_form.modified():
            raise ValueError("请先保存任务修改，再启动采集")
        if action == "start" and not messagebox.askyesno("启动采集", "将使用已导入的闲鱼账号运行当前任务。继续？", parent=self):
            return
        self._run(lambda: request(f"/api/tasks/{action}/{task_id}", "POST"), lambda _r: self.load_tasks())

    def delete_task(self):
        if self.task_id is None:
            raise ValueError("请先选择任务")
        task_id = self.task_id
        if messagebox.askyesno("删除任务", "确认删除选中的监控任务？", parent=self):
            self._run(lambda: request(f"/api/tasks/{task_id}", "DELETE"), lambda _r: self.load_tasks())

    def _build_accounts(self):
        pane = self._tab("accounts")
        name_row = ttk.Frame(pane)
        name_row.pack(fill="x", pady=(0, 6))
        ttk.Label(name_row, text="账号名称").pack(side="left", padx=(0, 10))
        self.account_name = tk.StringVar(value="xianyu_1")
        self.account_entry = ttk.Entry(name_row, textvariable=self.account_name, width=24)
        self.account_entry.pack(side="left")
        ttk.Label(name_row, text="使用英文字母、数字、下划线或短横线", padding=(10, 0)).pack(side="left")
        bar = ttk.Frame(pane)
        bar.pack(fill="x")
        self._button(bar, "刷新账号", self.load_accounts)
        self._button(bar, "从登录态文件导入", self.import_account)
        self._button(bar, "删除选中账号", self.delete_account)
        self.account_table = ttk.Treeview(pane, columns=("name",), show="headings", selectmode="browse")
        self.account_table.heading("name", text="闲鱼账号")
        self.account_table.pack(fill="both", expand=True)
        self.account_table.bind("<<TreeviewSelect>>", self.select_account)
        ttk.Label(pane, text="在浏览器完成闲鱼登录后导出登录态 JSON，在此导入。选择同名账号可更新登录态。", wraplength=800, padding=(0, 10)).pack(anchor="w")
        self.accounts = []

    def select_account(self, _event=None):
        selected = self.account_table.selection()
        if selected:
            self.account_name.set(self.accounts[int(selected[0])]["name"])

    def load_accounts(self):
        def show(accounts):
            if not isinstance(accounts, list):
                raise ValueError("无效账号列表")
            self.accounts = accounts
            self.account_table.delete(*self.account_table.get_children())
            for index, account in enumerate(accounts):
                self.account_table.insert("", "end", iid=str(index), values=(account["name"],))
            self.status.set(f"已读取 {len(accounts)} 个账号")
        self._run(lambda: request("/api/accounts"), show)

    def import_account(self):
        filename = filedialog.askopenfilename(parent=self, title="选择闲鱼登录态", filetypes=[("JSON 文件", "*.json")])
        if not filename:
            return
        with open(filename, encoding="utf-8-sig") as stream:
            content = stream.read(4 * 1024 * 1024 + 1)
        if len(content) > 4 * 1024 * 1024:
            raise ValueError("登录态文件超过 4 MB")
        if not isinstance(json.loads(content), dict):
            raise ValueError("请选择有效的登录态 JSON 对象")
        name = self.account_name.get().strip()
        if not name or any(not (char.isascii() and (char.isalnum() or char in "_-")) for char in name):
            raise ValueError("账号名称请使用英文字母、数字、下划线或短横线")
        existing = any(account["name"] == name for account in self.accounts)
        if not messagebox.askyesno("保存登录态", f"将登录态保存为账号「{name}」。继续？", parent=self):
            return
        endpoint = "/api/accounts/" + quote(name, safe="") if existing else "/api/accounts"
        payload = {"content": content} if existing else {"name": name, "content": content}
        self._run(lambda: request(endpoint, "PUT" if existing else "POST", payload), lambda _r: self.load_accounts())

    def delete_account(self):
        selected = self.account_table.selection()
        if not selected:
            raise ValueError("请先选择账号")
        name = self.accounts[int(selected[0])]["name"]
        if messagebox.askyesno("删除账号", f"确认删除「{name}」的登录态？", parent=self):
            self._run(lambda: request("/api/accounts/" + quote(name, safe=""), "DELETE"), lambda _r: self.load_accounts())

    def _build_settings(self, section, fields):
        pane = self._tab(section)
        bar = ttk.Frame(pane)
        bar.pack(fill="x")
        form = Form(pane, fields)
        self.forms.append(form)
        self._button(bar, "读取设置", lambda: self.load_settings(section, form))
        self._button(bar, "保存设置", lambda: self.save_settings(section, form))
        if section in ("ai", "notifications"):
            self._button(bar, "测试连接" if section == "ai" else "发送测试通知",
                         lambda: self.test_settings(section, form))
        ttk.Label(pane, text="密钥输入留空时保留现有值。所有保存操作均写入本机监控服务。", padding=(0, 8)).pack(anchor="w")
        form.pack(fill="both", expand=True)
        setattr(self, section + "_form", form)

    def load_settings(self, section, form):
        if form.modified() and not messagebox.askyesno(
                "重新读取设置", "此页有未保存修改，确认重新读取？", parent=self):
            return
        def show(values):
            if not isinstance(values, dict):
                raise ValueError("无效设置")
            self.loaded_settings[section] = values
            form.set(values)
        self._run(lambda: request("/api/settings/" + section), show)

    def save_settings(self, section, form):
        if section not in self.loaded_settings:
            raise ValueError("请先读取设置")
        values = form.get()
        values = {key: value for key, value in values.items()
                  if key not in form.clear_fields or value or form.clear_fields[key].get()}
        if not messagebox.askyesno("保存设置", "确认更新本机监控服务的设置？", parent=self):
            return
        def saved(_result):
            form.mark_clean()
            self.load_settings(section, form)
        self._run(lambda: request("/api/settings/" + section, "PUT", values), saved)

    def test_settings(self, section, form):
        if section not in self.loaded_settings:
            raise ValueError("请先读取设置")
        values = {key: value for key, value in form.get().items() if value != ""}
        payload = {"settings": values} if section == "notifications" else values
        if messagebox.askyesno("发送测试请求", "将连接外部服务，模型测试可能产生 API 费用。继续？", parent=self):
            def show(result):
                successful = result.get("success") if section == "ai" else (
                    bool(result.get("results")) and all(
                        isinstance(value, dict) and value.get("success") is True
                        for value in result["results"].values()))
                self.status.set("测试成功" if successful else "测试未通过，请检查服务日志和配置。")
            self._run(lambda: request(f"/api/settings/{section}/test", "POST", payload, timeout=45), show)

    def _build_logs(self):
        pane = self._tab("logs")
        bar = ttk.Frame(pane)
        bar.pack(fill="x")
        self.log_task = ttk.Combobox(bar, state="readonly", width=42)
        self.log_task.pack(side="left", padx=(0, 8))
        self.log_task.bind("<<ComboboxSelected>>", lambda _e: self._action(self.load_logs))
        self._button(bar, "读取任务", self.load_log_tasks)
        self._button(bar, "刷新日志", self.load_logs)
        self._button(bar, "更早日志", lambda: self.load_logs(earlier=True))
        log_body = ttk.Frame(pane)
        log_body.pack(fill="both", expand=True)
        self.log_text = tk.Text(log_body, wrap="word", state="disabled", padx=12, pady=12)
        log_scroll = ttk.Scrollbar(log_body, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)
        log_scroll.pack(side="right", fill="y")
        self.log_text.pack(side="left", fill="both", expand=True)
        self.log_offset = 0
        self.log_tasks = []

    def load_log_tasks(self):
        def show(tasks):
            self.log_tasks = tasks
            self.log_task.configure(values=[t["task_name"] for t in tasks])
            if tasks:
                self.log_task.current(0)
                self.load_logs()
            else:
                self.status.set("还没有监控任务。创建任务后即可在这里查看日志。")
        self._run(lambda: request("/api/tasks"), show)

    def load_logs(self, earlier=False):
        index = self.log_task.current()
        if index < 0:
            raise ValueError("请先读取并选择任务")
        task_id = self.log_tasks[index]["id"]
        offset = self.log_offset if earlier else 0
        def show(data):
            self.log_offset = data["next_offset"]
            self.log_text.configure(state="normal")
            self.log_text.delete("1.0", "end")
            self.log_text.insert("1.0", data["content"] or "暂无运行日志")
            self.log_text.configure(state="disabled")
            self.status.set("可继续读取更早日志" if data["has_more"] else "日志已读完")
        self._run(lambda: request(f"/api/logs/tail?task_id={task_id}&offset_lines={offset}&limit_lines=100"), show)

    def _build_prompts(self):
        pane = self._tab("prompts")
        bar = ttk.Frame(pane)
        bar.pack(fill="x")
        self.prompt_name = ttk.Combobox(bar, state="readonly", width=42)
        self.prompt_name.pack(side="left", padx=(0, 8))
        self._button(bar, "刷新列表", self.load_prompts)
        self._button(bar, "打开提示词", self.open_prompt)
        self._button(bar, "保存提示词", self.save_prompt)
        prompt_body = ttk.Frame(pane)
        prompt_body.pack(fill="both", expand=True)
        self.prompt_text = tk.Text(prompt_body, wrap="word", undo=True, padx=12, pady=12)
        prompt_scroll = ttk.Scrollbar(prompt_body, command=self.prompt_text.yview)
        self.prompt_text.configure(yscrollcommand=prompt_scroll.set)
        prompt_scroll.pack(side="right", fill="y")
        self.prompt_text.pack(side="left", fill="both", expand=True)
        self.opened_prompt = None

    def load_prompts(self):
        def show(names):
            if not isinstance(names, list):
                raise ValueError("无效提示词列表")
            self.prompt_name.configure(values=names)
            if names:
                selected = self.prompt_name.get()
                self.prompt_name.set(selected if selected in names else names[0])
                self.status.set("选择提示词后点击「打开提示词」，即可编辑分析标准。")
            else:
                self.status.set("暂无提示词文件，请先在监控任务中生成 AI 选品标准。")
        self._run(lambda: request("/api/prompts"), show)

    def open_prompt(self):
        name = self.prompt_name.get()
        if not name:
            raise ValueError("请先选择提示词")
        if self.prompt_text.get("1.0", "end-1c") != self.opened_prompt_content and not messagebox.askyesno(
                "切换提示词", "当前提示词有未保存修改，确认切换？", parent=self):
            return
        def show(data):
            self.opened_prompt = name
            self.prompt_text.delete("1.0", "end")
            self.prompt_text.insert("1.0", data["content"])
            self.opened_prompt_content = data["content"]
        self._run(lambda: request("/api/prompts/" + quote(name, safe="")), show)

    def save_prompt(self):
        if not self.opened_prompt:
            raise ValueError("请先打开提示词")
        name = self.opened_prompt
        content = self.prompt_text.get("1.0", "end-1c")
        if messagebox.askyesno("保存提示词", f"确认更新「{name}」？", parent=self):
            def saved(_result):
                self.opened_prompt_content = content
                self.status.set("提示词已保存")
            self._run(lambda: request("/api/prompts/" + quote(name, safe=""), "PUT", {"content": content}), saved)


class MonitorWindow(tk.Toplevel):
    """支持直接打开工作台的原有入口。主软件嵌入 MonitorPanel。"""

    def __init__(self, parent):
        super().__init__(parent)
        apply_theme(self)
        self.title("闲鱼选品工作台 · GameFixKit")
        self.geometry("1120x760")
        self.minsize(960, 620)
        self.panel = MonitorPanel(self)
        self.panel.pack(fill="both", expand=True)
        self.protocol("WM_DELETE_WINDOW", self.close)

    def close(self):
        if self.panel.confirm_close():
            self.destroy()
