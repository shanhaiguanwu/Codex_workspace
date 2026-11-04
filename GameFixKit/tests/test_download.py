"""下载器与离线模式的单元测试（本机回环 HTTP，不联网）。"""

import hashlib
import http.server
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from gamefixkit import catalog, core, repair


class _Handler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/stream-no-length", "/declared-large"):
            self.send_response(200)
            if self.path == "/declared-large":
                self.send_header("Content-Length", "96")
            self.end_headers()
            if self.path == "/stream-no-length":
                self.wfile.write(b"x" * 96)
            return
        super().do_GET()

    def log_message(self, *_args, **_kwargs):  # 静默
        pass


class DownloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="gamefixkit-dl-"))
        cls.serve = cls.tmp / "serve"
        cls.serve.mkdir()
        cls.payload = b"gamefixkit-download-test" * 4096
        (cls.serve / "pkg.exe").write_bytes(cls.payload)
        cls.sha = hashlib.sha256(cls.payload).hexdigest()
        handler = lambda *a, **kw: _Handler(*a, directory=str(cls.serve), **kw)  # noqa: E731
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.old_home = os.environ.get("GAMEFIX_HOME")
        os.environ["GAMEFIX_HOME"] = str(cls.tmp / "home")
        (cls.tmp / "home").mkdir()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        if cls.old_home is None:
            os.environ.pop("GAMEFIX_HOME", None)
        else:
            os.environ["GAMEFIX_HOME"] = cls.old_home
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_download_and_sha(self):
        dest = self.tmp / "out" / "pkg.exe"
        got = core.download(f"{self.base}/pkg.exe", dest, expected_sha256=self.sha)
        self.assertEqual(core.sha256_file(got), self.sha)
        self.assertFalse(list((self.tmp / "out").glob("*.part")), "不应残留 .part 文件")

    def test_sha_mismatch_raises(self):
        demp = self.tmp / "bad.exe"
        with self.assertRaises(core.DownloadError):
            core.download(f"{self.base}/pkg.exe", demp, expected_sha256="0" * 64)
        self.assertFalse(demp.exists(), "校验失败应删除临时文件")

    def test_404_raises(self):
        with self.assertRaises(core.DownloadError):
            core.download(f"{self.base}/nope.exe", self.tmp / "nope.exe", timeout=10)

    def test_stream_without_content_length_cannot_exceed_size_limit(self):
        dest = Path(os.environ["GAMEFIX_HOME"]) / "stream-too-large.exe"
        with mock.patch.object(catalog, "MAX_DOWNLOAD_BYTES", 32), self.assertRaisesRegex(core.DownloadError, "上限"):
            core.download(f"{self.base}/stream-no-length", dest)
        self.assertFalse(dest.exists())
        self.assertFalse(dest.with_suffix(".exe.part").exists())

    def test_declared_oversize_cleans_existing_partial_file(self):
        dest = Path(os.environ["GAMEFIX_HOME"]) / "declared-too-large.exe"
        part = dest.with_suffix(".exe.part")
        part.write_bytes(b"previous incomplete download")
        with mock.patch.object(catalog, "MAX_DOWNLOAD_BYTES", 32), self.assertRaisesRegex(core.DownloadError, "上限"):
            core.download(f"{self.base}/declared-large", dest)
        self.assertFalse(dest.exists())
        self.assertFalse(part.exists())

    def test_offline_dir_preferred(self):
        ex = repair.Executor(dry_run=True, offline_dir=str(self.serve))
        try:
            local = ex._resolve_installer("http://127.0.0.1:1/never", "pkg.exe")
            self.assertEqual(local, self.serve / "pkg.exe")
        finally:
            if ex.store is not None:
                ex.store.close()


if __name__ == "__main__":
    unittest.main()
