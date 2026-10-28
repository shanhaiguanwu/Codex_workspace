import hashlib
import io
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from PIL import Image
import pypdfium2 as pdfium
import ocr_preview
import worker

FIXTURES = Path(__file__).parent / "Assets/test-fixtures/ocr"

def compact(text): return re.sub(r"\s+", "", text).lower()

class OCRTests(unittest.TestCase):
    def test_chinese_english_image_is_selectable_text(self):
        path = FIXTURES / "中文图片.png"
        before = hashlib.sha256(path.read_bytes()).digest()
        result = worker.run({"path": str(path)})
        self.assertTrue(result["preview"])
        self.assertEqual(result["text_source"], "ocr", result)
        self.assertIn("中文内容可以选择复制", compact(result["page_text"]))
        self.assertIn("filelensocr2026", compact(result["page_text"]))
        self.assertIn("12345", result["page_text"])
        self.assertIn("请核对", result["text_message"])
        self.assertEqual(hashlib.sha256(path.read_bytes()).digest(), before)
    def test_scanned_pdf_each_page_has_its_own_text(self):
        path = FIXTURES / "扫描文件.pdf"
        with pdfium.PdfDocument(path) as doc:
            page = doc[0]
            text = page.get_textpage()
            self.assertEqual(text.count_chars(), 0, "Fixture must have no native text layer")
            text.close(); page.close()
        first = worker.run({"path": str(path), "page": 0})
        second = worker.run({"path": str(path), "page": 1})
        self.assertEqual((first["page"],second["page"],second["pages"]), (0,1,2))
        self.assertIn("中文内容可以选择复制", compact(first["page_text"]))
        self.assertIn("扫描文件第二页", compact(second["page_text"]))
        self.assertIn("67890", second["page_text"])
        self.assertNotIn("12345", second["page_text"])
        self.assertTrue(first["preview"] and second["preview"])
    def test_transparent_image_and_blank_image(self):
        transparent = worker.run({"path": str(FIXTURES/"transparent.png")})
        self.assertIn("透明图片也能识别", compact(transparent["page_text"]))
        blank = worker.run({"path": str(FIXTURES/"blank.png")})
        self.assertEqual(blank["page_text"].strip(), "")
        self.assertTrue(blank["preview"])
        self.assertIn("未识别到", blank["text_message"])
    def test_cached_ocr_does_not_start_another_process(self):
        with Image.open(FIXTURES/"中文图片.png") as image:
            first = ocr_preview.recognize(image)
            with patch("ocr_preview.subprocess.run", side_effect=AssertionError("OCR cache missed")):
                self.assertEqual(ocr_preview.recognize(image), first)
    def test_timeout_retains_image_preview_and_copy_fallback(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(ocr_preview,"CACHE",Path(directory)), patch("ocr_preview.subprocess.run", side_effect=subprocess.TimeoutExpired("ocr",25)):
            result = worker.run({"path": str(FIXTURES/"中文图片.png")})
        self.assertTrue(result["preview"])
        self.assertEqual(result["page_text"], "")
        self.assertEqual(result["text_source"], "ocr_failed")
        self.assertIn("25 秒", result["text_message"])
    def test_missing_dependency_does_not_remove_pdf_preview(self):
        with patch("ocr_preview.recognize", side_effect=ImportError("test missing OCR")):
            result = worker.run({"path": str(FIXTURES/"扫描文件.pdf")})
        self.assertTrue(result["preview"])
        self.assertEqual(result["text_source"], "ocr_failed")
        self.assertIn("仍可", result["text_message"])

if __name__ == "__main__": unittest.main()
