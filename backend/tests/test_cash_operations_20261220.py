"""Expenses, corrections and the school's cash day: rules and commands without a database. Fictitious data only."""
from datetime import date, datetime, timezone
from decimal import Decimal as D
from uuid import uuid4

import pytest

from edusync.modules.finance_cash.application.correct_payment import ReassignPayment, ReassignPaymentHandler, ReversePayment, ReversePaymentHandler
from edusync.modules.finance_cash.application.record_expense import RecordExpenseHandler
from edusync.modules.finance_cash.application.school_day import CloseSchoolDayHandler, ReopenSchoolDayHandler, day_meant
from edusync.modules.finance_cash.domain.correction import Corrector, Due, NotFound, SupervisorRequired, spread
from edusync.modules.finance_cash.domain.expense import Expense

TODAY, YESTERDAY = date(2026, 12, 20), date(2026, 12, 19)
ME, MINE, SCHOOL = uuid4(), uuid4(), uuid4()


class Trail:
    def __init__(self): self.changes, self.told = [], []
    def change(self, action, entity_type, entity_id, old, new, reason=None): self.changes.append((action, reason))
    def payment_reversed(self, reversal, reason): self.told.append(reversal)
    def day_closed(self, report): self.told.append(report)


class Desk:
    """One payment, one session, in memory."""
    def __init__(self, **payment):
        self.corrected, self.advance, self.known, self.written, self.due = False, False, True, [], []
        self.row = {"id": uuid4(), "actor_user_id": ME, "session_membership": MINE, "session_status": "OPEN", "business_date": YESTERDAY, "cash_session_id": uuid4(),
                    "enrollment_id": uuid4(), "receipt_number": "R1", "amount": D(50), "currency": "USD", **payment}

    def today(self): return TODAY
    def require_school_day_open(self, day): self.day = day
    def require_session_of_today(self, day): ...
    def fee_label(self, fee): return None
    def open_session(self): return {"id": self.row["cash_session_id"], "business_date": TODAY}
    def save_expense(self, session_id, expense): return uuid4()
    def payment(self, payment_id): return self.row if payment_id == self.row["id"] else None
    def already_corrected(self, payment_id): return self.corrected
    def release_charges(self, payment_id): return 2
    def note_reversal(self, *a): self.written.append("event")
    def pays_in_advance(self, payment_id): return self.advance
    def pupil_exists(self, enrollment_id): return self.known
    def dues(self, enrollment_id, charge_ids): return self.due
    def save_reassignment(self, *a): self.written.append("link")

    def save_reversal(self, payment, kind, reason, authority, *, session_id, day):
        self.written.append((kind, authority, session_id, day))
        return uuid4()

    def copy_payment(self, payment, enrollment_id, plan):
        self.written.append(plan)
        return uuid4(), "R2"


def who(own=True, sup=False): return Corrector(ME, MINE, own, sup)


@pytest.mark.parametrize("values,message", [((" ", 5, "CDF", "Craies"), "Catégorie"), (("Craies", 5, "CDF", " a "), "motif"), (("Craies", 0, "CDF", "Craies"), "Montant"),
                                            (("Craies", 5, "EUR", "Craies"), "devise")])
def test_an_expense_says_what_why_and_how_much(values, message):
    with pytest.raises(ValueError, match=message):
        Expense.of(*values)


def test_an_expense_names_a_fee_of_this_school():
    trail = Trail()
    assert RecordExpenseHandler(Desk(), trail)(Expense.of(" Craies ", D("5"), "CDF", "Pour la 1re"))["amount"] == "5.00"
    with pytest.raises(ValueError, match="introuvable pour cette école"):
        RecordExpenseHandler(Desk(), trail)(Expense.of("Craies", D(5), "CDF", "Craies", fee_type_id=uuid4()))
    assert trail.changes == [("RECORD_EXPENSE", None)]


def test_a_cashier_reverses_in_his_open_session_and_the_direction_elsewhere():
    desk, trail = Desk(), Trail()
    out = ReversePaymentHandler(desk, trail, trail, who())(ReversePayment(desk.row["id"], "ANNULATION", "Erreur"))
    assert out["status"] == "ANNULE" and desk.written == [("ANNULATION", "OWN", desk.row["cash_session_id"], YESTERDAY), "event"] and trail.told == [out]
    for other in ({"session_status": "CLOSED"}, {"actor_user_id": uuid4()}, {"session_membership": uuid4()}):
        desk = Desk(**other)
        with pytest.raises(SupervisorRequired):
            ReversePaymentHandler(desk, trail, trail, who())(ReversePayment(desk.row["id"], "ANNULATION", "Erreur"))
        assert not desk.written
        ReversePaymentHandler(desk, trail, trail, who(sup=True))(ReversePayment(desk.row["id"], "REMBOURSEMENT", "Erreur"))
        assert desk.written == [("REMBOURSEMENT", "SUPERVISOR", None, TODAY)]


def test_a_payment_is_corrected_once():
    desk, trail = Desk(), Trail()
    with pytest.raises(NotFound, match="Paiement introuvable"):
        ReversePaymentHandler(desk, trail, trail, who())(ReversePayment(uuid4(), "ANNULATION", "Erreur"))
    desk.corrected = True
    with pytest.raises(ValueError, match="déjà fait l'objet"):
        ReversePaymentHandler(desk, trail, trail, who())(ReversePayment(desk.row["id"], "ANNULATION", "Erreur"))
    assert not desk.written and not trail.changes


def test_the_same_money_goes_to_the_right_pupil():
    desk, trail, a, b = Desk(), Trail(), uuid4(), uuid4()
    command = ReassignPayment(desk.row["id"], uuid4(), (a, b), "Mauvais élève")
    desk.due = [Due(a, "USD", D(30)), Due(b, "USD", D(30))]
    out = ReassignPaymentHandler(desk, trail, who())(command)
    assert (out["new_receipt"], out["amount"], out["business_date"]) == ("R2", "50", "2026-12-19")
    assert desk.written == [("REAFFECTATION", "OWN", desk.row["cash_session_id"], YESTERDAY), [(a, D(30)), (b, D(20))], "link"]
    desk.written.clear()
    with pytest.raises(ValueError, match="un autre élève"):
        ReassignPaymentHandler(desk, trail, who())(ReassignPayment(desk.row["id"], desk.row["enrollment_id"], (a,), "Mauvais élève"))
    desk.advance = True
    with pytest.raises(ValueError, match="avance"):
        ReassignPaymentHandler(desk, trail, who())(command)
    desk.advance = desk.known = False
    with pytest.raises(NotFound, match="Élève introuvable"):
        ReassignPaymentHandler(desk, trail, who())(command)
    assert not desk.written


def test_the_payment_never_exceeds_what_the_pupil_owes():
    a = uuid4()
    for dues, message in (([], "Choisissez"), ([Due(a, "CDF", D(90))], "monnaie"), ([Due(a, "USD", D(49))], "dépasse"), ([Due(a, "USD", D(-5))], "dépasse")):
        with pytest.raises(ValueError, match=message):
            spread(D(50), "USD", dues, [a])


class Day:
    def __init__(self, status="OPEN", still_open=0): self.row, self.still_open, self.closures = {"id": uuid4(), "status": status, "closed_at": None, "reopened_at": None, "reopen_reason": None}, still_open, 0
    def today(self): return TODAY
    def day_of(self, moment): return moment.date()
    def day(self, day): return self.row
    def lock(self, day): return self.row
    def operations(self, day): return [{"source": "PAIEMENT_ELEVE", "direction": "ENTREE", "currency": "CDF", "amount": D(900)}, {"source": "DEPENSE_JOURNALIERE", "direction": "SORTIE", "currency": "CDF", "amount": D(200)}]
    def by_fee(self, day): return []
    def session_counts(self, day): return self.still_open, 2
    def snapshots(self, day): return []
    def reopen(self, day_id, reason): self.row = {**self.row, "status": "OPEN"}

    def close(self, day_id, totals, sessions):
        self.closures += 1
        self.row = {**self.row, "status": "CLOSED"}


def test_the_school_day_closes_once_after_every_cashier():
    day, trail = Day(still_open=1), Trail()
    close = CloseSchoolDayHandler(day, day, trail, trail, SCHOOL)
    with pytest.raises(ValueError, match=r"encore ouvertes \(1\)"):
        close(None)
    day.still_open = 0
    first, second = close(None), close(None)
    assert first == second and first["closed"] and first["totals"] == [{"currency": "CDF", "entries": "900.00", "outflows": "200.00", "net": "700.00"}]
    assert "operations" not in first and day.closures == 1 and len(trail.told) == 1
    reopen = ReopenSchoolDayHandler(day, day, trail, SCHOOL)
    with pytest.raises(ValueError, match="motif explicite"):
        reopen("non")
    assert reopen("Oubli d'un reçu")["status"] == "OPEN"
    with pytest.raises(ValueError, match="n'est pas clôturée"):
        reopen("Oubli d'un reçu")
    assert [c[0] for c in trail.changes] == ["CLOSE_CASH_DAY", "REOPEN_CASH_DAY"]


def test_a_closure_made_offline_closes_the_day_it_was_made():
    assert day_meant(Day(), None) is None
    assert day_meant(Day(), datetime(2026, 12, 19, 18, tzinfo=timezone.utc)) == YESTERDAY
    assert day_meant(Day(), datetime(2026, 12, 21, 1, tzinfo=timezone.utc)) is None          # a device clock ahead
