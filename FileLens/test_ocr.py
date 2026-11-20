import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import pypdfium2 as pdfium
import ocr_preview
import worker

FIXTURES = Path(__file__).parent / "Assets/test-fixtures/ocr"

def compact(text): return re.sub(r"\s+", "", text).lower()

class OCRTests(unittest.TestCase):
    def test_screenshot_corrects_url_and_temperature_from_pixels(self):
        font_path = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "msyh.ttc"
        if not font_path.is_file():
            self.skipTest("Requires the Windows Microsoft YaHei font")
        url = "下载：https://example.com/a?x=1&ly=2；完成。"
        temperature = "计算：3×4=12；8÷2=4；温度±1°℃，结果≥0。"
        single_unit = "温度：24℃，结果≥0。"
        bare_c = single_unit.replace("℃", "C")
        cases = [
            (url.replace("&ly=", "&y="), url), (url, url),
            (temperature.replace("°℃", "°C"), temperature), (temperature, temperature),
            (single_unit, single_unit.replace("℃", "°℃")),
            (single_unit, single_unit.replace("℃", "°C")),
            (single_unit, bare_c), (single_unit, single_unit),
            (bare_c, bare_c),
        ]
        font = ImageFont.truetype(str(font_path), 24)
        for expected, detected in cases:
            with self.subTest(expected=expected, detected=detected), Image.new("L", (720, 100), 255) as image:
                ImageDraw.Draw(image).text((36, 24), expected, font=font, fill=20)
                boundaries = [36 + font.getlength(expected[:i]) for i in range(len(expected) + 1)]
                if len(detected) > len(expected):
                    # Simulate the OCR engine splitting one glyph's box at the inserted character.
                    index = next(i for i, (a, b) in enumerate(zip(expected, detected)) if a != b)
                    boundaries.insert(index + 1, (boundaries[index] + boundaries[index+1]) / 2)
                left, top, right, bottom = font.getbbox(expected)
                line = [(36+left, 24+top), (36+right, 24+top), (36+right, 24+bottom), (36+left, 24+bottom)]
                boxes = [[(a, 24+top), (b, 24+top), (b, 24+bottom), (a, 24+bottom)]
                         for a, b in zip(boundaries, boundaries[1:])]
                result = ocr_preview.format_rows([(line, detected, .99, boxes, detected)],
                                                 *image.size, screenshot_pixels=np.asarray(image))
                self.assertEqual(result["text"], expected)
                self.assertEqual("".join(s["before"] + s["text"] for s in result["spans"]), expected)

    def test_screenshot_distinguishes_lookalike_letters_and_digits(self):
        fonts_dir = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        fonts = [fonts_dir / name for name in ("segoeui.ttf", "consola.ttf") if (fonts_dir / name).is_file()]
        if not fonts:
            self.skipTest("Requires a Windows UI or monospace font")
        lines = [
            "Version 1.3.3: item O0, I1 and l2.",
            "Reference: O01, I10, l01, 0010, 101001.",
        ]
        expected = "".join("".join(lines).split())
        for font_path in fonts:
            for size, background, ink in ((16, "white", "#141414"), (24, "#1b1f24", "#f5f5f5")):
                with self.subTest(font=font_path.name, size=size), Image.new("RGB", (1220, 260), background) as image:
                    font = ImageFont.truetype(str(font_path), size)
                    draw = ImageDraw.Draw(image)
                    for index, line in enumerate(lines):
                        draw.text((36, 24 + index * 37), line, font=font, fill=ink)
                    result = ocr_preview.recognize_screenshot(image)
                    self.assertEqual("".join(result["text"].split()), expected)
                    self.assertEqual("".join("".join(s["before"] + s["text"] for s in result["spans"]).split()), expected)

    def test_mixed_screenshot_preserves_punctuation_width_and_quote_style(self):
        font_path = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "msyh.ttc"
        if not font_path.is_file():
            self.skipTest("Requires the Windows Microsoft YaHei font")
        text = [
            '他说：“Hello, world!”；她说："Ready?"',
            '他说：“这是中文引号。” 她答：‘好的。’',
            "中文（甲）vs English (A).",
            "标点：中文，。！？；： 英文 , . ! ? ; :",
            "下一页……请稍等——马上开始。",
        ]
        font = ImageFont.truetype(str(font_path), 24)
        expected = "".join("".join(text).split())
        for background, ink, height in (("white", "#141414", 270), ("#1b1f24", "#f5f5f5", 936)):
            with self.subTest(background=background), Image.new("RGB", (1220, height), background) as image:
                draw = ImageDraw.Draw(image)
                for i, line in enumerate(text):
                    draw.text((36, 24 + i * 37), line, font=font, fill=ink)
                result = ocr_preview.recognize_screenshot(image)
                self.assertEqual("".join(result["text"].split()), expected)
                self.assertEqual("".join("".join(s["before"] + s["text"] for s in result["spans"]).split()), expected)

    def test_wide_screenshot_keeps_small_text_in_both_columns(self):
        font_path = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "msyh.ttc"
        if not font_path.is_file():
            self.skipTest("Requires the Windows Microsoft YaHei font")
        with Image.new("RGB", (5120, 1400), "#fefefe") as image:
            draw = ImageDraw.Draw(image)
            draw.rectangle((2550, 0, 5119, 1399), fill="#202124")
            for i, size in enumerate((10, 12, 14, 16)):
                font = ImageFont.truetype(str(font_path), size)
                draw.text((30, 100 + i * 105), f"表格：订单金额 ¥98.60，合同编号 Invoice {34061+i}", fill="#101010", font=font)
                draw.text((4000, 100 + i * 105), f"日志：部署状态，校验结果 Verify {56081+i}", fill="#f3f3f3", font=font)
            result = ocr_preview.recognize_screenshot(image)
        text = compact(result["text"])
        self.assertEqual(text.count("订单金额"), 4)
        self.assertEqual(text.count("校验结果"), 4)
        for i in range(4):
            self.assertIn(f"invoice{34061+i}", text)
            self.assertIn(f"verify{56081+i}", text)
        self.assertTrue(any(span["box"][0] < .03 for span in result["spans"]))
        self.assertTrue(any(span["box"][0] > .75 for span in result["spans"]))

    def test_screenshot_ocr_reads_tall_png_without_persisting_a_cache(self):
        with Image.new("RGB", (1400, 4300), "white") as image, io.BytesIO() as png:
            with Image.open(FIXTURES / "中文图片.png") as first, Image.open(FIXTURES / "second.png") as last:
                image.paste(first, (0, 1280))
                image.paste(last, (0, 3400))
            image.save(png, "PNG")
            with tempfile.TemporaryDirectory() as temporary:
                env = dict(os.environ, TEMP=temporary, TMP=temporary, TMPDIR=temporary)
                result = subprocess.run([sys.executable, str(Path(ocr_preview.__file__)), "--screenshot"],
                                        input=png.getvalue(), capture_output=True, env=env, timeout=45, check=True)
                self.assertFalse((Path(temporary) / "FileLensOCRPreview").exists())
        recognized = json.loads(result.stdout)
        text = compact(recognized["text"])
        self.assertEqual(text.count("中文内容可以选择复制"), 1)
        self.assertIn("扫描文件第二页", text)
        self.assertIn("67890", text)
        self.assertTrue(any(span["box"][1] > .75 for span in recognized["spans"]))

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
