"""Reports, payment plans and takeover lines: rules and commands without a database. Fictitious data only."""
from datetime import date, timedelta
from decimal import Decimal as D
from uuid import uuid4

import pytest

from edusync.modules.finance_controls.application.cancel_history_line import CancelHistoryLineHandler
from edusync.modules.finance_controls.application.deferrals import DeferCharge, DeferChargeHandler, DeferralQueries, EndDeferralHandler
from edusync.modules.finance_controls.application.payment_plans import EndPaymentPlanHandler, PaymentPlanQueries, SetPaymentPlan, SetPaymentPlanHandler
from edusync.modules.finance_controls.domain.arrangements import CurrentEnrollment, NotFound, OutOfScope, PaymentPlan, owed_by_plan

TODAY = date(2026, 12, 20)
JUNE, PUPIL = uuid4(), CurrentEnrollment(uuid4(), uuid4(), date(2026, 9, 7), date(2027, 7, 2))


class Trail:
    def __init__(self): self.changes = []
    def change(self, action, entity_type, entity_id, old, new, reason=None): self.changes.append((action, old, reason))


class Scope:
    def __init__(self, allowed=True): self.allowed = allowed

    def require_pupil(self, student_id):
        if not self.allowed:
            raise OutOfScope("hors de votre périmètre")
    require_charge = require_pupil


class Deferred:
    def __init__(self, balance="60000", already=False, race=False): self.balance, self.already, self.race, self.steps, self.known = balance, already, race, [], True
    def enrollment(self, enrollment_id): return PUPIL if self.known else None
    def current_enrollment(self, student_id): return PUPIL if self.known else None
    def student_of(self, enrollment_id): return PUPIL.student_id if self.known else None
    def registration_due(self, enrollment_id): return {"items": [{"charge_id": str(JUNE), "label": "Juin", "balance": self.balance}, {"charge_id": "x", "label": "Frais", "balance": "0"}]}
    def of_enrollment(self, enrollment_id): return []
    def is_deferred(self, charge_id): return self.already
    def close_expired(self, charge_id): self.steps.append("expired")
    def open_charge(self, deferral_id): return JUNE if self.known else None

    def open(self, charge_id, until, reason):
        self.steps.append(reason)
        return None if self.race else uuid4()

    def end(self, deferral_id, reason): return not self.race


def defer(book, scope=None, charge=JUNE, until=TODAY, reason="  Le père   voyage ", trail=None):
    return DeferChargeHandler(book, scope or Scope(), trail or Trail(), TODAY)(DeferCharge(PUPIL.id, charge, until, reason))


def test_the_direction_defers_a_registration_fee_still_owed():
    book, trail = Deferred(), Trail()
    assert defer(book, trail=trail)["label"] == "Juin" and book.steps == ["expired", "Le père voyage"]
    assert trail.changes == [("DEFER_ENROLLMENT_CHARGE", None, "Le père voyage")]


@pytest.mark.parametrize("book,values,message", [
    (Deferred(), {"until": TODAY - timedelta(1)}, "aujourd’hui ou plus tard"), (Deferred(), {"until": date(2027, 7, 3)}, "02/07/2027"),
    (Deferred(), {"charge": uuid4()}, "exigé à l'inscription"), (Deferred("0"), {}, "déjà payé"), (Deferred(already=True), {}, "déjà reporté"),
    (Deferred(race=True), {}, "déjà reporté"), (Deferred(), {"reason": "    "}, "motif est obligatoire")])
def test_a_report_is_refused_clearly(book, values, message):
    trail = Trail()
    with pytest.raises(ValueError, match=message):
        defer(book, trail=trail, **values)
    assert not trail.changes


def test_a_report_stays_in_the_scope_and_ends_once():
    with pytest.raises(OutOfScope):
        defer(Deferred(), Scope(False))
    assert EndDeferralHandler(Deferred(), Scope(), Trail())(uuid4(), "Payé")["ended"]
    gone = Deferred()
    gone.known = False
    for book in (gone, Deferred(race=True)):
        trail = Trail()
        with pytest.raises(NotFound, match="déjà terminé"):
            EndDeferralHandler(book, Scope(), trail)(uuid4(), "Payé")
        assert not trail.changes
    assert DeferralQueries(gone, Scope()).of_student(uuid4()) == {"enrollment_id": None, "items": [], "deferrable": []}
    assert [i["label"] for i in DeferralQueries(Deferred(), Scope()).of_student(uuid4())["deferrable"]] == ["Juin"]


@pytest.mark.parametrize("start,until,message", [(None, "2027-08", "fin de l'année"), (None, "2026-11", "déjà passé"), ("2027-01", None, "dans le futur"),
                                                 ("2026-08", None, "avant l'année scolaire")])
def test_a_plan_stays_inside_the_school_year(start, until, message):
    with pytest.raises(ValueError, match=message):
        PaymentPlan.of(D(69000), "CDF", start, until, today=TODAY, enrollment=PUPIL)


class Plans:
    def __init__(self, old=None, race=False): self.old, self.race, self.steps, self.pupils, self.reads = old, race, [], [], 0
    def current_enrollment(self, student_id): return PUPIL
    def current(self, enrollment_id): return self.old
    def pupil_of(self, plan_id): return None if self.race else {"enrollment_id": PUPIL.id, "student_id": PUPIL.student_id}
    def pupils_without_plan(self): return self.pupils

    def open(self, enrollment_id, plan, reason):
        self.steps.append((plan.start, plan.until))
        return None if self.race else uuid4()

    def end(self, plan_id, reason):
        self.steps.append(reason)
        return True

    def passages(self, ids):
        self.reads += 1
        return {str(i): [{"date": f"2026-{m}-05", "amount": "69000", "currency": "CDF"} for m in (10, 11)] for i in ids}

    def monthly_dues(self, ids):
        self.reads += 1
        return {(str(i), "CDF"): D(69000 if n else 55000) for n, i in enumerate(ids)}


def test_a_new_plan_ends_the_old_one_and_never_erases_it():
    plans, trail = Plans(old={"id": "ancien"}), Trail()
    command = SetPaymentPlan(PUPIL.student_id, D(69000), "CDF", "2026-09", "2027-03", "Accord du préfet")
    SetPaymentPlanHandler(plans, Scope(), trail, TODAY)(command)
    assert plans.steps == ["Remplacé par un nouveau plan", (date(2026, 9, 1), date(2027, 3, 1))] and trail.changes[0][:2] == ("SET_PAYMENT_RHYTHM", {"id": "ancien"})
    with pytest.raises(ValueError, match="rouvrez sa fiche"):
        SetPaymentPlanHandler(Plans(race=True), Scope(), Trail(), TODAY)(command)
    with pytest.raises(OutOfScope):
        SetPaymentPlanHandler(plans, Scope(False), trail, TODAY)(command)
    assert EndPaymentPlanHandler(plans, Scope(), trail)(uuid4(), "Fin")["ended"]
    with pytest.raises(NotFound):
        EndPaymentPlanHandler(Plans(race=True), Scope(), trail)(uuid4(), "Fin")


def test_detected_plans_cost_the_same_reads_for_one_or_many_pupils():
    plans = Plans()
    plans.pupils = [{"enrollment_id": uuid4(), "student_id": uuid4(), "student": f"E{n}", "class_label": "1re"} for n in range(40)]
    found = PaymentPlanQueries(plans).suggestions()             # 69 000 is a plan where the month costs 55 000, a normal month elsewhere
    assert [f["student"] for f in found] == ["E0"] and found[0]["start_month"] == "2026-10" and plans.reads == 2


def test_a_plan_covers_the_periodic_fees_per_currency():
    charges = [{"periodicity": p, "currency": c, "remaining": r} for p, c, r in (("MONTHLY", "CDF", "10"), ("INSTALLMENT", "CDF", "5"), ("ONCE", "CDF", "99"), ("MONTHLY", "USD", "3"))]
    assert owed_by_plan(charges) == {"CDF": "15", "USD": "3"}


class Lines:
    def __init__(self, found=True, cancelled=False): self.found, self.cancelled, self.written = found, cancelled, 0
    def line(self, line_id): return {"id": line_id, "charge_id": JUNE, "regularization_id": uuid4(), "label": "Octobre", "amount": D(500), "currency": "CDF", "historical_paid_on": TODAY, "historical_reference": "R9"} if self.found else None
    def is_cancelled(self, line_id): return self.cancelled
    def settlement(self, regularization_id): return {"amount": D(500), "reference": "R9", "created_at": TODAY}

    def cancel(self, line, settlement, reason):
        self.written += 1
        return uuid4()


def test_a_takeover_line_is_cancelled_once_with_a_reason():
    lines, trail = Lines(), Trail()
    assert CancelHistoryLineHandler(lines, Scope(), trail)(uuid4(), "Mauvais frère")["cancelled"] and trail.changes[0][1] == {"cancelled": False, "amount": "500"}
    for bad, error, reason in ((Lines(found=False), NotFound, "Erreur"), (Lines(cancelled=True), ValueError, "Erreur"), (Lines(), ValueError, "   ")):
        with pytest.raises(error):
            CancelHistoryLineHandler(bad, Scope(), trail)(uuid4(), reason)
        assert not bad.written
