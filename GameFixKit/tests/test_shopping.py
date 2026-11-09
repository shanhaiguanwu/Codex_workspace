import http.client
import json
import unittest
import tkinter as tk
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from gamefixkit import shopping


class ShoppingTests(unittest.TestCase):
    def test_blacklist_editor_parses_multiline_and_commas_without_writing(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.withdraw()
        with patch.object(shopping.BlacklistEditor, "wait_visibility"), \
                patch.object(shopping.BlacklistEditor, "wait_window"), patch.object(shopping.BlacklistEditor, "grab_set"):
            dialog = shopping.BlacklistEditor(root, ["维修", "配件"])
        self.assertEqual(dialog.editor.get("1.0", "end-1c"), "维修\n配件")
        dialog.editor.insert("end", "，维修, 故障\n\n拆机")
        dialog.apply()
        self.assertEqual(dialog.result, ["维修", "配件", "故障", "拆机"])
        dialog.editor.delete("1.0", "end")
        dialog.apply()
        self.assertEqual(dialog.result, [])
        dialog.destroy()

    def test_product_images_keep_only_approved_sources_without_duplicates(self):
        first, second = 'https://img.alicdn.com/1.jpg', 'https://gw.alicdn.com/2.png'
        record = {"商品信息": {"商品图片列表": [first, 'https://evil.test/3.jpg', first, None], "商品主图链接": second}}
        self.assertEqual(shopping.product_images(record), [first, second])
        self.assertEqual(shopping.product_images({"商品信息": None}), [])

    def test_result_labels_show_task_names_without_losing_duplicate_names(self):
        files = ["RTX_4070_SUPER_full_data.jsonl", "other_full_data.jsonl", "orphan.jsonl"]
        tasks = [{"keyword": "RTX 4070 SUPER", "task_name": "显卡候选"},
                 {"keyword": "other", "task_name": "显卡候选"}]
        labels = shopping.result_file_labels(files, tasks)
        self.assertEqual(labels, {"1. 显卡候选": files[0], "2. 显卡候选": files[1], "3. orphan.jsonl": files[2]})
        self.assertEqual(list(shopping.result_file_labels(files, None).values()), files)

    @patch("gamefixkit.shopping.http.client.HTTPConnection")
    def test_raw_exports_validate_content_type_and_keep_loopback(self, connect):
        response = connect.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'fixture export'
        for content_type in ("text/csv; charset=utf-8", "application/x-ndjson"):
            response.getheader.return_value = content_type
            self.assertEqual(shopping.request("/api/results/demo/export", raw=True), b'fixture export')
            response.read.assert_called_with(64 * 1024 * 1024 + 1)
        for content_type in ("application/json", "text/html", ""):
            response.getheader.return_value = content_type
            with self.assertRaises(ValueError):
                shopping.request("/api/results/demo/export", raw=True)
        connect.assert_called_with("127.0.0.1", 8000, timeout=5)
        connect.return_value.close.assert_called()

    def test_loopback_json_write_roundtrip(self):
        received = []
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                received.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                self.send_response(202)
                self.end_headers()
                self.wfile.write(b'{"job":{"job_id":"local"}}')

            def log_message(self, *args):
                pass

        original = http.client.HTTPConnection
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with patch("gamefixkit.shopping.http.client.HTTPConnection",
                           side_effect=lambda *_args, **kwargs: original("127.0.0.1", server.server_port, **kwargs)):
                    result = shopping.request("/api/tasks/generate", "POST", {"keyword": "显卡"})
                self.assertEqual(result["job"]["job_id"], "local")
                self.assertEqual(received, [("/api/tasks/generate", {"keyword": "显卡"})])
            finally:
                server.shutdown()
                thread.join(timeout=2)

    @patch("gamefixkit.shopping.http.client.HTTPConnection")
    def test_paginated_results_use_local_get(self, connect):
        response = connect.return_value.getresponse.return_value
        response.status = 200
        item = {"商品信息": {"商品标题": "RTX 4070 SUPER"}, "ai_analysis": {"reason": "型号符合"}}
        response.read.side_effect = [
            json.dumps({"files": [shopping.EXAMPLE]}).encode(),
            json.dumps({"total_items": 21, "items": [item]}).encode(),
        ]
        self.assertEqual(shopping.result_files(), [shopping.EXAMPLE])
        self.assertEqual(shopping.result_page(shopping.EXAMPLE, 2), ([item], 2))
        connect.assert_called_with("127.0.0.1", 8000, timeout=5)
        connect.return_value.request.assert_called_with(
            "GET", f"/api/results/{shopping.EXAMPLE}?page=2&limit=20",
            body=None, headers={"Content-Type": "application/json"},
        )

    @patch("gamefixkit.shopping.http.client.HTTPConnection")
    def test_redirect_is_rejected(self, connect):
        connect.return_value.getresponse.return_value.status = http.client.FOUND
        with self.assertRaisesRegex(ValueError, "302"):
            shopping.result_files()
        connect.return_value.request.assert_called_once_with(
            "GET", "/api/results/files", body=None, headers={"Content-Type": "application/json"})

    def test_only_goofish_https_links_are_accepted(self):
        link = "https://www.goofish.com/item?id=123"
        self.assertEqual(shopping.product_link(link), link)
        for value in ("javascript:alert(1)", "https://www.goofish.com@elsewhere.test/item",
                      "https://www.goofish.com.evil.test/item", "https://["):
            self.assertEqual(shopping.product_link(value), "")

    @patch("gamefixkit.shopping.http.client.HTTPConnection")
    def test_json_mutations_and_async_accepted_response(self, connect):
        response = connect.return_value.getresponse.return_value
        response.status = 202
        response.read.return_value = b'{"job":{"job_id":"example"}}'
        self.assertEqual(shopping.request("/api/tasks/generate", "POST", {"keyword": "显卡"})["job"]["job_id"], "example")
        args, kwargs = connect.return_value.request.call_args
        self.assertEqual(args, ("POST", "/api/tasks/generate"))
        self.assertEqual(json.loads(kwargs["body"]), {"keyword": "显卡"})
        with self.assertRaises(ValueError):
            shopping.request("https://elsewhere.test/api/tasks", "POST")
        self.assertEqual(connect.return_value.request.call_count, 1)
