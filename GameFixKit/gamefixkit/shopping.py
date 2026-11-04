"""只读浏览本机 ai-goofish-monitor 的选品结果。"""

import http.client
import json
import queue
import threading
import tkinter as tk
import webbrowser
from tkinter import ttk
from urllib.parse import quote, urlsplit


EXAMPLE = "RTX_4070_SUPER_full_data.jsonl"
PAGE_SIZE = 20


def _get(path):
    connection = http.client.HTTPConnection("127.0.0.1", 8000, timeout=5)
    try:
        connection.request("GET", "/api/results/" + path)
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError(f"监控服务返回 HTTP {response.status}")
        limit = 4 * 1024 * 1024
        body = response.read(limit + 1)
        if len(body) > limit:
            raise ValueError("监控服务响应过大")
        data = json.loads(body)
        if not isinstance(data, dict):
            raise ValueError("监控服务返回了无效的数据")
        return data
    finally:
        connection.close()


def result_files():
    files = _get("files").get("files")
    if not isinstance(files, list) or any(
        not isinstance(name, str) or not name.endswith(".jsonl")
        or "/" in name or "\\" in name or ".." in name for name in files
    ):
        raise ValueError("结果集列表格式无效")
    return files


def result_page(filename, page):
    data = _get(f"{quote(filename, safe='')}?page={page}&limit={PAGE_SIZE}")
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


class ShoppingWindow(tk.Toplevel):
    def __init__(self, parent):
        super().__init__(parent)
        self.title("二手选品")
        self.geometry("820x490")
        self.minsize(620, 400)
        self.results = queue.Queue()
        self.items = []
        self.page = self.pages = 1
        self.busy = False
        self.poll_id = None
        self.status = tk.StringVar()
        self.filename = tk.StringVar()

        bar = ttk.Frame(self, padding=8)
        bar.pack(fill="x")
        ttk.Label(bar, text="结果集").pack(side="left")
        self.files = ttk.Combobox(bar, textvariable=self.filename, state="readonly")
        self.files.pack(side="left", fill="x", expand=True, padx=8)
        self.files.bind("<<ComboboxSelected>>", lambda _event: self.load_page(1))
        self.refresh = ttk.Button(bar, text="刷新", command=self.load_files)
        self.refresh.pack(side="left")

        columns = ("title", "price", "published")
        self.table = ttk.Treeview(self, columns=columns, show="headings", selectmode="browse")
        for key, title, width in zip(columns, ("商品", "售价", "发布时间"), (440, 90, 150)):
            self.table.heading(key, text=title)
            self.table.column(key, width=width, stretch=key == "title")
        self.table.pack(fill="both", expand=True, padx=8)
        self.table.bind("<<TreeviewSelect>>", self.show_reason)

        self.reason = tk.Text(self, height=5, wrap="word", state="disabled")
        self.reason.pack(fill="x", padx=8, pady=6)
        footer = ttk.Frame(self, padding=(8, 0, 8, 8))
        footer.pack(fill="x")
        self.previous = ttk.Button(footer, text="上一页", command=lambda: self.load_page(self.page - 1))
        self.next = ttk.Button(footer, text="下一页", command=lambda: self.load_page(self.page + 1))
        self.open = ttk.Button(footer, text="打开商品原页", command=self.open_product)
        for button in (self.previous, self.next, self.open):
            button.pack(side="left", padx=(0, 5))
        ttk.Label(footer, textvariable=self.status, wraplength=420).pack(side="left", fill="x")
        self.load_files()

    def destroy(self):
        if self.poll_id is not None:
            self.after_cancel(self.poll_id)
        super().destroy()

    def _start(self, fetch, display):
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
            self.status.set(f"无法读取本机监控服务（127.0.0.1:8000）。{error}")
        self._update_buttons()

    def _update_buttons(self):
        self.files.configure(state="disabled" if self.busy else "readonly")
        self.refresh.configure(state="disabled" if self.busy else "normal")
        self.previous.configure(state="normal" if not self.busy and self.page > 1 else "disabled")
        self.next.configure(state="normal" if not self.busy and self.page < self.pages else "disabled")
        self.open.configure(state="normal" if not self.busy and self.selected_link() else "disabled")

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
                self.status.set("暂无结果。请在监控后台运行 RTX 4070 SUPER 任务后刷新。")

        self._start(result_files, display)

    def load_page(self, page):
        filename = self.filename.get()
        self._show_page(1, [], 1)
        self._start(lambda: result_page(filename, page), lambda result: self._show_page(page, *result))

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
        self.status.set(f"第 {page} / {pages} 页" if records else "本页暂无商品，可刷新结果。")

    def _selected(self):
        selection = self.table.selection()
        return self.items[int(selection[0])] if selection else {}

    def selected_link(self):
        item = self._selected().get("商品信息")
        return product_link(item.get("商品链接")) if isinstance(item, dict) else ""

    def show_reason(self, _event=None):
        analysis = self._selected().get("ai_analysis")
        reason = analysis.get("reason") if isinstance(analysis, dict) else None
        text = str(reason or "暂无分析理由。") if self.table.selection() else "选择商品查看推荐或筛选理由。"
        self.reason.configure(state="normal")
        self.reason.delete("1.0", "end")
        self.reason.insert("1.0", text)
        self.reason.configure(state="disabled")
        self._update_buttons()

    def open_product(self):
        link = self.selected_link()
        if link and not webbrowser.open(link):
            self.status.set("无法打开默认浏览器。")
