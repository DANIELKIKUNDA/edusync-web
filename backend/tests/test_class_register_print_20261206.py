"""Registre financier de classe imprimable (propriétaire, 06/12/2026).

Une école imprime le registre pour renvoyer les élèves qui ne sont pas en ordre, et les agents le complètent au stylo :
A4 paysage pleine largeur, cases toutes encadrées, en-tête répété, logo, dates JJ/MM/AAAA, et un pied calculé POUR
CHAQUE MOIS ET CHAQUE FRAIS (le même à l'écran, dans le PDF et dans l'Excel). Données entièrement fictives.
"""
from __future__ import annotations

import datetime
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import load_workbook
from pypdf import PdfReader

from edusync.modules.documents.application import object_store
from edusync.modules.finance_recovery.application import documents as D
from edusync.modules.finance_recovery.domain.summaries import register_footer

SID = "11111111-1111-1111-1111-111111111111"
REG, SEP, OCT, UNI = "REGISTRATION", "MONTH:1:Septembre", "MONTH:2:Octobre", "FEE:UNIFORME:0:Uniformes"
COLUMNS = [
    {"key": REG, "group": "REGISTRATION", "parent": "", "label": "Inscription", "order": 999},
    {"key": SEP, "group": "MONTHLY", "parent": "Frais mensuels", "label": "Septembre", "order": 1},
    {"key": OCT, "group": "MONTHLY", "parent": "Frais mensuels", "label": "Octobre", "order": 2},
    {"key": UNI, "group": "FEE", "parent": "Uniformes", "label": "Uniformes", "order": 999},
]


def cell(net, paid=0, advance=0, status=None):
    c = {"net": Decimal(net), "paid": Decimal(paid), "advance": Decimal(advance), "due_date": datetime.date(2026, 9, 1)}
    if status:
        c["status_label"] = status
    return c


def students():
    """Hand-checked set: A partly paid (advance on October), B overpaid September (capped), C abandoned from September
    (excluded there and in October), D exempted from September (nothing due, not a debtor)."""
    return [
        {"student_id": "a", "student_name": "ÉLÈVE FICTIF A", "enrolled_on": datetime.date(2026, 9, 15),
         "cells": {REG: cell(50, 50), SEP: cell(60, 60), OCT: cell(60, 30, 10), UNI: cell(45, 0)}},
        {"student_id": "b", "student_name": "ÉLÈVE FICTIF B", "enrolled_on": datetime.date(2026, 9, 1),
         "cells": {REG: cell(50, 0), SEP: cell(60, 70), OCT: cell(60, 60), UNI: cell(45, 45)}},
        {"student_id": "c", "student_name": "ÉLÈVE FICTIF C", "enrolled_on": datetime.date(2026, 9, 2),
         "cells": {REG: cell(50, 50), SEP: cell(60, 0, status="Abandon"), OCT: cell(60, 0, status="Abandon"), UNI: cell(45, 45)}},
        {"student_id": "d", "student_name": "ÉLÈVE FICTIF D", "enrolled_on": "2026-11-10",
         "cells": {REG: cell(50, 50), SEP: cell(0, 0), OCT: cell(60, 60), UNI: cell(45, 45)}},
    ]


def register(n_students=None):
    st = students()
    if n_students:
        st = [{**st[i % 4], "student_id": f"s{i}", "student_name": f"ÉLÈVE FICTIF NUMÉRO {i:03d}"} for i in range(n_students)]
    return {"class_label": "3e Fictive A", "section_label": "Section fictive", "columns": COLUMNS, "students": st, "currency": "CDF",
            "footer": register_footer(st, COLUMNS)}


@pytest.fixture()
def school(monkeypatch):
    from PIL import Image
    buf = BytesIO(); Image.new("RGB", (60, 60), "#123A8C").save(buf, "PNG")

    class Store:
        def get(self, key):
            return buf.getvalue()

    monkeypatch.setattr(object_store, "_storage", Store())
    return {"id": SID, "name": "ÉCOLE FICTIVE", "address": "Avenue fictive 1", "city": "Lubumbashi", "phone": "+243 000 000 000",
            "motto": "Travail · Discipline", "signatory_name": "Signataire fictif", "signatory_title": "Préfet",
            "logo_object_key": f"schools/{SID}/branding/logo.png"}


# ---------------------------------------------------------------- the footer, column by column
def test_footer_is_computed_for_every_month_and_every_fee():
    by = register()["footer"]["by_column"]
    D_ = Decimal
    assert by[REG] == {"debtors": 4, "expected": D_(200), "regularized": D_(150), "remaining": D_(50), "in_order": 3, "not_in_order": 1, "recovery_rate": D_("75.0")}
    # September: C (Abandon) and D (nothing due) are not debtors; B paid 70 for 60 → counted 60.
    assert by[SEP] == {"debtors": 2, "expected": D_(120), "regularized": D_(120), "remaining": D_(0), "in_order": 2, "not_in_order": 0, "recovery_rate": D_("100.0")}
    # October: A paid 30 + advance 10 on 60 → 40; C excluded.
    assert by[OCT] == {"debtors": 3, "expected": D_(180), "regularized": D_(160), "remaining": D_(20), "in_order": 2, "not_in_order": 1, "recovery_rate": D_("88.9")}
    assert by[UNI] == {"debtors": 4, "expected": D_(180), "regularized": D_(135), "remaining": D_(45), "in_order": 3, "not_in_order": 1, "recovery_rate": D_("75.0")}


def test_year_figures_unchanged_and_columns_add_up_to_the_year():
    f = register()["footer"]
    assert (f["debtors"], f["expected"], f["regularized"], f["remaining"], f["in_order"], f["not_in_order"], f["recovery_rate"]) == \
        (4, Decimal(680), Decimal(565), Decimal(115), 2, 2, Decimal("83.1"))          # in order for the year = settled every column (C and D)
    assert sum(c["expected"] for c in f["by_column"].values()) == f["expected"]
    assert sum(c["regularized"] for c in f["by_column"].values()) == f["regularized"]
    assert f["by_student"] == {"a": Decimal(150), "b": Decimal(165), "c": Decimal(95), "d": Decimal(155)}   # the « Total » column


def test_nothing_expected_gives_an_empty_rate_not_zero():
    st = [{"student_id": "x", "cells": {SEP: cell(0)}}]
    f = register_footer(st, [COLUMNS[1]])
    assert f["by_column"][SEP]["recovery_rate"] is None and f["by_column"][SEP]["debtors"] == 0
    assert D._rate_fr(None) == "" and D._rate_fr(Decimal("62.5")) == "62,5 %"


def test_french_dates():
    assert D._fr_date(datetime.date(2026, 9, 15)) == "15/09/2026" and D._fr_date("2026-11-10") == "10/11/2026"


# ---------------------------------------------------------------- PDF
def _pdf_text(data: bytes) -> list[str]:
    return [p.extract_text() for p in PdfReader(BytesIO(data)).pages]


def test_pdf_is_a4_landscape_with_labels_dates_logo_and_page_numbers(school):
    pdf = D.class_register_pdf(school=school, year_label="2026-2027", data=register())
    reader = PdfReader(BytesIO(pdf)); page = reader.pages[0]
    assert (round(float(page.mediabox.width)), round(float(page.mediabox.height))) == (842, 595)     # A4 landscape, not A3
    text = "\n".join(_pdf_text(pdf))
    for label in ("REGISTRE FINANCIER DE CLASSE", "Élèves redevables", "Montant attendu", "Montant régularisé", "Reste à recouvrer",
                  "Élèves en ordre", "Élèves non en ordre", "Taux de recouvrement", "Total", "Page 1 / ", "Section fictive"):
        assert label in text, label
    # Owner, 2026-12-06: no separate year summary / signature block at the end (the figures stay in the table footer).
    assert "Synthèse de l’année" not in text and "Signature et cachet" not in text and "Signataire fictif" not in text
    assert "à l’ordre" not in text and "à l'ordre" not in text
    assert "15/09/2026" in text and "10/11/2026" in text and "2026-09-15" not in text
    assert "88,9 %" in text and "100,0 %" in text                     # October and September rates, under their column
    xobjects = page["/Resources"].get("/XObject") or {}
    assert any(x.get_object().get("/Subtype") == "/Image" for x in xobjects.values())          # the school logo


def test_pdf_table_fills_the_page_width_and_is_framed(school):
    from reportlab.lib.units import mm
    from reportlab.platypus import Table
    story = D._register_story(school, "2026-2027", register(), "06/12/2026 à 10:00")
    tables = [f for f in story if isinstance(f, Table) and f.repeatRows == 2]
    assert len(tables) == 1
    t = tables[0]
    assert sum(t._colWidths) >= 280 * mm and sum(t._colWidths) <= 287.01 * mm                  # 297 mm − 2 × 5 mm
    cmds = [c[0] for c in t._linecmds]
    assert "GRID" in cmds and "BOX" in cmds


def test_long_register_repeats_the_two_level_header_on_every_page(school):
    pdf = D.class_register_pdf(school=school, year_label="2026-2027", data=register(70))
    pages = _pdf_text(pdf)
    assert len(pages) >= 3
    for i, text in enumerate(pages, 1):
        assert "Frais mensuels" in text and "Septembre" in text, i       # level 1 and level 2 of the header
        assert f"Page {i} / {len(pages)}" in text
    assert "Taux de recouvrement" in pages[-1] and "Taux de recouvrement" not in pages[0]   # footer under the table, on its last page


def test_bundle_pdf_starts_each_class_on_a_new_page(school):
    a, b = register(), {**register(), "class_label": "4e Fictive B"}
    pages = _pdf_text(D.class_register_bundle_pdf(school=school, year_label="2026-2027", registers=[a, b]))
    starts = [i for i, t in enumerate(pages) if "REGISTRE FINANCIER DE CLASSE" in t and "Classe :" in t]
    assert len(starts) == 2 and "4e Fictive B" in pages[starts[1]]


# ---------------------------------------------------------------- Excel
def _sheet(data: bytes):
    return load_workbook(BytesIO(data)).active


def test_xlsx_prints_on_a4_landscape_one_page_wide_with_repeated_header(school):
    ws = _sheet(D.class_register_xlsx(school=school, year_label="2026-2027", data=register(70)))
    assert int(ws.page_setup.paperSize) == 9 and ws.page_setup.orientation == "landscape"
    assert ws.sheet_properties.pageSetUpPr.fitToPage and ws.page_setup.fitToWidth == 1 and ws.page_setup.fitToHeight == 0
    assert ws.print_title_rows.replace("$", "") == "6:7" and ws.print_options.horizontalCentered
    assert abs(ws.page_margins.left * 25.4 - 5) < 0.1 and abs(ws.page_margins.right * 25.4 - 5) < 0.1
    assert "&P" in ws.oddFooter.right.text and "&N" in ws.oddFooter.right.text
    assert len(ws._images) == 1                                         # the school logo
    assert not any("Signature" in str(c.value or "") for row in ws.iter_rows() for c in row)   # no signature line at the end


def test_xlsx_every_pupil_and_footer_cell_is_framed_with_real_dates_and_numbers(school):
    data = register()
    ws = _sheet(D.class_register_xlsx(school=school, year_label="2026-2027", data=data))
    n = 3 + len(COLUMNS) + 1
    first, last_pupil = 8, 7 + len(data["students"])
    for r in range(first, last_pupil + 8):
        for c in range(1, n + 1):
            b = ws.cell(r, c).border
            sides = ("top", "bottom") if r > last_pupil and c in (2, 3) else ("left", "right", "top", "bottom")   # footer label spans A:C
            assert all(getattr(b, side).style == "thin" for side in sides), (r, c)
    date = ws.cell(first, 3)
    assert isinstance(date.value, datetime.datetime) and date.value.date() == datetime.date(2026, 9, 15) and date.number_format == "DD/MM/YYYY"
    assert ws.cell(first, 5).value == 60 and ws.cell(first, 5).number_format == D.XLSX_MONEY
    labels = [ws.cell(r, 1).value for r in range(last_pupil + 1, last_pupil + 8)]
    assert labels == ["Élèves redevables", "Montant attendu", "Montant régularisé", "Reste à recouvrer", "Élèves en ordre", "Élèves non en ordre", "Taux de recouvrement"]
    sep = [ws.cell(r, 5).value for r in range(last_pupil + 1, last_pupil + 8)]          # under « Septembre »
    assert sep == [2, 120, 120, 0, 2, 0, "100,0 %"]
    total = [ws.cell(r, n).value for r in range(last_pupil + 1, last_pupil + 8)]          # « Total »: the year
    assert total == [4, 680, 565, 115, 2, 2, "83,1 %"]
    assert ws.cell(first, n).value == 150                                                   # pupil A, regularized over the year
    assert ws.row_dimensions[first].height >= 20                                           # room for a pen


def test_bundle_xlsx_keeps_the_full_layout_on_every_sheet(school):
    wb = load_workbook(BytesIO(D.class_register_bundle_xlsx(school=school, year_label="2026-2027",
                                                            registers=[register(), {**register(), "class_label": "4e Fictive B"}])))
    assert wb.sheetnames == ["3e Fictive A", "4e Fictive B"]
    for ws in wb.worksheets:
        assert int(ws.page_setup.paperSize) == 9 and ws.page_setup.fitToHeight == 0 and ws.print_title_rows.replace("$", "") == "6:7"
        assert len(ws._images) == 1 and ws.row_dimensions[8].height >= 20 and ws.cell(8, 1).border.left.style == "thin"


def test_no_logo_when_the_school_has_none():
    plain = {"name": "ÉCOLE SANS LOGO"}
    ws = _sheet(D.class_register_xlsx(school=plain, year_label="2026-2027", data=register()))
    assert len(ws._images) == 0
    assert PdfReader(BytesIO(D.class_register_pdf(school=plain, year_label="2026-2027", data=register()))).pages


# ---------------------------------------------------------------- screen (frontend/src/recovery.tsx)
def test_screen_uses_the_same_footer_labels_french_dates_and_visible_print_buttons():
    from pathlib import Path
    s = (Path(__file__).resolve().parents[2] / "frontend/src/recovery.tsx").read_text(encoding="utf-8")
    assert "Élèves en ordre" in s and "Élèves non en ordre" in s and "à l’ordre" not in s
    assert "reg.footer.by_column?.[c.key]" in s and "by_student" in s and "<th rowSpan={2}>Total</th>" in s   # one value under each column
    assert "frDate(s.enrolled_on)" in s
    assert 'className="registerPrintBar"' in s and "registerExportMenu" not in s                          # no longer hidden
    bar = s[s.index('className="registerPrintBar"') - 60:s.index('className="registerPrintBar"')]
    assert "reg&&" not in bar                                                                              # shown before a class is opened
    assert "expRegisterBundle(k,'section')" in s and "expRegisterBundle(k,'school')" in s
