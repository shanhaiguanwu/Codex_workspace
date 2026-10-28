"""Office preview fixtures; run with the bundled document Python runtime."""
from pathlib import Path
import subprocess
import sys
import tempfile
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from office_preview import find_office, write_profile
from PIL import Image, ImageDraw
from docx import Document
from docx.shared import Inches, RGBColor
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.chart import BarChart, Reference
from pptx import Presentation
from pptx.util import Inches as SlideInches, Pt
from pptx.dml.color import RGBColor as SlideColor

out = ROOT / "Assets/test-fixtures/office"
out.mkdir(parents=True, exist_ok=True)
image = Image.new("RGB", (600, 260), "#eef3fc")
draw = ImageDraw.Draw(image)
draw.rectangle((40, 100, 170, 220), fill="#2563eb")
draw.rectangle((235, 50, 365, 220), fill="#e84b42")
draw.rectangle((430, 125, 560, 220), fill="#22a46f")
image.save(out / "figure.png")

doc = Document()
doc.sections[0].header.paragraphs[0].text = "FileLens | Layout & image preview"
doc.add_heading("季度报告 · 排版验证", 0)
p = doc.add_paragraph("保留标题、表格、图片与分页。 ")
run = p.add_run("重点内容"); run.bold = True; run.font.color.rgb = RGBColor(37, 99, 235)
doc.add_picture(str(out / "figure.png"), width=Inches(5.2))
table = doc.add_table(rows=1, cols=3); table.style = "Table Grid"
for cell, value in zip(table.rows[0].cells, ["项目", "计划", "实际"]): cell.text = value
for values in [("设计", "80", "92"), ("验证", "60", "75")]:
 for cell, value in zip(table.add_row().cells, values): cell.text = value
doc.add_page_break(); doc.add_heading("第二页 · 分页验证", 1)
doc.add_paragraph("第二页正文用于检查分页和原有段落结构。")
doc.save(out / "layout.docx")

book = Workbook(); sheet = book.active; sheet.title = "季度数据"
for row in [("项目", "计划", "实际"), ("设计", 80, 92), ("验证", 60, 75), ("发布", 40, 65)]: sheet.append(row)
for cell in sheet[1]: cell.font = Font(bold=True, color="FFFFFF"); cell.fill = PatternFill("solid", fgColor="2563EB")
for name in ("A", "B", "C"): sheet.column_dimensions[name].width = 20
sheet["B6"] = "=SUM(B2:B4)"; sheet["C6"] = "=SUM(C2:C4)"; sheet["A6"] = "合计"
chart = BarChart(); chart.title = "计划与实际"; chart.add_data(Reference(sheet,min_col=2,max_col=3,min_row=1,max_row=4),titles_from_data=True); chart.set_categories(Reference(sheet,min_col=1,min_row=2,max_row=4)); sheet.add_chart(chart,"A9")
sheet.print_area = "A1:J25"; sheet.page_setup.orientation = "landscape"; sheet.page_setup.fitToWidth = 1; sheet.page_setup.fitToHeight = 1; sheet.sheet_properties.pageSetUpPr.fitToPage = True
second = book.create_sheet("说明"); second["A1"] = "第二个工作表"; second["A3"] = "多个工作表按打印分页预览"; second.column_dimensions["A"].width=65; second.print_area="A1:D10"
book.save(out / "workbook.xlsx")

slides = Presentation(); slides.slide_width=SlideInches(13.333); slides.slide_height=SlideInches(7.5)
for number, title in enumerate(("项目概览 · PPT 预览", "第二页 · 图片与文字"), 1):
 slide = slides.slides.add_slide(slides.slide_layouts[6])
 text = slide.shapes.add_textbox(SlideInches(.65),SlideInches(.45),SlideInches(12),SlideInches(.9)).text_frame
 text.text=title; text.paragraphs[0].font.size=Pt(32); text.paragraphs[0].font.bold=True; text.paragraphs[0].font.color.rgb=SlideColor(37,99,235)
 slide.shapes.add_picture(str(out/"figure.png"),SlideInches(.7),SlideInches(2),width=SlideInches(7.5))
 body=slide.shapes.add_textbox(SlideInches(9),SlideInches(2.3),SlideInches(3.5),SlideInches(3)).text_frame
 body.text="保留图片\n保留页面比例\n保留文字位置\nSlide "+str(number)
 for p in body.paragraphs: p.font.size=Pt(24)
slides.save(out / "slides.pptx")

for source, extension in (("layout.docx","doc"),("workbook.xlsx","xls"),("slides.pptx","ppt")):
 with tempfile.TemporaryDirectory(prefix="FileLens-fixture-") as job:
  profile=Path(job)/"profile"; write_profile(profile)
  result=subprocess.run([str(find_office()), "-env:UserInstallation="+profile.as_uri(),"--headless","--nologo","--norestore","--convert-to",extension,"--outdir",str(out),str(out/source)],capture_output=True,timeout=60,creationflags=subprocess.CREATE_NO_WINDOW)
  target=out/(Path(source).stem+"."+extension)
  if result.returncode or not target.is_file(): raise RuntimeError("Legacy fixture conversion failed: "+source+" "+str(result.stderr))
  print("Generated", target.name, flush=True)
print("Office fixtures ready", flush=True)
