"""本机监控 API 与选品结果浏览。"""

import http.client
import csv
import json
import os
import queue
import threading
import tempfile
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from urllib.parse import quote, urlencode, urlsplit


EXAMPLE = "RTX_4070_SUPER_full_data.jsonl"
PAGE_SIZE = 20


def request(path, method="GET", payload=None, timeout=5):
    if not path.startswith("/api/") or any(char in path for char in "\r\n"):
        raise ValueError("无效的监控接口路径")
    if method not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
        raise ValueError("无效的监控请求")
    connection = http.client.HTTPConnection("127.0.0.1", 8000, timeout=timeout)
    try:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        connection.request(method, path, body=body, headers={"Content-Type": "application/json"})
        response = connection.getresponse()
        if not 200 <= response.status < 300:
            raise ValueError(f"监控服务返回 HTTP {response.status}")
        limit = 4 * 1024 * 1024
        body = response.read(limit + 1)
        if len(body) > limit:
            raise ValueError("监控服务响应过大")
        data = json.loads(body)
        if not isinstance(data, (dict, list)):
            raise ValueError("监控服务返回了无效的数据")
        return data
    finally:
        connection.close()


def _get(path):
    data = request("/api/results/" + path)
    if not isinstance(data, dict):
        raise ValueError("监控服务返回了无效的数据")
    return data


def result_files():
    files = _get("files").get("files")
    if not isinstance(files, list) or any(
        not isinstance(name, str) or not name.endswith(".jsonl")
        or "/" in name or "\\" in name or ".." in name for name in files
    ):
        raise ValueError("结果集列表格式无效")
    return files


def result_page(filename, page, **filters):
    query = urlencode({"page": page, "limit": PAGE_SIZE, **filters})
    data = _get(f"{quote(filename, safe='')}?{query}")
    items = data.get("items")
    total = data.get("total_items")
    if (type(total) is not int or total < 0 or not isinstance(items, list)
            or any(not isinstance(item, dict) for item in items)):
        raise ValueError("商品分页格式无效")
    return items, max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)


def product_link(value):
    if not isinstance(value, str) or any(ord(char) <= 32 for char in value) or "\\" in value:
        return ""
    try:
        url = urlsplit(value)
    except ValueError:
        return ""
    if url.scheme == "https" and url.netloc.lower() in {"www.goofish.com", "goofish.com"}:
        return value
    return ""


class ShoppingPanel(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        self.results = queue.Queue()
        self.items = []
        self.page = self.pages = 1
        self.busy = False
        self.poll_id = None
        self.status = tk.StringVar()
        self.filename = tk.StringVar()
        self.filter = tk.StringVar(value="全部商品")
        self.include_hidden = tk.BooleanVar()

        bar = ttk.Frame(self, padding=8)
        bar.pack(fill="x")
        ttk.Label(bar, text="选品任务").pack(side="left")
        self.files = ttk.Combobox(bar, textvariable=self.filename, state="readonly")
        self.files.pack(side="left", fill="x", expand=True, padx=8)
        self.files.bind("<<ComboboxSelected>>", lambda _event: self.load_page(1))
        self.refresh = ttk.Button(bar, text="刷新", command=self.load_files)
        self.refresh.pack(side="left")
        filters = ttk.Frame(self, padding=(8, 0, 8, 8))
        filters.pack(fill="x")
        self.recommendation = ttk.Combobox(filters, textvariable=self.filter, state="readonly",
                                          values=("全部商品", "AI 推荐", "关键词推荐"), width=18)
        self.recommendation.pack(side="left", padx=(0, 10))
        self.recommendation.bind("<<ComboboxSelected>>", lambda _e: self.load_page(1))
        self.hidden = ttk.Checkbutton(filters, text="包含隐藏和过期商品", variable=self.include_hidden,
                                      command=lambda: self.load_page(1))
        self.hidden.pack(side="left")

        columns = ("title", "price", "published")
        split = ttk.PanedWindow(self, orient="horizontal")
        split.pack(fill="both", expand=True, padx=8, pady=(0, 12))
        table_frame = ttk.Frame(split)
        self.table = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="browse")
        for key, title, width in zip(columns, ("商品", "售价", "发布时间"), (250, 75, 125)):
            self.table.heading(key, text=title)
            self.table.column(key, width=width, stretch=key == "title")
        scrollbar = ttk.Scrollbar(table_frame, command=self.table.yview)
        self.table.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.table.pack(side="left", fill="both", expand=True)
        self.table.bind("<<TreeviewSelect>>", self.show_reason)

        detail = ttk.Frame(split, padding=(18, 10), width=280)
        self.detail_title = tk.StringVar(value="选择一件商品")
        ttk.Label(detail, textvariable=self.detail_title, style="Section.TLabel", wraplength=240).pack(anchor="w", pady=(0, 12))
        ttk.Label(detail, text="推荐与筛选依据", style="Muted.TLabel").pack(anchor="w", pady=(0, 8))
        self.reason = tk.Text(detail, width=28, height=8, wrap="word", state="disabled")
        self.reason.pack(fill="both", expand=True)
        self.open = ttk.Button(detail, text="打开商品原页", style="Primary.TButton", command=self.open_product)
        self.open.pack(fill="x", pady=(14, 0))
        split.add(table_frame, weight=3)
        split.add(detail, weight=2)
        footer = ttk.Frame(self, padding=(8, 0, 8, 8))
        footer.pack(fill="x")
        self.previous = ttk.Button(footer, text="上一页", command=lambda: self.load_page(self.page - 1))
        self.next = ttk.Button(footer, text="下一页", command=lambda: self.load_page(self.page + 1))
        for button in (self.previous, self.next):
            button.pack(side="left", padx=(0, 5))
        ttk.Label(footer, textvariable=self.status, wraplength=420).pack(side="left", fill="x")
        actions = ttk.Frame(self, padding=(8, 0, 8, 8))
        actions.pack(fill="x")
        self.item_actions = []
        for title, state in (("隐藏商品", "hidden"), ("恢复商品", "active"), ("标记过期", "expired")):
            button = ttk.Button(actions, text=title, command=lambda state=state: self.change_status(state))
            button.pack(side="left", padx=(0, 6))
            self.item_actions.append(button)
        self.export = ttk.Button(actions, text="导出本页 CSV", command=self.export_page)
        self.export.pack(side="left")
        self.blacklist = ttk.Button(actions, text="商品屏蔽词", command=self.edit_blacklist)
        self.blacklist.pack(side="left", padx=6)
        self.load_files()

    def destroy(self):
        if self.poll_id is not None:
            self.after_cancel(self.poll_id)
        super().destroy()

    def _start(self, fetch, display):
        if self.busy:
            return
        self.busy = True
        self.status.set("正在读取本机监控服务…")
        self._update_buttons()

        def worker():
            try:
                self.results.put((display, fetch(), None))
            except (OSError, ValueError, http.client.HTTPException) as exc:
                self.results.put((display, None, str(exc)))

        threading.Thread(target=worker, daemon=True).start()
        self.poll_id = self.after(50, self._poll)

    def _poll(self):
        self.poll_id = None
        try:
            display, value, error = self.results.get_nowait()
        except queue.Empty:
            self.poll_id = self.after(50, self._poll)
            return
        self.busy = False
        if error is None:
            display(value)
        else:
            self.status.set("尚未连接监控服务。请在上方启动服务或检查连接，然后刷新。")
        self._update_buttons()

    def _update_buttons(self):
        self.files.configure(state="disabled" if self.busy else "readonly")
        self.refresh.configure(state="disabled" if self.busy else "normal")
        self.previous.configure(state="normal" if not self.busy and self.page > 1 else "disabled")
        self.next.configure(state="normal" if not self.busy and self.page < self.pages else "disabled")
        self.open.configure(state="normal" if not self.busy and self.selected_link() else "disabled")
        self.recommendation.configure(state="disabled" if self.busy else "readonly")
        self.hidden.configure(state="disabled" if self.busy else "normal")
        self.export.configure(state="normal" if not self.busy and self.items else "disabled")
        self.blacklist.configure(state="normal" if not self.busy and self.filename.get() else "disabled")
        item = self._selected().get("商品信息")
        selected = isinstance(item, dict) and bool(item.get("商品ID"))
        for button in self.item_actions:
            button.configure(state="normal" if not self.busy and selected else "disabled")

    def load_files(self):
        def display(files):
            self.files.configure(values=files)
            if files:
                current = self.filename.get()
                self.filename.set(current if current in files else EXAMPLE if EXAMPLE in files else files[0])
                self.load_page(1)
            else:
                self.filename.set("")
                self._show_page(1, [], 1)
                self.status.set("还没有商品结果。先到「监控任务」新建并运行选品任务。")

        self._start(result_files, display)

    def load_page(self, page):
        if self.busy or not self.filename.get():
            return
        filename = self.filename.get()
        filters = {"include_hidden": str(self.include_hidden.get()).lower()}
        if self.filter.get() != "全部商品":
            filters["ai_recommended_only" if self.filter.get() == "AI 推荐" else "keyword_recommended_only"] = "true"
        self._show_page(1, [], 1)
        self._start(lambda: result_page(filename, page, **filters), lambda result: self._show_page(page, *result))

    def _show_page(self, page, records, pages):
        self.table.delete(*self.table.get_children())
        self.items = records
        self.page, self.pages = page, pages
        for index, record in enumerate(records):
            item = record.get("商品信息")
            item = item if isinstance(item, dict) else {}
            self.table.insert("", "end", iid=str(index), values=(
                item.get("商品标题") or "（无标题）", item.get("当前售价", ""), item.get("发布时间", ""),
            ))
        self.show_reason()
        self.status.set(f"第 {page} / {pages} 页" if records else "没有符合当前条件的商品，可切换「全部商品」或刷新。")

    def _selected(self):
        selection = self.table.selection()
        return self.items[int(selection[0])] if selection else {}

    def selected_link(self):
        item = self._selected().get("商品信息")
        return product_link(item.get("商品链接")) if isinstance(item, dict) else ""

    def show_reason(self, _event=None):
        analysis = self._selected().get("ai_analysis")
        reason = analysis.get("reason") if isinstance(analysis, dict) else None
        item = self._selected().get("商品信息")
        title = item.get("商品标题", "商品详情") if isinstance(item, dict) else "选择一件商品"
        self.detail_title.set(title)
        text = str(reason or "暂无分析理由。") if self.table.selection() else "在左侧选择商品，查看描述筛选依据与价格参考。\n\n首次使用时，先连接本机服务、导入账号，再创建选品任务。"
        insight = self._selected().get("price_insight")
        if isinstance(insight, dict):
            text += f"\n价格参考 · 最低 {insight.get('min_price', '未知')} / 最高 {insight.get('max_price', '未知')} · 观察 {insight.get('observation_count', 0)} 次"
        self.reason.configure(state="normal")
        self.reason.delete("1.0", "end")
        self.reason.insert("1.0", text)
        self.reason.configure(state="disabled")
        self._update_buttons()

    def open_product(self):
        link = self.selected_link()
        if link and not webbrowser.open(link):
            self.status.set("无法打开默认浏览器。")

    def change_status(self, state):
        item = self._selected().get("商品信息", {})
        item_id = item.get("商品ID")
        if not item_id or self.busy:
            return
        filename = self.filename.get()
        if messagebox.askyesno("更新商品状态", "确认更新选中商品的状态？", parent=self):
            path = f"/api/results/{quote(filename, safe='')}/items/{quote(str(item_id), safe='')}/status"
            page = self.page
            self._start(lambda: request(path, "PATCH", {"status": state}), lambda _r: self.load_page(page))

    def export_page(self):
        filename = filedialog.asksaveasfilename(parent=self, title="导出当前页商品", defaultextension=".csv",
                                              filetypes=[("CSV 文件", "*.csv")])
        if not filename:
            return
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8-sig", newline="",
                                             dir=Path(filename).parent, delete=False) as stream:
                temporary = stream.name
                writer = csv.writer(stream)
                writer.writerow(("商品标题", "当前售价", "推荐理由", "商品链接"))
                for record in self.items:
                    item = record.get("商品信息")
                    item = item if isinstance(item, dict) else {}
                    analysis = record.get("ai_analysis")
                    analysis = analysis if isinstance(analysis, dict) else {}
                    cells = (item.get("商品标题", ""), item.get("当前售价", ""),
                             analysis.get("reason", ""), product_link(item.get("商品链接")))
                    writer.writerow([safe_csv_cell(value) for value in cells])
            os.replace(temporary, filename)
            self.status.set("当前页已导出")
        except OSError:
            self.status.set("导出失败，请检查保存位置和文件是否被占用。")
        finally:
            if temporary is not None and os.path.exists(temporary):
                os.unlink(temporary)

    def edit_blacklist(self):
        filename = self.filename.get()
        if not filename or self.busy:
            return
        path = f"/api/results/{quote(filename, safe='')}/blacklist-rules"
        def edit(data):
            value = simpledialog.askstring("商品屏蔽词", "命中这些词的商品将被过滤，用逗号分隔。",
                                           initialvalue=",".join(data["keywords"]), parent=self)
            if value is not None:
                keywords = [word.strip() for word in value.replace("，", ",").split(",") if word.strip()]
                self._start(lambda: request(path, "PUT", {"keywords": keywords}), lambda _r: self.load_page(1))
        self._start(lambda: request(path), edit)


def safe_csv_cell(value):
    text = str(value)
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text


class ShoppingWindow(tk.Toplevel):
    def __init__(self, parent):
        super().__init__(parent)
        self.title("二手选品")
        self.geometry("900x580")
        self.minsize(700, 450)
        self.panel = ShoppingPanel(self)
        self.panel.pack(fill="both", expand=True)
