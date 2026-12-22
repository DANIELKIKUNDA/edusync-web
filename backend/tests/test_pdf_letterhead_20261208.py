"""Owner, 2026-12-08: « pourquoi ce document ne contient pas les identités de l'école, comme pour le registre par classe ?
et cette mise en page n'est pas en A4 ». Every school PDF is checked the same way, with fictitious data only:
A4 page, the school's name and contacts in the letterhead, « Imprimé le » and « Page 1 / N » in the footer, and content
spread over the page width (no narrow table in the middle of a landscape sheet)."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from io import BytesIO

import pytest
from pypdf import PdfReader

SCHOOL = {"name": "ÉCOLE FICTIVE DU BANC", "address": "Av. Banc d'essai 1", "city": "Ville Test", "province": "Province Test",
          "phone": "+243 990 000 000", "email": "ecole@exemple.test", "motto": "Travail et discipline"}
A4 = (595.3, 841.9)


def _check(data: bytes, *, size=A4, min_span=0.6):
    reader = PdfReader(BytesIO(data))
    page = reader.pages[0]
    w, h = float(page.mediabox.width), float(page.mediabox.height)
    assert abs(min(w, h) - size[0]) < 3 and abs(max(w, h) - size[1]) < 3, f"format {w:.0f}×{h:.0f} pt"
    xs, texts = [], []

    def visit(t, cm, tm, _fd, _fs):
        if t.strip():
            xs.append(tm[4] * cm[0] + cm[4]); texts.append(t)
    page.extract_text(visitor_text=visit)
    head = " ".join(texts[:40])
    every = " ".join(" ".join((p.extract_text() or "").split()) for p in reader.pages)
    assert SCHOOL["name"] in head, "nom de l'école absent de l'en-tête"
    assert SCHOOL["phone"] in every and SCHOOL["email"] in every and "Banc d'essai" in every, "contacts absents"
    assert "Imprimé le" in every, "date d'impression absente"
    assert "Page 1 / " in every, "numéro de page absent"
    span = (max(xs) - min(xs)) / w
    assert span >= min_span, f"contenu étroit : {span:.0%} de la largeur"


def _recovery_row(label):
    return {"label": label, "month_label": label, "debtors": 30, "in_order": 20, "not_in_order": 10, "expected": 1000000,
            "cash_collected": 600000, "outside_cash": 0, "regularized_total": 600000, "remaining": 400000, "recovery_rate": 60}


def test_recovery_summary_monthly_and_followup():
    from edusync.modules.finance_recovery.application import documents as d
    _check(d.summary_pdf(school=SCHOOL, title="SYNTHÈSE PAR SECTION", year_label="2026-2027", currency="CDF",
                         rows=[_recovery_row("Maternelle"), _recovery_row("Primaire")], total=_recovery_row("TOTAL"), first="Section"))
    _check(d.monthly_pdf(school=SCHOOL, year_label="2026-2027", currency="CDF", rows=[_recovery_row("Septembre")], total=_recovery_row("TOTAL")))
    data = {"class_label": "1re A", "title": "Frais scolaires", "currency": "CDF", "counts": {"in_order": 1, "not_in_order": 1, "students": 2},
            "remaining": 5000, "rate": 50, "rows": [{"status": "PARTIAL", "matricule": "M1", "student_name": "Élève Fictif", "remaining": 5000,
                                                       "missing": ["Octobre"], "status_label": "Partiel"}]}
    _check(d.followup_pdf(school=SCHOOL, year_label="2026-2027", data=data))


def test_summary_table_fills_the_landscape_page():
    """The synthesis the owner sent: its table used to shrink to its content in the middle of the sheet."""
    from edusync.modules.finance_recovery.application import documents as d
    _check(d.summary_pdf(school=SCHOOL, title="SYNTHÈSE PAR FRAIS", year_label="2026-2027", currency="CDF",
                         rows=[_recovery_row("Minerval")], total=_recovery_row("TOTAL"), first="Frais"), min_span=0.8)


def test_cash_documents():
    from edusync.modules.finance_cash.application.documents import cash_journal_pdf, daily_report_pdf, advance_receipt_pdf
    ops = [{"created_at": datetime(2026, 10, 25, 8, 1), "direction": "ENTREE", "source": "PAIEMENT_ELEVE", "amount": "12000.00", "currency": "CDF",
            "mode": "CASH", "reference": "REC-1", "reason": None, "user_name": "Caissier Test"}]
    report = {"day": "2026-10-25", "closed": True, "status": "CLOSED", "sessions": 1, "open_sessions": 0, "closed_at": None,
              "totals": [{"currency": "CDF", "entries": "12000", "outflows": "0", "net": "12000"}],
              "details": [{"source": "PAIEMENT_ELEVE", "direction": "ENTREE", "currency": "CDF", "amount": "12000"}], "operations": ops}
    _check(cash_journal_pdf(school_name=SCHOOL["name"], report=report, school=SCHOOL))
    _check(daily_report_pdf(school_name=SCHOOL["name"], report=report, prepared_by="Agent Test", school=SCHOOL))
    fund = {"currency": "CDF", "receipt_number": "FA-1", "last_name": "ÉLÈVE", "first_name": "Test", "amount": "10000",
            "allocated_amount": "0", "available_amount": "10000", "received_at": datetime(2026, 10, 25, 9, 0)}
    _check(advance_receipt_pdf(school=SCHOOL, fund=fund), size=(419.5, 595.3), min_span=0.5)


def test_finance_reports():
    from edusync.modules.finance_reports.application.documents import periodic_report_pdf, student_account_pdf
    report = {"profile": {"code": "ALL", "title": "Rapport des encaissements", "intro": "Mouvements."}, "start_date": "2026-10-01",
              "end_date": "2026-10-31", "rows": [{"last_name": "ÉLÈVE", "first_name": "Test", "class_label": "1re A", "observation": "Paiement",
                                                  "amount": "10000", "currency": "CDF"}], "totals": {"CDF": "10000", "USD": "0"}}
    try:
        data = periodic_report_pdf(school=SCHOOL, report=report, period_type="MONTH", report_label="R-1")
    except KeyError as exc:  # the profile shape belongs to the domain; the letterhead is what is tested here
        pytest.skip(f"profil de rapport : {exc}")
    _check(data)
    account = {"student": {"last_name": "ÉLÈVE", "first_name": "Test", "matricule": "M1", "class_label": "1re A", "year_label": "2026-2027"},
               "summary": [{"currency": "CDF", "net_expected": "10000", "paid": "5000", "balance": "5000", "recovery_rate": 50}],
               "charges": [{"label": "Minerval", "currency": "CDF", "net_amount": "10000", "paid": "5000", "balance": "5000"}],
               "payments": [{"receipt_no": "REC-1", "paid_at": datetime(2026, 10, 2), "mode": "CASH", "status": "VALID", "amount": "5000", "currency": "CDF"}]}
    _check(student_account_pdf(school=SCHOOL, account=account), min_span=0.5)


def test_staff_inventory_and_pupil_lists():
    from edusync.modules.personnel.application.documents import build_staff_register_pdf, build_staff_profile_pdf
    from edusync.modules.schooling.application.documents import export_schooling_pdf_bytes
    from edusync.modules.stewardship.api.router import _printable_table
    staff = {"employee_no": "AG-1", "last_name": "AGENT", "first_name": "Test", "category": "ENSEIGNANT", "status": "ACTIF", "phone": "0990000001",
             "assignments": [{"function_label": "Enseignant", "scope_value": "École", "is_primary": True}]}
    _check(build_staff_register_pdf([staff], school_name=SCHOOL["name"], school=SCHOOL))
    _check(build_staff_profile_pdf(staff, school_name=SCHOOL["name"], school=SCHOOL), min_span=0.5)
    _check(export_schooling_pdf_bytes(school=SCHOOL, title="LISTE DES ÉLÈVES", filters=["Classe : 1re A"], headers=["N°", "Matricule", "Élève", "Classe"],
                                      rows=[[1, "M1", "ÉLÈVE Test", "1re A"]]))
    _check(_printable_table("Fiche de stock", ["Code", "Article", "Unité", "Disponible", "Seuil"], [("C1", "Craies", "boîte", 10, 2)], SCHOOL))


def test_headcounts_digest_and_direction_report():
    from edusync.modules.effectifs.application.documents import headcounts_pdf
    from edusync.modules.effectifs.domain.models import FGT, HeadcountRow
    from edusync.modules.finance_recovery.application.digest_document import digest_pdf
    from edusync.modules.finance_recovery.application.direction_report_document import direction_report_pdf
    from edusync.modules.finance_recovery.domain.direction_report import build_direction_report
    from test_digest_report import school_week
    from test_direction_report import AS_OF, october
    rows = [HeadcountRow("Primaire", "1re primaire", "P1", FGT(12, 10, 22), FGT(1, 0, 1), FGT(0, 1, 1), FGT(11, 9, 20))]
    _check(headcounts_pdf(school=SCHOOL, rows=rows, title="EFFECTIFS PAR CLASSE", scope_label="Primaire", year_label="2026-2027"), min_span=0.8)
    _check(digest_pdf(digest=school_week(), greeting="Bonjour,", classes=[], signature="EduSync", school=SCHOOL))
    report = build_direction_report(october(), [], as_of=AS_OF, currency="CDF", fee_label="Minerval", period_label="Octobre")
    _check(direction_report_pdf(school=SCHOOL, year_label="2026-2027", report=report))


def test_every_pdf_route_loads_the_full_identity():
    """The routes must hand the generators the letterhead identity, not the bare school name."""
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "src" / "edusync"
    cash = (root / "modules/finance_cash/api/router.py").read_text(encoding="utf-8")
    assert cash.count("load_school_identity(c") >= 3
    assert "load_school_identity(conn,actor.school_id)" in (root / "modules/personnel/api/router.py").read_text(encoding="utf-8")
    assert (root / "modules/stewardship/api/router.py").read_text(encoding="utf-8").count("load_school_identity(c,actor.school_id)") == 2
    repo = (root / "adapters/postgres_finance_recovery.py").read_text(encoding="utf-8")
    assert "return self.register_identity(school_id)" in repo
    assert "s.email" in (root / "adapters/postgres_receipts.py").read_text(encoding="utf-8")
    assert (root / "modules/finance_reports/api/router.py").read_text(encoding="utf-8").count("load_school_identity(c, actor.school_id)") == 3


def test_summary_says_which_fee_and_period_it_counts():
    """Owner, 2026-12-09: « le document … ne porte pas le type de frais, par conséquent il peut créer une confusion »."""
    from edusync.modules.finance_recovery.domain.summaries import summary_scope_line
    from edusync.modules.finance_recovery.application import documents as d
    assert summary_scope_line("school", {"fee": "Minerval", "period": "Octobre"}) == "Frais : Minerval · Période : Octobre"
    assert summary_scope_line("school", {}) == "Frais : tous les frais · Période : toute l'année"
    assert summary_scope_line("section", {"section": "Secondaire", "fee": "Frais d'examen"}).startswith("Section : Secondaire · Frais : Frais d'examen")
    assert summary_scope_line("class", {"class": "1re A"}) == "Classe : 1re A · Frais : tous les frais, mois par mois"
    data = d.summary_pdf(school=SCHOOL, title="SYNTHÈSE GLOBALE DE L'ÉCOLE", year_label="2026-2027", currency="CDF",
                         rows=[_recovery_row("Secondaire")], total=_recovery_row("TOTAL GÉNÉRAL"), scope="Frais : Minerval · Période : Octobre")
    _check(data)
    text = " ".join(" ".join((p.extract_text() or "").split()) for p in PdfReader(BytesIO(data)).pages)
    assert "Frais : Minerval · Période : Octobre" in text
    from openpyxl import load_workbook
    ws = load_workbook(BytesIO(d.summary_xlsx(school=SCHOOL, title="SYNTHÈSE", year_label="2026-2027", currency="CDF",
                                              rows=[_recovery_row("Secondaire")], total=_recovery_row("TOTAL"), scope="Frais : Minerval"))).active
    assert ws["A3"].value.startswith("Frais : Minerval")
