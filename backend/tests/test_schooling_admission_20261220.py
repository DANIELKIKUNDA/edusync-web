"""Enrollment, dossiers and benefits (2026-12-20): the rules run without a database, the commands with small fakes."""
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from edusync.modules.schooling.application.benefits import BenefitCommands, BenefitQueries
from edusync.modules.schooling.application.dossiers import DossierCommands
from edusync.modules.schooling.application.enroll_family import EnrollFamily, EnrollFamilyHandler, admission_pack
from edusync.modules.schooling.application.registers import EnrollmentRegister, family_list_criteria, student_list_criteria
from edusync.modules.schooling.domain import benefits, dossiers
from edusync.modules.schooling.domain.admission import ConditionsNotPaid, exemption_of, fmt_totals
from edusync.shared.domain.concurrency import OptimisticConcurrencyError

FAMILY, USER = uuid4(), uuid4()


class Service:
    def enroll_family_batch(self, *, children, **household):
        assert all("condition_waiver" not in c for c in children)
        return {"family_id": str(FAMILY), "enrollment_ids": [str(uuid4()) for _ in children], "count": len(children)}


class Desk:
    def __init__(self, missing=(), paid="30000.00", policy=None):
        self.missing, self.paid, self._policy, self.collected = list(missing), paid, policy or {}, []

    def policy(self): return self._policy
    def charge(self, _): return 10
    def pupil(self, _): return {"student_id": uuid4(), "name": "MUTOMBO Jean", "class_label": "1ère A"}

    def due(self, _):
        return {"bundle": ["SCOLARITE"], "ready": not self.missing, "missing": [{"label": m} for m in self.missing],
                "items": [{"charge_id": "c1", "label": "Septembre", "currency": "CDF", "balance": "30000"}, {"charge_id": "c2", "label": "Soldé", "currency": "CDF", "balance": "0"}]}

    def collect(self, family_id, lines, key, mode, reference):
        self.collected.append((family_id, lines, key, mode))
        return {"lines": [{"currency": "CDF", "amount": self.paid} for _ in lines]}


def form(*children, **extra):
    return {"family_id": None, "household_query": None, "household_confidence": "NONE", "primary_guardian": None, "additional_guardians": [], "admission_notes": None,
            "children": list(children) or [{"last_name": "MUTOMBO"}], "payment": None, **extra}


def enroll(desk, f, *, may_waive=True, may_collect=True, **k):
    return EnrollFamilyHandler(Service(), desk, USER, may_waive, may_collect)(EnrollFamily(form=f, key="k", at="2026-12-20T08:00:00Z", **k))


def test_nobody_is_enrolled_before_the_conditions_are_paid():
    with pytest.raises(ConditionsNotPaid, match="60 000 FC"):
        enroll(Desk(), form({}, {}))
    with pytest.raises(PermissionError, match="ne pouvez pas encaisser"):
        enroll(Desk(), form(payment={"mode": "CASH", "reference": None}), may_collect=False)
    with pytest.raises(ConditionsNotPaid, match="incomplet"):
        enroll(Desk(paid="29999"), form(payment={"mode": "CASH", "reference": None}))


def test_the_basket_holds_exactly_the_unpaid_conditions():
    desk = Desk()
    out = enroll(desk, form({}, {}, payment={"mode": "CASH", "reference": None}))
    family, lines, key, mode = desk.collected[0]
    assert (family, key, mode, len(lines)) == (FAMILY, "k:admission", "CASH", 2)
    assert all(l["charge_ids"] == ["c1"] and l["amount"] == "30000.00" for l in lines)
    assert out["charges_created"] == 20 and "admission_payment" in out


def test_a_preview_never_collects():
    desk = Desk()
    out = enroll(desk, form(payment={"mode": "CASH", "reference": None}), settle=False)
    assert out["conditions"]["requires_payment"] and not desk.collected and "admission_payment" not in out


def test_a_fee_not_configured_blocks_until_the_direction_waives_it():
    with pytest.raises(ConditionsNotPaid, match="Juin pour MUTOMBO Jean"):
        enroll(Desk(missing=["Juin"]), form(payment={"mode": "CASH", "reference": None}))
    waived = form({"condition_waiver": " Orphelin "})
    with pytest.raises(PermissionError, match="accordée par la direction"):
        enroll(Desk(missing=["Juin"]), waived, may_waive=False)
    out = enroll(Desk(missing=["Juin"]), waived)
    assert out["waivers"] == [{"index": 0, "reason": "Orphelin", "by": str(USER), "at": "2026-12-20T08:00:00Z"}]


def test_only_the_policy_of_the_school_exempts():
    agent = {"staff_member_id": uuid4()}
    assert exemption_of(agent, {}, None) is None
    assert exemption_of(agent, {"conditions_exempt_staff_children": True}, None)["kind"] == "STAFF_CHILD"
    assert exemption_of({"staff_beneficiary": True}, {"conditions_exempt_benefit_beneficiaries": True}, None)["kind"] == "BENEFIT"
    assert fmt_totals({"USD": Decimal("12.5"), "CDF": Decimal("30000"), "EUR": Decimal("0")}) == "30 000 FC + 12,50 $"


def test_the_offline_pack_marks_a_class_that_refuses_and_speaks_french():
    def conditions_of(class_id):
        if class_id == 2:
            raise ValueError("(psycopg.errors.UniqueViolation) duplicate key value\n[SQL: INSERT INTO enrollments]")
        return {"children": [{"items": [{"label": "Juin", "currency": "CDF", "amount": "5.00", "charge_id": "x"}], "totals": {"CDF": "5.00"}, "missing": [], "configured": True}]}
    out = admission_pack([{"id": 1, "label": "A"}, {"id": 2, "label": "B"}], {"conditions_exempt_staff_children": 1}, conditions_of)
    assert out["classes"][0]["items"] == [{"label": "Juin", "currency": "CDF", "amount": "5.00"}]
    assert out["classes"][1]["available"] is False and "SQL" not in out["classes"][1]["reason"]
    assert out["policy"] == {"conditions_exempt_staff_children": True, "conditions_exempt_benefit_beneficiaries": False}


def dossier(**k):
    return {**dict.fromkeys(dossiers.SHOWN), "id": uuid4(), "status": "PENDING", "version": 1, "children_count": 2, "waivers": [], "payload": form(), "label": "Foyer", **k}


class Box:
    def __init__(self, d=None): self.d, self.asked, self.done = d, [], None
    def active_year(self): return {"id": uuid4()}
    def add(self, year, label, children, kept, waivers): self.d = dossier(label=label, children_count=children, payload=kept, waivers=waivers); return self.d
    def get(self, _, *, lock=False): return self.d
    def set_waivers(self, _, waivers): self.d = {**self.d, "waivers": waivers, "version": self.d["version"] + 1}; return self.d
    def complete(self, _, family_id): self.done = family_id
    def ask_the_direction(self, _, names): self.asked += names


def test_a_waiver_written_in_the_form_is_only_a_request():
    box, trail = Box(), []
    f = form({"last_name": "ILUNGA", "first_name": "Paul", "condition_waiver": "Orphelin"}, {"last_name": "ILUNGA"}, payment={"mode": "CASH"}, primary_guardian={"full_name": "ILUNGA père"})
    out = DossierCommands(box, lambda *a, **k: trail.append(a)).create(f, USER)
    assert out["label"] == "Foyer de ILUNGA père" and box.asked == ["ILUNGA Paul"] and out["waivers"][0]["status"] == "REQUESTED"
    assert out["payload"]["payment"] is None and all(c["condition_waiver"] is None for c in out["payload"]["children"])
    assert dossiers.approved_waivers(box.d) == {} and trail[0][0] == "ENROLLMENT_DOSSIER_CREATED"
    assert f["children"][0]["condition_waiver"] == "Orphelin"                     # the form received is not altered


def test_a_dossier_is_completed_once_with_the_waivers_the_direction_granted():
    box = Box(dossier()); trail = []; commands = DossierCommands(box, lambda *a, **k: trail.append(a[0])); i = box.d["id"]
    with pytest.raises(ValueError, match="Enfant introuvable"):
        commands.decide_waiver(i, 1, 2, "Orphelin", USER, "t")
    commands.decide_waiver(i, 1, 1, " Orphelin ", USER, "t")
    with pytest.raises(OptimisticConcurrencyError):
        commands.complete(i, 1, lambda *_: pytest.fail("rien ne doit être inscrit"))
    seen = []
    commands.complete(i, 2, lambda payload, waivers: seen.append(waivers) or {"family_id": str(FAMILY)})
    assert seen[0][1]["reason"] == "Orphelin" and box.done == str(FAMILY) and trail == ["ENROLLMENT_CONDITION_WAIVER", "FAMILY_ENROLLMENT_COMPLETED"]
    box.d["status"] = "COMPLETED"
    with pytest.raises(ValueError, match="déjà été inscrit ou annulé"):
        commands.complete(i, 2, lambda *_: {})


class Benefits:
    def __init__(self, **k):
        self.calls, self.kinds, self.agent, self.children, self.given = [], [], uuid4(), 3, 0
        self.rule = {"benefit_type": "LARGE_FAMILY", "min_children": 3, "free_beneficiaries": 1, "applies_to_fee_codes": ["SCOLARITE"]}
        self.__dict__.update(k)
    def enrollment(self, _): return {"id": uuid4(), "academic_year_id": uuid4(), "family_id": FAMILY, "status": "ACTIVE"}
    def hold(self, source): self.calls.append(("hold", source))
    def active_kinds(self, *_): self.calls.append(("read",)); return self.kinds
    def policy(self, *_): return self.rule
    def agent_of(self, _): return self.agent
    def family_children(self, *_): return self.children
    def family_beneficiaries(self, *_): return self.given
    def agent_beneficiaries(self, *_): return self.given
    def add(self, **b): return b
    def end(self, *_): return None
    def recalculate(self, _): self.calls.append(("recalculate",))
    def discount(self, charge, percent): self.calls.append(("discount", charge["id"], percent))
    def charges(self, _):
        return [{"id": i, "fee_code": f, "paid_amount": p, "outside": o} for i, f, p, o in ((1, "MINERVAL", 0, 0), (2, "SCOLARITE", 5, 0), (3, "SCOLARITE", 0, 5), (4, "TRANSPORT", 0, 0))]


def test_a_benefit_lowers_only_the_charges_nobody_has_paid():
    desk = Benefits()
    out = BenefitCommands(desk).grant(uuid4(), "LARGE_FAMILY", "  Décision   du préfet ")
    assert (out["updated"], out["paid_kept"], out["percent"], out["benefit"]["notes"]) == (1, 2, "100", "Décision du préfet")
    assert desk.calls == [("hold", str(FAMILY)), ("read",), ("discount", 1, Decimal("100")), ("recalculate",)]       # counted one after the other


@pytest.mark.parametrize("kind,desk,message", [
    ("LARGE_FAMILY", {"children": 2}, "le seuil est de 3"), ("LARGE_FAMILY", {"kinds": ["STAFF_CHILD"]}, "cumuler"), ("LARGE_FAMILY", {"kinds": ["LARGE_FAMILY"]}, "déjà bénéficiaire"),
    ("LARGE_FAMILY", {"rule": None}, "n'est pas activée"), ("STAFF_CHILD", {"agent": None}, "rattachez d'abord"), ("STAFF_CHILD", {"given": 1}, "que 1 enfant"), ("AUTRE", {}, "Avantage inconnu")])
def test_a_benefit_is_refused_in_plain_words(kind, desk, message):
    with pytest.raises(ValueError, match=message):
        BenefitCommands(Benefits(**desk)).grant(uuid4(), kind, "motif")


def test_ending_a_benefit_the_pupil_does_not_have():
    with pytest.raises(LookupError, match="n'a pas cet avantage"):
        BenefitCommands(Benefits()).end(uuid4(), "LARGE_FAMILY", "motif")


def test_the_form_speaks_the_fee_names_of_the_school_and_says_why_nothing_is_offered():
    view = benefits.policy_for_the_form(Benefits().rule, [("MINERVAL", "Frais scolaires")])
    assert view["fee_labels"] == ["Frais scolaires"] and view["discount_percent"] == "100" and not view["all_fees"]
    assert "désactivée pour 2026-2027" in benefits.why_not_offered("2026-2027", {"this_year": True, "enabled": False, "label": "x"})
    assert BenefitQueries(type("NoYear", (), {"active_year": lambda self: None})()).for_the_form(None) == {"large_family": None, "staff_child": None, "staff": []}


class Rows:
    def register(self, **k):
        self.k = k
        return [{"matricule": "1", "student": "A", "gender": None, "class_label": "1A", "section_label": "Primaire", "option_label": None, "enrollment_kind": "NEW",
                 "enrolled_on": date(2026, 9, 7), "status": "VALIDATED", "year_label": "2026-2027", "section_id": UUID(int=1), "class_id": UUID(int=2)}]


def test_the_register_is_read_within_the_scope_only():
    rows = Rows()
    filters, table = EnrollmentRegister.within(rows, (("SECTION", "primaire"),)).printed(None, None, None, "VALIDATED")
    assert rows.k["sections"] == ["PRIMAIRE"] and rows.k["classes"] == [] and filters[0] == "Année : 2026-2027"
    assert table == [["1", "A", "", "1A", "Primaire", "", "Nouvelle", "07/09/2026", "Validée"]]
    with pytest.raises(PermissionError):
        EnrollmentRegister.within(rows, (("SECTION", ""),))


def test_the_criteria_printed_on_the_lists():
    assert student_list_criteria(None, all_years=True, section_id=1, class_id=None, option_id=None, status=None, gender="F", kind_label=None, q="MU") == [
        "Périmètre : tout l’historique", "Section : sélectionnée", "Classe : Toutes", "Option : Toutes", "Statut : Tous", "Sexe : F", "Recherche : MU"]
    assert family_list_criteria(None, enrolled_only=True, contact_status="TO_COMPLETE", q=None) == ["Année : Année sélectionnée", "Inscrits dans l’année consultée", "Contacts à compléter"]
