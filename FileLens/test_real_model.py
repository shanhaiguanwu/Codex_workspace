import base64
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

import pypdfium2 as pdfium
from PIL import Image, ImageDraw
from magika import Magika
import worker

class RealModelTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.png = os.path.join(self.temp.name, "图片.jpg")
        image = Image.new("RGB", (100, 60), "white")
        ImageDraw.Draw(image).rectangle((10, 10, 80, 50), fill="blue")
        image.save(self.png, format="PNG")
        self.pdf = os.path.join(self.temp.name, "文档.pdf")
        doc = pdfium.PdfDocument.new()
        doc.new_page(200, 300).close()
        doc.new_page(300, 200).close()
        doc.save(self.pdf)
        doc.close()
        self.text = os.path.join(self.temp.name, "sample.txt")
        with open(self.text, "w", encoding="utf-8") as stream:
            stream.write("This is a plain text document.\nIt contains useful lines for testing.\n" * 40)
    def tearDown(self):
        self.temp.cleanup()
    def test_image_and_misleading_extension(self):
        result = worker.run({"path": self.png})
        self.assertEqual(result["engine"], "Magika", result)
        self.assertEqual(result["label"], "png")
        self.assertIn("png", result["extensions"])
        self.assertNotIn("jpg", result["extensions"])
        image = Image.open(io.BytesIO(base64.b64decode(result["preview"])))
        self.assertEqual(image.size, (100, 60))
    def test_pdf_each_page(self):
        for page in (0, 1):
            result = worker.run({"path": self.pdf, "page": page})
            self.assertEqual(result["engine"], "Magika", result)
            self.assertEqual(result["label"], "pdf")
            self.assertEqual((result["page"], result["pages"]), (page, 2))
            self.assertTrue(base64.b64decode(result["preview"]).startswith(b"\x89PNG"))
    def test_text(self):
        result = worker.run({"path": self.text})
        self.assertEqual(result["engine"], "Magika", result)
        self.assertTrue(result["label"])
        self.assertEqual(result["preview"], "")
        with open(self.text, "rb") as stream:
            self.assertEqual(Magika().identify_stream(stream).output.label, result["label"])
    def test_process_protocol(self):
        process = subprocess.run(
            [sys.executable, os.path.join(os.path.dirname(worker.__file__), "worker.py")],
            input=json.dumps({"path": self.png}), text=True, capture_output=True, timeout=30, check=True)
        response = json.loads(process.stdout)
        self.assertEqual(response["engine"], "Magika")
        self.assertEqual(response["label"], "png")
        self.assertTrue(response["preview"])

if __name__ == "__main__":
    unittest.main()
