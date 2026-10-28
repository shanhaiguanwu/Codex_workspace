import base64
import io
import os
import tempfile
import types
import unittest
import zipfile
from unittest.mock import patch
from PIL import Image
import pypdfium2 as pdfium
import worker

NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

def make_docx(path, xml=None):
    if xml is None:
        xml = ('<w:document xmlns:w="' + NS + '"><w:body>'
               '<w:p><w:r><w:t>中文标题</w:t></w:r></w:p>'
               '<w:p><w:r><w:t>第一段</w:t><w:tab/><w:t>第二列</w:t><w:br/><w:t>换行</w:t></w:r></w:p>'
               '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>项目</w:t></w:r></w:p></w:tc>'
               '<w:tc><w:p><w:r><w:t>结果</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
               '<w:sectPr/></w:body></w:document>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        archive.writestr("_rels/.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        archive.writestr("word/document.xml", xml)

class FormatTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = self.temp.name
        from office_preview import OfficeUnavailable
        unavailable = patch("office_preview.find_office", side_effect=OfficeUnavailable("Test: engine unavailable"))
        unavailable.start()
        self.addCleanup(unavailable.stop)
    def tearDown(self):
        self.temp.cleanup()
    def path(self, name):
        return os.path.join(self.directory, name)
    def test_all_supported_image_formats(self):
        for fmt, ext in (("PNG", "png"), ("JPEG", "jpg"), ("GIF", "gif"), ("WEBP", "webp")):
            with self.subTest(format=fmt):
                path = self.path("中文." + ext)
                Image.new("RGB", (96, 64), "blue").save(path, format=fmt)
                result = worker.run({"path": path})
                self.assertEqual(result["engine"], "Magika", result)
                self.assertTrue(result["preview"], result)
                with Image.open(io.BytesIO(base64.b64decode(result["preview"]))) as image:
                    self.assertEqual(image.size, (96, 64))
    def test_docx_real_model_and_misleading_extension(self):
        path = self.path("不是图片.jpg")
        make_docx(path)
        result = worker.run({"path": path})
        self.assertEqual(result["engine"], "Magika", result)
        self.assertEqual(result["label"], "docx", result)
        self.assertIn("中文标题", result["text_preview"])
        self.assertIn("第一段\t第二列\n换行", result["text_preview"])
        self.assertIn("项目", result["text_preview"])
        self.assertIn("结果", result["text_preview"])
        self.assertIn("项目 \t结果", result["text_preview"])
        self.assertFalse(result["preview"])
    def test_docx_without_model(self):
        path = self.path("fallback.docx")
        make_docx(path)
        with patch.dict("sys.modules", {"magika": None}):
            result = worker.run({"path": path})
        self.assertEqual(result["label"], "docx")
        self.assertIn("中文标题", result["text_preview"])
    def test_docx_rejects_dtd_and_malformed_xml(self):
        for xml in ('<!DOCTYPE x [<!ENTITY x "bad">]><x>&x;</x>', '<broken'):
            with self.subTest(xml=xml):
                path = self.path("bad.docx")
                make_docx(path, xml)
                with patch.dict("sys.modules", {"magika": None}):
                    with self.assertRaises((ValueError, worker.ET.ParseError)):
                        worker.run({"path": path})
    def test_docx_limits_and_truncation(self):
        path = self.path("large.docx")
        make_docx(path)
        with patch.dict("sys.modules", {"magika": None}):
            with patch.object(worker, "MAX_DOCX_XML", 10):
                with self.assertRaises(ValueError): worker.run({"path": path})
            with patch.object(worker, "MAX_DOCX_TEXT", 5):
                self.assertIn("已截断", worker.run({"path": path})["text_preview"])
            with patch.object(worker, "MAX_DOCX", 1):
                self.assertIn("50 MiB", worker.run({"path": path})["message"])
    def test_docx_empty_strict_and_duplicate_entries(self):
        path = self.path("empty.docx")
        make_docx(path, '<w:document xmlns:w="http://purl.oclc.org/ooxml/wordprocessingml/main"><w:body/></w:document>')
        with patch.dict("sys.modules", {"magika": None}):
            self.assertIn("没有可提取", worker.run({"path": path})["text_preview"])
            with zipfile.ZipFile(path, "a") as archive:
                import warnings
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    archive.writestr("word/document.xml", "duplicate")
            with self.assertRaises(ValueError): worker.run({"path": path})
    def test_unsupported_containers_and_binary(self):
        for name in ("archive.zip", "book.xlsx", "slides.pptx", "legacy.doc", "video.mp4", "empty.bin"):
            with self.subTest(file=name):
                path = self.path(name)
                with open(path, "wb") as stream: stream.write(b"" if name == "empty.bin" else b"\x00\xffbinary\x00")
                if name.endswith(("zip", "xlsx", "pptx")):
                    with zipfile.ZipFile(path, "w") as archive: archive.writestr("sample", "unsupported")
                result = worker.run({"path": path})
                self.assertFalse(result["preview"])
                self.assertNotIn("text_preview", result)
                self.assertIn("十六进制", result["message"])
    def test_pdf_size_limit_and_missing_file(self):
        path = self.path("too-large.pdf")
        doc = pdfium.PdfDocument.new()
        doc.new_page(200, 300).close()
        doc.save(path)
        doc.close()
        with patch.object(worker, "MAX_PDF", 1):
            self.assertIn("100 MiB", worker.run({"path": path})["message"])
        with self.assertRaises(FileNotFoundError): worker.run({"path": self.path("missing")})
    def test_pdf_encrypted_and_damaged(self):
        path = self.path("locked.pdf")
        import shutil
        shutil.copyfile(os.path.join(os.path.dirname(__file__), "Assets", "test-fixtures", "locked.pdf"), path)
        with self.assertRaises(pdfium.PdfiumError): worker.run({"path": path})
        with open(path, "wb") as stream: stream.write(b"%PDF-1.7\nbroken")
        result = worker.run({"path": path})
        self.assertFalse(result["preview"])
        self.assertIn("不一致", result["message"])
        with patch.dict("sys.modules", {"magika": None}):
            with self.assertRaises(pdfium.PdfiumError): worker.run({"path": path})

if __name__ == "__main__": unittest.main()
