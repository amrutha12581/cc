"""Regenerate harmless sample workbooks and roster documents."""
from pathlib import Path

from docx import Document
from openpyxl import Workbook

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SAMPLES = DATA / "samples"
SAMPLES.mkdir(parents=True, exist_ok=True)

students = [(f"1CC26IS{i:03d}", f"Sample Student {i:02d}") for i in range(1, 11)]
teachers = [(f"T{i:03d}", name) for i, name in enumerate(("Asha Rao", "Bharat Kumar", "Charu Nair", "Deepak Shah", "Esha Menon"), 1)]

book = Workbook()
readme = book.active
readme.title = "READ ME"
readme.append(["Sample data only. Replace with college-approved data before real use."])
settings = book.create_sheet("Settings")
settings.append(["Key", "Value"])
settings.append(["department_code", "SAMPLE"])
settings.append(["department_name", "Sample Department"])
for title, header, rows in (("Students", ["USN", "Name"], students), ("Teachers", ["PNO", "Name"], teachers)):
    sheet = book.create_sheet(title)
    sheet.append(header)
    for row in rows:
        sheet.append(row)
roles = book.create_sheet("Roles")
roles.append(["PNO", "Name", "Role"])
roles.append(["T001", "Asha Rao", "HOD"])
roles.append(["T002", "Bharat Kumar", "PROCTOR"])
roles.append(["T003", "Charu Nair", "PROCTOR"])
roles.append(["T004", "Deepak Shah", "PRINCIPAL"])
for sheet in book.worksheets:
    sheet.freeze_panes = "A2"
book.save(DATA / "sample_college_data.xlsx")

for filename, header, rows in (("sample_students.docx", ("USN", "Name"), students), ("sample_teachers.docx", ("PNO", "Name"), teachers)):
    document = Document()
    table = document.add_table(rows=1, cols=2)
    table.style = "Table Grid"
    for cell, value in zip(table.rows[0].cells, header):
        cell.text = value
    for row in rows:
        for cell, value in zip(table.add_row().cells, row):
            cell.text = value
    document.save(DATA / filename)

(SAMPLES / "broken_students.csv").write_text("Registration,Full name\n,\n1.234E+08,Missing Id\n", encoding="utf-8")
invalid_doc = Document()
invalid_doc.add_paragraph("There is no table or roster in this document.")
invalid_doc.save(SAMPLES / "broken_teachers.docx")
broken_book = Workbook()
sheet = broken_book.active
sheet.title = "Students"
sheet.append(["USN", "Name"])
sheet.append(["2.001E+09", "Unsafe scientific identifier"])
broken_book.save(SAMPLES / "broken_students.xlsx")
