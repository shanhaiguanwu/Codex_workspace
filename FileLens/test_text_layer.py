import base64
import io
from pathlib import Path
import tempfile
import unittest
from PIL import Image
import pypdfium2 as pdfium
import office_preview
import worker

ROOT = Path(__file__).parent

class TextLayerTests(unittest.TestCase):
    def test_word_table_borders_attach_distinct_cells_to_text(self):
        source = ROOT/"Assets/test-fixtures/office/layout.docx"
        result = worker.run({"path": str(source)})
        cells = {}
        for span in result["text_spans"]:
            if "cell" in span:
                cells.setdefault(tuple(span["cell"]), []).append(span["text"])
        self.assertCountEqual(["".join(chars) for chars in cells.values()],
                              ["项目", "计划", "实际", "设计", "80", "92", "验证", "60", "75"])

    def check_boxes(self, result):
        spans = result["text_spans"]
        self.assertTrue(spans)
        self.assertLessEqual(len(spans), 20000)
        with Image.open(io.BytesIO(base64.b64decode(result["preview"]))) as image:
            gray = image.convert("L")
            checks = 0
            for span in spans[:100]:
                x,y,w,h=span["box"]
                self.assertGreater(w,0); self.assertGreater(h,0)
                self.assertGreaterEqual(x,0); self.assertGreaterEqual(y,0)
                self.assertLessEqual(x+w,1.000001); self.assertLessEqual(y+h,1.000001)
                region=gray.crop((max(0,int(x*gray.width)-1),max(0,int(y*gray.height)-1),min(gray.width,int((x+w)*gray.width)+2),min(gray.height,int((y+h)*gray.height)+2)))
                if region.getextrema()[0]<180: checks+=1
            self.assertGreater(checks, len(spans[:100])*.8, "Text boxes must overlap actual rendered ink")
    def test_ocr_character_boxes_preserve_partial_selection_and_spaces(self):
        result=worker.run({"path":str(ROOT/"Assets/test-fixtures/ocr/中文图片.png")})
        self.check_boxes(result)
        spans=result["text_spans"]
        first=[s for s in spans if s["line"]==0]
        self.assertEqual("".join(s["text"] for s in first[1:4]), "片文字")
        lines={}
        for span in spans:
            lines.setdefault(span["line"],[]).append(span)
        restored="\n".join("".join((s["before"] if i else "")+s["text"] for i,s in enumerate(line)) for line in lines.values())
        self.assertEqual(restored,result["page_text"])
    def test_native_pdf_boxes_follow_rotation_and_crop(self):
        with (ROOT/"Assets/test-fixtures/office/layout.docx").open("rb") as source:
            pdf=office_preview.convert_office(source,"docx")
        self.check_boxes(worker.run({"path":str(pdf)}))
        with tempfile.TemporaryDirectory() as directory:
            for rotation in (90,180,270):
                with self.subTest(rotation=rotation), pdfium.PdfDocument(pdf) as doc:
                    page=doc[0]
                    page.set_rotation(rotation)
                    page.close()
                    target=Path(directory)/(str(rotation)+".pdf")
                    doc.save(target)
                    self.check_boxes(worker.run({"path":str(target)}))
            with pdfium.PdfDocument(pdf) as doc:
                page=doc[0]
                width,height=page.get_size()
                page.set_cropbox(60,100,width-40,height-40)
                page.close()
                target=Path(directory)/"cropped.pdf"
                doc.save(target)
                self.check_boxes(worker.run({"path":str(target)}))
    def test_scanned_page_boxes_do_not_reuse_previous_page(self):
        source=ROOT/"Assets/test-fixtures/ocr/扫描文件.pdf"
        first=worker.run({"path":str(source),"page":0})
        second=worker.run({"path":str(source),"page":1})
        self.check_boxes(first); self.check_boxes(second)
        text="".join(s["text"] for s in second["text_spans"])
        self.assertIn("67890",text)
        self.assertNotIn("12345",text)

if __name__ == "__main__": unittest.main()
