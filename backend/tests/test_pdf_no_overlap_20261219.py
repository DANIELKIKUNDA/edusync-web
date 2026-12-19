"""No printed text runs over its neighbour (owner, 2026-12-19: « les PDF de suivi financier : il y a surcharge »)."""
from io import BytesIO

import pytest
from pypdf import PdfReader
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth

from edusync.modules.documents.application import letterhead as L

SCHOOL = {"name": "ECOLE ASDIE LA BONNE SEMENCE", "city": "Lubumbashi", "province": "Haut-Katanga"}
LONG = "IMP-2026-75AC2671"


def check(table):
    """Every plain cell is inside its column, once laid out."""
    for r, line in enumerate(table._cellvalues):
        for c, value in enumerate(line):
            if isinstance(value, str):
                style = table._cellStyles[r][c]; room = table._colWidths[c] - style.leftPadding - style.rightPadding
                for text in value.split("\n"):
                    assert stringWidth(text, style.fontname, style.fontsize) <= room + 0.2, (text, room)


@pytest.fixture
def laid_out(monkeypatch):
    seen = []; calc = L.FitTable._calc
    monkeypatch.setattr(L.FitTable, "_calc", lambda self, w, h: (calc(self, w, h), seen.append(self))[0])
    return seen


def followup(n=24, remaining="25", missing=("Novembre",)):
    from edusync.modules.finance_recovery.application.documents import followup_pdf
    rows = [{"matricule": LONG, "student_name": "BAKUTUKEBI BAKWELA PARPHINO", "remaining": remaining, "missing": list(missing), "status": "PARTIAL", "status_label": "Non payé"} for _ in range(n)]
    return followup_pdf(school=SCHOOL, year_label="2026-2027", data={"rows": rows, "class_label": "1re Primaire A", "title": "Frais mensuels — jusqu’à Novembre", "currency": "USD",
                        "counts": {"in_order": 12, "not_in_order": 24, "students": 36}, "remaining": "900", "rate": 65.7})


def test_followup_list_keeps_the_matricule_whole_and_in_its_column(laid_out):
    text = PdfReader(BytesIO(followup())).pages[0].extract_text()
    assert text.count(LONG) == 24 and laid_out                       # on one line, never cut
    for table in laid_out:
        check(table)
        assert abs(sum(table._colWidths) - (A4[0] - 48)) < 0.5       # the page width is kept
    assert "12,50" in PdfReader(BytesIO(followup(1, "12.50"))).pages[0].extract_text()


def test_footer_texts_never_meet(monkeypatch):
    from reportlab.pdfgen import canvas
    drawn = []
    c = canvas.Canvas(BytesIO(), pagesize=A4)
    monkeypatch.setattr(c, "drawString", lambda x, y, t: drawn.append((x, x + stringWidth(t, "Helvetica", 7))))
    monkeypatch.setattr(c, "drawRightString", lambda x, y, t: drawn.append((x - stringWidth(t, "Helvetica", 7), x)))
    for title in ("ÉLÈVES NON EN ORDRE — 1re Primaire A", "T" * 300):
        drawn.clear(); L.draw_footer(c, SCHOOL["name"], title, "19/12/2026 à 19:52", 1, 12)
        (r0, _), (_, l1) = sorted(drawn, reverse=True)
        assert len(drawn) == 2 and l1 < r0


def test_other_lists_with_long_texts(laid_out):
    from edusync.modules.personnel.application import documents as P
    from edusync.modules.schooling.application.documents import family_directory_pdf, student_directory_pdf
    person = {"employee_no": "AGENT-2026-75AC2671", "last_name": "TSHIBANGU WA MULUMBA", "middle_name": "KABONGO", "first_name": "Marie-Antoinette", "category": "ADMINISTRATIF", "status": "ACTIVE",
              "phone": "+243 990 000 000", "email": "une.adresse.electronique.tres.longue.a.ecrire@exemple-ecole.test", "assignments": [{"function_label": "Directrice des études et de la discipline", "scope_value": "ENSEIGNEMENT SECONDAIRE", "is_primary": True}]}
    build = next(getattr(P, n) for n in dir(P) if n.startswith("build_staff") and n.endswith("pdf") and "profile" not in n)
    assert build([person], school_name="École").startswith(b"%PDF") and P.build_staff_profile_pdf(person, school_name="École").startswith(b"%PDF")
    pupil = {"matricule": LONG, "last_name": "BAKUTUKEBI", "middle_name": "BAKWELA", "first_name": "PARPHINO", "section_label": "Enseignement secondaire", "class_label": "4e Électricité générale", "birth_date": "2012-03-04"}
    text = PdfReader(BytesIO(student_directory_pdf(school=SCHOOL, rows=[pupil]))).pages[0].extract_text()
    assert LONG in text and "04/03/2012" in text
    assert family_directory_pdf(school=SCHOOL, rows=[{"code": "FAM-IMP-2026-75AC2671", "display_name": "Famille X"}]).startswith(b"%PDF")
    assert len(laid_out) >= 5
    for table in laid_out:
        check(table)
