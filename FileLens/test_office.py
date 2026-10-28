import base64
import hashlib
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch, Mock
from PIL import Image
import office_preview
import worker

FIXTURES = Path(__file__).parent / "Assets/test-fixtures/office"

class OfficeTests(unittest.TestCase):
    def test_six_formats_layout_images_and_pages(self):
        for name in ("layout.docx", "layout.doc", "workbook.xlsx", "workbook.xls", "slides.pptx", "slides.ppt"):
            with self.subTest(file=name):
                path = FIXTURES / name
                original = hashlib.sha256(path.read_bytes()).digest()
                result = worker.run({"path": str(path)})
                self.assertTrue(result["preview"], result)
                self.assertNotIn("text_preview", result)
                self.assertGreaterEqual(result["pages"], 2, result)
                self.assertEqual(result["page"], 0)
                self.assertTrue(result["page_text"].strip(), result)
                self.assertNotIn("00000000  ", result["page_text"])
                self.assertIn("Office 内容预览", result["message"])
                with Image.open(io.BytesIO(base64.b64decode(result["preview"]))) as image:
                    rgb = image.convert("RGB")
                    colored = sum(max(pixel)-min(pixel) > 60 for pixel in rgb.getdata())
                    self.assertGreater(colored, 100, "Picture/chart/style colors disappeared")
                    image.save(FIXTURES / (name + ".png"))
                # The next page must use the converted PDF, without starting Office again.
                with patch("office_preview.subprocess.Popen", side_effect=AssertionError("Cache missed")):
                    second = worker.run({"path": str(path), "page": 1})
                self.assertEqual(second["page"], 1)
                self.assertTrue(second["page_text"].strip())
                self.assertNotEqual(second["page_text"], result["page_text"])
                self.assertEqual(second["pages"], result["pages"])
                self.assertNotEqual(second["preview"], result["preview"])
                self.assertEqual(hashlib.sha256(path.read_bytes()).digest(), original, "Original changed")
    def test_original_pdf_text_and_copy_limit(self):
        with (FIXTURES / "layout.docx").open("rb") as stream:
            pdf = office_preview.convert_office(stream, "docx")
        with patch("worker.apply_ocr", side_effect=AssertionError("Native PDF text must not trigger OCR")):
            result = worker.run({"path": str(pdf)})
        import re
        self.assertIn("季度报告", re.sub(r"\s+", "", result["page_text"]))
        with patch.object(worker, "MAX_DOCX_TEXT", 10):
            limited = worker.run({"path": str(pdf)})
        self.assertLessEqual(len(limited["page_text"]), 10)
        self.assertIn("截断", limited["text_message"])
    def test_content_change_invalidates_cache(self):
        source = FIXTURES / "layout.docx"
        import zipfile
        with tempfile.TemporaryDirectory() as temporary:
            changed = Path(temporary) / "changed.docx"
            with zipfile.ZipFile(source) as archive, zipfile.ZipFile(changed, "w") as output:
                for item in archive.infolist():
                    data = archive.read(item)
                    if item.filename == "word/document.xml":
                        data = data.replace("季度报告".encode(), "年度总结".encode())
                    output.writestr(item, data)
            with source.open("rb") as stream: first = office_preview.convert_office(stream, "docx")
            with changed.open("rb") as stream: second = office_preview.convert_office(stream, "docx")
            self.assertNotEqual(first, second)
    def test_timeout_kills_only_owned_converter(self):
        with tempfile.TemporaryDirectory() as temporary:
            process = Mock(pid=12345)
            process.communicate.side_effect = [subprocess.TimeoutExpired("office", 60), (b"",b"")]
            with patch.object(office_preview, "CACHE", Path(temporary)), patch.object(office_preview.subprocess,"Popen", return_value=process), patch.object(office_preview.subprocess,"run") as kill:
                with self.assertRaises(TimeoutError):
                    office_preview.convert_office(io.BytesIO(b"timeout-test"), "doc")
                self.assertEqual(kill.call_args.args[0], ["taskkill.exe", "/PID", "12345", "/T", "/F"])
    def test_task_escapes_paths_and_exports_entire_workbook(self):
        import xml.etree.ElementTree as ET
        import json
        with tempfile.TemporaryDirectory() as temporary:
            task = Path(temporary) / "task.xml"
            source = Path(temporary) / "中文 & 文件.xlsx"
            office_preview.write_task(task, source, Path(temporary)/"out.pdf", Path(temporary)/"fonts", Path(temporary))
            config = ET.parse(task).getroot()
            self.assertEqual(config.findtext("m_sFileFrom"), str(source))
            self.assertEqual(json.loads(config.findtext("m_sJsonParams"))["printOptions"]["printType"], 1)
            self.assertEqual(config.findtext("m_nFormatTo"), "513")

if __name__ == "__main__": unittest.main()
