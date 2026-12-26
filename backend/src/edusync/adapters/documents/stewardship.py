"""The sheets of the stewardship, Excel and PDF."""
from io import BytesIO
from decimal import Decimal
from xml.sax.saxutils import escape
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, TableStyle
from edusync.adapters.documents.letterhead import FitTable, footer_canvas, letterhead
from edusync.shared.infrastructure.xlsx_safety import neutralize_formulas


def workbook_bytes(title: str, headers: list[str], records: list[tuple]) -> bytes:
    book = Workbook()
    sheet = book.active
    sheet.title = title[:31]
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill(fill_type="solid", fgColor="17365D")
    for record in records:
        sheet.append([float(value) if isinstance(value, Decimal) else (value if value is not None else "") for value in record])
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for column in sheet.columns:
        letter = column[0].column_letter
        sheet.column_dimensions[letter].width = min(48, max(14, max(len(str(cell.value or "")) for cell in column) + 2))
    neutralize_formulas(book)
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def printable_table(title,headers,records,school=None):
 school=school or {'name':'École'}
 stream=BytesIO()
 document=SimpleDocTemplate(stream,pagesize=landscape(A4),leftMargin=24,rightMargin=24,topMargin=24,bottomMargin=38,title=title)
 styles=getSampleStyleSheet()
 cells=[[Paragraph(escape(str(v)),styles['BodyText']) for v in headers]]
 cells.extend([[Paragraph(escape(str(v) if v is not None else ''),styles['BodyText']) for v in record] for record in records])
 width=landscape(A4)[0]-48
 table=FitTable(cells,colWidths=[width/len(headers)]*len(headers),repeatRows=1)
 table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.lightgrey),('GRID',(0,0),(-1,-1),0.3,colors.grey),('VALIGN',(0,0),(-1,-1),'TOP')]))
 document.build([*letterhead(school,width,title),table],canvasmaker=footer_canvas(school,title))
 return stream.getvalue()
