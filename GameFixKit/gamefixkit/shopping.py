"""本机监控 API 与选品结果浏览。"""

import http.client
import csv
import json
import io
import math
import os
import queue
import re
import sqlite3
import threading
import tempfile
import tkinter as tk
import webbrowser
from datetime import date
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from urllib.parse import quote, urlencode, urlsplit

from .theme import COLORS, FONT
from . import details, media, preferences
from .local_analysis import LocalAnalysis
from .preferences import valid_result_filename


EXAMPLE = "RTX_4070_SUPER_full_data.jsonl"
PAGE_SIZE = 20


def price_value(value):
    if value is None:
        return None
    if type(value) not in (int, float):
        raise ValueError("价格必须为数字或空值")
    try:
        result = float(value)
    except OverflowError:
        raise ValueError("价格超出支持范围") from None
    if not math.isfinite(result) or result < 0:
        raise ValueError("价格必须为有限的非负数")
    return result


def price_label(value):
    value = price_value(value)
    if value is None:
        return "暂无"
    text = f"{value:,.2f}".rstrip("0").rstrip(".") if value < 1e9 else f"{value:.3g}"
    return "¥" + text


def parse_price_trend(points):
    # Bound drawing work; the upstream endpoint currently returns a 30-day window.
    if not isinstance(points, list) or len(points) > 366:
        raise ValueError("每日价格趋势必须为不超过 366 天的列表")
    result = []
    seen = set()
    for point in points:
        if not isinstance(point, dict) or not isinstance(point.get("day"), str):
            raise ValueError("价格趋势日期无效")
        day = point["day"]
        if date.fromisoformat(day).isoformat() != day or day in seen:
            raise ValueError("价格趋势日期格式无效或重复")
        seen.add(day)
        result.append((day, price_value(point.get("avg_price")), price_value(point.get("median_price"))))
    return sorted(result)


def price_summary_text(summary):
    if not isinstance(summary, dict):
        raise ValueError("价格统计格式无效")
    lines = []
    for key, label in (("sample_count", "样本数"), ("unique_items", "不同商品数")):
        value = summary.get(key)
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError("价格统计数量无效")
        if key in summary:
            lines.append(f"{label}：{value if value is not None else '暂无'}")
    for key, label in (("avg_price", "均价"), ("median_price", "中位价"), ("min_price", "最低价"), ("max_price", "最高价")):
        lines.append(f"{label}：{price_label(summary.get(key))}")
    return "\n".join(lines)


def parse_price_insights(data):
    if not isinstance(data, dict):
        raise ValueError("价格趋势格式无效")
    points = parse_price_trend(data.get("daily_trend"))
    snapshot = data.get("latest_snapshot_at")
    if snapshot is not None and not isinstance(snapshot, str):
        raise ValueError("价格快照时间无效")
    text = "当前市场\n" + price_summary_text(data.get("market_summary", {}))
    text += "\n\n历史统计\n" + price_summary_text(data.get("history_summary", {}))
    daily = sorted(data["daily_trend"], key=lambda point: point["day"])
    text += "\n\n每日统计\n" + ("\n\n".join(point["day"] + "\n" + price_summary_text(point) for point in daily) or "暂无每日数据")
    return points, text + f"\n\n最近快照：{snapshot or '暂无'}"


class PriceTrend(tk.Canvas):
    """均价/中位价曲线；空值断线，点击或键盘选择日期。"""

    def __init__(self, parent):
        super().__init__(parent, width=280, height=230, background=COLORS["surface"],
                         highlightthickness=1, highlightbackground=COLORS["border"],
                         highlightcolor=COLORS["accent"], takefocus=True)
        self.points = []
        self.selected = 0
        self.x_positions = []
        self.bind("<Configure>", lambda _e: self.draw())
        self.bind("<Button-1>", self._click)
        self.bind("<Left>", lambda _e: self.select(self.selected - 1))
        self.bind("<Right>", lambda _e: self.select(self.selected + 1))
        self.bind("<Home>", lambda _e: self.select(0))
        self.bind("<End>", lambda _e: self.select(len(self.points) - 1))

    def set_points(self, points):
        self.points = points
        self.selected = max(0, len(points) - 1)
        self.draw()

    def select(self, index):
        if self.points:
            self.selected = max(0, min(index, len(self.points) - 1))
            self.draw()
        return "break"

    def _click(self, event):
        self.focus_set()
        if self.x_positions:
            self.select(min(range(len(self.x_positions)), key=lambda index: abs(self.x_positions[index] - event.x)))

    def draw(self):
        self.delete("all")
        self.x_positions = []
        width, height = self.winfo_width(), self.winfo_height()
        if width < 220 or height < 190:
            self.create_text(width / 2, height / 2, text="放大窗口查看曲线", font=FONT, fill=COLORS["muted"], tags="empty")
            return
        values = [value for _day, *prices in self.points for value in prices if value is not None]
        if not values:
            self.create_text(width / 2, height / 2, text="暂无每日价格数据", font=FONT, fill=COLORS["muted"], tags="empty")
            return
        left, top, right, bottom = 56, 38, width - 18, height - 78
        low, high = min(values), max(values)
        first = date.fromisoformat(self.points[0][0]).toordinal()
        span = date.fromisoformat(self.points[-1][0]).toordinal() - first
        self.x_positions = [left + (date.fromisoformat(day).toordinal() - first) / span * (right - left)
                            if span else (left + right) / 2 for day, _avg, _median in self.points]
        def y(value):
            return bottom - (value - low) / (high - low) * (bottom - top) if high != low else (top + bottom) / 2
        for value in (low, low + (high - low) / 2, high) if high != low else (low,):
            position = y(value)
            self.create_line(left, position, right, position, fill=COLORS["border"])
            self.create_text(left - 5, position, text=f"{value:.3g}", anchor="e", font=FONT, fill=COLORS["muted"])
        for column, label, color in ((1, "均价", COLORS["accent"]), (2, "中位价", COLORS["warning"])):
            legend_x = 18 + (column - 1) * (width - 36) / 2
            self.create_line(legend_x, 16, legend_x + 16, 16, fill=color, width=2)
            self.create_text(legend_x + 20, 16, text=label, anchor="w", font=FONT, fill=COLORS["ink"])
            segment = []
            for index, point in enumerate(self.points):
                if point[column] is None:
                    if len(segment) >= 4:
                        self.create_line(*segment, fill=color, width=2, tags=label)
                    segment = []
                    continue
                x, position = self.x_positions[index], y(point[column])
                segment.extend((x, position))
                self.create_oval(x - 3, position - 3, x + 3, position + 3, fill=color, outline=color, tags=label)
            if len(segment) >= 4:
                self.create_line(*segment, fill=color, width=2, tags=label)
        for x, day, anchor in ((left, self.points[0][0], "w"), (right, self.points[-1][0], "e")):
            self.create_text(x, bottom + 16, text=day[5:], anchor=anchor, font=FONT, fill=COLORS["muted"])
        x = self.x_positions[self.selected]
        self.create_line(x, top, x, bottom, fill=COLORS["muted"], dash=(3, 3), tags="selection")
        day, average, median = self.points[self.selected]
        self.create_text(width / 2, height - 35, text=f"{day}\n均价 {price_label(average)}  中位价 {price_label(median)}",
                         width=width - 12, font=FONT, fill=COLORS["ink"], tags="readout")
        self.create_text(width / 2, height - 9, text="点选日期 / 方向键", font=FONT, fill=COLORS["muted"])


def request(path, method="GET", payload=None, timeout=5, *, raw=False):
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
        limit = (64 if raw else 4) * 1024 * 1024
        body = response.read(limit + 1)
        if len(body) > limit:
            raise ValueError("监控服务响应过大")
        if raw:
            if response.getheader("Content-Type", "").split(";", 1)[0] not in {"text/csv", "application/x-ndjson"}:
                raise ValueError("监控服务未返回有效的导出文件")
            return body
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
    if not isinstance(files, list) or any(not valid_result_filename(name) for name in files):
        raise ValueError("结果集列表格式无效")
    return files


def result_file_labels(files, tasks):
    names = {}
    for task in tasks if isinstance(tasks, list) else []:
        if isinstance(task, dict) and isinstance(task.get("keyword"), str) and isinstance(task.get("task_name"), str):
            names["_".join(task["keyword"].lower().split())] = " ".join(task["task_name"].split())
    labels = [names.get(filename.lower().removesuffix("_full_data.jsonl")) or filename for filename in files]
    return {f"{index + 1}. {label}": filename for index, (label, filename) in enumerate(zip(labels, files))}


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


def product_images(record):
    item = record.get("商品信息", {})
    if not isinstance(item, dict):
        return []
    values = item.get("商品图片列表", [])
    values = list(values[:32]) if isinstance(values, list) else []
    if isinstance(item.get("商品主图链接"), str):
        values.append(item["商品主图链接"])
    urls = []
    for url in values:
        try:
            media.image_source(url)
        except ValueError:
            continue
        if url not in urls:
            urls.append(url)
    return urls[:32]


class BlacklistEditor(simpledialog.Dialog):
    def __init__(self, parent, keywords):
        self.keywords = keywords
        super().__init__(parent, title="商品屏蔽词")

    def body(self, parent):
        ttk.Label(parent, text="每行一个词，也支持逗号分隔；清空后确认可移除所有屏蔽词。", wraplength=400).pack(anchor="w", pady=(0, 8))
        self.editor = tk.Text(parent, width=48, height=10, wrap="word")
        self.editor.insert("1.0", "\n".join(self.keywords))
        self.editor.pack(fill="both", expand=True)
        return self.editor

    def apply(self):
        self.result = list(dict.fromkeys(word.strip() for word in re.split(r"[\n,，]+", self.editor.get("1.0", "end-1c")) if word.strip()))


class ProductImages(tk.Toplevel):
    def __init__(self, owner, record, urls):
        super().__init__(owner)
        self.owner, self.urls = owner, urls
        self.photo = None
        self.display_photo = None
        self.title("商品图片 · " + str(record.get("商品信息", {}).get("商品标题") or "未命名商品"))
        self.geometry("640x720")
        self.minsize(360, 360)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        bar = ttk.Frame(self, padding=12)
        bar.grid(row=0, column=0, sticky="ew")
        self.selector = ttk.Combobox(bar, state="readonly", width=12,
                                     values=tuple(f"图片 {index + 1}" for index in range(len(urls))))
        self.selector.current(0)
        self.selector.bind("<<ComboboxSelected>>", lambda _e: self.clear_image())
        self.selector.pack(side="left", padx=(0, 8))
        self.load_button = ttk.Button(bar, text="加载所选图片", command=self.load_image)
        self.load_button.pack(side="left")
        self.image = ttk.Label(self, text="点击加载后将请求指定图片源；不自动读取图片。", anchor="center", wraplength=330)
        self.image.grid(row=1, column=0, sticky="nsew", padx=12)
        self.image.bind("<Configure>", lambda _e: self.resize_image())
        self.status = tk.StringVar(value="只读内存预览；不会发送闲鱼登录态或密钥。")
        ttk.Label(self, textvariable=self.status, wraplength=330, padding=12).grid(row=2, column=0, sticky="ew")

    def clear_image(self):
        self.photo = self.display_photo = None
        self.image.configure(image="", text="点击加载所选图片。")
        self.status.set("尚未加载所选图片；读取前会再次确认来源。")

    def resize_image(self):
        if self.photo is None:
            return
        factor = max(1, math.ceil(self.photo.width() / max(1, self.image.winfo_width())),
                     math.ceil(self.photo.height() / max(1, self.image.winfo_height())))
        self.display_photo = self.photo.subsample(factor)
        self.image.configure(image=self.display_photo, text="")

    def failed(self):
        if self.winfo_exists():
            self.load_button.configure(state="normal")
            self.selector.configure(state="readonly")
            self.status.set("图片读取或解码失败，请重试或打开商品原页查看。")

    def load_image(self):
        if self.owner.busy:
            self.status.set("正在处理其他请求，请稍后再加载。")
            return
        index = self.selector.current()
        if index < 0:
            return
        url = self.urls[index]
        host = media.image_source(url).hostname
        if not messagebox.askyesno("加载商品图片", f"从 {host} 读取第 {index + 1} 张图片？不发送登录态或密钥，不保存图片文件。", parent=self):
            return
        self.load_button.configure(state="disabled")
        self.selector.configure(state="disabled")
        self.status.set("正在读取已确认的图片…")
        def show(ppm):
            if not self.winfo_exists():
                return
            try:
                photo = tk.PhotoImage(master=self, data=ppm, format="PPM")
            except tk.TclError:
                self.failed()
                self.owner.status.set("图片无法显示，请查看图片窗口提示。")
                return
            self.photo = photo
            self.resize_image()
            self.load_button.configure(state="normal")
            self.selector.configure(state="readonly")
            self.status.set(f"第 {index + 1} 张图片已载入（仅内存缩略图）。")
            self.owner.status.set("商品图片已载入。")
        self.owner._start(lambda: media.thumbnail_ppm(media.fetch_image(url)), show, failed=self.failed)
        self.owner.status.set("正在读取已确认的商品图片…")


class RecordDetails(ttk.Notebook):
    def __init__(self, parent):
        super().__init__(parent)
        self.record = None
        self.item_id = self.raw_record_id = None
        for name, title in (("reason", "商品"), ("seller_details", "卖家"), ("analysis_details", "分析"), ("raw_details", "原始")):
            body = ttk.Frame(self)
            text = tk.Text(body, width=28, height=8, wrap="word", state="disabled", padx=8, pady=8)
            text.tag_configure("section", font=(*FONT, "bold"), foreground=COLORS["accent"], spacing1=8, spacing3=5)
            scroll = ttk.Scrollbar(body, command=text.yview)
            text.configure(yscrollcommand=scroll.set)
            scroll.pack(side="right", fill="y")
            text.pack(fill="both", expand=True)
            self.add(body, text=title)
            setattr(self, name, text)
        self.bind("<<NotebookTabChanged>>", lambda _e: self.show_raw())
        self.set_record(None)

    def set_record(self, record):
        item = record.get("商品信息") if record is not None else None
        item_id = item.get("商品ID") if isinstance(item, dict) else None
        same_item = item_id is not None and item_id == self.item_id
        self.record = record
        contents = details.record_details(record) if record is not None else {
            name: "在左侧选择商品后查看详细记录。\n\n首次使用时，先连接本机服务、导入账号，再创建选品任务。"
            for name in ("reason", "seller_details", "analysis_details")}
        for name, content in contents.items():
            widget = getattr(self, name)
            if widget.get("1.0", "end-1c") == content:
                continue
            scroll = widget.yview()[0] if same_item else 0
            widget.configure(state="normal")
            widget.delete("1.0", "end")
            widget.insert("1.0", content)
            for heading in details.SECTIONS:
                start = widget.search(f"【{heading}】", "1.0", "end")
                if start:
                    widget.tag_add("section", start, f"{start}+{len(heading) + 2}c")
            widget.configure(state="disabled")
            widget.yview_moveto(scroll)
        if not same_item:
            self.raw_record_id = None
            self.raw_details.configure(state="normal")
            self.raw_details.delete("1.0", "end")
            self.raw_details.insert("1.0", "打开「原始」页查看完整记录。" if record is not None else "请选择商品。")
            self.raw_details.configure(state="disabled")
        self.item_id = item_id
        self.show_raw()

    def show_raw(self):
        if self.index(self.select()) != 3 or self.record is None:
            return
        try:
            text = json.dumps(self.record, ensure_ascii=False)
        except (ValueError, TypeError, RecursionError):
            text = "记录格式无法在此展示，请下载原始 JSONL 查看。"
        if self.raw_details.get("1.0", "end-1c") == text:
            return
        scroll = self.raw_details.yview()[0] if self.raw_record_id is not None and self.raw_record_id == self.item_id else 0
        self.raw_details.configure(state="normal")
        self.raw_details.delete("1.0", "end")
        self.raw_details.insert("1.0", text)
        self.raw_details.configure(state="disabled")
        self.raw_details.yview_moveto(scroll)
        self.raw_record_id = self.item_id


class ShoppingPanel(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)
        self.results = queue.Queue()
        self.items = []
        self.page = self.pages = 1
        self.busy = False
        self.poll_id = None
        self.status = tk.StringVar()
        self.filename = tk.StringVar()
        self.result_label = tk.StringVar()
        self.file_labels = {}
        self.filter = tk.StringVar(value="全部商品")
        self.include_hidden = tk.BooleanVar()
        self.chart_window = None
        self.gallery = None
        self.local_windows = []
        self.thumbnails = {}
        self.thumbnail_updates = queue.Queue()
        self.thumbnail_cancel = None
        self.sort_by = tk.StringVar(value="采集时间")
        self.sort_order = tk.StringVar(value="降序")
        self.auto_refresh = tk.BooleanVar(value=True)
        self.blacklist_editing = False
        self.record_window = None
        self.memory_timer = None
        self.memory_status = tk.StringVar(value="结果集和筛选会记住，重启后恢复。")
        try:
            remembered = preferences.load()
        except (OSError, sqlite3.Error, ValueError, TypeError):
            remembered = dict(preferences.DEFAULTS)
            self.memory_status.set("浏览记忆读取失败，已使用默认值；可继续浏览，请检查数据目录或备份回滚。")
        self.remembered = remembered
        for key in preferences.DEFAULTS:
            variable = self.filter if key == "filter" else getattr(self, key)
            variable.set(remembered[key])

        bar = ttk.Frame(self, padding=8)
        bar.grid(row=0, column=0, sticky="ew")
        ttk.Label(bar, text="选品任务").pack(side="left")
        self.files = ttk.Combobox(bar, textvariable=self.result_label, state="readonly")
        self.files.pack(side="left", fill="x", expand=True, padx=8)
        self.files.bind("<<ComboboxSelected>>", lambda _event: self.select_result())
        self.refresh = ttk.Button(bar, text="刷新", command=self.load_files)
        self.refresh.pack(side="left")
        filters = ttk.Frame(self, padding=(8, 0, 8, 8))
        filters.grid(row=1, column=0, sticky="ew")
        self.recommendation = ttk.Combobox(filters, textvariable=self.filter, state="readonly",
                                          values=preferences.FILTERS, width=18)
        self.recommendation.pack(side="left", padx=(0, 10))
        self.recommendation.bind("<<ComboboxSelected>>", lambda _e: self.load_page(1))
        self.hidden = ttk.Checkbutton(filters, text="包含隐藏和过期商品", variable=self.include_hidden,
                                      command=lambda: self.load_page(1))
        self.hidden.pack(side="left")
        self.thumbnail_load = ttk.Button(filters, text="加载本页缩略图", command=self.load_thumbnails)
        self.thumbnail_load.pack(side="right")
        sorting = ttk.Frame(self, padding=(8, 0, 8, 8))
        sorting.grid(row=2, column=0, sticky="ew")
        ttk.Label(sorting, text="排序").pack(side="left", padx=(0, 8))
        self.sort_selectors = []
        for variable, values in ((self.sort_by, preferences.SORTS), (self.sort_order, preferences.ORDERS)):
            selector = ttk.Combobox(sorting, textvariable=variable, state="readonly", values=values, width=14)
            selector.pack(side="left", padx=(0, 8))
            selector.bind("<<ComboboxSelected>>", lambda _e: self.load_page(1))
            self.sort_selectors.append(selector)
        self.image_preview = ttk.Button(sorting, text="查看商品图片", command=self.open_images)
        self.image_preview.pack(side="right")
        self.local_analyze = ttk.Button(sorting, text="本地文字分析", command=self.open_local_analysis)
        self.local_analyze.pack(side="right", padx=(0, 6))
        ttk.Checkbutton(sorting, text="自动刷新", variable=self.auto_refresh).pack(side="right", padx=8)

        columns = ("title", "price", "published")
        split = ttk.PanedWindow(self, orient="horizontal")
        split.grid(row=3, column=0, sticky="nsew", padx=8, pady=(0, 8))
        table_frame = ttk.Frame(split)
        ttk.Style(self).configure("Product.Treeview", rowheight=60)
        self.table = ttk.Treeview(table_frame, columns=columns, height=5, show="tree headings",
                                  selectmode="browse", style="Product.Treeview")
        self.table.heading("#0", text="图片")
        self.table.column("#0", width=76, minwidth=76, stretch=False)
        for key, title, width in zip(columns, ("商品", "售价", "发布时间"), (250, 75, 125)):
            self.table.heading(key, text=title)
            self.table.column(key, width=width, stretch=key == "title")
        scrollbar = ttk.Scrollbar(table_frame, command=self.table.yview)
        horizontal = ttk.Scrollbar(table_frame, orient="horizontal", command=self.table.xview)
        self.table.configure(xscrollcommand=horizontal.set)
        horizontal.pack(side="bottom", fill="x")
        self.table.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.table.pack(side="left", fill="both", expand=True)
        self.table.bind("<<TreeviewSelect>>", self.show_reason)

        detail = ttk.Frame(split, padding=(18, 10), width=280)
        detail.columnconfigure(0, weight=1)
        detail.rowconfigure(2, weight=1)
        self.detail_title = tk.StringVar(value="选择一件商品")
        ttk.Label(detail, textvariable=self.detail_title, style="Section.TLabel", wraplength=240).grid(row=0, column=0, sticky="w", pady=(0, 8))
        record_actions = ttk.Frame(detail)
        record_actions.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(record_actions, text="推荐与筛选依据", style="Muted.TLabel").pack(side="left")
        self.expand_record = ttk.Button(record_actions, text="展开详情", command=self.expand_record_details)
        self.expand_record.pack(side="right", padx=(6, 0))
        self.details = ttk.Notebook(detail)
        self.details.grid(row=2, column=0, sticky="nsew")
        record_tab = ttk.Frame(self.details)
        self.details.add(record_tab, text="商品详情")
        self.record_tabs = RecordDetails(record_tab)
        self.record_tabs.pack(fill="both", expand=True)
        for name in ("reason", "seller_details", "analysis_details", "raw_details"):
            setattr(self, name, getattr(self.record_tabs, name))
        body = ttk.Frame(self.details)
        self.insights = tk.Text(body, width=28, height=8, wrap="word", state="disabled", padx=8, pady=8)
        scroll = ttk.Scrollbar(body, command=self.insights.yview)
        self.insights.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.insights.pack(fill="both", expand=True)
        self.details.add(body, text="价格统计")
        chart = ttk.Frame(self.details)
        ttk.Button(chart, text="展开价格曲线", command=self.expand_trend).pack(anchor="e", pady=(0, 4))
        self.trend = PriceTrend(chart)
        self.trend.pack(fill="both", expand=True)
        self.details.add(chart, text="价格曲线")
        self.open = ttk.Button(detail, text="打开商品原页", style="Primary.TButton", command=self.open_product)
        self.open.grid(row=3, column=0, sticky="ew", pady=(8, 0))
        split.add(table_frame, weight=3)
        split.add(detail, weight=2)
        footer = ttk.Frame(self, padding=(8, 0, 8, 8))
        footer.grid(row=4, column=0, sticky="ew")
        self.previous = ttk.Button(footer, text="上一页", command=lambda: self.load_page(self.page - 1))
        self.next = ttk.Button(footer, text="下一页", command=lambda: self.load_page(self.page + 1))
        for button in (self.previous, self.next):
            button.pack(side="left", padx=(0, 5))
        ttk.Label(footer, textvariable=self.status, wraplength=420).pack(side="left", fill="x")
        actions = ttk.Frame(self, padding=(8, 0, 8, 8))
        actions.grid(row=5, column=0, sticky="ew")
        self.item_actions = []
        for title, state in (("隐藏商品", "hidden"), ("恢复商品", "active"), ("标记过期", "expired")):
            button = ttk.Button(actions, text=title, command=lambda state=state: self.change_status(state))
            button.pack(side="left", padx=(0, 6))
            self.item_actions.append(button)
        self.export = ttk.Button(actions, text="导出本页 CSV", command=self.export_page)
        self.export.pack(side="left")
        self.blacklist = ttk.Button(actions, text="商品屏蔽词", command=self.edit_blacklist)
        self.blacklist.pack(side="left", padx=6)
        files_bar = ttk.Frame(self, padding=(8, 0, 8, 8))
        files_bar.grid(row=6, column=0, sticky="ew")
        self.file_actions = []
        for title, action in (("导出全部筛选结果", self.export_results), ("下载原始 JSONL", lambda: self.export_results(raw_jsonl=True)),
                              ("删除结果集", self.delete_results), ("读取价格趋势", self.load_insights)):
            button = ttk.Button(files_bar, text=title, command=action, style="Danger.TButton" if title.startswith("删除") else "TButton")
            button.pack(side="left", padx=(0, 6))
            self.file_actions.append(button)
        ttk.Label(self, textvariable=self.memory_status, style="Muted.TLabel", wraplength=680,
                  padding=(8, 0, 8, 6)).grid(row=7, column=0, sticky="ew")
        for key in preferences.DEFAULTS:
            variable = self.filter if key == "filter" else getattr(self, key)
            variable.trace_add("write", lambda *_args: self._schedule_memory())
        self.load_files()

    def destroy(self):
        if self.thumbnail_cancel is not None:
            self.thumbnail_cancel.set()
        if self.memory_timer is not None:
            self.after_cancel(self.memory_timer)
            self.memory_timer = None
        self._save_memory()
        if self.poll_id is not None:
            self.after_cancel(self.poll_id)
        super().destroy()

    def _schedule_memory(self):
        if self.memory_timer is not None:
            self.after_cancel(self.memory_timer)
        self.memory_timer = self.after(350, self._save_memory)

    def _save_memory(self):
        if self.memory_timer is not None:
            self.after_cancel(self.memory_timer)
        self.memory_timer = None
        values = {key: (self.filter if key == "filter" else getattr(self, key)).get() for key in preferences.DEFAULTS}
        if values == self.remembered:
            return
        try:
            preferences.save(values)
        except (OSError, sqlite3.Error, ValueError, TypeError):
            self.memory_status.set("浏览记忆未保存；可继续浏览，请检查数据目录或备份回滚。")
            return
        self.remembered = values
        self.memory_status.set("已记住结果集和筛选，重启后恢复。")

    def _start(self, fetch, display, *, failed=None):
        if self.busy:
            return
        self.busy = True
        self.status.set("正在读取本机监控服务…")
        self._update_buttons()

        def worker():
            try:
                self.results.put((display, fetch(), None, failed))
            except (OSError, ValueError, http.client.HTTPException) as exc:
                self.results.put((display, None, str(exc), failed))

        threading.Thread(target=worker, daemon=True).start()
        self.poll_id = self.after(50, self._poll)

    def _poll(self):
        self.poll_id = None
        self._show_thumbnails()
        try:
            display, value, error, failed = self.results.get_nowait()
        except queue.Empty:
            self.poll_id = self.after(50, self._poll)
            return
        self.busy = False
        if error is None:
            try:
                display(value)
            except (ValueError, KeyError, TypeError):
                if failed:
                    failed()
                self.status.set("返回的数据格式不兼容，请刷新或检查监控服务版本。")
        else:
            if failed:
                failed()
                self.status.set("操作未完成，请查看操作窗口提示或重试。")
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
        self.image_preview.configure(state="normal" if not self.busy and self._selected() else "disabled")
        self.local_analyze.configure(state="normal" if not self.busy and self._selected() else "disabled")
        self.thumbnail_load.configure(
            text="取消图片加载" if self.thumbnail_cancel is not None else "加载本页缩略图",
            state="normal" if self.thumbnail_cancel is not None or (not self.busy and self.items) else "disabled")
        for selector in self.sort_selectors:
            selector.configure(state="disabled" if self.busy else "readonly")
        for button in self.file_actions:
            button.configure(state="normal" if not self.busy and self.filename.get() else "disabled")
        self.export.configure(state="normal" if not self.busy and self.items else "disabled")
        self.blacklist.configure(state="normal" if not self.busy and self.filename.get() else "disabled")
        item = self._selected().get("商品信息")
        selected = isinstance(item, dict) and bool(item.get("商品ID"))
        for button in self.item_actions:
            button.configure(state="normal" if not self.busy and selected else "disabled")
        if self._selected().get("_hidden_reason") in {"rule", "expired"}:
            self.item_actions[1].configure(state="disabled")

    def load_files(self, live=False):
        if self.busy or self.blacklist_editing:
            return
        current = self.filename.get()
        page = self.page
        filters = self._filters()
        item = self._selected().get("商品信息")
        selected_id = item.get("商品ID") if isinstance(item, dict) else None
        scroll_position = self.table.yview()[0]
        def fetch():
            files = result_files()
            try:
                tasks = request("/api/tasks")
            except (OSError, ValueError, http.client.HTTPException):
                tasks = []
            labels = result_file_labels(files, tasks)
            filename = current if current in files else EXAMPLE if EXAMPLE in files else files[0] if files else ""
            if live and filename:
                target_page = page if filename == current else 1
                records, pages = result_page(filename, target_page, **filters)
                if target_page > pages:
                    target_page = pages
                    records, pages = result_page(filename, target_page, **filters)
                insights = request(f"/api/results/{quote(filename, safe='')}/insights")
                return files, labels, filename, (target_page, records, pages), insights
            return files, labels, filename, None, None
        def display(data):
            files, labels, filename, result, insights = data
            if live and result is not None:
                self._show_insights(insights, select_chart=False)
            self.file_labels = labels
            self.files.configure(values=tuple(labels))
            self.filename.set(filename)
            if self.chart_window is not None and self.chart_window.winfo_exists():
                self.chart_window.title(f"价格曲线 · {filename}")
            if files:
                if live:
                    self.result_label.set(next(label for label, value in labels.items() if value == filename))
                    self._show_page(*result, selected_id=selected_id if filename == current else None)
                    if filename == current:
                        self.table.yview_moveto(scroll_position)
                    self.show_reason()
                    self.status.set(f"已自动刷新 · 第 {self.page} / {self.pages} 页")
                else:
                    self.load_page(1)
            else:
                self.result_label.set("")
                self._clear_insights()
                self._show_page(1, [], 1)
                self.status.set("还没有商品结果。先到「监控任务」新建并运行选品任务。")

        self._start(fetch, display)

    def select_result(self):
        if self.busy:
            return
        filename = self.file_labels.get(self.result_label.get())
        if filename:
            self.filename.set(filename)
            self.load_page(1)

    def _filters(self):
        filters = {"include_hidden": str(self.include_hidden.get()).lower()}
        if self.filter.get() != "全部商品":
            filters["ai_recommended_only" if self.filter.get() == "AI 推荐" else "keyword_recommended_only"] = "true"
        filters["sort_by"] = {"采集时间": "crawl_time", "发布时间": "publish_time", "价格": "price", "关键词命中数": "keyword_hit_count"}[self.sort_by.get()]
        filters["sort_order"] = "asc" if self.sort_order.get() == "升序" else "desc"
        return filters

    def load_page(self, page):
        if self.busy or not self.filename.get():
            return
        filename = self.filename.get()
        self.result_label.set(next((label for label, value in self.file_labels.items() if value == filename), filename))
        filters = self._filters()
        self._show_page(1, [], 1)
        self._clear_insights()
        self._start(lambda: result_page(filename, page, **filters), lambda result: self._show_page(page, *result))

    def _clear_insights(self):
        self.insights.configure(state="normal")
        self.insights.delete("1.0", "end")
        self.insights.insert("1.0", "点击「读取价格趋势」查看当前结果集的市场价格和历史趋势。")
        self.insights.configure(state="disabled")
        self._set_trend([])

    def _show_page(self, page, records, pages, *, selected_id=None):
        self.table.delete(*self.table.get_children())
        urls = {self._thumbnail_url(record) for record in records[:PAGE_SIZE]}
        self.thumbnails = {url: photo for url, photo in self.thumbnails.items() if url in urls}
        self.items = records
        self.page, self.pages = page, pages
        for index, record in enumerate(records):
            item = record.get("商品信息")
            item = item if isinstance(item, dict) else {}
            url = self._thumbnail_url(record)
            self.table.insert("", "end", iid=str(index), image=self.thumbnails.get(url, ""),
                              text="" if url in self.thumbnails else ("待加载" if url else "无图片"), values=(
                item.get("商品标题") or "（无标题）", item.get("当前售价", ""), item.get("发布时间", ""),
            ))
            if selected_id is not None and item.get("商品ID") == selected_id:
                self.table.selection_set(str(index))
        self.show_reason()
        self.status.set(f"第 {page} / {pages} 页" if records else "没有符合当前条件的商品，可切换「全部商品」或刷新。")

    @staticmethod
    def _thumbnail_url(record):
        item = record.get("商品信息")
        if isinstance(item, dict):
            try:
                media.image_source(item.get("商品主图链接"))
                return item["商品主图链接"]
            except ValueError:
                pass
        return next(iter(product_images(record)), "")

    def load_thumbnails(self):
        if self.thumbnail_cancel is not None:
            self.thumbnail_cancel.set()
            self.status.set("正在取消图片加载；当前请求结束后停止。")
            return
        if self.busy:
            return
        urls = list(dict.fromkeys(self._thumbnail_url(record) for record in self.items[:PAGE_SIZE]))
        urls = [url for url in urls if url and url not in self.thumbnails]
        if not urls:
            self.status.set("本页缩略图已加载，或没有允许来源的图片。")
            return
        hosts = "、".join(sorted({media.image_source(url).hostname for url in urls}))
        if not messagebox.askyesno("加载本页缩略图", f"将从 {hosts} 读取本页 {len(urls)} 张图片。\n"
                                  "每张最多 8 MB，仅在内存中生成静态缩略图，不携带登录信息。\n"
                                  "只加载本次确认的地址；可取消后续请求。是否继续？", parent=self):
            return
        cancel = self.thumbnail_cancel = threading.Event()
        def fetch():
            loaded = failed = 0
            for url in urls:
                if cancel.is_set():
                    break
                try:
                    ppm = media.thumbnail_ppm(media.fetch_image(url), max_size=48)
                except (OSError, ValueError, http.client.HTTPException):
                    ppm = None
                    failed += 1
                else:
                    loaded += 1
                self.thumbnail_updates.put((url, ppm))
            return loaded, failed
        def done(counts):
            self._show_thumbnails()
            self.thumbnail_cancel = None
            self.status.set(f"{'已取消；' if cancel.is_set() else ''}缩略图加载 {counts[0]} 张，失败 {counts[1]} 张。"
                            "失败可重试或查看商品原页。")
        self._start(fetch, done)
        self.status.set(f"正在加载本页 {len(urls)} 张缩略图，可取消后续请求…")

    def _show_thumbnails(self):
        while True:
            try:
                url, ppm = self.thumbnail_updates.get_nowait()
            except queue.Empty:
                return
            rows = [str(index) for index, record in enumerate(self.items[:PAGE_SIZE]) if self._thumbnail_url(record) == url]
            if not rows:
                continue
            photo = tk.PhotoImage(master=self, data=ppm, format="PPM") if ppm else None
            if photo is not None:
                self.thumbnails[url] = photo
            for row in rows:
                self.table.item(row, image=photo or "", text="" if photo else "加载失败")

    def _selected(self):
        selection = self.table.selection()
        return self.items[int(selection[0])] if selection else {}

    def open_local_analysis(self):
        if self.busy or not self._selected():
            return
        try:
            window = LocalAnalysis(self, self._selected())
        except ValueError as exc:
            self.status.set(str(exc))
            return
        self.local_windows = [w for w in self.local_windows if w.winfo_exists()]
        self.local_windows.append(window)

    def selected_link(self):
        item = self._selected().get("商品信息")
        return product_link(item.get("商品链接")) if isinstance(item, dict) else ""

    def show_reason(self, _event=None):
        record = self._selected()
        item = record.get("商品信息")
        title = str(item.get("商品标题") or "未提供商品标题") if isinstance(item, dict) else "选择一件商品"
        self.detail_title.set(title[:60] + ("…" if len(title) > 60 else ""))
        selected = record if self.table.selection() else None
        self.record_tabs.set_record(selected)
        if self.record_window is not None and self.record_window.winfo_exists():
            self.record_window.title("商品详情 · " + self.detail_title.get())
            self.expanded_record.set_record(selected)
        self._update_buttons()

    def expand_record_details(self):
        if self.record_window is not None and self.record_window.winfo_exists():
            self.record_window.deiconify()
            self.record_window.lift()
            return
        self.record_window = tk.Toplevel(self)
        self.record_window.title("商品详情 · " + self.detail_title.get())
        self.record_window.geometry("720x600")
        self.record_window.minsize(480, 360)
        self.expanded_record = RecordDetails(self.record_window)
        self.expanded_record.pack(fill="both", expand=True, padx=12, pady=12)
        self.expanded_record.select(self.record_tabs.index(self.record_tabs.select()))
        self.expanded_record.set_record(self._selected() if self.table.selection() else None)

    def open_product(self):
        link = self.selected_link()
        if link and not webbrowser.open(link):
            self.status.set("无法打开默认浏览器。")

    def open_images(self):
        if self.busy:
            return
        record = self._selected()
        urls = product_images(record)
        if not urls:
            self.status.set("该商品暂无允许来源的图片，请打开商品原页查看。")
            return
        if self.gallery is not None and self.gallery.winfo_exists():
            self.gallery.destroy()
        self.gallery = ProductImages(self, record, urls)

    def change_status(self, state):
        item = self._selected().get("商品信息", {})
        item_id = item.get("商品ID")
        if not item_id or self.busy:
            return
        if state == "active" and self._selected().get("_hidden_reason") in {"rule", "expired"}:
            self.status.set("该商品因屏蔽词或过期而隐藏，请先调整对应规则或商品状态。")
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
            keywords = data["keywords"]
            if not isinstance(keywords, list) or any(not isinstance(word, str) for word in keywords):
                raise ValueError("屏蔽词格式无效")
            self.blacklist_editing = True
            try:
                value = BlacklistEditor(self, keywords).result
            finally:
                self.blacklist_editing = False
            if value is not None:
                self._start(lambda: request(path, "PUT", {"keywords": value}), lambda _r: self.load_page(1))
        self._start(lambda: request(path), edit)

    def load_insights(self):
        if self.busy or not self.filename.get():
            return
        path = f"/api/results/{quote(self.filename.get(), safe='')}/insights"
        self._start(lambda: request(path), self._show_insights)

    def _show_insights(self, data, *, select_chart=True):
        points, text = parse_price_insights(data)
        self.insights.configure(state="normal")
        self.insights.delete("1.0", "end")
        self.insights.insert("1.0", text)
        self.insights.configure(state="disabled")
        self._set_trend(points)
        if select_chart:
            self.details.select(2)
            self.status.set("价格曲线已更新。可点击日期或用方向键查看，详情见「价格统计」。")

    def _set_trend(self, points):
        self.trend.set_points(points)
        if self.chart_window is not None and self.chart_window.winfo_exists():
            self.chart_window.title(f"价格曲线 · {self.filename.get()}")
            self.expanded_trend.set_points(points)

    def expand_trend(self):
        if self.chart_window is not None and self.chart_window.winfo_exists():
            self.chart_window.deiconify()
            self.chart_window.lift()
            return
        self.chart_window = tk.Toplevel(self)
        self.chart_window.title(f"价格曲线 · {self.filename.get()}")
        self.chart_window.geometry("680x440")
        self.chart_window.minsize(480, 320)
        self.expanded_trend = PriceTrend(self.chart_window)
        self.expanded_trend.pack(fill="both", expand=True, padx=12, pady=12)
        self.expanded_trend.set_points(self.trend.points)

    def delete_results(self):
        filename = self.filename.get()
        if not filename or self.busy:
            return
        if messagebox.askyesno("删除结果集", f"永久删除「{filename}」的全部商品记录？此操作不能撤销。", parent=self):
            self._start(lambda: request("/api/results/files/" + quote(filename, safe=""), "DELETE"), lambda _r: self.load_files())

    def export_results(self, raw_jsonl=False):
        if self.busy or not self.filename.get():
            return
        source = self.filename.get()
        extension = ".jsonl" if raw_jsonl else ".csv"
        target = filedialog.asksaveasfilename(parent=self, title="保存原始记录" if raw_jsonl else "导出全部筛选结果",
                                            defaultextension=extension, filetypes=[(extension[1:].upper(), "*" + extension)])
        if not target:
            return
        path = "/api/results/files/" + quote(source, safe="") if raw_jsonl else (
            f"/api/results/{quote(source, safe='')}/export?{urlencode(self._filters())}")
        def save(data):
            temporary = None
            try:
                if not raw_jsonl:
                    output = io.StringIO(newline="")
                    writer = csv.writer(output)
                    for row in csv.reader(io.StringIO(data.decode("utf-8-sig"))):
                        writer.writerow([safe_csv_cell(cell) for cell in row])
                    data = output.getvalue().encode("utf-8-sig")
                with tempfile.NamedTemporaryFile(dir=Path(target).parent, delete=False) as stream:
                    temporary = stream.name
                    stream.write(data)
                os.replace(temporary, target)
                self.status.set("原始记录已保存" if raw_jsonl else "全部筛选结果已导出")
            except OSError:
                self.status.set("导出失败，原文件已保留。请检查位置和文件占用后重试。")
            finally:
                if temporary is not None and os.path.exists(temporary):
                    os.unlink(temporary)
        self._start(lambda: request(path, timeout=60, raw=True), save)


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
