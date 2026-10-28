import os, sys
sys.path.insert(0, os.getcwd())
from test_formats import make_docx
from PIL import Image
make_docx("Assets/test-fixtures/中文预览.docx")
Image.new("RGB", (96, 64), "blue").save("Assets/test-fixtures/sample.png")
print("UI preview fixtures created")

import pypdfium2 as pdfium
doc = pdfium.PdfDocument.new()
doc.new_page(200,300).close()
doc.new_page(300,200).close()
doc.save("Assets/test-fixtures/two-pages.pdf")
doc.close()
