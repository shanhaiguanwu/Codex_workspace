from pathlib import Path
from docx import Document
from docx.shared import Inches
out=Path(__file__).resolve().parent.parent/"Assets/test-fixtures/office"
doc=Document()
doc.add_heading("默认预览自动排版",0)
doc.add_paragraph("这是默认预览中的正文。窗口变窄时，这些文字应当自动换行并重新对齐，不需要进入文字视图。"*3)
doc.add_paragraph("图片与文字位于同一份内容预览里，复制选中的文字时不会把屏幕软换行写入原文。"*2)
doc.add_picture(str(out/"figure.png"),width=Inches(4.5))
table=doc.add_table(rows=1,cols=3);table.style="Table Grid"
for cell,text in zip(table.rows[0].cells,["名称","数量","状态"]):cell.text=text
for values in [("较长的项目名称", "25", "已经完成"),("另一个项目","7","正在处理")]:
 for cell,text in zip(table.add_row().cells,values):cell.text=text
doc.save(out/"responsive.docx")
print("Responsive original-page fixture created")
