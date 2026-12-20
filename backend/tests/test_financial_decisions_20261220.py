"""Financial decisions: rules and commands without a database. Fictitious data only."""
from datetime import date
from decimal import Decimal as D
from uuid import uuid4

import pytest

from edusync.modules.finance_controls.application.decisions import CancelDecisionHandler, RecordDecisionHandler
from edusync.modules.finance_controls.application.group_decision import DecideForGroup, DecideForGroupHandler
from edusync.modules.finance_controls.application.responsibilities import PlanSettlement, PlanSettlementHandler, SetPayer, SetPayerHandler
from edusync.modules.finance_controls.domain.arrangements import NotFound, OutOfScope
from edusync.modules.finance_controls.domain.decisions import DecisionRule, Invalid, position, reductions, settlement_status

START = date(2026, 9, 7)


def rule(**changes):
    return DecisionRule.of(**{"kind": "DISCOUNT", "scope_type": "ALL_FEES", "target": None, "value_type": "PERCENT", "value": D(50), "currency": "CDF", "reason": " Accord ", **changes})


def decision(name, value, value_type="PERCENT", **changes):
    return {"id": name, "scope_type": "ALL_FEES", "value_type": value_type, "value_amount": D(value), "amount": D(value), "currency": "CDF", "cumulative": True, **changes}


def fee(**changes):
    return {"id": uuid4(), "net_amount": D(10000), "paid_amount": D(0), "currency": "CDF", "due_date": date(2026, 10, 1), "fee_code": "MINERVAL", "fee_category": "SCOLAIRE", **changes}


@pytest.mark.parametrize("changes,message", [
    ({"kind": "CADEAU"}, "Portée ou nature"), ({"scope_type": "X"}, "Portée ou nature"), ({"value_type": "X"}, "pourcentage ou un montant fixe"), ({"value": D(101)}, "Valeur"),
    ({"value": D(-1)}, "Valeur"), ({"reason": "   "}, "motif"), ({"currency": "EUR"}, "Devise"), ({"scope_type": "FEE_CODE"}, "cible"),
    ({"scope_type": "CHARGE", "target": "pas un numéro"}, "n'appartient pas à cette inscription")])
def test_a_decision_is_refused_clearly(changes, message):
    with pytest.raises(ValueError, match=message):
        rule(**changes)


def test_an_exemption_is_always_the_whole_fee_and_codes_are_in_capitals():
    made = rule(kind="exemption", value_type="FIXED", value=D(3), scope_type="FEE_CODE", target=" etat ")
    assert (made.kind, made.value_type, made.value, made.target, made.reason) == ("EXEMPTION", "PERCENT", D("100.00"), "ETAT", "Accord")


def test_decisions_reduce_what_is_left_in_order_and_never_convert_money():
    amounts = lambda charge, *given: [(r.decision_id, r.amount, r.net_after) for r in reductions(charge, given)]  # noqa: E731
    assert amounts(fee(), decision("a", 50), decision("b", 50)) == [("a", D(5000), D(5000)), ("b", D(2500), D(2500))]
    assert amounts(fee(), decision("a", 50, cumulative=False), decision("b", 50, cumulative=False), decision("c", 10)) == [("a", D(5000), D(5000)), ("c", D(500), D(4500))]
    assert amounts(fee(), decision("usd", 5, "FIXED", currency="USD"), decision("cdf", 99999, "FIXED")) == [("cdf", D(10000), D(0))]
    assert not amounts(fee(), decision("a", 50, effective_date=date(2026, 11, 1), model="DESKTOP")) and amounts(fee(), decision("a", 50, effective_date=date(2026, 11, 1)))
    assert not amounts(fee(), decision("a", 50, effective_to=date(2026, 9, 30))) and amounts(fee(due_date=None), decision("a", 50, effective_to=date(2026, 9, 30)))


def test_a_fee_is_explained_to_the_centime():
    found = position(fee(paid_amount=D(3000)), [{"applied_amount": D(5000)}], D(500))
    assert (found["net_after_decisions"], found["settled"], found["remaining"]) == ("5000.00", "3500.00", "1500.00")
    assert settlement_status(found, False) == "PARTIELLE" and settlement_status(found, True) == "NEUTRALISEE"
    assert settlement_status(position(fee(), [{"applied_amount": D(10000)}], None), False) == "EXONEREE"


class Scope:
    def __init__(self, allowed=True): self.allowed = allowed

    def require_enrollment(self, _):
        if not self.allowed:
            raise OutOfScope("hors de votre périmètre")
    require_charge = require_enrollment


class Trail:
    def __init__(self): self.changes = []
    def change(self, action, entity_type, entity_id, old, new, reason=None): self.changes.append(action)


class Book:
    """Decisions, group targets and responsibilities in memory; `steps` is what was asked, in order."""
    def __init__(self, known=True, race=False, children=2, already=(), left="100"):
        self.known, self.race, self.steps, self.rules, self.left, self.already = known, race, [], [], D(left), already
        self.children = [{"enrollment_id": uuid4(), "student": f"E{n}", "class_label": "1re"} for n in range(children)]

    def one_at_a_time(self, subject): self.steps.append("alone")
    def year_start(self, enrollment_id): return START if self.known else None
    def owns_charge(self, enrollment_id, charge_id): return False
    def enrollment_of(self, decision_id): return uuid4() if self.known else None
    def close_credits(self, decision_id, reason): self.steps.append("credits")
    def cancel(self, decision_id, reason): return None if self.race else {"id": decision_id}
    def recalculate(self, school_id, enrollment_id): self.steps.append("calculate")
    def current_year(self): return {"id": uuid4(), "start_date": START} if self.known else None
    def fee_labels(self, codes): return {c: c.title() for c in codes if c != "INCONNU"}
    def staff_children(self, year_id): return self.children
    def already_decided(self, ids, codes): return {(str(self.children[n]["enrollment_id"]), c) for n, c in self.already}
    def lock_charge(self, charge_id): return {"id": charge_id} if self.known else None
    def remaining(self, charge_id): return self.left
    def replace_planned(self, *a): return {"id": uuid4()}, None
    def set_payer(self, *a): return {"id": 1} if self.known else None

    def record(self, enrollment_id, made):
        self.steps.append("record")
        self.rules.append(made)
        return {"id": uuid4()}


def test_a_decision_covers_the_whole_year_and_is_calculated_alone():
    book, trail = Book(), Trail()
    RecordDecisionHandler(uuid4(), book, Scope(), trail)(uuid4(), rule())
    assert book.steps == ["alone", "record", "calculate"] and book.rules[0].effective_from == START and trail.changes == ["CREATE_FINANCIAL_DECISION"]


def test_a_decision_stays_in_the_school_the_scope_and_the_enrollment():
    for book, scope, made, error in ((Book(known=False), Scope(), rule(), ValueError), (Book(), Scope(False), rule(), OutOfScope),
                                     (Book(), Scope(), rule(scope_type="CHARGE", target=str(uuid4())), ValueError)):
        trail = Trail()
        with pytest.raises(error):
            RecordDecisionHandler(uuid4(), book, scope, trail)(uuid4(), made)
        assert not book.rules and not trail.changes


def test_a_decision_is_cancelled_once_with_a_reason():
    book, trail = Book(), Trail()
    CancelDecisionHandler(uuid4(), book, Scope(), trail)(uuid4(), "Erreur")
    assert book.steps == ["alone", "credits", "calculate"] and trail.changes == ["CANCEL_FINANCIAL_DECISION"]
    for bad, scope, reason, error in ((Book(known=False), Scope(), "Erreur", ValueError), (Book(race=True), Scope(), "Erreur", ValueError), (Book(), Scope(), "  ", ValueError),
                                      (Book(), Scope(False), "Erreur", OutOfScope)):
        with pytest.raises(error):
            CancelDecisionHandler(uuid4(), bad, scope, trail)(uuid4(), reason)
    assert len(trail.changes) == 1


def group(book, execute=True, codes=("etat", "minerval"), trail=None, **changes):
    values = {"group": "STAFF_CHILDREN", "kind": "EXEMPTION", "fee_codes": codes, "value_type": "PERCENT", "value": D(100), "currency": "CDF", "effective_from": None,
              "reason": "Enfants", "execute": execute, **changes}
    return DecideForGroupHandler(uuid4(), book, book, trail or Trail())(DecideForGroup(**values))


def test_the_group_is_previewed_then_recorded_without_doubles():
    book = Book(already=((0, "ETAT"),))
    seen = group(book, execute=False)
    assert [i["status"] for i in seen["items"]] == ["ALREADY", "NEW", "NEW", "NEW"] and seen["created"] == 0 and not book.steps
    trail = Trail()
    done = group(book, trail=trail)
    assert done["created"] == 3 == len(trail.changes) and book.steps == ["alone"] + ["record"] * 3 + ["calculate"] * 2     # once per child
    assert done["effective_date"] == str(START)


def test_the_group_names_what_is_wrong():
    for changes, error, message in (({"codes": (" ",)}, Invalid, "au moins un frais"), ({"codes": ("ETAT", "INCONNU")}, Invalid, "Frais inconnu : INCONNU"),
                                    ({"kind": "CADEAU"}, ValueError, "E0 — Etat : Portée")):
        with pytest.raises(error, match=message):
            group(Book(), **changes)
    with pytest.raises(ValueError, match="Année scolaire introuvable"):
        group(Book(known=False))


def test_who_settles_is_a_plan_never_above_what_remains():
    plan = lambda amount="100", settler="PAYROLL_DEDUCTION", reason="Accord": PlanSettlement(uuid4(), settler, D(amount), " ", None, reason)  # noqa: E731
    assert PlanSettlementHandler(Book(), Scope(), Trail())(plan())
    for book, command in ((Book(), plan("100.01")), (Book(), plan(settler="X")), (Book(), plan(reason="  ")), (Book(known=False), plan())):
        with pytest.raises(ValueError):
            PlanSettlementHandler(book, Scope(), Trail())(command)
    with pytest.raises(OutOfScope):
        PlanSettlementHandler(Book(), Scope(False), Trail())(plan())


def test_the_payer_of_an_enrollment():
    payer = lambda who="PAYROLL", until=None: SetPayer(uuid4(), who, None, START, until, None)  # noqa: E731
    assert SetPayerHandler(Book(), Scope())(payer())
    for command in (payer("X"), payer(until=date(2026, 9, 1))):
        with pytest.raises(Invalid):
            SetPayerHandler(Book(), Scope())(command)
    with pytest.raises(NotFound):
        SetPayerHandler(Book(known=False), Scope())(payer())
