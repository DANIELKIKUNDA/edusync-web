from datetime import datetime
from io import BytesIO

from pypdf import PdfReader
from reportlab.lib.pagesizes import A4, A5
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth

from edusync.modules.finance_checkout.application.receipts import money, receipt_pdf


def _receipt():
    return {
        "receipt_number": "REC-2026-000123",
        "amount": "120000",
        "currency": "CDF",
        "created_at": datetime(2026, 10, 25, 9, 42),
        "cashier": "Caissier réel",
        "cashier_civility": "M",
        "last_name": "KIKUNDA",
        "middle_name": "NGWEJ",
        "first_name": "Daniel",
        "gender": "M",
        "matricule": "EDU-001",
        "class_label": "2e CG",
        "academic_year": "2026-2027",
        "payment_mode": "CASH",
        "family_name": "Foyer Kikunda",
        "lines": [
            {"fee_label": "Frais scolaires", "period_label": "Octobre", "period_value": "10/2026", "amount": "70000"},
            {"fee_label": "Frais d'inscription", "period_label": "Inscription", "period_value": "2026-2027", "amount": "50000"},
        ],
        "copy_no": 1,
    }


def test_official_receipt_matches_desktop_documentary_blocks_and_real_cashier():
    pdf = PdfReader(BytesIO(receipt_pdf(school={"name": "École de démonstration"}, receipts=[_receipt()], fmt="80MM")))
    assert len(pdf.pages) == 1
    assert 71 < float(pdf.pages[0].mediabox.width) / 2.83464567 < 73   # printable width of an 80 mm roll
    text = pdf.pages[0].extract_text()
    for label in ("REÇU N°", "ANNÉE SCOLAIRE", "REÇU DE PAIEMENT", "CODE ÉLÈVE",
                  "DÉTAIL DES PAIEMENTS", "Frais scolaires", "Frais / période",
                  "Octobre", "70 000 FC", "TOTAL PAYÉ", "MONTANT EN LETTRES",
                  "MODE DE PAIEMENT", "CAISSIER", "CACHET DE L’ÉCOLE"):
        assert label in text
    assert "Caissier réel" in text
    assert "Foyer Kikunda" in text
    assert "25/10/2026" in text
    assert "120 000 FC" in text
    assert money("50000", "CDF") == "50 000 FC"


def test_receipt_copies_and_formats_keep_one_numbered_receipt_per_page():
    receipt = _receipt()
    for fmt in ("58MM", "80MM", "A5", "A4"):
        pdf = PdfReader(BytesIO(receipt_pdf(school={"name": "École"}, receipts=[receipt], fmt=fmt, copies=2)))
        assert len(pdf.pages) == 2
        assert "Copie 1/2" in pdf.pages[0].extract_text()
        assert "Copie 2/2" in pdf.pages[1].extract_text()
        assert "REC-2026-000123" in pdf.pages[0].extract_text()
        assert "REC-2026-000123" in pdf.pages[1].extract_text()


def test_thermal_ticket_uses_readable_fonts_and_full_text_inside_printable_area():
    receipt = _receipt()
    receipt["payment_reference"] = "REFERENCE" * 14
    receipt["lines"][0]["fee_label"] = "Frais scolaires et cotisation exceptionnelle pour les activités scientifiques"
    receipt["advance_amount"] = "10000"
    receipt["advance_target"] = "Tranche trois"
    receipt["copy_no"] = 2
    school = {"name": "Complexe scolaire international de démonstration à Lubumbashi",
              "address": "Avenue des Écoles numéro 123 commune de démonstration",
              "email": "recette@ecole.example"}
    pdf = PdfReader(BytesIO(receipt_pdf(school=school, receipts=[receipt], fmt="80MM")))
    assert pdf.root_object["/ViewerPreferences"]["/PrintScaling"] == "/None"
    page = pdf.pages[0]
    width, height = float(page.mediabox.width), float(page.mediabox.height)
    sizes = []

    def measure(text, _cm, tm, font, size):
        label = text.strip()
        if not label or not font:
            return
        sizes.append(size)
        # 72 mm page (printable width of an 80 mm roll), 3 mm inner margins: nothing can be cut on the right.
        assert tm[4] >= 3 * mm - .1
        assert tm[4] + stringWidth(label, font["/BaseFont"][1:], size) <= width - 3 * mm + .1
        assert 3 * mm <= tm[5] < height - 2 * mm

    text = page.extract_text(visitor_text=measure)
    assert abs(width - 72 * mm) < .01
    assert min(sizes) >= 8 and max(sizes) == 13
    assert "…" not in text
    assert receipt["payment_reference"] in "".join(text.split())
    assert "Avance conservée" in text and "Tranche trois" in text
    assert "DUPLICATA n° 1" in text
    assert "120 000 FC" in text


def test_office_receipts_have_native_a4_and_legacy_a5_dimensions():
    for fmt, size in (("A4", A4), ("A5", A5)):
        page = PdfReader(BytesIO(receipt_pdf(school={"name": "École"}, receipts=[_receipt()], fmt=fmt))).pages[0]
        assert abs(float(page.mediabox.width) - size[0]) < .01
        assert abs(float(page.mediabox.height) - size[1]) < .01
        text = page.extract_text()
        assert "TYPE DE FRAIS" in text and "MONTANT (FC)" in text
        assert "REC-2026-000123" in text and "120 000 FC" in text


def test_thermal_table_grows_for_more_rows_and_wrapped_labels():
    single = _receipt()
    single["lines"] = single["lines"][:1]
    more = _receipt()
    wrapped = _receipt()
    wrapped["lines"][0]["fee_label"] = "Frais de travaux pratiques de mécanique et d’électricité pour le deuxième trimestre"
    school = {"name": "École de démonstration"}
    pdf = PdfReader(BytesIO(receipt_pdf(school=school, receipts=[single, more, wrapped], fmt="80MM")))
    assert len(pdf.pages) == 3
    assert all(abs(float(page.mediabox.width) - 72 * mm) < .01 for page in pdf.pages)
    heights = [float(page.mediabox.height) for page in pdf.pages]
    assert heights[0] < heights[1] < heights[2]
    assert "Frais de travaux pratiques de mécanique et d’électricité pour le deuxième trimestre" in " ".join(
        pdf.pages[2].extract_text().split()
    )
    for page in pdf.pages:
        vertical_rules = 0
        for (start, operator), (end, next_operator) in zip(
            page.get_contents().operations, page.get_contents().operations[1:]
        ):
            if operator == b"m" and next_operator == b"l" and start[0] == end[0] and start[1] != end[1]:
                vertical_rules += 1
        assert vertical_rules == 3


def test_thermal_receipt_identifies_cashier_and_distinguishes_tranches_from_months():
    receipt = _receipt()
    receipt["cashier_civility"] = "MME"
    receipt["lines"] = [
        {"fee_label": "Frais de l’État", "periodicity": "INSTALLMENT", "sequence_order": 1,
         "period_value": "09/2026", "amount": "23000"},
        {"fee_label": "Frais scolaires", "periodicity": "MONTHLY", "period_label": "Novembre",
         "period_value": "11/2026", "amount": "83000"},
        {"fee_label": "Frais scolaires", "periodicity": "MONTHLY", "period_label": "Juin",
         "period_value": "06/2027", "amount": "83000"},
    ]
    pdf = PdfReader(BytesIO(receipt_pdf(school={"name": "École"}, receipts=[receipt], fmt="80MM")))
    content = pdf.pages[0].extract_text()
    assert "CAISSIÈRE" in content and receipt["cashier"] in content
    assert "Paiement de la 1re tranche" in content
    assert "09/2026" not in content
    assert content.count("Novembre 2026") == content.count("Juin 2027") == 1


def test_offline_copy_identifies_the_original_payment_without_numbering_a_new_duplicate():
    for fmt in ("58MM", "80MM", "A5", "A4"):
        receipt = {**_receipt(), "copy_no": 3, "offline_copy": True}
        pdf = PdfReader(BytesIO(receipt_pdf(school={"name": "École"}, receipts=[receipt], fmt=fmt)))
        text = pdf.pages[0].extract_text()
        assert "COPIE HORS CONNEXION" in text
        assert "REC-2026-000123" in text
        assert "DUPLICATA" not in text
