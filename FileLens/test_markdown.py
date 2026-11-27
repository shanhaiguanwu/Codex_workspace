# -*- coding: utf-8 -*-
"""Regression for the Markdown source generator."""
import io
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch
import zlib

from PIL import Image

import markdown_preview as markdown

WIDTH, HEIGHT = 1000, 1000


def span(text, x, y, w=.04, h=.02, before=""):
    return {"text": text, "before": before, "line": 0, "box": [x, y, w, h]}


def line(pairs, y, width=.04, height=.02):
    """Lay out one visual line; each entry is (text, left[, width])."""
    items = []
    for entry in pairs:
        text, x = entry[0], entry[1]
        items.append(span(text, x, y, entry[2] if len(entry) > 2 else width, height))
    return items


def compose(spans, figures=None, image=None):
    with Image.open(io.BytesIO()) if False else Image.new("L", (WIDTH, HEIGHT), 255) as blank:
        return markdown.build(image or blank, spans, figures or [])


class StructureTests(unittest.TestCase):
    def test_literal_dollar_does_not_block_output(self):
        result = compose(line([("Price: $5.", .06)], .10))
        self.assertEqual(result["markdown"], r"Price: \$5." + "\n")
        self.assertTrue(result["complete"])
        self.assertEqual(markdown.inline_formulas("价格为 $5，公式为 x = 1。"),
                         r"价格为 \$5，公式为 $x = 1$。")

    def test_body_starts_directly_without_fence(self):
        result = compose(line([("第一章", .05), ("基本关系", .12)], .04))
        source = result["markdown"]
        self.assertTrue(source.startswith("第一章"))
        self.assertNotIn("```", source)
        self.assertTrue(source.endswith("\n"))
        self.assertNotIn("\r", source)
        self.assertTrue(result["complete"])
        self.assertEqual(result["blocking"], [])

    def test_paragraph_lines_join_and_blank_line_separates(self):
        spans = line([("第一段前半句，", .05)], .10) + line([("后半句结束。", .05)], .13)
        spans += line([("第二段另起。", .05)], .40)
        source = compose(spans)["markdown"]
        self.assertIn("第一段前半句，后半句结束。", source)
        self.assertIn("\n\n第二段另起。", source)

    def test_underscore_escape_but_latex_keeps_semantics(self):
        spans = line([("编号", .05), ("A_01", .09), ("，", .13)], .10)
        spans += line([("公式为", .05), ("x = y_1", .10), ("。", .16)], .13)
        source = compose(spans)["markdown"]
        self.assertIn("A\\_01", source)
        self.assertIn("$x = y_1$", source)


class FormulaTests(unittest.TestCase):
    def test_ch03_ion_charges_keep_subscripts_and_superscripts(self):
        expected = r"三种离子为 $\mathrm{Fe}^{2+}$、$\mathrm{Fe}^{3+}$、$\mathrm{SO}_4^{2-}$。"
        for text in ("三种离子为 Fe²⁺、Fe³⁺、SO₄²⁻。", "三种离子为 Fe²+、Fe3+、SO4²-。"):
            with self.subTest(text=text):
                result = compose([span(text, .05, .1, w=.8)])
                self.assertEqual(result["markdown"], expected + "\n")
                self.assertTrue(result["complete"])
        self.assertEqual(markdown.inline_formulas("样品 Fe2O3、SO42-、A_01。"),
                         r"样品 Fe2O3、SO42-、A\_01。")

    def test_ch03_from_screenshot(self):
        from PIL import ImageDraw, ImageFont
        fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        chinese_path, formula_path = fonts / "msyh.ttc", fonts / "seguisym.ttf"
        if not chinese_path.is_file() or not formula_path.is_file():
            self.skipTest("Requires Microsoft YaHei and Segoe UI Symbol")
        chinese, formula = ImageFont.truetype(str(chinese_path), 42), ImageFont.truetype(str(formula_path), 42)
        with Image.new("RGB", (900, 150), "white") as image:
            draw = ImageDraw.Draw(image)
            x = 20
            for text, font in (("三种离子为 ", chinese), ("Fe²⁺", formula), ("、", chinese),
                               ("Fe³⁺", formula), ("、", chinese), ("SO₄²⁻", formula), ("。", chinese)):
                draw.text((x, 100), text, font=font, anchor="ls", fill="black")
                x += draw.textlength(text, font=font)
            png = io.BytesIO()
            image.save(png, "PNG")
        result = markdown.screenshot_markdown(png.getvalue())
        self.assertEqual(result["markdown"], "三种离子为 $\\mathrm{Fe}^{2+}$、$\\mathrm{Fe}^{3+}$、$\\mathrm{SO}_4^{2-}$。\n")
        self.assertTrue(result["complete"])

    def test_tagged_display_formula(self):
        spans = line([("U = 2u + v", .10, .10)], .20) + line([("(1-42)", .62, .05)], .20)
        spans = pad(spans)
        source = compose(spans)["markdown"]
        self.assertIn("$$\nU = 2u + v \\tag{1-42}\n$$", source)

    def test_untagged_formula_has_no_tag(self):
        spans = pad(line([("x_1 + x_2 = 3", .10, .10)], .20))
        source = compose(spans)["markdown"]
        self.assertIn("$$\nx_1 + x_2 = 3\n$$", source)
        self.assertNotIn("\\tag", source)

    def test_formula_lines_of_one_block_stay_together(self):
        spans = pad(line([("U = 2u + v", .10, .10)], .20) + line([("V = u + 2v", .10, .10)], .225))
        source = compose(spans)["markdown"]
        self.assertIn("U = 2u + v \\\\\nV = u + 2v", source)
        self.assertEqual(source.count("$$"), 2)

    def test_chinese_prose_with_operator_is_not_a_formula(self):
        spans = pad(line([("温度为 t = 25 摄氏度时读数稳定", .05, .30)], .20))
        source = compose(spans)["markdown"]
        self.assertNotIn("$$", source)
        self.assertIn("温度为", source)


def pad(spans):
    """Keep a single line from being mistaken for a one-row table."""
    return spans


class TableTests(unittest.TestCase):
    def rows(self, cells, top=.42, step=.035):
        spans = []
        for index, row in enumerate(cells):
            y = top + index * step
            for column, text in enumerate(row):
                if text:
                    spans.append(span(text, .08 + column * .22, y, .07, .02))
        return spans

    def test_table_keeps_empty_cells_and_column_order(self):
        spans = self.rows([["样品", "数值", "备注"], ["A_01", "12", "甲"], ["B_02", "", "乙"]])
        result = compose(spans)
        source = result["markdown"]
        self.assertIn("<table>", source)
        self.assertIn("<tr><th>样品</th><th>数值</th><th>备注</th></tr>", source)
        self.assertIn("<tr><td>B_02</td><td></td><td>乙</td></tr>", source)
        self.assertEqual(result["tables"], 1)
        self.assertTrue(result["complete"])

    def test_ch09_keeps_table_headers_formula_cells_and_empty_cell(self):
        result = compose(self.rows([["样品", "离子", "备注"], ["甲", "Fe²⁺", ""], ["乙", "Fe³⁺", "记录"]]))
        self.assertEqual(result["markdown"],
                         "<table>\n"
                         "  <tr><th>样品</th><th>离子</th><th>备注</th></tr>\n"
                         r"  <tr><td>甲</td><td>$\mathrm{Fe}^{2+}$</td><td></td></tr>" "\n"
                         r"  <tr><td>乙</td><td>$\mathrm{Fe}^{3+}$</td><td>记录</td></tr>" "\n"
                         "</table>\n")
        self.assertTrue(result["complete"])

    def test_text_only_first_data_row_does_not_become_a_header(self):
        result = compose(self.rows([["甲", "待定", "待查"], ["乙", "Fe³⁺", "有"]]))
        self.assertIn("<tr><td>甲</td><td>待定</td><td>待查</td></tr>", result["markdown"])
        self.assertNotIn("<th>", result["markdown"])
        self.assertTrue(result["complete"])

    def test_common_table_headers_with_and_without_units(self):
        for labels in (["序号", "温度", "压力"], ["序号", "温度（℃）", "压力 (kPa)"]):
            with self.subTest(labels=labels):
                result = compose(self.rows([labels, ["1", "25", "100"], ["2", "30", "110"]]))
                self.assertIn("<tr>" + "".join(f"<th>{label}</th>" for label in labels) + "</tr>", result["markdown"])
                self.assertIn("<tr><td>1</td><td>25</td><td>100</td></tr>", result["markdown"])
                self.assertTrue(result["complete"])

    def test_html_table_keeps_literal_dollars_and_backslashes(self):
        result = compose(self.rows([["甲", "$5", r"C:\docs"], ["乙", "$6", r"C:\src"]]))
        self.assertIn(r"<tr><td>甲</td><td>&#36;5</td><td>C:\docs</td></tr>", result["markdown"])
        self.assertIn(r"<tr><td>乙</td><td>&#36;6</td><td>C:\src</td></tr>", result["markdown"])
        self.assertTrue(result["complete"])

    def test_prose_with_wide_gaps_is_not_a_table(self):
        spans = line([("左栏文字", .05), ("右栏文字", .45, .10)], .40)
        spans += line([("另一行", .05), ("对齐不同", .60, .10)], .44)
        source = compose(spans)["markdown"]
        self.assertNotIn("<table>", source)

    def test_single_row_is_not_a_table(self):
        spans = line([("甲", .05), ("乙", .45, .10)], .40)
        self.assertNotIn("<table>", compose(spans)["markdown"])

    def test_cell_content_is_escaped(self):
        spans = self.rows([["a<b", "1", "x"], ["c&d", "2", "y"], ["e>f", "3", "z"]])
        source = compose(spans)["markdown"]
        self.assertIn("a&lt;b", source)
        self.assertIn("c&amp;d", source)
        self.assertIn("e&gt;f", source)

    def test_merged_cell_uses_colspan(self):
        spans = self.rows([["标题", "", "尾"], ["甲", "乙", "丙"], ["丁", "戊", "己"]])
        # A merged cell reports one box spanning two columns.
        for item in spans:
            if item["text"] == "标题":
                item["bbox"] = [item["box"][0], item["box"][1], .30, item["box"][3]]
        source = compose(spans)["markdown"]
        self.assertIn('colspan="2"', source)
        self.assertTrue(compose(spans)["complete"])


class FigureTests(unittest.TestCase):
    def test_figure_placeholders_are_numbered_in_order(self):
        spans = line([("正文", .05)], .10) + line([("后文", .05)], .70)
        result = compose(spans, [[.05, .40, .30, .15], [.05, .85, .30, .10]])
        source = result["markdown"]
        self.assertLess(source.index("![图示](figure-01.png)"), source.index("![图示](figure-02.png)"))
        self.assertEqual(result["figures"], 2)
        self.assertTrue(result["complete"])


def pdf_page(commands, size, pixels=None, forms=(), extra_resources=b""):
    def stream(data, properties=b""):
        return b"<< /Length %d " % len(data) + properties + b">>\nstream\n" + data + b"\nendstream"

    resources = b"/Font << /F1 5 0 R >> " + extra_resources
    xobjects = []
    if pixels is not None:
        xobjects.append(b"/Im 6 0 R")
    first_form = 6 + int(pixels is not None)
    if forms:
        xobjects.append(b"/Form1 %d 0 R" % first_form)
    if xobjects:
        resources += b" /XObject << " + b" ".join(xobjects) + b" >>"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Contents 4 0 R " % size
        + b"/Resources << " + resources + b" >> >>",
        stream(commands),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    if pixels is not None:
        objects.append(stream(zlib.compress(pixels),
                              b"/Type /XObject /Subtype /Image /Width %d /Height %d " % size
                              + b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode "))
    for index, body in enumerate(forms):
        nested = (b"/XObject << /Form%d %d 0 R >>" % (index + 2, first_form + index + 1)
                  if index + 1 < len(forms) else b"")
        objects.append(stream(body, b"/Type /XObject /Subtype /Form /BBox [0 0 %d %d] " % size
                              + b"/Resources << " + nested + b" >> "))
    return pdf_objects(objects)


def pdf_objects(objects):
    pdf = io.BytesIO()
    pdf.write(b"%PDF-1.4\n")
    offsets = []
    for index, body in enumerate(objects, 1):
        offsets.append(pdf.tell())
        pdf.write(b"%d 0 obj\n" % index + body + b"\nendobj\n")
    xref = pdf.tell()
    count = len(objects) + 1
    pdf.write(b"xref\n0 %d\n0000000000 65535 f \n" % count)
    for offset in offsets:
        pdf.write(b"%010d 00000 n \n" % offset)
    pdf.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (count, xref))
    pdf.seek(0)
    return pdf


class InputTests(unittest.TestCase):
    def test_long_screenshot_with_truncated_spans_blocks_export(self):
        import ocr_preview

        def row(text, y):
            return (((12, y), (108, y), (108, y + 24), (12, y + 24)), text, .99)

        with Image.new("RGB", (128, 1700), "white") as image:
            png = io.BytesIO()
            image.save(png, "PNG")
        with patch.object(ocr_preview, "MAX_SPANS", 1), patch.object(ocr_preview, "create_engine") as engine:
            engine.return_value.side_effect = [([row("First line", 40)], None),
                                               ([row("Last line", 150)], None)]
            result = markdown.screenshot_markdown(png.getvalue())
        self.assertEqual(engine.return_value.call_count, 2)
        self.assertEqual(result["markdown"], "First line\n")
        self.assertFalse(result["complete"])
        self.assertTrue(any("截断" in error for error in result["blocking"]))

    def test_native_pdf_markdown_keeps_six_point_reference(self):
        import worker

        commands = (b"BT /F1 44 Tf 90 1680 Td (CHEMISTRY REPORT) Tj ET\n"
                    b"BT /F1 6 Tf 90 1520 Td (Sample ID: REF-6) Tj ET")
        result = {"want_markdown": True}
        with patch.object(worker, "apply_ocr") as ocr:
            worker.render_pdf(pdf_page(commands, (1200, 1800)), 0, result)
        ocr.assert_not_called()
        self.assertIn("Sample ID: REF-6", result["markdown"])
        self.assertTrue(result["markdown_complete"])

    def test_pdf_hollow_border_keeps_native_small_text(self):
        import worker

        title = b"BT /F1 44 Tf 90 1680 Td (CHEMISTRY REPORT) Tj ET\n"
        note = b"BT /F1 6 Tf 90 1520 Td (Sample ID: REF-6) Tj ET\n"
        border = b"0 0 0 rg 75 1490 200 55 re 80 1505 190 34 re f*"
        result = {"want_markdown": True}
        with patch.object(worker, "apply_ocr") as ocr:
            worker.render_pdf(pdf_page(title + note + border, (1200, 1800)), 0, result)
        ocr.assert_not_called()
        self.assertIn("Sample ID: REF-6", result["markdown"])
        self.assertTrue(result["markdown_complete"])

    def test_pdf_neutral_multiply_paint_keeps_native_small_text(self):
        import worker

        text = (b"BT /F1 44 Tf 90 1680 Td (CHEMISTRY REPORT) Tj ET\n"
                b"BT /F1 6 Tf 90 1520 Td (Sample ID: REF-6) Tj ET\n")
        white_multiply = b"q /Blend gs 1 1 1 rg 75 1510 200 32 re f Q"
        resources = b"/ExtGState << /Blend << /BM /Multiply >> >>"
        baseline, result = {"want_markdown": True}, {"want_markdown": True}
        with patch.object(worker, "apply_ocr") as ocr:
            worker.render_pdf(pdf_page(text, (1200, 1800)), 0, baseline)
            worker.render_pdf(pdf_page(text + white_multiply, (1200, 1800),
                                       extra_resources=resources), 0, result)
        ocr.assert_not_called()
        self.assertEqual(result["preview"], baseline["preview"])
        self.assertEqual(result["markdown"], baseline["markdown"])
        self.assertIn("Sample ID: REF-6", result["markdown"])
        self.assertTrue(result["markdown_complete"])

    def test_pdf_nested_form_cover_is_applied_at_translated_position(self):
        import worker

        # Together the page and Form translations move the white rectangle to (20, 48).
        commands = (b"BT /F1 44 Tf 30 65 Td (Fe2+) Tj ET\n"
                    b"q 1 0 0 1 10 15 cm /Form1 Do Q\n"
                    b"0 0 0 rg BT /F1 44 Tf 30 65 Td (Fe3+) Tj ET\n"
                    b"BT /F1 6 Tf 30 14 Td (REF-6) Tj ET")
        forms = (b"q 1 0 0 1 10 33 cm /Form2 Do Q", b"1 1 1 rg 0 0 150 60 re f")
        result = {"want_markdown": True}
        worker.render_pdf(pdf_page(commands, (440, 150), forms=forms), 0, result)
        self.assertIn(r"$\mathrm{Fe}^{3+}$", result["markdown"])
        self.assertNotIn("23+", result["markdown"])
        self.assertEqual(result["markdown"].count("REF-6"), 1)
        self.assertTrue(result["markdown_complete"])

    def test_pdf_same_color_cover_never_exports_covered_text(self):
        import worker

        # The Type 3 glyphs are solid black rectangles. Covering them with black
        # leaves the pixels at the glyph coordinates unchanged.
        commands = (b"0 0 0 rg BT /F1 40 Tf 60 75 Td (SECRET) Tj ET\n"
                    b"0 0 0 rg 60 75 120 20 re f")
        glyph = b"500 0 0 0 500 500 d1\n0 0 500 500 re f"
        objects = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 450 220] /Contents 4 0 R "
            b"/Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(commands) + commands + b"\nendstream",
            b"<< /Type /Font /Subtype /Type3 /Name /F1 /FontBBox [0 0 500 500] "
            b"/FontMatrix [0.001 0 0 0.001 0 0] /CharProcs << /C 6 0 R /E 6 0 R /R 6 0 R /S 6 0 R /T 6 0 R >> "
            b"/Encoding << /Type /Encoding /Differences [67 /C 69 /E 82 /R /S /T] >> "
            b"/FirstChar 67 /LastChar 84 /Widths [" + b"500 " * 18 + b"] /Resources << >> >>",
            b"<< /Length %d >>\nstream\n" % len(glyph) + glyph + b"\nendstream",
        ]
        result = {"want_markdown": True}
        worker.render_pdf(pdf_objects(objects), 0, result)
        self.assertEqual(result["page_text"], "SECRET")
        self.assertNotIn("SECRET", result["markdown"])
        self.assertFalse(result["markdown_complete"])

    def test_pdf_cover_does_not_export_white_text_invisible_without_it(self):
        from PIL import ImageDraw, ImageFont
        import worker

        font = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "seguisym.ttf"
        if not font.is_file():
            self.skipTest("Requires Segoe UI Symbol")
        with Image.new("RGB", (440, 150), "white") as image:
            draw = ImageDraw.Draw(image)
            for y in range(36, 100, 4):
                for x in range(15, 230, 4):
                    if (x // 4 + y // 4) % 2 == 0:
                        draw.rectangle((x, y, x + 3, y + 3), fill=(240, 240, 240))
            draw.text((30, 36), "PUBLIC", font=ImageFont.truetype(str(font), 44), fill="black")
            commands = (b"1 1 1 rg BT /F1 44 Tf 30 65 Td (SECRET) Tj ET\n"
                        b"q 440 0 0 150 0 0 cm /Im Do Q")
            pdf = pdf_page(commands, image.size, image.tobytes())
        result = {"want_markdown": True}
        worker.render_pdf(pdf, 0, result)
        self.assertEqual(result["page_text"], "SECRET")
        self.assertEqual(result["markdown"], "PUBLIC\n")
        self.assertTrue(result["markdown_complete"])

    def test_pdf_cover_only_removes_covered_glyphs_from_shared_text_object(self):
        from PIL import ImageDraw, ImageFont
        import worker

        font = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "seguisym.ttf"
        if not font.is_file():
            self.skipTest("Requires Segoe UI Symbol")
        with Image.new("RGB", (530, 150), "white") as image:
            draw = ImageDraw.Draw(image)
            for y in range(34, 100, 4):
                for x in range(182, 520, 4):
                    if (x // 4 + y // 4) % 2 == 0:
                        draw.rectangle((x, y, x + 3, y + 3), fill=(242, 242, 242))
            draw.text((287, 35), "PUBLIC", font=ImageFont.truetype(str(font), 44), fill="black")
            # KEEP is white on the black panel. SECRET is white on white behind the clipped image.
            commands = (b"0 0 0 rg 12 49 154 61 re f\n"
                        b"1 1 1 rg BT /F1 44 Tf 30 65 Td (KEEP             SECRET) Tj ET\n"
                        b"q 182 18 340 114 re W n 530 0 0 150 0 0 cm /Im Do Q")
            pdf = pdf_page(commands, image.size, image.tobytes())
        result = {"want_markdown": True}
        worker.render_pdf(pdf, 0, result)
        self.assertEqual(result["page_text"], "KEEP SECRET")
        self.assertEqual(result["markdown"], "![图示](figure-01.png)\n\nKEEP PUBLIC\n")
        self.assertTrue(result["markdown_complete"])

    def test_pdf_cover_keeps_visible_word_gap_after_hidden_glyphs(self):
        import worker

        # The white rectangle covers only the two x glyphs and leaves a visible word gap.
        commands = (b"BT /F1 44 Tf 30 65 Td (KEEPxxPUBLIC) Tj ET\n"
                    b"1 1 1 rg 146.5 50 45.784 65 re f")
        result = {"want_markdown": True}
        worker.render_pdf(pdf_page(commands, (530, 150)), 0, result)
        self.assertEqual(result["page_text"], "KEEPxxPUBLIC")
        self.assertEqual(result["markdown"], "KEEP PUBLIC\n")
        self.assertTrue(result["markdown_complete"])

    def test_pdf_cover_keeps_narrow_word_gap_after_hidden_glyph(self):
        import worker

        # The hidden i occupies the same narrow word gap as the adjusted space in the reference.
        commands = (b"BT /F1 44 Tf -8 Tw 30 65 Td [(KEEP) (i) 125.818 (PUBLIC)] TJ ET\n"
                    b"1 1 1 rg 149.696 49 5.072 67 re f")
        clean = b"BT /F1 44 Tf -8 Tw 30 65 Td (KEEP PUBLIC) Tj ET"
        result, reference = {"want_markdown": True}, {}
        worker.render_pdf(pdf_page(commands, (530, 150)), 0, result)
        worker.render_pdf(pdf_page(clean, (530, 150)), 0, reference)
        self.assertEqual(result["preview"], reference["preview"])
        self.assertEqual(result["markdown"], "KEEP PUBLIC\n")
        self.assertTrue(result["markdown_complete"])

    def test_pdf_cover_keeps_decimal_digits_together(self):
        import worker

        # The spacing adjustments keep the decimal point and digits in their original positions.
        commands = (b"BT /F1 44 Tf 30 65 Td [(12) 88 (i) 134 (.34)] TJ ET\n"
                    b"1 1 1 rg 77.3 51 5.2 63 re f")
        clean = b"BT /F1 44 Tf 30 65 Td (12.34) Tj ET"
        result, reference = {"want_markdown": True}, {}
        worker.render_pdf(pdf_page(commands, (530, 150)), 0, result)
        worker.render_pdf(pdf_page(clean, (530, 150)), 0, reference)
        self.assertEqual(result["preview"], reference["preview"])
        self.assertEqual(result["markdown"], "12.34\n")
        self.assertTrue(result["markdown_complete"])

    def test_pdf_cover_keeps_decimal_inside_display_formula(self):
        import worker

        commands = (b"BT /F1 44 Tf 30 65 Td [(C=2) 88 (i) 134 (.7)] TJ ET\n"
                    b"1 1 1 rg 110.3 51 5.2 63 re f")
        clean = b"BT /F1 44 Tf 30 65 Td (C=2.7) Tj ET"
        result, reference = {"want_markdown": True}, {}
        worker.render_pdf(pdf_page(commands, (530, 150)), 0, result)
        worker.render_pdf(pdf_page(clean, (530, 150)), 0, reference)
        self.assertEqual(result["preview"], reference["preview"])
        self.assertEqual(result["markdown"], "$$\nC=2.7\n$$\n")
        self.assertTrue(result["markdown_complete"])

    def test_pdf_cover_keeps_ellipsis_together(self):
        import worker

        # Cover the extra dot while keeping the three visible dots at their original positions.
        commands = (b"BT /F1 44 Tf 30 65 Td [(WAIT.) 139 (.) 139 (..)] TJ ET\n"
                    b"1 1 1 rg 149.670 63 5.300 8 re f")
        clean = b"BT /F1 44 Tf 30 65 Td (WAIT...) Tj ET"
        result, reference = {"want_markdown": True}, {}
        worker.render_pdf(pdf_page(commands, (530, 150)), 0, result)
        worker.render_pdf(pdf_page(clean, (530, 150)), 0, reference)
        self.assertEqual(result["preview"], reference["preview"])
        self.assertEqual(result["markdown"], "WAIT...\n")
        self.assertTrue(result["markdown_complete"])

    def test_pdf_cover_keeps_ellipsis_with_uniform_character_spacing(self):
        import worker

        # Tc adds two points of tracking to every glyph, including all three visible dots.
        commands = (b"BT /F1 44 Tf 2 Tc 30 65 Td [(WAIT.) 161.727273 (.) 161.727273 (..)] TJ ET\n"
                    b"1 1 1 rg 158.670 64.350 5.300 5.700 re f")
        clean = b"BT /F1 44 Tf 2 Tc 30 65 Td (WAIT...) Tj ET"
        result, reference = {"want_markdown": True}, {}
        worker.render_pdf(pdf_page(commands, (530, 150)), 0, result)
        worker.render_pdf(pdf_page(clean, (530, 150)), 0, reference)
        self.assertEqual(result["preview"], reference["preview"])
        self.assertEqual(result["markdown"], "WAIT...\n")
        self.assertTrue(result["markdown_complete"])

    def test_pdf_cover_keeps_space_before_leading_decimal_point(self):
        import worker

        commands = (b"BT /F1 44 Tf -8 Tw 30 65 Td [(1.) 90.90909 (.) 90.90909 (.5 mol)] TJ ET\n"
                    b"1 1 1 rg 66.250 63 5.300 8 re f")
        clean = b"BT /F1 44 Tf -8 Tw 30 65 Td (1. .5 mol) Tj ET"
        result, reference = {"want_markdown": True}, {}
        worker.render_pdf(pdf_page(commands, (530, 150)), 0, result)
        worker.render_pdf(pdf_page(clean, (530, 150)), 0, reference)
        self.assertEqual(result["preview"], reference["preview"])
        self.assertEqual(result["markdown"], "1. .5 mol\n")
        self.assertTrue(result["markdown_complete"])

    def test_pdf_cover_keeps_space_when_another_text_run_widens_period_spacing(self):
        import worker

        # Both text objects use the same font size, with independent character spacing.
        right = b"\n0 0 0 rg BT /F1 44 Tf 4 Tc 320 65 Td (END...) Tj ET"
        commands = (b"BT /F1 44 Tf -8 Tw 30 65 Td [(1.) 90.90909 (.) 90.90909 (.5 mol)] TJ ET\n"
                    b"1 1 1 rg 66.250 63 5.300 8 re f" + right)
        clean = b"BT /F1 44 Tf -8 Tw 30 65 Td (1. .5 mol) Tj ET" + right
        result, reference = {"want_markdown": True}, {}
        worker.render_pdf(pdf_page(commands, (540, 180)), 0, result)
        worker.render_pdf(pdf_page(clean, (540, 180)), 0, reference)
        self.assertEqual(result["preview"], reference["preview"])
        self.assertEqual(result["markdown"], "1. .5 mol END...\n")
        self.assertTrue(result["markdown_complete"])

    def test_pdf_cover_keeps_space_before_separate_ellipsis(self):
        import worker

        commands = (b"BT /F1 44 Tf -8 Tw 30 65 Td [(READY.) 90.90909 (.) 90.90909 (...)] TJ ET\n"
                    b"1 1 1 rg 193.366 63 5.300 8 re f")
        clean = b"BT /F1 44 Tf -8 Tw 30 65 Td (READY. ...) Tj ET"
        result, reference = {"want_markdown": True}, {}
        worker.render_pdf(pdf_page(commands, (530, 150)), 0, result)
        worker.render_pdf(pdf_page(clean, (530, 150)), 0, reference)
        self.assertEqual(result["preview"], reference["preview"])
        self.assertEqual(result["markdown"], "READY. ...\n")
        self.assertTrue(result["markdown_complete"])

    def test_pdf_cover_does_not_export_identically_shaped_old_glyphs(self):
        import worker

        # The distinct encodings deliberately paint identical rectangular Type 3 glyphs.
        commands = (b"BT /F1 40 Tf 60 75 Td (SECRET) Tj ET\n"
                    b"1 1 1 rg 52 50 170 67 re f\n"
                    b"0 0 0 rg BT /F1 40 Tf 60 75 Td (PUBLIC) Tj ET")
        glyph = b"500 0 0 0 500 500 d1\n0 0 500 500 re f"
        letters = b"BCEILPRSTU"
        char_procs = b" ".join(b"/%c 6 0 R" % letter for letter in letters)
        encoding = b" ".join(b"%d /%c" % (letter, letter) for letter in letters)
        objects = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 450 220] /Contents 4 0 R "
            b"/Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(commands) + commands + b"\nendstream",
            b"<< /Type /Font /Subtype /Type3 /Name /F1 /FontBBox [0 0 500 500] "
            b"/FontMatrix [0.001 0 0 0.001 0 0] /CharProcs << " + char_procs + b" >> "
            b"/Encoding << /Type /Encoding /Differences [" + encoding + b"] >> "
            b"/FirstChar 65 /LastChar 90 /Widths [" + b"500 " * 26 + b"] /Resources << >> >>",
            b"<< /Length %d >>\nstream\n" % len(glyph) + glyph + b"\nendstream",
        ]
        result = {"want_markdown": True}
        worker.render_pdf(pdf_objects(objects), 0, result)
        self.assertEqual(result["page_text"], "SECRET PUBLIC")
        self.assertEqual(result["markdown"], "PUBLIC\n")

    def test_pdf_markdown_rechecks_text_covered_by_later_paint(self):
        import worker

        covered = (b"BT /F1 44 Tf 30 65 Td (Fe2+) Tj ET\n"
                   b"1 1 1 rg 20 48 150 60 re f\n"
                   b"0 0 0 rg BT /F1 44 Tf 30 65 Td (Fe3+) Tj ET")
        white_ink = (b"1 1 1 rg BT /F1 36 Tf 30 100 Td (Fe2+) Tj ET\n"
                     b"0 0 0 rg BT /F1 36 Tf 30 45 Td (Fe3+) Tj ET")
        for commands in (covered, white_ink):
            with self.subTest(commands=commands):
                result = {"want_markdown": True}
                worker.render_pdf(pdf_page(commands, (440, 150)), 0, result)
                self.assertEqual(result["markdown"], r"$\mathrm{Fe}^{3+}$" + "\n")
                self.assertTrue(result["markdown_complete"])

        mixed = {"want_markdown": True}
        worker.render_pdf(pdf_page(covered + b"\nBT /F1 6 Tf 30 14 Td (REF-6) Tj ET", (440, 150)), 0, mixed)
        self.assertIn(r"$\mathrm{Fe}^{3+}$", mixed["markdown"])
        self.assertEqual(mixed["markdown"].count("REF-6"), 1)
        self.assertTrue(mixed["markdown_complete"])

    def test_pdf_markdown_does_not_keep_text_beneath_opaque_image(self):
        from PIL import ImageDraw, ImageFont
        import worker

        font_path = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "seguisym.ttf"
        if not font_path.is_file():
            self.skipTest("Requires Segoe UI Symbol")
        with Image.new("RGB", (440, 150), "white") as image:
            ImageDraw.Draw(image).text((30, 36), "Fe³⁺", font=ImageFont.truetype(str(font_path), 44), fill="black")
            commands = b"BT /F1 44 Tf 30 65 Td (Fe2+) Tj ET\nq 440 0 0 150 0 0 cm /Im Do Q"
            pdf = pdf_page(commands, image.size, image.tobytes())
        result = {"want_markdown": True}
        worker.render_pdf(pdf, 0, result)
        self.assertEqual(result["markdown"], r"$\mathrm{Fe}^{3+}$" + "\n")
        self.assertTrue(result["markdown_complete"])

    def test_pdf_markdown_uses_visible_page_instead_of_hidden_charge(self):
        from PIL import ImageDraw, ImageFont
        import worker

        font_path = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "seguisym.ttf"
        if not font_path.is_file():
            self.skipTest("Requires Segoe UI Symbol")
        with Image.new("RGB", (440, 150), "white") as image:
            ImageDraw.Draw(image).text((30, 36), "Fe³⁺", font=ImageFont.truetype(str(font_path), 44), fill="black")
            pixels = image.tobytes()
        # Paint a scanned image and add an invisible (render mode 3), wrong OCR layer.
        commands = b"q 440 0 0 150 0 0 cm /Im Do Q\nBT /F1 44 Tf 3 Tr 30 65 Td (Fe2+) Tj ET"
        result = {"want_markdown": True}
        worker.render_pdf(pdf_page(commands, (440, 150), pixels), 0, result)
        self.assertEqual(result["page_text"], "Fe2+")
        self.assertEqual(result["markdown"], r"$\mathrm{Fe}^{3+}$" + "\n")
        self.assertTrue(result["markdown_complete"])

        # A mixed page must keep its painted native note and still replace the hidden charge.
        mixed = {"want_markdown": True}
        note = b"\nBT /F1 6 Tf 0 Tr 30 14 Td (REF-6) Tj ET"
        worker.render_pdf(pdf_page(commands + note, (440, 150), pixels), 0, mixed)
        self.assertIn(r"$\mathrm{Fe}^{3+}$", mixed["markdown"])
        self.assertNotIn("Fe2+", mixed["markdown"])
        self.assertEqual(mixed["markdown"].count("REF-6"), 1)
        self.assertTrue(mixed["markdown_complete"])


class ValidationTests(unittest.TestCase):
    def test_ch12_checks_braces_only_inside_formulas(self):
        self.assertEqual(markdown.validate(r"离子为 $\mathrm{Fe}^{3+}$。"), [])
        self.assertTrue(markdown.validate(r"离子为 $\mathrm{Fe}^{3+$。"))
        self.assertTrue(markdown.validate("$$\n" + r"\mathrm{Fe}^{3+" + "\n$$"))
        self.assertTrue(markdown.validate("$x}{$"))
        self.assertEqual(markdown.validate(r"正文 { 中的字面括号。 $\left\{x^{2}\right\}$"), [])

    def test_unclosed_formula_blocks_output(self):
        self.assertIn("公式块 $$ 未闭合。", markdown.validate("$$\nx = 1\n"))

    def test_unclosed_inline_formula_blocks_output(self):
        self.assertIn("行内公式 $ 未闭合。", markdown.validate("正文 $x = 1"))

    def test_unbalanced_table_tags_block_output(self):
        self.assertIn("表格标签 <table> 与 </table> 数量不一致。",
                      markdown.validate("<table>\n<tr><td>a</td></tr>"))

    def test_ragged_table_blocks_output(self):
        source = "<table>\n  <tr><td>a</td><td>b</td></tr>\n  <tr><td>c</td></tr>\n</table>\n"
        self.assertIn("表格各行的列数不一致。", markdown.validate(source))

    def test_colspan_counts_as_columns(self):
        source = ('<table>\n  <tr><td colspan="2">a</td></tr>\n'
                  '  <tr><td>b</td><td>c</td></tr>\n</table>\n')
        self.assertEqual(markdown.validate(source), [])

    def test_figure_numbering_gap_blocks_output(self):
        self.assertIn("插图编号不连续。", markdown.validate("![图示](figure-02.png)\n"))

    def test_empty_page_reports_no_content(self):
        result = compose([])
        self.assertFalse(result["complete"])
        self.assertIn("没有可输出的内容。", result["blocking"])
        self.assertEqual(result["markdown"], "")

    def test_unclear_area_is_marked(self):
        with Image.new("L", (WIDTH, HEIGHT), 255) as image:
            for x in range(50, 250):
                for y in range(100, 118):
                    image.putpixel((x, y), 0)
            result = markdown.build(image, [span("已知文字", .06, .10, .02, .018)], [])
        self.assertIn("[辨认不清]", result["markdown"])
        self.assertTrue(any("辨认不清" in problem for problem in result["problems"]))
        self.assertTrue(result["complete"])

    def test_unclear_scan_respects_known_text_in_other_lines(self):
        from PIL import ImageDraw

        body = span("Body text", .08, .110, .07, .024)
        citation = span("[58]", .155, .095, .025, .022)
        with Image.new("L", (WIDTH, HEIGHT), 255) as image:
            draw = ImageDraw.Draw(image)
            draw.rectangle((83, 111, 145, 132), fill=0)
            draw.rectangle((156, 97, 176, 115), fill=0)
            result = compose([body, citation], image=image)
        self.assertIn("Body text", result["markdown"])
        self.assertIn("[58]", result["markdown"])
        self.assertEqual(result["unclear"], 0)

    def test_unclear_scan_ignores_graphics_and_fraction_rules(self):
        from PIL import ImageDraw

        known = [span("Known label", .08, .10, .10, .024)]
        graphics = {
            "arrow": [(188, 111), (216, 111)],
            "graph": [(184, 88), (190, 108), (214, 113), (226, 122), (233, 148)],
            "fraction": [(189, 109), (225, 109)],
        }
        for name, points in graphics.items():
            with self.subTest(graphic=name), Image.new("L", (WIDTH, HEIGHT), 255) as image:
                draw = ImageDraw.Draw(image)
                draw.line(points, fill=0, width=2)
                if name == "arrow":
                    draw.polygon([(216, 107), (227, 112), (216, 117)], fill=0)
                result = compose(known, image=image)
                self.assertEqual(result["markdown"], "Known label\n")

    def test_unclear_scan_marks_missing_digits_next_to_graphics(self):
        from PIL import ImageDraw, ImageFont

        with Image.new("L", (WIDTH, HEIGHT), 255) as image:
            draw = ImageDraw.Draw(image)
            draw.line([(188, 77), (188, 153)], fill=0, width=2)
            draw.text((195, 99), "50", fill=0, font=ImageFont.load_default(size=22))
            result = compose([span("Known label", .08, .10, .10, .024)], image=image)
        self.assertEqual(result["markdown"], "Known label [辨认不清]\n")

    def test_unclear_scan_keeps_a_missing_equation_number_dash(self):
        from PIL import ImageDraw

        recognized = [span("(2", .08, .10, .022, .016), span("58)", .125, .10, .028, .016, " ")]
        with Image.new("L", (WIDTH, HEIGHT), 255) as image:
            ImageDraw.Draw(image).line([(107, 108), (120, 108)], fill=0, width=1)
            result = compose(recognized, image=image)
        self.assertEqual(result["markdown"], "(2 58) [辨认不清]\n")

    def draw_text_span(self, draw, text, position, size, bold=False):
        from PIL import ImageFont

        font = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / ("arialbd.ttf" if bold else "arial.ttf")
        if not font.is_file():
            self.skipTest("Requires Arial")
        face = ImageFont.truetype(str(font), size)
        draw.text(position, text, font=face, fill=0)
        left, top, right, bottom = draw.textbbox(position, text, font=face)
        return span(text, left / WIDTH, top / HEIGHT, (right - left) / WIDTH, (bottom - top) / HEIGHT, " ")

    def test_unclear_scan_uses_title_height_for_missing_large_digit(self):
        from PIL import ImageDraw

        with Image.new("L", (WIDTH, HEIGHT), 255) as image:
            draw = ImageDraw.Draw(image)
            recognized = [self.draw_text_span(draw, "AMOUNT", (45, 64), 62),
                          self.draw_text_span(draw, "mol", (416, 64), 62)]
            self.draw_text_span(draw, "8", (370, 61), 72, bold=True)
            for i in range(1, 4):
                recognized.append(self.draw_text_span(draw, f"Body line {i}", (53, 191 + i * 27), 20))
            result = compose(recognized, image=image)
        self.assertIn("AMOUNT mol [辨认不清]", result["markdown"])
        self.assertEqual(result["unclear"], 1)

    def test_unclear_scan_keeps_missing_digits_touching_an_axis(self):
        from PIL import ImageDraw

        with Image.new("L", (WIDTH, HEIGHT), 255) as image:
            draw = ImageDraw.Draw(image)
            recognized = [self.draw_text_span(draw, "Value", (80, 93), 31),
                          self.draw_text_span(draw, "mol", (237, 93), 31)]
            digits = self.draw_text_span(draw, "50", (197, 93), 31)
            top = round(digits["box"][1] * HEIGHT)
            draw.line([(196, top), (288, top), (288, 63)], fill=0, width=2)
            result = compose(recognized, image=image)
            self.assertEqual(result["markdown"], "Value mol [辨认不清]\n")
            draw.rectangle((196, top + 2, 231, 124), fill=255)
            result = compose(recognized, image=image)
        self.assertEqual(result["markdown"], "Value mol\n")


class CommandLineTests(unittest.TestCase):
    def test_blocks_request_matches_csharp_contract(self):
        request = {"width": WIDTH, "height": HEIGHT,
                   "spans": line([("命令行请求", .05)], .10)}
        result = markdown.from_blocks(request)
        for key in ("markdown", "problems", "blocking", "complete", "figures", "tables", "unclear"):
            self.assertIn(key, result)
        self.assertIn("命令行请求", result["markdown"])


if __name__ == "__main__":
    unittest.main()
