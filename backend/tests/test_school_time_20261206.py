"""Owner 2026-12-06: « dans le rapport il y a l'heure … c'est l'heure universelle, pas l'heure de Lubumbashi ».
Every time printed by the server is shown in Africa/Lubumbashi (UTC+2)."""
from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone

from openpyxl import load_workbook

from edusync.modules.finance_cash.application.documents import session_journal_xlsx, sessions_xlsx
from edusync.shared.infrastructure.school_time import school_fmt, school_now, school_time

UTC_0910 = datetime(2026, 12, 6, 9, 10, 5, tzinfo=timezone.utc)


def test_utc_becomes_lubumbashi_time():
    assert school_fmt(UTC_0910) == "11:10"
    assert school_fmt(UTC_0910.isoformat()) == "11:10"                      # ISO text from a JSON report
    assert school_fmt("2026-12-06T09:10:05Z", "%H:%M:%S") == "11:10:05"
    lagos = UTC_0910.astimezone(timezone(timedelta(hours=1)))                # whatever zone the database session uses
    assert school_fmt(lagos) == "11:10"


def test_late_evening_utc_is_next_day_in_lubumbashi():
    t = school_time(datetime(2026, 12, 6, 22, 30, tzinfo=timezone.utc))
    assert t.strftime("%d/%m/%Y %H:%M") == "07/12/2026 00:30"


def test_naive_local_values_are_kept_and_empty_is_empty():
    assert school_fmt(datetime(2026, 12, 6, 11, 10)) == "11:10"            # SQL « AT TIME ZONE 'Africa/Lubumbashi' »
    assert school_fmt(None) == "" and school_fmt("") == "" and school_fmt("n/a") == ""


def test_school_now_is_utc_plus_two():
    assert school_now().utcoffset() == timedelta(hours=2)


def test_cash_exports_print_lubumbashi_hours():
    ops = [{"created_at": UTC_0910, "direction": "ENTREE", "amount": "1000", "currency": "CDF"}]
    wb = load_workbook(io.BytesIO(session_journal_xlsx(school_name="École", session={"business_date": "2026-12-06"}, cashier="Caisse", operations=ops)))
    assert "11:10:05" in [c.value for row in wb.active.iter_rows() for c in row]
    s = [{"business_date": "2026-12-06", "cashier_name": "Caisse", "opened_at": UTC_0910, "closed_at": UTC_0910 + timedelta(hours=8), "status": "CLOSED"}]
    wb = load_workbook(io.BytesIO(sessions_xlsx(school_name="École", start="2026-12-06", end="2026-12-06", sessions=s)))
    values = [c.value for row in wb.active.iter_rows() for c in row]
    assert "11:10" in values and "19:10" in values


def test_receipts_print_lubumbashi_time_in_every_format():
    from pypdf import PdfReader

    from edusync.modules.finance_checkout.application.receipts import receipt_pdf
    from tests.test_cashier_receipt_desktop_parity import _receipt
    receipt = {**_receipt(), "created_at": UTC_0910}
    for fmt in ("80MM", "A5", "A4"):
        text = "".join(p.extract_text() for p in PdfReader(io.BytesIO(receipt_pdf(school={"name": "École"}, receipts=[receipt], fmt=fmt))).pages)
        assert "11:10" in text and "09:10" not in text, fmt
