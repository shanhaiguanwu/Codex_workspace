import base64
import io
import os
import tempfile
import types
import unittest
from unittest.mock import patch

import pypdfium2 as pdfium
from PIL import Image
import worker

class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.png = os.path.join(self.temp.name, "中文.png")
        Image.new("RGB", (80, 40), "red").save(self.png)
        self.pdf = os.path.join(self.temp.name, "two.pdf")
        doc = pdfium.PdfDocument.new()
        doc.new_page(200, 300).close()
        doc.new_page(300, 200).close()
        doc.save(self.pdf)
        doc.close()
    def tearDown(self):
        self.temp.cleanup()
    def test_specific_errors_preserve_diagnostics(self):
        cases = [(FileNotFoundError("missing.pdf"), "文件不存在"),
                 (PermissionError("sharing denied"), "文件暂时无法读取"),
                 (ModuleNotFoundError("No module named pypdfium2"), "缺少预览组件")]
        for exc, message in cases:
            with self.subTest(error=type(exc).__name__):
                result = worker.error_response(exc)
                self.assertIn(message, result["error"])
                self.assertEqual(result["detail"], type(exc).__name__)
                self.assertEqual(result["reason"], str(exc))
        self.assertLessEqual(len(worker.error_response(ValueError("x" * 1000))["reason"]), 300)

    def test_invalid_pdf_reports_pdf_parser_failure(self):
        path = os.path.join(self.temp.name, "invalid.pdf")
        with open(path, "wb") as stream:
            stream.write(b"%PDF-1.7\nnot a valid document")
        try:
            worker.render_pdf(io.BytesIO(b"%PDF-1.7\nnot a valid document"), 0, {})
        except pdfium.PdfiumError as exc:
            result = worker.error_response(exc)
            self.assertIn("PDF 解析", result["error"])
            self.assertTrue(result["reason"])
        else:
            self.fail("Invalid PDF must fail parsing")

    def test_image(self):
        r = worker.run({"path": self.png})
        img = Image.open(io.BytesIO(base64.b64decode(r["preview"])))
        self.assertEqual(img.size, (80, 40))
    def test_pdf_page(self):
        r = worker.run({"path": self.pdf, "page": 1})
        self.assertEqual((r["page"], r["pages"]), (1, 2))
        self.assertTrue(base64.b64decode(r["preview"]).startswith(b"\x89PNG"))
        self.assertEqual(r["page_text"], "")
        with self.assertRaises(ValueError):
            worker.run({"path": self.pdf, "page": 2})
    def test_magika_and_mismatch(self):
        output = types.SimpleNamespace(label="pdf", description="PDF", mime_type="application/pdf", extensions=["pdf"])
        fake = types.SimpleNamespace(Magika=lambda: types.SimpleNamespace(identify_stream=lambda s: types.SimpleNamespace(output=output)))
        with patch.dict("sys.modules", {"magika": fake}):
            r = worker.run({"path": self.png})
        self.assertEqual(r["engine"], "Magika")
        self.assertEqual(r["label"], "pdf")
        self.assertEqual(r["preview"], "")
    def test_image_size_limit(self):
        with patch.object(worker, "MAX_IMAGE", 1):
            self.assertIn("50 MiB", worker.run({"path": self.png})["message"])

if __name__ == "__main__":
    unittest.main()
