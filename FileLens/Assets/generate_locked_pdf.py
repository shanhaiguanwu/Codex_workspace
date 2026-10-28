from pypdf import PdfWriter
writer = PdfWriter()
writer.add_blank_page(width=200, height=300)
writer.encrypt("user", owner_password="owner", algorithm="RC4-128")
writer.write("Assets/test-fixtures/locked.pdf")
print("Encrypted PDF fixture created")
