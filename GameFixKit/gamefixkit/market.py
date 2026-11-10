"""闲鱼监控管理界面。所有持久化操作由本机监控服务处理。"""

import http.client
import json
import os
import queue
import socket
import threading
import subprocess
import tkinter as tk
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from urllib.parse import quote

from .shopping import ShoppingPanel, PriceTrend, parse_price_insights, price_label, request, result_files, valid_result_filename
from . import core
from .theme import COLORS, apply_theme


PAGE_TITLES = {
    "dashboard": "运行总览",
    "results": "选品结果", "tasks": "监控任务", "accounts": "闲鱼账号",
    "ai": "模型设置", "notifications": "通知设置", "rotation": "账号与代理",
    "logs": "运行日志", "prompts": "提示词",
}
PAGE_HINTS = {
    "dashboard": "查看任务、推荐结果与最近活动，将优化建议填入任务后再决定是否保存。",
    "results": "浏览候选商品，查看筛选依据，保留值得继续了解的结果。",
    "tasks": "设置选品条件，保存任务后再选择手动运行或定时监控。",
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

NOTIFICATION_CHANNELS = {"ntfy": "ntfy", "bark": "Bark", "wecom": "企业微信", "pushplus": "PushPlus",
                         "gotify": "Gotify", "telegram": "Telegram", "webhook": "Webhook"}


def notification_test_summary(result, channel=None):
    results = result.get("results") if isinstance(result, dict) else None
    if (not isinstance(results, dict) or not results
            or (channel is not None and set(results) != {channel})
            or any(key not in NOTIFICATION_CHANNELS or not isinstance(value, dict)
                   or type(value.get("success")) is not bool for key, value in results.items())):
        return "测试未通过：未收到有效的渠道结果，请检查监控服务版本和日志。"
    success = all(value["success"] for value in results.values())
    return ("测试成功：" if success else "测试未通过：") + "；".join(
        f"{label}：{'成功' if results[key]['success'] else '失败，请检查配置或服务日志'}"
        for key, label in NOTIFICATION_CHANNELS.items() if key in results)


def task_schedule(task, now=None):
    if not task.get("cron"):
        return "手动运行"
    if not task.get("enabled"):
        return "已停用"
    try:
        scheduled = datetime.fromisoformat(task["next_run_at"]).astimezone()
    except (KeyError, ValueError, TypeError, OverflowError, OSError):
        return "等待调度"
    seconds = int((scheduled - (now or datetime.now().astimezone())).total_seconds())
    if seconds <= 0:
        remaining = "即将执行"
    else:
        days, seconds = divmod(seconds, 86400)
        hours, seconds = divmod(seconds, 3600)
        minutes, seconds = divmod(seconds, 60)
        remaining = f"{days}天 {hours:02}:{minutes:02}:{seconds:02}" if days else f"{hours:02}:{minutes:02}:{seconds:02}"
    return f"{scheduled:%m-%d %H:%M:%S} · {remaining}"


def generation_summary(job):
    statuses = {"queued": "排队中", "running": "生成中", "completed": "已生成", "failed": "生成失败"}
    step_states = {"pending": "等待", "running": "进行中", "completed": "完成", "failed": "失败"}
    labels = {"prepare": "接收创建请求", "reference": "读取参考文件", "prompt": "构建提示词",
              "llm": "调用 AI 生成标准", "persist": "保存分析标准", "task": "创建任务记录"}
    if (not isinstance(job, dict) or not isinstance(job.get("job_id"), str) or not job["job_id"]
            or len(job["job_id"]) > 128 or not isinstance(job.get("status"), str) or job["status"] not in statuses):
        raise ValueError("无效的生成状态")
    steps = job.get("steps", [])
    if not isinstance(steps, list) or len(steps) > 32:
        raise ValueError("无效的生成步骤")
    lines = [statuses[job["status"]]]
    for step in steps:
        if (not isinstance(step, dict) or not isinstance(step.get("key"), str)
                or not isinstance(step.get("status"), str) or step["status"] not in step_states):
            raise ValueError("无效的生成步骤")
        lines.append(f"{labels.get(step['key'], '其他步骤')}：{step_states[step['status']]}")
    if job["status"] == "failed":
        lines.append("请检查模型设置和监控日志；原始错误可能包含敏感信息，不在此显示。")
    return "\n\n".join(lines)


def task_optimisation(summary):
    for key in ("total_items", "recommended_items"):
        if type(summary.get(key)) is not int or summary[key] < 0:
            raise ValueError("缺少有效的任务统计，请刷新总览后重试")
    return {"max_pages": 5 if summary["total_items"] > 80 else 4,
            "new_publish_option": "1天内" if summary["recommended_items"] > 0 else "最新",
            "free_shipping": True, "personal_only": True}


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


def task_patch(task, changes):
    # Upstream TaskUpdate turns omitted account fields into auto/None, so preserve them explicitly.
    account = task.get("account_state_file") or None
    values = {"account_state_file": account,
              "account_strategy": task.get("account_strategy") or ("fixed" if account else "auto"), **changes}
    if (values["account_strategy"] not in ("auto", "fixed", "rotate")
            or (values["account_state_file"] is not None and not isinstance(values["account_state_file"], str))
            or (values["account_strategy"] == "fixed" and not values["account_state_file"])):
        raise ValueError("任务账号策略无效，请重新读取任务后重试")
    return values


def load_region_tree():
    source = Path(__file__).resolve().parent.parent / "ai-goofish-monitor" / "web-ui" / "src" / "data" / "goofishRegions.json"
    with source.open(encoding="utf-8-sig") as stream:
        text = stream.read(1024 * 1024 + 1)
    if len(text) > 1024 * 1024:
        raise ValueError("地区数据过大")
    data = json.loads(text)
    if not isinstance(data, dict) or not data:
        raise ValueError("地区数据格式无效")
    for province, cities in data.items():
        if not isinstance(province, str) or not province or not isinstance(cities, dict):
            raise ValueError("省份数据格式无效")
        for city, districts in cities.items():
            if (not isinstance(city, str) or not city or not isinstance(districts, list)
                    or any(not isinstance(item, str) or not item for item in districts)):
                raise ValueError("市区数据格式无效")
    return data


class RegionPicker(tk.Toplevel):
    def __init__(self, parent, target, regions):
        super().__init__(parent)
        self.title("选择地区")
        self.resizable(False, False)
        self.transient(parent.winfo_toplevel())
        self.target, self.regions = target, regions
        parts = [part.strip() for part in target.get().split("/") if part.strip()]
        self.values = [tk.StringVar(value=parts[index] if index < len(parts) else "") for index in range(3)]
        body = ttk.Frame(self, padding=16)
        body.pack(fill="both", expand=True)
        self.selectors = []
        for index, label in enumerate(("省/区域", "市", "区/县")):
            ttk.Label(body, text=label).grid(row=index, column=0, sticky="w", padx=(0, 12), pady=6)
            selector = ttk.Combobox(body, textvariable=self.values[index], state="readonly", width=24)
            selector.grid(row=index, column=1, sticky="ew", pady=6)
            selector.bind("<<ComboboxSelected>>", lambda _e, level=index: self.changed(level))
            self.selectors.append(selector)
        self.selectors[0].configure(values=tuple(regions))
        self.refresh_choices()
        actions = ttk.Frame(body)
        actions.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        ttk.Button(actions, text="使用所选地区", command=self.apply).pack(side="left", padx=(0, 6))
        ttk.Button(actions, text="不限地区", command=self.clear).pack(side="left", padx=(0, 6))
        ttk.Button(actions, text="取消", command=self.destroy).pack(side="left")
        self.bind("<Escape>", lambda _e: self.destroy())
        self.grab_set()

    def refresh_choices(self):
        province, city, _district = (variable.get() for variable in self.values)
        cities = self.regions.get(province, {})
        self.selectors[1].configure(values=tuple(cities))
        self.selectors[2].configure(values=tuple(cities.get(city, [])))

    def changed(self, level):
        if level == 0:
            self.values[1].set("")
            self.values[2].set("")
            province = self.values[0].get()
            first = next(iter(self.regions.get(province, {})), "")
            if province != "全国" and first.startswith("全"):
                self.values[1].set(first)
        if level <= 1:
            self.values[2].set("")
            districts = self.regions.get(self.values[0].get(), {}).get(self.values[1].get(), [])
            if districts and districts[0].startswith("全"):
                self.values[2].set(districts[0])
        self.refresh_choices()

    def apply(self):
        province, city, district = (variable.get() for variable in self.values)
        if (province not in self.regions or (city and city not in self.regions[province])
                or (district and district not in self.regions[province].get(city, []))):
            messagebox.showerror("地区无效", "请从列表选择有效的省、市、区。", parent=self)
            return
        self.target.set("/".join(value for value in (province, city, district) if value))
        self.destroy()

    def clear(self):
        self.target.set("")
        self.destroy()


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
        self.field_actions = []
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
            if key == "region":
                action = ttk.Button(body, text="选择地区", command=self.choose_region)
                action.grid(row=row, column=2, padx=(8, 0), pady=7)
                self.field_actions.append(action)
                self.row_widgets[key] += (action,)
            elif key == "cron":
                action = ttk.Menubutton(body, text="常用定时")
                menu = tk.Menu(action, tearoff=False)
                for label, cron in (("手动运行", ""), ("每 5 分钟", "*/5 * * * *"), ("每 15 分钟", "*/15 * * * *"),
                                    ("每 30 分钟", "*/30 * * * *"), ("每小时", "0 * * * *"),
                                    ("每 2 小时", "0 */2 * * *"), ("每 6 小时", "0 */6 * * *"),
                                    ("每天 08:00", "0 8 * * *"), ("每天 12:00", "0 12 * * *"),
                                    ("每天 18:00", "0 18 * * *"), ("每天 20:00", "0 20 * * *"),
                                    ("每天 08/12/18 点", "0 8,12,18 * * *"), ("工作日 09:00", "0 9 * * 1-5"),
                                    ("周末 10:00", "0 10 * * 6,0")):
                    menu.add_command(label=label, command=lambda value=cron: self.inputs["cron"].set(value))
                action.configure(menu=menu)
                action.grid(row=row, column=2, padx=(8, 0), pady=7)
                self.field_actions.append(action)
                self.row_widgets[key] += (action,)
            control.bind("<MouseWheel>", lambda e: canvas.yview_scroll(-int(e.delta / 120), "units"))
            control.bind("<FocusIn>", lambda _e, c=holder if kind == "secret" else control: self._show_control(c))
            row += 1
        self.set({})

    def choose_region(self):
        try:
            regions = load_region_tree()
        except (OSError, ValueError):
            messagebox.showerror("地区数据不可用", "请检查本机监控项目的地区数据文件；仍可在地区输入框手工填写。", parent=self)
            return
        RegionPicker(self, self.inputs["region"], regions)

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
        for action in self.field_actions:
            action.configure(state="normal" if enabled else "disabled")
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


class TaskFinder(tk.Toplevel):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.tasks = None
        self.title("查找监控任务")
        self.geometry("640x440")
        self.minsize(480, 360)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)
        ttk.Label(self, text="搜索任务名称、关键词、需求或地区", padding=12).grid(row=0, column=0, sticky="w")
        self.query = tk.StringVar()
        self.entry = ttk.Entry(self, textvariable=self.query)
        self.entry.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 10))
        self.table = ttk.Treeview(self, columns=("name", "keyword", "state"), show="headings", height=6, selectmode="browse")
        for key, label, width in (("name", "任务", 200), ("keyword", "关键词", 150), ("state", "状态", 80)):
            self.table.heading(key, text=label)
            self.table.column(key, width=width, minwidth=60)
        self.table.grid(row=2, column=0, sticky="nsew", padx=12)
        self.status = tk.StringVar(value="正在读取任务…")
        ttk.Label(self, textvariable=self.status, style="Muted.TLabel", padding=12,
                  wraplength=440).grid(row=3, column=0, sticky="ew")
        bar = ttk.Frame(self, padding=(12, 0, 12, 12))
        bar.grid(row=4, column=0, sticky="ew")
        self.open_button = ttk.Button(bar, text="打开任务", command=self.open_selected, state="disabled")
        self.open_button.pack(side="left")
        ttk.Button(bar, text="关闭", command=self.destroy).pack(side="right")
        self.query.trace_add("write", lambda *_args: self.render())
        self.entry.bind("<Down>", lambda _e: self.move(1))
        self.entry.bind("<Up>", lambda _e: self.move(-1))
        self.table.bind("<Double-1>", self.open_selected)
        self.bind("<Return>", self.open_selected)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.entry.focus_set()

    def render(self):
        if self.tasks is None:
            return
        query = self.query.get().strip().casefold()
        matches = [task for task in self.tasks if any(query in str(task.get(key) or "").casefold()
                   for key in ("task_name", "keyword", "description", "region"))]
        self.table.delete(*self.table.get_children())
        for task in matches[:6]:
            state = "运行中" if task.get("is_running") else "已启用" if task.get("enabled") else "已停用"
            self.table.insert("", "end", iid=str(task["id"]), values=(task["task_name"], task.get("keyword") or "", state))
        rows = self.table.get_children()
        if rows:
            self.table.selection_set(rows[0])
        self.open_button.configure(state="normal" if rows else "disabled")
        self.status.set(f"找到 {len(matches)} 个任务；显示前 6 个，可继续输入缩小范围。" if len(matches) > 6 else
                        f"找到 {len(matches)} 个任务。方向键选择，Enter 打开。" if matches else "没有匹配任务，可修改搜索词或关闭后重新读取。")

    def move(self, step):
        rows = self.table.get_children()
        if rows:
            selected = self.table.selection()
            index = rows.index(selected[0]) if selected else 0
            self.table.selection_set(rows[(index + step) % len(rows)])
        return "break"

    def open_selected(self, event=None):
        if event is not None and event.type == tk.EventType.ButtonPress:
            row = self.table.identify_row(event.y)
            if not row:
                return "break"
            self.table.selection_set(row)
        selection = self.table.selection()
        if selection:
            self.owner._action(lambda: self.owner.open_found_task(int(selection[0])))
        return "break"


class MonitorPanel(ttk.Frame):
    def __init__(self, parent, embedded=False):
        super().__init__(parent)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        self.embedded = embedded
        self.pending = queue.Queue()
        self.busy = False
        self.poll_id = None
        self.actions = []
        self.status = tk.StringVar(value="连接本机监控服务 127.0.0.1:8000")
        self.tasks = []
        self.dashboard_files = {}
        self.dashboard_summaries = []
        self.dashboard_activities = []
        self.dashboard_price_file = None
        self.dashboard_price_window = None
        self.focus_file = None
        self.task_id = None
        self.loaded_settings = {}
        self.forms = []
        self.pages = {}
        self.loaded_pages = {"results"}
        self.current_page = "results"
        self.active = True
        self.opened_prompt_content = ""
        self.job_timer = None
        self.log_timer = None
        self.dashboard_timer = None
        self.schedule_timer = None
        self.job_id = None
        self.generated_payload = None
        self.generated_form = None
        self.generation_details = ""
        self.generation_window = None
        self.service_process = None
        self.task_finder = None
        header = ttk.Frame(self, padding=(12, 10))
        header.grid(row=0, column=0, sticky="ew")
        self.connection = tk.StringVar(value="本机监控 · 状态未检查")
        ttk.Label(header, textvariable=self.connection, style="Muted.TLabel").pack(side="left", padx=(0, 18))
        self._button(header, "检查连接", self.check_service)
        self._button(header, "启动服务", self.start_service)
        self.find_task_button = self._button(header, "查找任务", self.find_tasks)
        self.tabs = ttk.Notebook(self, style="Workspace.TNotebook" if embedded else "TNotebook")
        self.tabs.grid(row=1, column=0, sticky="nsew", padx=12)
        self.results = ShoppingPanel(self.tabs)
        self.tabs.add(self.results, text="选品结果")
        self.pages["results"] = self.results
        self._build_dashboard()
        self._build_tasks()
        self._build_accounts()
        self._build_settings("ai", AI_FIELDS)
        self._build_settings("notifications", NOTIFICATION_FIELDS)
        self._build_settings("rotation", ROTATION_FIELDS)
        self._build_logs()
        self._build_prompts()
        self.progress = ttk.Progressbar(self, mode="indeterminate")
        self.progress.grid(row=2, column=0, sticky="ew", padx=12)
        self.progress.grid_remove()
        self.status_label = ttk.Label(self, textvariable=self.status, padding=12,
                                      style="Muted.TLabel", wraplength=760)
        self.status_label.grid(row=3, column=0, sticky="ew")
        self.bind("<Configure>", lambda e: self.status_label.configure(wraplength=max(360, e.width - 24)))
        self.tabs.bind("<<NotebookTabChanged>>", self._tab_selected)
        self._schedule_dashboard()
        self._tick_schedules()

    @staticmethod
    def page_description(key):
        return PAGE_HINTS[key]

    def select_page(self, key):
        self.current_page = key
        self.tabs.select(self.pages[key])
        if key not in self.loaded_pages and not self.busy:
            loaders = {
                "dashboard": self.load_dashboard,
                "tasks": self.load_tasks, "accounts": self.load_accounts,
                "ai": lambda: self.load_settings("ai", self.ai_form),
                "notifications": lambda: self.load_settings("notifications", self.notifications_form),
                "rotation": lambda: self.load_settings("rotation", self.rotation_form),
                "logs": self.load_log_tasks, "prompts": self.load_prompts,
            }
            self.loaded_pages.add(key)
            self._action(loaders[key])

    def _tab_selected(self, _event=None):
        key = next((key for key, page in self.pages.items() if str(page) == self.tabs.select()), None)
        if key is not None and key != self.current_page:
            self.select_page(key)

    def confirm_close(self):
        dirty = any(form.modified() for form in self.forms)
        dirty = dirty or self.prompt_text.get("1.0", "end-1c") != self.opened_prompt_content
        dirty = dirty or self.account_text.get("1.0", "end-1c") != self.account_content
        if dirty:
            return messagebox.askyesno("尚有未保存修改", "退出会丢弃未保存的编辑。确认退出？", parent=self)
        if self.busy:
            return messagebox.askyesno("请求进行中", "本机监控服务可能仍会完成当前请求。确认关闭界面？", parent=self)
        if self.job_id:
            return messagebox.askyesno("AI 任务生成中", "关闭界面后，本机监控服务仍会继续生成任务。确认关闭？", parent=self)
        return True

    def check_service(self):
        def show(data):
            if not isinstance(data, dict):
                raise ValueError("无效服务状态")
            self.service_status.configure(state="normal")
            self.service_status.delete("1.0", "end")
            self.service_status.insert("1.0", json.dumps(data, ensure_ascii=False, indent=2))
            self.service_status.configure(state="disabled")
            self.status.set("监控服务已连接；账号页可查看配置状态。")
        self._run(lambda: request("/api/settings/status"), show)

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
        if hasattr(self, "progress"):
            self.progress.stop()
        if self.poll_id is not None:
            self.after_cancel(self.poll_id)
        if self.job_timer is not None:
            self.after_cancel(self.job_timer)
        if self.log_timer is not None:
            self.after_cancel(self.log_timer)
        if self.dashboard_timer is not None:
            self.after_cancel(self.dashboard_timer)
        if self.schedule_timer is not None:
            self.after_cancel(self.schedule_timer)
        super().destroy()

    def _tab(self, key):
        pane = ttk.Frame(self.tabs, padding=10)
        self.tabs.add(pane, text=PAGE_TITLES[key])
        self.pages[key] = pane
        return pane

    def _button(self, parent, title, action, *, grid=None):
        style = "Primary.TButton" if title in {"保存任务", "保存设置", "从登录态文件导入", "保存提示词"} else "TButton"
        if title.startswith("删除"):
            style = "Danger.TButton"
        button = ttk.Button(parent, text=title, style=style, command=lambda: self._action(action))
        if grid is None:
            button.pack(side="left", padx=(0, 6), pady=5)
        else:
            button.grid(row=grid[0], column=grid[1], sticky="w", padx=(0, 6), pady=5)
        self.actions.append(button)
        return button

    def _action(self, action):
        if self.busy:
            return
        try:
            action()
        except (ValueError, OSError) as exc:
            self.status.set(str(exc))

    def _run(self, fetch, display, *, confirms_connection=True, failed=None):
        if self.busy:
            return
        self.busy = True
        self.progress.grid()
        self.progress.start(15)
        for button in self.actions:
            button.state(["disabled"])
        for form in self.forms:
            form.set_enabled(False)
        self.prompt_text.configure(state="disabled")
        self.account_entry.configure(state="disabled")
        self.account_text.configure(state="disabled")
        self.notification_channel.configure(state="disabled")
        for selector in (self.log_task, self.prompt_name):
            selector.configure(state="disabled")
        self.status.set("正在连接本机监控服务…")

        def worker():
            try:
                self.pending.put((display, fetch(), None, confirms_connection, failed))
            except OSError:
                self.pending.put((display, None, "连接失败。点击「启动服务」或「检查连接」，然后刷新当前页面。", confirms_connection, failed))
            except (ValueError, http.client.HTTPException):
                self.pending.put((display, None, "请求未完成。请检查输入或刷新当前页面后重试。", confirms_connection, failed))

        threading.Thread(target=worker, daemon=True).start()
        self.poll_id = self.after(50, self._poll)

    def _poll(self):
        self.poll_id = None
        try:
            display, value, error, confirms_connection, failed = self.pending.get_nowait()
        except queue.Empty:
            self.poll_id = self.after(50, self._poll)
            return
        self.busy = False
        self.progress.stop()
        self.progress.grid_remove()
        for button in self.actions:
            button.state(["!disabled"])
        for form in self.forms:
            form.set_enabled(True)
        self.prompt_text.configure(state="normal")
        self.account_entry.configure(state="normal")
        self.account_text.configure(state="normal")
        self.notification_channel.configure(state="readonly")
        for selector in (self.log_task, self.prompt_name):
            selector.configure(state="readonly")
        if error:
            if failed:
                failed()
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
            if failed:
                failed()
            self.status.set("监控服务返回的数据格式不兼容，请确认服务版本后重试。")
        if not self.busy:
            self.select_page(self.current_page)

    def _build_dashboard(self):
        pane = self._tab("dashboard")
        pane.columnconfigure(0, weight=1)
        pane.rowconfigure(1, weight=1)
        pane.rowconfigure(2, weight=3)
        overview = ttk.Frame(pane)
        overview.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        controls = ttk.Frame(overview)
        controls.pack(fill="x")
        self.dashboard_status = tk.StringVar(value="尚未读取运行概况")
        self.dashboard_metrics = tk.StringVar(value="任务与商品统计将在连接服务后显示。")
        self._button(controls, "刷新状态", self.load_dashboard)
        self._button(controls, "查看任务结果", self.open_dashboard_results)
        self._button(controls, "优化选中任务", self.optimise_task)
        self.auto_dashboard = tk.BooleanVar(value=True)
        ttk.Checkbutton(controls, text="自动刷新", variable=self.auto_dashboard,
                        command=self._schedule_dashboard).pack(side="right", padx=6)
        ttk.Label(overview, text="运行概况", style="Section.TLabel").pack(anchor="w")
        ttk.Label(overview, textvariable=self.dashboard_metrics).pack(anchor="w", pady=3)
        ttk.Label(overview, textvariable=self.dashboard_status, style="Muted.TLabel", wraplength=600).pack(anchor="w")
        summary_frame = ttk.Frame(pane)
        summary_frame.grid(row=1, column=0, sticky="nsew")
        self.dashboard_table = ttk.Treeview(summary_frame, columns=("name", "state", "items", "recommended"),
                                           height=4, show="headings", selectmode="browse")
        for key, label, width in (("name", "任务/结果", 260), ("state", "状态", 100),
                                  ("items", "商品数", 80), ("recommended", "推荐数", 80)):
            self.dashboard_table.heading(key, text=label)
            self.dashboard_table.column(key, width=width, stretch=key == "name")
        scroll = ttk.Scrollbar(summary_frame, command=self.dashboard_table.yview)
        self.dashboard_table.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.dashboard_table.pack(fill="both", expand=True)
        lower = ttk.Notebook(pane)
        lower.grid(row=2, column=0, sticky="nsew", pady=(10, 0))
        prices = ttk.Frame(lower)
        lower.add(prices, text="重点结果价格")
        price_bar = ttk.Frame(prices)
        price_bar.pack(fill="x")
        self.dashboard_price_hint = tk.StringVar(value="连接服务后显示重点结果的价格趋势。")
        ttk.Label(price_bar, textvariable=self.dashboard_price_hint, wraplength=440, style="Muted.TLabel").pack(side="left", fill="x", expand=True)
        self.dashboard_expand = ttk.Button(price_bar, text="展开价格曲线", command=self.expand_dashboard_price)
        self.dashboard_expand.pack(side="right", padx=6, pady=4)
        self.dashboard_trend = PriceTrend(prices)
        self.dashboard_trend.pack(fill="both", expand=True)
        activity = ttk.Frame(lower)
        lower.add(activity, text="最近活动")
        activity_bar = ttk.Frame(activity)
        activity_bar.pack(fill="x")
        self.activity_hint = tk.StringVar(value="选择活动后打开，也可双击或按 Enter。")
        ttk.Label(activity_bar, textvariable=self.activity_hint, wraplength=440, style="Muted.TLabel").pack(side="left", fill="x", expand=True)
        self.activity_open = self._button(activity_bar, "打开活动", self.open_activity)
        self.dashboard_activity = ttk.Treeview(activity, columns=("time", "task", "status", "title"),
                                               height=3, show="headings", selectmode="browse")
        for key, label, width in (("time", "时间", 100), ("task", "任务", 130), ("status", "状态", 100), ("title", "活动", 300)):
            self.dashboard_activity.heading(key, text=label)
            self.dashboard_activity.column(key, width=width, stretch=key == "title")
        horizontal = ttk.Scrollbar(activity, orient="horizontal", command=self.dashboard_activity.xview)
        self.dashboard_activity.configure(xscrollcommand=horizontal.set)
        horizontal.pack(side="bottom", fill="x")
        activity_scroll = ttk.Scrollbar(activity, command=self.dashboard_activity.yview)
        self.dashboard_activity.configure(yscrollcommand=activity_scroll.set)
        activity_scroll.pack(side="right", fill="y")
        self.dashboard_activity.pack(fill="both", expand=True)
        self.dashboard_activity.bind("<Double-1>", self._open_activity_event)
        self.dashboard_activity.bind("<Return>", self._open_activity_event)

    def _open_activity_event(self, event):
        if event.keysym != "Return" and not self.dashboard_activity.identify_row(event.y):
            return
        self._action(self.open_activity)
        return "break"

    def open_activity(self):
        selected = self.dashboard_activity.selection()
        if not selected:
            raise ValueError("请先选择一条活动")
        activity = self.dashboard_activities[int(selected[0])]
        if activity.get("filename"):
            self._open_result_file(activity["filename"])
        elif activity.get("type") == "task":
            if "tasks" not in self.loaded_pages:
                self.loaded_pages.add("tasks")
                self.load_tasks(preserve_edits=True)
            self.select_page("tasks")
            if self.embedded:
                self.event_generate("<<MarketTasksRequested>>", when="tail")
        else:
            self.status.set("该活动没有可打开的结果。可刷新总览后重试。")

    @staticmethod
    def _price_target(data):
        if not isinstance(data, dict) or not isinstance(data.get("task_summaries", []), list):
            raise ValueError("无效的运行概况")
        if data.get("focus_file"):
            return data["focus_file"]
        return next((item.get("filename") for item in data.get("task_summaries", []) if isinstance(item, dict) and item.get("filename")), None)

    def _show_dashboard_price(self, filename, data):
        if filename != self.dashboard_price_file:
            return
        if not filename:
            self.dashboard_price_hint.set("暂无重点结果；先运行任务或刷新已有结果。")
            return
        try:
            points, _text = parse_price_insights(data)
        except (ValueError, TypeError, KeyError):
            self.dashboard_price_hint.set(f"{filename}：价格读取失败，当前价格可能已过期。")
            return
        market = data.get("market_summary", {})
        self.dashboard_price_hint.set(f"{filename}\n市场均价 {price_label(market.get('avg_price'))} · 中位价 {price_label(market.get('median_price'))}")
        self._set_dashboard_trend(points)

    def _set_dashboard_trend(self, points):
        self.dashboard_trend.set_points(points)
        if self.dashboard_price_window is not None and self.dashboard_price_window.winfo_exists():
            self.dashboard_price_window.title(f"总览价格曲线 · {self.dashboard_price_file or '暂无结果'}")
            self.dashboard_expanded_trend.set_points(points)

    def expand_dashboard_price(self):
        if self.dashboard_price_window is not None and self.dashboard_price_window.winfo_exists():
            self.dashboard_price_window.deiconify()
            self.dashboard_price_window.lift()
            return
        self.dashboard_price_window = tk.Toplevel(self)
        self.dashboard_price_window.title(f"总览价格曲线 · {self.dashboard_price_file or '暂无结果'}")
        self.dashboard_price_window.geometry("680x440")
        self.dashboard_price_window.minsize(480, 320)
        self.dashboard_expanded_trend = PriceTrend(self.dashboard_price_window)
        self.dashboard_expanded_trend.pack(fill="both", expand=True, padx=12, pady=12)
        self.dashboard_expanded_trend.set_points(self.dashboard_trend.points)

    def _build_tasks(self):
        pane = self._tab("tasks")
        pane.columnconfigure(0, weight=1)
        pane.rowconfigure(1, weight=1)
        bar = ttk.Frame(pane)
        bar.grid(row=0, column=0, sticky="ew")
        commands = (("刷新任务", self.load_tasks), ("新建任务", self.new_task),
                              ("保存任务", self.save_task), ("启动一次", lambda: self.task_action("start")),
                              ("停止任务", lambda: self.task_action("stop")), ("删除任务", self.delete_task),
                              ("生成进度", self.generation_progress), ("查看任务结果", self.open_task_results),
                              ("启用/停用任务", self.toggle_task_enabled), ("刷新状态", lambda: self.load_tasks(preserve_edits=True)))
        for index, (label, action) in enumerate(commands):
            self._button(bar, label, action, grid=(index // 4, index % 4))
        self.auto_tasks = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text="自动刷新状态", variable=self.auto_tasks,
                        command=self._schedule_dashboard).grid(row=2, column=2, columnspan=2, sticky="w", padx=6)
        split = ttk.PanedWindow(pane, orient="horizontal")
        split.grid(row=1, column=0, sticky="nsew")
        left = ttk.Frame(split)
        self.task_table = ttk.Treeview(left, columns=("name", "state", "recommended", "enabled", "schedule"), height=4, show="headings", selectmode="browse")
        self.task_table.heading("name", text="任务")
        self.task_table.heading("state", text="运行状态")
        self.task_table.heading("recommended", text="推荐数")
        self.task_table.column("name", width=210)
        self.task_table.column("state", width=85)
        self.task_table.column("recommended", width=65, stretch=False)
        self.task_table.heading("enabled", text="启用状态")
        self.task_table.column("enabled", width=75, stretch=False)
        self.task_table.heading("schedule", text="下次执行 / 剩余时间")
        self.task_table.column("schedule", width=290, stretch=False)
        task_vertical = ttk.Scrollbar(left, command=self.task_table.yview)
        self.task_table.configure(yscrollcommand=task_vertical.set)
        task_vertical.pack(side="right", fill="y")
        task_scroll = ttk.Scrollbar(left, orient="horizontal", command=self.task_table.xview)
        task_scroll.pack(side="bottom", fill="x")
        self.task_table.configure(xscrollcommand=task_scroll.set)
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
        ttk.Label(pane, text="保存带有 Cron 的启用任务会安排定时采集；「启动一次」会访问闲鱼。",
                  padding=(0, 8), wraplength=600).grid(row=2, column=0, sticky="w")
        self.task_refresh_status = tk.StringVar(value="状态每 15 秒读取；列表下次执行时间由监控服务提供。")
        ttk.Label(pane, textvariable=self.task_refresh_status, style="Muted.TLabel", wraplength=600).grid(row=3, column=0, sticky="w")

    def _task_mode_changed(self):
        mode = self.task_form.choices["decision_mode"].get(self.task_form.inputs["decision_mode"].get())
        self.task_form.show_field("keyword_rules", mode == "keyword")
        for key in ("description", "analyze_images", "ai_prompt_base_file", "ai_prompt_criteria_file"):
            self.task_form.show_field(key, mode == "ai")

    def find_tasks(self):
        if self.busy:
            return
        if self.task_finder is not None and self.task_finder.winfo_exists():
            self.task_finder.deiconify()
            self.task_finder.lift()
            self.task_finder.entry.focus_set()
            return
        finder = self.task_finder = TaskFinder(self)
        def show(data):
            if finder.winfo_exists():
                self._show_tasks(data, refresh_dashboard=False, preserve_edits=True)
                finder.tasks = self.tasks
                finder.render()
        def failed():
            if finder.winfo_exists():
                finder.status.set("任务读取失败，关闭后重试；现有编辑已保留。")
        self._run(lambda: (request("/api/tasks"), request("/api/accounts")), show, failed=failed)

    def open_found_task(self, task_id):
        if task_id != self.task_id and self.task_form.modified() and not messagebox.askyesno(
                "打开查找的任务", "当前任务有未保存修改，确认切换并丢弃这些修改？", parent=self.task_finder):
            return
        finder = self.task_finder
        def show(data):
            if not finder.winfo_exists():
                return
            self._show_tasks(data, refresh_dashboard=False, preserve_edits=True)
            task = next((task for task in self.tasks if task["id"] == task_id), None)
            if task is None:
                finder.tasks = self.tasks
                finder.render()
                finder.status.set("该任务已被删除，列表已更新；请重新选择。")
                self.status.set("该任务已被删除，当前编辑已保留。")
                return
            if task_id != self.task_id:
                self.task_id = task_id
                self.task_form.set(task)
            self.task_table.selection_set(str(task_id))
            self.task_table.see(str(task_id))
            self.loaded_pages.add("tasks")
            self.select_page("tasks")
            if self.embedded:
                self.event_generate("<<MarketTasksRequested>>", when="tail")
            finder.destroy()
            self.status.set(f"正在编辑「{task['task_name']}」；尚未保存或启动。")
        def failed():
            if finder.winfo_exists():
                finder.status.set("无法确认任务状态，关闭查找窗口后重试；当前编辑已保留。")
        self._run(lambda: (request("/api/tasks"), request("/api/accounts")), show, failed=failed)

    def load_tasks(self, *, preserve_edits=False):
        if not preserve_edits and self.task_form.modified() and not messagebox.askyesno(
                "刷新会丢弃编辑", "任务有未保存修改，确认重新读取？", parent=self):
            return
        self._run(lambda: (request("/api/tasks"), request("/api/accounts")),
                  lambda data: self._show_tasks(data, preserve_edits=preserve_edits, refresh_dashboard=not preserve_edits),
                  failed=lambda: self.task_refresh_status.set("刷新失败，任务状态可能已过期；编辑内容已保留。"))

    def _show_tasks(self, data, *, refresh_dashboard=True, preserve_edits=False):
        tasks, accounts = data
        if not isinstance(tasks, list) or not isinstance(accounts, list):
            raise ValueError("无效列表")
        if (any(not isinstance(task, dict) or type(task.get("id")) is not int or task["id"] < 0
                or not isinstance(task.get("task_name"), str)
                or any(key in task and type(task[key]) is not bool for key in ("enabled", "is_running"))
                or any(task.get(key) is not None and not isinstance(task[key], str)
                       for key in ("cron", "next_run_at", "keyword", "description", "region")) for task in tasks)
                or any(not isinstance(account, dict) or not isinstance(account.get("name"), str)
                       or not isinstance(account.get("path"), str) for account in accounts)):
            raise ValueError("无效的任务或账号记录")
        if len({task["id"] for task in tasks}) != len(tasks):
            raise ValueError("任务 ID 重复")
        keep_form = preserve_edits and (self.task_id is None or self.task_form.modified())
        recommended = {key: self.task_table.set(key, "recommended") for key in self.task_table.get_children()}
        self.tasks = tasks
        self.task_table.delete(*self.task_table.get_children())
        for task in tasks:
            self.task_table.insert("", "end", iid=str(task["id"]), values=(task["task_name"], "运行中" if task.get("is_running") else "已停止",
                                   recommended.get(str(task["id"]), "—"), "已启用" if task.get("enabled") else "已停用", task_schedule(task)))
        choices = {"自动选择": ""}
        choices.update({account["name"]: account["path"] for account in accounts})
        if keep_form:
            label = self.task_form.inputs["account_state_file"].get()
            value = self.task_form.choices["account_state_file"].get(label)
            if value:
                choices[label] = value
        self.task_form.set_choices("account_state_file", choices)
        if self.task_id is not None and self.task_table.exists(str(self.task_id)):
            self.task_table.selection_set(str(self.task_id))
            if not keep_form:
                self.task_form.set(next(task for task in tasks if task["id"] == self.task_id))
        elif not preserve_edits:
            self.new_task(force=True)
        self.status.set(f"已读取 {len(tasks)} 个任务；" + ("编辑内容已保留。" if preserve_edits else "选择任务编辑，或创建新的选品任务。"))
        if preserve_edits and self.task_id is not None and not self.task_table.exists(str(self.task_id)):
            self.status.set("正在编辑的任务已被删除；编辑内容已保留，可复制后新建任务。")
        self.task_refresh_status.set(self.status.get())
        if refresh_dashboard:
            self.load_dashboard()

    def load_dashboard(self):
        if self.busy:
            return
        self.dashboard_status.set("正在刷新运行概况…")
        def fetch():
            data = request("/api/dashboard/summary")
            filename = self._price_target(data)
            price = None
            if filename and valid_result_filename(filename):
                try:
                    price = request(f"/api/results/{quote(filename, safe='')}/insights")
                except (OSError, ValueError, http.client.HTTPException):
                    pass
            return data, filename, price
        def show(result):
            data, filename, price = result
            self._show_dashboard(data)
            self._show_dashboard_price(filename, price)
        self._run(fetch, show, failed=self._dashboard_failed)

    def _dashboard_failed(self):
        self.dashboard_status.set("刷新失败，当前统计可能已过期。请检查连接或服务版本后重试。")
        self._schedule_dashboard()

    def _schedule_dashboard(self):
        if self.dashboard_timer is not None:
            self.after_cancel(self.dashboard_timer)
            self.dashboard_timer = None
        if self.auto_dashboard.get() or self.auto_tasks.get() or self.results.auto_refresh.get():
            self.dashboard_timer = self.after(15000, self._refresh_dashboard)

    def _refresh_dashboard(self):
        if self.dashboard_timer is not None:
            self.after_cancel(self.dashboard_timer)
        self.dashboard_timer = None
        if self.active and not self.busy and not self.results.busy:
            if self.current_page == "dashboard" and self.auto_dashboard.get():
                self.load_dashboard()
            elif self.current_page == "tasks" and self.auto_tasks.get():
                self.load_tasks(preserve_edits=True)
            elif self.current_page == "results" and self.results.auto_refresh.get():
                self.results.load_files(live=True)
        self._schedule_dashboard()

    def _tick_schedules(self):
        if self.schedule_timer is not None:
            self.after_cancel(self.schedule_timer)
        self.schedule_timer = None
        if self.active and self.current_page == "tasks":
            for task in self.tasks:
                if self.task_table.exists(str(task["id"])):
                    self.task_table.set(str(task["id"]), "schedule", task_schedule(task))
        self.schedule_timer = self.after(1000, self._tick_schedules)

    def _show_dashboard(self, data):
        summary = data["summary"]
        activities = data["recent_activities"]
        task_states = data["task_summaries"]
        counters = ("running_tasks", "enabled_tasks", "result_files", "scanned_items", "recommended_items")
        if (not isinstance(summary, dict) or any(type(summary.get(key)) is not int or summary[key] < 0 for key in counters)
                or not isinstance(activities, list) or not isinstance(task_states, list)):
            raise ValueError("无效的运行概况")
        for key in ("ai_recommended_items", "keyword_recommended_items"):
            if key in summary and (type(summary[key]) is not int or summary[key] < 0):
                raise ValueError("无效的推荐统计")
        for task in task_states:
            if (not isinstance(task, dict) or (task.get("task_id") is not None and type(task["task_id"]) is not int)
                    or type(task.get("is_running")) is not bool):
                raise ValueError("无效的任务运行状态")
            if task.get("filename") is not None and not valid_result_filename(task["filename"]):
                raise ValueError("无效的任务结果集")
            if "recommended_items" in task and (type(task["recommended_items"]) is not int or task["recommended_items"] < 0):
                raise ValueError("无效的推荐数量")
            if "total_items" in task and (type(task["total_items"]) is not int or task["total_items"] < 0):
                raise ValueError("无效的商品数量")
            if "task_name" in task and not isinstance(task["task_name"], str):
                raise ValueError("无效的任务名称")
        focus = data.get("focus_file")
        if focus is not None and not valid_result_filename(focus):
            raise ValueError("无效的推荐结果集")
        updated = self._dashboard_time(summary.get("last_updated_at"))
        activity_rows = []
        for activity in activities:
            if (not isinstance(activity, dict) or any(not isinstance(activity.get(key), str)
                    for key in ("task_name", "status", "title"))):
                raise ValueError("无效的活动记录")
            if activity.get("filename") is not None and not valid_result_filename(activity["filename"]):
                raise ValueError("无效的活动结果集")
            timestamp = self._dashboard_time(activity.get("timestamp"))
            activity_rows.append((timestamp, activity["task_name"], activity["status"], activity["title"]))
        running = {task["task_id"]: task["is_running"] for task in task_states if task.get("task_id") is not None}
        for task in self.tasks:
            if task["id"] in running:
                task["is_running"] = running[task["id"]]
                self.task_table.set(str(task["id"]), "state", "运行中" if task["is_running"] else "已停止")
        self.dashboard_files = {task["task_id"]: task.get("filename") for task in task_states if task.get("task_id") is not None}
        self.focus_file = focus
        price_file = self._price_target(data)
        if price_file != self.dashboard_price_file:
            self.dashboard_price_file = price_file
            self._set_dashboard_trend([])
            self.dashboard_price_hint.set(f"{price_file}：等待价格数据。" if price_file else "暂无重点结果；先运行任务或刷新已有结果。")
        selected = self.dashboard_table.selection()
        old_key = None
        if selected:
            old = self.dashboard_summaries[int(selected[0])]
            old_key = old.get("task_id"), old.get("filename")
        self.dashboard_summaries = task_states
        self.dashboard_table.delete(*self.dashboard_table.get_children())
        for index, task in enumerate(task_states):
            name = task.get("task_name") or next((item["task_name"] for item in self.tasks if item["id"] == task.get("task_id")), None)
            self.dashboard_table.insert("", "end", iid=str(index), values=(
                name or task.get("filename") or "未命名任务", "运行中" if task["is_running"] else "已停止",
                task.get("total_items", "—"), task.get("recommended_items", "—")))
            if (task.get("task_id"), task.get("filename")) == old_key:
                self.dashboard_table.selection_set(str(index))
        for task in task_states:
            if task.get("task_id") is not None and self.task_table.exists(str(task["task_id"])):
                self.task_table.set(str(task["task_id"]), "recommended", task.get("recommended_items", "—"))
        self.dashboard_metrics.set(
            f"运行中 {summary['running_tasks']}   已启用 {summary['enabled_tasks']}   结果集 {summary['result_files']}\n"
            f"累计商品 {summary['scanned_items']}   推荐商品 {summary['recommended_items']}\n"
            f"AI 推荐 {summary.get('ai_recommended_items', '—')}   关键词推荐 {summary.get('keyword_recommended_items', '—')}")
        previous = self.dashboard_activity.selection()
        previous_activity = self.dashboard_activities[int(previous[0])] if previous else None
        self.dashboard_activities = activities
        self.dashboard_activity.delete(*self.dashboard_activity.get_children())
        for index, activity in enumerate(activities):
            self.dashboard_activity.insert("", "end", iid=str(index), values=activity_rows[index])
            if previous_activity and (activity.get("id"), activity.get("filename"), activity["title"]) == (
                    previous_activity.get("id"), previous_activity.get("filename"), previous_activity["title"]):
                self.dashboard_activity.selection_set(str(index))
        self.activity_hint.set("选择活动后打开，也可双击或按 Enter。" if activities else "暂无最近活动。可先创建任务，或刷新已有任务状态。")
        self.dashboard_status.set(f"状态读取于 {datetime.now():%H:%M:%S} · 最近采集 {updated}")
        self._schedule_dashboard()
        self.status.set("已更新运行概况；任务编辑内容保持不变。")

    def open_task_results(self):
        filename = self.dashboard_files.get(self.task_id) if self.task_id is not None else self.focus_file
        self._open_result_file(filename)

    def _open_result_file(self, filename):
        if not filename or not valid_result_filename(filename):
            raise ValueError("当前任务还没有结果，请先运行任务或刷新状态")
        if self.results.busy:
            raise ValueError("结果正在读取，请稍后重试")
        def open_result(files):
            if filename not in files:
                self.status.set("该结果集已不存在，请刷新总览或任务状态后重试。")
                return
            self.results.filename.set(filename)
            self.results.load_page(1)
            self.select_page("results")
            if self.embedded:
                self.event_generate("<<MarketResultsRequested>>", when="tail")
        self._run(result_files, open_result)

    def _dashboard_choice(self):
        selection = self.dashboard_table.selection()
        if selection:
            return self.dashboard_summaries[int(selection[0])]
        if not self.dashboard_summaries:
            raise ValueError("暂无任务或结果，请先新建任务")
        return next((task for task in self.dashboard_summaries if self.focus_file and task.get("filename") == self.focus_file), self.dashboard_summaries[0])

    def open_dashboard_results(self):
        self._open_result_file(self._dashboard_choice().get("filename"))

    def optimise_task(self):
        summary = self._dashboard_choice()
        task_id = summary.get("task_id")
        if type(task_id) is not int:
            raise ValueError("该结果集未关联现有任务，请先新建任务")
        values = task_optimisation(summary)
        if self.task_form.modified() and not messagebox.askyesno("填入优化建议", "继续会丢弃当前任务的未保存编辑。确认继续？", parent=self):
            return
        def show(data):
            tasks, accounts = data
            if not isinstance(tasks, list) or not any(isinstance(task, dict) and task.get("id") == task_id for task in tasks):
                raise ValueError("任务已删除，请刷新总览后重试")
            self._show_tasks((tasks, accounts), refresh_dashboard=False)
            self.task_id = task_id
            self.task_table.selection_set(str(task_id))
            self.task_form.set(next(task for task in tasks if task["id"] == task_id))
            for key, value in values.items():
                self.task_form.inputs[key].set(value)
            self.loaded_pages.add("tasks")
            self.select_page("tasks")
            if self.embedded:
                self.event_generate("<<MarketTasksRequested>>", when="tail")
            self.status.set("优化建议已填入，尚未保存或启动。请检查任务条件后保存。")
        self._run(lambda: (request("/api/tasks"), request("/api/accounts")), show)

    @staticmethod
    def _dashboard_time(value):
        if value is None:
            return "暂无时间"
        if not isinstance(value, str):
            raise ValueError("无效的活动时间")
        return datetime.fromisoformat(value).astimezone().strftime("%m-%d %H:%M")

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
        values = self.task_form.get()
        payload = task_payload(values)
        task_id = self.task_id
        original = next((task for task in self.tasks if task["id"] == task_id), None)
        if task_id is not None:
            if original is None:
                raise ValueError("任务已被删除，请保留所需内容后新建任务")
            payload = {key: value for key, value in payload.items() if values[key] != self.task_form.clean_values[key]}
            if not payload:
                self.status.set("没有待保存的任务修改。")
                return
        enabled = payload.get("enabled", original.get("enabled") if original else False)
        cron = payload.get("cron", original.get("cron") if original else None)
        if enabled and cron and not messagebox.askyesno(
                "启用定时采集", "保存后会按定时规则访问闲鱼。继续保存？", parent=self):
            return
        if task_id is None and payload["decision_mode"] == "ai":
            if self.job_id:
                raise ValueError("已有 AI 任务正在生成，请等待完成")
            if messagebox.askyesno("生成 AI 任务", "将调用已配置的模型生成选品标准，可能产生 API 费用。继续？", parent=self):
                self.generated_payload = payload
                self.generated_form = values
                self.generation_details = ""
                # The generation endpoint enables tasks; apply scheduling only after the job completes.
                generated = {**payload, "cron": None}
                self._run(lambda: request("/api/tasks/generate", "POST", generated), self._show_generation)
            return
        endpoint = "/api/tasks/" if task_id is None else f"/api/tasks/{task_id}"
        regenerates = task_id is not None and payload.get("decision_mode", original.get("decision_mode")) == "ai" and (
            ("decision_mode" in payload and original.get("decision_mode") != "ai")
            or ("description" in payload and payload["description"] != original.get("description")))
        if regenerates and not messagebox.askyesno("重新生成 AI 标准", "更改 AI 需求会调用模型重新生成标准，可能产生 API 费用。继续？", parent=self):
            return
        if task_id is not None:
            payload = task_patch(original, payload)
        def saved(result):
            self.task_id = result["task"]["id"]
            self.task_form.mark_clean()
            self.load_tasks()
        self._run(lambda: request(endpoint, "POST" if task_id is None else "PATCH", payload,
                                  timeout=180 if regenerates else 5), saved)

    def _show_generation(self, data):
        job = data["job"]
        details = generation_summary(job)
        if self.job_id is not None and job["job_id"] != self.job_id:
            raise ValueError("生成作业与当前请求不匹配")
        if job["status"] == "completed" and (
                not isinstance(job.get("task"), dict) or type(job["task"].get("id")) is not int
                or job["task"]["id"] < 0 or self.generated_payload is None):
            raise ValueError("无效的生成任务")
        first = not self.generation_details
        self.generation_details = details
        if first:
            self._open_generation_view()
        self._render_generation()
        if self.job_timer is not None:
            self.after_cancel(self.job_timer)
            self.job_timer = None
        self.job_id = job["job_id"]
        if job["status"] == "completed":
            self.job_id = None
            task_id = job["task"]["id"]
            payload = self.generated_payload
            def configured(_result):
                try:
                    unchanged = self.task_id is None and self.task_form.get() == self.generated_form
                except ValueError:
                    unchanged = False
                if unchanged:
                    self.task_id = task_id
                    self.task_form.mark_clean()
                self.load_tasks(preserve_edits=True)
            def failed():
                self.generation_details += "\n\n任务已生成，但启用/定时设置未确认应用成功。请刷新任务核对，避免重复创建。"
                self._render_generation()
            self._run(lambda: request(f"/api/tasks/{task_id}", "PATCH",
                                      task_patch(payload, {"enabled": payload["enabled"], "cron": payload["cron"]})), configured, failed=failed)
        elif job["status"] == "failed":
            self.job_id = None
            self.status.set("AI 任务生成失败，请检查模型设置和监控日志。")
        else:
            self.status.set("AI 选品标准生成中，请稍候…")
            self.job_timer = self.after(1500, self._generation_status)

    def _open_generation_view(self):
        if self.generation_window is not None and self.generation_window.winfo_exists():
            self.generation_window.deiconify()
            self.generation_window.lift()
            return
        self.generation_window = tk.Toplevel(self)
        self.generation_window.title("AI 任务生成进度")
        self.generation_window.geometry("500x420")
        self.generation_window.minsize(360, 300)
        frame = ttk.Frame(self.generation_window, padding=12)
        frame.pack(fill="both", expand=True)
        self.generation_text = tk.Text(frame, width=32, height=10, wrap="word", state="disabled")
        scroll = ttk.Scrollbar(frame, command=self.generation_text.yview)
        self.generation_text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.generation_text.pack(fill="both", expand=True)
        ttk.Button(self.generation_window, text="刷新进度", command=lambda: self._action(self.generation_progress)).pack(pady=(0, 12))

    def _render_generation(self):
        if self.generation_window is not None and self.generation_window.winfo_exists():
            self.generation_text.configure(state="normal")
            self.generation_text.delete("1.0", "end")
            self.generation_text.insert("1.0", self.generation_details)
            self.generation_text.configure(state="disabled")

    def _generation_failed(self):
        self.generation_details += "\n\n状态读取中断；可点「刷新进度」重试读取，不要重复创建任务。"
        self._render_generation()

    def _generation_status(self):
        self.job_timer = None
        if self.busy:
            self.job_timer = self.after(1500, self._generation_status)
        else:
            job_id = self.job_id
            self._run(lambda: request("/api/tasks/generate-jobs/" + quote(job_id, safe="")), self._show_generation,
                      failed=self._generation_failed)

    def generation_progress(self):
        if not self.job_id and not self.generation_details:
            raise ValueError("当前没有正在生成的 AI 任务")
        self._open_generation_view()
        self._render_generation()
        if not self.job_id:
            return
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
        self._run(lambda: request(f"/api/tasks/{action}/{task_id}", "POST"), lambda _r: self.load_tasks(preserve_edits=True))

    def toggle_task_enabled(self):
        task = next((task for task in self.tasks if task["id"] == self.task_id), None)
        if task is None:
            raise ValueError("请先选择仍存在的任务")
        enabled = not task.get("enabled", False)
        message = ("启用后将恢复已有 Cron 定时采集。" if enabled and task.get("cron") else
                   "启用任务后仍需手动启动采集。" if enabled else "停用将取消定时调度，不会停止已经运行的采集；可另点「停止任务」。")
        if not messagebox.askyesno("启用/停用任务", message + "只更改已保存任务的启用状态。继续？", parent=self):
            return
        task_id = task["id"]
        payload = task_patch(task, {"enabled": enabled})
        self._run(lambda: request(f"/api/tasks/{task_id}", "PATCH", payload),
                  lambda _r: self.load_tasks(preserve_edits=True))

    def delete_task(self):
        if self.task_id is None:
            raise ValueError("请先选择任务")
        task_id = self.task_id
        if messagebox.askyesno("删除任务", "将停止并删除当前任务，以及服务端判定不再共享的结果、价格历史和日志。此操作不能撤销。确认删除？", parent=self):
            self._run(lambda: request(f"/api/tasks/{task_id}", "DELETE"), lambda _r: self.load_tasks())

    def _build_accounts(self):
        pane = self._tab("accounts")
        pane.columnconfigure(0, weight=1)
        pane.rowconfigure(3, weight=1)
        name_row = ttk.Frame(pane)
        name_row.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(name_row, text="账号名称").pack(side="left", padx=(0, 10))
        self.account_name = tk.StringVar(value="xianyu_1")
        self.account_entry = ttk.Entry(name_row, textvariable=self.account_name, width=24)
        self.account_entry.pack(side="left")
        ttk.Label(name_row, text="使用英文字母、数字、下划线或短横线", padding=(10, 0)).pack(side="left")
        bar = ttk.Frame(pane)
        bar.grid(row=1, column=0, sticky="ew")
        self._button(bar, "刷新账号", self.load_accounts)
        self._button(bar, "从登录态文件导入", self.import_account)
        self._button(bar, "删除选中账号", self.delete_account)
        editor_bar = ttk.Frame(pane)
        editor_bar.grid(row=2, column=0, sticky="ew")
        for title, action in (("读取登录态", self.open_account), ("保存登录态", self.save_account),
                              ("新建账号", self.new_account), ("用此账号新建任务", self.task_from_account)):
            self._button(editor_bar, title, action)
        split = ttk.PanedWindow(pane, orient="horizontal")
        split.grid(row=3, column=0, sticky="nsew")
        account_list = ttk.Frame(split)
        self.account_table = ttk.Treeview(account_list, columns=("name",), height=3, show="headings", selectmode="browse")
        self.account_table.heading("name", text="闲鱼账号")
        self.account_table.pack(fill="both", expand=True)
        self.account_table.bind("<<TreeviewSelect>>", self.select_account)
        ttk.Label(pane, text="浏览器登录后导出 JSON；读取/编辑登录态会显示敏感内容。", wraplength=600,
                  padding=(0, 8)).grid(row=4, column=0, sticky="w")
        self.accounts = []
        self.account_content = ""
        account_tabs = ttk.Notebook(split)
        split.add(account_list, weight=1)
        split.add(account_tabs, weight=2)
        for attribute, title in (("account_text", "登录态 JSON（含敏感信息）"), ("service_status", "配置与运行状态")):
            body = ttk.Frame(account_tabs)
            text = tk.Text(body, height=6, wrap="word", undo=attribute == "account_text")
            scrollbar = ttk.Scrollbar(body, command=text.yview)
            text.configure(yscrollcommand=scrollbar.set)
            scrollbar.pack(side="right", fill="y")
            text.pack(fill="both", expand=True)
            account_tabs.add(body, text=title)
            setattr(self, attribute, text)
        self.service_status.configure(state="disabled")
        default_bar = ttk.Frame(pane)
        default_bar.grid(row=5, column=0, sticky="ew")
        self._button(default_bar, "导入默认登录态", self.import_default_state)
        self._button(default_bar, "删除默认登录态", self.delete_default_state)
        self._button(default_bar, "读取配置状态", self.check_service)

    def select_account(self, _event=None):
        if self.busy:
            return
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
        if not 1 <= len(name) <= 50 or any(not (char.isascii() and (char.isalnum() or char in "_-")) for char in name):
            raise ValueError("账号名称请使用英文字母、数字、下划线或短横线")
        existing = any(account["name"] == name for account in self.accounts)
        if not messagebox.askyesno("保存登录态", f"将登录态保存为账号「{name}」。继续？", parent=self):
            return
        endpoint = "/api/accounts/" + quote(name, safe="") if existing else "/api/accounts"
        payload = {"content": content} if existing else {"name": name, "content": content}
        self._run(lambda: request(endpoint, "PUT" if existing else "POST", payload), lambda _r: self.load_accounts())

    def _discard_account_edits(self):
        return self.account_text.get("1.0", "end-1c") == self.account_content or messagebox.askyesno(
            "未保存的登录态", "继续会丢弃当前登录态编辑。确认继续？", parent=self)

    def new_account(self):
        if self._discard_account_edits():
            self.account_table.selection_remove(*self.account_table.selection())
            self.account_name.set("")
            self.account_text.delete("1.0", "end")
            self.account_content = ""

    def open_account(self):
        name = self.account_name.get().strip()
        if not any(account["name"] == name for account in self.accounts):
            raise ValueError("请先读取并选择已有账号")
        if not self._discard_account_edits():
            return
        def show(data):
            content = data["content"]
            if not isinstance(content, str) or not isinstance(json.loads(content), dict):
                raise ValueError("无效登录态")
            self.account_text.delete("1.0", "end")
            self.account_text.insert("1.0", content)
            self.account_content = content
        self._run(lambda: request("/api/accounts/" + quote(name, safe="")), show)

    def save_account(self):
        name = self.account_name.get().strip()
        content = self.account_text.get("1.0", "end-1c")
        if not 1 <= len(name) <= 50 or any(not (char.isascii() and (char.isalnum() or char in "_-")) for char in name):
            raise ValueError("账号名称需为 1–50 个英文字母、数字、下划线或短横线")
        if len(content.encode("utf-8")) > 4 * 1024 * 1024 or not isinstance(json.loads(content), dict):
            raise ValueError("登录态必须为不超过 4 MB 的 JSON 对象")
        existing = any(account["name"] == name for account in self.accounts)
        if not messagebox.askyesno("保存登录态", f"确认{'覆盖' if existing else '创建'}账号「{name}」的登录态？", parent=self):
            return
        path = "/api/accounts/" + quote(name, safe="") if existing else "/api/accounts"
        def saved(_result):
            self.account_content = content
            self.load_accounts()
        self._run(lambda: request(path, "PUT" if existing else "POST", {"content": content} if existing else {"name": name, "content": content}), saved)

    def task_from_account(self):
        name = self.account_name.get().strip()
        account = next((account for account in self.accounts if account["name"] == name), None)
        if account is None:
            raise ValueError("请先读取并选择账号")
        if self.task_form.modified() and not messagebox.askyesno("新建任务", "将丢弃当前任务编辑。继续？", parent=self):
            return
        self.loaded_pages.add("tasks")
        def show(data):
            self._show_tasks(data, refresh_dashboard=False)
            self.new_task(force=True)
            self.task_form.inputs["account_strategy"].set("固定账号")
            self.task_form.inputs["account_state_file"].set(name)
            self.select_page("tasks")
            if self.embedded:
                self.event_generate("<<MarketTasksRequested>>", when="tail")
            self.load_dashboard()
        self._run(lambda: (request("/api/tasks"), request("/api/accounts")), show)

    def import_default_state(self):
        filename = filedialog.askopenfilename(parent=self, title="导入默认登录态", filetypes=[("JSON 文件", "*.json")])
        if not filename:
            return
        with open(filename, encoding="utf-8-sig") as stream:
            content = stream.read(4 * 1024 * 1024 + 1)
        if len(content.encode("utf-8")) > 4 * 1024 * 1024 or not isinstance(json.loads(content), dict):
            raise ValueError("请选择不超过 4 MB 的登录态 JSON 对象")
        if messagebox.askyesno("默认登录态", "覆盖监控服务的 xianyu_state.json？不会替换独立账号。", parent=self):
            self._run(lambda: request("/api/login-state", "POST", {"content": content}), lambda _r: self.check_service())

    def delete_default_state(self):
        if messagebox.askyesno("删除默认登录态", "删除监控服务的默认登录态？此操作不能撤销，独立账号将保留。", parent=self):
            self._run(lambda: request("/api/login-state", "DELETE"), lambda _r: self.check_service())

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
        if section == "notifications":
            self.notification_channel = ttk.Combobox(pane, state="readonly", values=("全部已配置渠道", *NOTIFICATION_CHANNELS))
            self.notification_channel.set("全部已配置渠道")
            self.notification_channel.pack(anchor="w", pady=6)
            self.notification_results = tk.StringVar(value="最近一次通知测试：尚未发送。")
            self.notification_report = ttk.Label(pane, textvariable=self.notification_results, style="Muted.TLabel", wraplength=600)
            self.notification_report.pack(anchor="w", fill="x", pady=(0, 6))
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
        if section == "ai" and form.clear_fields["OPENAI_API_KEY"].get():
            raise ValueError("原服务的模型测试会回退到已保存的 API Key；请先保存清除结果，再测试。")
        values = {key: value for key, value in form.get().items()
                  if key not in form.clear_fields or value or form.clear_fields[key].get()}
        payload = {"settings": values} if section == "notifications" else values
        if section == "notifications" and self.notification_channel.get() != "全部已配置渠道":
            payload["channel"] = self.notification_channel.get()
        if messagebox.askyesno("发送测试请求", "将连接外部服务，模型测试可能产生 API 费用。继续？", parent=self):
            def show(result):
                if section == "notifications":
                    summary = notification_test_summary(result, payload.get("channel"))
                    self.notification_results.set("最近一次通知测试：" + summary)
                    self.status.set(summary)
                else:
                    successful = isinstance(result, dict) and result.get("success") is True
                    self.status.set("测试成功" if successful else "测试未通过，请检查服务日志和配置。")
            def failed():
                if section == "notifications":
                    self.notification_results.set("最近一次通知测试：请求未完成，未确认送达。请检查连接或配置后重试。")
            if section == "notifications":
                self.notification_results.set("最近一次通知测试：正在发送，请稍候…")
            self._run(lambda: request(f"/api/settings/{section}/test", "POST", payload, timeout=45), show, failed=failed)

    def _build_logs(self):
        pane = self._tab("logs")
        bar = ttk.Frame(pane)
        bar.pack(fill="x")
        self.log_task = ttk.Combobox(bar, state="readonly", width=42)
        self.log_task.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, 6))
        self.log_task.bind("<<ComboboxSelected>>", lambda _e: self._action(self.load_logs))
        self._button(bar, "读取任务", self.load_log_tasks, grid=(1, 0))
        self._button(bar, "刷新日志", self.load_logs, grid=(1, 1))
        self._button(bar, "更早日志", lambda: self.load_logs(earlier=True), grid=(1, 2))
        self._button(bar, "清空日志", self.clear_logs, grid=(1, 3))
        self.auto_logs = tk.BooleanVar(value=True)
        log_options = ttk.Frame(pane)
        log_options.pack(fill="x", pady=6)
        ttk.Checkbutton(log_options, text="自动刷新当前任务日志（每 2 秒）", variable=self.auto_logs,
                        command=self._schedule_logs).pack(side="left", padx=(0, 16))
        self.log_autoscroll = tk.BooleanVar(value=True)
        self.log_scroll_toggle = ttk.Checkbutton(log_options, text="自动滚动到最新", variable=self.log_autoscroll,
                        command=lambda: self.log_text.see("end") if self.log_autoscroll.get() else None)
        self.log_scroll_toggle.pack(side="left")
        log_body = ttk.Frame(pane)
        log_body.pack(fill="both", expand=True)
        self.log_text = tk.Text(log_body, wrap="word", state="disabled", padx=12, pady=12)
        log_scroll = ttk.Scrollbar(log_body, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)
        log_scroll.pack(side="right", fill="y")
        self.log_text.pack(side="left", fill="both", expand=True)
        self.log_offset = 0
        self.log_position = 0
        self.log_task_id = None
        self.log_tasks = []

    def _schedule_logs(self):
        if self.log_timer is not None:
            self.after_cancel(self.log_timer)
            self.log_timer = None
        if self.auto_logs.get():
            self.log_timer = self.after(2000, self._refresh_logs)

    def _refresh_logs(self):
        if self.log_timer is not None:
            self.after_cancel(self.log_timer)
        self.log_timer = None
        if self.active and self.auto_logs.get() and self.current_page == "logs" and not self.busy and self.log_task.current() >= 0:
            self.load_logs(live=True)
        self._schedule_logs()

    def load_log_tasks(self):
        def show(tasks):
            if (not isinstance(tasks, list) or any(not isinstance(task, dict)
                    or type(task.get("id")) is not int or task["id"] < 0
                    or not isinstance(task.get("task_name"), str) for task in tasks)
                    or len({task["id"] for task in tasks}) != len(tasks)):
                raise ValueError("无效任务列表")
            self.log_tasks = tasks
            self.log_task.configure(values=[t["task_name"] for t in tasks])
            if tasks:
                index = next((i for i, task in enumerate(tasks) if task["id"] == self.log_task_id), None)
                if index is None:
                    index = next((i for i, task in enumerate(tasks) if task.get("is_running")), 0)
                self.log_task.current(index)
                self.load_logs(live=tasks[index]["id"] == self.log_task_id)
            else:
                self.log_task.set("")
                self.log_task_id = None
                self.log_offset = self.log_position = 0
                self.log_text.configure(state="normal")
                self.log_text.delete("1.0", "end")
                self.log_text.configure(state="disabled")
                self.status.set("还没有监控任务。创建任务后即可在这里查看日志。")
        self._run(lambda: request("/api/tasks"), show)

    def load_logs(self, earlier=False, live=False):
        index = self.log_task.current()
        if index < 0:
            raise ValueError("请先读取并选择任务")
        task_id = self.log_tasks[index]["id"]
        changed_task = task_id != self.log_task_id
        if changed_task:
            live = False
            earlier = False
        offset = self.log_offset if earlier else 0
        def show(data):
            content = data["new_content"] if live else data["content"]
            position = data.get("new_pos", 0)
            if (not isinstance(content, str) or type(position) is not int or position < 0
                    or (not live and (type(data.get("next_offset")) is not int or data["next_offset"] < 0
                                      or type(data.get("has_more")) is not bool))):
                raise ValueError("无效日志")
            truncated = live and position < self.log_position
            view_index = self.log_text.index("@0,0")
            replacing = (not live and not earlier) or truncated
            self.log_text.mark_set("reading_position", view_index)
            self.log_text.mark_gravity("reading_position", "right")
            self.log_text.configure(state="normal")
            if replacing:
                self.log_text.delete("1.0", "end")
            if not truncated:
                self.log_text.insert("end" if live else "1.0", content + ("\n" if earlier and content else ""))
            if len(self.log_text.get("1.0", "end-1c")) > 200000:
                self.log_text.delete("1.0", "end-150000c")
            if earlier or (not self.log_autoscroll.get() and not changed_task):
                self.log_text.yview(view_index if replacing else "reading_position")
            elif self.log_autoscroll.get():
                self.log_text.see("end")
            else:
                self.log_text.yview_moveto(0)
            self.log_text.mark_unset("reading_position")
            self.log_text.configure(state="disabled")
            self.log_task_id = task_id
            if not earlier:
                self.log_position = 0 if truncated else position
            if not live:
                self.log_offset = data["next_offset"]
            self.status.set("日志已更新" if live else "可继续读取更早日志" if data["has_more"] else "日志已读完")
            self._schedule_logs()
        path = f"/api/logs?task_id={task_id}&from_pos={self.log_position}" if live else (
            f"/api/logs/tail?task_id={task_id}&offset_lines={offset}&limit_lines=100")
        self._run(lambda: request(path), show, failed=self._schedule_logs)

    def clear_logs(self):
        index = self.log_task.current()
        if index < 0:
            raise ValueError("请先选择任务")
        task_id = self.log_tasks[index]["id"]
        if messagebox.askyesno("清空日志", "永久清空当前任务日志？此操作不能撤销。", parent=self):
            self._run(lambda: request(f"/api/logs?task_id={task_id}", "DELETE"), lambda _r: self.load_logs())

    def _build_prompts(self):
        pane = self._tab("prompts")
        bar = ttk.Frame(pane)
        bar.pack(fill="x")
        self.prompt_name = ttk.Combobox(bar, state="readonly", width=42)
        self.prompt_name.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 6))
        self._button(bar, "刷新列表", self.load_prompts, grid=(1, 0))
        self._button(bar, "打开提示词", self.open_prompt, grid=(1, 1))
        self._button(bar, "保存提示词", self.save_prompt, grid=(1, 2))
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
