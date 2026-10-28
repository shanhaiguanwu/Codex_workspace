from pathlib import Path
import unittest
from unittest.mock import patch
import worker
ROOT=Path(__file__).parent/"Assets/test-fixtures"
class ReflowTests(unittest.TestCase):
 def test_failed_reconstruction_preserves_original_page_and_copy_text(self):
  with patch("reflow_preview.build_blocks",side_effect=ValueError("broken layout")):
   result=worker.run({"path":str(ROOT/"office/responsive.docx")})
  self.assertTrue(result["preview"])
  self.assertIn("这是默认预览中的正文",result["page_text"])
  self.assertIn("reflow_message",result)
  self.assertNotIn("reflow_blocks",result)
 def test_default_page_has_paragraphs_images_and_real_table(self):
  result=worker.run({"path":str(ROOT/"office/responsive.docx")})
  blocks=result["reflow_blocks"]
  kinds=[b["kind"] for b in blocks]
  self.assertIn("image",kinds)
  self.assertIn("table",kinds)
  paragraphs=[b["text"] for b in blocks if b["kind"]=="paragraph"]
  self.assertTrue(any("这是默认预览中的正文" in text and len(text)>80 for text in paragraphs),paragraphs)
  rows=[r for b in blocks if b["kind"]=="table" for r in b["rows"]]
  self.assertTrue(any("25" in row and "已经完成" in row for row in rows),rows)
 def test_excel_chart_is_kept_beside_aligned_data(self):
  blocks=worker.run({"path":str(ROOT/"office/workbook.xlsx")})["reflow_blocks"]
  self.assertTrue(any(b["kind"]=="table" for b in blocks))
  self.assertTrue(any(b["kind"]=="image" for b in blocks))
 def test_image_and_scanned_pdf_are_reflowable_without_switching(self):
  for name in ("ocr/中文图片.png","ocr/扫描文件.pdf"):
   with self.subTest(file=name):
    blocks=worker.run({"path":str(ROOT/name)})["reflow_blocks"]
    text="".join(b.get("text","") for b in blocks)
    self.assertIn("中文内容可以选择复制",text)
    self.assertIn("12345",text)
if __name__=="__main__":unittest.main()
