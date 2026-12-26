"""What was computed inside the PDF files now lives in the domain; the archive of documents works without a database."""
from datetime import date
from decimal import Decimal

import pytest

from edusync.modules.documents.application.archive import DocumentArchive, Generated, read_official
from edusync.modules.documents.domain.files import check_logo_size, logo_format, own_logo_key
from edusync.modules.documents.domain.identity import with_preferences
from edusync.modules.finance_cash.domain.school_day import cashiers_of, fee_tables, total_by_currency
from edusync.modules.finance_checkout.domain.receipts import collector_title, paid_period
from edusync.modules.finance_recovery.domain.direction_report import compare_sections, left_to_pay
from edusync.modules.pedagogy.domain import proclamation as pc
from edusync.modules.pedagogy.domain import results as rs
from edusync.shared.application.object_storage import ObjectStorageError, StoredObject


class Store:
    def __init__(self):
        self.kept, self.down = {}, False

    def put(self, key, data, *, content_type, metadata=None):
        if self.down:
            raise ObjectStorageError("down")
        self.kept[key] = data
        return StoredObject(key, "sha", len(data), content_type)

    def get(self, key):
        return self.kept[key]

    def delete(self, key):
        del self.kept[key]


class Log:
    def __init__(self, broken=False):
        self.rows, self.broken = [], broken

    def record(self, facts):
        if self.broken:
            raise RuntimeError("no database")
        self.rows.append(facts)

    record_official = record


def paper(**k):
    return Generated(**{"data": b"%PDF", "fmt": "PDF", "document_code": "CASH", "title": "Caisse", "file_name": "journée.pdf", "required_capability": "x", **k})


def test_an_ordinary_document_never_blocks_but_a_numbered_report_is_archived_or_refused():
    store, log = Store(), Log()
    done = DocumentArchive(store, log, "s1", "u1").keep(paper())
    assert done == log.rows[0]["id"] and log.rows[0]["logical"] == "schools/s1/documents/CASH/journee.pdf"
    assert DocumentArchive(store, Log(broken=True), "s1", "u1").keep(paper()) is None
    assert DocumentArchive(store, log, "s1", "u1").keep(paper(fmt="DOC")) is None
    before = dict(store.kept)
    with pytest.raises(RuntimeError):
        DocumentArchive(store, Log(broken=True), "s1", "u1").keep_official(paper())
    assert store.kept == before                                  # no orphan object is left behind
    store.down = True
    assert DocumentArchive(store, log, "s1", "u1").keep(paper()) is None
    with pytest.raises(ObjectStorageError):
        DocumentArchive(store, log, "s1", "u1").keep_official(paper())


def test_a_school_never_reads_the_files_of_another():
    store = Store(); store.kept["schools/s2/documents/a.pdf"] = b"x"
    with pytest.raises(ObjectStorageError):
        read_official(store, "schools/s2/documents/a.pdf", "s1")
    assert own_logo_key({"id": "s1", "logo_object_key": "schools/s2/branding/l.png"}) is None
    assert own_logo_key({"id": "s1", "logo_object_key": "schools/s1/branding/l.png"})


def test_a_logo_is_known_by_its_bytes_and_shown_only_when_the_school_wants_it():
    assert logo_format(b"\x89PNG\r\n\x1a\n") == ("image/png", "png")
    for bad in (b"", b"GIF89a", b"\x89PNG\r\n\x1a\n" + b"0" * 1_048_576):
        with pytest.raises(ValueError):
            logo_format(bad)
    with pytest.raises(ValueError):
        check_logo_size(10, 500)
    prefs = {"motto": "Savoir", "signatory_name": "A", "signatory_title": "B", "show_logo": False}
    assert with_preferences({"id": "s", "logo_object_key": "k"}, prefs)["logo_object_key"] is None
    assert with_preferences({"id": "s"}, None) == {"id": "s"}


def test_the_daily_report_never_adds_francs_and_dollars():
    ops = [{"currency": "CDF", "amount": "100", "user_name": "B"}, {"currency": "USD", "amount": "5", "user_name": "A"}, {"currency": "CDF", "amount": None}]
    assert total_by_currency(ops) == {"CDF": Decimal(100), "USD": Decimal(5)} and cashiers_of(ops) == ["A", "B"]
    row = lambda c, i, o: {"currency": c, "entries": i, "outflows": o, "balance": str(int(i) - int(o))}
    assert [(c, len(r), t) for c, r, t in fee_tables([row("USD", "5", "0"), row("CDF", "100", "30"), row("CDF", "50", "0")])] == [
        ("CDF", 2, (Decimal(150), Decimal(30), Decimal(120))), ("USD", 1, (Decimal(5), Decimal(0), Decimal(5)))]


def test_what_a_receipt_says_was_paid():
    assert paid_period({"periodicity": "MONTHLY", "period_label": "Octobre", "period_value": "10/2026"}, None) == ("Octobre 2026", "")
    assert paid_period({"periodicity": "INSTALLMENT", "sequence_order": 1}, None) == ("Paiement de la 1re tranche", "")
    assert paid_period({"periodicity": "INSTALLMENT"}, None) == ("Paiement par tranche", "")
    assert paid_period({"period_label": "Annuel"}, "2026-2027") == ("Annuel", "2026-2027")
    assert collector_title("MME") == "CAISSIÈRE" and collector_title(None) == "ENCAISSEMENT EFFECTUÉ PAR"


def test_sections_are_compared_only_when_there_are_two():
    s = lambda label, expected, remaining, rate: {"label": label, "expected": Decimal(expected), "remaining": Decimal(remaining), "rate": Decimal(rate)}
    a, b, nothing = s("Primaire", 100, 75, 25), s("Secondaire", 100, 25, 75), s("Maternelle", 0, 0, 0)
    found = compare_sections([a, b, nothing], {"remaining": Decimal(100)})
    assert (found.owes_most, found.share, found.best, found.worst) == (a, Decimal(75), b, a)
    assert compare_sections([a, nothing], {"remaining": Decimal(75)}) is None and left_to_pay([a, b]) == Decimal(100)


def test_the_archived_list_comes_back_as_it_was_read():
    doc = pc.ClassProclamation("1re A", "Secondaire", "T", [rs.PupilResult("p", "ILUNGA", "F", "CLASSE", 80, 100, Decimal("80"), 1, [], True)], {})
    back = pc.read_snapshot(pc.to_snapshot(doc, "DU 1er SEMESTRE", "2026-2027", pc.Letterhead("E", "a", "c"), date(2026, 12, 25)))
    assert back.document == doc and (back.title, back.day) == ("DU 1er SEMESTRE", date(2026, 12, 25))
