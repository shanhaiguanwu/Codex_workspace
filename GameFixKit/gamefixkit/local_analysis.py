"""所选商品的独立本地文字分析窗口，不改原结果或云端配置。"""

import sqlite3
import time
import tkinter as tk
from datetime import datetime
from tkinter import messagebox, ttk

from . import details, local_ai


class LocalAnalysis(tk.Toplevel):
    def __init__(self, owner, record):
        snapshot = local_ai.product_text(record)
        original = details.record_details(record)["analysis_details"]
        super().__init__(owner)
        self.owner = owner
        self.request = None
        self.snapshot = snapshot
        item = record.get("商品信息", {})
        self.product_label = f"{str(item.get('商品标题') or '')[:100]}（ID：{str(item.get('商品ID') or '未提供')[:80]}）"
        self.title("本地文字分析 · " + self.product_label[:60])
        self.geometry("760x680")
        self.minsize(560, 600)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(4, weight=1)
        ttk.Label(self, text=self.product_label, wraplength=520, padding=10).grid(row=0, column=0, sticky="ew")
        config = ttk.Frame(self, padding=(10, 0))
        config.grid(row=1, column=0, sticky="ew")
        config.columnconfigure(1, weight=1)
        try:
            values = local_ai.load_settings()
            notice = "独立于云端配置；仅发送当前文字快照，不看图、不覆盖原分析。"
        except (OSError, ValueError, sqlite3.Error):
            values = dict(local_ai.DEFAULTS)
            notice = "本地配置读取失败，暂用默认值；请检查备份库或回滚后重开。"
        self.inputs = {}
        self.controls = []
        for row, (key, title) in enumerate((("base_url", "本机接口地址"), ("model", "本地模型名称"), ("timeout", "等待上限（秒）"))):
            ttk.Label(config, text=title).grid(row=row, column=0, sticky="w", padx=(0, 12), pady=3)
            variable = tk.StringVar(value=str(values[key]))
            control = ttk.Combobox(config, textvariable=variable) if key == "model" else ttk.Entry(config, textvariable=variable)
            control.grid(row=row, column=1, sticky="ew", pady=3)
            self.inputs[key] = variable
            self.controls.append(control)
            if key == "model":
                self.model_selector = control
        self.models_button = ttk.Button(config, text="读取模型", command=self.read_models)
        self.models_button.grid(row=0, column=2, padx=(8, 0), pady=3)
        self.test_button = ttk.Button(config, text="测试连接", command=self.test_connection)
        self.test_button.grid(row=1, column=2, padx=(8, 0), pady=3)
        ttk.Label(self, text="例如 Ollama：http://127.0.0.1:11434/v1；LM Studio：端口 1234。使用已下载的本地模型。",
                  style="Muted.TLabel", wraplength=520, padding=(10, 6)).grid(row=2, column=0, sticky="ew")
        criteria_frame = ttk.LabelFrame(self, text="选品要求（保存时记入本地配置）", padding=6)
        criteria_frame.grid(row=3, column=0, sticky="ew", padx=10, pady=(0, 8))
        self.criteria = tk.Text(criteria_frame, height=3, wrap="word", undo=True)
        scroll = ttk.Scrollbar(criteria_frame, command=self.criteria.yview)
        self.criteria.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.criteria.pack(fill="both", expand=True)
        self.criteria.insert("1.0", values["criteria"])
        tabs = ttk.Notebook(self)
        tabs.grid(row=4, column=0, sticky="nsew", padx=10)
        for name, title, content in (("result", "本地分析", "尚未分析。点击「开始本地分析」后确认发送；结果仅在本窗口保留，关闭后清除。"),
                                      ("original", "原分析（保留）", original), ("sent_text", "发送文字预览", snapshot)):
            frame = ttk.Frame(tabs)
            text = tk.Text(frame, wrap="word", state="normal", height=6, padx=8, pady=8)
            scrollbar = ttk.Scrollbar(frame, command=text.yview)
            text.configure(yscrollcommand=scrollbar.set)
            scrollbar.pack(side="right", fill="y")
            text.pack(fill="both", expand=True)
            text.insert("1.0", content)
            text.configure(state="disabled")
            tabs.add(frame, text=title)
            setattr(self, name, text)
        bar = ttk.Frame(self, padding=10)
        bar.grid(row=5, column=0, sticky="ew")
        self.save_button = ttk.Button(bar, text="保存本地配置", command=self.save)
        self.save_button.pack(side="left", padx=(0, 8))
        self.start_button = ttk.Button(bar, text="开始本地分析", command=self.start, style="Primary.TButton")
        self.start_button.pack(side="left")
        self.stop_button = ttk.Button(bar, text="停止等待", command=self.stop, state="disabled")
        self.stop_button.pack(side="right")
        self.status = tk.StringVar(value=notice)
        ttk.Label(self, textvariable=self.status, style="Muted.TLabel", wraplength=520,
                  padding=(10, 0, 10, 10)).grid(row=6, column=0, sticky="ew")
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.inputs["base_url"].trace_add("write", lambda *_args: self._connection_changed(address=True))
        self.inputs["model"].trace_add("write", lambda *_args: self._connection_changed())

    def connection_settings(self):
        try:
            timeout = int(self.inputs["timeout"].get())
        except ValueError:
            raise ValueError("等待上限须为 30 到 600 的整数") from None
        return local_ai.validate_settings({**local_ai.DEFAULTS, "base_url": self.inputs["base_url"].get().strip(), "timeout": timeout})

    def settings(self):
        return local_ai.validate_settings({**self.connection_settings(), "model": self.inputs["model"].get().strip(),
                                         "criteria": self.criteria.get("1.0", "end-1c").strip()})

    def _connection_changed(self, *, address=False):
        if address:
            self.model_selector.configure(values=())
        self.status.set("地址已更改，请重新读取模型并测试连接。" if address else "模型已更改，请重新测试连接。")

    def read_models(self):
        if self.owner.busy:
            self.status.set("当前操作尚未结束，请稍后读取模型。")
            return
        try:
            request = local_ai.ModelListRequest(self.connection_settings())
        except ValueError as exc:
            self.status.set(str(exc))
            return
        if not messagebox.askyesno("读取本地模型列表", f"地址：{request.settings['base_url']}\n"
                "仅查询服务可见的模型名称，不发送商品或选品要求、不发起推理。继续读取？", parent=self):
            return
        def show(names, _elapsed):
            if self.connection_settings()["base_url"] != request.settings["base_url"]:
                self.status.set("地址已更改，列表已丢弃；请重新读取。")
                return
            self.model_selector.configure(values=names)
            self.status.set(f"已读取 {len(names)} 个可选模型（已去重并过滤 cloud 名称）。请选择或手填；列表不代表推理可用。" if names else
                            "服务可达，但没有可选模型（cloud 名称已过滤）。请检查服务中的模型，仍可手工填写。")
        self._probe(request, "读取模型", show)

    def test_connection(self):
        if self.owner.busy:
            self.status.set("当前操作尚未结束，请稍后测试连接。")
            return
        try:
            request = local_ai.ConnectionTestRequest({**self.connection_settings(), "model": self.inputs["model"].get().strip()})
        except ValueError as exc:
            self.status.set(str(exc))
            return
        if not messagebox.askyesno("测试本地模型连接", f"地址：{request.settings['base_url']}\n模型：{request.settings['model']}\n"
                "将发送固定测试文字，检查简单结构化输出，不含商品或选品要求。模型可能加载并占用本机资源。继续测试？", parent=self):
            return
        def show(value, elapsed):
            current = self.connection_settings()
            if (current["base_url"] != request.settings["base_url"]
                    or self.inputs["model"].get().strip() != request.settings["model"]):
                self.status.set("地址或模型已更改，测试结果已丢弃；请重新测试。")
            elif value is True:
                self.status.set(f"连接测试通过：{request.settings['model'][:60]}，用时 {elapsed:.1f} 秒。仅验证简单结构化请求，不代表选品效果。")
            else:
                self.status.set("连接测试未通过，未收到有效结果；请检查模型后重试。")
        self._probe(request, "连接测试", show)

    def _probe(self, request, label, display):
        self.request = request
        self._busy(True)
        started = time.monotonic()
        def fetch():
            try:
                return request.run(), None
            except ValueError as exc:
                return None, str(exc)
        def show(response):
            if not self.winfo_exists():
                return
            self._busy(False)
            self.request = None
            value, error = response
            if request.cancelled.is_set():
                error = "已停止等待或达到等待上限；推理测试的模型可能仍在计算。"
            if error:
                self.status.set(label + "未完成：" + error)
            else:
                display(value, time.monotonic() - started)
            self.owner.status.set(self.status.get())
        self.owner._start(fetch, show, failed=lambda: show((None, "本地服务请求未完成，请检查后重试。")))
        self.status.set(f"正在{label}，最多等待 {request.settings['timeout']} 秒；可停止等待。")
        self.owner.status.set("正在进行已确认的本地模型操作…")

    def save(self):
        try:
            values = self.settings()
            if messagebox.askyesno("保存本地模型配置", "只更新 GameFixKit 的本地文字模型配置及选品要求，可通过备份回滚。确认保存？", parent=self):
                local_ai.save_settings(values)
                self.status.set("本地配置已保存；重开分析窗口可恢复。")
        except ValueError as exc:
            self.status.set(str(exc))
        except (OSError, sqlite3.Error):
            self.status.set("本地配置保存失败，原配置保留；请检查备份库后重试。")

    def _busy(self, value):
        for control in (*self.controls, self.criteria, self.save_button, self.start_button, self.models_button, self.test_button):
            control.configure(state="disabled" if value else "normal")
        self.stop_button.configure(state="normal" if value else "disabled")

    def start(self):
        if self.owner.busy:
            self.status.set("当前操作尚未结束，请稍后再开始本地分析。")
            return
        try:
            settings = self.settings()
            request = local_ai.AnalysisRequest(settings, self.snapshot)
        except ValueError as exc:
            self.status.set(str(exc))
            return
        if not messagebox.askyesno("发送到本地模型", f"商品：{self.product_label}\n模型：{settings['model']}\n地址：{settings['base_url']}\n"
                "将发送「发送文字预览」中的快照及选品要求，仅分析文字。原分析保持不变。继续？", parent=self):
            return
        self.request = request
        self._busy(True)
        self.result.configure(state="normal")
        self.result.delete("1.0", "end")
        self.result.insert("1.0", "正在等待本地文字分析；本次结果尚未生成，不代表不推荐。")
        self.result.configure(state="disabled")
        def fetch():
            try:
                return request.run(), None
            except ValueError as exc:
                return None, str(exc)
        def show(response):
            if not self.winfo_exists():
                return
            result, error = response
            self._busy(False)
            self.request = None
            if request.cancelled.is_set():
                error = "本次分析未完成：已停止等待或达到等待上限；模型服务可能仍在计算。"
            if error:
                content = "本次分析未完成，未产生推荐结论。\n\n" + error
            else:
                content = f"本地模型：{settings['model']}\n接口：{settings['base_url']}\n时间：{datetime.now().astimezone().isoformat(timespec='seconds')}\n商品：{self.product_label}\n仅文字分析；原分析保留。\n\n"
                verdicts = {"recommend": "推荐", "reject": "不推荐", "uncertain": "待确认"}
                content += details.render({"本地结论": {"建议": verdicts[result["recommendation"]], "理由": result["reason"], "风险": result["risk_tags"]},
                    "逐项依据": [{"检查项": row["criterion"], "结论": {"pass": "通过", "fail": "不通过", "uncertain": "待确认"}[row["verdict"]],
                                 "文字依据": row["evidence"]} for row in result["checks"]], "向卖家确认的问题": result["questions"]})
            self.result.configure(state="normal")
            self.result.delete("1.0", "end")
            self.result.insert("1.0", content)
            self.result.configure(state="disabled")
            self.status.set("本次分析未完成，可检查设置后手动重试。" if error else "本地文字分析完成；结果仅在本窗口保留，原记录未修改。")
            self.owner.status.set(self.status.get())
        self.owner._start(fetch, show, failed=lambda: show((None, "本地分析请求未完成，请检查服务后重试。")))
        self.status.set(f"正在等待本地文字模型，最多 {settings['timeout']} 秒；可停止等待。")
        self.owner.status.set("正在进行已确认的本地文字分析…")

    def stop(self):
        if self.request:
            self.request.cancel()
            self.status.set("正在停止等待；不保证终止模型服务的计算。")

    def destroy(self):
        self.stop()
        super().destroy()
